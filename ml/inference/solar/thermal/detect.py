from __future__ import annotations

"""
Orchestrator: ``detect(extraction) -> list[SolarDetection]``.

This is the *only* function ``backend`` (and the next-pass ``tnv/detect.py``)
should call to run solar PV thermal inference. It mirrors the post-fix
methane orchestrator and:

  1. Refuses to process extractions that carry a blocking quality flag.
  2. Enforces tenant isolation (working agreement #2) by raising if the
     provenance dict is missing tenant/mission/site identifiers.
  3. Resolves the registry-pinned ``model_version`` string for each head.
  4. Calls the heads in order:
       a. ``HotspotUNet.predict``       — segmentation, ΔT + coarse hint
       b. ``PatternClassifier.predict`` — second-stage hint refinement
                                          on the hotspot output
       c. ``SoilingDetector.predict``   — independent broad-warm-region run
  5. Each head call is wrapped in ``try / except Exception`` (logged with
     full context, returns ``[]`` for that head). A ``ValueError`` from the
     upstream tenant-isolation guard MUST surface — it is a programming
     error, not a runtime condition.
  6. Concatenates and returns the surviving detections.

Heads are constructed lazily and memoised at module scope. Heavy imports
(torch, scipy, skimage, rasterio) stay off the critical path until the
orchestrator is actually called.
"""

import copy
import logging
import threading
from typing import Any, Optional

from thermography.extract.solar.contract import SolarThermalExtraction

from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY
from ml.inference.solar.thermal.record import SolarDetection


logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Lazy singleton head cache                                                    #
# --------------------------------------------------------------------------- #


_HEADS: dict[str, Any] = {}
_HEADS_LOCK = threading.Lock()


def _construct_head(head_key: str) -> Any:
    """Build a head for ``head_key``. No caching, no locking — caller's job."""
    if head_key == "hotspot":
        from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet

        return HotspotUNet()
    if head_key == "pattern":
        from ml.inference.solar.thermal.models.pattern_classifier import (
            PatternClassifier,
        )

        return PatternClassifier()
    if head_key == "soiling":
        from ml.inference.solar.thermal.models.soiling_detector import (
            SoilingDetector,
        )

        return SoilingDetector()
    raise ValueError(
        f"unsupported head_key for solar thermal detection: {head_key!r}"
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
# Model-version combination helper                                             #
# --------------------------------------------------------------------------- #


def _combine_model_versions(
    originating: str, refining: Optional[str]
) -> str:
    """Combine originating + refining model_version into a single string.

    Returns ``f"{originating}+refine:{refining}"`` if ``refining`` is set,
    else ``originating`` unchanged. This is the only deviation from the
    canonical ``"<name>-<semver>-<stage>"`` format; downstream scaffold-stage
    parsers must split on ``"+"`` and check the originating (left) component
    for stage gating.
    """
    if refining is None or not refining.strip():
        return originating
    return f"{originating}+refine:{refining}"


# --------------------------------------------------------------------------- #
# Public entry point                                                           #
# --------------------------------------------------------------------------- #


def detect(extraction: SolarThermalExtraction) -> list[SolarDetection]:
    """Run solar PV thermal inference on a single ``SolarThermalExtraction``.

    Returns an empty list (never raises) if:
      - the extraction carries a blocking quality flag, OR
      - all head calls raise (each is logged with full context).

    Raises ``ValueError`` only when tenant/mission/site identifiers are
    missing from ``extraction.provenance`` — a programming error upstream
    (working agreement #2 — tenant isolation non-negotiable).
    """
    # 1. Tenant-isolation guard FIRST (working agreement #2 — non-negotiable).
    #    A programming-error extraction (missing tenant/mission/site) MUST
    #    raise even when the same extraction also carries a blocking quality
    #    flag; otherwise the ValueError gets silently swallowed as ``[]`` by
    #    the quality gate and the upstream bug never surfaces.
    tenant_id = extraction.provenance.get("tenant_id")
    mission_id = extraction.provenance.get("mission_id")
    site_id = extraction.provenance.get("site_id")
    for name, val in (
        ("tenant_id", tenant_id),
        ("mission_id", mission_id),
        ("site_id", site_id),
    ):
        if val is None or not isinstance(val, str) or not val.strip():
            raise ValueError(
                f"extraction.provenance.{name} is mandatory and must be a "
                f"non-empty string (got {val!r}) — working agreement #2"
            )

    # 2. Quality gate (after the guard — programming errors still surface
    #    even on frames that would otherwise be blocked by quality).
    if extraction.has_blocking_quality_issue():
        logger.warning(
            "Skipping solar thermal detect: blocking quality flag present",
            extra={
                "flags": list(extraction.quality_flags),
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "source_type": extraction.source_type,
            },
        )
        return []

    # 3. Resolve registry-pinned model versions for each head.
    try:
        hotspot_mv = str(MODEL_VERSION_REGISTRY["hotspot"])
        pattern_mv = str(MODEL_VERSION_REGISTRY["pattern"])
        soiling_mv = str(MODEL_VERSION_REGISTRY["soiling"])
    except KeyError as exc:
        raise ValueError(
            "MODEL_VERSION_REGISTRY missing a required solar head key: "
            f"{exc!s}"
        ) from exc

    # 4. Build per-head extraction_provenance copies with model_version
    #    stamped in. Each head receives its OWN copy so a head cannot mutate
    #    another head's provenance dict in flight.
    def _provenance_for(model_version: str) -> dict:
        p = copy.deepcopy(extraction.provenance)
        p["model_version"] = model_version
        return p

    # Source-type-specific spatial-context fields.
    source_type = extraction.source_type
    geotransform = extraction.geotransform
    crs = extraction.crs
    gsd = extraction.gsd_m_per_px
    capture_pose = extraction.capture_pose
    temp_array = extraction.data

    aggregate: list[SolarDetection] = []

    # 5a. Hotspot head.
    hotspot_detections: list[SolarDetection] = []
    try:
        hotspot_head = _get_head("hotspot")
        hotspot_detections = hotspot_head.predict(
            temp_array,
            geotransform,
            crs,
            gsd,
            _provenance_for(hotspot_mv),
            tenant_id=tenant_id,
            mission_id=mission_id,
            site_id=site_id,
            model_version=hotspot_mv,
            source_type=source_type,
            capture_pose=capture_pose,
        )
    except Exception:
        logger.exception(
            "solar hotspot head raised; continuing with empty hotspot result",
            extra={
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "model_version": hotspot_mv,
                "source_type": source_type,
            },
        )
        hotspot_detections = []

    # 5b. Pattern classifier — refinement mode on the hotspot output.
    if hotspot_detections:
        try:
            pattern_head = _get_head("pattern")
            hotspot_detections = pattern_head.predict(
                hotspot_detections,
                temp_array,
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=pattern_mv,
                mode="refinement",
            )
        except Exception:
            logger.exception(
                "solar pattern classifier raised; keeping un-refined hotspot "
                "detections",
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "model_version": pattern_mv,
                },
            )
            # Fall through with un-refined hotspot_detections.

    aggregate.extend(hotspot_detections)

    # 5c. Soiling head — independent of hotspot output.
    try:
        soiling_head = _get_head("soiling")
        soiling_detections = soiling_head.predict(
            temp_array,
            geotransform,
            crs,
            gsd,
            _provenance_for(soiling_mv),
            tenant_id=tenant_id,
            mission_id=mission_id,
            site_id=site_id,
            model_version=soiling_mv,
            source_type=source_type,
            capture_pose=capture_pose,
        )
    except Exception:
        logger.exception(
            "solar soiling head raised; continuing without soiling results",
            extra={
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "model_version": soiling_mv,
                "source_type": source_type,
            },
        )
        soiling_detections = []

    aggregate.extend(soiling_detections)

    return aggregate


__all__ = ["detect", "_combine_model_versions"]
