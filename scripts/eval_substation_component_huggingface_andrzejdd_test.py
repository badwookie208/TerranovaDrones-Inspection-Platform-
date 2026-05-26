from __future__ import annotations

"""
Held-out cross-split evaluation for ``component_classifier-0.2.0-candidate``
per the substation analogue of the methane + agriculture + solar
held-outs (57th + 58th + 59th audit-doc follow-ups).

The platform's substation adoption workstream used HuggingFace
``AndrzejDD/15-class-Substation-Equipment`` train.zip + val.zip per
ADR-0011 §Integration Plan (per the 48th audit-doc follow-up). The
**test.zip (1.8 GB / 1,452 images / unique held-out)** was deliberately
SKIPPED — operator declared it out-of-scope for the Stage 1 adoption
since the val.zip already gave a same-dataset in-distribution
validation surface.

test.zip is the natural cross-split held-out: same dataset family
(HuggingFace AndrzejDD), same Apache-2.0 license, same annotation
conventions — but a split the model has NEVER seen.

Honest scope (vs the agriculture + methane + solar held-outs)
=============================================================
- WEAKER than agriculture's cross-team held-out (29 non-overlapping
  institutions; spans 4 continents).
- WEAKER than methane's cross-instrument held-out (satellite vs
  airborne; entirely different retrieval algorithm).
- Same strength as solar's cross-sample IRSAD held-out (single corpus,
  single team, different deterministic sample).

This is the same "different split of same single-corpus" pattern as
solar IRSAD. Same author posted train+val+test all from the same data-
collection effort. Cross-team / cross-source held-out for substation
remains out-of-scope (would require Roboflow university-bswxt corpus
adoption per ADR-0007 §Alternative A — operator IT lead procedural
step not yet completed).

Methodology
===========
1. Extract test.zip (1.8 GB → ~1.5 GB extracted).
2. For each (image, label.txt) pair: parse YOLO bboxes, crop each
   bbox out, convert RGB→luminance, resize to 64×64.
3. Map source class_id (0..14) → platform class_id (0..9) via the
   adapter's SOURCE_TO_PLATFORM_CLASS table.
4. Run ComponentClassifier inference; compute val_top1 +
   balanced_accuracy (covered classes) + per-class recall/precision +
   confusion matrix.
"""

import json
import logging
import sys
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.substation.models.component_classifier import (  # noqa: E402
    ComponentClassifier,
)
from scripts.adapt_huggingface_andrzejdd_to_npz import (  # noqa: E402
    PLATFORM_CLASS_NAMES,
    SOURCE_CLASS_NAMES,
    SOURCE_TO_PLATFORM_CLASS,
    TILE_HW,
    _rgb_to_luminance,
    _resize_to_tile,
    _yolo_bbox_to_pixel,
)

CHECKPOINT_PATH = (
    REPO_ROOT / "ml" / "training" / "substation"
    / "checkpoints" / "component"
    / "component_classifier-0.2.0-candidate.pt"
)
SOURCE_DIR = REPO_ROOT / "_external" / "huggingface_andrzejdd"
TEST_ZIP = SOURCE_DIR / "test.zip"
TEST_EXTRACT = SOURCE_DIR / "test_extracted"
OUT_JSON = (
    REPO_ROOT / "ml" / "training" / "substation"
    / "checkpoints" / "component" / "eval_huggingface_andrzejdd_test.json"
)

# Covered class indices from training (per the adoption workstream's
# trainer's COVERED_PLATFORM_CLASS_INDICES).
COVERED_PLATFORM_CLASS_INDICES: tuple[int, ...] = (1, 2, 3, 5, 6, 8)


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _ensure_extracted() -> Path:
    """Extract test.zip if not already done."""
    if TEST_EXTRACT.is_dir() and list(TEST_EXTRACT.iterdir()):
        return TEST_EXTRACT
    TEST_EXTRACT.mkdir(parents=True, exist_ok=True)
    logging.info("extracting %s → %s", TEST_ZIP, TEST_EXTRACT)
    with zipfile.ZipFile(TEST_ZIP, "r") as zf:
        zf.extractall(TEST_EXTRACT)
    return TEST_EXTRACT


def _find_image_label_pairs(root: Path) -> list[tuple[Path, Path]]:
    """Find (image, label.txt) pairs; case-insensitive dedup per the
    adapter's NTFS-safety pattern."""
    seen: set[Path] = set()
    images: list[Path] = []
    for ext in ("*.jpg", "*.jpeg", "*.png", "*.JPG", "*.JPEG", "*.PNG"):
        for p in root.rglob(ext):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                images.append(p)
    label_index = {p.stem: p for p in root.rglob("*.txt")}
    return sorted([(img, label_index[img.stem]) for img in images
                   if img.stem in label_index])


def _process_one(
    img_path: Path, label_path: Path, model: ComponentClassifier,
    device: torch.device,
) -> list[dict]:
    """Crop each YOLO bbox from the image and classify."""
    try:
        img = Image.open(img_path).convert("RGB")
    except Exception:
        return []
    img_arr = np.asarray(img, dtype=np.uint8)
    img_h, img_w = img_arr.shape[:2]

    try:
        lines = [ln.strip() for ln in label_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except Exception:
        return []

    results: list[dict] = []
    for ln in lines:
        parts = ln.split()
        if len(parts) < 5:
            continue
        try:
            src_cid = int(parts[0])
            xc, yc, w, h = map(float, parts[1:5])
        except ValueError:
            continue
        if src_cid < 0 or src_cid >= len(SOURCE_CLASS_NAMES):
            continue
        x0, y0, x1, y1 = _yolo_bbox_to_pixel(img_w, img_h, xc, yc, w, h)
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        crop_rgb = img_arr[y0:y1, x0:x1]
        crop_lum = _rgb_to_luminance(crop_rgb)
        crop_tile = _resize_to_tile(crop_lum)
        platform_cid = SOURCE_TO_PLATFORM_CLASS[src_cid]
        # Match the dataset loader's mean-subtraction convention.
        image = crop_tile - float(crop_tile.mean())
        x = torch.from_numpy(image.astype(np.float32)).unsqueeze(0).unsqueeze(0).to(device)
        with torch.no_grad():
            out = model(x)
        pred_cid = int(out["class_logits"].argmax(dim=1).item())
        results.append({
            "src_class_id": src_cid,
            "gt_platform_class_id": platform_cid,
            "pred_platform_class_id": pred_cid,
        })
    return results


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("eval_substation_component_test")

    if not CHECKPOINT_PATH.is_file():
        logger.error("Checkpoint missing: %s", CHECKPOINT_PATH)
        return 2
    if not TEST_ZIP.is_file():
        logger.error("test.zip missing: %s", TEST_ZIP)
        return 2

    extract_root = _ensure_extracted()
    pairs = _find_image_label_pairs(extract_root)
    logger.info("test split: %d (image, label) pairs found", len(pairs))
    if not pairs:
        return 1

    device = torch.device("cpu")
    model = ComponentClassifier(in_channels=1).to(device)
    state = torch.load(CHECKPOINT_PATH, map_location="cpu", weights_only=True)
    if isinstance(state, dict) and "model_state_dict" in state:
        state = state["model_state_dict"]
    model.load_state_dict(state)
    model.eval()
    logger.info("loaded checkpoint %s", CHECKPOINT_PATH)

    t0 = time.perf_counter()
    n_classes = len(PLATFORM_CLASS_NAMES)
    confusion = np.zeros((n_classes, n_classes), dtype=np.int64)
    total_bboxes = 0
    skipped = 0

    for i, (img_p, lbl_p) in enumerate(pairs, 1):
        results = _process_one(img_p, lbl_p, model, device)
        if not results:
            skipped += 1
            continue
        for r in results:
            confusion[r["gt_platform_class_id"], r["pred_platform_class_id"]] += 1
            total_bboxes += 1
        if i % 100 == 0 or i == len(pairs):
            elapsed = time.perf_counter() - t0
            logger.info("  [%d/%d] images; %d bboxes processed; %.0fs elapsed",
                        i, len(pairs), total_bboxes, elapsed)

    # Compute metrics.
    n_correct = int(np.diag(confusion).sum())
    top1 = n_correct / max(total_bboxes, 1)

    per_class_recall = []
    per_class_precision = []
    per_class_support = []
    for c in range(n_classes):
        row_sum = int(confusion[c, :].sum())
        col_sum = int(confusion[:, c].sum())
        recall = float(confusion[c, c]) / row_sum if row_sum > 0 else float("nan")
        precision = float(confusion[c, c]) / col_sum if col_sum > 0 else float("nan")
        per_class_recall.append(recall)
        per_class_precision.append(precision)
        per_class_support.append(row_sum)

    reachable_classes = int(np.sum(confusion.sum(axis=0) > 0))
    covered_recalls = [
        per_class_recall[i] for i in COVERED_PLATFORM_CLASS_INDICES
        if not np.isnan(per_class_recall[i])
    ]
    balanced_acc_covered = float(np.mean(covered_recalls)) if covered_recalls else 0.0

    summary = {
        "checkpoint": str(CHECKPOINT_PATH.relative_to(REPO_ROOT)),
        "training_corpus": (
            "HuggingFace AndrzejDD/15-class-Substation-Equipment "
            "train.zip + val.zip (per the 48th audit-doc follow-up; "
            "Apache-2.0)"
        ),
        "held_out_corpus": (
            "HuggingFace AndrzejDD/15-class-Substation-Equipment "
            "test.zip (1,452 images / 1.8 GB; deliberately SKIPPED in "
            "the Stage 1 adoption workstream; same dataset family + "
            "same Apache-2.0 license)"
        ),
        "held_out_evaluation_type": (
            "cross-split within-corpus. WEAKER than agriculture's "
            "cross-team (29 institutions) or methane's cross-instrument "
            "(satellite vs airborne); same strength as solar's "
            "cross-sample IRSAD held-out (single corpus, single team, "
            "different deterministic sample)."
        ),
        "n_images_evaluated": len(pairs) - skipped,
        "n_images_skipped": skipped,
        "n_bboxes_evaluated": total_bboxes,
        "in_distribution_baseline_val_top1": 0.9768,
        "in_distribution_baseline_balanced_acc_covered": 0.9597,
        "held_out_val_top1": top1,
        "held_out_balanced_acc_covered": balanced_acc_covered,
        "reachable_classes": reachable_classes,
        "platform_class_names": list(PLATFORM_CLASS_NAMES),
        "covered_platform_class_indices": list(COVERED_PLATFORM_CLASS_INDICES),
        "per_class_recall": per_class_recall,
        "per_class_precision": per_class_precision,
        "per_class_support": per_class_support,
        "confusion_matrix": confusion.tolist(),
        "wall_clock_secs": time.perf_counter() - t0,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("HuggingFace AndrzejDD test.zip held-out evaluation")
    logger.info("=" * 60)
    logger.info("n images: %d (skipped %d)", len(pairs) - skipped, skipped)
    logger.info("n bboxes: %d", total_bboxes)
    logger.info("")
    logger.info("HELD-OUT  val_top1: %.4f", top1)
    logger.info("HELD-OUT  balanced_acc (6 covered classes): %.4f", balanced_acc_covered)
    logger.info("")
    logger.info("IN-DISTRIBUTION baselines (from 48th follow-up):")
    logger.info("  val_top1: 0.9768")
    logger.info("  balanced_acc covered: 0.9597")
    logger.info("")
    logger.info("Per-platform-class recall + precision + support:")
    for c, name in enumerate(PLATFORM_CLASS_NAMES):
        is_covered = "*" if c in COVERED_PLATFORM_CLASS_INDICES else " "
        r = per_class_recall[c]; p = per_class_precision[c]; s = per_class_support[c]
        rs = f"{r:.4f}" if not np.isnan(r) else "  nan  "
        ps = f"{p:.4f}" if not np.isnan(p) else "  nan  "
        logger.info("  %s %-22s  rec=%s  prec=%s  support=%6d", is_covered, name, rs, ps, s)
    logger.info("")
    logger.info("written: %s", OUT_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
