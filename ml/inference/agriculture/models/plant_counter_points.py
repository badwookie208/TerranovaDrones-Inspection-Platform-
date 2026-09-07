from __future__ import annotations

"""
PointPlantCounter — per-instance (x, y, score) point-detection sibling of
``PlantCounter``. The density-map ``PlantCounter`` remains the canonical
head (see ``ml/cards/agriculture/plant_counter.md``); this module is the
architectural-hypothesis sibling that the calibration workstream identified
when the density-map approach plateaued at count_mae=1.130 on GWHD val.

Hypothesis
----------
Density-map regression suffers from the "overlapping-canopy mass-sharing"
problem at the per-tile level: when two wheat heads sit closer than ~2σ,
their Gaussian kernels overlap and the integrator can recover the joint
mass but not the individual plants. Per-instance point detection with
optimal-transport (Hungarian) matching does not share mass; each predicted
point either matches one ground-truth or it doesn't.

Architecture
------------
Tiny, on purpose. The point is to test the hypothesis, not to ship DETR.

1. **CNN encoder** — same 4-conv tower as ``PlantCounter`` (3 -> c -> c
   -> 2c -> c BN/ReLU stages) followed by adaptive avg pool down to
   a small spatial grid + a 1x1 projection to ``d_query`` channels.
2. **Learned query embeddings** — ``n_query`` queries of dimension
   ``d_query``, randomly initialised.
3. **Cross-attention** — a single multi-head attention layer where the
   queries attend to the flattened image features. No self-attention
   between queries (DETR-decoder-lite).
4. **Three MLP heads** — small two-layer MLPs producing per-query
   ``(x, y)`` (sigmoid-scaled to [0, H/W)) and ``score`` (sigmoid to
   [0, 1]).

The sentinel for "no plant here" is the per-query ``score`` falling below
0.5 at inference; padded ground-truth slots use the same sentinel during
Hungarian matching (mask out where ``n_points`` runs out).

Weights status
--------------
Untrained scaffold by default. ``from_pretrained`` loads
``plant_counter_points-0.1.0-candidate.pt`` if present and raises
``FileNotFoundError`` if not. The training run under
``scripts/train_agriculture_plant_counter_points_gwhd.py`` produces that
checkpoint when convergence beats the density-map baseline.
"""

import logging
import math
from pathlib import Path
from typing import Any, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from ml.inference.agriculture._geo import (
    pixel_polygon_to_wgs84,
    polygon_area_in_acres,
)
from ml.inference.agriculture.record import AgricultureDetection


logger = logging.getLogger(__name__)


# Inference-side score threshold. Predictions with score < this are dropped
# before the integrated-count is reported. 0.5 matches the cv-ml rule on
# downstream "human review" routing (confidence < 0.5).
DEFAULT_SCORE_THRESHOLD = 0.5


#: 🔴 THE INTERVAL THIS HEAD USED TO EMIT WAS FABRICATED.
#:
#: It was ``int(round(0.9 * count))`` / ``int(round(1.1 * count))`` -- a
#: hardcoded +/-10% derived from no error distribution at all -- and the model
#: card described it to the reader as "a 95% confidence interval". It reached
#: the customer-facing XLSX / GeoJSON / KML exports.
#:
#: Measured against the GWHD cross-team held-out ground truth:
#:   * empirical coverage 28.6% at tile level, 12.6% at image level;
#:   * 90% of tiles got a ZERO-WIDTH interval, because
#:     ``round(0.9c) == round(1.1c)`` for c <= 4 and the held-out tile mean
#:     is 2.53;
#:   * an interval that actually covered 95% would need to be +/-155%.
#:
#: ⛔ Do NOT replace this with another constant. The honest value is absent:
#: no error distribution has ever been measured for this head, so there is no
#: interval to state. The record fields are Optional and every exporter
#: already handles None. This is the same pattern as #590 / #591 / #612 --
#: reported as measured, never measured -- and the fix there was the same:
#: stop asserting the number, not assert a different one.
#:
#: To restore an interval, measure one: per-tile residuals on a held-out set
#: with the same crop and GSD, then a quantile interval from that
#: distribution, recorded with the population it came from.
_COUNT_INTERVAL_IS_UNMEASURED = None

class PointPlantCounter(nn.Module):
    """RGB -> set of (x, y, score) point detections per tile.

    Forward returns a dict with two tensors:

    - ``xy``     : float32[B, N_query, 2] — predicted point coords in
      tile-local pixel space. Sigmoid * (W, H) so values lie in [0, W)
      and [0, H) respectively. Columns are (x, y).
    - ``scores`` : float32[B, N_query] — predicted confidence in [0, 1].

    The training loop pairs predictions with ground-truth points via
    Hungarian matching (see
    ``scripts/train_agriculture_plant_counter_points_gwhd.py``).

    Parameters
    ----------
    in_channels: input channels (3 for RGB).
    base_channels: CNN tower width (matches the ``PlantCounter`` tower).
    n_query: maximum number of plants per tile. 200 is a safe upper bound
        for GWHD wheat heads at 256x256 (empirically max ~80; synthetic
        bench was 200). Operator-configurable.
    d_query: per-query embedding dimension.
    n_heads: cross-attention heads.
    """

    def __init__(
        self,
        in_channels: int = 3,
        base_channels: int = 32,
        n_query: int = 200,
        d_query: int = 64,
        n_heads: int = 4,
    ) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.base_channels = base_channels
        self.n_query = n_query
        self.d_query = d_query
        self.n_heads = n_heads

        c = base_channels
        # Same tower shape as PlantCounter — keeps the apples-to-apples
        # capacity comparison clean.
        self.tower = nn.Sequential(
            nn.Conv2d(in_channels, c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c),
            nn.ReLU(inplace=True),
            nn.Conv2d(c, c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c),
            nn.ReLU(inplace=True),
            nn.Conv2d(c, c * 2, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c * 2),
            nn.ReLU(inplace=True),
            nn.Conv2d(c * 2, c, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(c),
            nn.ReLU(inplace=True),
        )
        # Project feature map to d_query channels for cross-attention.
        self.feat_proj = nn.Conv2d(c, d_query, kernel_size=1)
        # Down-sample features to a manageable token grid before cross-
        # attention. 8x8 = 64 tokens at the default 256x256 tile is enough
        # spatial resolution for ~6.5-plant tiles (median GWHD point count
        # per tile). Adaptive so the model also works on smoke-test tiles
        # at 32x32.
        self.feat_pool = nn.AdaptiveAvgPool2d(output_size=(8, 8))

        # Learned positional encoding for the feature tokens.
        self.feat_pos = nn.Parameter(torch.zeros(1, 64, d_query))
        nn.init.normal_(self.feat_pos, std=0.02)

        # Learned query embeddings.
        self.query_embed = nn.Parameter(torch.zeros(n_query, d_query))
        nn.init.normal_(self.query_embed, std=0.02)

        # Single cross-attention layer (DETR-decoder-lite, no self-attn).
        self.cross_attn = nn.MultiheadAttention(
            embed_dim=d_query,
            num_heads=n_heads,
            batch_first=True,
        )
        self.attn_norm = nn.LayerNorm(d_query)
        self.ffn = nn.Sequential(
            nn.Linear(d_query, d_query * 2),
            nn.ReLU(inplace=True),
            nn.Linear(d_query * 2, d_query),
        )
        self.ffn_norm = nn.LayerNorm(d_query)

        # Three heads: xy (2), score (1). xy is sigmoid-scaled by (W, H)
        # at forward time; score is sigmoid -> [0, 1].
        self.xy_head = nn.Sequential(
            nn.Linear(d_query, d_query),
            nn.ReLU(inplace=True),
            nn.Linear(d_query, 2),
        )
        self.score_head = nn.Sequential(
            nn.Linear(d_query, d_query),
            nn.ReLU(inplace=True),
            nn.Linear(d_query, 1),
        )
        # RetinaNet/DETR-style class-imbalance bias init (added 2026-05-24
        # after the 42nd-follow-up failure). With n_query=200 queries vs
        # ~3 GT plants/tile, the score head must default to "not present"
        # to escape the matched-L1-dominated equilibrium that drove the
        # prior run to count_mae=141.
        # bias = -log((n_query - mean_gt) / mean_gt) makes initial
        # sigmoid(bias) = mean_gt / n_query. For GWHD: mean_gt=3,
        # n_query=200 -> sigmoid(bias) = 0.015, bias ~ -4.19.
        # ALSO zero the final Linear's weights so the bias actually
        # dominates initial output (otherwise random Kaiming weights
        # multiplied by ReLU-positive activations overwhelm the bias).
        import math
        _mean_gt = 3.0
        _score_bias_init = -math.log((n_query - _mean_gt) / _mean_gt)
        with torch.no_grad():
            self.score_head[-1].weight.zero_()
            self.score_head[-1].bias.fill_(_score_bias_init)

    def forward(self, x: torch.Tensor) -> dict[str, torch.Tensor]:
        if x.ndim != 4:
            raise ValueError(
                f"PointPlantCounter.forward expected 4D (B,C,H,W), got {x.ndim}D"
            )
        b, _c, h, w = x.shape
        feats = self.tower(x)                              # (B, c, H, W)
        feats = self.feat_proj(feats)                      # (B, d_q, H, W)
        feats = self.feat_pool(feats)                      # (B, d_q, 8, 8)
        _, d_q, gh, gw = feats.shape
        tokens = feats.flatten(2).transpose(1, 2)          # (B, gh*gw, d_q)
        # Positional embedding sized for an 8x8 grid; truncate / pad if
        # the pool output is smaller (shouldn't happen with AdaptiveAvgPool
        # at 8x8, but defensive).
        pos = self.feat_pos[:, : tokens.shape[1], :]
        tokens = tokens + pos

        # Replicate the learned queries across the batch.
        q = self.query_embed.unsqueeze(0).expand(b, -1, -1)  # (B, N_q, d_q)
        attended, _ = self.cross_attn(query=q, key=tokens, value=tokens)
        q = self.attn_norm(q + attended)
        q = self.ffn_norm(q + self.ffn(q))                   # (B, N_q, d_q)

        # Predict (x, y) in [0, W) and [0, H) via sigmoid scaling.
        xy_logits = self.xy_head(q)                          # (B, N_q, 2)
        xy_sig = torch.sigmoid(xy_logits)
        scale = torch.tensor(
            [float(w), float(h)], device=xy_sig.device, dtype=xy_sig.dtype
        )
        # Clamp at the upper edge to keep coords strictly < W / H.
        xy = (xy_sig * scale).clamp(min=0.0)
        xy_max = scale - 1e-3
        xy = torch.minimum(xy, xy_max)

        score_logits = self.score_head(q).squeeze(-1)        # (B, N_q)
        scores = torch.sigmoid(score_logits)
        return {"xy": xy, "scores": scores, "score_logits": score_logits}

    # ------------------------------------------------------------------ #
    # Load checkpoint                                                     #
    # ------------------------------------------------------------------ #

    @classmethod
    def from_pretrained(
        cls, weights_path: Optional[str | Path] = None
    ) -> "PointPlantCounter":
        """Load the candidate checkpoint by default.

        Defaults to
        ``ml/training/agriculture/checkpoints/plant_counter_points-0.1.0-candidate.pt``.
        Raises ``FileNotFoundError`` if the file is not present (matches the
        scaffold convention used by ``PlantCounter.from_pretrained``).
        """
        if weights_path is None:
            repo_root = Path(__file__).resolve().parents[4]
            weights_path = (
                repo_root
                / "ml"
                / "training"
                / "agriculture"
                / "checkpoints"
                / "plant_counter_points-0.1.0-candidate.pt"
            )

        weights_path = Path(weights_path)
        if not weights_path.exists():
            raise FileNotFoundError(
                f"plant_counter_points checkpoint not found at {weights_path}. "
                "Run scripts/train_agriculture_plant_counter_points_gwhd.py first."
            )

        state = torch.load(weights_path, weights_only=True, map_location="cpu")
        cfg = state.get("model_config", {})
        model = cls(
            in_channels=int(cfg.get("in_channels", 3)),
            base_channels=int(cfg.get("base_channels", 32)),
            n_query=int(cfg.get("n_query", 200)),
            d_query=int(cfg.get("d_query", 64)),
            n_heads=int(cfg.get("n_heads", 4)),
        )
        model.load_state_dict(state["model_state_dict"])
        model.eval()
        return model

    # ------------------------------------------------------------------ #
    # Inference adapter (sibling to PlantCounter.predict)                 #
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
        score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    ) -> list[AgricultureDetection]:
        """Run point detection and emit a whole-tile ``AgricultureDetection``.

        The detection's ``plant_count`` is the number of predicted points
        whose ``score >= score_threshold``. The full row-aware integration
        path on ``PlantCounter`` is deliberately deferred — the density-map
        sibling owns that surface today; this head emits whole-tile counts.

        Row-aware aggregation IS straightforward (bucket points by which
        per-row mask they fall in) but is a follow-up because the density-
        map head is the operationally-canonical row aggregator until this
        head proves itself.
        """
        self.eval()

        for k in ("red", "green", "blue"):
            if k not in data:
                raise ValueError(
                    f"PointPlantCounter.predict: required RGB band {k!r} "
                    f"missing from data (have: {sorted(data.keys())})"
                )

        red = np.asarray(data["red"], dtype=np.float32)
        green = np.asarray(data["green"], dtype=np.float32)
        blue = np.asarray(data["blue"], dtype=np.float32)
        if red.max() > 1.5:
            red = red / 255.0
            green = green / 255.0
            blue = blue / 255.0

        stack = np.stack([red, green, blue], axis=0)
        h, w = stack.shape[1], stack.shape[2]
        x = torch.from_numpy(stack).float().unsqueeze(0)

        with torch.no_grad():
            out = self.forward(x)
        xy = out["xy"][0].cpu().numpy()       # (N_q, 2)
        scores = out["scores"][0].cpu().numpy()  # (N_q,)
        keep = scores >= score_threshold
        kept_count = int(keep.sum())

        crop_type = getattr(field_context, "crop_type", "other")
        bbch = getattr(field_context, "growth_stage_bbch", None)
        growth_stage_label = getattr(field_context, "growth_stage_label", None)
        field_name = getattr(capture_pose, "field_name", None)
        modality = "rgb"

        tile_polygon_px: list[tuple[float, float]] = [
            (0.0, 0.0),
            (float(w), 0.0),
            (float(w), float(h)),
            (0.0, float(h)),
        ]
        tile_polygon = pixel_polygon_to_wgs84(
            tile_polygon_px,
            geotransform,
            crs,
            pose=capture_pose,
            image_hw=(h, w),
            gsd_m_per_px=gsd_m_per_px,
        )
        if tile_polygon is None:
            logger.warning(
                "PointPlantCounter.predict: dropped tile-level count — no "
                "geotransform/crs and no pose to project the tile polygon"
            )
            return []

        plant_count = kept_count
        # Unmeasured -- see _COUNT_INTERVAL_IS_UNMEASURED.
        plant_count_lower = _COUNT_INTERVAL_IS_UNMEASURED
        plant_count_upper = _COUNT_INTERVAL_IS_UNMEASURED
        area_acres = polygon_area_in_acres(tile_polygon)
        population_per_acre: Optional[float] = None
        if area_acres is not None and area_acres > 0.0:
            population_per_acre = float(plant_count) / area_acres

        # Per cv-ml hard rule: confidence below 0.5 routes to human review.
        # Use the mean kept score (or 0.3 if nothing passes) so the call
        # surface signals appropriately. This head shares the ``plant_count``
        # head_key with ``PlantCounter``; differentiation is via the
        # ``model_version`` string passed by the caller.
        if kept_count > 0:
            confidence = float(np.mean(scores[keep]))
        else:
            confidence = 0.3

        detection = AgricultureDetection(
            tenant_id=tenant_id,
            mission_id=mission_id,
            site_id=site_id,
            modality=modality,
            crop_type=crop_type,
            geometry=tile_polygon,
            head_key="plant_count",
            confidence=confidence,
            data_classification=data_classification,
            model_version=model_version,
            extraction_provenance=extraction_provenance,
            field_name=field_name,
            growth_stage_bbch=bbch,
            growth_stage_label=growth_stage_label,
            area_acres=area_acres,
            plant_count=plant_count,
            plant_count_confidence_lower=plant_count_lower,
            plant_count_confidence_upper=plant_count_upper,
            population_per_acre=population_per_acre,
        )
        return [detection]


# Convenience for callers that already hold a pred dict.
def thresholded_points(
    pred: dict[str, torch.Tensor],
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
) -> list[tuple[float, float, float]]:
    """Return the kept-per-tile ``(x, y, score)`` triples for batch idx 0.

    Helper used by training-evaluation code so the inference head does not
    have to be the only consumer of the predict-dict format.
    """
    xy = pred["xy"][0].detach().cpu().numpy()
    scores = pred["scores"][0].detach().cpu().numpy()
    keep = scores >= score_threshold
    out: list[tuple[float, float, float]] = []
    for i in range(int(keep.sum())):
        idx = int(np.where(keep)[0][i])
        out.append((float(xy[idx, 0]), float(xy[idx, 1]), float(scores[idx])))
    return out


__all__ = [
    "DEFAULT_SCORE_THRESHOLD",
    "PointPlantCounter",
    "thresholded_points",
]
