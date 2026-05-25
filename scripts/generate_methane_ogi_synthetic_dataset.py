"""
Generate a synthetic methane OGI plume training/validation dataset.

The goal is NOT to produce production-ready model weights. It is to give the
methane training pipeline real-shape inputs so that a ``-candidate`` OGI
checkpoint can be produced as proof that
``ml/training/oil_gas/methane/ogi_train.py`` actually composes end-to-end.
Real-data training requires a Stanford METEC-grade controlled-release
dataset (or equivalent), which is the next ADR.

Output structure::

    ml/training/oil_gas/methane/data/synthetic_v1/
        train/
            tile_00000.npz        # "image" (float32 H x W) + "mask" (uint8 H x W)
            tile_00001.npz
            ...
        val/
            tile_00000.npz
            ...
        MANIFEST.json

Each tile is 256x256 float32 single-channel "absorption-contrast" image (the
units after the methane OGI extractor's background subtraction). Values are
small (mostly +/- 0.05 noise) with smudged Gaussian plume signatures added.
This is a heavily simplified physical model — real OGI captures have BRDF
artefacts, sensor non-uniformity correction (NUC) noise, scene clutter
(structures, vegetation, tank tops), and dynamic plume mechanics that a
single-frame procedural generator cannot reproduce.

Plume mixture (each tile drawn independently):

  - 40% "no plume"                   -> empty mask
  - 30% small wisp (sigma~6 px)       -> small low-magnitude blob
  - 20% larger drift (sigma~12-20 px) -> elongated downwind plume
  - 10% super-emitter (sigma~18-30)   -> bright, large plume

A plume is parameterised by source (sx, sy), wind direction (vx, vy),
sigma_along (along-wind), sigma_across (cross-wind, smaller), and a peak
amplitude. The intensity at pixel (x, y) is::

    amp * exp(-(d_along/sigma_along)^2/2 - (d_across/sigma_across)^2/2)

where (d_along, d_across) are the rotated coordinates relative to the source.

Mask: 1 wherever the plume intensity exceeds the noise floor by a margin.

Run::

    python scripts/generate_methane_ogi_synthetic_dataset.py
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
N_TRAIN = 1000
N_VAL = 200

# Per-tile defect mixture (sums to 1.0).
PLUME_MIX = {
    "none":           0.40,
    "small_wisp":     0.30,
    "larger_drift":   0.20,
    "super_emitter":  0.10,
}

# Absorption-contrast field background statistics (post-bg-subtraction
# OGI residuals are roughly mean-zero with small variance).
BG_NOISE_SIGMA = 0.015     # +/- ~3-sigma stays within +/- 0.045
MASK_THRESHOLD = 0.020     # signal must exceed this to enter the mask

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = REPO_ROOT / "ml" / "training" / "oil_gas" / "methane" / "data" / GENERATOR_VERSION


def _sample_plume_kind(rng: np.random.Generator) -> str:
    r = float(rng.random())
    cumulative = 0.0
    for kind, prob in PLUME_MIX.items():
        cumulative += prob
        if r < cumulative:
            return kind
    return "none"


def _plume_params(kind: str, rng: np.random.Generator, h: int, w: int) -> dict[str, Any]:
    """Sample (source, wind direction, sigmas, amplitude) for a plume kind."""
    sx = float(rng.uniform(0.2 * w, 0.8 * w))
    sy = float(rng.uniform(0.2 * h, 0.8 * h))
    # Wind direction: unit vector. Prefer roughly-rightward winds so plumes
    # don't always exit the frame the same way; full range.
    theta = float(rng.uniform(0.0, 2.0 * np.pi))
    vx = float(np.cos(theta))
    vy = float(np.sin(theta))
    if kind == "small_wisp":
        sigma_along = float(rng.uniform(5.0, 10.0))
        sigma_across = sigma_along * float(rng.uniform(0.55, 0.85))
        amp = float(rng.uniform(0.03, 0.06))
    elif kind == "larger_drift":
        sigma_along = float(rng.uniform(12.0, 22.0))
        sigma_across = sigma_along * float(rng.uniform(0.40, 0.65))
        amp = float(rng.uniform(0.04, 0.08))
    elif kind == "super_emitter":
        sigma_along = float(rng.uniform(20.0, 35.0))
        sigma_across = sigma_along * float(rng.uniform(0.45, 0.70))
        amp = float(rng.uniform(0.08, 0.15))
    else:
        raise ValueError(kind)
    return {
        "sx": sx,
        "sy": sy,
        "vx": vx,
        "vy": vy,
        "sigma_along": sigma_along,
        "sigma_across": sigma_across,
        "amp": amp,
    }


def _add_plume(field: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Add a plume intensity field (returned, additive). Returns the plume
    contribution alone (not added in-place) so the caller can also build a
    mask from it."""
    h, w = field.shape
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    dx = xx - params["sx"]
    dy = yy - params["sy"]
    # Rotate into (along, across) frame
    d_along = dx * params["vx"] + dy * params["vy"]
    d_across = -dx * params["vy"] + dy * params["vx"]
    sa = params["sigma_along"]
    sc = params["sigma_across"]
    contrib = params["amp"] * np.exp(
        -(d_along ** 2) / (2.0 * sa ** 2) - (d_across ** 2) / (2.0 * sc ** 2)
    )
    return contrib.astype(np.float32)


def _generate_tile(rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, str]:
    h, w = TILE_HW
    bg = (rng.standard_normal((h, w)) * BG_NOISE_SIGMA).astype(np.float32)
    kind = _sample_plume_kind(rng)
    if kind == "none":
        return bg.astype(np.float32), np.zeros((h, w), dtype=np.uint8), kind

    params = _plume_params(kind, rng, h, w)
    plume = _add_plume(bg, params)

    # A small probability of a second plume in larger_drift / super_emitter
    # tiles, to make the segmentation problem nontrivial.
    if kind in ("larger_drift", "super_emitter") and rng.random() < 0.25:
        params2 = _plume_params(rng.choice(["small_wisp", "larger_drift"]), rng, h, w)
        plume = plume + _add_plume(bg, params2)

    img = bg + plume
    # Mask: where the plume contribution exceeds the threshold (i.e. clearly
    # above the noise floor). This is what a hand-annotator would draw.
    mask = (plume > MASK_THRESHOLD).astype(np.uint8)
    return img.astype(np.float32), mask, kind


def _write_split(rng: np.random.Generator, split: str, n: int) -> dict[str, int]:
    split_dir = DATA_ROOT / split
    split_dir.mkdir(parents=True, exist_ok=True)
    counts = {k: 0 for k in PLUME_MIX}
    for i in range(n):
        img, mask, kind = _generate_tile(rng)
        np.savez_compressed(split_dir / f"tile_{i:05d}.npz", image=img, mask=mask)
        counts[kind] += 1
    return counts


def main() -> int:
    rng = np.random.default_rng(SEED)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic methane OGI dataset at {DATA_ROOT}")
    print(f"  seed={SEED}, tile={TILE_HW}, train={N_TRAIN}, val={N_VAL}")
    train_counts = _write_split(rng, "train", N_TRAIN)
    val_counts = _write_split(rng, "val", N_VAL)

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "tile_hw": list(TILE_HW),
        "bg_noise_sigma": BG_NOISE_SIGMA,
        "mask_threshold": MASK_THRESHOLD,
        "plume_mix_probs": PLUME_MIX,
        "splits": {
            "train": {"count": N_TRAIN, "kind_counts": train_counts},
            "val":   {"count": N_VAL,   "kind_counts": val_counts},
        },
        "note": (
            "Synthetic-only OGI absorption-contrast tiles for pipeline "
            "validation. Production training requires real controlled-release "
            "data (Stanford METEC-grade or equivalent). See "
            "ml/cards/oil_gas/methane/ogi_plume_unet.md."
        ),
    }
    (DATA_ROOT / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    print("Done.")
    print(f"  train counts: {train_counts}")
    print(f"  val counts:   {val_counts}")
    print(f"  manifest: {DATA_ROOT / 'MANIFEST.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
