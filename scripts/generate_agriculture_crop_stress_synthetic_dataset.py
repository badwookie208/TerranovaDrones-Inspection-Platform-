"""
Generate a synthetic agriculture crop-stress training/validation dataset.

The model under training is ``CropStressSegmenter`` — multispectral 5-channel
input (NDVI, NDRE, GNDVI, SAVI, NIR) → 4-class per-pixel vigor mask
(``high``, ``medium``, ``low``, ``none``). The goal of this dataset is NOT
to produce production-ready weights; it is to give the training pipeline
real-shape inputs so a ``-candidate`` checkpoint can be produced as proof
that ``ml/training/agriculture/crop_stress_train.py`` composes end-to-end.

The path to ``-shadow`` requires a real labelled corpus such as
**Agriculture-Vision** (UMN / Intelinair, 2020) — gated by a license
review and ADR before any real-data training run. See
``ml/cards/agriculture/crop_stress_segmenter.md``.

Procedural generation
---------------------
For each tile we:

  1. Build a smooth per-pixel vigor label map. Default = ``high`` everywhere.
     Add 1-3 ellipsoidal patches of ``medium`` (moderate stress).
     Add 0-2 smaller patches of ``low`` (severe stress), often nested
     inside a ``medium`` patch (the stressed centre of a larger stressed
     area). With 30% probability add a single ``none`` patch (water /
     bare soil).
  2. From the label map, synthesise five per-pixel VI channels with
     class-conditional value ranges (uniform within each class +
     additive N(0, 0.02) noise to break determinism).

VI value ranges per vigor class (loosely calibrated to corn/soybean
canopy values at mid-season):

  - ``high``    NDVI 0.65-0.85, NDRE 0.30-0.50, GNDVI 0.50-0.65,
                SAVI 0.40-0.55, NIR  0.45-0.65
  - ``medium``  NDVI 0.40-0.60, NDRE 0.18-0.30, GNDVI 0.30-0.50,
                SAVI 0.25-0.40, NIR  0.30-0.45
  - ``low``     NDVI 0.20-0.35, NDRE 0.10-0.18, GNDVI 0.15-0.30,
                SAVI 0.12-0.25, NIR  0.20-0.30
  - ``none``    NDVI -0.10-0.10, NDRE 0.00-0.10, GNDVI 0.00-0.15,
                SAVI -0.05-0.10, NIR  0.10-0.25  (bare soil / water)

Output structure::

    ml/training/agriculture/data/synthetic_v1/
        train/
            tile_00000.npz       # "input" (float32 5xHxW) + "target" (uint8 HxW)
            ...
        val/
            tile_00000.npz
            ...
        MANIFEST.json

Run::

    python scripts/generate_agriculture_crop_stress_synthetic_dataset.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

GENERATOR_VERSION = "synthetic_v1"
SEED = 42
TILE_HW = (256, 256)
N_TRAIN = 1000
N_VAL = 200

VIGOR_LABELS: tuple[str, ...] = ("high", "medium", "low", "none")
VIGOR_CLASS_INDEX: dict[str, int] = {name: i for i, name in enumerate(VIGOR_LABELS)}

# Class-conditional uniform ranges for each VI. ``vi_ranges[class][vi] = (lo, hi)``.
VI_RANGES: dict[str, dict[str, tuple[float, float]]] = {
    "high":   {"ndvi": (0.65, 0.85), "ndre": (0.30, 0.50), "gndvi": (0.50, 0.65),
               "savi": (0.40, 0.55), "nir":  (0.45, 0.65)},
    "medium": {"ndvi": (0.40, 0.60), "ndre": (0.18, 0.30), "gndvi": (0.30, 0.50),
               "savi": (0.25, 0.40), "nir":  (0.30, 0.45)},
    "low":    {"ndvi": (0.20, 0.35), "ndre": (0.10, 0.18), "gndvi": (0.15, 0.30),
               "savi": (0.12, 0.25), "nir":  (0.20, 0.30)},
    "none":   {"ndvi": (-0.10, 0.10), "ndre": (0.00, 0.10), "gndvi": (0.00, 0.15),
               "savi": (-0.05, 0.10), "nir":  (0.10, 0.25)},
}
VI_NOISE_SIGMA = 0.02
VI_CHANNEL_ORDER: tuple[str, ...] = ("ndvi", "ndre", "gndvi", "savi", "nir")

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = REPO_ROOT / "ml" / "training" / "agriculture" / "data" / GENERATOR_VERSION


def _draw_ellipse(label_map: np.ndarray, cy: int, cx: int, ry: int, rx: int, vigor_label: int) -> None:
    """Paint an ellipse on the per-pixel label map (in-place)."""
    h, w = label_map.shape
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    mask = ((yy - cy) / max(ry, 1)) ** 2 + ((xx - cx) / max(rx, 1)) ** 2 <= 1.0
    label_map[mask] = vigor_label


def _generate_vigor_label_map(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    """Generate a smooth per-pixel vigor label map. Default = ``high`` (class 0)."""
    label_map = np.full((h, w), VIGOR_CLASS_INDEX["high"], dtype=np.uint8)

    # 1-3 medium-stress patches (moderate spatial size)
    n_medium = int(rng.integers(1, 4))
    for _ in range(n_medium):
        cy = int(rng.integers(40, h - 40))
        cx = int(rng.integers(40, w - 40))
        ry = int(rng.integers(20, 60))
        rx = int(rng.integers(20, 60))
        _draw_ellipse(label_map, cy, cx, ry, rx, VIGOR_CLASS_INDEX["medium"])

    # 0-2 low-stress patches (smaller, often nested inside a medium patch)
    n_low = int(rng.integers(0, 3))
    for _ in range(n_low):
        cy = int(rng.integers(50, h - 50))
        cx = int(rng.integers(50, w - 50))
        ry = int(rng.integers(8, 25))
        rx = int(rng.integers(8, 25))
        _draw_ellipse(label_map, cy, cx, ry, rx, VIGOR_CLASS_INDEX["low"])

    # 30% chance of a single ``none`` patch (water / bare soil)
    if rng.random() < 0.30:
        cy = int(rng.integers(30, h - 30))
        cx = int(rng.integers(30, w - 30))
        ry = int(rng.integers(15, 40))
        rx = int(rng.integers(15, 40))
        _draw_ellipse(label_map, cy, cx, ry, rx, VIGOR_CLASS_INDEX["none"])

    return label_map


def _synthesise_vi_channels(label_map: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Build a (5, H, W) float32 stack of VI values from the per-pixel label map."""
    h, w = label_map.shape
    stack = np.zeros((len(VI_CHANNEL_ORDER), h, w), dtype=np.float32)
    for class_idx, class_name in enumerate(VIGOR_LABELS):
        class_mask = label_map == class_idx
        if not class_mask.any():
            continue
        ranges = VI_RANGES[class_name]
        for ch_idx, ch_name in enumerate(VI_CHANNEL_ORDER):
            lo, hi = ranges[ch_name]
            # Uniform within range + additive Gaussian noise
            n = int(class_mask.sum())
            vals = rng.uniform(lo, hi, size=n).astype(np.float32)
            vals += (rng.standard_normal(n).astype(np.float32) * VI_NOISE_SIGMA)
            stack[ch_idx, class_mask] = vals
    return stack


def _generate_tile(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    h, w = TILE_HW
    label_map = _generate_vigor_label_map(rng, h, w)
    vi_stack = _synthesise_vi_channels(label_map, rng)
    return vi_stack, label_map


def _write_split(rng: np.random.Generator, split: str, n: int) -> dict[str, int]:
    split_dir = DATA_ROOT / split
    split_dir.mkdir(parents=True, exist_ok=True)
    class_pixel_counts = {name: 0 for name in VIGOR_LABELS}
    for i in range(n):
        vi_stack, label_map = _generate_tile(rng)
        np.savez_compressed(split_dir / f"tile_{i:05d}.npz", input=vi_stack, target=label_map)
        for class_idx, class_name in enumerate(VIGOR_LABELS):
            class_pixel_counts[class_name] += int((label_map == class_idx).sum())
    return class_pixel_counts


def main() -> int:
    rng = np.random.default_rng(SEED)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic agriculture crop-stress dataset at {DATA_ROOT}")
    print(f"  seed={SEED}, tile={TILE_HW}, train={N_TRAIN}, val={N_VAL}")
    train_pix = _write_split(rng, "train", N_TRAIN)
    val_pix = _write_split(rng, "val", N_VAL)

    n_train_px = sum(train_pix.values())
    n_val_px = sum(val_pix.values())
    train_frac = {k: round(v / n_train_px, 4) for k, v in train_pix.items()}
    val_frac = {k: round(v / n_val_px, 4) for k, v in val_pix.items()}

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "tile_hw": list(TILE_HW),
        "vi_channel_order": list(VI_CHANNEL_ORDER),
        "vigor_class_index": VIGOR_CLASS_INDEX,
        "vi_ranges_per_class": {
            name: {ch: list(r) for ch, r in ranges.items()}
            for name, ranges in VI_RANGES.items()
        },
        "vi_noise_sigma": VI_NOISE_SIGMA,
        "n_train": N_TRAIN,
        "n_val": N_VAL,
        "train_pixel_counts": train_pix,
        "val_pixel_counts": val_pix,
        "train_pixel_fractions": train_frac,
        "val_pixel_fractions": val_frac,
        "note": (
            "Synthetic 5-channel VI tiles with 4-class per-pixel vigor labels "
            "for pipeline validation only. Production deployment requires "
            "retraining on a real labelled corpus (Agriculture-Vision, "
            "USDA-shared captures, or customer field captures with "
            "operator-drawn polygons). See ml/cards/agriculture/crop_stress_segmenter.md."
        ),
    }
    (DATA_ROOT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print("Done.")
    print(f"  train pixel fractions: {train_frac}")
    print(f"  val pixel fractions:   {val_frac}")
    print(f"  manifest: {DATA_ROOT / 'MANIFEST.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
