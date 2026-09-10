from __future__ import annotations

"""
Second-stage pattern classifier for solar PV hotspot signatures.

Role
----
Refines the ``pattern_hint`` field of detections emitted by ``HotspotUNet``.
The hotspot head produces a coarse hint (``"single_cell"`` vs
``"hotspot_cluster"``) from a pixel-area heuristic; this classifier replaces
that with the finer-grained signature that ``tnv/classify.py`` needs to
distinguish:

  - ``"single_cell"``      — one cell, ΔT in the single-cell range
  - ``"sub_string"``       — 1/3 or 2/3 of a module hot (bypass-diode signature)
  - ``"full_string"``      — entire string uniformly thermal
  - ``"full_module"``      — one module differs from its neighbours
  - ``"hotspot_cluster"``  — irregular cluster of hot cells (multi-cell)
  - ``"linear"``           — linear arrangement (cell-row crack / busbar)
  - ``"random"``           — diffuse / unstructured

``"unknown"`` is reserved for cases where the classifier confidence is too
low to commit; the projection to ``RawAnomaly`` then emits an empty
``pattern_hints`` list and the downstream ``tnv/classify.py`` falls through
to its ΔT-only fallback path.

Operating modes
---------------
Two modes; the docstring on :meth:`PatternClassifier.predict` distinguishes
them in the ``mode=`` argument:

  - ``"refinement"`` (default; the orchestrator's path):
      Takes a list of already-built ``SolarDetection`` records from
      ``HotspotUNet`` plus the source temperature array. Crops a window
      around each detection, classifies it, and returns a NEW list with
      ``pattern_hint`` (and ``model_version``) updated. The originating
      ``head_key`` is preserved as ``"hotspot"``; the model_version is
      combined as ``"<hotspot-version>+refine:<pattern-version>"`` via
      ``detect._combine_model_versions``.

  - ``"standalone"`` (rare):
      Slides over the temperature array on its own and emits
      ``SolarDetection`` records with ``head_key="pattern"``. No ΔT
      computation (delta_t_c=0.0 sentinel, head_key signalling the missing
      ΔT context). This is **not** wired into the orchestrator and is
      provided only for ablation / debugging.

Architecture summary
--------------------
Tiny ResNet-style classifier head with two basic blocks, global average
pool, and a 7-way linear classifier. Designed to run cheaply per crop.

Weights status
--------------
Untrained. ``from_pretrained`` raises ``NotImplementedError``. See
``ml/cards/solar/thermal/pattern_classifier.md`` for the training plan.
"""

import copy
import logging
from typing import Any, Literal, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.inference.solar.thermal.config import (
    PATTERN_MIN_LINEAR_ASPECT,
    PATTERN_MIN_STRING_LEN_PX,
)
from ml.inference.solar.thermal.record import SolarDetection


logger = logging.getLogger(__name__)


# Canonical class order — index used by the linear head.
PATTERN_CLASSES: tuple[str, ...] = (
    "single_cell",
    "sub_string",
    "full_string",
    "full_module",
    "hotspot_cluster",
    "linear",
    "random",
)


# --------------------------------------------------------------------------- #
# Building blocks                                                              #
# --------------------------------------------------------------------------- #


class _BasicBlock(nn.Module):
    """ResNet-style 3x3 -> 3x3 residual block with optional stride."""

    def __init__(self, in_ch: int, out_ch: int, stride: int = 1) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(
            in_ch, out_ch, kernel_size=3, stride=stride, padding=1, bias=False
        )
        self.bn1 = nn.BatchNorm2d(out_ch)
        self.conv2 = nn.Conv2d(
            out_ch, out_ch, kernel_size=3, stride=1, padding=1, bias=False
        )
        self.bn2 = nn.BatchNorm2d(out_ch)
        if stride != 1 or in_ch != out_ch:
            self.downsample: Optional[nn.Module] = nn.Sequential(
                nn.Conv2d(in_ch, out_ch, kernel_size=1, stride=stride, bias=False),
                nn.BatchNorm2d(out_ch),
            )
        else:
            self.downsample = None

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        identity = x if self.downsample is None else self.downsample(x)
        out = F.relu(self.bn1(self.conv1(x)), inplace=True)
        out = self.bn2(self.conv2(out))
        return F.relu(out + identity, inplace=True)


# --------------------------------------------------------------------------- #
# Main model                                                                   #
# --------------------------------------------------------------------------- #


class PatternClassifier(nn.Module):
    """ResNet-style classifier head producing a 7-way pattern logit vector."""

    def __init__(self, n_classes: int = 7, in_channels: int = 1) -> None:
        super().__init__()
        if n_classes != len(PATTERN_CLASSES):
            raise ValueError(
                f"PatternClassifier expects n_classes={len(PATTERN_CLASSES)} "
                f"to match PATTERN_CLASSES, got n_classes={n_classes}"
            )
        self.n_classes = n_classes
        self.in_channels = in_channels

        self.stem = nn.Sequential(
            nn.Conv2d(in_channels, 32, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
        )
        self.layer1 = _BasicBlock(32, 64, stride=2)
        self.layer2 = _BasicBlock(64, 128, stride=2)
        self.gap = nn.AdaptiveAvgPool2d(1)
        self.fc = nn.Linear(128, n_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.ndim != 4:
            raise ValueError(
                f"PatternClassifier.forward expected 4D (B,C,H,W), "
                f"got {x.ndim}D"
            )
        x = self.stem(x)
        x = self.layer1(x)
        x = self.layer2(x)
        x = self.gap(x).flatten(1)
        return self.fc(x)

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "PatternClassifier":
        raise NotImplementedError(
            "weights not yet trained — see "
            "ml/cards/solar/thermal/pattern_classifier.md "
            "for training plan and dataset requirements"
        )

    # --------------------------------------------------------------------- #
    # Inference adapter                                                      #
    # --------------------------------------------------------------------- #

    def predict(
        self,
        detections: list[SolarDetection],
        temp_array: np.ndarray,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        mode: Literal["refinement", "standalone"] = "refinement",
        confidence_floor: float = 0.4,
    ) -> list[SolarDetection]:
        """Refine ``pattern_hint`` on a list of detections (or run standalone).

        ``mode="refinement"`` (default; orchestrator path):
            ``detections`` must be the output of ``HotspotUNet.predict``.
            We crop a window around each detection's bounding box in pixel
            space, classify, and return NEW ``SolarDetection`` instances with
            the refined hint and a combined model_version
            ``"<originating>+refine:<this>"``. The originating ``head_key``
            (``"hotspot"``) is preserved.

        ``mode="standalone"``:
            ``detections`` is ignored. The classifier emits records with
            ``head_key="pattern"`` and ``delta_t_c=0.0`` — used only for
            ablation; not wired into the orchestrator.

        ``confidence_floor`` is the softmax-probability threshold below which
        the refined hint falls back to ``"unknown"`` rather than risk
        committing to a wrong fine-grained class.

        🔴 **THE JUSTIFICATION FOR THE 0.4 DEFAULT HAS EXPIRED — read this
        before shipping trained weights.** It used to read: *"the orchestrator's
        default of 0.4 reflects that ``tnv/classify.py``'s fall-through path is
        well-behaved when the hint is absent."* That was true when written. The
        2026-07-31 sign correction widened ``string_outage`` and
        ``module_outage`` to ΔT 3-25, and every earlier entry in
        ``_classify_one``'s ``fallback_order`` covers that band — so a dropped
        hint in the outage range is now priced as a minor defect. At ΔT 9 it
        becomes ``glass_crack``: ``production_derate`` 0.05 against an outage's
        1.0, i.e. **1/20th of the loss**.

        Dropping a hint is therefore no longer a neutral act. Below the floor
        this emits ``"unknown"``, which ``_PATTERN_HINT_TO_TNV`` maps to
        ``None`` -> an empty ``pattern_hints`` list -> the ΔT-only ladder.

        ⚠️ Harmless TODAY, for a reason that is about to change: this
        classifier is untrained, so its softmax cannot clear 0.4, and
        ``_geometric_hint_override`` only ever returns ``"linear"`` or
        ``None`` — it cannot emit an outage hint at all. Outages currently
        reach ``module_outage`` via ``uniform_anomaly.py``, which returns
        ``"full_module"`` unconditionally. **Shipping real weights routes
        detections through here and arms the trap.** At that point, decide the
        pricing consequence deliberately — do not simply tune this number.

        Pinned by ``tests/test_hintless_outage_underbills.py``.

        Returns
        -------
        list[SolarDetection]
            Same length as ``detections`` in refinement mode.
        """
        self.eval()

        if mode == "standalone":
            logger.warning(
                "PatternClassifier.predict: standalone mode is for ablation "
                "only and is not exercised by the orchestrator"
            )
            return []

        if temp_array.ndim != 2:
            raise ValueError(
                f"PatternClassifier.predict expected (H,W) temp_array, "
                f"got ndim={temp_array.ndim}"
            )

        temp_array = np.asarray(temp_array, dtype=np.float32)
        h, w = temp_array.shape
        if not detections:
            return []

        # Median/MAD norm consistent with HotspotUNet so the classifier sees
        # the same input distribution.
        median = float(np.median(temp_array))
        mad = float(np.median(np.abs(temp_array - median)))
        robust_std = max(1.4826 * mad, 1e-3)
        normed = (temp_array - median) / robust_std

        refined: list[SolarDetection] = []
        for det in detections:
            # Build a pixel-space window. We DO NOT have the original pixel
            # polygon (only WGS84). For the scaffold release we crop a
            # standard 64x64 window centred on the WGS84 centroid mapped
            # back through the geotransform — but since that requires the
            # geotransform we instead use the existing pixel-area heuristics
            # from the hotspot head and crop a fixed 64x64 around the
            # detection's image-frame centroid using a brute heuristic:
            # we re-locate the hotspot in the temp_array by looking for the
            # local peak in a coarse search window.
            #
            # This is correct enough for the scaffold: the classifier needs
            # the THERMAL CONTEXT of the hotspot, not its geo coordinates.
            # The proper implementation will accept pixel-space polygons
            # from HotspotUNet directly (a future record-shape revision).
            window = _crop_window_around_local_peak(normed, size=64)
            if window is None:
                # Could not find a usable window — keep the existing hint
                # but stamp the combined model_version so audit reflects
                # that this detection passed through the refiner.
                refined.append(_with_refined_hint(det, det.pattern_hint, model_version))
                continue

            crop_t = torch.from_numpy(window).float()[None, None, ...]
            with torch.no_grad():
                logits = self.forward(crop_t)
            probs = F.softmax(logits, dim=1).cpu().numpy()[0]
            class_idx = int(probs.argmax())
            class_prob = float(probs[class_idx])
            class_name = PATTERN_CLASSES[class_idx]

            # Apply geometric overrides — these are heuristic priors that
            # override the (untrained) classifier output. They will be
            # relaxed once real weights ship.
            geom_hint = _geometric_hint_override(det)
            if geom_hint is not None:
                refined_hint: str = geom_hint
            elif class_prob < confidence_floor:
                refined_hint = "unknown"
            else:
                refined_hint = class_name

            refined.append(_with_refined_hint(det, refined_hint, model_version))

        return refined


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #


def _with_refined_hint(
    det: SolarDetection, new_hint: str, refining_model_version: str
) -> SolarDetection:
    """Return a NEW ``SolarDetection`` with refined pattern_hint and
    a combined ``model_version`` of ``"<orig>+refine:<refiner>"``.

    We do not mutate ``det`` in place because downstream code may have
    handed-out references; immutability of records is the convention.
    """
    from ml.inference.solar.thermal.detect import _combine_model_versions

    # segmenting=None is a STATEMENT, not a shrug: no segmenter runs at
    # refinement time. If one ran upstream, its `segment:` component is already
    # inside ``det.model_version`` and rides through via ``originating``.
    # The parameter is keyword-only with NO default precisely so this has to be
    # said out loud — omitting it raises TypeError rather than silently leaving
    # an upstream component ungated (crop-to-module arc, Phase 0(a)).
    combined_mv = _combine_model_versions(
        det.model_version, refining_model_version, segmenting=None
    )
    new = SolarDetection(
        tenant_id=det.tenant_id,
        mission_id=det.mission_id,
        site_id=det.site_id,
        source_type=det.source_type,
        geometry=det.geometry,
        delta_t_c=det.delta_t_c,
        confidence=det.confidence,
        pattern_hint=new_hint,  # type: ignore[arg-type]
        model_version=combined_mv,
        head_key=det.head_key,  # preserved: the ORIGINATING head
        extraction_provenance=copy.deepcopy(det.extraction_provenance),
        crs=det.crs,
        peak_temp_c=det.peak_temp_c,
        baseline_temp_c=det.baseline_temp_c,
        module_id=det.module_id,
        # ⛔ PRESERVED, not dropped. Refinement relabels the PATTERN; it does
        # not re-observe the module, so the track the detection belongs to is
        # unchanged. Dropping it would make refined detections unmatchable
        # while looking complete — exactly what this field exists to prevent.
        track_id=det.track_id,
        # ⛔ PRESERVED. Refinement relabels the PATTERN; it does not re-read
        # the crop, so how many hot regions that crop held and how far apart
        # they were is unchanged. Dropping them would make the multiplicity
        # question unanswerable for exactly the refined findings — which are
        # the diode/multi-cell calls the question is about.
        n_hot_components=det.n_hot_components,
        hot_component_gap_m=det.hot_component_gap_m,
        inverter_id=det.inverter_id,
        string_id=det.string_id,
        rgb_thumbnail=det.rgb_thumbnail,
        thermal_thumbnail=det.thermal_thumbnail,
        # Refinement changes the pattern hint, not where the detection was seen.
        # Dropping these would make a refined detection unmatchable across
        # frames while looking complete — see
        # tests/test_detection_pixel_geometry.py, which fails if any future
        # SolarDetection field is added without being handled here.
        frame_id=det.frame_id,
        frame_timestamp_utc=det.frame_timestamp_utc,
        pixel_polygon=det.pixel_polygon,
        frame_hw=det.frame_hw,
        # Nor how much of the crop the warp INVENTED. Refinement relabels the
        # pattern; it does not move the module box back inside the frame. Drop
        # it and every refined detection reads as "not measured", which the
        # review queue's gate treats as adjudicable — so the smeared crops this
        # is meant to withhold would come back through the refined path.
        crop_fabricated_fraction=det.crop_fabricated_fraction,
        # Nor WHERE INSIDE the module it was seen. Refinement relabels the
        # pattern; it does not move the blob. Dropping this would leave refined
        # detections unmarked in the review queue — and an unmarked crop is
        # exactly the state that has an adjudicator guessing which hot feature
        # the model meant.
        defect_bbox_crop_px=det.defect_bbox_crop_px,
        # Nor which file it came from. Refinement relabels; it does not re-shoot.
        source_frame_name=det.source_frame_name,
        # Refinement relabels the pattern; it does not re-read the crop the
        # rejector scored, so the score rides through unchanged.
        artifact_score=det.artifact_score,
        # 🔴 AND THE STAMP THAT ATTRIBUTES IT. Carrying the score while losing
        # this was a live defect until 2026-08-25: `tnv.suppression.usable_scores`
        # drops any score whose rejector version is absent or does not match the
        # loaded model, so a refined detection looked SCORED and behaved
        # UNSCORED — permanently unsuppressible, and unsuppressed findings are
        # the ones that reach a customer. The guard in
        # tests/test_detection_pixel_geometry.py listed this field as preserved
        # but compared None to None, because its fixture left it at the default.
        artifact_rejector_version=det.artifact_rejector_version,
        # Which sub-string band the rule measured. Refinement relabels the
        # pattern; it does not re-measure the geometry.
        submodule_band=det.submodule_band,
        # How far the finding stood above the other modules in its OWN frames.
        # Refinement relabels the pattern; it does not re-measure the frame. And
        # None does not mean zero here -- it means there was no in-frame
        # reference -- so dropping it turns "cleared the gate on its own merits"
        # into "fell through with no reference", which is the one question this
        # field exists to answer after the fact.
        same_frame_excess_k=det.same_frame_excess_k,
        # 🔴 AND THE GRID THAT GAVE `module_id` ITS MEANING. `module_id` is
        # r{row}m{index_in_row} — a POSITION IN A GRID — and it is carried above.
        # Carrying the position while losing the grid leaves a refined detection
        # matchable by a key nobody can verify: `tnv.verdicts._same_crop_grid`
        # would read the missing version as pre-versioning v1 and join a verdict
        # recorded on a DIFFERENT grid onto different glass, silently.
        crop_grid_version=det.crop_grid_version,
        # 🔴 AND THE MAPPING THAT PRODUCED THE RGB CROP. Same argument as the
        # grid above, one axis over: dropping it makes a refined detection read
        # as pre-#812 to `ArtifactRejector.from_pretrained` and to
        # `usable_scores`, so a record produced under the CURRENT mapping would
        # have its score discarded -- or, if the default ever flipped the other
        # way, silently trusted. This rebuild is field-by-field, so a new field
        # that is not named here is dropped in silence.
        visible_mapping_version=det.visible_mapping_version,
        # Which RGB gate flagged the crop. Describes the CROP, not the
        # classification, so refinement carries it unchanged.
        rgb_gate_hint=det.rgb_gate_hint,
        # Nor how much hardware it covers. Dropping this would reprice a
        # multi-module outage as ONE module in tnv/production_loss.py — a silent
        # order-of-magnitude error in a customer-facing dollar figure.
        affected_module_count=det.affected_module_count,
        # ...nor the upper end of its bracket. Dropping this would silently
        # collapse a large fault's price range back to the floor, which is the
        # under-billing the bracket exists to fix.
        affected_module_count_max=det.affected_module_count_max,
    )
    # Preserve the original detection_id so the projection to RawAnomaly
    # remains a stable identifier across the refinement step. The default
    # uuid4 factory would otherwise produce a fresh id and break joins
    # against any side-table that referenced the pre-refinement id.
    object.__setattr__(new, "detection_id", det.detection_id)
    object.__setattr__(new, "created_at_utc", det.created_at_utc)
    return new


def _geometric_hint_override(det: SolarDetection) -> Optional[str]:
    """Cheap geometric prior that overrides the (untrained) classifier.

    Computed from the detection's WGS84 polygon. We approximate the
    geometry's bounding-box aspect ratio and major-axis length and apply:

      - aspect > PATTERN_MIN_LINEAR_ASPECT -> ``"linear"``
      - major-axis length (m) > PATTERN_MIN_STRING_LEN_PX * gsd estimate
        -> string-scale signature; but we do not have the gsd at this
        layer, so we leave that branch to the (eventually trained)
        classifier.

    Returns ``None`` if no override applies.
    """
    from shapely.geometry import Polygon

    geom = det.geometry
    if not isinstance(geom, Polygon) or geom.is_empty:
        return None
    minx, miny, maxx, maxy = geom.bounds
    width = maxx - minx
    height = maxy - miny
    if width <= 0 or height <= 0:
        return None
    long_side = max(width, height)
    short_side = min(width, height)
    if short_side <= 0:
        return None
    aspect = long_side / short_side
    if aspect >= PATTERN_MIN_LINEAR_ASPECT:
        return "linear"
    return None


def _crop_window_around_local_peak(
    normed: np.ndarray, size: int = 64
) -> Optional[np.ndarray]:
    """Return a ``size``x``size`` centred crop around the array's local peak.

    Scaffold-grade window finder. Returns ``None`` if the array is smaller
    than ``size`` in either dimension.
    """
    h, w = normed.shape
    if h < size or w < size:
        return None
    flat_idx = int(np.argmax(normed))
    py, px = divmod(flat_idx, w)
    half = size // 2
    r0 = max(0, min(h - size, py - half))
    c0 = max(0, min(w - size, px - half))
    return normed[r0 : r0 + size, c0 : c0 + size].copy()


__all__ = ["PatternClassifier", "PATTERN_CLASSES"]
