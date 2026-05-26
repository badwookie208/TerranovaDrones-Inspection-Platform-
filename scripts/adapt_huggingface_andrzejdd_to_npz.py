from __future__ import annotations

"""
Adapter — HuggingFace ``AndrzejDD/15-class-Substation-Equipment`` →
the platform's per-crop ``tile_*.npz`` substation component classification
format used by ``SubstationComponentDataset`` in
``ml/training/substation/component_classifier_train.py``.

This is the Stage 1 substation real-data adoption adapter per
``docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md``.

License: Apache-2.0 (source dataset). Output ``MANIFEST.json`` carries the
verbatim attribution string per ADR-0007's Apache-2.0 attribution
discipline.

Per-tile contract (matches ADR-0002 and the existing synthetic-v1
generator):

  image:    float32[H, W] single-channel, mean-subtracted in the loader.
  class_id: int8 scalar in [0, 9] indexed against
            ``ComponentClassifier.CLASS_NAMES``.

Source classes are mapped onto the 10-class platform taxonomy via
``SOURCE_TO_PLATFORM_CLASS`` below. Source classes that don't fit any
platform class collapse to ``unknown`` (platform class 9). Honest scope:
3 of 10 platform classes (``bushing``, ``transformer_radiator``,
``conductor``) have ZERO source-class coverage and the trained head will
be at-or-near-random on those classes. ``disconnect_switch`` is heavily
over-represented (6 of 15 source classes map to it).

This adapter requires the source corpus pre-downloaded at
``_external/huggingface_andrzejdd/{train,val,test}.zip``. The download
itself uses ``curl.exe -L --ssl-no-revoke`` per the platform's Windows-
schannel workaround documented in the 37th audit-doc follow-up.
"""

import argparse
import io
import json
import logging
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.substation.models.component_classifier import (  # noqa: E402
    ComponentClassifier,
)

# --------------------------------------------------------------------------- #
# Source <-> platform class-mapping table (the adapter's primary contract)    #
# --------------------------------------------------------------------------- #

# Source class names (15) from dataset.yaml on the HuggingFace dataset card.
SOURCE_CLASS_NAMES: tuple[str, ...] = (
    "Open blade disconnect switch",
    "Closed blade disconnect switch",
    "Open tandem disconnect switch",
    "Closed tandem disconnect switch",
    "Breaker",
    "Fuse disconnect switch",
    "Glass disc insulator",
    "Porcelain pin insulator",
    "Muffle",
    "Lightning arrester",
    "Recloser",
    "Power transformer",
    "Current transformer",
    "Potential transformer",
    "Tripolar disconnect switch",
)

# Platform class names from ComponentClassifier.CLASS_NAMES (verified at
# import time below).
PLATFORM_CLASS_NAMES: tuple[str, ...] = (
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

# Source-class-index → platform-class-index mapping (15 → 10).
# `unknown` (9) is used for source classes that don't fit any platform class.
# This mapping is the adapter's load-bearing contract artefact; ADR-0007 §3
# step 4 names the table as the adapter's "primary contract artefact".
# CATCH_ALL_CLASS_IDX = 9 (see below) is excluded from "covered classes"
# downstream because it's a destination for source classes that don't fit
# any platform class, not a clean per-class signal.
CATCH_ALL_CLASS_IDX: int = 9  # PLATFORM_CLASS_NAMES[9] == 'unknown'

SOURCE_TO_PLATFORM_CLASS: dict[int, int] = {
    0:  3,   # Open blade disconnect switch  -> disconnect_switch
    1:  3,   # Closed blade disconnect switch -> disconnect_switch
    2:  3,   # Open tandem disconnect switch  -> disconnect_switch
    3:  3,   # Closed tandem disconnect switch -> disconnect_switch
    4:  2,   # Breaker                         -> breaker
    5:  3,   # Fuse disconnect switch          -> disconnect_switch (distribution-fuse-cutout)
    6:  6,   # Glass disc insulator            -> insulator
    7:  6,   # Porcelain pin insulator         -> insulator
    8:  9,   # Muffle                          -> unknown (cable splice cover; not in platform taxonomy)
    9:  8,   # Lightning arrester              -> arrester
    10: 9,   # Recloser                        -> unknown (distribution-pole automatic breaker; honest call)
    11: 5,   # Power transformer               -> transformer_tank
    12: 1,   # Current transformer             -> ct_pt
    13: 1,   # Potential transformer           -> ct_pt
    14: 3,   # Tripolar disconnect switch      -> disconnect_switch
}

# --------------------------------------------------------------------------- #
# Apache-2.0 attribution (verbatim — required per ADR-0007)                   #
# --------------------------------------------------------------------------- #

ATTRIBUTION_VERBATIM: str = (
    'Trained / derived from the "15-class-Substation-Equipment" dataset by '
    "AndrzejDD on HuggingFace, available at "
    "https://huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment. "
    "Used under the Apache License 2.0; the NOTICE file from the upstream "
    "distribution is preserved in _external/huggingface_andrzejdd/NOTICE "
    "(if present in the source distribution; the upstream README.md does "
    "not currently include a NOTICE file as of 2026-05-25, so this adapter "
    "preserves only the LICENSE-as-known and the upstream URL)."
)

LICENSE: str = "Apache-2.0 (SPDX)"
SOURCE_URL: str = (
    "https://huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment"
)

# --------------------------------------------------------------------------- #
# Adapter                                                                      #
# --------------------------------------------------------------------------- #

SOURCE_DIR = REPO_ROOT / "_external" / "huggingface_andrzejdd"
OUTPUT_ROOT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "substation"
    / "data"
    / "component_huggingface_andrzejdd_v1"
)

# Target crop size matches the synthetic v1 generator (CROP_HW=(64,64)).
TILE_HW: tuple[int, int] = (64, 64)


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _rgb_to_luminance(rgb_arr: np.ndarray) -> np.ndarray:
    """ITU-R BT.601 luma transform: 0.299 R + 0.587 G + 0.114 B."""
    if rgb_arr.ndim != 3 or rgb_arr.shape[2] != 3:
        raise ValueError(
            f"_rgb_to_luminance expected (H,W,3); got shape {rgb_arr.shape}"
        )
    r = rgb_arr[..., 0].astype(np.float32)
    g = rgb_arr[..., 1].astype(np.float32)
    b = rgb_arr[..., 2].astype(np.float32)
    return 0.2989 * r + 0.5870 * g + 0.1140 * b


def _resize_to_tile(arr_hw: np.ndarray) -> np.ndarray:
    """Resize HxW float array to TILE_HW via PIL.Image.LANCZOS."""
    img = Image.fromarray(arr_hw.astype(np.float32), mode="F")
    img = img.resize((TILE_HW[1], TILE_HW[0]), Image.Resampling.LANCZOS)
    return np.asarray(img, dtype=np.float32)


def _yolo_bbox_to_pixel(
    img_w: int, img_h: int, xc: float, yc: float, w: float, h: float
) -> tuple[int, int, int, int]:
    """YOLO normalised (xc,yc,w,h) → pixel (x0,y0,x1,y1), clipped to image bounds."""
    x0 = int(round((xc - w / 2.0) * img_w))
    y0 = int(round((yc - h / 2.0) * img_h))
    x1 = int(round((xc + w / 2.0) * img_w))
    y1 = int(round((yc + h / 2.0) * img_h))
    x0 = max(0, min(x0, img_w - 1))
    y0 = max(0, min(y0, img_h - 1))
    x1 = max(x0 + 1, min(x1, img_w))
    y1 = max(y0 + 1, min(y1, img_h))
    return x0, y0, x1, y1


def _extract_zip_to_dir(zip_path: Path, dest_dir: Path) -> int:
    """Extract zip_path into dest_dir, returning entry count."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(dest_dir)
        n = len(zf.namelist())
    return n


def _find_image_label_pairs(root: Path) -> list[tuple[Path, Path]]:
    """Find (image_path, label_path) pairs in YOLO ImageFolder layout.

    Inspects root recursively for image files (.jpg/.jpeg/.png) and tries to
    find a matching .txt label file (same stem, anywhere under root).

    Dedupes by absolute path because on Windows NTFS the filesystem is
    case-insensitive by default, so ``*.jpg`` and ``*.JPG`` rglob patterns
    return the SAME entries — without dedup the pair count doubles.
    """
    seen: set[Path] = set()
    image_paths: list[Path] = []
    for ext in ("*.jpg", "*.jpeg", "*.png", "*.JPG", "*.JPEG", "*.PNG"):
        for p in root.rglob(ext):
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                image_paths.append(p)

    # Map stem -> label path (last-write-wins for collisions; YOLO datasets
    # typically have unique stems anyway).
    label_index: dict[str, Path] = {}
    for txt in root.rglob("*.txt"):
        label_index[txt.stem] = txt

    pairs: list[tuple[Path, Path]] = []
    for img in image_paths:
        label = label_index.get(img.stem)
        if label is not None:
            pairs.append((img, label))
    return pairs


def _process_split(
    split_name: str,
    src_root: Path,
    dest_dir: Path,
    *,
    max_images: Optional[int] = None,
) -> dict:
    """Process one split (train/val): crop each YOLO bbox into a tile.

    Returns per-split stats dict for the MANIFEST.
    """
    pairs = _find_image_label_pairs(src_root)
    if max_images is not None:
        pairs = pairs[:max_images]

    dest_dir.mkdir(parents=True, exist_ok=True)
    tile_count = 0
    per_class_count: dict[int, int] = {i: 0 for i in range(len(PLATFORM_CLASS_NAMES))}
    per_source_class_seen: dict[int, int] = {
        i: 0 for i in range(len(SOURCE_CLASS_NAMES))
    }
    invalid_bbox_count = 0

    for img_path, label_path in pairs:
        try:
            img = Image.open(img_path).convert("RGB")
        except Exception as e:
            logging.warning("skipping unreadable image %s: %s", img_path, e)
            continue
        img_arr = np.asarray(img, dtype=np.uint8)
        img_h, img_w = img_arr.shape[:2]

        try:
            with label_path.open("r", encoding="utf-8") as f:
                label_lines = [ln.strip() for ln in f if ln.strip()]
        except Exception as e:
            logging.warning("skipping unreadable label %s: %s", label_path, e)
            continue

        for ln in label_lines:
            parts = ln.split()
            if len(parts) < 5:
                invalid_bbox_count += 1
                continue
            try:
                src_class_id = int(parts[0])
                xc, yc, w, h = (float(parts[1]), float(parts[2]),
                                float(parts[3]), float(parts[4]))
            except ValueError:
                invalid_bbox_count += 1
                continue
            if src_class_id < 0 or src_class_id >= len(SOURCE_CLASS_NAMES):
                invalid_bbox_count += 1
                continue
            per_source_class_seen[src_class_id] = (
                per_source_class_seen[src_class_id] + 1
            )

            x0, y0, x1, y1 = _yolo_bbox_to_pixel(img_w, img_h, xc, yc, w, h)
            if x1 - x0 < 4 or y1 - y0 < 4:
                invalid_bbox_count += 1
                continue
            crop_rgb = img_arr[y0:y1, x0:x1]
            crop_lum = _rgb_to_luminance(crop_rgb)
            crop_tile = _resize_to_tile(crop_lum)

            platform_class_id = SOURCE_TO_PLATFORM_CLASS[src_class_id]
            per_class_count[platform_class_id] = (
                per_class_count[platform_class_id] + 1
            )

            out_path = dest_dir / f"tile_{tile_count:08d}.npz"
            np.savez_compressed(
                out_path,
                image=crop_tile.astype(np.float32),
                class_id=np.int8(platform_class_id),
            )
            tile_count += 1

    stats: dict = {
        "split": split_name,
        "n_source_image_label_pairs": len(pairs),
        "n_tiles_written": tile_count,
        "n_invalid_bboxes": invalid_bbox_count,
        "per_platform_class_count": {
            PLATFORM_CLASS_NAMES[i]: per_class_count[i]
            for i in range(len(PLATFORM_CLASS_NAMES))
        },
        "per_source_class_seen": {
            SOURCE_CLASS_NAMES[i]: per_source_class_seen[i]
            for i in range(len(SOURCE_CLASS_NAMES))
        },
    }
    logging.info("split=%s wrote %d tiles", split_name, tile_count)
    return stats


def main(argv: Optional[list[str]] = None) -> int:
    _setup_logging()
    logger = logging.getLogger("adapt_huggingface_andrzejdd_to_npz")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--extract-only",
        action="store_true",
        help="Only extract zips into _external/huggingface_andrzejdd/{train,val}/; skip tile generation.",
    )
    parser.add_argument(
        "--max-images-per-split",
        type=int,
        default=None,
        help="DEBUG: cap images per split (smoke testing).",
    )
    args = parser.parse_args(argv)

    # Verify platform-class invariant — adapter's mapping table assumes the
    # canonical order; if ComponentClassifier.CLASS_NAMES drifts, this fails
    # loudly rather than producing silently-incorrect labels.
    if ComponentClassifier.CLASS_NAMES != PLATFORM_CLASS_NAMES:
        raise RuntimeError(
            f"Adapter's PLATFORM_CLASS_NAMES has drifted from "
            f"ComponentClassifier.CLASS_NAMES. Expected\n  {PLATFORM_CLASS_NAMES}\nGot\n  "
            f"{ComponentClassifier.CLASS_NAMES}"
        )

    train_zip = SOURCE_DIR / "train.zip"
    val_zip = SOURCE_DIR / "val.zip"
    for zp in (train_zip, val_zip):
        if not zp.is_file():
            logger.error(
                "missing source zip: %s — run the curl download from ADR-0007 "
                "integration plan step 3 first.",
                zp,
            )
            return 2

    train_extract = SOURCE_DIR / "train_extracted"
    val_extract = SOURCE_DIR / "val_extracted"
    if not train_extract.is_dir() or not list(train_extract.iterdir()):
        logger.info("extracting %s → %s", train_zip, train_extract)
        n = _extract_zip_to_dir(train_zip, train_extract)
        logger.info("extracted %d entries from train.zip", n)
    if not val_extract.is_dir() or not list(val_extract.iterdir()):
        logger.info("extracting %s → %s", val_zip, val_extract)
        n = _extract_zip_to_dir(val_zip, val_extract)
        logger.info("extracted %d entries from val.zip", n)

    if args.extract_only:
        logger.info("--extract-only requested; skipping tile generation")
        return 0

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    train_stats = _process_split(
        "train",
        train_extract,
        OUTPUT_ROOT / "train",
        max_images=args.max_images_per_split,
    )
    val_stats = _process_split(
        "val",
        val_extract,
        OUTPUT_ROOT / "val",
        max_images=args.max_images_per_split,
    )
    wall_secs = time.perf_counter() - t0

    manifest: dict = {
        "source_corpus": "HuggingFace AndrzejDD/15-class-Substation-Equipment",
        "source_url": SOURCE_URL,
        "license": LICENSE,
        "license_verified_on_host_page_utc": "2026-05-25T00:00:00Z",
        "attribution_verbatim_apache_2_0": ATTRIBUTION_VERBATIM,
        "adopted_per_adr": "ADR-0007",
        "adapter_script": "scripts/adapt_huggingface_andrzejdd_to_npz.py",
        "tile_hw": list(TILE_HW),
        "channel_count": 1,
        "channel_reduction": "ITU-R BT.601 luma (0.2989 R + 0.5870 G + 0.1140 B)",
        "platform_class_names": list(PLATFORM_CLASS_NAMES),
        "source_class_names": list(SOURCE_CLASS_NAMES),
        "source_to_platform_class_mapping": {
            SOURCE_CLASS_NAMES[k]: PLATFORM_CLASS_NAMES[v]
            for k, v in SOURCE_TO_PLATFORM_CLASS.items()
        },
        "platform_class_coverage": {
            "covered_classes": sorted(
                {PLATFORM_CLASS_NAMES[v] for v in SOURCE_TO_PLATFORM_CLASS.values()}
            ),
            "uncovered_classes_zero_training_data": [
                name
                for i, name in enumerate(PLATFORM_CLASS_NAMES)
                if i not in SOURCE_TO_PLATFORM_CLASS.values()
            ],
        },
        "honest_scope_caveats": [
            "Partial taxonomy: 3 of 10 platform classes (bushing, transformer_radiator, conductor) have ZERO source-class coverage. Trained head will be at-or-near-random on those classes.",
            "Heavy class imbalance: disconnect_switch is the destination of 6 of 15 source classes (Open/Closed/Tandem×2/Fuse/Tripolar).",
            "Distribution+substation mixed scope: source corpus includes pole-mounted distribution equipment (Fuse disconnect, Recloser, Muffle) alongside substation-yard equipment. Trained head's accuracy on pure substation-yard scenarios may differ from val metrics.",
            "Channel-count reduction: RGB → single-channel luminance; chromatic information dropped. In_channels=3 head revision flagged for future work per ADR-0007.",
        ],
        "splits": {"train": train_stats, "val": val_stats},
        "wall_clock_secs": wall_secs,
        "adapter_run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    manifest_path = OUTPUT_ROOT / "MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    logger.info("manifest written: %s", manifest_path)

    logger.info(
        "Adapter complete: train=%d tiles, val=%d tiles, wall_clock=%.1fs",
        train_stats["n_tiles_written"],
        val_stats["n_tiles_written"],
        wall_secs,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
