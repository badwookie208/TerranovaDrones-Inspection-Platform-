"""
Generate a synthetic substation component-classification dataset.

Produces 64x64 single-channel thermal crops, one component per crop, with
class labels drawn from ``ComponentClassifier.CLASS_NAMES`` (10 classes).
The goal is NOT a production-ready classifier — it is to give the
training pipeline real-shape inputs so an
``component_classifier-0.1.0-candidate`` checkpoint can be produced as
proof that ``ml/training/substation/component_classifier_train.py``
composes end-to-end.

Real training will need an EPRI-Substation-Component-Imagery-like
labelled crops dataset (or equivalent utility-shared corpus), gated by a
data-sharing agreement and a NERC CIP scrub. See
``ml/cards/substation/component_classifier.md`` for the production plan.

Procedural shapes per class — stylised but distinguishable:

  - ``bushing``              : vertical cylinder with horizontal weather sheds wider than body
  - ``ct_pt``                : short box with a domed top
  - ``breaker``              : tall vertical body with a wider base
  - ``disconnect_switch``    : horizontal blade between two vertical supports ("H" pattern)
  - ``transformer_radiator`` : many thin vertical fins side by side (barcode)
  - ``transformer_tank``     : large warm rectangular block filling most of the frame
  - ``insulator``            : vertical stack of small discs
  - ``conductor``            : single thin horizontal line
  - ``arrester``             : compact vertical cylinder with sheds (shorter bushing)
  - ``unknown``              : random blob / non-structured noise

Each crop is a thermal °C array. Component bodies are warmer (~24-32°C)
than ambient (~17-19°C) so the classifier learns brightness contrast and
spatial pattern jointly.

Output structure::

    ml/training/substation/data/synthetic_v1/
        train/
            tile_00000.npz       # contains "image" (float32 H x W) + "class_id" (int8 scalar)
            ...
        val/
            tile_00000.npz
            ...
        MANIFEST.json

Run::

    python scripts/generate_substation_component_synthetic_dataset.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

import numpy as np

GENERATOR_VERSION = "synthetic_v1"
SEED = 42
CROP_HW = (64, 64)
N_TRAIN_PER_CLASS = 100   # 1000 train total
N_VAL_PER_CLASS = 20      # 200 val total

CLASS_NAMES: tuple[str, ...] = (
    "bushing",
    "ct_pt",
    "breaker",
    "disconnect_switch",
    "transformer_radiator",
    "transformer_tank",
    "insulator",
    "conductor",
    "arrester",
    "unknown",
)

AMBIENT_C = 18.0
AMBIENT_NOISE_C = 0.3
BODY_C_RANGE = (24.0, 32.0)
SHED_DELTA_C = -1.5     # weather sheds slightly cooler than body
BODY_NOISE_C = 0.6

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = REPO_ROOT / "ml" / "training" / "substation" / "data" / GENERATOR_VERSION


def _background(rng: np.random.Generator, h: int, w: int) -> np.ndarray:
    img = (
        np.full((h, w), AMBIENT_C, dtype=np.float32)
        + (rng.standard_normal((h, w), dtype=np.float32) * AMBIENT_NOISE_C)
    )
    return img


def _draw_rect(img: np.ndarray, r0: int, c0: int, r1: int, c1: int, temp_c: float, noise: float, rng) -> None:
    h, w = img.shape
    r0 = max(0, min(h, r0)); r1 = max(0, min(h, r1))
    c0 = max(0, min(w, c0)); c1 = max(0, min(w, c1))
    if r1 <= r0 or c1 <= c0:
        return
    block = (temp_c + rng.standard_normal((r1 - r0, c1 - c0), dtype=np.float32) * noise).astype(np.float32)
    img[r0:r1, c0:c1] = block


def _draw_disc(img: np.ndarray, cy: int, cx: int, radius: int, temp_c: float, noise: float, rng) -> None:
    h, w = img.shape
    yy, xx = np.meshgrid(np.arange(h), np.arange(w), indexing="ij")
    mask = (yy - cy) ** 2 + (xx - cx) ** 2 <= radius * radius
    if not mask.any():
        return
    n = int(mask.sum())
    img[mask] = (temp_c + rng.standard_normal(n) * noise).astype(np.float32)


def _make_bushing(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    cx = w // 2 + int(rng.integers(-3, 4))
    body_w = int(rng.integers(6, 12))
    top = int(rng.integers(2, 8))
    bottom = int(rng.integers(h - 6, h - 2))
    body_c = float(rng.uniform(*BODY_C_RANGE))
    _draw_rect(img, top, cx - body_w // 2, bottom, cx + body_w // 2, body_c, BODY_NOISE_C, rng)
    # Weather sheds — horizontal bands wider than the body
    n_sheds = int(rng.integers(4, 8))
    shed_w = body_w + int(rng.integers(2, 6))
    for s in np.linspace(top, bottom, n_sheds + 2)[1:-1]:
        sr = int(s)
        _draw_rect(img, sr - 1, cx - shed_w // 2, sr + 1, cx + shed_w // 2,
                   body_c + SHED_DELTA_C, BODY_NOISE_C, rng)
    return img


def _make_ct_pt(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    box_h = int(rng.integers(20, 32))
    box_w = int(rng.integers(20, 32))
    cy = h // 2 + int(rng.integers(-4, 4))
    cx = w // 2 + int(rng.integers(-4, 4))
    body_c = float(rng.uniform(*BODY_C_RANGE))
    _draw_rect(img, cy - box_h // 2, cx - box_w // 2, cy + box_h // 2, cx + box_w // 2,
               body_c, BODY_NOISE_C, rng)
    # Domed top — slightly cooler / arched
    dome_r = box_w // 2
    _draw_disc(img, cy - box_h // 2, cx, dome_r, body_c - 0.5, BODY_NOISE_C, rng)
    return img


def _make_breaker(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    cx = w // 2 + int(rng.integers(-2, 3))
    top = 2
    bottom = h - 2
    body_c = float(rng.uniform(*BODY_C_RANGE))
    # tall narrow vertical body
    body_w = int(rng.integers(6, 10))
    _draw_rect(img, top, cx - body_w // 2, bottom - 12, cx + body_w // 2,
               body_c, BODY_NOISE_C, rng)
    # wider base
    base_w = body_w + int(rng.integers(8, 14))
    _draw_rect(img, bottom - 12, cx - base_w // 2, bottom, cx + base_w // 2,
               body_c - 1.0, BODY_NOISE_C, rng)
    return img


def _make_disconnect_switch(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    body_c = float(rng.uniform(*BODY_C_RANGE))
    # Two vertical supports (left & right)
    sup_w = int(rng.integers(3, 6))
    left_x = int(rng.integers(8, 16))
    right_x = w - left_x - sup_w
    sup_top = int(rng.integers(8, 16))
    sup_bot = h - int(rng.integers(8, 16))
    _draw_rect(img, sup_top, left_x, sup_bot, left_x + sup_w, body_c, BODY_NOISE_C, rng)
    _draw_rect(img, sup_top, right_x, sup_bot, right_x + sup_w, body_c, BODY_NOISE_C, rng)
    # Horizontal blade between them
    blade_y = int(rng.integers(sup_top + 4, sup_bot - 4))
    blade_h = int(rng.integers(3, 5))
    _draw_rect(img, blade_y, left_x, blade_y + blade_h, right_x + sup_w,
               body_c + 1.5, BODY_NOISE_C, rng)
    return img


def _make_transformer_radiator(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    body_c = float(rng.uniform(*BODY_C_RANGE))
    # Many thin vertical fins — barcode pattern
    n_fins = int(rng.integers(10, 16))
    fin_top = int(rng.integers(4, 10))
    fin_bot = h - int(rng.integers(4, 10))
    margin = int(rng.integers(2, 6))
    span = w - 2 * margin
    fin_width = max(1, span // (2 * n_fins))
    gap = max(1, (span - n_fins * fin_width) // n_fins)
    x = margin
    for _ in range(n_fins):
        if x + fin_width > w - margin:
            break
        _draw_rect(img, fin_top, x, fin_bot, x + fin_width, body_c, BODY_NOISE_C, rng)
        x += fin_width + gap
    return img


def _make_transformer_tank(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    body_c = float(rng.uniform(*BODY_C_RANGE))
    # Big rectangle filling most of the crop
    pad_v = int(rng.integers(3, 8))
    pad_h = int(rng.integers(3, 8))
    _draw_rect(img, pad_v, pad_h, h - pad_v, w - pad_h, body_c, BODY_NOISE_C, rng)
    return img


def _make_insulator(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    cx = w // 2 + int(rng.integers(-3, 4))
    body_c = float(rng.uniform(*BODY_C_RANGE))
    # Stack of small discs along a vertical axis
    n_discs = int(rng.integers(5, 9))
    radius = int(rng.integers(4, 7))
    y_positions = np.linspace(radius + 2, h - radius - 2, n_discs).astype(int)
    for y in y_positions:
        _draw_disc(img, int(y), cx, radius, body_c, BODY_NOISE_C, rng)
    return img


def _make_conductor(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    body_c = float(rng.uniform(*BODY_C_RANGE))
    # Single thin horizontal line crossing
    y = int(rng.integers(h // 4, 3 * h // 4))
    thickness = int(rng.integers(2, 4))
    _draw_rect(img, y, 0, y + thickness, w, body_c, BODY_NOISE_C, rng)
    return img


def _make_arrester(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    cx = w // 2 + int(rng.integers(-3, 4))
    body_w = int(rng.integers(8, 14))
    top = int(rng.integers(8, 16))      # shorter than bushing
    bottom = h - int(rng.integers(6, 12))
    body_c = float(rng.uniform(*BODY_C_RANGE))
    _draw_rect(img, top, cx - body_w // 2, bottom, cx + body_w // 2, body_c, BODY_NOISE_C, rng)
    # Fewer sheds than bushing
    n_sheds = int(rng.integers(3, 5))
    shed_w = body_w + int(rng.integers(2, 4))
    for s in np.linspace(top, bottom, n_sheds + 2)[1:-1]:
        sr = int(s)
        _draw_rect(img, sr - 1, cx - shed_w // 2, sr + 1, cx + shed_w // 2,
                   body_c + SHED_DELTA_C, BODY_NOISE_C, rng)
    return img


def _make_unknown(rng: np.random.Generator) -> np.ndarray:
    h, w = CROP_HW
    img = _background(rng, h, w)
    # Random blob OR just noisy background
    kind = int(rng.integers(0, 3))
    if kind == 0:
        # noisy blob
        cy = int(rng.integers(8, h - 8))
        cx = int(rng.integers(8, w - 8))
        r = int(rng.integers(4, 10))
        body_c = float(rng.uniform(*BODY_C_RANGE)) + float(rng.uniform(-2.0, 2.0))
        _draw_disc(img, cy, cx, r, body_c, BODY_NOISE_C * 2.0, rng)
    elif kind == 1:
        # diagonal smear
        body_c = float(rng.uniform(*BODY_C_RANGE))
        for k in range(int(rng.integers(8, 20))):
            y = int(rng.integers(0, h))
            x = int(rng.integers(0, w))
            _draw_rect(img, y, x, y + 3, x + 3, body_c, BODY_NOISE_C, rng)
    else:
        # just noisy background, no structure
        pass
    return img


_CLASS_FACTORIES: dict[str, Callable[[np.random.Generator], np.ndarray]] = {
    "bushing":              _make_bushing,
    "ct_pt":                _make_ct_pt,
    "breaker":              _make_breaker,
    "disconnect_switch":    _make_disconnect_switch,
    "transformer_radiator": _make_transformer_radiator,
    "transformer_tank":     _make_transformer_tank,
    "insulator":            _make_insulator,
    "conductor":            _make_conductor,
    "arrester":             _make_arrester,
    "unknown":              _make_unknown,
}


def _write_split(rng: np.random.Generator, split: str, n_per_class: int) -> dict[str, int]:
    split_dir = DATA_ROOT / split
    split_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {cls: 0 for cls in CLASS_NAMES}
    tile_idx = 0
    # Interleave classes so the resulting file order isn't sorted by class.
    for i in range(n_per_class):
        for cls_idx, cls in enumerate(CLASS_NAMES):
            img = _CLASS_FACTORIES[cls](rng)
            out = split_dir / f"tile_{tile_idx:05d}.npz"
            np.savez_compressed(out, image=img, class_id=np.int8(cls_idx))
            counts[cls] += 1
            tile_idx += 1
    return counts


def main() -> int:
    rng = np.random.default_rng(SEED)
    DATA_ROOT.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic substation component dataset at {DATA_ROOT}")
    print(f"  seed={SEED}, crop={CROP_HW}, train_per_class={N_TRAIN_PER_CLASS}, val_per_class={N_VAL_PER_CLASS}")
    train_counts = _write_split(rng, "train", N_TRAIN_PER_CLASS)
    val_counts = _write_split(rng, "val", N_VAL_PER_CLASS)

    manifest = {
        "generator_version": GENERATOR_VERSION,
        "seed": SEED,
        "crop_hw": list(CROP_HW),
        "class_names": list(CLASS_NAMES),
        "n_train_per_class": N_TRAIN_PER_CLASS,
        "n_val_per_class": N_VAL_PER_CLASS,
        "n_train_total": sum(train_counts.values()),
        "n_val_total": sum(val_counts.values()),
        "ambient_c": AMBIENT_C,
        "body_c_range": list(BODY_C_RANGE),
        "splits": {
            "train": {"count": sum(train_counts.values()), "kind_counts": train_counts},
            "val":   {"count": sum(val_counts.values()),   "kind_counts": val_counts},
        },
        "note": (
            "Synthetic single-channel thermal crops for pipeline validation. "
            "Production training requires a real labelled corpus (EPRI ESCI-like "
            "or utility-shared captures) gated by a data-sharing agreement and "
            "a NERC CIP scrub. See ml/cards/substation/component_classifier.md."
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
