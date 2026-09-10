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
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:  # numpy only for annotations here — keep import cost off the path
    import numpy as np

from thermography.extract.solar.contract import SolarThermalExtraction

from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY
from ml.inference.solar.thermal.frame_identity import (
    frame_key_from_provenance,
    source_frame_name_from_provenance,
)
from ml.inference.solar.thermal.record import SolarDetection

#: The per-frame radiometric source. Only this source type takes the
#: crop-to-module path: an ortho has a real geotransform and is a separate
#: question (crop-to-module-arc-2026-07-15.md scopes Phase 3 to rjpeg frames).
_RJPEG_SOURCE_TYPE = "rjpeg_frame"

#: Whether the soiling head runs on a per-frame R-JPEG. It does NOT.
#:
#: Soiling is a broad, low-magnitude *array-population + visible-domain* signature:
#: the low-pass residual it keys off only means something against a real panel
#: population (a full row/string) with a co-registered RGB ortho for the dirt-vs-
#: glass check. On a single 640x512 R-JPEG frame — a handful of modules on a moving
#: tilted tracker — the +1..+4 °C broad-warm residual that DEFINES soiling is
#: thermally indistinguishable from row-edge convection, irradiance-across-tilt,
#: differential backside ventilation, and view-angle emissivity gradient. The
#: classes overlap in the 1-D residual space, so no threshold separates dust from
#: those confounders. Measured: 5,076 soiling detections survived even the panel-
#: mask gate on permian-r1-full (95% of all detections), none adjudicatable —
#: a per-frame soiling blob has no localized geometry, does not persist across view
#: angle, and would not reproduce on a ground re-shoot, so a technician cannot put a
#: meter on it. Real soiling is an ortho / soiling-ratio product (IEA PVPS T13-10).
#:
#: This is a hard modality gate, not a tunable (working-agreement "hard gate when
#: the spec says block"). Soiling remains FULL-STRENGTH on the validated-ortho path,
#: where the baseline is a true panel population and full-frame soiling is correct.
_SOILING_ENABLED_ON_RJPEG = False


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


_ARTIFACT_REJECTOR: Any = None
_ARTIFACT_REJECTOR_TRIED = False


def _get_artifact_rejector() -> Any:
    """The artifact rejector, or ``None`` when it has no trained weights.

    Unlike ``_get_segmenter``, absence is NOT fatal and is not even a warning
    past the first attempt: this model only orders the review queue, and a run
    that cannot rank is still a correct run. Cached including the None so a
    missing checkpoint costs one filesystem stat per run, not one per module.
    """
    global _ARTIFACT_REJECTOR, _ARTIFACT_REJECTOR_TRIED
    if not _ARTIFACT_REJECTOR_TRIED:
        _ARTIFACT_REJECTOR_TRIED = True
        try:
            from ml.inference.solar.thermal.models.artifact_rejector import (
                ArtifactRejector,
            )

            _ARTIFACT_REJECTOR = ArtifactRejector.from_pretrained()
        except Exception as exc:  # pragma: no cover — best-effort
            logger.info("artifact rejector unavailable (%s); queue keeps |ΔT| order", exc)
            _ARTIFACT_REJECTOR = None
    return _ARTIFACT_REJECTOR


#: Sub-string candidates are stamped `-scaffold` so they are UNPUBLISHABLE by
#: construction: `_is_publishable_model_version` requires every "+"-joined
#: component to end `-prod`. This is the one case where the scaffold taint is the
#: desired behaviour rather than a trap - the class has never been validated, and
#: the three candidates the head did find were all rejected by the operator.
SUBMODULE_MODEL_VERSION = "submodule_geometry-0.1.0-scaffold"

#: ⛔ OFF. TURNED ON 2026-08-25 (#722) AND TURNED BACK OFF THE SAME DAY (#723).
#:
#: ⚠️ **"Flip it on once the constants have met labels" is what this comment used
#: to say, and following it is what went wrong.** The constants DID meet labels —
#: 42 of them, re-derived in #720, taking the rule from 2/42 to 22/42. Every one
#: of those 42 is a `head_key: hotspot` record. The emitter runs on the
#: `no_detection` branch. **In production the rule is never asked about a single
#: module its constants were tuned on.** The paragraph below already said so, in
#: this file, directly above this flag. Meeting labels is not the bar; meeting
#: labels FROM THE POPULATION THE RULE RUNS ON is.
#:
#: 🔴 WHAT THE EMITTED CANDIDATES ACTUALLY ARE. Measured over 1,973 real modules,
#: 2026-08-25. Three diodes divide a module in thirds, so a real population must
#: pile band widths at 0.333 and 0.667. They do not:
#:
#:   band         n    width p50   sd     sd if UNIFORM in the window
#:   one_third   72      0.344    0.056          0.058
#:   two_thirds  45      0.625    0.081          0.072
#:
#: The widths are indistinguishable from uniform noise across the acceptance
#: windows, and `two_thirds` is ANTI-clustered at 0.667 (16% within +-0.04, where
#: chance alone gives 32%). Two more independent signatures agree: `two_thirds`
#: sits at a panel row's END 76% of the time and at a row EXTREMITY 100% of the
#: time, and its peak dT p50 is 20.8 K against a ~4-6 K ceiling for a
#: non-converting sub-string (eta*G/h).
#:
#: THE MECHANISM. `module_crops.derive_pitch_px` returns
#: `row_depth_px * short_m / long_m`, which is not corrected for the ~21 deg
#: tracker tilt that foreshortens row depth but not along-row pitch. Measured
#: step 33.05 px against a true module period of 36.20 px, and the grid anchors
#: to the row mask's CENTRE rather than a module boundary, so crop phase is
#: statistically uniform. A "module crop" is therefore typically a blend of TWO
#: adjacent modules split at an arbitrary vertical line running its full depth —
#: which is precisely a full-length band at an arbitrary width fraction.
#:
#: ⚠️ And this branch is the only emitting path with NO artifact screening:
#: `_gated_module_verdict` returns `(None, "no_detection")` BEFORE
#: `is_specular_reflection`, `is_ground_crop` and the shadow gate. #717 measured
#: those three rejecting 29.3% of real modules.
#:
#: 🔑 The cost of being wrong here is not false positives, it is POISONED LABELS.
#: A verdict recorded on a crop that is 40% a neighbouring module is
#: indistinguishable afterwards from a good one, and this arc's adjudications are
#: irreplaceable.
#:
#: The geometry rule and its tests stay in place — it is still the instrument the
#: measurements above were made with. This gates only the EMISSION.
#:
#: ⛔ BEFORE FLIPPING THIS AGAIN, in order: fix crop registration (tilt-corrected
#: pitch + a measured module-boundary anchor); run the three artifact gates on
#: this branch; and measure specificity on a random sample of HEAD-BLIND modules,
#: which is the population this flag exposes and which has never been sampled.
#: See docs/scoping/submodule-emitter-dead-path-2026-08-25.md.
SUBMODULE_EMISSION_ENABLED = False

#: Head key for candidates, so they are distinguishable from `hotspot` records
#: at every downstream surface without parsing the model version.
SUBMODULE_HEAD_KEY = "submodule"


def _emit_submodule_candidate(
    thermal_crop, vis_crop, box, band, *,
    geotransform, crs, gsd, capture_pose, image_hw,
    extraction_provenance, tenant_id, mission_id, site_id, source_type,
    frame_key, crop, frame_panel_median_c, capture_timestamp_utc, thumbnail_dir,
    segmenting, grid_version, visible_mapping,
):
    """One sub-string candidate, or None when its box will not project.

    Deliberately NOT scored by the artifact rejector. That model is trained
    exclusively on `hotspot` head detections at one site on one flight; a
    sub-string candidate is out of distribution and its score would be confident
    nonsense. `artifact_score` and its version stamp are therefore both left
    None, which `tnv.suppression.is_suppressed` treats as KEEP - an unscored
    finding must never read as "certainly an artifact".
    """
    import numpy as np

    # 🔴 Imported HERE, not read from module globals. `predict()` imports these
    # three inside ITS OWN body, so they are function-locals and a module-level
    # function cannot see them: this emitter raised `NameError` on the first
    # candidate it was ever asked to build, from the day it landed (#687) until
    # 2026-08-25. Nothing caught it because emission is flag-gated and every
    # test stopped at `_submodule_band`, the helper that decides WHETHER to
    # emit. See docs/scoping/submodule-emitter-dead-path-2026-08-25.md.
    from ml.inference.solar.thermal._geo import pixel_polygon_to_wgs84
    from ml.inference.solar.thermal.crop_thumbnails import (
        save_bgr_crop,
        save_thermal_crop,
    )
    from ml.inference.solar.thermal.module_crops import fabricated_fraction

    geom = pixel_polygon_to_wgs84(
        box, geotransform, crs,
        capture_pose=capture_pose, image_hw=image_hw, gsd_m_per_px=gsd,
    )
    if geom is None:
        return None

    peak = float(np.nanmax(np.asarray(thermal_crop, dtype=np.float64)))
    baseline = float(frame_panel_median_c)

    det = SolarDetection(
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        source_type=source_type,
        geometry=geom,
        delta_t_c=peak - baseline,
        peak_temp_c=peak,
        baseline_temp_c=baseline,
        # A rule has no confidence to report. None rather than a number nobody
        # measured - a fabricated 1.0 here would be indistinguishable from a
        # model that was certain.
        confidence=None,
        # 🔴 THE HINT MUST BE `sub_string`, NOT THE BAND NAME.
        # `record._translate_pattern_hint` maps cv-ml hints into classify's
        # vocabulary and already carries `sub_string -> substring`, which
        # `PATTERN_TO_CLASS` routes to `bypass_diode` (dT 15-30, High). That
        # whole path was wired long ago and never had a producer.
        #
        # Emitting the band name instead ("one_third"/"two_thirds") is NOT in
        # the table, so it translates to None and the finding arrives HINT-LESS
        # - falling through to classify's dT fallback, where `bypass_diode`
        # happens to sit first at 15-30 K. That would have classified correctly
        # BY ACCIDENT inside that band and arbitrarily outside it.
        #
        # The band itself is not lost: it rides on `submodule_band` below.
        pattern_hint="sub_string",
        submodule_band=band,
        # 🔴 STAMPED, not raw. The candidate exists because a segmenter cut this
        # crop out of the frame, and `_combine_model_versions` is the
        # publishability gate's ONLY sense organ: a model whose version does not
        # reach it is not gated at all. Emitting the bare rule version left the
        # segmenter off the record entirely — inert today, because `-scaffold`
        # fails the gate on its own, but it ARMS the moment the rule is promoted:
        # `submodule_geometry-1.0.0-prod` would then pass the gate while a
        # `-candidate` segmenter decided which pixels it ever saw.
        #
        # `segmenting` is keyword-only with NO default for the same reason it is
        # on `_combine_model_versions` (#405): a convention you must remember is
        # a convention that gets forgotten.
        model_version=_combine_model_versions(
            SUBMODULE_MODEL_VERSION, segmenting=segmenting
        ),
        head_key=SUBMODULE_HEAD_KEY,
        extraction_provenance=extraction_provenance,
        module_id=f"{frame_key}:{crop.module_key}" if frame_key else None,
        # The grid that produced that key. Keyword-only with NO default upstream,
        # for the reason `segmenting` is: a convention you must remember is a
        # convention that gets forgotten.
        crop_grid_version=grid_version,
        source_frame_name=source_frame_name_from_provenance(extraction_provenance),
        artifact_score=None,
        artifact_rejector_version=None,
        # Stamped even though this path scores nothing: the record still
        # carries an RGB crop, and an unstamped record reads as pre-#812.
        # PASSED IN, not recomputed -- `predict()` measures the skew once per
        # frame and this emitter cannot see module globals (see the import
        # note above), so recomputing here would either raise or, worse,
        # quietly answer for a frame whose skew it never measured.
        visible_mapping_version=visible_mapping,
        frame_id=frame_key,
        frame_timestamp_utc=capture_timestamp_utc,
        pixel_polygon=box,
        frame_hw=image_hw,
        crop_fabricated_fraction=(
            fabricated_fraction(box, image_hw) if image_hw else None
        ),
    )
    if thumbnail_dir is not None:
        base = str(det.detection_id)
        det.thermal_thumbnail = save_thermal_crop(thermal_crop, thumbnail_dir, base)
        det.rgb_thumbnail = save_bgr_crop(vis_crop, thumbnail_dir, base)
    return det


def neighbour_referenced_excess_k(
    peak_temp_c: "Optional[float]",
    frame_panel_median_c: "Optional[float]",
) -> "Optional[float]":
    """How far a module's peak stands above the OTHER modules in its frame.

    🔴 WHY THIS EXISTS, AND WHY THE HEAD'S OWN dT CANNOT REPLACE IT.
    `HotspotUNet` segments a hot region INSIDE a crop and prices it against a
    ring INSIDE THE SAME CROP. That reference is correct for a single hot cell
    and it degrades as the defect grows, because the ring fills with the defect
    the ring is supposed to be a reference FOR. A bypass diode heats roughly a
    THIRD of a module -- too large for an intra-crop ring, too small for
    `uniform_anomaly`'s whole-module pass -- so the diode class falls in the gap
    between the platform's two detectors.

    Measured THROUGH THIS FUNCTION, on the shipped path, over the operator-
    marked bad diodes of the block-072 gold set that resolve to a module crop
    (`ml/eval/solar/thermal/gold_sets/permian_block072_2026_07/`, 51 frames):

        class      reference              p50 dT    >= 10 K
        baddiode   shipped intra-crop      8.07 K    8/33  (24%)
        baddiode   NEIGHBOUR (this fn)     8.07 K   14/33  (42%)
        hotspot    shipped intra-crop      5.06 K    3/25
        hotspot    NEIGHBOUR (this fn)     4.86 K    3/25

    ⇒ **+75% on the diode class above the 10 K gate, and nothing on the
    single-cell class** -- which is the predicted shape: the two references
    diverge only where the module's OWN median is raised, and that is what a
    defect covering a third of the module does. A single hot cell barely moves
    its module's median, so the two readings agree and neither helps.

    ⚠️ THE MEDIANS ARE IDENTICAL (8.07 K) AND THAT IS NOT AN ERROR. For most
    modules the crop's own baseline and the frame's panel median nearly
    coincide, so the two measures agree; they separate only in the tail, which
    is exactly the population of interest. Read the >= 10 K column, not the p50.

    ⛔ A SCOPING REVIEW PREDICTED 33/37 (89%) FOR THIS CHANGE AND THAT IS NOT
    WHAT THIS DELIVERS. That figure came from a model-free measurement -- the
    raw marked polygon's max against a panel-masked ring of NEIGHBOURING
    modules -- while this function uses the head's chosen peak against the
    WHOLE-FRAME panel median. The frame-wide reference is cheaper (already
    computed once per frame, no second warp pass) and weaker. A local
    neighbour ring is the stronger form and remains unbuilt; the gap between
    14/33 and 33/37 is the size of that prize, not of this change.

    ⚠️ `frame_panel_median_c` is the median over EVERY panel pixel in the
    frame, so it includes this module's own pixels. At ~50-60 modules per frame
    a single defective module moves that median by well under the effect being
    measured, and it biases CONSERVATIVELY -- the reference is pulled toward the
    defect, so the excess is understated, never inflated. Excluding self would
    need a second pass over every crop; this is the same trade
    `frame_panel_median_c` itself documents.

    ⛔ Returns ``None``, never 0.0, when either input is missing. A frame with
    no segmented panel has no reference, and 0.0 would read as "measured, and
    the module is exactly average" -- which is the value that means "fine".
    """
    if peak_temp_c is None or frame_panel_median_c is None:
        return None
    return float(peak_temp_c) - float(frame_panel_median_c)


def _submodule_band(thermal_crop, frame_panel_median_c) -> Optional[str]:
    """The sub-string band this module falls in, or None.

    🔴 The baseline comes from the FRAME, never the crop. A region covering more
    than half a module moves the crop's own median into the hot area, so a
    crop-relative threshold finds NOTHING - which is why PR-1 measured zero
    two-string faults and concluded they were rare. See
    `ml.inference.solar.thermal.submodule`.
    """
    # 🔴 The gate lives HERE, not at the call site. A flag checked by the caller
    # is only as good as every caller remembering to check it - and a test that
    # asserts the flag's VALUE passes just as happily when the call site ignores
    # it. That exact mutant survived on 2026-08-20.
    if not SUBMODULE_EMISSION_ENABLED:
        return None
    if frame_panel_median_c is None:
        # No frame baseline means the only available reference is the crop
        # itself, whose ceiling is 50% of a module. Emitting on it would
        # reintroduce exactly the blindness this class exists to fix.
        return None
    from ml.inference.solar.thermal.submodule import hot_geometry

    geom = hot_geometry(thermal_crop, baseline_c=frame_panel_median_c)
    return geom.band if geom is not None else None


def _artifact_rejector_version() -> Optional[str]:
    """Version string of the loaded rejector, or None when there is none."""
    rej = _get_artifact_rejector()
    if rej is None:
        return None
    return getattr(rej, "model_version", None)


def _score_artifact(thermal_crop, vis_crop, verdict, frame_panel_median_c) -> Any:
    """P(artifact) for one module, or ``None``. Never raises into the emit path."""
    rej = _get_artifact_rejector()
    if rej is None:
        return None
    try:
        from ml.inference.solar.thermal.models.artifact_rejector import (
            extract_features,
        )

        rel = None
        if verdict.baseline_temp_c is not None and frame_panel_median_c is not None:
            rel = float(verdict.baseline_temp_c) - float(frame_panel_median_c)
        return rej.score(extract_features(
            thermal_crop, vis_crop, verdict.defect_bbox_crop_px,
            baseline_minus_frame_median_c=rel,
            delta_t_c=verdict.delta_t_c,
            confidence=verdict.confidence,
        ))
    except Exception as exc:  # pragma: no cover — scoring must never sink a run
        logger.warning("artifact scoring failed: %s", exc)
        return None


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
                "segmentation is UNAVAILABLE, so hotspot detection on rjpeg "
                "frames will be SKIPPED rather than fall back to the "
                "known-wrong full-frame path; see "
                "docs/scoping/panel-segmentation-gap-2026-07-15.md.", exc,
            )
            _SEGMENTER["m"] = _UNAVAILABLE
            return None
        _SEGMENTER["m"] = m
        return m


# --------------------------------------------------------------------------- #
# Crop-to-module path (rjpeg_frame only)                                       #
# --------------------------------------------------------------------------- #

#: The crop path feeds ``predict`` a 256×256 module, and ``predict`` insists on
#: projecting whatever it finds — a component it cannot project is DROPPED, so a
#: pure "classify this crop" call is not something it offers. We therefore hand it
#: an identity transform: the polygons it returns come back in the crop's own
#: pixel grid, wearing an "EPSG:4326" label that is a lie (a module 250 px tall
#: emerges as latitude 250°, which is not a place).
#:
#: That lie is survivable for exactly one reason: it never leaves
#: ``_classify_module``, which returns a ``_ModuleVerdict`` of scalars and no
#: geometry at all. The real geometry is built separately from the module's box in
#: FRAME pixels, projected through the frame's own pose. If you ever make this
#: function return a ``SolarDetection``, you ship latitude 250 to a customer.
_CROP_PIXEL_GEOTRANSFORM = (0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
_CROP_PIXEL_CRS = "EPSG:4326"


@dataclass(frozen=True)
class _ModuleVerdict:
    """What the hotspot head concluded about ONE module. Scalars only — see
    ``_CROP_PIXEL_GEOTRANSFORM`` for why this type deliberately has no geometry."""

    delta_t_c: float
    confidence: float
    pattern_hint: str
    peak_temp_c: Optional[float]
    baseline_temp_c: Optional[float]
    #: Extent of the winning blob in CROP pixels — see
    #: ``SolarDetection.defect_bbox_crop_px``. Four ints, no CRS, and the name
    #: says what they are: this is the one piece of the head's geometry that is
    #: safe to keep, because it never claims to be a place.
    defect_bbox_crop_px: Optional[tuple[int, int, int, int]] = None
    #: 🔴 HOW MANY HOT REGIONS THIS MODULE HAD — the count computed and thrown
    #: away on every crop of every flight. See
    #: ``SolarDetection.n_hot_components``.
    n_hot_components: Optional[int] = None
    #: Largest centre-to-centre distance between those regions, in METRES.
    #: ``None`` when there is only one. See
    #: ``SolarDetection.hot_component_gap_m``.
    hot_component_gap_m: Optional[float] = None
    #: The module's peak against the OTHER modules in its frame, from
    #: :func:`neighbour_referenced_excess_k`. Recorded on every verdict,
    #: alongside -- never instead of -- the head's intra-crop ``delta_t_c``.
    #:
    #: ⛔ IT DOES NOT MOVE severity, priority or price. Those stay on the
    #: quantity the camera measured through the head, and swapping the
    #: reference underneath them would silently re-tier and re-price every
    #: existing finding. This is a second reading of the same module, published
    #: so the gap between the two can be seen; acting on it is a separate,
    #: deliberate decision.
    neighbour_excess_k: Optional[float] = None
    #: Which detect-layer RGB gate flagged this crop, if any - currently only
    #: ``"ground"``. An ANNOTATION carried alongside the verdict; it is NOT the
    #: keep/drop decision, which is the returned ``reason``.
    #:
    #: 🔴 It lives here rather than in ``reason`` for a measured reason. A first
    #: cut returned ``(verdict, "ground")`` straight from the gate, which
    #: short-circuited the sub-floor rewrite below - so flagging a crop as GROUND
    #: PROMOTED a Low / zero-derate ``warm_cell_monitor`` into a Medium-High
    #: ``single_cell_hotspot`` carrying a 0.05 derate and *"Schedule module
    #: replacement"*. An annotation that changes severity is not an annotation.
    rgb_gate_hint: Optional[str] = None


def _frame_key(provenance: dict) -> Optional[str]:
    """Short stable identifier for the source frame, for namespacing module ids.

    ``ModuleCrop.module_key`` ("r0m3") is **frame-local**: row 0 module 3 exists
    in every frame of the flight and means something different in each. Emitting
    it raw as ``module_id`` would invite any consumer that groups by ``module_id``
    to merge unrelated modules across 1,973 frames into one — an undercount that
    would look like a clean result.

    The implementation moved to ``frame_identity`` so heads can stamp the same
    ``frame_id`` without importing this module (which imports the heads — the
    reverse edge would be a cycle). Kept as a name here because it is this
    module's ``module_id`` namespacing rule that motivates it.
    """
    return frame_key_from_provenance(provenance)


def _classify_module(
    head: Any,
    crop_arr: "np.ndarray",
    extraction_provenance: dict,
    *,
    tenant_id: str,
    mission_id: str,
    site_id: str,
    model_version: str,
    source_type: str,
    # ⚠️ Defaulted, unlike the keyword-only args above, because
    # `_classify_module` is called from harnesses and tests that have no frame
    # context. `None` means NO REFERENCE and yields `neighbour_excess_k=None`
    # -- an absent second reading, never a zero one.
    frame_panel_median_c: "Optional[float]" = None,
) -> Optional[_ModuleVerdict]:
    """Run the hotspot head over ONE module crop. ``None`` = module is fine.

    The crop is 256×256 °C — exactly HotspotUNet's training geometry. Note what
    cropping first buys for free: ``predict`` normalises by median+MAD, so those
    statistics are now computed over **one module** instead of a frame that is
    mostly desert. "Hot" finally means hot *relative to this module*, which is
    what a hotspot is.

    Geometry from this call is discarded as GEOGRAPHY — it is in crop pixels
    mislabelled as degrees (see ``_CROP_PIXEL_GEOTRANSFORM``). Its EXTENT is
    kept, as four ints named ``defect_bbox_crop_px``: read as crop pixels, which
    is what they have always been, it is exactly "where in this module did the
    head fire" — and the review UI had no way to show that, so an adjudicator
    was left guessing which hot feature the model meant. A wrong guess produces
    a confidently wrong label, and labels are the point of the review queue.

    🔑 The bbox is taken from the crop-pixel polygon and never re-projected. The
    thumbnail is the same 256x256 crop, so drawing needs no transform.
    """
    from ml.inference.solar.thermal.module_crops import crop_gsd_m_per_px

    dets = head.predict(
        crop_arr,
        _CROP_PIXEL_GEOTRANSFORM,
        _CROP_PIXEL_CRS,
        crop_gsd_m_per_px(crop_arr.shape),
        extraction_provenance,
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        model_version=model_version,
        source_type=source_type,
        capture_pose=None,
    )
    if not dets:
        return None
    # One detection per DEFECTIVE MODULE, not per hot blob. Two blobs on one
    # module is one defective module; the module is the unit a technician
    # actually replaces, and with no RTK (1–3 m GPS error against a 1.13 m
    # module) sub-module geometry would be precision we do not have.
    #
    # ⭐ THAT DECISION STANDS — AND UNTIL 2026-09-10 IT ALSO DESTROYED THE ONLY
    # EVIDENCE THAT COULD EVER REVISIT IT.
    #
    # `dets` is one record per connected component. Keeping `best` and dropping
    # the rest means the platform emits at most one fault per module, so
    # "0 of 51,168 modules carry more than one detection" is a FORCED zero: a
    # module with two genuinely separate faults is indistinguishable from a
    # module with one, because the second was never written down. The failure
    # path produces the value that means "fine".
    #
    # These two numbers are that evidence, and they cost one pass over a list.
    # Nothing branches on them: no count, no severity, no price, no gate. They
    # exist so the question "how often does a module show two well-separated
    # hot regions" stops being unanswerable. See
    # docs/scoping/multiple-faults-per-module-2026-09-10.md.
    #
    # ⚠️ IN METRES, not pixels or a fraction. The whole judgement is "is this
    # one fault or two", and that is decided against the module's own size —
    # 1.0 x 2.0 m. Two components 0.02 m apart are one fault; two 0.9 m apart on
    # a 1.0 m module are the case the memo is about. A pixel count would need
    # the GSD to interpret, and the GSD is right here.
    n_components = len(dets)
    gap_m: "Optional[float]" = None
    if n_components > 1:
        gsd = crop_gsd_m_per_px(crop_arr.shape)
        centres = []
        for d in dets:
            try:
                c = d.geometry.centroid
                centres.append((float(c.x), float(c.y)))
            except Exception:  # noqa: BLE001 - a gap is diagnostic, never load-bearing
                continue
        if len(centres) > 1 and gsd:
            gap_px = max(
                ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5
                for i, (ax, ay) in enumerate(centres)
                for bx, by in centres[i + 1:]
            )
            gap_m = round(gap_px * float(gsd), 4)

    best = max(dets, key=lambda d: d.confidence)
    # The winning blob's extent, in the crop's own pixels. Best-effort: a marker
    # is a review aid, so a geometry that will not yield bounds must never cost
    # the detection itself.
    bbox = None
    try:
        x0, y0, x1, y1 = best.geometry.bounds
        h, w = crop_arr.shape[:2]
        # Clamp: the polygon comes from a mask over this crop, so it cannot
        # legitimately leave it, and a marker drawn off-image is worse than none.
        x0, x1 = max(0, int(x0)), min(int(w), int(x1) + 1)
        y0, y1 = max(0, int(y0)), min(int(h), int(y1) + 1)
        if x1 > x0 and y1 > y0:
            bbox = (x0, y0, x1, y1)
    except Exception:  # noqa: BLE001 — never sink a detection over a draw hint
        bbox = None
    return _ModuleVerdict(
        delta_t_c=float(best.delta_t_c),
        confidence=float(best.confidence),
        pattern_hint=best.pattern_hint,
        peak_temp_c=best.peak_temp_c,
        baseline_temp_c=best.baseline_temp_c,
        defect_bbox_crop_px=bbox,
        n_hot_components=n_components,
        hot_component_gap_m=gap_m,
        # The second reading of the same module, against the rest of its frame
        # rather than against its own interior. Measured +75% on the diode
        # class above the 10 K gate; see the function for why, and for what it
        # does NOT deliver.
        neighbour_excess_k=neighbour_referenced_excess_k(
            best.peak_temp_c, frame_panel_median_c),
    )


def _gated_module_verdict(
    head: Any,
    thermal_crop: "np.ndarray",
    vis_crop: "Optional[np.ndarray]",
    extraction_provenance: dict,
    *,
    tenant_id: str,
    mission_id: str,
    site_id: str,
    model_version: str,
    source_type: str,
    fabricated: "Optional[np.ndarray]",
    frame_panel_median_c: "Optional[float]" = None,
) -> "tuple[Optional[_ModuleVerdict], str]":
    """Classify ONE module crop and apply the production false-positive gates.

    Returns ``(verdict, reason)``:
      - ``reason == "kept"``     -> ``verdict`` is the surviving ``_ModuleVerdict``,
        an IEC-reportable finding.
      - ``reason == "monitor"``  -> ``verdict`` is a real but SUB-IEC-FLOOR warm
        cell (ΔT between ``SUB_FLOOR_MONITOR_MIN_DELTA_T_C`` and
        ``SINGLE_CELL_DELTA_T_MIN_C``), hint rewritten to
        ``sub_floor_single_cell``. Emitted at Low severity with zero production
        derate; **never counted as a kept detection** — see the gate below.
      - anything else            -> ``verdict is None``; the module is dropped.
        ``"no_detection"`` (head returned nothing), ``"below_floor"`` (sub-floor
        single-cell texture under the monitor floor too), ``"reflection"``
        (specular sun glint), ``"shadow"``. ⚠️ ``"ground"`` is NO LONGER among them: since
        2026-08-27 that gate annotates ``_ModuleVerdict.rgb_gate_hint`` and the
        module continues through the remaining gates, so a ground-flagged crop is
        kept, demoted to monitor, or dropped by ``shadow`` on its own merits.
        ``"shadow"`` (the crop is inter-row shadow, not a module -- needs
        ``frame_panel_median_c``).

    **This is the single source of the per-module keep/drop decision.** Both the
    production path (``_detect_per_module``) and the gold-set eval scorer route
    through it, so ``eval_report.json`` measures exactly the pipeline that ships —
    not the raw classifier verdict. Before this helper existed the eval called
    ``_classify_module`` directly and skipped all three gates, so its precision was
    a pre-gate number and its single-cell recall counted GTs the shipped ΔT floor
    drops (fidelity gap C4).

    ``vis_crop`` may be ``None`` (no ``_V`` sibling for this frame); the RGB gates
    handle that by declining to reject — identical to the production path, where
    ``visible`` is best-effort and often ``None`` on ``_V``-less frames.
    """
    from dataclasses import replace

    from ml.inference.solar.thermal.config import (
        SHADOW_BELOW_FRAME_MEDIAN_K,
        SINGLE_CELL_DELTA_T_MIN_C,
        SUB_FLOOR_MONITOR_MIN_DELTA_T_C,
    )
    from ml.inference.solar.thermal.crop_thumbnails import (
        is_ground_crop,
        is_specular_reflection,
    )

    verdict = _classify_module(
        head,
        thermal_crop,
        extraction_provenance,
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        model_version=model_version,
        source_type=source_type,
        # Already in scope: this gate takes the frame reference for the
        # sub-module band test. Passing it on costs nothing and is what lets
        # every verdict carry its neighbour-referenced reading.
        frame_panel_median_c=frame_panel_median_c,
    )
    if verdict is None:
        return None, "no_detection"
    # Single-cell ΔT floor: a `single_cell` hint at <10 °C is thermal texture the
    # classifier would still label single_cell_hotspot (bypassing its 20 °C IEC
    # floor via the hint). Drop it here — still below the IEC floor, so no real
    # defect is lost. (Multi-cell / cluster hints keep the generic 2 °C floor.)
    #
    # Between SUB_FLOOR_MONITOR_MIN_DELTA_T_C and that floor the module is NOT
    # discarded: it comes back as ``"monitor"``, a real and visible warm cell the
    # standard does not call a reportable single-cell hotspot. Block 072's gold
    # set is why — the head fired on 34 of the operator's 39 marked hotspots and
    # every one measured 2.2-8.2 K, so the platform said nothing where a human
    # could see the fault.
    #
    # 🔑 ``"monitor"`` is a DISTINCT reason, never a second flavour of ``kept``.
    # The gold-set scorer keys on ``reason == "kept"``, so a monitor record cannot
    # slip into the precision/recall numbers — which would have multiplied the
    # measured flag rate ~7x and quietly destroyed the metric this gate is judged
    # by. The hint is rewritten here so nothing downstream can tier it as an IEC
    # single-cell hotspot.
    # 🔴 The sub-floor decision is DEFERRED until after the artifact gates.
    #
    # It used to return "monitor" here, BEFORE the reflection, ground and shadow
    # gates — so the monitor tier, which is ~74% of everything this platform
    # detects, was never screened for glint, hot desert or row-edge shadow, and
    # reached the customer punch-list as `warm_cell_monitor` unscreened
    # (tnv/report.py counts it). Given 80% of this site's false positives are
    # ground, that was a live leak, not a theoretical one.
    #
    # `below_floor` still short-circuits: it is discarded either way, so running
    # three gates on it would be wasted work on the largest population here.
    is_sub_floor = (
        verdict.pattern_hint == "single_cell"
        and abs(verdict.delta_t_c) < SINGLE_CELL_DELTA_T_MIN_C
    )
    if is_sub_floor and abs(verdict.delta_t_c) < SUB_FLOOR_MONITOR_MIN_DELTA_T_C:
        return None, "below_floor"
    # Reflection gate: a specular sun glint reads as a hotspot but co-locates with
    # a near-white patch in the RGB crop (or peaks non-physically hot).
    #
    # 🔴 IT ANNOTATES, IT NO LONGER DROPS (2026-09-05) — the same move #732
    # made for `is_ground_crop`, for two reasons that are independent of each
    # other and neither of which is about what happens downstream.
    #
    # **1. Its constants were fitted on its own FALSE NEGATIVES.** The "156
    # operator-labelled reflections" both thresholds were tuned against are
    # `SolarDetection` records — crops that SURVIVED this gate and were then
    # called reflections by an operator. Every reflection the gate CAUGHT
    # returned None here, never became a detection, and cannot appear in
    # `adjudications.json`. So the fitting sample is the complement of the
    # gate's own acceptance region, and the justification recorded for widening
    # `_GLINT_MAX_FOOTPRINT_FRAC_OF_CROP` from 0.35 to 0.75 — *"41% of the 156
    # have a footprint over 0.35"* — is the OLD CEILING'S OWN VALUE read back
    # out of the sample it created: under a 0.35 ceiling every reflection above
    # 0.35 was vetoed and therefore survived to be labelled. ⚠️ The
    # cross-fit this file asks for elsewhere cannot repair that. Cross-
    # validation corrects optimism from re-using data; it cannot correct a
    # sample whose membership was decided by the parameter being fitted. Every
    # fold inherits the same censoring, and the bias has a fixed direction —
    # the only reflections you can ever see are the ones you currently miss, so
    # re-fitting on survivors always argues for widening.
    #
    # **2. #812 moved its firing rate 57% and nothing measured it.** Over 3,065
    # pre-filter verdicts from 300 frames, same crops, same verdicts, one
    # boolean changed:
    #
    #       legacy mapping (pre-#812)      177 / 3065   5.77%
    #       corrected mapping (shipped)    278 / 3065   9.07%
    #
    # The 116 crops the corrected mapping newly deletes have median ΔT 16.87 K
    # and range to 192 K. A capture-skew correction with zero free parameters
    # is not supposed to change what a gate deletes by half again, and the fact
    # that it did means the constants were compensating for a displacement that
    # no longer exists.
    #
    # ⛔ Do not read the demotion as "the gate is wrong". It may well be right;
    # the point is that nothing here has ever been able to tell, because the
    # gate destroyed the evidence that would say. Annotating makes the
    # population observable for the first time — `rgb_gate_hint="reflection"`
    # is scored, queued and adjudicable — and `gate_counts` still records how
    # often it fires. Re-derive the constants against labels drawn with the
    # gate NOT in the loop, then decide.
    if is_specular_reflection(thermal_crop, vis_crop, verdict.peak_temp_c,
                              fabricated=fabricated):
        verdict = replace(verdict, rgb_gate_hint="reflection")
    # Ground gate: the -candidate segmenter sometimes masks hot desert as a "panel
    # row" (or draws a box loose enough to swallow inter-row dirt). Dirt reads
    # tan/brown in the RGB crop where glass stays dark.
    #
    # 🔴 IT ANNOTATES, IT NO LONGER DROPS (2026-08-27). Returning the verdict
    # rather than None lets the record be built, scored and queued.
    #
    # It cannot carry a delete decision, and the reason has nothing to do with
    # what happens downstream: the FEATURE has no signal. Measured over 500
    # labels in `docs/scoping/ground-gate-ceiling-2026-08-13.md`, RGB dirt scores
    # AUC 0.431 at the crop centre — BELOW CHANCE — 0.444 at the border ring and
    # 0.624 at the exact footprint; and an 841-point sweep of both constants
    # finds NO operating point meeting this arc's 0.5% wrongly-rejected bar at
    # all. On model-unseen, tier-weighted data its incremental cost is ~20x the
    # rejector's (95% bootstrap [6.9, 74.3]).
    #
    # ⛔ WHERE IT GOES NEXT DEPENDS ON THE PRODUCT, and an earlier version of this
    # comment named the wrong one. `tnv.analyze` + `tnv.suppression` withhold on
    # the rejector's score — but `tnv/screening.py::rank_confirmed`, which is what
    # the platform actually sells today, never calls suppression at all: it gates
    # on the OPERATOR's `confirmed` verdict and uses `artifact_score` only as a
    # SORT KEY. On that path a human decides, not the model.
    #
    # ⛔ And the losses were unrecoverable. A crop dropped here never becomes a
    # `SolarDetection`, so it gets no `artifact_score`, never enters the review
    # queue, and can never be adjudicated — this gate was deleting evidence from
    # the active-learning loop meant to fix the detector.
    #
    # ⚠️ Narrowing was tried first and does not exist: swept over both its
    # thresholds, every operating point meeting this arc's 0.5% wrongly-rejected
    # bar has a unique contribution of ZERO, and catches nothing at all on the
    # model-unseen holdout.
    if is_ground_crop(thermal_crop, vis_crop, verdict.peak_temp_c,
                      fabricated=fabricated):
        verdict = replace(verdict, rgb_gate_hint="ground")
    # Shadow gate: the box straddled a row edge, so the crop is mostly the cold
    # shadow under the tracker plus a sliver of sunlit ground -- a big internal ΔT
    # that reads as a hotspot. Runs AFTER `ground`, which since 2026-08-27 only
    # ANNOTATES — so a crop that is both is still DROPPED here. That is
    # deliberate: `ground`'s authority was measured net-negative and removed,
    # `shadow`'s was not measured at all, so it keeps it. Under the old code both
    # branches dropped and the order only decided the label; now it decides the
    # outcome, so the ordering is load-bearing where it was cosmetic.
    #
    # Verified NOT redundant with the RGB gates: of the operator's 4 shadow findings
    # on block 072, three are still `kept` once the ground gate has run with a real
    # visible crop, and only one is caught as `ground`.
    if frame_panel_median_c is not None:
        import numpy as _np

        # Median over REAL pixels only. The smear replicates whatever sits at the
        # box edge; where that is the cold inter-row shadow it drags the crop
        # median down and manufactures a "shadow" verdict for a module the sensor
        # saw as warm. An all-invented crop has no median to speak of, so the
        # gate declines rather than guessing.
        shadow_px = thermal_crop
        if fabricated is not None and fabricated.shape == thermal_crop.shape:
            real = thermal_crop[~fabricated]
            shadow_px = real if real.size else None
        if (shadow_px is not None
                and (float(_np.median(shadow_px)) - float(frame_panel_median_c)
                     <= SHADOW_BELOW_FRAME_MEDIAN_K)):
            return None, "shadow"

    # Sub-floor, and it survived every artifact gate. NOW it is a monitor record.
    #
    # 🔑 "monitor" remains a DISTINCT reason, never a second flavour of "kept" —
    # the gold-set scorer keys on `reason == "kept"`, so this cannot leak into the
    # precision/recall numbers. Only the ORDER changed: an artifact that happens
    # to be sub-floor is now reported as the artifact it is, rather than as a
    # monitor finding.
    # `replace` preserves `rgb_gate_hint`, so a ground-flagged sub-floor crop is
    # still demoted to monitor. That is the whole point of annotating rather than
    # returning early here.
    if is_sub_floor:
        return replace(verdict, pattern_hint="sub_floor_single_cell"), "monitor"
    return verdict, "kept"


def _sink_module_observation(sink, thermal_crop, box, geotransform, crs,
                             capture_pose, image_hw, gsd, frame_key, ts,
                             module_key=None, source_frame_name=None) -> None:
    """Append one ``ModuleObservation`` for a module that was examined.

    Best-effort by design: this feeds a DIAGNOSTIC post-pass, so a projection
    failure here must never cost a real detection. Silently skips instead.
    """
    try:
        # Both imported HERE: pixel_polygon_to_wgs84 is imported lazily inside
        # _detect_per_module, so this separate function never saw it. The broad
        # except below then swallowed the NameError and the sink silently
        # collected nothing while every wiring test stayed green -- caught only
        # by a test that exercises this real path.
        from ml.inference.solar.thermal._geo import pixel_polygon_to_wgs84
        from ml.inference.solar.thermal.uniform_anomaly import ModuleObservation

        geom = pixel_polygon_to_wgs84(
            box, geotransform, crs, capture_pose=capture_pose,
            image_hw=image_hw, gsd_m_per_px=gsd,
        )
        if geom is None:
            return
        import numpy as _np

        cen = geom.centroid
        sink.append(ModuleObservation(
            lat=float(cen.y), lon=float(cen.x),
            median_temp_c=float(_np.median(thermal_crop)),
            frame_order=-1,                      # assigned by the caller per frame
            frame_id=frame_key,
            # 🔑 Was hard-coded None. `module_id` is the platform's only
            # re-run-survivable join key, and withholding it here meant the
            # uniform head's findings could not be re-keyed, could not carry a
            # verdict, and sorted out of the review queue that joins on it --
            # while being the only findings that reached the customer.
            module_id=(f"{frame_key}:{module_key}"
                       if frame_key and module_key else None),
            source_frame_name=source_frame_name,
            # Kept in PIXEL space so the uniform pass can be scored against a
            # pixel-space gold set without projecting the labels.
            pixel_box=tuple((float(x), float(y)) for x, y in box),
            frame_hw=(int(image_hw[0]), int(image_hw[1])) if image_hw else None,
        ))
    except Exception:  # pragma: no cover - diagnostics must not break detection
        logger.debug("uniform-warm: could not record a module observation",
                     exc_info=True)


def _sink_frame_coverage(sink, mask, crops, gsd: float) -> None:
    """Record the per-frame numbers a COVERAGE ratio needs. Best-effort diagnostic.

    The platform could report how many modules it EXAMINED but nothing to divide that
    by, so every count it produced was of unknown completeness. Block 072 made the
    cost concrete: the shipped segmenter examined **20.5 modules per frame against a
    true ~110**, an ~81% silent miss that appeared in no output field and was
    invisible until two checkpoints were run side by side.

    Two numbers, deliberately on DIFFERENT bases, because neither alone is enough:

    ``cropped_area_fraction`` — summed crop-box area / masked area. Self-consistent
    (both measured from this frame), so it isolates the **mask -> crop** stage: masked
    panel that never became a crop, because ``plausible_rows`` rejected the row, the
    pitch derivation failed, or the box clipped the frame edge.

    ``panel_area_fraction`` — masked panel / frame area. This is the one that would
    have caught block 072 from a SINGLE run: 0.076 under the old segmenter against
    0.339 under the new one, on a site whose arrays are dense. A near-empty frame over
    a full array is visible here and nowhere else.

    ⚠️ Do NOT divide ``modules_examined`` by an area-derived module count and call it a
    yield. The subdivision emits boxes that are INSET relative to a nominal
    2.28 x 1.13 m module, so that ratio runs above 1 (measured 2.65 on the old
    segmenter) and reads as nonsense. Different geometry bases; not a ratio.

    ⚠️ Neither number can see panels the mask NEVER FOUND — that is segmenter recall
    and it needs ground truth (``scripts/eval_module_segmenter_vs_truth.py``). Nor are
    these distinct modules: without RTK the per-frame GPS scatter (1-3 m) exceeds the
    1.13 m module pitch, so counts are module-FRAME observations.
    """
    if sink is None:
        return
    try:
        import numpy as _np

        m = _np.asarray(mask)
        mask_px = float((m > 0).sum())
        crop_px = float(sum(float(c.w) * float(c.h) for c in crops))
        sink.append({
            "modules_examined": len(crops),
            "mask_px": mask_px,
            "cropped_px": crop_px,
            "panel_area_fraction": mask_px / float(m.size) if m.size else 0.0,
        })
    except Exception as exc:  # pragma: no cover — a diagnostic must never sink a run
        logger.debug("frame coverage record skipped: %s", exc)


def _detect_per_module(
    head: Any,
    segmenter: Any,
    temp_array: "np.ndarray",
    *,
    geotransform: Any,
    crs: Any,
    gsd: float,
    capture_pose: Any,
    extraction_provenance: dict,
    tenant_id: str,
    mission_id: str,
    site_id: str,
    model_version: str,
    source_type: str,
    capture_timestamp_utc: Any = None,
    thumbnail_dir: "Optional[Path]" = None,
    panel_mask: Any = None,
    module_sink: "Optional[list]" = None,
    coverage_sink: "Optional[list]" = None,
    module_dims: "Optional[tuple[float, float]]" = None,
    gsd_calibration: "Optional[float]" = None,
    module_gap_m: "Optional[float]" = None,
    lattice_sink: "Optional[list]" = None,
    gate_counts_sink: "Optional[dict]" = None,
) -> list[SolarDetection]:
    """Segment panel rows -> subdivide into modules -> classify each module.

    Emits one ``SolarDetection`` per **defective module**, geometry = that
    module's box projected through the frame's pose. When ``thumbnail_dir`` is set,
    also saves each defective module's thermal (+ RGB, if the ``_V`` frame is
    found) crop and stamps the thumbnail paths on the detection.
    """
    from ml.inference.solar.thermal._geo import pixel_polygon_to_wgs84
    from ml.inference.solar.thermal.module_crops import (
        crop_box_px,
        crop_grid_version,
        measure_row_periods,
        fabricated_fraction,
        fabricated_mask,
        crop_to_array,
        module_crops_from_mask,
    )
    from ml.inference.solar.thermal.crop_thumbnails import (
        capture_skew_offset_px,
        resolve_visible_frame,
        resolve_visible_frame_path,
        save_bgr_crop,
        save_thermal_crop,
        visible_mapping_version,
        warp_visible_to_crop,
    )

    # Reuse a precomputed panel mask when the caller has one (shared with the
    # soiling head so the segmenter runs once per frame); else segment here.
    mask = segmenter.segment(temp_array) if panel_mask is None else panel_mask
    crops = module_crops_from_mask(mask, gsd_m_per_px=gsd, module_dims=module_dims,
                                   module_gap_m=module_gap_m)
    # Stamped on every detection that carries a `module_id`, because that key is
    # an INDEX INTO THIS GRID and means nothing without it.
    # ⚠️ `gsd` arriving here is ALREADY calibrated -- the factor is applied once,
    # at the single point the GSD is produced (`_compute_gsd_m_per_px`). It is
    # passed in here ONLY so the grid identity can record which calibration
    # produced this `module_key`; nothing below multiplies by it again. Doing the
    # arithmetic in two places is how a correction becomes a double-correction,
    # which is exactly what #601 was.
    grid_version = crop_grid_version(module_dims, gsd_calibration, module_gap_m)
    _sink_frame_coverage(coverage_sink, mask, crops, gsd)
    if lattice_sink is not None:
        # The lattice self-check's raw material, from a mask and an array this
        # frame already has in memory. Best-effort like the coverage sink: a
        # diagnostic must never be able to sink an inspection.
        try:
            lattice_sink.extend(measure_row_periods(
                mask, temp_array, gsd, module_dims, module_gap_m))
        except Exception:  # pragma: no cover
            logger.debug("lattice sample collection failed", exc_info=True)
    # Reference for the shadow gate: the frame's own panel median. Measured against
    # the median-of-module-medians the calibration used, this proxy differs by at most
    # 0.84 K over 12 real frames -- immaterial against an ~18 K threshold, and it costs
    # one median instead of a second warp pass over every crop.
    import numpy as _np_fm

    _m = _np_fm.asarray(mask)
    frame_panel_median_c = (float(_np_fm.median(temp_array[_m > 0]))
                            if _m.any() else None)
    # Load the sibling visible frame once per frame (not per module) — used for both
    # the RGB thumbnail AND the reflection gate, so load it whenever the crop path
    # runs (best-effort: None when no _V sibling / not an rjpeg frame).
    visible = resolve_visible_frame(extraction_provenance)
    # 🔴 THE CAPTURE-TIME SKEW, once per FRAME (it is a property of the
    # two exposures, not of a module). The thermal and visible cameras do not
    # fire together -- `drone-dji:UTCAtExposure` differs by a median 150 ms --
    # so at survey speed the ground has moved ~96 visible px between them.
    # That is the offset this arc chased through seven investigations, and it
    # is why it looked like "drift": ground speed collapses at every row-end
    # turn while the delay varies independently.
    #
    # ⚠️ None when the XMP cannot be read, which leaves the mapping
    # exactly as it was. A frame that cannot be measured gets today's
    # behaviour rather than a correction assembled from defaults.
    _skew_px = None
    _vpair = resolve_visible_frame_path(extraction_provenance)
    if _vpair is not None:
        _skew_px = capture_skew_offset_px(_vpair[0], _vpair[1], gsd)
    # 🔑 And RECORD which of the two mappings this frame actually got. Both
    # occur inside one run -- 4.5% of block-087 frames resolve no `_V` sibling
    # and silently keep the uncorrected mapping -- and without this the two are
    # byte-indistinguishable downstream, in the RGB features, in the glint
    # gate's delete decision, and in the thumbnail an operator adjudicates.
    _vis_map = visible_mapping_version(skew_applied=_skew_px is not None)
    # 🔴 FRAME-level counters are sunk HERE, above the `if not crops` return.
    # Below it they could only ever count frames that produced modules -- and
    # the frames that take that branch are the bare-desert ones, roughly a
    # third of this flight. That is not a uniform undercount: the clock-second
    # straddle is a timing artifact while bare-desert frames concentrate at
    # row-end turns, so the two populations are correlated and the resulting
    # rate would not be comparable to the 4.54% measured over ALL frames.
    #
    # `frames_examined` rides along as the denominator, because `gate_counts`
    # carries no frame count of its own and the ones in the run summary are
    # computed on a different population.
    if gate_counts_sink is not None:
        for _k, _v in (
                ("frames_examined", 1),
                # ⚠️ Two DIFFERENT failures, deliberately not merged. No
                # sibling is a naming or copy problem; a sibling that exists
                # but will not decode is a corrupt file on the card, which is
                # operationally actionable in a way the first is not.
                ("frames_without_visible_sibling", 1 if _vpair is None else 0),
                ("frames_with_unreadable_visible",
                 1 if (_vpair is not None and visible is None) else 0),
                # The pairing was INFERRED from the frame index rather than
                # asserted by the camera's own naming. Same mapping either way,
                # so it is not a `visible_mapping_version` component -- but a
                # reader must be able to tell how many of a run's crops rest on
                # an inference.
                ("frames_visible_resolved_by_index",
                 1 if (_vpair is not None
                       and _vpair[1].name != _vpair[0].name.replace(
                           "_T.JPG", "_V.JPG")) else 0),
                ("frames_without_capture_skew",
                 1 if (_vpair is not None and _skew_px is None) else 0)):
            gate_counts_sink[_k] = gate_counts_sink.get(_k, 0) + _v
    if not crops:
        # No panels in frame. On this flight that is the honest answer for a
        # large share of frames (21 of 61 hand-labelled ones are bare desert),
        # and it is precisely the answer the full-frame path could not give.
        logger.info(
            "solar crop-to-module: no panel modules in frame; emitting nothing",
            extra={"tenant_id": tenant_id, "mission_id": mission_id,
                   "site_id": site_id, "source_type": source_type},
        )
        return []

    h, w = temp_array.shape
    frame_key = _frame_key(extraction_provenance)
    if frame_key is None:
        logger.warning(
            "solar crop-to-module: no raw_sha256/raw_paths in provenance, so "
            "module ids cannot be namespaced to this frame; emitting "
            "module_id=None rather than a frame-local key that would collide "
            "across frames and silently merge distinct modules",
            extra={"tenant_id": tenant_id, "mission_id": mission_id,
                   "site_id": site_id},
        )

    out: list[SolarDetection] = []
    dropped_geometry = 0
    n_below_floor = 0
    n_reflection = 0
    n_ground = 0
    n_shadow = 0
    n_monitor = 0
    n_submodule = 0
    for crop in crops:
        thermal_crop = crop_to_array(temp_array, crop)
        box = crop_box_px(crop)
        # Record EVERY module examined, before any defect gate. The uniform-warm
        # detector compares a module against the healthy population, so it needs
        # the modules that are fine — recording only defective ones would leave
        # it with no baseline. Cheap: one median per crop.
        if module_sink is not None:
            _sink_module_observation(
                module_sink, thermal_crop, box, geotransform, crs,
                capture_pose, (h, w), gsd, frame_key, capture_timestamp_utc,
                module_key=crop.module_key,
                source_frame_name=source_frame_name_from_provenance(
                    extraction_provenance),
            )
        # Warp the visible crop once (reused by the gates AND the RGB thumbnail).
        # `box` is in FRAME pixels and needs no geometry projection, so this is
        # available before the WGS84 projection below.
        vis_crop = warp_visible_to_crop(visible, box, (h, w), skew_px=_skew_px)
        # Which pixels of this crop the warp INVENTED. Computed once and shared by
        # every gate below, none of which may vote on made-up content.
        fabricated = fabricated_mask(box, (h, w))
        # The SINGLE shared keep/drop decision — identical to the one the gold-set
        # eval scorer runs, so the arbiter measures the shipped pipeline (C4).
        verdict, reason = _gated_module_verdict(
            head,
            thermal_crop,
            vis_crop,
            extraction_provenance,
            tenant_id=tenant_id,
            mission_id=mission_id,
            site_id=site_id,
            model_version=model_version,
            source_type=source_type,
            fabricated=fabricated,
            frame_panel_median_c=frame_panel_median_c,
        )
        if reason == "no_detection":
            # 🔴 THE HEAD IS BLIND HERE, NOT QUIET. Measured on block 087
            # (PR-2a): of 115 modules whose geometry is a contiguous ~1/3 or
            # ~2/3 hot block, 103 produced NO detection at all. That is the
            # `uniform_anomaly` situation - nothing downstream can reclassify a
            # detection that was never made, so the candidate is manufactured
            # here or not at all.
            #
            # Scoped to this branch deliberately. It is where the blindness was
            # MEASURED, and it also makes dedup free: the head emitted nothing
            # for this module, so a candidate cannot duplicate a head record.
            band = _submodule_band(thermal_crop, frame_panel_median_c)
            if band is not None:
                cand = _emit_submodule_candidate(
                    thermal_crop, vis_crop, box, band,
                    geotransform=geotransform, crs=crs, gsd=gsd,
                    capture_pose=capture_pose, image_hw=(h, w),
                    extraction_provenance=extraction_provenance,
                    tenant_id=tenant_id, mission_id=mission_id, site_id=site_id,
                    source_type=source_type, frame_key=frame_key,
                    crop=crop, frame_panel_median_c=frame_panel_median_c,
                    capture_timestamp_utc=capture_timestamp_utc,
                    thumbnail_dir=thumbnail_dir,
                    segmenting=(
                        str(MODEL_VERSION_REGISTRY["segment"])
                        if segmenter is not None else None
                    ),
                    grid_version=grid_version,
                    visible_mapping=_vis_map,
                )
                if cand is not None:
                    n_submodule += 1
                    out.append(cand)
            continue
        if reason == "below_floor":
            n_below_floor += 1
            continue
        # 🔴 `reason` is never "ground" OR "reflection" any more: the ground
        # gate has annotated since 2026-08-27 and the reflection gate since
        # 2026-09-05, so a flagged crop is emitted (or dropped by a LATER gate)
        # like any other. Both flags are counted off the verdict below, once we
        # know the record actually survived.
        if reason == "shadow":
            n_shadow += 1
            continue
        if verdict is not None and verdict.rgb_gate_hint == "reflection":
            # Same caveat as `ground` below: FLAGGED AND SURVIVING, not
            # firings. Before the demotion this counter WAS firings, so a
            # cross-version comparison of it is not like-for-like.
            n_reflection += 1
        if verdict is not None and verdict.rgb_gate_hint == "ground":
            # ⚠️ This counts crops FLAGGED **AND SURVIVING**, not gate firings —
            # a ground-flagged crop that `shadow` or the monitor floor drops is
            # not counted, so this UNDER-REPORTS firings by a few percent. It is
            # the number the log line claims, but do not read it as "how often
            # the ground gate fired".
            n_ground += 1
        if reason == "monitor":
            # Falls THROUGH to the emit block deliberately: a monitor finding is a
            # real record, just a Low-severity one carrying zero production
            # derate. Counted separately so the run summary never blends it into
            # the IEC-reportable count.
            n_monitor += 1
        # reason in ("kept", "monitor"): project the module box to WGS84.
        geom = pixel_polygon_to_wgs84(
            box,
            geotransform,
            crs,
            capture_pose=capture_pose,
            image_hw=(h, w),
            gsd_m_per_px=gsd,
        )
        if geom is None:
            dropped_geometry += 1
            continue
        det = SolarDetection(
            tenant_id=tenant_id,
            mission_id=mission_id,
            site_id=site_id,
            source_type=source_type,
            geometry=geom,
            delta_t_c=verdict.delta_t_c,
            peak_temp_c=verdict.peak_temp_c,
            baseline_temp_c=verdict.baseline_temp_c,
            confidence=verdict.confidence,
            pattern_hint=verdict.pattern_hint,
            model_version=model_version,
            head_key="hotspot",
            extraction_provenance=extraction_provenance,
            module_id=(
                f"{frame_key}:{crop.module_key}" if frame_key else None
            ),
            # See `crop_grid_version`: module_id is an index into THIS grid.
            crop_grid_version=grid_version,
            # The mapping that produced this record's RGB crop. Separate from
            # the grid above because it moves no `module_key`; see the field.
            visible_mapping_version=_vis_map,
            # Where in the crop the head fired, for the review UI's marker. CROP
            # pixels, matching the thumbnails — NOT frame pixels like
            # `pixel_polygon` below, and not geography like `geometry` above.
            defect_bbox_crop_px=verdict.defect_bbox_crop_px,
            # ⭐ THE MULTIPLICITY INSTRUMENT. Diagnostic only — nothing reads
            # these to decide anything. See `SolarDetection.n_hot_components`.
            n_hot_components=verdict.n_hot_components,
            hot_component_gap_m=verdict.hot_component_gap_m,
            # Which file to open to see the whole frame. Read from the same
            # provenance mapping frame_key comes from, so the pointer and the
            # identity cannot disagree — see source_frame_name_from_provenance
            # for why this is additive to frame_id and never a substitute.
            source_frame_name=source_frame_name_from_provenance(
                extraction_provenance),
            # P(artifact) from the -candidate rejector. SCORE ONLY: nothing is
            # dropped on it here, and `_build_unpublishable_reasons` does not
            # consult it. It exists so the review queue can be ordered by
            # likelihood-of-being-real instead of by |ΔT|, which the 500 block-087
            # adjudications measured to be ANTI-predictive (AUC 0.337).
            artifact_score=_score_artifact(
                thermal_crop, vis_crop, verdict, frame_panel_median_c),
            # Stamped so a score can never be compared against a threshold from
            # a different rejector. Measured 2026-08-20: the same 4,286
            # monitor-tier detections gave a 42% suppression rate when freshly
            # scored and 20% from records backfilled by an older rejector, and
            # nothing on the record distinguished the two.
            artifact_rejector_version=_artifact_rejector_version(),
            # Which RGB gate flagged this crop, if any. An annotation: it does
            # not suppress, and nothing downstream may treat it as a decision.
            rgb_gate_hint=verdict.rgb_gate_hint,
            # Frame-space geometry for cross-frame matching. `box` is already in
            # WHOLE-FRAME pixels (see `crop_box_px`) — it is the same value fed
            # to `pixel_polygon_to_wgs84` above, kept instead of discarded.
            frame_id=frame_key,
            # Adjacency for the matcher. Without it a record has frame identity
            # but no way to know WHICH frames are neighbours, and only nearby
            # frames have the small relative-pose error matching depends on.
            frame_timestamp_utc=capture_timestamp_utc,
            pixel_polygon=box,
            frame_hw=(h, w),
            crop_fabricated_fraction=fabricated_fraction(box, (h, w)),
        )
        if thumbnail_dir is not None:
            base = str(det.detection_id)
            det.thermal_thumbnail = save_thermal_crop(thermal_crop, thumbnail_dir, base)
            det.rgb_thumbnail = save_bgr_crop(vis_crop, thumbnail_dir, base)
        out.append(det)

    if dropped_geometry:
        logger.warning(
            "solar crop-to-module: dropped %d defective module(s) — the module "
            "box would not project (no geotransform/crs and no usable pose)",
            dropped_geometry,
            extra={"tenant_id": tenant_id, "mission_id": mission_id,
                   "site_id": site_id},
        )
    # 🔴 THE COUNTS SURVIVE THE FRAME. Until now every one of these
    # went to the log line below and nowhere else -- and one of them is the
    # firing count of `is_specular_reflection`, the ONLY gate on this path that
    # still DELETES a crop.
    #
    # A deleted crop never becomes a `SolarDetection`: no id, no queue entry,
    # no adjudication. So it cannot appear in `adjudications.json`, and every
    # number anyone has ever quoted about that gate describes the crops it let
    # THROUGH. "How many findings has the reflection gate removed from this
    # flight?" had no answer on disk, only in scrollback that a re-run
    # overwrites.
    #
    # ⚠️ This is the same shape the ground-gate docstring already names
    # ("the whole corpus is post-filter") without noticing it applies to the
    # gate next to it -- and the one time it WAS measured on the pre-filter
    # population, lifting a drop changed record volume by +154%.
    if gate_counts_sink is not None:
        for _k, _v in (("modules_examined", len(crops)),
                       ("records_emitted", len(out)),
                       ("below_monitor_floor", n_below_floor),
                       ("flagged_reflection_kept", n_reflection),
                       ("inter_row_shadow_deleted", n_shadow),
                       ("flagged_ground_kept", n_ground),
                       ("monitor", n_monitor),
                       ("submodule_candidate", n_submodule)):
            gate_counts_sink[_k] = gate_counts_sink.get(_k, 0) + _v
    logger.info(
        "solar crop-to-module: %d module(s) examined, %d record(s) emitted "
        "(%d non-monitor + %d sub-floor MONITOR + %d SUB-STRING candidate) "
        "(%d below the monitor floor, %d reflection/glint, %d inter-row shadow "
        "rejected; %d flagged GROUND and kept for the rejector to judge)",
        len(crops), len(out), len(out) - n_monitor - n_submodule, n_monitor,
        n_submodule, n_below_floor, n_reflection, n_shadow, n_ground,
        extra={"tenant_id": tenant_id, "mission_id": mission_id,
               "site_id": site_id, "source_type": source_type},
    )
    return out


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


def detect(
    extraction: SolarThermalExtraction,
    *,
    thumbnail_dir: "Optional[Path]" = None,
    module_sink: "Optional[list]" = None,
    coverage_sink: "Optional[list]" = None,
    module_dims: "Optional[tuple[float, float]]" = None,
    gsd_calibration: "Optional[float]" = None,
    module_gap_m: "Optional[float]" = None,
    lattice_sink: "Optional[list]" = None,
    gate_counts_sink: "Optional[dict]" = None,
) -> list[SolarDetection]:
    """Run solar PV thermal inference on a single ``SolarThermalExtraction``.

    🔴 ``gsd_calibration`` / ``module_gap_m`` / ``lattice_sink`` were added to
    ``_detect_per_module`` and to this function's CALLER (#742/#743) but not to
    this function, which sits between them. Every rjpeg run raised
    ``TypeError: detect() got an unexpected keyword argument 'lattice_sink'`` on
    the first frame from 2026-08-30 until it was fixed.

    ⚠️ CI could not see it. Every test that reaches this layer replaces it with
    ``lambda extraction, **kw: []`` — a double MORE PERMISSIVE than the real
    function, so it absorbed exactly the arguments the real one rejected. A mock
    that accepts anything cannot test a signature.

    ``thumbnail_dir`` (opt-in): when given, each defective module's thermal (and,
    if the ``_V`` frame is available, RGB) crop is saved there and its
    ``thermal_thumbnail`` / ``rgb_thumbnail`` path is stamped on the detection —
    so the review-queue card shows the actual defect. None ⇒ no images written
    (the pure default; tests and the ortho path are unaffected).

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

    # 5a. Hotspot head — crop-to-module on rjpeg frames, full-frame on orthos.
    #
    # The segmenter is resolved ONLY for rjpeg frames. An ortho already has a
    # real geotransform, and its own crop-to-module pass is a separate question
    # (docs/scoping/crop-to-module-arc-2026-07-15.md scopes Phase 3 to rjpeg).
    segmenter = _get_segmenter() if source_type == _RJPEG_SOURCE_TYPE else None

    # Segment the panel rows ONCE per frame and share the mask across heads: the
    # hotspot crop-to-module path AND the soiling head both need "which pixels are
    # panels" — without it soiling fires on the broad warm desert (the same
    # full-frame failure crop-to-module fixed for the hotspot head). None on the
    # ortho path (no segmenter) or if the segmenter raises.
    panel_mask = None
    if segmenter is not None:
        try:
            panel_mask = segmenter.segment(temp_array)
        except Exception:
            logger.exception(
                "solar segmenter raised; hotspot + soiling fall back to their own paths",
                extra={"tenant_id": tenant_id, "mission_id": mission_id, "site_id": site_id},
            )
            panel_mask = None

    # Stamp the segmenter into model_version the moment it is in play. This is
    # mandatory and keyword-only-without-default by design (#405): a component
    # that emits no records of its own is invisible to the publishability gate
    # unless its version rides on the records it shaped.
    hotspot_effective_mv = _combine_model_versions(
        hotspot_mv,
        segmenting=(
            str(MODEL_VERSION_REGISTRY["segment"]) if segmenter is not None else None
        ),
    )

    hotspot_detections: list[SolarDetection] = []
    hotspot_head = _get_head("hotspot")
    try:
        if hotspot_head is None:
            raise _HeadUnavailable("hotspot")
        if segmenter is not None:
            hotspot_detections = _detect_per_module(
                hotspot_head,
                segmenter,
                temp_array,
                geotransform=geotransform,
                crs=crs,
                gsd=gsd,
                capture_pose=capture_pose,
                extraction_provenance=_provenance_for(hotspot_effective_mv),
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=hotspot_effective_mv,
                source_type=source_type,
                capture_timestamp_utc=extraction.capture_timestamp_utc,
                thumbnail_dir=thumbnail_dir,
                panel_mask=panel_mask,
                module_sink=module_sink,
                coverage_sink=coverage_sink,
                module_dims=module_dims,
                gsd_calibration=gsd_calibration,
                module_gap_m=module_gap_m,
                lattice_sink=lattice_sink,
                gate_counts_sink=gate_counts_sink,
            )
        elif source_type == _RJPEG_SOURCE_TYPE:
            # rjpeg frame with no usable segmenter. We do NOT fall back to the
            # full-frame path, because that path is not "less accurate" — it is
            # measured wrong: on the 2026-07-14 Permian flight it put 100% of
            # 24,462 detections on hot desert and none on a panel. HotspotUNet
            # is trained on single-module crops; a 640x512 frame of mostly
            # ground is not an approximation of that input, it is a different
            # one, and the head faithfully finds the hottest thing present,
            # which is dirt. Emitting nothing is the honest result; emitting
            # 24k confident falsehoods is not a degraded mode, it is a wrong
            # answer that looks like a working detector.
            logger.error(
                "solar hotspot SKIPPED for rjpeg frame: the panel segmenter has "
                "no weights, and the full-frame fallback is known-wrong (100%% "
                "of detections on ground — see "
                "docs/scoping/panel-segmentation-gap-2026-07-15.md). Train it "
                "via scripts/train_module_segmenter_permian.py.",
                extra={
                    "tenant_id": tenant_id,
                    "mission_id": mission_id,
                    "site_id": site_id,
                    "source_type": source_type,
                },
            )
            hotspot_detections = []
        else:
            hotspot_detections = hotspot_head.predict(
                temp_array,
                geotransform,
                crs,
                gsd,
                _provenance_for(hotspot_effective_mv),
                tenant_id=tenant_id,
                mission_id=mission_id,
                site_id=site_id,
                model_version=hotspot_effective_mv,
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

    # 5c. Soiling head — independent of hotspot output, and ONLY on the ortho path.
    #     On a per-frame R-JPEG, soiling's broad low-magnitude residual is
    #     indistinguishable from row-edge convection / irradiance / emissivity
    #     gradients, so no threshold separates dust from confounders (see
    #     _SOILING_ENABLED_ON_RJPEG). It is suppressed there by policy — an explicit,
    #     logged decision (mirroring the hotspot head's rjpeg skip above), NOT a
    #     failure and NOT a data-quality flag. It stays full-strength on the ortho
    #     path, where the panel-population baseline makes the residual meaningful.
    soiling_detections: list[SolarDetection] = []
    if source_type == _RJPEG_SOURCE_TYPE and not _SOILING_ENABLED_ON_RJPEG:
        logger.info(
            "solar soiling SKIPPED for rjpeg frame by policy: soiling is an "
            "array-population/visible-domain signature, not a per-frame thermal "
            "one — on a single 640x512 frame its residual is indistinguishable "
            "from row-edge convection / irradiance / emissivity gradients, so no "
            "threshold separates dust from confounders (5,076 unadjudicatable "
            "detections on permian-r1-full). Soiling remains active on the "
            "validated-ortho path.",
            extra={
                "tenant_id": tenant_id,
                "mission_id": mission_id,
                "site_id": site_id,
                "source_type": source_type,
            },
        )
    else:
        # (Rule-based today, so it has no weights to miss; the None branch is
        # the general contract, not dead code for a specific head.)
        soiling_head = _get_head("soiling")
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
                capture_timestamp_utc=extraction.capture_timestamp_utc,
                panel_mask=panel_mask,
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
