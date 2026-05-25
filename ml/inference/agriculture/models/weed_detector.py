from __future__ import annotations

"""
Weed Detector — statistical Excess Green head with row-mask subtraction.

This head is NOT a learned model — it's an ExG threshold + connected-component
shape-descriptor classifier. The scaffold release uses this as a baseline; a
learned head (likely a small detection-style network on RGB chips, fine-tuned
from a public weed-vs-crop dataset such as DeepWeeds or CropDeep) will
supersede it once trained.

Why baseline before learned
---------------------------
- ExG is a defensible chlorophyll-correlated index on linear-RGB orthos.
- Connected-component eccentricity is a cheap broadleaf-vs-grass discriminator
  that works well enough for an MVP punch-list — it's documented on the model
  card as a known weakness (rosette-form weeds defeat it).
- Operator-supplied crop-row geometry (``row_polygon_geojson``) is the only
  way to reliably distinguish in-row crop ExG from out-of-row weed ExG
  without a learned head.

Weights status
--------------
N/A — pure statistical. ``from_pretrained`` raises ``NotImplementedError``
to keep the head interface uniform with the learned heads above.
"""

import logging
from pathlib import Path
from typing import Any, Optional

import numpy as np

from ml.inference.agriculture._geo import (
    pixel_polygon_to_wgs84,
    polygon_area_in_acres,
)
from ml.inference.agriculture.config import (
    WEED_BROADLEAF_ECCENTRICITY_MAX,
    WEED_COVERAGE_SEVERITY_BINS,
    WEED_EXG_THRESHOLD,
)
from ml.inference.agriculture.record import AgricultureDetection


logger = logging.getLogger(__name__)


_MIN_WEED_BBOX_PX: int = 9
"""Minimum bounding-box area in pixels for a weed candidate (~3x3 px)."""


def _severity_from_coverage(fraction: float) -> str:
    """Map a weed coverage fraction to a severity tier."""
    if not np.isfinite(fraction) or fraction <= 0.0:
        return "none"
    if fraction >= WEED_COVERAGE_SEVERITY_BINS["high"]:
        return "high"
    if fraction >= WEED_COVERAGE_SEVERITY_BINS["medium"]:
        return "medium"
    if fraction >= WEED_COVERAGE_SEVERITY_BINS["low"]:
        return "low"
    return "monitor"


class WeedDetector:
    """ExG-based weed detector with optional row-mask subtraction."""

    @classmethod
    def from_pretrained(cls, weights_path: Optional[str] = None) -> "WeedDetector":
        """Scaffold guard (kept for interface parity with the learned heads)."""
        raise NotImplementedError(
            "weed detection is currently statistical (Excess Green + shape "
            "descriptor); the learned successor is pending — see "
            "ml/cards/agriculture/weed_detector.md"
        )

    # ------------------------------------------------------------------ #
    # Inference adapter                                                   #
    # ------------------------------------------------------------------ #

    def predict(
        self,
        data: dict[str, np.ndarray],
        capture_pose: Any,
        geotransform: Optional[tuple[float, ...]],
        crs: Optional[str],
        gsd_m_per_px: float,
        ambient: Any,
        field_context: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        data_classification: str,
        row_polygon_geojson: Optional[str | Path] = None,
    ) -> list[AgricultureDetection]:
        """Run ExG threshold + connected-component classification.

        Row-mask subtraction
        --------------------
        If ``row_polygon_geojson`` is supplied (and the extraction carries a
        geotransform + crs), the row polygons are rasterised into a
        boolean pixel mask via
        :func:`geo.rasterise.row_polygons_to_pixel_mask` and ExG-positive
        pixels INSIDE any row are treated as crop (not weeds) and excluded
        from the weed candidate mask before connected-component analysis.

        If reading or rasterising the GeoJSON fails, the head logs a
        warning and falls back to the no-rows path (OVER-COUNTS crop ExG
        as weed; documented on the model card). The head never raises on
        row-file problems.
        """
        # 1. RGB bands required.
        for k in ("red", "green", "blue"):
            if k not in data:
                raise ValueError(
                    f"WeedDetector.predict: required RGB band {k!r} missing "
                    f"from data; this head is RGB-only"
                )

        red = np.asarray(data["red"], dtype=np.float32)
        green = np.asarray(data["green"], dtype=np.float32)
        blue = np.asarray(data["blue"], dtype=np.float32)

        # Normalise uint8 RGB to [0, 1] if appropriate.
        if max(float(red.max()), float(green.max()), float(blue.max())) > 1.5:
            red = red / 255.0
            green = green / 255.0
            blue = blue / 255.0

        h, w = red.shape

        # 2. Excess Green index.
        exg = 2.0 * green - red - blue
        veg_mask = exg > WEED_EXG_THRESHOLD

        # 3. Morphological clean — lazy import for the dep gate.
        try:
            from skimage.measure import find_contours, label, regionprops
            from skimage.morphology import binary_closing, binary_opening, disk
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for WeedDetector.predict; install "
                "scikit-image to use the inference adapter"
            ) from exc

        veg_mask = binary_opening(veg_mask, disk(1))
        veg_mask = binary_closing(veg_mask, disk(2))

        # 4. Row-mask subtraction.  When a row GeoJSON is supplied AND the
        #    tile carries geotransform + crs, rasterise the rows into a
        #    pixel mask and subtract from the ExG candidate mask so crop
        #    foliage is not mis-classified as weed.
        if row_polygon_geojson is not None:
            if geotransform is None or crs is None:
                logger.warning(
                    "WeedDetector.predict: row_polygon_geojson supplied but "
                    "extraction lacks geotransform/crs — cannot rasterise "
                    "rows; proceeding WITHOUT row subtraction (will "
                    "over-count crop-as-weed)"
                )
            else:
                try:
                    from geo.rasterise import (
                        read_row_polygons_geojson,
                        row_polygons_to_pixel_mask,
                    )

                    rows_gdf = read_row_polygons_geojson(row_polygon_geojson)
                    crop_mask = row_polygons_to_pixel_mask(
                        rows_gdf,
                        geotransform,
                        crs,
                        (h, w),
                    )
                    veg_mask = veg_mask & ~crop_mask
                except (FileNotFoundError, ValueError) as exc:
                    logger.warning(
                        "WeedDetector.predict: row_polygon_geojson "
                        "read/parse failed (%s); proceeding without row "
                        "subtraction (will over-count crop-as-weed)",
                        exc,
                    )
                except Exception as exc:
                    logger.warning(
                        "WeedDetector.predict: row rasterisation failed "
                        "(%s); proceeding without row subtraction (will "
                        "over-count crop-as-weed)",
                        exc,
                    )
        else:
            logger.info(
                "WeedDetector.predict: no row_polygon_geojson supplied — "
                "all vegetation will be classified as weed; results will "
                "over-count"
            )

        # 5. Connected components on the weed mask.
        labelled = label(veg_mask.astype(np.uint8), connectivity=2)
        regions = regionprops(labelled)

        crop_type = getattr(field_context, "crop_type", "other")
        bbch = getattr(field_context, "growth_stage_bbch", None)
        growth_stage_label = getattr(field_context, "growth_stage_label", None)
        field_name = getattr(capture_pose, "field_name", None)
        modality = "rgb"

        detections: list[AgricultureDetection] = []
        dropped_geometry = 0
        for region in regions:
            min_r, min_c, max_r, max_c = region.bbox
            bbox_area = (max_r - min_r) * (max_c - min_c)
            if bbox_area < _MIN_WEED_BBOX_PX:
                continue

            sub_mask = labelled == region.label
            contours = find_contours(sub_mask.astype(np.float32), 0.5)
            if not contours:
                continue
            best_contour = max(contours, key=len)
            polygon_px = [(float(c), float(r)) for r, c in best_contour]

            wgs84_polygon = pixel_polygon_to_wgs84(
                polygon_px,
                geotransform,
                crs,
                pose=capture_pose,
                image_hw=(h, w),
                gsd_m_per_px=gsd_m_per_px,
            )
            if wgs84_polygon is None:
                dropped_geometry += 1
                continue

            # Eccentricity-based broadleaf/grass split.
            eccentricity = float(region.eccentricity)
            if eccentricity < WEED_BROADLEAF_ECCENTRICITY_MAX:
                weed_class = "broadleaf"
            else:
                weed_class = "grass"

            # Coverage = component area / region bbox area (pixel-domain). For
            # very small components this saturates; coverage is most meaningful
            # at the polygon level once tiles are aggregated downstream.
            coverage_fraction = (
                float(region.area) / float(bbox_area) if bbox_area > 0 else 0.0
            )
            severity = _severity_from_coverage(coverage_fraction)

            area_acres = polygon_area_in_acres(wgs84_polygon)

            # Scaffold confidence: explicitly below 0.5 so downstream routes
            # to human review.
            confidence = 0.35

            detections.append(
                AgricultureDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    modality=modality,
                    crop_type=crop_type,
                    geometry=wgs84_polygon,
                    head_key="weed",
                    confidence=confidence,
                    data_classification=data_classification,
                    model_version=model_version,
                    extraction_provenance=extraction_provenance,
                    field_name=field_name,
                    growth_stage_bbch=bbch,
                    growth_stage_label=growth_stage_label,
                    area_acres=area_acres,
                    weed_class=weed_class,
                    weed_coverage_fraction=coverage_fraction,
                    severity=severity,
                )
            )

        if dropped_geometry:
            logger.warning(
                "WeedDetector.predict: dropped %d component(s) due to "
                "projection failure (no geotransform/crs and no pose)",
                dropped_geometry,
            )
        return detections


__all__ = ["WeedDetector"]
