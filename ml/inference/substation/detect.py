from __future__ import annotations

"""
Orchestrator: ``detect(extraction) -> list[SubstationDetection]``.

This is the *only* function ``backend`` (and ``tnv/substation.py``) should
call to run substation inference. It mirrors the post-fix solar
orchestrator and:

  1. Tenant-isolation guard FIRST — raises ``ValueError`` if
     ``extraction.provenance`` is missing tenant / mission / site IDs.
     Working agreement #2 takes precedence over any quality short-circuit;
     a programming-error extraction must surface even if it would
     otherwise be quality-gated. Carry-over from the solar M2 lesson.
  2. Quality gate — ``if extraction.has_blocking_quality_issue(): return []``
     (logged). Runs AFTER the tenant guard so missing IDs are never
     silently swallowed.
  3. Resolves the registry-pinned ``model_version`` string for each head.
  4. Dispatches on ``extraction.modality``:
       * ``thermal_radiometric`` -> component_classifier -> thermal_anomaly
         (the thermal head consumes the component head's output for the
         two-pass ε correction and NETA Table 100.18 ΔT tiering).
       * ``uv_corona``           -> corona_detector only.
       * ``visual_rgb``          -> vegetation_encroachment +
         component_classifier (the latter tags WHERE the encroachment is;
         the two are emitted as SEPARATE records — they are not merged).
  5. Each head call is wrapped in ``try / except Exception`` (logged with
     full context, returns ``[]`` for that head). A ``ValueError`` from
     the tenant-isolation guard MUST surface — it is a programming error,
     not a runtime condition (the outer guard runs BEFORE the per-head
     try/except).
  6. Heads stamp ``head_key``, ``tenant_id`` / ``mission_id`` / ``site_id``,
     ``nerc_cip_classification``, ``model_version``, and the deep-copied
     ``extraction_provenance`` (with ``model_version`` filled in) on every
     record via REQUIRED keyword-only arguments — no ``"PLACEHOLDER"``
     fallback (carry-over from solar M5 lesson).

Heads are constructed lazily and memoised at module scope. Heavy imports
(torch, scipy, skimage, rasterio) stay off the critical path until the
orchestrator is actually called.
"""

import copy
import logging
import threading
from typing import Any

from thermography.extract.substation import SubstationExtraction

from ml.inference.substation._version import MODEL_VERSION_REGISTRY
from ml.inference.substation.record import SubstationDetection


logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Lazy singleton head cache                                                    #
# --------------------------------------------------------------------------- #


_HEADS: dict[str, Any] = {}
_HEADS_LOCK = threading.Lock()


def _construct_head(head_key: str) -> Any:
    """Build a head for ``head_key``. No caching, no locking — caller's job."""
    if head_key == "component":
        from ml.inference.substation.models.component_classifier import (
            ComponentClassifier,
        )

        return ComponentClassifier()
    if head_key == "thermal_anomaly":
        from ml.inference.substation.models.thermal_anomaly_detector import (
            ThermalAnomalyDetector,
        )

        return ThermalAnomalyDetector()
    if head_key == "corona":
        from ml.inference.substation.models.corona_detector import (
            CoronaDetector,
        )

        return CoronaDetector()
    if head_key == "vegetation":
        from ml.inference.substation.models.vegetation_encroachment import (
            VegetationEncroachmentDetector,
        )

        return VegetationEncroachmentDetector()
    raise ValueError(
        f"unsupported head_key for substation detection: {head_key!r}"
    )


def _get_head(head_key: str) -> Any:
    """Return the cached head for ``head_key``, constructing it on first call.

    Thread-safe via double-checked locking. The first cache check avoids the
    lock on the common hot path; the lock then ensures concurrent first-time
    callers don't construct duplicate heads or partially-initialised state.
    """
    head = _HEADS.get(head_key)
    if head is not None:
        return head
    with _HEADS_LOCK:
        head = _HEADS.get(head_key)
        if head is not None:
            return head
        head = _construct_head(head_key)
        _HEADS[head_key] = head
        return head


# --------------------------------------------------------------------------- #
# Provenance helper                                                            #
# --------------------------------------------------------------------------- #


def _provenance_for(extraction: SubstationExtraction, model_version: str) -> dict:
    """Deep-copy extraction.provenance and stamp the head's model_version.

    Each head receives its OWN copy so a head cannot mutate another head's
    provenance dict in flight. The deep-copy is mandatory because the
    extraction-side ``setdefault`` snapshot only protected the FIRST-pass
    provenance from caller mutation; subsequent head reads still need a
    clean independent dict.
    """
    p = copy.deepcopy(extraction.provenance)
    p["model_version"] = model_version
    return p


# --------------------------------------------------------------------------- #
# Extraction-side scalar lookups                                                #
# --------------------------------------------------------------------------- #


def _resolve_assumed_emissivity(extraction: SubstationExtraction) -> float | None:
    """Pull the assumed-ε scalar the extractor applied at inversion time.

    The thermography contract records the assumption in two places:

      1. ``extraction.calibration["assumed_emissivity_value"]`` — the
         direct numeric ε if the extractor surfaced it explicitly.
      2. ``extraction.provenance["extractor_params"]["assumed_emissivity_value"]``
         — the indirect record from the per-mission default-emissivity
         resolver (``DEFAULT_UNIFORM_EMISSIVITY`` keyed by
         ``calibration["assumed_emissivity_table_id"]``).

    We check (1) first, then (2). Returning ``None`` is acceptable — the
    thermal head skips the two-pass correction with a warning.
    """
    cal = getattr(extraction, "calibration", {}) or {}
    val = cal.get("assumed_emissivity_value")
    if val is not None:
        return float(val)
    prov = getattr(extraction, "provenance", {}) or {}
    params = prov.get("extractor_params", {}) or {}
    if isinstance(params, dict):
        val = params.get("assumed_emissivity_value")
        if val is not None:
            return float(val)
    return None


# --------------------------------------------------------------------------- #
# Public entry point                                                           #
# --------------------------------------------------------------------------- #


def detect(extraction: SubstationExtraction) -> list[SubstationDetection]:
    """Run substation inference on a single ``SubstationExtraction``.

    Returns an empty list (never raises) if:
      - the extraction carries a blocking quality flag, OR
      - all head calls raise (each is logged with full context).

    Raises ``ValueError`` only when tenant / mission / site IDs are
    missing from ``extraction.provenance`` OR when the NERC CIP
    classification on ``extraction.provenance`` is not one of
    ``"BCSI" / "CEII" / "public" / "unknown"`` — both are programming
    errors upstream (working agreements #2 + the substation NERC CIP
    overlay).
    """
    # 1. Tenant-isolation guard FIRST (working agreement #2 — non-negotiable).
    #    A programming-error extraction (missing tenant/mission/site) MUST
    #    raise even when the same extraction also carries a blocking
    #    quality flag; otherwise the ValueError gets silently swallowed
    #    as ``[]`` by the quality gate and the upstream bug never
    #    surfaces. Carry-over from the solar M2 lesson.
    tenant_id = extraction.provenance.get("tenant_id")
    mission_id = extraction.provenance.get("mission_id")
    site_id = extraction.provenance.get("site_id")
    nerc_cip = extraction.provenance.get("nerc_cip_classification")
    for name, val in (
        ("tenant_id", tenant_id),
        ("mission_id", mission_id),
        ("site_id", site_id),
    ):
        if not isinstance(val, str) or not val.strip():
            raise ValueError(
                f"extraction.provenance.{name} is mandatory and must be a "
                f"non-empty string (got {val!r}) — working agreement #2"
            )
    if nerc_cip not in ("BCSI", "CEII", "public", "unknown"):
        raise ValueError(
            "extraction.provenance.nerc_cip_classification must be one of "
            f"BCSI/CEII/public/unknown, got {nerc_cip!r}"
        )

    # 2. Extract bay / voltage scalars from load_context + capture_pose.
    load_context = extraction.load_context
    capture_pose = extraction.capture_pose
    ambient = extraction.ambient
    modality = extraction.modality

    bay_id = str(getattr(load_context, "bay_id", "") or "")
    bay_name = getattr(capture_pose, "bay_name", None)
    voltage_level_kv = float(getattr(load_context, "voltage_level_kv", 0.0))

    # 3. Quality gate (after the guard — programming errors still surface
    #    even on frames that would otherwise be blocked by quality).
    if extraction.has_blocking_quality_issue():
        logger.warning(
            "Skipping substation detect: blocking quality flag present",
            extra={
                "flags": list(extraction.quality_flags),
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "modality": modality,
            },
        )
        return []

    # 4. Resolve registry-pinned model versions for each head.
    try:
        component_mv = str(MODEL_VERSION_REGISTRY["component"])
        thermal_mv = str(MODEL_VERSION_REGISTRY["thermal_anomaly"])
        corona_mv = str(MODEL_VERSION_REGISTRY["corona"])
        vegetation_mv = str(MODEL_VERSION_REGISTRY["vegetation"])
    except KeyError as exc:
        raise ValueError(
            "MODEL_VERSION_REGISTRY missing a required substation head key: "
            f"{exc!s}"
        ) from exc

    # 5. Modality dispatch.
    aggregate: list[SubstationDetection] = []

    if modality == "thermal_radiometric":
        # 5a. Component classifier on the thermal °C array.
        component_detections: list[SubstationDetection] = []
        try:
            component_head = _get_head("component")
            component_detections = component_head.predict(
                extraction.data,
                capture_pose,
                _provenance_for(extraction, component_mv),
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=component_mv,
                nerc_cip_classification=nerc_cip,
                bay_id=bay_id,
                bay_name=bay_name,
                voltage_level_kv=voltage_level_kv,
                modality="thermal_radiometric",
            )
        except Exception:
            logger.exception(
                "substation component classifier raised on thermal modality; "
                "continuing with empty component result",
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "model_version": component_mv,
                    "modality": modality,
                },
            )
            component_detections = []

        # 5b. Thermal anomaly detector — consumes the component output.
        thermal_detections: list[SubstationDetection] = []
        if component_detections:
            assumed_eps = _resolve_assumed_emissivity(extraction)
            try:
                thermal_head = _get_head("thermal_anomaly")
                thermal_detections = thermal_head.predict(
                    extraction.data,
                    capture_pose,
                    _provenance_for(extraction, thermal_mv),
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    model_version=thermal_mv,
                    nerc_cip_classification=nerc_cip,
                    bay_id=bay_id,
                    bay_name=bay_name,
                    voltage_level_kv=voltage_level_kv,
                    load_context=load_context,
                    ambient=ambient,
                    assumed_emissivity_value=assumed_eps,
                    component_detections=component_detections,
                )
            except Exception:
                logger.exception(
                    "substation thermal_anomaly detector raised; continuing "
                    "with empty thermal result (component_detections still "
                    "carried)",
                    extra={
                        "tenant_id": tenant_id,
                        "mission_id": mission_id,
                        "site_id": site_id,
                        "model_version": thermal_mv,
                        "modality": modality,
                    },
                )
                thermal_detections = []

        aggregate.extend(component_detections)
        aggregate.extend(thermal_detections)

    elif modality == "uv_corona":
        # 5c. Corona detector ONLY. No component / vegetation overlay; UV
        # imagery is degenerate for the other heads.
        try:
            corona_head = _get_head("corona")
            corona_detections = corona_head.predict(
                extraction.data,
                capture_pose,
                _provenance_for(extraction, corona_mv),
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=corona_mv,
                nerc_cip_classification=nerc_cip,
                bay_id=bay_id,
                bay_name=bay_name,
                voltage_level_kv=voltage_level_kv,
            )
        except Exception:
            logger.exception(
                "substation corona detector raised; continuing with empty "
                "corona result",
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "model_version": corona_mv,
                    "modality": modality,
                },
            )
            corona_detections = []

        aggregate.extend(corona_detections)

    elif modality == "visual_rgb":
        # 5d. Vegetation + component classifier (the latter to tag where
        # an encroachment lies — emitted as SEPARATE records, not merged).
        vegetation_detections: list[SubstationDetection] = []
        try:
            vegetation_head = _get_head("vegetation")
            vegetation_detections = vegetation_head.predict(
                extraction.data,
                capture_pose,
                _provenance_for(extraction, vegetation_mv),
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=vegetation_mv,
                nerc_cip_classification=nerc_cip,
                bay_id=bay_id,
                bay_name=bay_name,
                voltage_level_kv=voltage_level_kv,
            )
        except Exception:
            logger.exception(
                "substation vegetation detector raised; continuing with "
                "empty vegetation result",
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "model_version": vegetation_mv,
                    "modality": modality,
                },
            )
            vegetation_detections = []

        component_detections_rgb: list[SubstationDetection] = []
        try:
            component_head = _get_head("component")
            component_detections_rgb = component_head.predict(
                extraction.data,
                capture_pose,
                _provenance_for(extraction, component_mv),
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=component_mv,
                nerc_cip_classification=nerc_cip,
                bay_id=bay_id,
                bay_name=bay_name,
                voltage_level_kv=voltage_level_kv,
                modality="visual_rgb",
            )
        except Exception:
            logger.exception(
                "substation component classifier raised on visual_rgb "
                "modality; continuing with empty component result",
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "model_version": component_mv,
                    "modality": modality,
                },
            )
            component_detections_rgb = []

        aggregate.extend(vegetation_detections)
        aggregate.extend(component_detections_rgb)

    else:
        logger.warning(
            "substation detect: unknown modality %r; returning []",
            modality,
        )
        return []

    return aggregate


__all__ = ["detect"]
