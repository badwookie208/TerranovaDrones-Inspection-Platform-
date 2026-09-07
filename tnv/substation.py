"""
Pipeline driver: reads a site directory, runs substation extraction -> inference ->
punchlist exports, and writes analysis/substation_detections.json +
analysis/substation_summary.json so downstream consumers can ingest results.

Inputs expected in <site_dir>/:
    site.toml                              - must contain a [substation] section
    raw sensor files                       - paths listed in site.toml
                                             [substation.<modality>]

Outputs written:
    analysis/substation_detections.json   - list of SubstationDetection dicts
    analysis/substation_summary.json      - aggregated summary
    deliverable/<short_id>-substation.*   - XLSX/KML/GeoJSON (publishable runs only)
    deliverable_unpublishable/            - same exports when scaffold/quality gate fired
    deliverable_unpublishable/README.txt  - explains why the run is unpublishable

NERC CIP publishability gate (substation-specific, stricter than methane/solar)
-------------------------------------------------------------------------------
Any record whose ``nerc_cip_classification`` is NOT exactly ``"public"`` blocks
customer delivery — this includes ``"BCSI"``, ``"CEII"``, AND ``"unknown"``.
Utility imagery that has not been explicitly cleared as public must not appear
in a deliverable. The operator MUST set ``nerc_cip_classification = "public"``
in site.toml [substation] if they intend to deliver results.

Run via the operator launcher (preferred):
    tnv substation <site_dir>

Or directly as a module (developer / debugging path):
    python -m tnv.substation <site_dir>
"""
from __future__ import annotations

import json
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from thermography.extract.substation import (
    SubstationAmbient,
    SubstationLoadContext,
    extract_thermal_frame,
    extract_thermal_ortho,
    extract_uv_frame,
    extract_rgb_frame,
    BLOCKING_FLAGS,
)
from ml.inference.substation import detect, SubstationDetection, MODEL_VERSION_REGISTRY
from thermography.extract.substation.thermal import ThermalExtractionParams

from .preflight import enforce_preflight_gate

from . import substation_punchlist
from .audit_log import emit as _audit_emit


# ---------------------------------------------------------------------------
# Publishability allow-lists — deny by default; be explicit when promoting.
# ---------------------------------------------------------------------------

# Only model versions ending in one of these suffixes reach the customer.
PUBLISHABLE_STAGE_SUFFIXES = ("-prod",)

# Only extractor versions ending in one of these suffixes are considered production.
PUBLISHABLE_EXTRACTOR_SUFFIXES = ("-prod",)

# Allowed NERC CIP classifications for the [substation] block.
_VALID_NERC_CIP_CLASSIFICATIONS: frozenset[str] = frozenset(
    {"BCSI", "CEII", "public", "unknown"}
)

# Modalities supported by this pipeline.
_VALID_MODALITIES: frozenset[str] = frozenset(
    {"thermal_radiometric", "uv_corona", "visual_rgb"}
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


from tnv.errors import OperatorFacingError


def _require_substation_cfg(cfg: dict) -> dict:
    """Validate the [substation] block and the per-modality sub-block.

    Returns the [substation] sub-dict. Raises KeyError with a descriptive path
    on any missing required key.
    """
    if "substation" not in cfg:
        # 🔴 OperatorFacingError: a GUI-created site never has this block (the
        # intake has no substation fields at all), so this is THE failure a
        # substation operator meets first. As a KeyError it read as
        # "This step didn't finish. Try again."
        raise OperatorFacingError(
            "This site is not set up as a substation inspection yet. The "
            "substation details (bay, voltage, camera and load settings) have "
            "to be added before it can run — see "
            "docs/operator/substation-bootstrap.md, or ask for the site to be "
            "scaffolded with `tnv wizard substation`.\n\n"
            "Technical detail: "
            "[substation] section is missing from site.toml. "
            "Required keys: modality, tenant_id, site_id, mission_id, "
            "voltage_level_kv, bay_id, nerc_cip_classification, "
            "[substation.ambient], [substation.load_context], "
            "[substation.calibration], and a [substation.<modality>] block."
        )

    scfg = cfg["substation"]

    # Top-level required scalar keys.
    for key in (
        "modality",
        "tenant_id",
        "site_id",
        "mission_id",
        "voltage_level_kv",
        "bay_id",
        "nerc_cip_classification",
    ):
        if key not in scfg:
            raise KeyError(f"[substation].{key} is missing from site.toml.")

    # Required sub-tables.
    for sub in ("ambient", "load_context", "calibration"):
        if sub not in scfg:
            raise KeyError(f"[substation.{sub}] table is missing from site.toml.")

    modality: str = scfg["modality"]

    if modality not in _VALID_MODALITIES:
        raise KeyError(
            f"[substation].modality={modality!r} is not valid. "
            f"Valid values: {sorted(_VALID_MODALITIES)}"
        )

    # Per-modality required path keys.
    _MODALITY_REQUIRED_PATHS: dict[str, list[str]] = {
        "thermal_radiometric": ["image_paths", "telemetry_path"],
        "uv_corona": ["video_path", "telemetry_path"],
        "visual_rgb": ["image_paths", "telemetry_path"],
    }

    if modality not in scfg:
        raise KeyError(
            f"[substation.{modality}] table is missing from site.toml. "
            f"Add it with: {', '.join(_MODALITY_REQUIRED_PATHS[modality])}"
        )

    for path_key in _MODALITY_REQUIRED_PATHS[modality]:
        if path_key not in scfg[modality]:
            raise KeyError(
                f"[substation.{modality}].{path_key} is missing from site.toml."
            )

    # Ambient sub-table required keys.
    ambient_raw = scfg["ambient"]
    for key in (
        "air_temp_c",
        "rh_percent",
        "pressure_hpa",
        "wind_avg_m_per_s",
    ):
        if key not in ambient_raw:
            raise KeyError(f"[substation.ambient].{key} is missing from site.toml.")

    # Load context sub-table required keys.
    lc_raw = scfg["load_context"]
    for key in ("load_percent", "inspection_load_class"):
        if key not in lc_raw:
            raise KeyError(
                f"[substation.load_context].{key} is missing from site.toml."
            )

    # Calibration sub-table required keys.
    cal_raw = scfg["calibration"]
    for key in ("sensor_calibration_id", "calibration_date_utc", "camera_model"):
        if key not in cal_raw:
            raise KeyError(
                f"[substation.calibration].{key} is missing from site.toml."
            )

    return scfg


def _build_ambient(scfg: dict) -> SubstationAmbient:
    """Construct SubstationAmbient from [substation.ambient] values."""
    a = scfg["ambient"]
    return SubstationAmbient(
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
    )


def _build_load_context(scfg: dict) -> SubstationLoadContext:
    """Construct SubstationLoadContext from [substation.load_context] values."""
    lc = scfg["load_context"]
    return SubstationLoadContext(
        voltage_level_kv=float(scfg["voltage_level_kv"]),
        bay_id=str(scfg["bay_id"]),
        inspection_load_class=str(lc["inspection_load_class"]),
        load_percent=float(lc["load_percent"]) if lc.get("load_percent") is not None else None,
        phase_a_current_a=(
            float(lc["phase_a_current_a"]) if "phase_a_current_a" in lc else None
        ),
        phase_b_current_a=(
            float(lc["phase_b_current_a"]) if "phase_b_current_a" in lc else None
        ),
        phase_c_current_a=(
            float(lc["phase_c_current_a"]) if "phase_c_current_a" in lc else None
        ),
    )


def _build_calibration(scfg: dict) -> dict:
    """Build calibration dict from [substation.calibration]; all keys pass through."""
    return dict(scfg["calibration"])


# ---------------------------------------------------------------------------
# Tenant/NERC CIP cross-checks
# ---------------------------------------------------------------------------


def _cross_check(label: str, toml_val: str, provenance_val: str) -> None:
    """Raise hard on any mismatch between site.toml and extraction provenance."""
    if str(toml_val) != str(provenance_val):
        raise ValueError(
            f"Tenant isolation violation: site.toml [substation].{label}={toml_val!r} "
            f"does not match extraction.provenance['{label}']={provenance_val!r}. "
            "Aborting — do not mix tenant/site/mission data."
        )


def _nerc_cip_cross_check(toml_val: str, extraction_val: str) -> None:
    """Raise hard when NERC CIP classification in site.toml disagrees with extraction."""
    if str(toml_val) != str(extraction_val):
        raise ValueError(
            f"NERC CIP classification mismatch: site.toml={toml_val!r} vs "
            f"extraction={extraction_val!r}. "
            "The operator must own a single explicit classification for the mission. "
            "Aborting — do not mix NERC CIP classification contexts."
        )


# ---------------------------------------------------------------------------
# Publishability
# ---------------------------------------------------------------------------


def _build_unpublishable_reasons(
    detections: list[SubstationDetection],
    seen_extractor_versions: set[str],
    seen_nerc_classifications: set[str],
    union_quality_flags: set[str],
    any_blocking_gate_fired: bool,
    total_extractions: int,
    head_outcomes: list[dict] | None = None,
) -> list[str]:
    reasons: list[str] = []

    # Non-prod model versions in actual detections (deduped by mv string).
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

    # NERC CIP gate — substation-specific, stricter than methane/solar.
    # Only "public" classification allows delivery. "BCSI", "CEII", and
    # "unknown" all block, because utility imagery must be explicitly cleared.
    non_public_classifications = sorted(
        c for c in seen_nerc_classifications if c != "public"
    )
    for classification in non_public_classifications:
        reasons.append(f"nerc_cip_blocks_publish: classification={classification}")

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

    # ...and so is zero DETECTIONS when no head ever completed. The sibling of
    # the check above, one layer down. `detect()` swallows head exceptions by
    # design so that one bad frame cannot abort a mission, which means a total
    # detector failure returns the same `[]` as a clean scan. Without this,
    # both produce `detection_count: 0` and an identical zero-row deliverable —
    # the difference between "we could not inspect this yard" and "this yard is
    # healthy". Publishing the first as the second is the exact claim this
    # platform must never make.
    #
    # Scoped to "not one head completed anywhere": a run where some frames
    # scanned cleanly is a real, if partial, inspection and is left to the
    # existing gates. Partial failures are still reported in the summary.
    if head_outcomes:
        ok = sum(1 for o in head_outcomes if o.get("status") == "ok")
        failed = sum(1 for o in head_outcomes if o.get("status") == "failed")
        if ok == 0 and failed > 0:
            heads = sorted({
                str(o.get("head")) for o in head_outcomes
                if o.get("status") == "failed"
            })
            reasons.append(
                "no detector head completed on any extraction — %d head "
                "call(s) raised across head(s): %s. A zero-finding result "
                "here means NOT INSPECTED, not fault-free."
                % (failed, ", ".join(heads))
            )

        # The likelier failure than an exception, and the one the 2026-09-07
        # rehearsal actually produced: every head call SUCCEEDS, but the
        # component classifier identifies no apparatus, so the thermal anomaly
        # head is never invoked on a single extraction. Nothing raises. The
        # run reports `detection_count: 0` and looks like a clean yard.
        #
        # It is not a clean yard. A substation flight that recognised no
        # apparatus anywhere did not inspect anything — and the component
        # classifier is trained on a third-party dataset it has never seen
        # this platform's imagery in, which is precisely how this arises.
        # A fault-free claim requires the fault detector to have RUN.
        thermal = next(
            (o for o in head_outcomes if o.get("head") == "thermal_anomaly"),
            None,
        )
        if thermal is not None:
            ran = sum(
                1 for o in head_outcomes
                if o.get("head") == "thermal_anomaly" and o.get("status") == "ok"
            )
            skipped = sum(
                1 for o in head_outcomes
                if o.get("head") == "thermal_anomaly"
                and o.get("status") == "skipped"
            )
            measured_nothing = sum(
                1 for o in head_outcomes
                if o.get("head") == "thermal_anomaly"
                and o.get("status") == "measured_nothing"
            )
            if ran == 0 and skipped > 0 and measured_nothing == 0:
                reasons.append(
                    "the thermal anomaly head never ran: skipped on all %d "
                    "extraction(s) because the component classifier "
                    "identified no apparatus. Zero findings here means "
                    "NOTHING WAS RECOGNISED, not that nothing is wrong."
                    % skipped
                )
            # The head DID run, on components it could not measure. This is
            # today's structural state, not a hypothetical: the inverse
            # projector does not exist, so `_polygon_pixel_bbox` returns None
            # for every component and the head emits nothing on any input.
            # "N components located, zero measured" is an inventory, not a
            # survey, and must never be delivered as one.
            if ran == 0 and measured_nothing > 0:
                reasons.append(
                    "the thermal anomaly head measured nothing on %d "
                    "extraction(s): components were located but none could "
                    "be measured. This run is an INVENTORY, not a thermal "
                    "survey — it carries no peak temperature, no ΔT and no "
                    "NETA severity for any component."
                    % measured_nothing
                )

    return reasons


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def run(site_dir: Path, *, force: bool = False) -> dict:
    site_dir = site_dir.resolve()
    # Idempotency guard (working agreement #6 — audit log everything): refuse
    # to overwrite a prior run's summary unless force=True.
    _summary_idempotency_path = site_dir / "analysis" / "substation_summary.json"
    if _summary_idempotency_path.exists() and not force:
        raise FileExistsError(
            f"{_summary_idempotency_path} already exists from a prior run. "
            "Re-running would overwrite that audit evidence. Pass force=True "
            "(or --force on the CLI) to confirm, or rename/archive the "
            "analysis/ directory first."
        )
    cfg = _load_site_cfg(site_dir)
    scfg = _require_substation_cfg(cfg)

    modality: str = scfg["modality"]
    tenant_id: str = scfg["tenant_id"]
    site_id: str = scfg["site_id"]
    mission_id: str = scfg["mission_id"]
    nerc_cip_classification: str = scfg["nerc_cip_classification"]

    _audit_common = dict(
        site_dir=site_dir,
        tenant_id=tenant_id,
        site_id=site_id,
        mission_id=mission_id,
        domain="substation",
        actor="tnv.substation.run",
    )

    # ⛔ The pre-flight gate, on the substation path at last.
    #
    # It has existed since the payload work landed and `tnv/analyze.py` was
    # its only caller -- the SOLAR pipeline. The failure it was written for
    # was the December 2025 Permian SUBSTATION sortie: 220 `_V.JPG`, zero
    # `_T.JPG`, payload never set to record thermal, nobody noticed until the
    # card was on a desk. The gate's own scoping function has always returned
    # True for a thermal_radiometric substation. Nothing on this path called
    # it, so the one vertical it was built for was the one it did not cover.
    #
    # Placed AFTER the audit identity is resolved and BEFORE `run_started`, so
    # a blocked run emits `preflight_gate_fired` and no `run_started` -- the
    # compliance log should not record a run that never began.
    enforce_preflight_gate(site_dir, cfg, audit_emit=_audit_emit)

    _audit_emit(
        **_audit_common,
        event_type="pipeline.run_started",
        severity="info",
        details={
            "modality": modality,
            "nerc_cip_classification": nerc_cip_classification,
            "force": force,
        },
    )

    try:
        result = _run_substation_body(
            site_dir=site_dir,
            cfg=cfg,
            scfg=scfg,
            modality=modality,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            nerc_cip_classification=nerc_cip_classification,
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


def _run_substation_body(
    *,
    site_dir: Path,
    cfg: dict,
    scfg: dict,
    modality: str,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    nerc_cip_classification: str,
    _audit_common: dict,
) -> dict:

    # NERC CIP up-front check — operator must be explicit; no defaulting.
    if nerc_cip_classification not in _VALID_NERC_CIP_CLASSIFICATIONS:
        raise ValueError(
            f"[substation].nerc_cip_classification={nerc_cip_classification!r} is "
            f"not valid. Must be one of {sorted(_VALID_NERC_CIP_CLASSIFICATIONS)}."
        )

    # Build sub-records.
    ambient = _build_ambient(scfg)
    load_context = _build_load_context(scfg)
    calibration = _build_calibration(scfg)

    # Common kwargs passed to every extractor.
    _common_kwargs: dict = {
        "ambient": ambient,
        "load_context": load_context,
        "calibration": calibration,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "nerc_cip_classification": nerc_cip_classification,
    }

    # Dispatch on modality.
    # extract_thermal_frame / extract_rgb_frame accept image_path (singular).
    # The site.toml stores image_paths (list); we pass the first entry so a
    # single file is the common case. Operators who need multi-directory
    # batching should set image_paths[0] to the directory containing all files;
    # the extractor's _iter_thermal_files / _iter_visual_files handles that.
    _input_path_summary: dict[str, str] = {}

    match modality:
        case "thermal_radiometric":
            tc = scfg["thermal_radiometric"]
            image_paths_raw: list = tc["image_paths"]
            telemetry_path = _resolve_path(tc["telemetry_path"], site_dir)
            # 🔴 NOTHING HERE EVER BUILT A PARAMS OBJECT, so every extractor
            # ran on `ThermalExtractionParams()` defaults and two operator
            # settings in [substation.calibration] were inert:
            #
            #   * `distance_to_target_m` stayed None, so no GSD could be
            #     derived and the geolocation path invented one from the
            #     altitude field -- positions ~20x out;
            #   * `assumed_emissivity_table_id` was replaced by the module
            #     default and then STAMPED BACK into the record, so a
            #     transformer-bay operator selecting 0.95 got 0.90 applied and
            #     0.90 written down. Self-consistent, and wrong.
            #
            # Both are the same missing wire, so both are fixed by adding it.
            _thermal_params = ThermalExtractionParams(
                **{
                    k: v for k, v in (
                        ("assumed_emissivity_table_id",
                         calibration.get("assumed_emissivity_table_id")),
                        ("distance_to_target_m",
                         calibration.get("distance_to_target_m")),
                        ("external_optics_transmission",
                         calibration.get("external_optics_transmission")),
                    )
                    # Omit anything absent so the dataclass default stands --
                    # passing None explicitly would override a real default.
                    if v is not None
                }
            )
            _input_path_summary = {
                "image_path": (
                    str(_resolve_path(image_paths_raw[0], site_dir))
                    if image_paths_raw else ""
                ),
                "telemetry_path": str(telemetry_path),
            }

            if "ortho_path" in tc:
                ortho_path = _resolve_path(tc["ortho_path"], site_dir)
                _input_path_summary["ortho_path"] = str(ortho_path)
                extractor_fn = extract_thermal_ortho
                extractor_kwargs: dict = {
                    **_common_kwargs,
                    "ortho_path": ortho_path,
                }
            else:
                image_path = (
                    _resolve_path(image_paths_raw[0], site_dir)
                    if image_paths_raw else Path(".")
                )
                extractor_fn = extract_thermal_frame
                extractor_kwargs = {
                    **_common_kwargs,
                    "image_path": image_path,
                    "telemetry_path": telemetry_path,
                    "params": _thermal_params,
                }

        case "uv_corona":
            uc = scfg["uv_corona"]
            video_path = _resolve_path(uc["video_path"], site_dir)
            telemetry_path = _resolve_path(uc["telemetry_path"], site_dir)
            _input_path_summary = {
                "video_path": str(video_path),
                "telemetry_path": str(telemetry_path),
            }
            extractor_fn = extract_uv_frame
            extractor_kwargs = {
                **_common_kwargs,
                "video_path": video_path,
                "telemetry_path": telemetry_path,
            }

        case "visual_rgb":
            rc = scfg["visual_rgb"]
            image_paths_raw = rc["image_paths"]
            telemetry_path = _resolve_path(rc["telemetry_path"], site_dir)
            image_path = (
                _resolve_path(image_paths_raw[0], site_dir)
                if image_paths_raw else Path(".")
            )
            _input_path_summary = {
                "image_path": str(image_path),
                "telemetry_path": str(telemetry_path),
            }
            extractor_fn = extract_rgb_frame
            extractor_kwargs = {
                **_common_kwargs,
                "image_path": image_path,
                "telemetry_path": telemetry_path,
            }

        case _:
            raise ValueError(f"Unsupported modality: {modality!r}")

    # Catch NotImplementedError raised before any yield (SDK stub, dispatch
    # failure, etc.).
    try:
        extraction_iter = extractor_fn(**extractor_kwargs)
    except NotImplementedError as exc:
        raise NotImplementedError(
            f"Extractor for modality={modality!r} raised NotImplementedError "
            "before yielding any extraction. "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # Iterate the generator; accumulate detections and metadata.
    detections: list[SubstationDetection] = []
    head_outcomes: list[dict] = []
    seen_extractor_versions: set[str] = set()
    seen_quality_flags: set[str] = set()
    seen_nerc_classifications: set[str] = set()
    total_extractions: int = 0
    any_blocking_gate_fired: bool = False

    # Radiometric inversion accumulators (PR β' of the SDK-shim arc).
    # Mission-level aggregation rather than per-frame — a 50k-frame
    # substation walk would produce 50k audit events if emitted per
    # frame; one event with per-vendor counts + a representative
    # Planck-constants sample + aggregated °C stats is queryable
    # without flooding the audit log.
    radiometric_vendor_counts: dict[str, int] = {}
    radiometric_planck_sample: dict | None = None
    radiometric_min_c: float = float("inf")
    radiometric_max_c: float = float("-inf")
    radiometric_mean_c_sum: float = 0.0
    radiometric_frames_with_stats: int = 0

    try:
        for extraction in extraction_iter:
            # Tenant/site/mission cross-check per yield (defence-in-depth).
            _cross_check("tenant_id", tenant_id, extraction.provenance["tenant_id"])
            _cross_check("site_id", site_id, extraction.provenance["site_id"])
            _cross_check("mission_id", mission_id, extraction.provenance["mission_id"])

            # NERC CIP cross-check: operator must own the classification.
            _nerc_cip_cross_check(
                nerc_cip_classification,
                extraction.provenance["nerc_cip_classification"],
            )

            # Track extractor metadata across yields.
            ev = extraction.provenance.get("extractor_version", "")
            if ev:
                seen_extractor_versions.add(ev)
            seen_quality_flags.update(extraction.quality_flags)

            extraction_nerc = extraction.provenance.get("nerc_cip_classification", "")
            if extraction_nerc:
                seen_nerc_classifications.add(extraction_nerc)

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

            # NERC CIP classification change audit — defence-in-depth.
            # In the current scaffold the orchestrator stamps nerc_cip_classification
            # from provenance (so this check never fires in practice), but the audit
            # log entry is the compliance defence-in-depth for any future drift.
            extraction_nerc_now = extraction.provenance.get("nerc_cip_classification", "")
            if (
                extraction_nerc_now
                and extraction_nerc_now != nerc_cip_classification
            ):
                _audit_emit(
                    **_audit_common,
                    event_type="nerc_cip.classification_change",
                    severity="critical",
                    details={
                        "expected_classification": nerc_cip_classification,
                        "observed_classification": extraction_nerc_now,
                        "modality": modality,
                    },
                )

            total_extractions += 1

            # Radiometric per-frame stats accumulation (PR β' of the
            # SDK-shim arc). Thermal-radiometric modality only — UV /
            # RGB extractions skip this branch.
            if modality == "thermal_radiometric":
                _extractor_params = extraction.provenance.get("extractor_params", {})
                _vendor = _extractor_params.get("vendor", "unknown")
                radiometric_vendor_counts[_vendor] = (
                    radiometric_vendor_counts.get(_vendor, 0) + 1
                )
                if radiometric_planck_sample is None:
                    radiometric_planck_sample = dict(
                        _extractor_params.get("planck_constants") or {}
                    )
                _arr = getattr(extraction, "data", None)
                if _arr is not None and hasattr(_arr, "min"):
                    try:
                        radiometric_min_c = min(radiometric_min_c, float(_arr.min()))
                        radiometric_max_c = max(radiometric_max_c, float(_arr.max()))
                        radiometric_mean_c_sum += float(_arr.mean())
                        radiometric_frames_with_stats += 1
                    except (ValueError, TypeError):
                        pass

            # Run inference — do NOT wrap in try/except (ValueError = upstream bug).
            # `outcomes` is an out-param: detect() swallows head exceptions, so
            # this is the only channel by which a total detector failure is
            # distinguishable downstream from a clean scan that found nothing.
            chunk_detections: list[SubstationDetection] = detect(
                extraction, outcomes=head_outcomes
            )
            detections.extend(chunk_detections)

    except NotImplementedError as exc:
        # The extractor began iterating but hit NotImplementedError mid-stream.
        raise NotImplementedError(
            f"Extractor for modality={modality!r} raised NotImplementedError "
            f"while yielding (after {total_extractions} extraction(s)). "
            f"Input paths: {_input_path_summary}. "
            "The vendor SDK integration is not yet implemented in this scaffold. "
            f"Original error: {exc}"
        ) from exc

    # Emit `extraction.radiometric_inverted` once per successful
    # thermal-radiometric run with mission-level aggregates. Skipped on
    # the NotImplementedError-mid-stream path (the except above re-raises,
    # so flow never reaches here) — only complete runs are logged.
    if modality == "thermal_radiometric" and total_extractions > 0:
        _audit_emit(
            **_audit_common,
            event_type="extraction.radiometric_inverted",
            severity="info",
            details={
                "frame_count": total_extractions,
                "vendor_counts": dict(radiometric_vendor_counts),
                "planck_constants_sample": dict(radiometric_planck_sample or {}),
                "per_pixel_stats": {
                    "min_c": (
                        radiometric_min_c
                        if radiometric_frames_with_stats else None
                    ),
                    "max_c": (
                        radiometric_max_c
                        if radiometric_frames_with_stats else None
                    ),
                    "mean_c": (
                        radiometric_mean_c_sum / radiometric_frames_with_stats
                        if radiometric_frames_with_stats else None
                    ),
                    "frames_with_stats": radiometric_frames_with_stats,
                },
                "formula_version": "flir-atm-via-flirpy-0.6",
            },
        )

    # Determine publishability.
    # Also accumulate NERC CIP classifications from actual detections.
    for d in detections:
        seen_nerc_classifications.add(d.nerc_cip_classification)

    unpublishable_reasons = _build_unpublishable_reasons(
        detections=detections,
        seen_extractor_versions=seen_extractor_versions,
        seen_nerc_classifications=seen_nerc_classifications,
        union_quality_flags=seen_quality_flags,
        any_blocking_gate_fired=any_blocking_gate_fired,
        total_extractions=total_extractions,
        head_outcomes=head_outcomes,
    )
    unpublishable = bool(unpublishable_reasons)

    # Audit: detection summary.
    by_component_class_audit: dict[str, int] = {}
    by_severity_tier_audit: dict[str, int] = {}
    for d in detections:
        by_component_class_audit[d.component_class] = (
            by_component_class_audit.get(d.component_class, 0) + 1
        )
        tier_k = d.severity_tier if d.severity_tier is not None else "unclassified"
        by_severity_tier_audit[tier_k] = by_severity_tier_audit.get(tier_k, 0) + 1

    _audit_emit(
        **_audit_common,
        event_type="detection.emitted",
        severity="info",
        details={
            "count": len(detections),
            "heads_completed": sum(
                1 for o in head_outcomes if o.get("status") == "ok"
            ),
            "heads_failed": sum(
                1 for o in head_outcomes if o.get("status") == "failed"
            ),
            "heads_skipped": sum(
                1 for o in head_outcomes if o.get("status") == "skipped"
            ),
            "model_versions": sorted({d.model_version for d in detections}),
            "by_component_class": by_component_class_audit,
            "by_severity_tier": by_severity_tier_audit,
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

    detections_json_path = analysis_dir / "substation_detections.json"
    summary_json_path = analysis_dir / "substation_summary.json"

    detections_json_path.write_text(
        json.dumps([d.to_dict() for d in detections], indent=2),
        encoding="utf-8",
    )

    # Aggregate counts.
    by_modality: dict[str, int] = {}
    by_head_key: dict[str, int] = {}
    by_component_class: dict[str, int] = {}
    by_severity_tier: dict[str, int] = {}
    by_nerc_cip: dict[str, int] = {}

    for d in detections:
        by_modality[d.modality] = by_modality.get(d.modality, 0) + 1
        by_head_key[d.head_key] = by_head_key.get(d.head_key, 0) + 1
        by_component_class[d.component_class] = (
            by_component_class.get(d.component_class, 0) + 1
        )
        tier_key = d.severity_tier if d.severity_tier is not None else "unclassified"
        by_severity_tier[tier_key] = by_severity_tier.get(tier_key, 0) + 1
        by_nerc_cip[d.nerc_cip_classification] = (
            by_nerc_cip.get(d.nerc_cip_classification, 0) + 1
        )

    # Registry: all heads, regardless of which were used this run.
    model_versions_would_have_used = {
        head: str(MODEL_VERSION_REGISTRY[head]) for head in MODEL_VERSION_REGISTRY
    }

    completed_at = datetime.now(timezone.utc).isoformat()

    # Roll the per-extraction head records up per head. `detection_count: 0`
    # is meaningless without this: it does not say whether anything looked.
    head_summary: dict[str, dict[str, int]] = {}
    for _o in head_outcomes:
        _h = str(_o.get("head"))
        _slot = head_summary.setdefault(_h, {"ok": 0, "failed": 0, "skipped": 0})
        _status = str(_o.get("status"))
        if _status in _slot:
            _slot[_status] += 1
    head_first_errors: dict[str, str] = {}
    for _o in head_outcomes:
        if _o.get("status") == "failed" and _o.get("error"):
            head_first_errors.setdefault(str(_o.get("head")), str(_o.get("error")))

    summary = {
        "detection_count": len(detections),
        "head_outcomes": {
            "by_head": head_summary,
            "completed": sum(v["ok"] for v in head_summary.values()),
            "failed": sum(v["failed"] for v in head_summary.values()),
            "skipped": sum(v["skipped"] for v in head_summary.values()),
            "first_error_per_head": head_first_errors,
        },
        "total_extractions": total_extractions,
        "any_blocking_gate_fired": any_blocking_gate_fired,
        "by_modality": by_modality,
        "by_head_key": by_head_key,
        "by_component_class": by_component_class,
        "by_severity_tier": by_severity_tier,
        "by_nerc_cip_classification": by_nerc_cip,
        "extractor_versions": sorted(seen_extractor_versions),
        "model_versions": sorted({d.model_version for d in detections}),
        "model_versions_would_have_used": model_versions_would_have_used,
        "tenant_id": tenant_id,
        "site_id": site_id,
        "mission_id": mission_id,
        "modality": modality,
        "unpublishable": unpublishable,
        "unpublishable_reasons": unpublishable_reasons,
        "quality_flags": sorted(seen_quality_flags),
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
    # 🔴 `site_toml` and `site_dir` were NEVER PASSED, so
    # `MaskingPolicy.from_site_toml({})` always returned the no-op policy and
    # the `[masking]` block documented in every substation site.toml was inert
    # config: uncommenting it changed nothing, and the `data.masked` audit
    # event was unreachable. Solar wires this at `tnv/analyze.py`; substation,
    # methane and agriculture all omitted it.
    #
    # ⚠️ This matters more here than anywhere else on the platform. Substation
    # imagery is BCSI / CEII-sensitive, and `[masking]`'s stated purpose in the
    # site.toml comment is deliveries to recipients NOT on the CIP-004-7
    # authorised-personnel list — the exact case where believing masking is on
    # while it is off is a disclosure.
    exports = substation_punchlist.export_all(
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
            f"Completed at: {completed_at}\n"
            f"Site dir    : {site_dir}\n"
            f"Tenant ID   : {tenant_id}\n"
            f"Site ID     : {site_id}\n"
            f"Mission ID  : {mission_id}\n"
            f"NERC CIP    : {nerc_cip_classification}\n",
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
            f"usage: {resolve_prog('python -m tnv.substation')} <site_dir> [--force]"
        )
        return 0
    force = False
    if "--force" in args:
        force = True
        args.remove("--force")
    if len(args) != 1:
        from tnv._cli_prog import resolve_prog
        print(
            f"usage: {resolve_prog('python -m tnv.substation')} <site_dir> [--force]",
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
