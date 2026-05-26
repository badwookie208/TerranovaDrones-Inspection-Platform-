from __future__ import annotations

"""
IRSAD cross-sample held-out evaluation for the class-aware
``hotspot_unet-0.3.0-candidate`` checkpoint (or 0.3.0a-diagnostic if
training didn't meet promotion thresholds) per ADR-0012 Stage 2
architecture revision + the 64th audit-doc follow-up.

Methodology
===========
Identical to the 0.2.0 cross-sample eval (`eval_solar_hotspot_irsad_held_out.py`,
59th follow-up) — same stratified-subset reproduction (seed=42, n_target=5001),
same held-out complement (~14,999 images), same chip→256×256 conversion via
`_convert_chip`, same DECISION_THRESHOLD=0.5, same F1/FP metric definitions.

The only differences:
  1. Checkpoint pointer → hotspot_unet-0.3.0-candidate.pt (or 0.3.0a-diagnostic.pt fallback)
  2. Model is constructed with `enable_aux_head=True` to match the saved state-dict
  3. Output JSON name → eval_irsad_held_out_v030.json

This makes the 0.3.0 result directly comparable to the 0.2.0 baseline
documented at `ml/training/solar/thermal/checkpoints/eval_irsad_held_out.json`
(pos_class_f1=0.7341; neg_class_fp_rate=0.0407).
"""

import json
import logging
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402
from scripts.adapt_irsad_to_npz import (  # noqa: E402
    NEGATIVE_CLASSES,
    POSITIVE_CLASSES,
    SEED,
    _convert_chip,
    _load_metadata,
    _stratified_subset,
)

CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
CANDIDATE_PATH = CKPT_DIR / "hotspot_unet-0.3.0-candidate.pt"
DIAGNOSTIC_PATH = CKPT_DIR / "hotspot_unet-0.3.0a-diagnostic.pt"
OUT_JSON = CKPT_DIR / "eval_irsad_held_out_v030.json"

TRAINING_SUBSET_N_TARGET: int = 5001
DECISION_THRESHOLD: float = 0.5

BASELINE_F1_POS_CLASS = 0.7341
BASELINE_NEG_FP_RATE = 0.0407


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _identify_held_out(meta: dict) -> dict:
    trained_subset = _stratified_subset(meta, TRAINING_SUBSET_N_TARGET, SEED)
    trained_ids = set(trained_subset.keys())
    return {k: v for k, v in meta.items() if k not in trained_ids}


def _eval_one_chip(image_id: str, entry: dict, model: HotspotUNet, device: torch.device) -> dict:
    cls = entry["class"]
    chip_path = entry["path"]
    if not chip_path.is_file():
        return {"error": "chip-missing", "class": cls}
    image_arr, mask_gt = _convert_chip(chip_path, cls)
    image_centred = image_arr - float(image_arr.mean())
    x = torch.from_numpy(image_centred).unsqueeze(0).unsqueeze(0).to(device)
    with torch.no_grad():
        out = model(x)
    prob = torch.sigmoid(out["mask_logits"]).squeeze(0).squeeze(0).cpu().numpy()
    pred_mask = (prob > DECISION_THRESHOLD).astype(np.uint8)
    tp = int(((pred_mask == 1) & (mask_gt == 1)).sum())
    fp = int(((pred_mask == 1) & (mask_gt == 0)).sum())
    fn = int(((pred_mask == 0) & (mask_gt == 1)).sum())
    tn = int(((pred_mask == 0) & (mask_gt == 0)).sum())
    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)
    return {
        "class": cls,
        "is_positive_class": cls in POSITIVE_CLASSES,
        "gt_positive_pixels": int(mask_gt.sum()),
        "pred_positive_pixels": int(pred_mask.sum()),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("eval_solar_hotspot_irsad_held_out_v030")

    if CANDIDATE_PATH.is_file():
        ckpt_path = CANDIDATE_PATH
        ckpt_label = "0.3.0-candidate (promoted)"
    elif DIAGNOSTIC_PATH.is_file():
        ckpt_path = DIAGNOSTIC_PATH
        ckpt_label = "0.3.0a-diagnostic (NOT promoted; below thresholds)"
    else:
        logger.error("Neither candidate nor diagnostic checkpoint exists")
        return 2

    meta = _load_metadata()
    held_out = _identify_held_out(meta)
    logger.info("loaded %s; held-out: %d images", ckpt_label, len(held_out))

    device = torch.device("cpu")
    state = torch.load(ckpt_path, map_location="cpu", weights_only=True)
    if isinstance(state, dict) and "model_state_dict" in state:
        state = state["model_state_dict"]
    # Auto-detect whether the checkpoint carries an aux_head; this lets the
    # eval point at a future non-aux v0.3.x candidate or even the v0.2.0
    # baseline without a code change (65th-follow-up M3 fix).
    has_aux_head = "aux_head.weight" in state
    model = HotspotUNet(in_channels=1, base_channels=32, enable_aux_head=has_aux_head).to(device)
    model.load_state_dict(state)
    model.eval()

    t0 = time.perf_counter()
    per_class: dict[str, list[dict]] = defaultdict(list)
    skipped = 0
    items = sorted(held_out.items())
    for i, (image_id, entry) in enumerate(items, 1):
        r = _eval_one_chip(image_id, entry, model, device)
        if "error" in r:
            skipped += 1
            continue
        per_class[r["class"]].append(r)
        if i % 500 == 0 or i == len(items):
            logger.info("  [%d/%d] processed; skipped=%d; %.0fs elapsed",
                        i, len(items), skipped, time.perf_counter() - t0)

    all_pos_tp = all_pos_fp = all_pos_fn = all_pos_tn = 0
    all_neg_pred_pos_pixels = all_neg_total_pixels = 0
    per_class_summary: dict[str, dict] = {}
    for cls, results in per_class.items():
        if not results:
            continue
        tp = sum(r["tp"] for r in results)
        fp = sum(r["fp"] for r in results)
        fn = sum(r["fn"] for r in results)
        tn = sum(r["tn"] for r in results)
        precision = tp / max(tp + fp, 1)
        recall = tp / max(tp + fn, 1)
        f1 = 2 * precision * recall / max(precision + recall, 1e-12)
        is_positive = results[0]["is_positive_class"]
        per_class_summary[cls] = {
            "n_chips": len(results),
            "is_positive_class": is_positive,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": float(precision),
            "recall": float(recall),
            "f1": float(f1),
            "mean_pred_positive_pixels": float(np.mean([r["pred_positive_pixels"] for r in results])),
            "mean_gt_positive_pixels": float(np.mean([r["gt_positive_pixels"] for r in results])),
        }
        if is_positive:
            all_pos_tp += tp; all_pos_fp += fp; all_pos_fn += fn; all_pos_tn += tn
        else:
            all_neg_pred_pos_pixels += sum(r["pred_positive_pixels"] for r in results)
            all_neg_total_pixels += sum(r["tn"] + r["fp"] for r in results)

    pos_precision = all_pos_tp / max(all_pos_tp + all_pos_fp, 1)
    pos_recall = all_pos_tp / max(all_pos_tp + all_pos_fn, 1)
    pos_f1 = 2 * pos_precision * pos_recall / max(pos_precision + pos_recall, 1e-12)
    neg_class_fp_rate = all_neg_pred_pos_pixels / max(all_neg_total_pixels, 1)

    f1_delta = pos_f1 - BASELINE_F1_POS_CLASS
    fp_rate_delta = neg_class_fp_rate - BASELINE_NEG_FP_RATE

    summary = {
        "checkpoint": str(ckpt_path.relative_to(REPO_ROOT)),
        "checkpoint_label": ckpt_label,
        "decision_threshold": DECISION_THRESHOLD,
        "n_held_out_images": len(held_out),
        "n_skipped": skipped,
        "baseline_v020_pos_class_f1": BASELINE_F1_POS_CLASS,
        "baseline_v020_neg_class_fp_rate": BASELINE_NEG_FP_RATE,
        "pixel_micro_metrics_positive_classes_only": {
            "tp": all_pos_tp, "fp": all_pos_fp, "fn": all_pos_fn, "tn": all_pos_tn,
            "precision": float(pos_precision),
            "recall": float(pos_recall),
            "f1": float(pos_f1),
            "f1_delta_vs_v020": float(f1_delta),
        },
        "negative_classes_false_positive_rate": {
            "n_pixels_predicted_positive": all_neg_pred_pos_pixels,
            "n_total_pixels_across_negative_chips": all_neg_total_pixels,
            "fp_rate": float(neg_class_fp_rate),
            "fp_rate_delta_vs_v020": float(fp_rate_delta),
            "relative_reduction_vs_v020": float(
                (BASELINE_NEG_FP_RATE - neg_class_fp_rate) / max(BASELINE_NEG_FP_RATE, 1e-12)
            ),
        },
        "per_class": per_class_summary,
        "wall_clock_secs": time.perf_counter() - t0,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("IRSAD held-out (cross-sample) — v0.3.0 vs v0.2.0 baseline")
    logger.info("=" * 60)
    logger.info("checkpoint: %s", ckpt_label)
    logger.info("")
    logger.info("POSITIVE-CLASS PIXEL F1")
    logger.info("  v0.3.0 = %.4f", pos_f1)
    logger.info("  v0.2.0 = %.4f (baseline)", BASELINE_F1_POS_CLASS)
    logger.info("  delta  = %+.4f", f1_delta)
    logger.info("")
    logger.info("NEGATIVE-CLASS FALSE-POSITIVE RATE (lower is better)")
    logger.info("  v0.3.0 = %.4f%%", 100 * neg_class_fp_rate)
    logger.info("  v0.2.0 = %.4f%% (baseline)", 100 * BASELINE_NEG_FP_RATE)
    logger.info("  delta  = %+.4f%%", 100 * fp_rate_delta)
    if BASELINE_NEG_FP_RATE > 0:
        rel = (BASELINE_NEG_FP_RATE - neg_class_fp_rate) / BASELINE_NEG_FP_RATE
        logger.info("  relative reduction: %+.1f%%", 100 * rel)
    logger.info("")
    logger.info("Per-class F1:")
    for cls, s in sorted(per_class_summary.items(),
                         key=lambda kv: (not kv[1]["is_positive_class"], -kv[1]["f1"])):
        kind = "+" if s["is_positive_class"] else "-"
        logger.info("  %s %-18s n=%5d  prec=%.4f  rec=%.4f  f1=%.4f  pred=%.1f gt=%.1f",
                    kind, cls, s["n_chips"], s["precision"], s["recall"], s["f1"],
                    s["mean_pred_positive_pixels"], s["mean_gt_positive_pixels"])
    logger.info("")
    logger.info("written: %s", OUT_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
