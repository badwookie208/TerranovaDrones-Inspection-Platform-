from __future__ import annotations

"""
Neural hyperspectral plume detector — per ADR-0010 + ADR-0011.

This module hosts the **neural** variants of the hyperspectral plume
detector. It is a sibling to the existing rule-based
``HyperspectralPlumeDetector`` (in ``hyperspectral_plume_detector.py``);
the two coexist until the trained neural candidate ships, at which
point ADR-0011 §Integration Plan Step 7 calls for the rule-based class
body to be replaced by the per-pixel CNN inference path.

Three classes here:

- ``HyperspectralPlumeDetectorCNN`` — the per-pixel CNN ``nn.Module``
  per ADR-0010 architecture (a). ~70-100K params; CPU-trainable;
  spatial-resolution-preserving (no encoder-decoder pyramidal pooling).
  Stem + 2 residual blocks + 1×1 head with sigmoid via BCE-with-logits
  at training.
- ``LearnedThresholdBaseline`` — the 200-parameter MLP per ADR-0010
  architecture (c). The fair-fight baseline the per-pixel CNN must beat
  by ≥ 0.10 F1 + non-degenerate confusion + ≥ 3 emission scales
  reachable (per ADR-0010 promotion rule).
- ``HyperspectralPlumeDetectorNeural`` — wrapper class with the
  ``predict()`` method matching the rule-based scaffold's API (same
  signature, same return type) so orchestration in
  ``ml/inference/oil_gas/methane/detect.py`` doesn't need changes when
  the swap lands.

The neural variants consume the SAME per-pixel column-density input
(ppm·m or mol/m²) as the rule-based scaffold — both classes implement
the same upstream contract from ``thermography/extract/methane/contract.py``
(``MethaneExtraction.modality = "hyperspectral"``).
"""

import logging
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from shapely.geometry import Polygon
from skimage.measure import find_contours, label, regionprops
from skimage.morphology import binary_opening, disk

from ml.inference.oil_gas.methane._geo import _pixel_polygon_to_wgs84
from ml.inference.oil_gas.methane.config import HYPERSPECTRAL_MIN_PIXELS
from ml.inference.oil_gas.methane.record import MethaneDetection

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Architecture (a) — per-pixel CNN                                            #
# --------------------------------------------------------------------------- #


class HyperspectralPlumeDetectorCNN(nn.Module):
    """Spatial-resolution-preserving per-pixel CNN for methane plume detection.

    Architecture (a) per ADR-0010 §Decision. Inputs ``(B, 1, H, W)``
    column-density tiles (any H×W; the architecture is fully
    convolutional with kernel 5×5/3×3 stride 1 padding-preserving →
    receptive field ~13 px). Outputs ``(B, 1, H, W)`` per-pixel plume
    probability (sigmoid via BCEWithLogitsLoss at training; explicit
    sigmoid via ``self.predict_prob()`` at inference).

    Stem-and-residual-blocks shape; ~130K params (verified count;
    older docstring claimed ~70-100K — 67th-follow-up M4 fix):

      - Stem:    Conv2d(1, 32, k=5, s=1, p=2) → BN → ReLU
      - Block 1: Conv2d(32, 64, k=3, p=1) → BN → ReLU
                 Conv2d(64, 64, k=3, p=1) → BN → ReLU
      - Block 2: Conv2d(64, 64, k=3, p=1) → BN → ReLU
                 Conv2d(64, 64, k=3, p=1) → BN → ReLU  (with residual)
      - Head:    Conv2d(64, 1, k=1)   (logits; sigmoid in predict_prob)

    Why no encoder-decoder: methane plumes at satellite scale are often
    3-10 px wide; U-Net's pyramidal pooling would smear them. The OGI
    head uses U-Net correctly because OGI plumes occupy large frame
    areas; the hyperspectral case is structurally different — per ADR-
    0010 §Architecture (a) rationale.
    """

    def __init__(self) -> None:
        super().__init__()

        self.stem = nn.Sequential(
            nn.Conv2d(1, 32, kernel_size=5, stride=1, padding=2, bias=False),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
        )

        self.block1 = nn.Sequential(
            nn.Conv2d(32, 64, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.Conv2d(64, 64, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
        )

        # Block 2 with residual (input + block2_out before final ReLU).
        self.block2_a = nn.Sequential(
            nn.Conv2d(64, 64, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
        )
        self.block2_b = nn.Sequential(
            nn.Conv2d(64, 64, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm2d(64),
        )

        self.head = nn.Conv2d(64, 1, kernel_size=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if x.ndim != 4 or x.shape[1] != 1:
            raise ValueError(
                f"HyperspectralPlumeDetectorCNN expects (B, 1, H, W); got {x.shape}"
            )
        feats = self.stem(x)
        feats = self.block1(feats)
        residual = feats
        feats = self.block2_a(feats)
        feats = self.block2_b(feats)
        feats = F.relu(feats + residual, inplace=False)
        logits = self.head(feats)
        return logits  # (B, 1, H, W); apply sigmoid via BCEWithLogitsLoss

    def predict_prob(self, x: torch.Tensor) -> torch.Tensor:
        """Inference-time forward with explicit sigmoid.

        Returns per-pixel plume probability in ``[0, 1]``.
        """
        self.eval()
        with torch.no_grad():
            return torch.sigmoid(self.forward(x))


# --------------------------------------------------------------------------- #
# Architecture (c) — learned-threshold baseline                                #
# --------------------------------------------------------------------------- #


class LearnedThresholdBaseline(nn.Module):
    """Per-scene learned-threshold MLP — the fair-fight baseline per ADR-0010 (c).

    Input: per-scene context feature vector ``(B, n_features)``. Features
    derived from the column-density tile + auxiliary metadata:

      - ``scene_mean``    (float)
      - ``scene_median``  (float)
      - ``scene_mad``     (float)
      - ``wind_speed_m_per_s`` (float; defaults 0 if unavailable)
      - ``instrument_id`` one-hot (length matches the trainer's
        instrument-encoding vocabulary; for AVIRIS-NG California
        single-instrument case, this is length 1)

    Default feature dim is 5 (4 floats + 1 instrument-hot for AVIRIS-NG).
    Adopters of this baseline for multi-instrument training widen
    ``n_features`` accordingly.

    Output: scalar threshold in σ units (post-sigmoid scaled).
    The threshold is then applied via
    ``pixel_plume = (col_density - scene_median) / scene_mad > threshold``
    in ``LearnedThresholdBaseline.predict_pixel_mask()``.

    Total parameter count: ~200 (3-layer MLP: 5→16→8→1; 5*16+16 + 16*8+8
    + 8*1+1 = 233 params with biases).
    """

    DEFAULT_N_FEATURES: int = 5
    # Sigma threshold range — the MLP outputs a sigmoid in [0, 1] which
    # is then scaled to a sigma threshold in [MIN_SIGMA, MAX_SIGMA]
    # range. Wide enough to cover both lax (1σ) and strict (10σ)
    # thresholds.
    MIN_SIGMA: float = 1.0
    MAX_SIGMA: float = 10.0

    def __init__(self, n_features: int = DEFAULT_N_FEATURES) -> None:
        super().__init__()
        self.n_features = n_features
        self.mlp = nn.Sequential(
            nn.Linear(n_features, 16),
            nn.ReLU(inplace=True),
            nn.Linear(16, 8),
            nn.ReLU(inplace=True),
            nn.Linear(8, 1),
        )

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        """Returns per-scene threshold scalar in σ units, shape (B,)."""
        if features.ndim != 2 or features.shape[1] != self.n_features:
            raise ValueError(
                f"LearnedThresholdBaseline expects (B, {self.n_features}); "
                f"got {features.shape}"
            )
        raw = self.mlp(features).squeeze(-1)  # (B,)
        # Scale sigmoid(raw) ∈ [0,1] → σ threshold in [MIN_SIGMA, MAX_SIGMA].
        sigma = self.MIN_SIGMA + torch.sigmoid(raw) * (
            self.MAX_SIGMA - self.MIN_SIGMA
        )
        return sigma  # (B,)

    @staticmethod
    def features_from_tile(
        col_density_tile: torch.Tensor,
        *,
        wind_speed_m_per_s: float = 0.0,
        instrument_hot: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        """Compute the per-tile feature vector for a single column-density tile.

        Returns ``(n_features,)`` 1-D tensor. The trainer broadcasts a
        batch of these.
        """
        flat = col_density_tile.flatten().float()
        mean = float(flat.mean())
        median = float(flat.median())
        mad = float((flat - median).abs().median() * 1.4826)
        if mad < 1e-12:
            mad = max(float(flat.std()), 1e-6)
        feats = [mean, median, mad, wind_speed_m_per_s]
        if instrument_hot is None:
            feats.append(1.0)  # single-instrument case (AVIRIS-NG only)
        else:
            feats.extend(instrument_hot.flatten().tolist())
        return torch.tensor(feats, dtype=torch.float32)


# --------------------------------------------------------------------------- #
# Wrapper class — sibling of rule-based HyperspectralPlumeDetector            #
# --------------------------------------------------------------------------- #


class HyperspectralPlumeDetectorNeural:
    """Inference wrapper around ``HyperspectralPlumeDetectorCNN``.

    Same ``predict()`` API as the rule-based ``HyperspectralPlumeDetector``
    in the sibling module — accepts column-density map + capture pose +
    provenance + required keyword args, emits ``list[MethaneDetection]``.

    The forward pass through the CNN produces per-pixel plume probability;
    the downstream pipeline (threshold at 0.5 → morphological opening →
    connected-component labelling → region-prop → contour → WGS84
    polygon → MethaneDetection emission) is borrowed verbatim from the
    rule-based class so detection-record schema and provenance discipline
    are identical between the two implementations.

    Construct via ``from_pretrained()`` with a ``-candidate.pt`` weights
    path; the wrapper raises ``FileNotFoundError`` if weights are missing
    (NO ``NotImplementedError`` once the candidate ships per ADR-0011
    §Integration Plan Step 7).
    """

    DECISION_THRESHOLD: float = 0.5  # post-sigmoid; configurable downstream

    def __init__(self, model: HyperspectralPlumeDetectorCNN) -> None:
        self.model = model
        self.model.eval()

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str] = None
    ) -> "HyperspectralPlumeDetectorNeural":
        """Load the ``hyperspectral_plume_detector-0.2.0-candidate.pt`` weights.

        Default path resolves to
        ``ml/training/oil_gas/methane/checkpoints/hyperspectral_plume_detector-0.2.0-candidate.pt``.

        Raises ``FileNotFoundError`` if the candidate hasn't been
        trained yet (the platform's standard pattern).
        """
        if weights_path is None:
            here = Path(__file__).resolve()
            repo_root = here.parents[5]
            weights_path = str(
                repo_root
                / "ml" / "training" / "oil_gas" / "methane"
                / "checkpoints"
                / "hyperspectral_plume_detector-0.2.0-candidate.pt"
            )

        ckpt_path = Path(weights_path)
        if not ckpt_path.is_file():
            raise FileNotFoundError(
                f"HyperspectralPlumeDetectorNeural.from_pretrained: checkpoint not "
                f"found at {ckpt_path}. Run "
                "scripts/train_methane_hyperspectral_aviris_ng_california.py to "
                "produce the 0.2.0-candidate, or pass a custom weights_path."
            )

        state = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        if isinstance(state, dict) and "model_state_dict" in state:
            state = state["model_state_dict"]

        model = HyperspectralPlumeDetectorCNN()
        model.load_state_dict(state)
        model.eval()
        logger.info(
            "HyperspectralPlumeDetectorNeural.from_pretrained: loaded weights from %s",
            ckpt_path,
        )
        return cls(model)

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
        """Same signature + semantics as the rule-based scaffold's predict().

        Returns ``list[MethaneDetection]`` derived from per-pixel CNN
        plume-probability output thresholded at ``DECISION_THRESHOLD``.
        """
        if column_density_map.ndim != 2:
            raise ValueError(
                "column_density_map must be 2-D (H, W); got "
                f"{column_density_map.shape}"
            )

        # CNN inference on the full image (fully convolutional architecture).
        x = torch.from_numpy(
            column_density_map.astype(np.float32, copy=False)
        ).unsqueeze(0).unsqueeze(0)  # (1, 1, H, W)
        prob = self.model.predict_prob(x).squeeze(0).squeeze(0).numpy()

        bin_mask = prob > self.DECISION_THRESHOLD
        bin_mask = binary_opening(bin_mask, footprint=disk(3))
        if not bin_mask.any():
            return []

        labels = label(bin_mask, connectivity=2)
        regions = regionprops(labels, intensity_image=prob)

        detections: list[MethaneDetection] = []
        dropped_for_pose = 0
        h, w = bin_mask.shape

        for region in regions:
            if region.area < HYPERSPECTRAL_MIN_PIXELS:
                continue

            region_mask = labels == region.label
            contours = find_contours(region_mask.astype(np.float32), 0.5)
            if not contours:
                continue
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

            # Confidence = mean probability inside the region.
            region_probs = prob[region.coords[:, 0], region.coords[:, 1]]
            conf = float(np.clip(region_probs.mean(), 0.0, 1.0))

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
                    estimated_leak_rate_kg_hr=None,
                )
            )

        if dropped_for_pose:
            logger.warning(
                "HyperspectralPlumeDetectorNeural.predict: dropped %d region(s) "
                "due to missing/invalid capture_pose",
                dropped_for_pose,
            )

        return detections


__all__ = [
    "HyperspectralPlumeDetectorCNN",
    "LearnedThresholdBaseline",
    "HyperspectralPlumeDetectorNeural",
]
