"""
Pipeline driver: reads a site directory, runs agriculture extraction ->
inference -> punchlist exports, and writes
analysis/agriculture_detections.json + analysis/agriculture_summary.json
so downstream consumers can ingest results.

Inputs expected in <site_dir>/:
    site.toml                                - must contain an [agriculture] section
    raw sensor files                         - paths listed in the modality sub-block

Outputs written:
    analysis/agriculture_detections.json    - list of AgricultureDetection dicts
    analysis/agriculture_summary.json       - aggregated summary
    deliverable/<short_id>-agriculture.*    - XLSX/KML/GeoJSON (publishable runs)
    deliverable_unpublishable/              - same exports when scaffold/quality gate fired
    deliverable_unpublishable/README.txt    - explains why the run is unpublishable

Agriculture publishability gates
---------------------------------
Only scaffold-tag and blocking-quality-flag checks gate publishability here.
``data_classification = "farmer_confidential"`` is the DEFAULT, NORMAL state
for every ag mission — it does NOT mark a run as unpublishable on its own.
Only flip-to-unpublishable when data_classification leaves the tenant boundary
(cross-tenant aggregation rules), which is downstream of this module and out
of scope. This is intentionally different from the substation domain, where
any non-"public" NERC CIP classification blocks delivery.

Row geometry pass-through
---------------------------------
Set ``[agriculture.row_geometry].row_polygon_geojson`` in ``site.toml`` to a
path relative to the site directory.  When supplied and the file exists on
disk, the resolved ``Path`` is forwarded to ``detect()`` as
``row_polygon_geojson=``.  The cv-ml heads then use ``geo.rasterise`` helpers
so that the plant_counter integrates density per row and the weed_detector
subtracts crop rows from the candidate weed mask.

When absent or the file is missing:
  - ``detect()`` receives ``row_polygon_geojson=None`` (whole-tile fallback).
  - The plant counter integrates over the full tile (density is less precise).
  - The weed detector treats all ExG > threshold as weeds (over-counting).
A ``warning`` is logged when the key is configured but the file is not found;
the pipeline continues gracefully — it does NOT raise.

Run via the operator launcher (preferred):
    tnv agriculture <site_dir>

Or directly as a module (developer / debugging path):
    python -m tnv.agriculture <site_dir>
"""
from __future__ import annotations

import json
import logging
import sys
import tomllib
from datetime import date, datetime, timezone
from pathlib import Path

from thermography.extract.agriculture import (
    AgAmbient,
    AgFieldContext,
    BLOCKING_FLAGS,
    extract_multispectral_ortho,
    extract_hyperspectral_cube,
    extract_rgb_ortho,
)
from ml.inference.agriculture import detect, AgricultureDetection, MODEL_VERSION_REGISTRY

from . import agriculture_punchlist
from .audit_log import emit as _audit_emit
from ._stewardship import emit_stewardship_mode_run as _emit_stewardship_mode_run

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Publishability allow-lists — deny by default; be explicit when promoting.
# ---------------------------------------------------------------------------

# Only model versions ending in one of these suffixes reach the customer.
PUBLISHABLE_STAGE_SUFFIXES = ("-prod",)

# Only extractor versions ending in one of these suffixes are considered production.
PUBLISHABLE_EXTRACTOR_SUFFIXES = ("-prod",)

# Valid modalities for the [agriculture] block.
_VALID_MODALITIES: frozenset[str] = frozenset({"multispectral", "hyperspectral", "rgb"})

# Valid data classification values.
_VALID_DATA_CLASSIFICATIONS: frozenset[str] = frozenset(
    {"farmer_confidential", "aggregated_anonymized", "public"}
)


def _is_publishable_model_version(mv: str) -> bool:
    """Return True only when every component of a (possibly combined) model version
    string ends with a publishable stage suffix.

    Handles both plain form ``"name-semver-stage"`` and combined
    ``"name-semver-stage+refine:name-semver-stage"`` (solar M1 lesson: split on
    ``+`` and strip the ``refine:`` prefix from each component before checking).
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


# ---------------------------------------------------------------------------
# Configuration loading and validation
# ---------------------------------------------------------------------------


def _resolve_path(value: str | Path, site_dir: Path) -> Path:
    """Resolve a site.toml path value against site_dir if it's not already absolute.

    site.toml stores paths relative to the site directory; the extractors expect
    absolute (or at least cwd-resolvable) paths. Mirror tnv/detect.py's resolver.
    """
    p = Path(value)
    if not p.is_absolute():
        p = site_dir / p
    return p


def _load_site_cfg(site_dir: Path) -> dict:
    with open(site_dir / "site.toml", "rb") as f:
        return tomllib.load(f)


def _require_agriculture_cfg(cfg: dict) -> dict:
    """Validate the [agriculture] block and the per-modality sub-block.

    Returns the [agriculture] sub-dict. Raises KeyError with a descriptive
    path on any missing required key.
    """
    if "agriculture" not in cfg:
        raise KeyError(
            "[agriculture] section is missing from site.toml. "
            "Required keys: modality, tenant_id, site_id, mission_id, "
            "data_classification, field_name, "
            "[agriculture.field_context], [agriculture.ambient], "
            "[agriculture.calibration], and a [agriculture.<modality>] block."
        )

    acfg = cfg["agriculture"]

    # Top-level required scalar keys.
    for key in (
        "modality",
        "tenant_id",
        "site_id",
        "mission_id",
        "field_name",
    ):
        if key not in acfg:
            raise KeyError(f"[agriculture].{key} is missing from site.toml.")

    # Required sub-tables.
    for sub in ("field_context", "ambient", "calibration"):
        if sub not in acfg:
            raise KeyError(f"[agriculture.{sub}] table is missing from site.toml.")

    modality: str = acfg["modality"]

    if modality not in _VALID_MODALITIES:
        raise KeyError(
            f"[agriculture].modality={modality!r} is not valid. "
            f"Valid values: {sorted(_VALID_MODALITIES)}"
        )

    # Per-modality required path sub-blocks.
    _MODALITY_REQUIRED_PATHS: dict[str, list[str]] = {
        "multispectral": ["ortho_path", "panel_reflectance_image_path"],
        "hyperspectral": ["cube_path", "wavelength_cal_path", "panel_reflectance_cube_path"],
        "rgb": ["ortho_path"],
    }

    if modality not in acfg:
        raise KeyError(
            f"[agriculture.{modality}] table is missing from site.toml. "
            f"Add it with: {', '.join(_MODALITY_REQUIRED_PATHS[modality])}"
        )

    for path_key in _MODALITY_REQUIRED_PATHS[modality]:
        if path_key not in acfg[modality]:
            raise KeyError(
                f"[agriculture.{modality}].{path_key} is missing from site.toml."
            )

    # [agriculture.field_context] required keys.
    fc_raw = acfg["field_context"]
    if "crop_type" not in fc_raw:
        raise KeyError("[agriculture.field_context].crop_type is missing from site.toml.")

    # [agriculture.ambient] required keys.
    ambient_raw = acfg["ambient"]
    for key in ("air_temp_c", "rh_percent", "pressure_hpa", "wind_avg_m_per_s"):
        if key not in ambient_raw:
            raise KeyError(f"[agriculture.ambient].{key} is missing from site.toml.")

    # [agriculture.calibration] required keys.
    cal_raw = acfg["calibration"]
    for key in ("sensor_calibration_id", "calibration_date_utc", "camera_model"):
        if key not in cal_raw:
            raise KeyError(f"[agriculture.calibration].{key} is missing from site.toml.")

    return acfg


def _build_ambient(acfg: dict) -> AgAmbient:
    """Construct AgAmbient from [agriculture.ambient] values."""
    a = acfg["ambient"]
    return AgAmbient(
        air_temp_c=float(a["air_temp_c"]),
        rh_percent=float(a["rh_percent"]),
        pressure_hpa=float(a["pressure_hpa"]),
        wind_avg_m_per_s=float(a["wind_avg_m_per_s"]),
        wind_gust_m_per_s=(
            float(a["wind_gust_m_per_s"]) if "wind_gust_m_per_s" in a else None
        ),
        solar_irradiance_w_per_m2=(
            float(a["solar_irradiance_w_per_m2"])
            if "solar_irradiance_w_per_m2" in a
            else None
        ),
        solar_elevation_deg=(
            float(a["solar_elevation_deg"]) if "solar_elevation_deg" in a else None
        ),
    )


def _build_field_context(acfg: dict) -> AgFieldContext:
    """Construct AgFieldContext from [agriculture.field_context] values."""
    fc = acfg["field_context"]

    # planting_date_utc may arrive as a TOML date object or an ISO 8601 string.
    planting_date_raw = fc.get("planting_date_utc")
    planting_date: date | None = None
    if planting_date_raw is not None:
        if isinstance(planting_date_raw, date):
            planting_date = planting_date_raw
        else:
            planting_date = date.fromisoformat(str(planting_date_raw))

    return AgFieldContext(
        crop_type=str(fc["crop_type"]),
        growth_stage_bbch=(
            int(fc["growth_stage_bbch"]) if "growth_stage_bbch" in fc else None
        ),
        growth_stage_label=(
            str(fc["growth_stage_label"]) if "growth_stage_label" in fc else None
        ),
        planting_date_utc=planting_date,
        field_acres=(
            float(fc["field_acres"]) if "field_acres" in fc else None
        ),
        irrigation_type=(
            str(fc["irrigation_type"]) if "irrigation_type" in fc else None
        ),
    )


def _build_calibration(acfg: dict) -> dict:
    """Build calibration dict from [agriculture.calibration]; all keys pass through."""
    cal = dict(acfg["calibration"])

    # Modality-specific calibration keys: for multispectral the contract requires
    # panel_reflectance_image_path, panel_reflectance_values, etc.
    # We fold in optional keys from the modality sub-block so the extractor's
    # __post_init__ validation can find them in the calibration dict.
    modality: str = acfg["modality"]
    if modality == "multispectral":
        ms = acfg.get("multispectral", {})
        cal.setdefault("panel_reflectance_image_path", ms.get("panel_reflectance_image_path"))
        cal.setdefault("panel_reflectance_values", ms.get("panel_reflectance_values"))
        cal.setdefault("panel_capture_timestamp_utc", ms.get("panel_capture_timestamp_utc"))
        cal.setdefault("dls_irradiance_w_per_m2_per_band", ms.get("dls_irradiance_w_per_m2_per_band"))
    elif modality == "hyperspectral":
        hs = acfg.get("hyperspectral", {})
        cal.setdefault("wavelength_cal_id", hs.get("wavelength_cal_id", ""))
        cal.setdefault("wavelength_rmse_nm", hs.get("wavelength_rmse_nm", 0.0))
        cal.setdefault("panel_reflectance_cube_path", hs.get("panel_reflectance_cube_path"))
    elif modality == "rgb":
        rgb = acfg.get("rgb", {})
        cal.setdefault("focal_length_mm", rgb.get("focal_length_mm"))

    return cal


# ---------------------------------------------------------------------------
# Tenant / data_classification cross-checks
# ---------------------------------------------------------------------------


def _cross_check(label: str, toml_val: str, provenance_val: str) -> None:
    """Raise hard on any mismatch between site.toml and extraction provenance."""
    if str(toml_val) != str(provenance_val):
        raise ValueError(
            f"Tenant isolation violation: site.toml [agriculture].{label}={toml_val!r} "
            f"does not match extraction.provenance['{label}']={provenance_val!r}. "
            "Aborting — do not mix tenant/site/mission data."
        )


def _data_classification_cross_check(toml_val: str, extraction_val: str) -> None:
    """Raise hard when data_classification in site.toml disagrees with extraction."""
    if str(toml_val) != str(extraction_val):
        raise ValueError(
            f"Data classification mismatch: site.toml={toml_val!r} vs "
            f"extraction={extraction_val!r}. "
            "The operator must own a single explicit data_classification for the mission. "
            "Aborting — do not mix data classification contexts."
        )


# ---------------------------------------------------------------------------
# Publishability
# ---------------------------------------------------------------------------


def _build_unpublishable_reasons(
    detections: list[AgricultureDetection],
    seen_extractor_versions: set[str],
    union_quality_flags: set[str],
    any_blocking_gate_fired: bool,
    total_extractions: int,
) -> list[str]:
    """Build ordered list of reasons this run must not be sent to the customer.

    NOTE: ``data_classification = "farmer_confidential"`` is the DEFAULT,
    NORMAL state for ag missions and does NOT appear here as an unpublishable
    reason. Only scaffold-tag and blocking-quality-flag checks gate
    publishability. Cross-tenant aggregation rules (which would gate on
    data_classification) are out of scope for this module.
    """
    reasons: list[str] = []

    # Non-prod model versions (dedupe by mv string, matching substation pattern).
    seen_non_prod_mv: set[str] = set()
    for d in detections:
        mv = d.model_version
        if not _is_publishable_model_version(mv) and mv not in seen_non_prod_mv:
            seen_non_prod_mv.add(mv)
            reasons.append(f"scaffold model_version: {mv}")

    # Non-prod extractor versions seen across all yields.
    for ev in sorted(seen_extractor_versions):
        if not _is_publishable_extractor_version(ev):
            reasons.append(f"scaffold extractor_version: {ev}")

    # Blocking quality flags — fires regardless of detection count.
    if any_blocking_gate_fired:
        blocking_present = any(f in BLOCKING_FLAGS for f in union_quality_flags)
        if blocking_present:
            blocking_fired = sorted(f for f in union_quality_flags if f in BLOCKING_FLAGS)
            reasons.append(
                "blocking quality flag(s) present: " + ", ".join(blocking_fired)
            )

    # Zero extractions is itself a taint signal.
    if total_extractions == 0:
        reasons.append("Extractor yielded zero extractions — no data to publish.")

    return reasons


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def run(site_dir: Path, *, force: bool = False) -> dict:
    site_dir = site_dir.resolve()
    # Idempotency guard (working agreement #6 — audit log everything): refuse
    # to overwrite a prior run's summary unless force=True.
    _summary_idempotency_path = site_dir / "analysis" / "agriculture_summary.json"
    if _summary_idempotency_path.exists() and not force:
        raise FileExistsError(
            f"{_summary_idempotency_path} already exists from a prior run. "
            "Re-running would overwrite that audit evidence. Pass force=True "
            "(or --force on the CLI) to confirm, or rename/archive the "
            "analysis/ directory first."
        )
    cfg = _load_site_cfg(site_dir)
    acfg = _require_agriculture_cfg(cfg)

    modality: str = acfg["modality"]
    tenant_id: str = acfg["tenant_id"]
    site_id: str = acfg["site_id"]
    mission_id: str = acfg["mission_id"]
    field_name: str = acfg["field_name"]

    # Data classification up-front check.
    # Missing key defaults to "farmer_confidential" (the safe default — log info).
    # Invalid value raises hard.
    data_classification: str = acfg.get("data_classification", "")
    _data_classification_defaulted: bool = False
    if not data_classification:
        data_classification = "farmer_confidential"
        _data_classification_defaulted = True
        logger.info(
            "[agriculture].data_classification not set in site.toml; "
            "defaulting to 'farmer_confidential'. "
            "Set explicitly to suppress this message."
        )
    if data_classification not in _VALID_DATA_CLASSIFICATIONS:
        raise ValueError(
            f"[agriculture].data_classification={data_classification!r} is not valid. "
            f"Must be one of {sorted(_VALID_DATA_CLASSIFICATIONS)}."
        )

    _audit_common = dict(
        site_dir=site_dir,
        tenant_id=tenant_id,
        site_id=site_id,
        mission_id=mission_id,
        domain="agriculture",
        actor="tnv.agriculture.run",
    )

    _audit_emit(
        **_audit_common,
        event_type="pipeline.run_started",
        severity="info",
        details={
            "modality": modality,
            "data_classification": data_classification,
            "force": force,
        },
    )
    _emit_stewardship_mode_run(
        **_audit_common,
        details={
            "modality": modality,
            "data_classification": data_classification,
        },
    )

    if _data_classification_defaulted:
        _audit_emit(
            **_audit_common,
            event_type="data_classification.default_applied",
            severity="info",
            details={
                "defaulted_to": "farmer_confidential",
                "reason": "data_classification not set in site.toml",
            },
        )

    try:
        result = _run_agriculture_body(
            site_dir=site_dir,
            cfg=cfg,
            acfg=acfg,
            modality=modality,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            field_name=field_name,
            data_classification=data_classification,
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


def _run_agriculture_body(
    *,
    site_dir: Path,
    cfg: dict,
    acfg: dict,
    modality: str,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    field_name: str,
    data_classification: str,
    _audit_common: dict,
) -> dict:

    # Row geometry — resolve to absolute path when configured; log + degrade when missing.
    _row_geojson_cfg: str = acfg.get("row_geometry", {}).get("row_polygon_geojson", "")
    row_polygon_path: Path | None = None
    if _row_geojson_cfg:
        _resolved = (site_dir / _row_geojson_cfg).resolve()
        if _resolved.exists():
            row_polygon_path = _resolved
        else:
            logger.warning(
                "agriculture: configured row_polygon_geojson at %s does not exist; "
                "proceeding without row geometry",
                _resolved,
            )
    row_geometry_supplied: bool = row_polygon_path is not None

    # Build sub-records.
    ambient = _build_ambient(acfg)
    field_context = _build_field_context(acfg)
    calibration = _build_calibration(acfg)

    # Common kwargs passed to every extractor.
    _common_kwargs: dict = {
        "ambient": ambient,
        "field_context": field_context,
        "calibration": calibration,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "data_classification": data_classification,
    }

    # Modality dispatch.
    _input_path_summary: dict[str, str] = {}

    match modality:
        case "multispectral":
            ms = acfg["multispectral"]
            ortho_path = _resolve_path(ms["ortho_path"], site_dir)
            panel_path_raw = ms.get("panel_reflectance_image_path")
            panel_path = _resolve_path(panel_path_raw, site_dir) if panel_path_raw else None
            _input_path_summary = {
                "ortho_path": str(ortho_path),
                "panel_reflectance_image_path": str(panel_path) if panel_path else "(none)",
            }
            extractor_fn = extract_multispectral_ortho
            extractor_kwargs: dict = {
                **_common_kwargs,
                "ortho_path": ortho_path,
                "panel_reflectance_image_path": panel_path,
            }

        case "hyperspectral":
            hs = acfg["hyperspectral"]
            cube_path = _resolve_path(hs["cube_path"], site_dir)
            wavelength_cal_path = _resolve_path(hs["wavelength_cal_path"], site_dir)
            panel_cube_path_raw = hs.get("panel_reflectance_cube_path")
            panel_cube_path = (
                _resolve_path(panel_cube_path_raw, site_dir) if panel_cube_path_raw else None
            )
            _input_path_summary = {
                "cube_path": str(cube_path),
                "wavelength_cal_path": str(wavelength_cal_path),
                "panel_reflectance_cube_path": (
                    str(panel_cube_path) if panel_cube_path else "(none)"
                ),
            }
            extractor_fn = extract_hyperspectral_cube
            extractor_kwargs = {
                **_common_kwargs,
                "cube_path": cube_path,
                "wavelength_cal_path": wavelength_cal_path,
                "panel_reflectance_cube_path": panel_cube_path,
            }

        case "rgb":
            rgb = acfg["rgb"]
            ortho_path = _resolve_path(rgb["ortho_path"], site_dir)
            _input_path_summary = {"ortho_path": str(ortho_path)}
            extractor_fn = extract_rgb_ortho
            extractor_kwargs = {
                **_common_kwargs,
                "ortho_path": ortho_path,
            }

        case _:
            raise ValueError(f"Unsupported modality: {modality!r}")

    # Catch NotImplementedError raised before any yield (SDK stub, rasterio absent).
    try:
        extraction_iter = extractor_fn(**extractor_kwargs)
    except NotImplementedError as exc:
        raise NotImplementedError(
            f"Extractor for modality={modality!r} raised NotImplementedError "
            "before yielding any extraction. "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK / rasterio integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # Iterate the generator; accumulate detections and metadata.
    detections: list[AgricultureDetection] = []
    seen_extractor_versions: set[str] = set()
    seen_quality_flags: set[str] = set()
    seen_data_classifications: set[str] = set()
    total_extractions: int = 0
    any_blocking_gate_fired: bool = False

    try:
        for extraction in extraction_iter:
            # Tenant/site/mission cross-check per yield (defence-in-depth).
            _cross_check("tenant_id", tenant_id, extraction.provenance["tenant_id"])
            _cross_check("site_id", site_id, extraction.provenance["site_id"])
            _cross_check("mission_id", mission_id, extraction.provenance["mission_id"])

            # data_classification cross-check: operator must own the classification.
            _data_classification_cross_check(
                data_classification,
                extraction.provenance["data_classification"],
            )

            # Track extractor metadata across yields.
            ev = extraction.provenance.get("extractor_version", "")
            if ev:
                seen_extractor_versions.add(ev)
            seen_quality_flags.update(extraction.quality_flags)

            extraction_dc = extraction.provenance.get("data_classification", "")
            if extraction_dc:
                seen_data_classifications.add(extraction_dc)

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
                        "modality": modality,
                    },
                )

            # Audit: data_classification defaulted per-extraction (the upstream
            # extractor stamps from the operator's declared value; if it differs
            # it means the extractor defaulted internally — emit for monitoring).
            extraction_dc = extraction.provenance.get("data_classification", "")
            if extraction_dc and extraction_dc != data_classification:
                _audit_emit(
                    **_audit_common,
                    event_type="data_classification.default_applied",
                    severity="info",
                    details={
                        "declared_classification": data_classification,
                        "extraction_classification": extraction_dc,
                        "modality": modality,
                    },
                )

            total_extractions += 1

            # Run inference — do NOT wrap in try/except (ValueError = upstream bug).
            chunk_detections: list[AgricultureDetection] = detect(
                extraction, row_polygon_geojson=row_polygon_path
            )
            detections.extend(chunk_detections)

    except NotImplementedError as exc:
        # The extractor began iterating but hit NotImplementedError mid-stream.
        raise NotImplementedError(
            f"Extractor for modality={modality!r} raised NotImplementedError "
            f"while yielding (after {total_extractions} extraction(s)). "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK / rasterio integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # Determine publishability.
    unpublishable_reasons = _build_unpublishable_reasons(
        detections=detections,
        seen_extractor_versions=seen_extractor_versions,
        union_quality_flags=seen_quality_flags,
        any_blocking_gate_fired=any_blocking_gate_fired,
        total_extractions=total_extractions,
    )
    unpublishable = bool(unpublishable_reasons)

    # Audit: detection summary.
    by_head_key_audit: dict[str, int] = {}
    by_vigor_class_audit: dict[str, int] = {}
    for d in detections:
        by_head_key_audit[d.head_key] = by_head_key_audit.get(d.head_key, 0) + 1
        if d.vigor_class is not None:
            by_vigor_class_audit[d.vigor_class] = (
                by_vigor_class_audit.get(d.vigor_class, 0) + 1
            )

    _audit_emit(
        **_audit_common,
        event_type="detection.emitted",
        severity="info",
        details={
            "count": len(detections),
            "model_versions": sorted({d.model_version for d in detections}),
            "by_head_key": by_head_key_audit,
            "by_vigor_class": by_vigor_class_audit,
        },
    )

    if unpublishable:
        _audit_emit(
            **_audit_common,
            event_type="publishability.gate_fired",
            severity="warning",
            details={"unpublishable_reasons": unpublishable_reasons},
        )

    # Write analysis outputs.
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    detections_json_path = analysis_dir / "agriculture_detections.json"
    summary_json_path = analysis_dir / "agriculture_summary.json"

    detections_json_path.write_text(
        json.dumps([d.to_dict() for d in detections], indent=2),
        encoding="utf-8",
    )

    # Aggregate counts.
    by_head_key: dict[str, int] = {}
    by_vigor_class: dict[str, int] = {}
    by_weed_class: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_data_classification: dict[str, int] = {}
    total_plant_count: int = 0
    total_area_acres: float = 0.0

    for d in detections:
        by_head_key[d.head_key] = by_head_key.get(d.head_key, 0) + 1

        if d.vigor_class is not None:
            by_vigor_class[d.vigor_class] = by_vigor_class.get(d.vigor_class, 0) + 1

        if d.weed_class is not None:
            by_weed_class[d.weed_class] = by_weed_class.get(d.weed_class, 0) + 1

        sev_key = d.severity if d.severity is not None else "none"
        by_severity[sev_key] = by_severity.get(sev_key, 0) + 1

        by_data_classification[d.data_classification] = (
            by_data_classification.get(d.data_classification, 0) + 1
        )

        if d.plant_count is not None:
            total_plant_count += d.plant_count

        if d.area_acres is not None:
            total_area_acres += d.area_acres

    # Registry: all heads, regardless of which were used this run.
    model_versions_would_have_used = {
        head: str(MODEL_VERSION_REGISTRY[head]) for head in MODEL_VERSION_REGISTRY
    }

    completed_at = datetime.now(timezone.utc).isoformat()

    # Pull field context metadata for the summary.
    fc_cfg = acfg.get("field_context", {})
    crop_type: str = fc_cfg.get("crop_type", "")
    growth_stage_bbch = fc_cfg.get("growth_stage_bbch")
    growth_stage_label = fc_cfg.get("growth_stage_label")

    summary = {
        "detection_count": len(detections),
        "total_extractions": total_extractions,
        "any_blocking_gate_fired": any_blocking_gate_fired,
        "modality": modality,
        "by_head_key": by_head_key,
        "by_vigor_class": by_vigor_class,
        "by_weed_class": by_weed_class,
        "by_severity": by_severity,
        "by_data_classification": by_data_classification,
        "total_plant_count": total_plant_count,
        "total_area_acres_scanned": round(total_area_acres, 4),
        "extractor_versions": sorted(seen_extractor_versions),
        "model_versions": sorted({d.model_version for d in detections}),
        "model_versions_would_have_used": model_versions_would_have_used,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "field_name": field_name,
        "crop_type": crop_type,
        "growth_stage_bbch": growth_stage_bbch,
        "growth_stage_label": growth_stage_label,
        "unpublishable": unpublishable,
        "unpublishable_reasons": unpublishable_reasons,
        "quality_flags": sorted(seen_quality_flags),
        "row_geometry_supplied": row_geometry_supplied,
        "completed_at_utc": completed_at,
    }
    summary_json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Export punchlist — route to deliverable_unpublishable/ when scaffold/gated.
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
    # solar and substation passed it, agriculture did not.
    exports = agriculture_punchlist.export_all(
        detections,
        export_dir,
        short_id=short_id,
        site_name=site_name,
        site_toml=cfg,
        site_dir=site_dir,
    )

    # Emit deliverable.written for each exported file.
    _pub_flag = "unpublishable" if unpublishable else "publishable"
    for _export_key, _export_path in exports.items():
        _audit_emit(
            **_audit_common,
            event_type="deliverable.written",
            severity="info",
            details={
                "path": str(_export_path),
                "publishable_or_unpublishable": _pub_flag,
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
            f"Completed at  : {completed_at}\n"
            f"Site dir      : {site_dir}\n"
            f"Tenant ID     : {tenant_id}\n"
            f"Site ID       : {site_id}\n"
            f"Mission ID    : {mission_id}\n"
            f"Field name    : {field_name}\n"
            f"Modality      : {modality}\n",
            encoding="utf-8",
        )

    return {
        "detections_json": str(detections_json_path),
        "summary_json": str(summary_json_path),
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
            f"usage: {resolve_prog('python -m tnv.agriculture')} <site_dir> [--force]"
        )
        return 0
    force = False
    if "--force" in args:
        force = True
        args.remove("--force")
    if len(args) != 1:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.agriculture')} <site_dir> [--force]",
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
