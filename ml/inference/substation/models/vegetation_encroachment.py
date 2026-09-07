from __future__ import annotations

"""
Vegetation encroachment detector for substation visual RGB imagery.

What it does
------------
Reads a ``(H, W, 3)`` uint8 RGB image (the ``"visual_rgb"`` modality of
``SubstationExtraction``) and emits one ``SubstationDetection`` per
connected-component vegetation region above the
``VEGETATION_MIN_BBOX_PX`` bounding-box-area floor.

How it works (scaffold)
-----------------------
ExGreen index (``2*G - R - B``) is a robust, lightweight vegetation
discriminator in true-colour imagery. We threshold the index, clean with
morphology, label connected components, and emit per-component records.
A learned semantic segmentation head (DeepLab-style) is the candidate-
stage upgrade path; the model card lists the dataset requirements.

What this head intentionally does NOT do
----------------------------------------
- **Height estimation.** Encroachment severity ultimately depends on
  CLEARANCE DISTANCE to live conductors, which requires structure-from-
  motion or LiDAR-derived heights. That lives in ``geo/`` (photogrammetry
  pipeline) and is intentionally STUB here:
  ``SubstationDetection.vegetation_height_estimate_m = None`` always.
  The model card flags this as a scaffold-only limitation.

- **Phase / bay attribution.** Vegetation can grow in the ROW between
  bays; the detector emits geometry only and lets the review-UI overlay
  the bay registry to map the polygon to the correct bay context. We
  STILL stamp ``bay_id`` / ``bay_name`` from the load_context for record
  consistency.

Scaffold severity heuristic
---------------------------
The severity tier is a bbox-area proxy:

  >1000 px -> "major"
  >500 px  -> "minor"
  else     -> "monitor"

This is scaffold-only and DOCUMENTED as such in the model card. Real
severity depends on clearance distance (m) per NESC §232 / OSHA 1910.269
minimum approach distance tables. Do NOT promote this head past
``-scaffold`` without that clearance computation.
"""

import logging
from typing import Any, Optional

import numpy as np

from ml.inference.substation._geo import pixel_polygon_to_wgs84
from ml.inference.substation.config import VEGETATION_MIN_BBOX_PX
from ml.inference.substation.record import SubstationDetection


logger = logging.getLogger(__name__)


def _bbox_area_to_tier(bbox_area_px: int) -> str:
    """Scaffold severity heuristic — bbox area only.

    DO NOT promote past -scaffold without a real clearance computation.
    See module docstring.
    """
    if bbox_area_px > 1000:
        return "major"
    if bbox_area_px > 500:
        return "minor"
    return "monitor"


class VegetationEncroachmentDetector:
    """Statistical vegetation-encroachment detector for substation RGB."""

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "VegetationEncroachmentDetector":
        """Scaffold guard: no learned vegetation segmentation yet."""
        raise NotImplementedError(
            "weights not yet trained — see "
            "ml/cards/substation/vegetation_encroachment.md "
            "for the learned-segmentation training plan"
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
        """Run ExGreen vegetation detection and emit per-region records.

        ``data`` MUST be ``(H, W, 3)`` uint8 sRGB (the ``"uint8"`` units
        case of the visual_rgb modality). The ``"linear"`` units case
        (float32 linear-light) is also accepted; we scale to [0, 1] if the
        max value is > 1.5 to avoid double-normalising.

        Returns ``[]`` when no vegetation region meets the
        ``VEGETATION_MIN_BBOX_PX`` floor.
        """
        data = np.asarray(data)
        if data.ndim != 3 or data.shape[2] != 3:
            raise ValueError(
                "VegetationEncroachmentDetector.predict expected (H,W,3) "
                f"RGB, got shape={data.shape}"
            )
        h, w, _ = data.shape

        rgb = data.astype(np.float32)
        if rgb.max() > 1.5:
            rgb = rgb / 255.0

        r = rgb[..., 0]
        g = rgb[..., 1]
        b = rgb[..., 2]
        # Excess Green Index (Woebbecke et al. 1995).
        ex_green = 2.0 * g - r - b
        # Threshold: 0.1 is a conservative band, well-separated from
        # uniformly-grey gravel / concrete which has ex_green ≈ 0.
        veg_mask = ex_green > 0.1

        try:
            from skimage.measure import find_contours, label, regionprops
            from skimage.morphology import binary_closing, binary_opening, disk
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for "
                "VegetationEncroachmentDetector.predict; install "
                "scikit-image to use the inference adapter"
            ) from exc

        veg_mask = binary_opening(veg_mask, disk(2))
        veg_mask = binary_closing(veg_mask, disk(3))

        labelled = label(veg_mask.astype(np.uint8), connectivity=2)
        regions = regionprops(labelled)

        detections: list[SubstationDetection] = []
        dropped_geometry = 0
        for region in regions:
            min_r, min_c, max_r, max_c = region.bbox
            bbox_area = int((max_r - min_r) * (max_c - min_c))
            if bbox_area < VEGETATION_MIN_BBOX_PX:
                continue

            sub_mask = labelled == region.label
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

            tier = _bbox_area_to_tier(bbox_area)
            # Confidence proxy: mean ExGreen value over the region,
            # clamped to [0, 1]. Statistical proxy until a learned head
            # lands.
            confidence = float(
                np.clip(ex_green[sub_mask].mean(), 0.0, 1.0)
            )

            detections.append(
                SubstationDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    modality="visual_rgb",
                    bay_id=bay_id,
                    bay_name=bay_name,
                    voltage_level_kv=float(voltage_level_kv),
                    component_class="unknown",
                    component_material=None,
                    geometry=wgs84_polygon,
                    confidence=confidence,
                    nerc_cip_classification=nerc_cip_classification,
                    model_version=model_version,
                    head_key="vegetation",
                    extraction_provenance=extraction_provenance,
                    vegetation_height_estimate_m=None,  # photogrammetry stub
                    severity_tier=tier,
                )
            )

        if dropped_geometry:
            logger.warning(
                "VegetationEncroachmentDetector.predict: dropped %d region(s) "
                "due to projection failure (no geotransform/crs and no pose)",
                dropped_geometry,
            )

        return detections


__all__ = ["VegetationEncroachmentDetector"]
