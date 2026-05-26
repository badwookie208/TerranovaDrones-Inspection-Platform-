from __future__ import annotations

"""
Orchestrator: ``detect(extraction) -> list[MethaneDetection]``.

This is the *only* function ``backend`` (and downstream ``tnv/methane.py``)
should call to run methane inference. It:

  1. Refuses to process extractions that carry a blocking quality flag.
  2. Enforces tenant isolation (working agreement #2) by raising if the
     provenance dict is missing tenant/mission/site identifiers.
  3. Resolves the registry-pinned ``model_version`` string for the
     extraction's sensor type.
  4. Dispatches to a sensor-specific head, passing tenant/mission/site/
     model_version as required keyword arguments. The head constructs
     ``MethaneDetection`` records with these values authoritatively; there is
     no post-call re-stamping and no ``"PLACEHOLDER"`` fallback in heads.
  5. Catches model exceptions so that one bad extraction can never take down
     the queue worker, logging full context for triage.

Heads are constructed lazily and memoized at module scope. They are PyTorch
``nn.Module`` instances or plain Python classes; the orchestrator does not care
which.
"""

import copy
import logging
import threading
from typing import Any

from thermography.extract.methane.contract import MethaneExtraction

from ml.inference.oil_gas.methane._version import MODEL_VERSION_REGISTRY
from ml.inference.oil_gas.methane.record import MethaneDetection


logger = logging.getLogger(__name__)


# Lazy singleton cache. We import head classes inside the constructor to keep
# the heavyweight torch / sklearn / skimage imports off the critical path when
# ``detect`` is imported but never called (e.g., by a thin scheduler worker
# that only reads the contract types).
_HEADS: dict[str, Any] = {}
_HEADS_LOCK = threading.Lock()


def _construct_head(sensor_type: str) -> Any:
    """Build a head for ``sensor_type``. No caching, no locking — caller's job."""
    if sensor_type == "ogi":
        from ml.inference.oil_gas.methane.models.ogi_plume_unet import (
            OgiPlumeUNet,
        )
        # Constructed with random weights; this is a scaffold. ``from_pretrained``
        # is the proper entry point once weights ship.
        return OgiPlumeUNet()
    if sensor_type == "tdlas":
        from ml.inference.oil_gas.methane.models.tdlas_plume_detector import (
            TdlasPlumeDetector,
        )
        return TdlasPlumeDetector()
    if sensor_type == "hyperspectral":
        # 70th-follow-up fix: switch from the rule-based predecessor class
        # to the per-pixel CNN that was promoted to 0.2.0-candidate per
        # ADR-0011, and load via from_pretrained(). The rule-based class
        # is preserved on disk for diagnostic comparison but is no longer
        # the operational head. Before this fix, detect.py was importing
        # the wrong class entirely — the trained CNN weights at
        # `hyperspectral_plume_detector-0.2.0-candidate.pt` were never
        # loaded by the orchestrator.
        from ml.inference.oil_gas.methane.models.hyperspectral_plume_detector_neural import (  # noqa: E501
            HyperspectralPlumeDetectorNeural,
        )
        try:
            return HyperspectralPlumeDetectorNeural.from_pretrained()
        except FileNotFoundError as e:
            logger.warning(
                "HyperspectralPlumeDetectorNeural.from_pretrained() "
                "failed: %s — falling back to random init (scaffold mode). "
                "Detection quality will be near-zero until weights ship.", e,
            )
            return HyperspectralPlumeDetectorNeural()
    raise ValueError(
        f"unsupported sensor_type for methane detection: {sensor_type!r}"
    )


def _get_head(sensor_type: str) -> Any:
    """Return the cached head for ``sensor_type``, constructing it on first call.

    Thread-safe via double-checked locking. The first cache check avoids the
    lock on the common hot path; the lock then ensures concurrent first-time
    callers don't construct duplicate heads or partially-initialised state.
    """
    head = _HEADS.get(sensor_type)
    if head is not None:
        return head
    with _HEADS_LOCK:
        head = _HEADS.get(sensor_type)
        if head is not None:
            return head
        head = _construct_head(sensor_type)
        _HEADS[sensor_type] = head
        return head


def detect(extraction: MethaneExtraction) -> list[MethaneDetection]:
    """Run methane-plume inference on a single ``MethaneExtraction``.

    Returns an empty list (never raises) if:

      - the extraction carries a blocking quality flag, OR
      - the head's ``predict`` raises an exception (logged with full context).

    Raises ``ValueError`` only when tenant/mission/site identifiers are missing
    from the extraction provenance — that is a programming error upstream
    (working agreement #2 — tenant isolation non-negotiable), not a runtime
    condition we should silently swallow.
    """
    # 1. Quality gate.
    if extraction.has_blocking_quality_issue():
        logger.warning(
            "Skipping methane detect: blocking quality flag present",
            extra={
                "flags": list(extraction.quality_flags),
                "tenant_id": extraction.provenance.get("tenant_id"),
                "mission_id": extraction.provenance.get("mission_id"),
                "site_id": extraction.provenance.get("site_id"),
                "sensor_type": extraction.sensor_type,
            },
        )
        return []

    # 2. Tenant-isolation guard.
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

    # 3. Resolve registry-pinned model version. Heads consume the canonical
    #    string form ("<name>-<semver>-<stage>"); MethaneDetection.model_version
    #    is typed str.
    try:
        model_version_entry = MODEL_VERSION_REGISTRY[extraction.sensor_type]
    except KeyError:
        raise ValueError(
            "no model registered for sensor_type="
            f"{extraction.sensor_type!r}; registry keys are "
            f"{list(MODEL_VERSION_REGISTRY)}"
        )
    model_version = str(model_version_entry)

    # 4. Build the call-site extraction_provenance with model_version stamped
    #    in. The head copies this into MethaneDetection.extraction_provenance.
    head_provenance = copy.deepcopy(extraction.provenance)
    head_provenance["model_version"] = model_version

    # 5. Dispatch — heads receive tenant/mission/site/model_version as
    #    required keyword-only args and construct records with those values
    #    authoritatively. No post-call re-stamping.
    head = _get_head(extraction.sensor_type)

    try:
        if extraction.sensor_type == "hyperspectral":
            detections = head.predict(
                extraction.data,
                extraction.units,
                extraction.capture_pose,
                head_provenance,
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=model_version,
            )
        else:  # ogi, tdlas — uniform signature
            detections = head.predict(
                extraction.data,
                extraction.capture_pose,
                head_provenance,
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=model_version,
            )
    except Exception:
        logger.exception(
            "methane inference head raised; returning empty result",
            extra={
                "sensor_type": extraction.sensor_type,
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "model_version": model_version,
            },
        )
        return []

    return detections


__all__ = ["detect"]
