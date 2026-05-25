from __future__ import annotations

"""
Hyperspectral plume detector — robust z-score thresholding on a column-density map.

Inputs
------
A 2-D ``(H, W)`` ``np.ndarray`` of methane column density (units either
``"ppm_m"`` or ``"mol_per_m2"``; the contract validates this upstream). We
compute a robust background using the global median and the MAD (median
absolute deviation, scaled by 1.4826 to be an unbiased estimator of sigma for a
Gaussian background), threshold at ``HYPERSPECTRAL_Z_THRESHOLD`` sigmas, open
with a 3-pixel disk to drop salt-and-pepper, label connected components,
and emit one detection per component above ``HYPERSPECTRAL_MIN_PIXELS``.

Rate estimation is intentionally left as None — converting column density to
mass-flow requires per-pixel ground area (from ``geo/``) and a Gaussian-plume
inversion that lives in ``thermography/classify/methane.py``.
"""

import logging
from typing import Any, Optional

import numpy as np
from scipy.stats import median_abs_deviation
from shapely.geometry import Polygon
from skimage.measure import label, regionprops, find_contours
from skimage.morphology import binary_opening, disk

from ml.inference.oil_gas.methane._geo import _pixel_polygon_to_wgs84
from ml.inference.oil_gas.methane.config import (
    HYPERSPECTRAL_MIN_PIXELS,
    HYPERSPECTRAL_Z_THRESHOLD,
)
from ml.inference.oil_gas.methane.record import MethaneDetection


logger = logging.getLogger(__name__)


class HyperspectralPlumeDetector:
    """Robust-background-subtraction methane retrieval detector."""

    def predict(
        self,
        column_density_map: np.ndarray,
        units: str,
        capture_pose: Any,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
    ) -> list[MethaneDetection]:
        """
        Detect plume candidates in a methane column-density map.

        ``tenant_id`` / ``mission_id`` / ``site_id`` / ``model_version`` are
        keyword-only and have no defaults; the orchestrator in ``detect.py``
        passes the authoritative values. No ``"PLACEHOLDER"`` fallback exists
        — calling this method without them raises ``TypeError`` at the
        boundary (working agreement #2).
        """
        if column_density_map.ndim != 2:
            raise ValueError(
                "column_density_map must be 2-D (H, W); got "
                f"{column_density_map.shape}"
            )

        x = column_density_map.astype(np.float64, copy=False)

        # 1) Robust background.
        med = float(np.median(x))
        mad = float(median_abs_deviation(x, scale="normal", nan_policy="omit"))
        # ``scale="normal"`` is equivalent to the 1.4826 factor.
        if mad < 1e-12:
            logger.warning(
                "Hyperspectral background MAD is ~0; falling back to std. "
                "This usually means the input is degenerate (flat scene)."
            )
            mad = max(float(np.nanstd(x)), 1e-6)

        # 2) z-score map (note: scale=normal already applied to MAD).
        z = (x - med) / mad

        # 3) Threshold + morph open.
        bin_mask = z > HYPERSPECTRAL_Z_THRESHOLD
        bin_mask = binary_opening(bin_mask, footprint=disk(3))

        if not bin_mask.any():
            return []

        # 4) Label + regionprops.
        labels = label(bin_mask, connectivity=2)
        regions = regionprops(labels, intensity_image=z)

        detections: list[MethaneDetection] = []
        dropped_for_pose = 0
        h, w = bin_mask.shape
        for region in regions:
            if region.area < HYPERSPECTRAL_MIN_PIXELS:
                continue

            # Contour from the binary subimage.
            region_mask = labels == region.label
            contours = find_contours(region_mask.astype(np.float32), 0.5)
            if not contours:
                continue
            # Take longest contour. skimage returns (row, col) — flip to (x, y).
            contour = max(contours, key=len)
            pixel_polygon = [
                (int(round(p[1])), int(round(p[0]))) for p in contour
            ]
            if len(pixel_polygon) < 3:
                continue

            wgs84_poly = _pixel_polygon_to_wgs84(
                capture_pose,
                pixel_polygon,
                image_hw=(h, w),
                sensor="hyperspectral",
            )
            if wgs84_poly is None:
                dropped_for_pose += 1
                continue

            peak_z = float(region.intensity_max) if hasattr(
                region, "intensity_max"
            ) else float(z[region.coords[:, 0], region.coords[:, 1]].max())
            conf = float(np.clip(peak_z / 10.0, 0.0, 1.0))

            detections.append(
                MethaneDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    sensor_type="hyperspectral",
                    geometry=wgs84_poly,
                    confidence=conf,
                    model_version=model_version,
                    extraction_provenance=extraction_provenance,
                    # Column density -> mass requires per-pixel ground area
                    # and a plume-inversion model; deferred to classify stage.
                    estimated_leak_rate_kg_hr=None,
                )
            )

        if dropped_for_pose:
            logger.warning(
                "HyperspectralPlumeDetector.predict: dropped %d region(s) "
                "due to missing/invalid capture_pose",
                dropped_for_pose,
            )

        return detections


__all__ = ["HyperspectralPlumeDetector"]
