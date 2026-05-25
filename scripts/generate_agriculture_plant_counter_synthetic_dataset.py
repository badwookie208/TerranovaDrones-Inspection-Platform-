"""
Generate a synthetic agriculture plant-counter training/validation dataset.

The model under training is ``PlantCounter`` — a tiny CNN tower that maps
``(B, 3, H, W)`` RGB tiles to a per-pixel non-negative density map
``(B, 1, H, W)``. Integrating the density map over any region returns the
plant count in that region (density-map regression — the standard
treatment for plant- / crowd-counting tasks).

The goal of this dataset is NOT a production-ready plant counter; it is
to give the training pipeline real-shape inputs so a
``plant_counter-0.1.0-candidate`` checkpoint can be produced as proof
that ``ml/training/agriculture/plant_counter_train.py`` composes
end-to-end. The path past ``-candidate`` requires real labelled UAV
captures (TerraSentia / UAV-PlantCounting derivatives, properly
licensed) per the model card.

Procedural generation
---------------------
For each tile we:

  1. Draw a random plant count ``n`` from a log-normal distribution
     clamped to [0, 200] (matches real-world per-tile density variance
     where most tiles have 30-80 plants and a long tail to ~200).
  2. Sample ``n`` random plant centroids uniformly over the tile.
  3. Paint each plant as a small green-channel ellipse with slight
     intensity randomisation against a soil-coloured background.
  4. Build the density-map ground truth as a sum of 2D Gaussians at the
     centroids (σ matches the plant "appearance" radius, ~3-5 pixels).

Per-tile ground-truth invariants
--------------------------------
* ``plant_count_gt = n`` (the number of centroids sampled).
* ``round(sum(density_map)) == plant_count_gt`` (Gaussian kernels are
  normalised to sum to 1.0 each before summing into the density map).

Output structure::

    ml/training/agriculture/data/plant_counter_synthetic_v1/
        train/
            tile_00000.npz       # "input" (float32 3xHxW) + "density"
                                 # (float32 1xHxW) + "plant_count_gt" (int64)
            ...
        val/
            tile_00000.npz
            ...
        MANIFEST.json

Run::

    python scripts/generate_agriculture_plant_counter_synthetic_dataset.py

See also:
* ADR ``docs/adr/ADR-0003-agriculture-plant-counter-dataset-format.md``
* Model card ``ml/cards/agriculture/plant_counter.md``
* Inference head ``ml/inference/agriculture/models/plant_counter.py``
* Training scaffold ``ml/training/agriculture/plant_counter_train.py``
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

GENERATOR_VERSION = "plant_counter_synthetic_v1"
SEED = 42
TILE_HW = (256, 256)
N_TRAIN = 800
N_VAL = 200

# Plant-count distribution (log-normal, clamped).
PLANT_COUNT_MEAN_LOG = 3.5    # exp(3.5) ~ 33 plants per tile
PLANT_COUNT_SIGMA_LOG = 0.8
PLANT_COUNT_CLAMP = (0, 200)

# Plant appearance.
PLANT_RADIUS_RANGE_PX = (3, 5)            # half-axis of the painted ellipse
PLANT_GREEN_RANGE = (0.55, 0.85)          # green channel intensity at plant centre
PLANT_OTHER_CHANNEL_RANGE = (0.15, 0.35)  # R, B channels at plant centre
PLANT_INTENSITY_NOISE = 0.05

# Background ("soil") appearance — warm brown-grey RGB triplet with noise.
BG_RGB = (0.45, 0.35, 0.25)               # (R, G, B) in [0, 1]
BG_NOISE = 0.04

# Density-map Gaussian kernel σ (in pixels) — matches PLANT_RADIUS_RANGE midpoint.
DENSITY_SIGMA_PX = 4.0

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = (
    REPO_ROOT / "ml" / "training" / "agriculture" / "data" / GENERATOR_VERSION
)


def _sample_plant_count(rng: np.random.Generator) -> int:
    """Sample n from a log-normal clamped to [0, 200]."""
    raw = float(rng.lognormal(mean=PLANT_COUNT_MEAN_LOG, sigma=PLANT_COUNT_SIGMA_LOG))
    n = int(round(raw))
    return int(np.clip(n, PLANT_COUNT_CLAMP[0], PLANT_COUNT_CLAMP[1]))


def _background_rgb(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    """Return a (3, H, W) float32 soil background with light noise."""
    bg = np.zeros((3, h, w), dtype=np.float32)
    for c, mu in enumerate(BG_RGB):
        bg[c] = mu + rng.standard_normal((h, w)).astype(np.float32) * BG_NOISE
    np.clip(bg, 0.0, 1.0, out=bg)
    return bg


def _paint_plant(
    rgb: np.ndarray,
    cy: int,
    cx: int,
    ry: int,
    rx: int,
    rng: np.random.Generator,
) -> None:
    """Paint a single plant ellipse onto the RGB stack in-place.

    Plant is a green-channel-dominant blob with slight per-pixel jitter.
    The ellipse is clipped to the tile bounds. Centroids near the edge
    paint a partial plant (matches what a real density-map ground truth
    has to deal with at row ends).
    """
    _, h, w = rgb.shape
    y0 = max(cy - ry, 0)
    y1 = min(cy + ry + 1, h)
    x0 = max(cx - rx, 0)
    x1 = min(cx + rx + 1, w)
    if y1 <= y0 or x1 <= x0:
        return
    yy, xx = np.meshgrid(
        np.arange(y0, y1) - cy,
        np.arange(x0, x1) - cx,
        indexing="ij",
    )
    mask = (yy / max(ry, 1)) ** 2 + (xx / max(rx, 1)) ** 2 <= 1.0
    if not mask.any():
        return
    n_px = int(mask.sum())
    # Per-pixel plant colour with light noise.
    green = float(rng.uniform(*PLANT_GREEN_RANGE))
    red = float(rng.uniform(*PLANT_OTHER_CHANNEL_RANGE))
    blue = float(rng.uniform(*PLANT_OTHER_CHANNEL_RANGE))
    g_vals = green + rng.standard_normal(n_px).astype(np.float32) * PLANT_INTENSITY_NOISE
    r_vals = red + rng.standard_normal(n_px).astype(np.float32) * PLANT_INTENSITY_NOISE
    b_vals = blue + rng.standard_normal(n_px).astype(np.float32) * PLANT_INTENSITY_NOISE
    # Apply.
    sub = rgb[:, y0:y1, x0:x1]
    sub[0][mask] = np.clip(r_vals, 0.0, 1.0)
    sub[1][mask] = np.clip(g_vals, 0.0, 1.0)
    sub[2][mask] = np.clip(b_vals, 0.0, 1.0)


def _gaussian_density_at(
    density: np.ndarray, cy: int, cx: int, sigma: float
) -> None:
    """Add a normalised 2D Gaussian centred at (cy, cx) to ``density`` in-place.

    The kernel integrates to exactly 1.0 over its support; summing over
    all plants gives a density map whose ``sum() == plant_count``.

    The support window is the centre ± 3σ (≥ 99.7 % of the kernel mass).
    The truncated portion outside the tile is then re-normalised so the
    *in-tile* mass equals exactly 1.0 — that preserves the
    ``round(sum(density)) == plant_count`` invariant even when a centroid
    falls near the tile edge.
    """
    _, h, w = density.shape
    half = int(np.ceil(3.0 * sigma))
    y0 = max(cy - half, 0)
    y1 = min(cy + half + 1, h)
    x0 = max(cx - half, 0)
    x1 = min(cx + half + 1, w)
    if y1 <= y0 or x1 <= x0:
        return
    yy, xx = np.meshgrid(
        np.arange(y0, y1) - cy,
        np.arange(x0, x1) - cx,
        indexing="ij",
    )
    kernel = np.exp(-(yy ** 2 + xx ** 2) / (2.0 * sigma * sigma)).astype(np.float32)
    k_sum = float(kernel.sum())
    if k_sum <= 0.0:
        return
    kernel /= k_sum
    density[0, y0:y1, x0:x1] += kernel


def _generate_tile(
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, int]:
    h, w = TILE_HW
    rgb = _background_rgb(rng, h, w)
    density = np.zeros((1, h, w), dtype=np.float32)
    n = _sample_plant_count(rng)
    for _ in range(n):
        cy = int(rng.integers(0, h))
        cx = int(rng.integers(0, w))
        ry = int(rng.integers(*PLANT_RADIUS_RANGE_PX))
        rx = int(rng.integers(*PLANT_RADIUS_RANGE_PX))
        _paint_plant(rgb, cy, cx, ry, rx, rng)
        _gaussian_density_at(density, cy, cx, DENSITY_SIGMA_PX)
    return rgb, density, n


def _write_split(
    rng: np.random.Generator, split: str, n_tiles: int
) -> dict[str, float]:
    split_dir = DATA_ROOT / split
    split_dir.mkdir(parents=True, exist_ok=True)
    plant_counts: list[int] = []
    density_sums: list[float] = []
    for i in range(n_tiles):
        rgb, density, plant_count_gt = _generate_tile(rng)
        np.savez_compressed(
            split_dir / f"tile_{i:05d}.npz",
            input=rgb,
            density=density,
            plant_count_gt=np.int64(plant_count_gt),
        )
        plant_counts.append(plant_count_gt)
        density_sums.append(float(density.sum()))
    stats = {
        "n_tiles": n_tiles,
        "plant_count_min": int(min(plant_counts) if plant_counts else 0),
        "plant_count_max": int(max(plant_counts) if plant_counts else 0),
        "plant_count_mean": float(np.mean(plant_counts) if plant_counts else 0.0),
        "plant_count_median": float(
            np.median(plant_counts) if plant_counts else 0.0
        ),
        "density_sum_mean": float(np.mean(density_sums) if density_sums else 0.0),
        "density_vs_count_max_abs_error": float(
            np.max(np.abs(np.array(density_sums) - np.array(plant_counts)))
            if plant_counts
            else 0.0
        ),
    }
    return stats


def main() -> int:
    rng = np.random.default_rng(SEED)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic agriculture plant-counter dataset at {DATA_ROOT}")
    print(f"  seed={SEED}, tile={TILE_HW}, train={N_TRAIN}, val={N_VAL}")
    train_stats = _write_split(rng, "train", N_TRAIN)
    val_stats = _write_split(rng, "val", N_VAL)

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "tile_hw": list(TILE_HW),
        "n_train": N_TRAIN,
        "n_val": N_VAL,
        "plant_count_mean_log": PLANT_COUNT_MEAN_LOG,
        "plant_count_sigma_log": PLANT_COUNT_SIGMA_LOG,
        "plant_count_clamp": list(PLANT_COUNT_CLAMP),
        "plant_radius_range_px": list(PLANT_RADIUS_RANGE_PX),
        "plant_green_range": list(PLANT_GREEN_RANGE),
        "plant_other_channel_range": list(PLANT_OTHER_CHANNEL_RANGE),
        "background_rgb": list(BG_RGB),
        "density_sigma_px": DENSITY_SIGMA_PX,
        "train_stats": train_stats,
        "val_stats": val_stats,
        "note": (
            "Synthetic 256x256 RGB tiles with Gaussian-kernel density-map "
            "ground truth for plant-counter pipeline validation only. "
            "Per-tile invariant: round(sum(density_map)) == plant_count_gt "
            "(Gaussian kernels are per-centroid normalised to sum to 1.0 "
            "over their in-tile support). Production deployment requires "
            "retraining on a real labelled UAV corpus — see ADR-0003 and "
            "ml/cards/agriculture/plant_counter.md."
        ),
    }
    (DATA_ROOT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print("Done.")
    print(f"  train: {train_stats}")
    print(f"  val:   {val_stats}")
    print(f"  manifest: {DATA_ROOT / 'MANIFEST.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
