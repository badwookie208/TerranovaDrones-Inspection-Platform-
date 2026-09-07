from __future__ import annotations

"""
Substation corona / UV discharge detector.

What it does
------------
Consumes a solar-blind UV photon-count map (typically Ofil DayCor or
CoroCAM output, integrated over the configured window in
``photon_count_per_minute`` or the dimensionless ``discharge_intensity``
unit). Emits one ``SubstationDetection`` per connected-component
discharge region above the ``CORONA_DISCHARGE_THRESHOLDS["minor"]``
threshold.

Why corona detection is statistical, not learned (scaffold)
-----------------------------------------------------------
Real corona detection is a thresholded statistical operation: photon
counts above ambient for a sustained integration window indicate a
discharge site. CNN-based corona classifiers exist but require very
large labelled datasets that we do not have yet. The scaffold here is a
threshold + connected-component + intensity-summing pipeline that
matches the vendor-provided field workflow. A learned variant (trained
on operator-confirmed corona sites) is on the candidate stage roadmap;
see the model card.

Corona severity bins
--------------------
NETA does NOT define corona severity tiers. The thresholds in
``config.CORONA_DISCHARGE_THRESHOLDS`` are scaffold defaults
(``minor``/``major``/``critical``, in photons/min). They MUST be
re-calibrated per-utility against confirmed corona sites before any
production deployment — see the model card "Regulatory note" section.

Component attribution
---------------------
A corona discharge maps to a discharge SITE (a sharp electrode, a
contaminated insulator surface, a damaged shed), not necessarily to a
single named component. We emit ``component_class="unknown"`` for the
scaffold and let the review-UI overlay the corona detection on top of a
component detection from a concurrent visual-RGB pass. A future
candidate-stage extension will use cross-modality registration to
resolve component attribution at detection time.
"""

import logging
from typing import Any, Optional

import numpy as np

from ml.inference.substation._geo import pixel_polygon_to_wgs84
from ml.inference.substation.config import CORONA_DISCHARGE_THRESHOLDS
from ml.inference.substation.record import SubstationDetection


logger = logging.getLogger(__name__)


_MIN_REGION_AREA_PX: int = 10
"""Connected-component pixel-area floor before a discharge region is even
considered. Below this we are at single-pixel sensor noise."""


def _bucket_discharge_intensity(intensity: float) -> Optional[str]:
    """Return the corona severity tier slug for a discharge intensity.

    Tier boundaries from ``CORONA_DISCHARGE_THRESHOLDS``:

      < minor                       -> ``None`` (caller drops the detection)
      [minor, major)                -> "minor"
      [major, critical)             -> "major"
      >= critical                   -> "critical"

    These are scaffold defaults; vendor-empirical until per-utility
    calibration is performed.
    """
    minor_thr = float(CORONA_DISCHARGE_THRESHOLDS["minor"])
    major_thr = float(CORONA_DISCHARGE_THRESHOLDS["major"])
    crit_thr = float(CORONA_DISCHARGE_THRESHOLDS["critical"])
    if intensity < minor_thr:
        return None
    if intensity < major_thr:
        return "minor"
    if intensity < crit_thr:
        return "major"
    return "critical"


class CoronaDetector:
    """Statistical corona discharge detector for substation UV imagery."""

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "CoronaDetector":
        """Scaffold guard: no learned discharge classifier yet."""
        raise NotImplementedError(
            "weights not yet trained — see "
            "ml/cards/substation/corona_detector.md "
            "for the learned-classifier training plan and dataset "
            "requirements (operator-confirmed corona sites)"
        )

    # ------------------------------------------------------------------ #
    # Inference adapter                                                   #
    # ------------------------------------------------------------------ #

    def predict(
        self,
        data: np.ndarray,
        capture_pose: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        nerc_cip_classification: str,
        bay_id: str,
        bay_name: Optional[str],
        voltage_level_kv: float,
    ) -> list[SubstationDetection]:
        """Run corona detection on a photon-count map and emit records.

        Pipeline:
          1. Threshold at ``CORONA_DISCHARGE_THRESHOLDS["minor"]``.
          2. Connected-component label (drop components below
             ``_MIN_REGION_AREA_PX``).
          3. Compute the sum of photons/min within each region as the
             ``discharge_intensity`` for that detection.
          4. Bucket into a corona severity tier; below ``"minor"`` the
             detection is dropped (the threshold gate above).
          5. Derive a contour, project to WGS84, emit a
             ``SubstationDetection`` with ``head_key="corona"``.

        Returns ``[]`` on an empty / sub-threshold map.
        """
        data = np.asarray(data, dtype=np.float32)
        if data.ndim != 2:
            raise ValueError(
                "CoronaDetector.predict expected a (H,W) photon-count array, "
                f"got ndim={data.ndim}"
            )
        h, w = data.shape

        try:
            from skimage.measure import find_contours, label, regionprops
            from skimage.morphology import binary_closing, binary_opening, disk
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for CoronaDetector.predict; "
                "install scikit-image to use the inference adapter"
            ) from exc

        minor_thr = float(CORONA_DISCHARGE_THRESHOLDS["minor"])
        bin_mask = data >= minor_thr
        bin_mask = binary_opening(bin_mask, disk(1))
        bin_mask = binary_closing(bin_mask, disk(2))

        labelled = label(bin_mask.astype(np.uint8), connectivity=2)
        regions = regionprops(labelled)

        detections: list[SubstationDetection] = []
        dropped_geometry = 0
        for region in regions:
            if region.area < _MIN_REGION_AREA_PX:
                continue

            sub_mask = labelled == region.label
            # Discharge intensity = total photons/min within the region.
            intensity = float(np.sum(data[sub_mask]))
            tier = _bucket_discharge_intensity(intensity)
            if tier is None:
                # Sub-minor — drop the detection rather than emit a
                # candidate with no tier (corona has no "monitor" floor).
                continue

            contours = find_contours(sub_mask.astype(np.float32), 0.5)
            if not contours:
                continue
            best_contour = max(contours, key=len)
            polygon_px = [(float(c), float(r)) for r, c in best_contour]

            wgs84_polygon = pixel_polygon_to_wgs84(
                polygon_px,
                geotransform=None,
                crs=None,
                pose=capture_pose,
                image_hw=(h, w),
                # The scale comes from the recorded standoff, carried on the
                # pose. Absent it the projector refuses rather than deriving
                # one from the altitude field -- which produced positions ~20x
                # out, silently.
                gsd_m_per_px=getattr(capture_pose, "gsd_m_per_px", None),
            )
            if wgs84_polygon is None:
                dropped_geometry += 1
                continue

            # Confidence proxy: how far above the minor threshold the peak
            # pixel sits, saturating at 1.0. Crude but honest for the
            # scaffold; a learned classifier replaces this in the
            # candidate stage.
            peak = float(np.max(data[sub_mask]))
            major_thr = float(CORONA_DISCHARGE_THRESHOLDS["major"])
            denom = max(major_thr - minor_thr, 1e-3)
            confidence = float(np.clip((peak - minor_thr) / denom, 0.0, 1.0))

            detections.append(
                SubstationDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    modality="uv_corona",
                    bay_id=bay_id,
                    bay_name=bay_name,
                    voltage_level_kv=float(voltage_level_kv),
                    component_class="unknown",
                    component_material=None,
                    geometry=wgs84_polygon,
                    confidence=confidence,
                    nerc_cip_classification=nerc_cip_classification,
                    model_version=model_version,
                    head_key="corona",
                    extraction_provenance=extraction_provenance,
                    discharge_intensity=intensity,
                    severity_tier=tier,
                )
            )

        if dropped_geometry:
            logger.warning(
                "CoronaDetector.predict: dropped %d region(s) due to "
                "projection failure (no geotransform/crs and no pose)",
                dropped_geometry,
            )

        return detections


__all__ = ["CoronaDetector"]
