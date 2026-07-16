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

        # 70th-follow-up fix: load the promoted 0.2.0-candidate weights via
        # from_pretrained(). Before that fix, detect.py silently ran inference
        # with random weights even though the candidate had shipped.
        #
        # That fix used to keep a `except FileNotFoundError: return HotspotUNet()`
        # random-init fallback for "scaffold-mode safety". Removed 2026-07-15:
        # it is the same bug it was written to fix, just deferred to the day the
        # checkpoint goes missing. A missing checkpoint now makes the head
        # UNAVAILABLE (see _get_head) rather than silently random — because
        # random inference that reaches a customer-facing field is worse than
        # no inference: it is indistinguishable from a result.
        #
        # Not a live behaviour change: hotspot_unet-0.2.0-candidate.pt is
        # committed (~30 MB) and loads. This closes the latent path.
        return HotspotUNet.from_pretrained()
    if head_key == "pattern":
        from ml.inference.solar.thermal.models.pattern_classifier import (
            PatternClassifier,
        )

        # MUST go through from_pretrained. This previously read
        # `return PatternClassifier()`, which silently constructed the ResNet
        # with RANDOM weights and ran it on every frame — the class docstring
        # says "Untrained" and from_pretrained raises, but nothing enforced it.
        #
        # Measured on the real 2026-07-14 Permian flight: the random refiner
        # overwrote HotspotUNet's genuine area-based hint with "unknown" on
        # 12,430 of 12,432 detections (100.0%) and leaked 2 random "linear"
        # hints into a customer-facing field. It also stamped
        # "+refine:pattern_classifier-0.1.0-scaffold" onto every record, which
        # would keep the chain unpublishable even after hotspot reaches -prod.
        #
        # It raises NotImplementedError until weights exist. _get_head catches
        # that, caches the unavailability, and the orchestrator falls through
        # with un-refined (but REAL) hotspot hints.
        return PatternClassifier.from_pretrained()
    if head_key == "soiling":
        from ml.inference.solar.thermal.models.soiling_detector import (
            SoilingDetector,
        )

        return SoilingDetector()
    raise ValueError(
        f"unsupported head_key for solar thermal detection: {head_key!r}"
    )


class _HeadUnavailable(RuntimeError):
    """A head has no real weights, so it was skipped rather than run untrained.

    Not an error condition — a recorded decision. Raised only to reuse the
    orchestrator's existing per-head isolation, and caught immediately.
    """


#: Cached marker for "this head has no weights and must not run". Distinct from
#: absent-from-cache so the unavailability is decided (and logged) exactly once.
_UNAVAILABLE = object()


def _get_head(head_key: str) -> Any:
    """Return the cached head for ``head_key``, or ``None`` if it cannot run.

    Thread-safe via double-checked locking. The first cache check avoids the
    lock on the common hot path; the lock then ensures concurrent first-time
    callers don't construct duplicate heads or partially-initialised state.

    **Returns ``None`` when the head has no trained weights.** A head that
    cannot load weights MUST NOT run: an untrained ``nn.Module`` does random
    inference, and random inference that reaches a customer-facing field is
    worse than no inference at all — it is indistinguishable from a result.
    Callers skip the head; they do not substitute a default.

    The unavailability is **cached**, so the decision and its warning happen
    once per process rather than once per frame (a real flight is ~2,000
    frames; construction previously re-raised on every one).

    An unknown ``head_key`` still raises — that is a programming error, not a
    runtime condition, and it must not be swallowed as "unavailable".
    """
    head = _HEADS.get(head_key)
    if head is not None:
        return None if head is _UNAVAILABLE else head
    with _HEADS_LOCK:
        head = _HEADS.get(head_key)
        if head is not None:
            return None if head is _UNAVAILABLE else head
        try:
            head = _construct_head(head_key)
        except (NotImplementedError, FileNotFoundError) as exc:
            # NotImplementedError = from_pretrained's "weights not yet trained".
            # FileNotFoundError   = the checkpoint is missing on disk.
            # Both mean the same thing to a caller: there are no real weights.
            logger.warning(
                "solar head %r has no trained weights (%s) — it will be SKIPPED, "
                "not run untrained. Detections keep whatever the upstream head "
                "produced.", head_key, exc,
            )
            _HEADS[head_key] = _UNAVAILABLE
            return None
        _HEADS[head_key] = head
        return head


_SEGMENTER: dict[str, Any] = {}


def _get_segmenter() -> Any:
    """The panel-row segmenter, or ``None`` if it has no trained weights.

    Deliberately NOT routed through ``_construct_head``: the segmenter is a
    **peer component, not a head** (Phase 0(b)). It returns a mask, emits no
    ``SolarDetection``, and has no ``head_key``. ``_construct_head`` raises on
    unknown keys precisely so a head typo cannot pass silently — reusing it for
    a non-head would blur exactly the distinction this arc had to make.

    Same no-weights-no-run contract as the heads (#409): a randomly-initialised
    segmenter would decide which pixels every head ever sees, while producing no
    output of its own to notice. Cached, so the decision is made and logged once
    per process rather than once per frame.
    """
    got = _SEGMENTER.get("m")
    if got is not None:
        return None if got is _UNAVAILABLE else got
    with _HEADS_LOCK:
        got = _SEGMENTER.get("m")
        if got is not None:
            return None if got is _UNAVAILABLE else got
        try:
            from ml.inference.solar.thermal.models.module_segmenter import (
                ModuleSegmenter,
            )

            m = ModuleSegmenter.from_pretrained()
        except (NotImplementedError, FileNotFoundError) as exc:
            logger.warning(
                "solar module segmenter has no trained weights (%s) — panel "
                "segmentation is UNAVAILABLE. Detection will run on the FULL "
                "FRAME, which is what makes it fire on hot ground; see "
                "docs/scoping/panel-segmentation-gap-2026-07-15.md.", exc,
            )
            _SEGMENTER["m"] = _UNAVAILABLE
            return None
        _SEGMENTER["m"] = m
        return m


# --------------------------------------------------------------------------- #
# Model-version combination helper                                             #
# --------------------------------------------------------------------------- #


def _combine_model_versions(
    originating: str,
    refining: Optional[str] = None,
    *,
    segmenting: Optional[str],
) -> str:
    """Compose a record's ``model_version`` from every model that shaped it.

    Returns ``originating``, plus ``"+refine:<refining>"`` and
    ``"+segment:<segmenting>"`` for whichever roles are supplied. This is the
    only deviation from the canonical ``"<name>-<semver>-<stage>"`` format.

    **This function is the publishability gate's only sense organ.**
    ``tnv.detect._is_publishable_model_version`` splits on ``"+"`` and requires
    **every** component to carry a ``-prod`` suffix — so a model whose version
    reaches this function is gated, and **a model whose version does not reach it
    is not gated at all**. (An earlier version of this docstring said downstream
    parsers "check the originating (left) component"; that understated it — every
    component is checked, including refiners and upstream segmenters.)

    ``segmenting`` exists for the crop-to-module arc
    (``docs/scoping/crop-to-module-arc-2026-07-15.md``), where a module segmenter
    runs *upstream* of the heads and therefore emits no ``SolarDetection`` of its
    own. Without stamping, such a component is **invisible to the gate**: a
    ``-scaffold`` segmenter could decide which pixels every ``-prod`` head ever
    sees, and the run would still be marked publishable. Worse, a module the
    segmenter misses is never classified, emits nothing, and so cannot appear in
    any count of what went wrong.

    ⚠️ **Stamping is therefore mandatory, and a convention you must remember is a
    convention that gets forgotten.** When the crop-to-module path lands, the
    segmenter version must arrive here via a **keyword-only parameter with no
    default** — the same discipline working-agreement #2 applies to
    ``tenant_id``/``site_id``/``mission_id``, where omission is a ``TypeError`` at
    the boundary rather than a silent hole. Passing ``segmenting=None`` must mean
    "no segmenter ran", never "I forgot".
    """
    out = originating
    if refining is not None and refining.strip():
        out = f"{out}+refine:{refining}"
    if segmenting is not None and segmenting.strip():
        out = f"{out}+segment:{segmenting}"
    return out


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
    hotspot_head = _get_head("hotspot")
    try:
        if hotspot_head is None:
            raise _HeadUnavailable("hotspot")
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
    except _HeadUnavailable:
        # No weights -> skipped, not run untrained. _get_head logged it once.
        # NOT an exception path: distinguishing "we chose not to run this" from
        # "it blew up" is the difference between a decision and a defect.
        hotspot_detections = []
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
    #     Skipped entirely when it has no weights: refining a real hint with an
    #     untrained net replaces signal with "unknown" and poisons model_version.
    #     `_get_head` already logged the reason once.
    pattern_head = _get_head("pattern") if hotspot_detections else None
    if pattern_head is not None:
        try:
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
    #     (Rule-based today, so it has no weights to miss; the None branch is
    #     the general contract, not dead code for a specific head.)
    soiling_head = _get_head("soiling")
    soiling_detections: list[SolarDetection] = []
    try:
        if soiling_head is None:
            raise _HeadUnavailable("soiling")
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
    except _HeadUnavailable:
        # Already logged once by _get_head. Not an error — a decision.
        soiling_detections = []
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
