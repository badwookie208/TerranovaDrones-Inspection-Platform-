"""
Generate a synthetic solar PV hotspot training/validation dataset.

The goal of this dataset is NOT to produce production-ready model weights.
Its goal is to give the training pipeline real-shape inputs so that a
``-candidate`` checkpoint can be produced as proof that
``ml/training/solar/thermal/hotspot_train.py`` actually composes
end-to-end. Production deployment requires retraining on a real labeled
dataset (NREL InfraRed Solar Module Anomaly Dataset, customer flight
captures, or similar) — see ``ml/cards/solar/thermal/hotspot_unet.md``.

Output structure::

    ml/training/solar/thermal/data/synthetic_v1/
        train/
            tile_00000.npz        # contains "image" (float32 HxW) + "mask" (uint8 HxW)
            tile_00001.npz
            ...
        val/
            tile_00000.npz
            ...
        MANIFEST.json             # records seed, counts, generator version

Each tile is 256x256 float32 single-channel pseudo-radiometric (degC-like)
with a synthetic 12x12 panel grid baked in. Hotspot patterns are sampled
from a small mixture:

  - 30% empty (no defect)              -> mask all zeros
  - 30% single-cell hotspot             -> small high-delta patch
  - 20% multi-cell hotspot cluster      -> 3-7 adjacent cells warmer
  - 10% sub-string warm band            -> a row of cells uniformly warmer
  - 10% diode-like linear stripe        -> single linear warm streak

Run::

    python scripts/generate_solar_hotspot_synthetic_dataset.py

The script is deterministic for a given seed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

GENERATOR_VERSION = "synthetic_v1"
SEED = 42
TILE_HW = (256, 256)
PANEL_CELLS_PER_AXIS = 12
N_TRAIN = 1000
N_VAL = 200

# Defect-mixture sampling probabilities (sum to 1.0)
DEFECT_MIX = {
    "none":                 0.30,
    "single_cell":          0.30,
    "multi_cell_cluster":   0.20,
    "sub_string_warm":      0.10,
    "linear_stripe":        0.10,
}

# Approximate thermal scene parameters (degC)
BG_TEMP_C = 30.0
BG_SPATIAL_GRADIENT_C = 1.5    # gentle east-west gradient
CELL_BOUNDARY_DELTA_C = -0.6   # cooler grid lines
NOISE_SIGMA_C = 0.4

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / GENERATOR_VERSION


def _panel_grid_base(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    """Background panel field: warm baseline + gentle gradient + grid lines + noise."""
    grad = np.linspace(-1.0, 1.0, w, dtype=np.float32) * BG_SPATIAL_GRADIENT_C
    img = BG_TEMP_C + np.tile(grad, (h, 1))

    # Cell boundary grid: every (h / cells) rows / (w / cells) cols.
    cell_h = h / PANEL_CELLS_PER_AXIS
    cell_w = w / PANEL_CELLS_PER_AXIS
    for i in range(PANEL_CELLS_PER_AXIS + 1):
        row = int(round(i * cell_h))
        if 0 <= row < h:
            img[row, :] += CELL_BOUNDARY_DELTA_C
        col = int(round(i * cell_w))
        if 0 <= col < w:
            img[:, col] += CELL_BOUNDARY_DELTA_C

    img += rng.standard_normal((h, w), dtype=np.float32) * NOISE_SIGMA_C
    return img.astype(np.float32)


def _cell_bbox(row: int, col: int, h: int, w: int) -> tuple[int, int, int, int]:
    """Return (r0, r1, c0, c1) integer pixel bounds for cell (row, col)."""
    cell_h = h / PANEL_CELLS_PER_AXIS
    cell_w = w / PANEL_CELLS_PER_AXIS
    r0 = int(round(row * cell_h)) + 1
    r1 = int(round((row + 1) * cell_h)) - 1
    c0 = int(round(col * cell_w)) + 1
    c1 = int(round((col + 1) * cell_w)) - 1
    return r0, r1, c0, c1


def _stamp_cell_hot(
    img: np.ndarray,
    mask: np.ndarray,
    row: int,
    col: int,
    delta_c: float,
) -> None:
    r0, r1, c0, c1 = _cell_bbox(row, col, img.shape[0], img.shape[1])
    img[r0:r1, c0:c1] += delta_c
    mask[r0:r1, c0:c1] = 1


def _add_single_cell(rng: np.random.Generator, img: np.ndarray, mask: np.ndarray) -> None:
    row = int(rng.integers(0, PANEL_CELLS_PER_AXIS))
    col = int(rng.integers(0, PANEL_CELLS_PER_AXIS))
    delta = float(rng.uniform(15.0, 25.0))
    _stamp_cell_hot(img, mask, row, col, delta)


def _add_multi_cell_cluster(rng: np.random.Generator, img: np.ndarray, mask: np.ndarray) -> None:
    # Pick a seed that has at least some room to grow (not the absolute corner).
    seed_row = int(rng.integers(1, PANEL_CELLS_PER_AXIS - 1))
    seed_col = int(rng.integers(1, PANEL_CELLS_PER_AXIS - 1))
    n_cells = int(rng.integers(3, 8))
    delta = float(rng.uniform(8.0, 16.0))
    cluster: set[tuple[int, int]] = {(seed_row, seed_col)}
    # Random-walk growth: at each step pick a random existing cluster cell
    # and add an in-range 4-neighbour. Cap iterations to avoid pathological
    # cases (e.g., the cluster is surrounded and can't grow).
    max_iters = n_cells * 8
    for _ in range(max_iters):
        if len(cluster) >= n_cells:
            break
        r, c = list(cluster)[int(rng.integers(0, len(cluster)))]
        nbrs = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
        rng.shuffle(nbrs)
        for nr, nc in nbrs:
            if (
                0 <= nr < PANEL_CELLS_PER_AXIS
                and 0 <= nc < PANEL_CELLS_PER_AXIS
                and (nr, nc) not in cluster
            ):
                cluster.add((nr, nc))
                break
    for r, c in cluster:
        _stamp_cell_hot(img, mask, r, c, delta)


def _add_sub_string_warm(rng: np.random.Generator, img: np.ndarray, mask: np.ndarray) -> None:
    row = int(rng.integers(0, PANEL_CELLS_PER_AXIS))
    n_cells = int(rng.integers(4, PANEL_CELLS_PER_AXIS))
    col_start = int(rng.integers(0, PANEL_CELLS_PER_AXIS - n_cells + 1))
    delta = float(rng.uniform(5.0, 10.0))
    for c in range(col_start, col_start + n_cells):
        _stamp_cell_hot(img, mask, row, c, delta)


def _add_linear_stripe(rng: np.random.Generator, img: np.ndarray, mask: np.ndarray) -> None:
    """A diode-like thin warm linear streak across part of the array."""
    h, w = img.shape
    orientation_h = bool(rng.integers(0, 2))
    delta = float(rng.uniform(10.0, 18.0))
    if orientation_h:
        row = int(rng.integers(8, h - 8))
        col_start = int(rng.integers(0, w // 3))
        col_end = int(rng.integers(2 * w // 3, w))
        thickness = int(rng.integers(2, 4))
        img[row : row + thickness, col_start:col_end] += delta
        mask[row : row + thickness, col_start:col_end] = 1
    else:
        col = int(rng.integers(8, w - 8))
        row_start = int(rng.integers(0, h // 3))
        row_end = int(rng.integers(2 * h // 3, h))
        thickness = int(rng.integers(2, 4))
        img[row_start:row_end, col : col + thickness] += delta
        mask[row_start:row_end, col : col + thickness] = 1


_DEFECT_FNS = {
    "single_cell":          _add_single_cell,
    "multi_cell_cluster":   _add_multi_cell_cluster,
    "sub_string_warm":      _add_sub_string_warm,
    "linear_stripe":        _add_linear_stripe,
}


def _sample_defect_kind(rng: np.random.Generator) -> str:
    r = float(rng.random())
    cumulative = 0.0
    for kind, prob in DEFECT_MIX.items():
        cumulative += prob
        if r < cumulative:
            return kind
    return "none"


def _generate_tile(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, str]:
    h, w = TILE_HW
    img = _panel_grid_base(rng, h, w)
    mask = np.zeros((h, w), dtype=np.uint8)
    kind = _sample_defect_kind(rng)
    if kind != "none":
        _DEFECT_FNS[kind](rng, img, mask)
    return img, mask, kind


def _write_split(rng: np.random.Generator, split: str, n: int) -> dict[str, int]:
    split_dir = DATA_ROOT / split
    split_dir.mkdir(parents=True, exist_ok=True)
    kind_counts: dict[str, int] = {k: 0 for k in DEFECT_MIX}
    for i in range(n):
        img, mask, kind = _generate_tile(rng)
        out = split_dir / f"tile_{i:05d}.npz"
        np.savez_compressed(out, image=img, mask=mask)
        kind_counts[kind] += 1
    return kind_counts


def main() -> int:
    rng = np.random.default_rng(SEED)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic dataset at {DATA_ROOT}")
    print(f"  seed={SEED}, tile={TILE_HW}, train={N_TRAIN}, val={N_VAL}")
    train_counts = _write_split(rng, "train", N_TRAIN)
    val_counts = _write_split(rng, "val", N_VAL)

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "tile_hw": list(TILE_HW),
        "panel_cells_per_axis": PANEL_CELLS_PER_AXIS,
        "defect_mix_probs": DEFECT_MIX,
        "splits": {
            "train": {"count": N_TRAIN, "kind_counts": train_counts},
            "val": {"count": N_VAL, "kind_counts": val_counts},
        },
        "note": (
            "Synthetic data for pipeline validation only. Production training "
            "requires a real labeled dataset (e.g. NREL InfraRed Solar Module "
            "Anomaly Dataset). See ml/cards/solar/thermal/hotspot_unet.md."
        ),
    }
    (DATA_ROOT / "MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print("Done.")
    print(f"  train counts: {train_counts}")
    print(f"  val counts:   {val_counts}")
    print(f"  manifest: {DATA_ROOT / 'MANIFEST.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
