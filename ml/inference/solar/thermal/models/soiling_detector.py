from __future__ import annotations

"""
Statistical soiling detector — NOT an nn.Module.

Soiling (bird droppings, dust, leaf litter) shows on PV thermal imagery as
**broad, low-magnitude warm regions** because the soiled patch absorbs short-
wave radiation but the underlying cells stop producing current, leaving the
thermal contrast modest but spatially extensive. This is the opposite
signature from a hotspot (sharp local peak, narrow spatial extent).

A low-pass-residual + area-gate rule reproduces the IEC TS 62446-3 soiling
class signature without needing a trained head, and is the appropriate
baseline per cv-ml working agreement #2 ("baseline before fancy").

Algorithm
---------
1. Apply a large-kernel Gaussian low-pass (σ=15 px) to the temperature array.
2. Compute the residual: ``residual = lowpass - global_median``. Soiling
   shows as positive residuals; sharp hotspots wash out under the broad
   low-pass and do NOT contribute.
3. Threshold the residual at +1.0 °C; morph-open with disk(5) to clean
   single-pixel speckle.
4. Filter to connected components where:
     - ``area > SOILING_MIN_AREA_PX`` (broad regions only), AND
     - ``peak_residual < SOILING_MAX_RESIDUAL_C`` (excludes hotspots, which
       would also clear the area gate if the polygon were large).
5. Each surviving component becomes a ``SolarDetection`` with:
     - ``pattern_hint = "random"``     (diffuse, unstructured),
     - ``head_key    = "soiling"``,
     - ``delta_t_c   = peak_residual`` (signed; soiling is positive).

The IEC severity classification ultimately lives in ``tnv/classify.py``,
which keys ``[anomaly_classes.soiling]`` off the ``delta_t_c`` we emit and
the ``"soiling"`` pattern hint (when supplied by the panel-grid lookup or
the RGB ortho cross-check). For this scaffold we emit the ``"random"``
spatial hint and let the downstream pipeline classify the signature.

Weights status
--------------
N/A — this is a rule-based detector. ``from_pretrained`` does not exist on
this class. Tuning is done in ``ml/eval/solar/thermal/evaluate.py`` against
IRSAD-like soiling examples; thresholds promoted from there.
"""

import logging
from typing import Any, Optional

import numpy as np

from ml.inference.solar.thermal._geo import pixel_polygon_to_wgs84
from ml.inference.solar.thermal.frame_identity import frame_key_from_provenance
from ml.inference.solar.thermal.record import SolarDetection


logger = logging.getLogger(__name__)


# --- Soiling-detector thresholds --------------------------------------------
# These are detector-stage knobs; the IEC severity thresholds remain
# single-sourced in tnv/classify.py + config/iec_thresholds.toml.

SOILING_GAUSSIAN_SIGMA_PX: float = 15.0
"""Standard deviation of the low-pass kernel. ≈ several module widths at
typical GSD; large enough to wash out hotspots, narrow enough to retain
the soiling-region edges."""

SOILING_RESIDUAL_THRESHOLD_C: float = 1.0
"""°C threshold on (lowpass - global_median) above which a pixel is a
soiling candidate."""

SOILING_MIN_AREA_PX: int = 200
"""Minimum connected-component area. Below this the candidate is either a
small soiling deposit (handled by the hotspot head) or noise."""

SOILING_MAX_RESIDUAL_C: float = 4.0
"""Upper bound on the per-component peak residual. Above this, the
component is almost certainly a hotspot that survived the low-pass and
the hotspot head should claim it."""


class SoilingDetector:
    """Rule-based soiling detector. Not a torch ``nn.Module``."""

    def __init__(self) -> None:
        # No parameters to learn. Constructed by the orchestrator for parity
        # with the other heads; the empty ``__init__`` makes the lazy-cache
        # pattern in ``detect.py`` uniform.
        pass

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "SoilingDetector":
        """Rule-based — refuses to pretend to load weights."""
        raise NotImplementedError(
            "SoilingDetector is rule-based; there are no weights. Tune via "
            "ml/eval/solar/thermal/evaluate.py and update the constants in "
            "ml/inference/solar/thermal/models/soiling_detector.py"
        )

    def predict(
        self,
        temp_array: np.ndarray,
        geotransform: Optional[tuple[float, ...]],
        crs: Optional[str],
        gsd_m_per_px: float,
        extraction_provenance: dict,
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        model_version: str,
        source_type: str = "validated_ortho",
        capture_pose: Any = None,
        capture_timestamp_utc: Any = None,
        panel_mask: Optional[np.ndarray] = None,
    ) -> list[SolarDetection]:
        """Emit ``SolarDetection`` records for soiling candidates.

        Parameters mirror ``HotspotUNet.predict``. ``tenant_id`` /
        ``mission_id`` / ``site_id`` / ``model_version`` are required
        keyword-only (working agreement #2); calling without them raises
        ``TypeError`` at the boundary.

        ``panel_mask`` (rjpeg crop-to-module path): a boolean (H,W) panel-row mask
        from the segmenter. When supplied, the baseline median is computed over
        PANEL pixels (not the whole frame) and candidates are restricted to panel
        regions — without it, on a mostly-desert frame the broad warm ground is the
        classic soiling signature and the head fires on the desert, not the modules
        (measured: 12,030 soiling detections on the real 2026-07-14 flight, the same
        full-frame failure crop-to-module fixed for the hotspot head). None ⇒
        full-frame (the ortho path, where panels fill the tile).
        """
        if temp_array.ndim != 2:
            raise ValueError(
                f"SoilingDetector.predict expected (H,W) array, got ndim="
                f"{temp_array.ndim}"
            )
        temp_array = np.asarray(temp_array, dtype=np.float32)
        h, w = temp_array.shape

        # Lazy imports — scipy + skimage are heavy.
        try:
            from scipy.ndimage import gaussian_filter
            from skimage.measure import find_contours, label, regionprops
            from skimage.morphology import binary_opening, disk
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scipy and scikit-image are required for SoilingDetector; "
                "install both to use this head"
            ) from exc

        # A panel mask was SUPPLIED but is EMPTY (shape matches, no True pixels) ⇒ the
        # segmenter found no panels in this frame (bare desert). Soiling is a PANEL
        # defect, so emit NOTHING — do NOT fall back to the frame median, which paints
        # the hot desert as one giant "soiling" region. Measured: this empty-mask
        # fallback was 6,019 of 6,342 ground false positives on the real flight (95%),
        # the residual the panel-mask gate was meant to kill but didn't when no panels
        # were segmented. (panel_mask is None ⇒ the ortho path, where panels fill the
        # tile ⇒ full-frame baseline below is correct.)
        if (
            panel_mask is not None
            and getattr(panel_mask, "shape", None) == temp_array.shape
            and not np.asarray(panel_mask).any()
        ):
            return []

        # Baseline over PANEL pixels when a mask is supplied — otherwise the desert
        # sets the median and every warm ground patch reads as soiling.
        use_mask = (
            panel_mask is not None
            and getattr(panel_mask, "shape", None) == temp_array.shape
            and bool(np.asarray(panel_mask).any())
        )
        if use_mask:
            panel_mask = np.asarray(panel_mask, dtype=bool)
            global_median = float(np.median(temp_array[panel_mask]))
        else:
            global_median = float(np.median(temp_array))

        # 1. Low-pass.
        lowpass = gaussian_filter(temp_array, sigma=SOILING_GAUSSIAN_SIGMA_PX)
        # 2. Residual.
        residual = lowpass - global_median
        # 3. Threshold + morph clean.
        bin_mask = residual > SOILING_RESIDUAL_THRESHOLD_C
        bin_mask = binary_opening(bin_mask, disk(5))
        # Restrict candidates to panel regions — soiling is on modules, not desert.
        if use_mask:
            bin_mask = bin_mask & panel_mask

        labelled = label(bin_mask.astype(np.uint8), connectivity=2)
        regions = regionprops(labelled)

        detections: list[SolarDetection] = []
        dropped_geometry = 0
        for region in regions:
            if region.area <= SOILING_MIN_AREA_PX:
                continue

            sub_mask = labelled == region.label
            peak_residual = float(residual[sub_mask].max())
            # 4. Hotspot-exclusion gate.
            if peak_residual >= SOILING_MAX_RESIDUAL_C:
                continue

            contours = find_contours(sub_mask.astype(np.float32), 0.5)
            if not contours:
                continue
            best_contour = max(contours, key=len)
            polygon_px = [(float(c), float(r)) for r, c in best_contour]

            wgs84_polygon = pixel_polygon_to_wgs84(
                polygon_px,
                geotransform,
                crs,
                capture_pose=capture_pose,
                image_hw=(h, w),
                gsd_m_per_px=gsd_m_per_px,
            )
            if wgs84_polygon is None:
                dropped_geometry += 1
                continue

            peak_temp = float(temp_array[sub_mask].max())
            baseline_temp = global_median
            delta_t_c = peak_temp - baseline_temp

            # Confidence: scaffold heuristic — saturates at residual = 3 °C.
            conf = float(np.clip(peak_residual / 3.0, 0.0, 1.0))

            detections.append(
                SolarDetection(
                    tenant_id=tenant_id,
                    mission_id=mission_id,
                    site_id=site_id,
                    source_type=source_type,
                    geometry=wgs84_polygon,
                    delta_t_c=delta_t_c,
                    peak_temp_c=peak_temp,
                    baseline_temp_c=baseline_temp,
                    confidence=conf,
                    pattern_hint="random",
                    model_version=model_version,
                    head_key="soiling",
                    extraction_provenance=extraction_provenance,
                    # This head runs on the WHOLE frame, so `polygon_px` and
                    # `(h, w)` are already frame-space — unlike the hotspot head
                    # on the crop path, whose coordinates are crop-relative and
                    # which therefore leaves these None.
                    frame_id=frame_key_from_provenance(extraction_provenance),
                    frame_timestamp_utc=capture_timestamp_utc,
                    pixel_polygon=polygon_px,
                    frame_hw=(h, w),
                )
            )

        if dropped_geometry:
            logger.warning(
                "SoilingDetector.predict: dropped %d candidate(s) due to "
                "projection failure",
                dropped_geometry,
            )

        return detections


__all__ = [
    "SoilingDetector",
    "SOILING_GAUSSIAN_SIGMA_PX",
    "SOILING_RESIDUAL_THRESHOLD_C",
    "SOILING_MIN_AREA_PX",
    "SOILING_MAX_RESIDUAL_C",
]
