from __future__ import annotations

"""
Crop Stress Segmenter — multispectral/hyperspectral vigor segmentation.

Architecture summary
--------------------
- Small 3-stage U-Net (Conv-BN-ReLU) producing per-pixel 4-class vigor logits:
  ``{high, medium, low, none}``. The ``"none"`` class is "not canopy" (water,
  bare soil, residue, hard infrastructure).
- A separate sigmoid confidence head co-trained with the segmentation logits.
- No temporal block; agriculture extractions are tile-static.

Input
-----
``forward`` accepts ``(B, C, H, W)`` where ``C`` matches ``in_channels``.
The ``predict`` adapter assembles ``C`` from whichever of NDVI / NDRE /
GNDVI / SAVI / MCARI / NIR are present in ``extraction.data``. If none of
them are present the head raises a ``ValueError`` — that's the orchestrator's
signal that the modality dispatch is wrong (RGB-only data should not be
routed here).

Weights status
--------------
Untrained. ``from_pretrained`` raises ``NotImplementedError`` per scaffold
rules. See ``ml/cards/agriculture/crop_stress_segmenter.md`` for the
training plan, dataset candidates (Agriculture-Vision, USDA NASS quick-stats
benchmarks), and held-out-site protocol.
"""

import logging
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.inference.agriculture._geo import (
    pixel_polygon_to_wgs84,
    polygon_area_in_acres,
)
from ml.inference.agriculture.config import (
    STRESS_SEVERITY_BINS_BY_DEFICIT,
    VIGOR_NDVI_BINS,
    CROP_STAGE_VIGOR_BINS,
    NDVI_WATER_THRESHOLD,
    NDVI_BARE_SOIL_THRESHOLD,
)
from ml.inference.agriculture.record import AgricultureDetection


logger = logging.getLogger(__name__)


# Index keys we know how to stack as input channels — order matters here
# because the same order is implicitly the channel order of the network's
# untrained weights once those land.
_INDEX_INPUT_ORDER: tuple[str, ...] = ("ndvi", "ndre", "gndvi", "savi", "mcari")

# Vigor class index <-> label mapping for the 4-class segmentation head.
_VIGOR_LABELS: tuple[str, ...] = ("high", "medium", "low", "none")

# Minimum connected-component area (pixels) we emit a record for.
_MIN_COMPONENT_PX: int = 100


# ---------------------------------------------------------------------------- #
# U-Net building blocks                                                         #
# ---------------------------------------------------------------------------- #


class _DoubleConv(nn.Module):
    """(Conv3x3 -> BN -> ReLU) x 2."""

    def __init__(self, in_ch: int, out_ch: int) -> None:
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.block(x)


class _Down(nn.Module):
    def __init__(self, in_ch: int, out_ch: int) -> None:
        super().__init__()
        self.op = nn.Sequential(nn.MaxPool2d(2), _DoubleConv(in_ch, out_ch))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.op(x)


class _Up(nn.Module):
    def __init__(self, in_ch: int, skip_ch: int, out_ch: int) -> None:
        super().__init__()
        self.up = nn.ConvTranspose2d(in_ch, in_ch // 2, kernel_size=2, stride=2)
        self.conv = _DoubleConv(in_ch // 2 + skip_ch, out_ch)

    def forward(self, x: torch.Tensor, skip: torch.Tensor) -> torch.Tensor:
        x = self.up(x)
        diff_y = skip.size(2) - x.size(2)
        diff_x = skip.size(3) - x.size(3)
        x = F.pad(
            x,
            [diff_x // 2, diff_x - diff_x // 2, diff_y // 2, diff_y - diff_y // 2],
        )
        x = torch.cat([skip, x], dim=1)
        return self.conv(x)


# ---------------------------------------------------------------------------- #
# Resolve vigor bins per crop / growth stage                                    #
# ---------------------------------------------------------------------------- #


def _resolve_vigor_bins(
    crop_type: Optional[str], bbch: Optional[int]
) -> dict[str, tuple[float, float]]:
    """Pick the most specific bin table for the given crop / stage.

    Order of preference:
      1. Exact (crop_type, bbch) match in CROP_STAGE_VIGOR_BINS.
      2. (crop_type, bbch_min..bbch_max) range match in CROP_STAGE_VIGOR_BINS.
      3. VIGOR_NDVI_BINS universal fallback.
    """
    if crop_type is None or bbch is None:
        return VIGOR_NDVI_BINS
    for (crop, lo, hi), bins in CROP_STAGE_VIGOR_BINS.items():
        if crop == crop_type and lo <= bbch <= hi:
            return bins
    return VIGOR_NDVI_BINS


def _severity_from_deficit(deficit: float) -> str:
    """Map an NDVI deficit-vs-field-median to a severity tier."""
    if not np.isfinite(deficit):
        return "none"
    if deficit >= 0.0:
        return "none"
    for severity, (lo, hi) in STRESS_SEVERITY_BINS_BY_DEFICIT.items():
        # bins are (lo_inclusive, hi_exclusive); more-negative is worse, so
        # the natural test is lo <= deficit < hi where hi <= 0.
        if lo <= deficit < hi:
            return severity
    return "none"


# ---------------------------------------------------------------------------- #
# Main model                                                                    #
# ---------------------------------------------------------------------------- #


class CropStressSegmenter(nn.Module):
    """4-class vigor segmentation for multispectral / hyperspectral crops."""

    def __init__(self, in_channels: int = 5, base_channels: int = 32) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.base_channels = base_channels

        c1 = base_channels
        c2 = base_channels * 2
        c3 = base_channels * 4
        c4 = base_channels * 8

        self.inc = _DoubleConv(in_channels, c1)
        self.down1 = _Down(c1, c2)
        self.down2 = _Down(c2, c3)
        self.down3 = _Down(c3, c4)

        self.up1 = _Up(in_ch=c4, skip_ch=c3, out_ch=c3)
        self.up2 = _Up(in_ch=c3, skip_ch=c2, out_ch=c2)
        self.up3 = _Up(in_ch=c2, skip_ch=c1, out_ch=c1)

        self.vigor_head = nn.Conv2d(c1, 4, kernel_size=1)  # 4 classes
        self.conf_head = nn.Conv2d(c1, 1, kernel_size=1)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        if x.ndim != 4:
            raise ValueError(
                f"CropStressSegmenter.forward expected 4D (B,C,H,W), got "
                f"{x.ndim}D"
            )
        e1 = self.inc(x)
        e2 = self.down1(e1)
        e3 = self.down2(e2)
        e4 = self.down3(e3)
        d = self.up1(e4, e3)
        d = self.up2(d, e2)
        d = self.up3(d, e1)
        vigor_logits = self.vigor_head(d)
        confidence = torch.sigmoid(self.conf_head(d))
        return {"vigor_logits": vigor_logits, "confidence": confidence}

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "CropStressSegmenter":
        """Load a trained ``CropStressSegmenter`` checkpoint.

        Parameters
        ----------
        weights_path
            Path to a ``torch.save``d dict with a ``model_state_dict`` key.
            If ``None``, defaults to the synthetic-trained candidate at
            ``ml/training/agriculture/checkpoints/crop_stress_segmenter-0.1.0-candidate.pt``.

        Returns
        -------
        CropStressSegmenter
            Model in ``eval()`` mode with the checkpoint weights loaded.

        Raises
        ------
        FileNotFoundError
            If the resolved checkpoint path does not exist.

        Notes
        -----
        The current ``-candidate`` checkpoint was trained on synthetic
        5-channel vegetation-index tiles (see
        ``ml/cards/agriculture/crop_stress_segmenter.md``). It exists to
        demonstrate the training pipeline composes end-to-end and to give
        downstream callers a real ``from_pretrained`` to exercise; it is
        NOT production-ready. The path to ``-shadow`` requires a real
        labelled corpus (Agriculture-Vision under documented license, or
        customer field captures gated by a farmer-data-privacy agreement).
        """
        from pathlib import Path

        if weights_path is None:
            # __file__ = repo_root/ml/inference/agriculture/models/crop_stress_segmenter.py
            # parents[4] walks: models -> agriculture -> inference -> ml -> repo_root
            here = Path(__file__).resolve()
            repo_root = here.parents[4]
            weights_path = str(
                repo_root
                / "ml" / "training" / "agriculture"
                / "checkpoints"
                / "crop_stress_segmenter-0.1.0-candidate.pt"
            )

        ckpt_path = Path(weights_path)
        if not ckpt_path.is_file():
            raise FileNotFoundError(
                f"CropStressSegmenter.from_pretrained: checkpoint not found at {ckpt_path}. "
                "Run scripts/train_agriculture_crop_stress_synthetic.py to produce "
                "the candidate checkpoint, or pass a custom weights_path."
            )

        state = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        if isinstance(state, dict) and "model_state_dict" in state:
            state = state["model_state_dict"]

        model = cls()
        model.load_state_dict(state)
        model.eval()
        logger.info(
            "CropStressSegmenter.from_pretrained: loaded weights from %s", ckpt_path,
        )
        return model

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
    ) -> list[AgricultureDetection]:
        """Run the segmenter and emit per-component stress detections.

        Required upstream signals
        -------------------------
        At least one of NDVI / NDRE / GNDVI / SAVI / MCARI must be present in
        ``data``. NDVI in particular is required for the field-median deficit
        computation; the head raises ``ValueError`` if NDVI is absent — that's
        the orchestrator's signal that the dispatch is wrong (RGB-only data
        should not have reached this head).
        """
        self.eval()

        # 1. Assemble input stack from whichever vegetation indices are
        #    available. NDVI is mandatory because it backs the field-median
        #    deficit signal that severity tiers depend on.
        if "ndvi" not in data:
            raise ValueError(
                "CropStressSegmenter.predict: NDVI is required in data — "
                "this head is multispectral/hyperspectral only; orchestrator "
                "should route RGB-only extractions to other heads"
            )

        present_indices: list[str] = [k for k in _INDEX_INPUT_ORDER if k in data]
        if not present_indices:
            raise ValueError(
                "CropStressSegmenter.predict: no vegetation indices present in "
                "data; expected at least one of "
                f"{_INDEX_INPUT_ORDER}"
            )

        # Stack to (1, C, H, W).
        stack = np.stack(
            [np.asarray(data[k], dtype=np.float32) for k in present_indices],
            axis=0,
        )

        # Replace NaN with channel-median for forward pass (untrained scaffold
        # — robust to occasional NaN at canopy edges).
        for c_idx in range(stack.shape[0]):
            ch = stack[c_idx]
            if np.isnan(ch).any():
                med = float(np.nanmedian(ch))
                ch = np.where(np.isnan(ch), med, ch)
                stack[c_idx] = ch

        h, w = stack.shape[1], stack.shape[2]
        x = torch.from_numpy(stack).float().unsqueeze(0)  # (1, C, H, W)

        # 2. Pad to multiple of 8 for the 3-down U-Net.
        pad_h = (8 - h % 8) % 8
        pad_w = (8 - w % 8) % 8
        if pad_h or pad_w:
            x = F.pad(x, (0, pad_w, 0, pad_h), mode="reflect")

        # 3. Channel-count guard: this scaffold accepts whatever channel count
        #    we stacked; we monkey-patch the input conv if it doesn't match
        #    the constructor's ``in_channels``. In production this would be
        #    fixed at training time. Log so the next-pass training engineer
        #    sees that the first-layer weights were silently reset.
        if x.shape[1] != self.inc.block[0].in_channels:
            logger.warning(
                "CropStressSegmenter: runtime channel-count mismatch — resetting first conv "
                "(constructed in_channels=%d, runtime channels=%d). Weights are untrained.",
                self.inc.block[0].in_channels, x.shape[1],
            )
            self.inc = _DoubleConv(x.shape[1], self.base_channels)

        with torch.no_grad():
            out = self.forward(x)

        vigor_logits = out["vigor_logits"][0].cpu().numpy()  # (4, H, W)
        conf_map = out["confidence"][0, 0].cpu().numpy()
        if pad_h or pad_w:
            vigor_logits = vigor_logits[:, :h, :w]
            conf_map = conf_map[:h, :w]

        vigor_pred = np.argmax(vigor_logits, axis=0).astype(np.int16)  # (H, W)

        # 4. Field-median NDVI excluding bare soil (which subsumes water,
        #    since NDVI_BARE_SOIL_THRESHOLD > NDVI_WATER_THRESHOLD) for a
        #    defensible canopy-only baseline.
        ndvi_arr = np.asarray(data["ndvi"], dtype=np.float32)
        canopy_mask = (
            (ndvi_arr > NDVI_BARE_SOIL_THRESHOLD)
            & np.isfinite(ndvi_arr)
        )
        if canopy_mask.any():
            field_median_ndvi = float(np.nanmedian(ndvi_arr[canopy_mask]))
        else:
            # Degenerate tile (all water/soil/NaN) — fall back to global
            # median; downstream interpretation gets a wide deficit and the
            # severity tier saturates to monitor/none.
            field_median_ndvi = float(np.nanmedian(ndvi_arr))

        # 5. NDRE optional.
        ndre_arr: Optional[np.ndarray] = None
        if "ndre" in data:
            ndre_arr = np.asarray(data["ndre"], dtype=np.float32)

        # 6. Connected components per non-"none" vigor class.
        try:
            from skimage.measure import find_contours, label, regionprops
        except ImportError as exc:  # pragma: no cover - dep gate
            raise ImportError(
                "scikit-image is required for CropStressSegmenter.predict; "
                "install scikit-image to use the inference adapter"
            ) from exc

        crop_type = getattr(field_context, "crop_type", "other")
        bbch = getattr(field_context, "growth_stage_bbch", None)
        bins = _resolve_vigor_bins(crop_type, bbch)
        # Bin lookup acknowledged but not used in scaffold dispatch — the
        # learned head's argmax authoritatively assigns vigor class; the
        # NDVI bins are reserved for the agronomy-team-confirmed override
        # path once it lands.
        _ = bins

        field_name = getattr(capture_pose, "field_name", None)
        growth_stage_label = getattr(field_context, "growth_stage_label", None)
        modality = "multispectral" if "cube" not in data else "hyperspectral"

        detections: list[AgricultureDetection] = []
        dropped_geometry = 0

        for class_idx, vigor_label in enumerate(_VIGOR_LABELS):
            if vigor_label == "none":
                continue
            class_mask = vigor_pred == class_idx
            if not class_mask.any():
                continue

            labelled = label(class_mask.astype(np.uint8), connectivity=2)
            for region in regionprops(labelled):
                if region.area < _MIN_COMPONENT_PX:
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

                # Compute per-component statistics.
                comp_ndvi_vals = ndvi_arr[sub_mask]
                comp_ndvi_vals = comp_ndvi_vals[np.isfinite(comp_ndvi_vals)]
                mean_ndvi = (
                    float(np.mean(comp_ndvi_vals))
                    if comp_ndvi_vals.size > 0
                    else None
                )
                mean_ndre: Optional[float] = None
                if ndre_arr is not None:
                    vals = ndre_arr[sub_mask]
                    vals = vals[np.isfinite(vals)]
                    mean_ndre = float(np.mean(vals)) if vals.size > 0 else None

                deficit: Optional[float] = None
                severity: Optional[str] = None
                if mean_ndvi is not None:
                    deficit = float(mean_ndvi - field_median_ndvi)
                    severity = _severity_from_deficit(deficit)

                area_acres = polygon_area_in_acres(wgs84_polygon)

                try:
                    conf = float(np.clip(conf_map[sub_mask].mean(), 0.0, 1.0))
                except Exception:  # pragma: no cover - defensive
                    conf = 0.0

                detections.append(
                    AgricultureDetection(
                        tenant_id=tenant_id,
                        mission_id=mission_id,
                        site_id=site_id,
                        modality=modality,
                        crop_type=crop_type,
                        geometry=wgs84_polygon,
                        head_key="crop_stress",
                        confidence=conf,
                        data_classification=data_classification,
                        model_version=model_version,
                        extraction_provenance=extraction_provenance,
                        field_name=field_name,
                        growth_stage_bbch=bbch,
                        growth_stage_label=growth_stage_label,
                        area_acres=area_acres,
                        vigor_class=vigor_label,
                        mean_ndvi=mean_ndvi,
                        mean_ndre=mean_ndre,
                        ndvi_deficit_vs_field_median=deficit,
                        severity=severity,
                    )
                )

        if dropped_geometry:
            logger.warning(
                "CropStressSegmenter.predict: dropped %d component(s) due to "
                "projection failure (no geotransform/crs and no pose)",
                dropped_geometry,
            )
        return detections


__all__ = ["CropStressSegmenter"]
