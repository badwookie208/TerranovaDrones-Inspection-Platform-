"""
Pipeline driver: reads a site directory, runs methane extraction -> inference ->
punchlist exports, and writes analysis/methane_detections.json +
analysis/methane_summary.json so downstream consumers can ingest results.

Inputs expected in <site_dir>/:
    site.toml                            - must contain a [methane] section
    raw sensor files                     - paths listed in site.toml [methane.<sensor_type>]

Outputs written:
    analysis/methane_detections.json     - list of MethaneDetection dicts
    analysis/methane_summary.json        - aggregated summary
    deliverable/<short_id>-methane.*     - XLSX/KML/GeoJSON (publishable runs only)
    deliverable_unpublishable/           - same exports when scaffold/quality gate fired
    deliverable_unpublishable/README.txt - explains why the run is unpublishable

Run via the operator launcher (preferred):
    tnv methane <site_dir>

Or directly as a module (developer / debugging path):
    python -m tnv.methane <site_dir>
"""
from __future__ import annotations

import json
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from thermography.extract.methane import (
    extract_ogi,
    extract_tdlas,
    extract_hyperspectral,
    MethaneExtraction,
    WindVector,
    BLOCKING_FLAGS,
)
from ml.inference.oil_gas.methane import detect, MethaneDetection, MODEL_VERSION_REGISTRY

from . import methane_punchlist
from .audit_log import emit as _audit_emit
from ._stewardship import emit_stewardship_mode_run as _emit_stewardship_mode_run


# ---------------------------------------------------------------------------
# Publishability allow-lists — deny by default; be explicit when promoting.
# ---------------------------------------------------------------------------

# Only model versions ending in one of these suffixes reach the customer.
PUBLISHABLE_STAGE_SUFFIXES = ("-prod",)

# Only extractor versions ending in one of these suffixes are considered production.
PUBLISHABLE_EXTRACTOR_SUFFIXES = ("-prod",)


def _is_publishable_model_version(mv: str) -> bool:
    """Return True only when every component of a (possibly combined) model version
    string ends with a publishable stage suffix.

    Handles both plain form ``"name-semver-stage"`` and combined
    ``"name-semver-stage+refine:name-semver-stage"`` (solar M1 lesson: split on
    ``+`` and strip the ``refine:`` prefix from each component before checking).
    A prod-stage originating head combined with a scaffold-stage refiner is NOT
    publishable.
    """
    components = mv.split("+")
    for component in components:
        stage_carrier = (
            component[len("refine:"):] if component.startswith("refine:") else component
        )
        if not any(stage_carrier.endswith(s) for s in PUBLISHABLE_STAGE_SUFFIXES):
            return False
    return True


def _is_publishable_extractor_version(ev: str) -> bool:
    return any(ev.endswith(s) for s in PUBLISHABLE_EXTRACTOR_SUFFIXES)


_SENSOR_DISPATCH = {
    "ogi": extract_ogi,
    "tdlas": extract_tdlas,
    "hyperspectral": extract_hyperspectral,
}


# ---------------------------------------------------------------------------
# Configuration loading and validation
# ---------------------------------------------------------------------------


def _load_site_cfg(site_dir: Path) -> dict:
    with open(site_dir / "site.toml", "rb") as f:
        return tomllib.load(f)


def _require_methane_cfg(cfg: dict) -> dict:
    """
    Validate the [methane] block and the per-sensor sub-block, construct
    ambient dict, WindVector (or None), and calibration dict.

    Returns the [methane] sub-dict.  Raises KeyError with a descriptive path
    on any missing required key.
    """
    if "methane" not in cfg:
        raise KeyError(
            "[methane] section is missing from site.toml. "
            "Required keys: sensor_type, tenant_id, site_id, mission_id, "
            "[methane.ambient], [methane.calibration], and a "
            "[methane.<sensor_type>] block."
        )

    mcfg = cfg["methane"]

    # Top-level required scalar keys
    for key in ("sensor_type", "tenant_id", "site_id", "mission_id"):
        if key not in mcfg:
            raise KeyError(
                f"[methane].{key} is missing from site.toml."
            )

    # Required sub-tables
    for sub in ("ambient", "calibration"):
        if sub not in mcfg:
            raise KeyError(
                f"[methane.{sub}] table is missing from site.toml."
            )

    sensor_type = mcfg["sensor_type"]

    # Per-sensor required paths
    _SENSOR_REQUIRED_PATHS: dict[str, list[str]] = {
        "ogi": ["video_path", "telemetry_path"],
        "tdlas": ["measurements_path", "telemetry_path", "ambient_series_path"],
        "hyperspectral": ["cube_path", "wavelength_cal_path", "telemetry_path"],
    }

    if sensor_type not in _SENSOR_REQUIRED_PATHS:
        raise KeyError(
            f"[methane].sensor_type={sensor_type!r} is not valid. "
            f"Valid values: {sorted(_SENSOR_REQUIRED_PATHS.keys())}"
        )

    if sensor_type not in mcfg:
        raise KeyError(
            f"[methane.{sensor_type}] table is missing from site.toml. "
            f"Add it with: {', '.join(_SENSOR_REQUIRED_PATHS[sensor_type])}"
        )

    for path_key in _SENSOR_REQUIRED_PATHS[sensor_type]:
        if path_key not in mcfg[sensor_type]:
            raise KeyError(
                f"[methane.{sensor_type}].{path_key} is missing from site.toml."
            )

    # Ambient dict — extractor contract requires these three keys
    ambient_raw = mcfg["ambient"]
    for key in ("air_temp_c", "rh_percent", "pressure_hpa"):
        if key not in ambient_raw:
            raise KeyError(
                f"[methane.ambient].{key} is missing from site.toml."
            )

    # Calibration dict — extractor contract requires these two keys at minimum
    cal_raw = mcfg["calibration"]
    for key in ("sensor_calibration_id", "calibration_date_utc"):
        if key not in cal_raw:
            raise KeyError(
                f"[methane.calibration].{key} is missing from site.toml."
            )

    return mcfg


def _build_wind(mcfg: dict) -> WindVector | None:
    """Construct a WindVector from [methane.wind] if present, else None."""
    wind_raw = mcfg.get("wind")
    if wind_raw is None:
        return None

    measured_at = wind_raw["measured_at_utc"]
    # TOML datetime fields are already parsed by tomllib; strings need parsing.
    if isinstance(measured_at, str):
        measured_at = datetime.fromisoformat(measured_at)

    return WindVector(
        speed_m_s=float(wind_raw["speed_m_s"]),
        direction_deg_from=float(wind_raw["direction_deg_from"]),
        source=wind_raw["source"],
        measured_at_utc=measured_at,
        height_agl_m=float(wind_raw["height_agl_m"]) if "height_agl_m" in wind_raw else None,
        gust_m_s=float(wind_raw["gust_m_s"]) if "gust_m_s" in wind_raw else None,
    )


def _resolve_path(value: str | Path, site_dir: Path) -> Path:
    """Resolve a site.toml path value against site_dir if it's not already absolute.

    site.toml stores paths relative to the site directory; the extractors expect
    absolute (or at least cwd-resolvable) paths. Mirror tnv/detect.py's resolver.
    """
    p = Path(value)
    if not p.is_absolute():
        p = site_dir / p
    return p


def _build_extractor_kwargs(
    sensor_type: str,
    mcfg: dict,
    ambient: dict,
    wind: WindVector | None,
    calibration: dict,
    site_dir: Path,
) -> dict:
    """
    Build the keyword arguments for the sensor-specific extractor function.

    NOTE: extract_tdlas (extract_survey) does NOT accept ambient/wind as direct
    kwargs — those are computed internally from ambient_series_path and
    wind_series_path.  Only extract_ogi and extract_hyperspectral accept
    ambient and wind directly.
    """
    tenant_id = mcfg["tenant_id"]
    site_id = mcfg["site_id"]
    mission_id = mcfg["mission_id"]

    match sensor_type:
        case "ogi":
            sensor_kwargs: dict = {
                "video_path": _resolve_path(mcfg["ogi"]["video_path"], site_dir),
                "telemetry_path": _resolve_path(mcfg["ogi"]["telemetry_path"], site_dir),
                "ambient": ambient,
                "wind": wind,
                "calibration": calibration,
            }
        case "tdlas":
            # extract_survey computes ambient and wind internally from time-series
            # paths — it does NOT accept ambient or wind as direct kwargs.
            tdlas_cfg = mcfg["tdlas"]
            sensor_kwargs = {
                "measurements_path": _resolve_path(tdlas_cfg["measurements_path"], site_dir),
                "telemetry_path": _resolve_path(tdlas_cfg["telemetry_path"], site_dir),
                "ambient_series_path": _resolve_path(tdlas_cfg["ambient_series_path"], site_dir),
                "wind_series_path": (
                    _resolve_path(tdlas_cfg["wind_series_path"], site_dir)
                    if "wind_series_path" in tdlas_cfg
                    else None
                ),
                "calibration": calibration,
            }
        case "hyperspectral":
            hs_cfg = mcfg["hyperspectral"]
            sensor_kwargs = {
                "cube_path": _resolve_path(hs_cfg["cube_path"], site_dir),
                "wavelength_cal_path": _resolve_path(hs_cfg["wavelength_cal_path"], site_dir),
                "telemetry_path": _resolve_path(hs_cfg["telemetry_path"], site_dir),
                "ambient": ambient,
                "wind": wind,
                "calibration": calibration,
            }
        case _:
            raise ValueError(f"Unsupported sensor_type: {sensor_type!r}")

    return {
        **sensor_kwargs,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
    }


# ---------------------------------------------------------------------------
# Tenant cross-check
# ---------------------------------------------------------------------------


def _cross_check(label: str, toml_val: str, provenance_val: str) -> None:
    """Raise hard on any mismatch between site.toml and extraction provenance."""
    if str(toml_val) != str(provenance_val):
        raise ValueError(
            f"Tenant isolation violation: site.toml [methane].{label}={toml_val!r} "
            f"does not match extraction.provenance['{label}']={provenance_val!r}. "
            "Aborting — do not mix tenant/site/mission data."
        )


# ---------------------------------------------------------------------------
# Publishability
# ---------------------------------------------------------------------------


def _build_unpublishable_reasons(
    detections: list[MethaneDetection],
    seen_extractor_versions: set[str],
    union_quality_flags: set[str],
    total_extractions: int,
) -> list[str]:
    reasons: list[str] = []

    # Non-prod model versions in actual detections
    non_prod_model_versions = sorted(
        {d.model_version for d in detections if not _is_publishable_model_version(d.model_version)}
    )
    if non_prod_model_versions:
        reasons.append(
            f"Non-production model version(s) in detections: {non_prod_model_versions}. "
            "Only -prod model versions may be delivered to customers."
        )

    # Non-prod extractor versions seen across all yields
    non_prod_extractor_versions = sorted(
        {ev for ev in seen_extractor_versions if not _is_publishable_extractor_version(ev)}
    )
    if non_prod_extractor_versions:
        reasons.append(
            f"Non-production extractor version(s): {non_prod_extractor_versions}. "
            "Upgrade to a production extractor before delivering results."
        )

    # Blocking quality flags — fires regardless of detection count (M2)
    blocking_present = any(f in BLOCKING_FLAGS for f in union_quality_flags)
    if blocking_present:
        blocking_fired = sorted(f for f in union_quality_flags if f in BLOCKING_FLAGS)
        reasons.append(
            "Blocking quality flag(s) present in extraction: "
            + ", ".join(blocking_fired)
        )

    # Zero extractions is itself a taint signal
    if total_extractions == 0:
        reasons.append(
            "Extractor yielded zero extractions — no data to publish."
        )

    return reasons


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def run(site_dir: Path, *, force: bool = False) -> dict:
    site_dir = site_dir.resolve()
    # Idempotency guard (working agreement #6 — audit log everything): refuse
    # to overwrite a prior run's summary unless force=True. The summary file
    # is the committed-run sentinel.
    _summary_idempotency_path = site_dir / "analysis" / "methane_summary.json"
    if _summary_idempotency_path.exists() and not force:
        raise FileExistsError(
            f"{_summary_idempotency_path} already exists from a prior run. "
            "Re-running would overwrite that audit evidence. Pass force=True "
            "(or --force on the CLI) to confirm, or rename/archive the "
            "analysis/ directory first."
        )
    cfg = _load_site_cfg(site_dir)
    mcfg = _require_methane_cfg(cfg)

    sensor_type: str = mcfg["sensor_type"]
    tenant_id: str = mcfg["tenant_id"]
    site_id: str = mcfg["site_id"]
    mission_id: str = mcfg["mission_id"]

    _audit_common = dict(
        site_dir=site_dir,
        tenant_id=tenant_id,
        site_id=site_id,
        mission_id=mission_id,
        domain="methane",
        actor="tnv.methane.run",
    )

    _audit_emit(
        **_audit_common,
        event_type="pipeline.run_started",
        severity="info",
        details={"sensor_type": sensor_type, "force": force},
    )
    _emit_stewardship_mode_run(
        **_audit_common,
        details={"sensor_type": sensor_type},
    )

    try:
        result = _run_body(
            site_dir=site_dir,
            cfg=cfg,
            mcfg=mcfg,
            sensor_type=sensor_type,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            _audit_common=_audit_common,
        )
    except Exception as exc:
        _audit_emit(
            **_audit_common,
            event_type="pipeline.run_failed",
            severity="error",
            details={
                "exception_type": type(exc).__name__,
                "exception_message": str(exc),
            },
        )
        raise

    _audit_emit(
        **_audit_common,
        event_type="pipeline.run_completed",
        severity="info",
        details={
            "detection_count": result["detection_count"],
            "unpublishable": result["unpublishable"],
        },
    )
    return result


def _run_body(
    *,
    site_dir: Path,
    cfg: dict,
    mcfg: dict,
    sensor_type: str,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    _audit_common: dict,
) -> dict:
    # Build ambient dict and (optional) WindVector
    ambient: dict = dict(mcfg["ambient"])
    wind: WindVector | None = _build_wind(mcfg)
    calibration: dict = dict(mcfg["calibration"])

    # 1. Dispatch to the correct extractor
    if sensor_type not in _SENSOR_DISPATCH:
        raise ValueError(
            f"Unknown sensor_type {sensor_type!r} in site.toml [methane]. "
            f"Valid values: {sorted(_SENSOR_DISPATCH.keys())}"
        )

    extractor_fn = _SENSOR_DISPATCH[sensor_type]
    extractor_kwargs = _build_extractor_kwargs(
        sensor_type, mcfg, ambient, wind, calibration, site_dir
    )

    # Describe the input paths for the error message before we call the extractor
    _input_path_summary = {
        k: str(v) for k, v in extractor_kwargs.items()
        if isinstance(v, Path)
    }

    try:
        extraction_iter = extractor_fn(**extractor_kwargs)
    except NotImplementedError as exc:
        raise NotImplementedError(
            f"Extractor for sensor_type={sensor_type!r} raised NotImplementedError "
            f"before yielding any extraction. "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # 2. Iterate the generator; accumulate detections and metadata (C2)
    detections: list[MethaneDetection] = []
    seen_extractor_versions: set[str] = set()
    seen_quality_flags: set[str] = set()
    total_extractions: int = 0
    any_blocking_gate_fired: bool = False

    try:
        for extraction in extraction_iter:
            # 2a. Tenant/site/mission cross-check per yield (defence-in-depth)
            _cross_check("tenant_id", tenant_id, extraction.provenance["tenant_id"])
            _cross_check("site_id", site_id, extraction.provenance["site_id"])
            _cross_check("mission_id", mission_id, extraction.provenance["mission_id"])

            # 2b. Track extractor metadata across yields
            ev = extraction.provenance.get("extractor_version", "")
            if ev:
                seen_extractor_versions.add(ev)
            seen_quality_flags.update(extraction.quality_flags)

            if extraction.has_blocking_quality_issue():
                any_blocking_gate_fired = True
                _audit_emit(
                    **_audit_common,
                    event_type="extraction.quality_gate_fired",
                    severity="warning",
                    details={
                        "blocking_flags": sorted(
                            f for f in extraction.quality_flags if f in BLOCKING_FLAGS
                        ),
                        "all_flags": sorted(extraction.quality_flags),
                        "sensor_type": sensor_type,
                    },
                )

            total_extractions += 1

            # 2c. Run inference — do NOT wrap in try/except (ValueError = upstream bug)
            chunk_detections: list[MethaneDetection] = detect(extraction)
            detections.extend(chunk_detections)

    except NotImplementedError as exc:
        # The extractor began iterating but hit NotImplementedError mid-stream
        raise NotImplementedError(
            f"Extractor for sensor_type={sensor_type!r} raised NotImplementedError "
            f"while yielding (after {total_extractions} extraction(s)). "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # 3. Determine publishability
    unpublishable_reasons = _build_unpublishable_reasons(
        detections=detections,
        seen_extractor_versions=seen_extractor_versions,
        union_quality_flags=seen_quality_flags,
        total_extractions=total_extractions,
    )
    unpublishable = bool(unpublishable_reasons)

    # Emit detection summary audit event (before writing summary file).
    by_sensor: dict[str, int] = {}
    by_reg_class: dict[str, int] = {}
    for d in detections:
        by_sensor[d.sensor_type] = by_sensor.get(d.sensor_type, 0) + 1
        rc = d.regulatory_class or "unclassified"
        by_reg_class[rc] = by_reg_class.get(rc, 0) + 1

    model_versions = sorted({d.model_version for d in detections}) if detections else []

    _audit_emit(
        **_audit_common,
        event_type="detection.emitted",
        severity="info",
        details={
            "count": len(detections),
            "model_versions": model_versions,
            "by_sensor_type": by_sensor,
            "by_regulatory_class": by_reg_class,
        },
    )

    if unpublishable:
        _audit_emit(
            **_audit_common,
            event_type="publishability.gate_fired",
            severity="warning",
            details={"unpublishable_reasons": unpublishable_reasons},
        )

    # 4. Write analysis outputs
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    detections_json = analysis_dir / "methane_detections.json"
    summary_json = analysis_dir / "methane_summary.json"

    detections_json.write_text(
        json.dumps([d.to_dict() for d in detections], indent=2),
        encoding="utf-8",
    )

    # M1: registry-pinned model version independent of whether detections were produced.
    # Registry values are ModelVersion NamedTuples; str() yields the canonical
    # "<name>-<semver>-<stage>" string that matches MethaneDetection.model_version.
    _registry_entry = MODEL_VERSION_REGISTRY.get(sensor_type)
    model_version_would_have_used = str(_registry_entry) if _registry_entry is not None else None

    summary = {
        "detection_count": len(detections),
        "total_extractions": total_extractions,
        "by_sensor_type": by_sensor,
        "by_regulatory_class": by_reg_class,
        "extractor_versions": sorted(seen_extractor_versions),
        "model_versions": model_versions,
        "model_version_would_have_used": model_version_would_have_used,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "unpublishable": unpublishable,
        "unpublishable_reasons": unpublishable_reasons,
        "quality_flags": sorted(seen_quality_flags),
        "any_blocking_gate_fired": any_blocking_gate_fired,
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    summary_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # 5. Export punchlist — route to deliverable_unpublishable/ when scaffold/gated
    # Fallback to site_dir.name mirrors the convention used in tnv/analyze.py.
    short_id = cfg.get("site", {}).get("short_id", site_dir.name)
    site_name = cfg.get("site", {}).get("name", site_dir.name)

    if unpublishable:
        export_dir = site_dir / "deliverable_unpublishable"
    else:
        export_dir = site_dir / "deliverable"

    export_dir.mkdir(parents=True, exist_ok=True)
    # 🔴 `site_toml` IS WHAT MAKES `[masking]` DO ANYTHING. Without it
    # `export_all` builds a no-op policy from `{}`, writes unmasked XLSX /
    # GeoJSON / KML, emits no `data.masked` audit event, and reports
    # success. An operator who configured `redact_metadata_keys` and
    # `coordinate_precision_m` got no masking and no indication of it -
    # solar and substation passed it, methane did not.
    exports = methane_punchlist.export_all(
        detections,
        export_dir,
        short_id=short_id,
        site_name=site_name,
        site_toml=cfg,
        site_dir=site_dir,
    )

    # Emit deliverable.written for each export file.
    pub_flag = "unpublishable" if unpublishable else "publishable"
    for _export_key, export_path in exports.items():
        _audit_emit(
            **_audit_common,
            event_type="deliverable.written",
            severity="info",
            details={
                "path": str(export_path),
                "publishable_or_unpublishable": pub_flag,
                "export_key": _export_key,
            },
        )

    if unpublishable:
        readme = export_dir / "README.txt"
        reason_block = "\n".join(f"  - {r}" for r in unpublishable_reasons)
        readme.write_text(
            "UNPUBLISHABLE — DO NOT DELIVER TO CUSTOMER\n"
            "==========================================\n\n"
            "This run produced outputs that must not be sent to the customer.\n"
            "Reasons:\n"
            f"{reason_block}\n\n"
            f"Completed at: {summary['completed_at_utc']}\n"
            f"Site dir    : {site_dir}\n"
            f"Tenant ID   : {tenant_id}\n"
            f"Site ID     : {site_id}\n"
            f"Mission ID  : {mission_id}\n",
            encoding="utf-8",
        )

    return {
        "detections_json": str(detections_json),
        "summary_json": str(summary_json),
        "exports": {k: str(v) for k, v in exports.items()},
        "detection_count": len(detections),
        "unpublishable": unpublishable,
    }


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = list(sys.argv[1:])
    # `-h` / `--help` route to usage + rc=0 (CLI Tier 3 polish 2026-06-15).
    if "-h" in args or "--help" in args:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.methane')} <site_dir> [--force]"
        )
        return 0
    force = False
    if "--force" in args:
        force = True
        args.remove("--force")
    if len(args) != 1:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.methane')} <site_dir> [--force]",
            file=sys.stderr,
        )
        return 2
    site_dir = Path(args[0])
    if not site_dir.is_dir():
        print(f"Not a directory: {site_dir}", file=sys.stderr)
        return 2
    result = run(site_dir, force=force)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
