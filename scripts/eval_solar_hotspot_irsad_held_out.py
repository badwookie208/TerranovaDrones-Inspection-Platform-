from __future__ import annotations

"""
Held-out cross-sample evaluation for ``hotspot_unet-0.2.0-candidate`` per
the solar analogue of the methane EMIT V002 + agriculture GWHD train.csv
cross-distribution evaluations (57th + 58th audit-doc follow-ups).

The platform's IRSAD adapter (``scripts/adapt_irsad_to_npz.py``) used a
**stratified subset of 5,001 IRSAD images (4,002 train + 999 val)** out
of IRSAD's 20,000 total — a deliberate ~25% sample seeded at 42 (per
``ml/training/solar/thermal/data/irsad_v1/MANIFEST.json``). The
**remaining ~14,999 IRSAD images are entirely UNUSED in training** and
serve as the cross-sample held-out within IRSAD.

Honest scope (vs the agriculture + methane held-outs)
=====================================================
This is a WEAKER held-out test than the agriculture cross-team test (29
non-overlapping institutions) or the methane cross-instrument test
(satellite vs airborne). IRSAD is a single corpus from a single team
(Raptor Maps / Bommert et al. 2020 ICLR) — different stratified sample
≠ different team. But it IS clean held-out data the model has never
seen, which the cv-ml hard rule formally requires.

A stronger solar held-out would require a non-IRSAD solar hotspot
dataset (different team / different drone fleet / different site).
Such datasets exist (some Raptor Maps competition data; PV-S3 / PVsegm
academic releases) but per ADR-0001 lineage they were not enumerated
into a Stage-1-selection framework analogous to ADR-0005/0008. Cross-
non-IRSAD held-out is a separate workstream.

Methodology
===========
1. Re-run the stratified subset selection from the adapter (same seed
   42, same n_target=5001) to reproduce the training+val subset.
2. Compute the complement (all IRSAD images NOT in that subset).
3. For each held-out image: reproduce the adapter's chip-to-256×256
   conversion (uint8 → degC pseudo-temperature + synthetic mask via
   z-score threshold for positive classes; zero mask for negative).
4. Run the trained hotspot_unet on the chip + compute per-pixel F1
   against the synthetic mask.
5. Aggregate per-class + overall metrics.
"""

import json
import logging
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402
from scripts.adapt_irsad_to_npz import (  # noqa: E402
    IRSAD_BASE,
    META_PATH,
    NEGATIVE_CLASSES,
    POSITIVE_CLASSES,
    SEED,
    TILE_HW,
    _convert_chip,
    _load_metadata,
    _stratified_subset,
)

CHECKPOINT_PATH = (
    REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
    / "hotspot_unet-0.2.0-candidate.pt"
)
OUT_JSON = (
    REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
    / "eval_irsad_held_out.json"
)

# Original adapter's n_target for the subset that was used in training.
# Per the IRSAD MANIFEST.json: n_train=4002 + n_val=999 = 5001 total.
TRAINING_SUBSET_N_TARGET: int = 5001

DECISION_THRESHOLD: float = 0.5


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _identify_held_out(meta: dict) -> dict:
    """Reproduce the adapter's stratified subset selection (seed=42,
    n_target=5001) and return the COMPLEMENT (all IRSAD images not in
    that subset)."""
    # Reproduce training subset (seeded; deterministic).
    trained_subset = _stratified_subset(meta, TRAINING_SUBSET_N_TARGET, SEED)
    trained_ids = set(trained_subset.keys())
    held_out = {k: v for k, v in meta.items() if k not in trained_ids}
    return held_out


def _eval_one_chip(
    image_id: str, entry: dict, model: HotspotUNet, device: torch.device,
) -> dict:
    """Convert IRSAD chip + synthetic mask; run model; compute per-pixel F1."""
    cls = entry["class"]
    chip_path = entry["path"]
    if not chip_path.is_file():
        return {"error": "chip-missing", "class": cls}

    image_arr, mask_gt = _convert_chip(chip_path, cls)
    # image_arr: (256, 256) float32 in pseudo-degC
    # mask_gt: (256, 256) uint8 binary

    # Mean-subtract per model convention (hotspot_unet's predict adapter
    # mean-subtracts before feeding into the U-Net).
    image_centred = image_arr - float(image_arr.mean())
    x = torch.from_numpy(image_centred).unsqueeze(0).unsqueeze(0).to(device)  # (1, 1, 256, 256)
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
    logger = logging.getLogger("eval_solar_hotspot_irsad_held_out")

    if not CHECKPOINT_PATH.is_file():
        logger.error("Checkpoint missing: %s", CHECKPOINT_PATH)
        return 2

    meta = _load_metadata()
    logger.info("loaded IRSAD metadata: %d total images", len(meta))

    held_out = _identify_held_out(meta)
    logger.info("held-out (complement of training subset): %d images", len(held_out))
    held_out_class_counts = Counter(e["class"] for e in held_out.values())
    logger.info("held-out per-class distribution:")
    for cls in sorted(held_out_class_counts):
        logger.info("  %-18s %5d", cls, held_out_class_counts[cls])

    device = torch.device("cpu")
    model = HotspotUNet(in_channels=1, base_channels=32).to(device)
    state = torch.load(CHECKPOINT_PATH, map_location="cpu", weights_only=True)
    if isinstance(state, dict) and "model_state_dict" in state:
        state = state["model_state_dict"]
    model.load_state_dict(state)
    model.eval()
    logger.info("loaded checkpoint %s", CHECKPOINT_PATH)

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
            elapsed = time.perf_counter() - t0
            logger.info("  [%d/%d] processed; skipped=%d; %.0fs elapsed",
                        i, len(items), skipped, elapsed)

    # Aggregate metrics.
    all_pos_tp = 0; all_pos_fp = 0; all_pos_fn = 0; all_pos_tn = 0
    all_neg_pred_pos_pixels = 0; all_neg_total_pixels = 0
    per_class_summary = {}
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
            # For negative-class chips (no plume in GT), measure CNN's false
            # positive rate (CNN should ideally predict 0 plume pixels for
            # No-Anomaly, Shadowing, Soiling, Vegetation, Offline-Module).
            all_neg_pred_pos_pixels += sum(r["pred_positive_pixels"] for r in results)
            all_neg_total_pixels += sum(r["tn"] + r["fp"] for r in results)

    pos_precision = all_pos_tp / max(all_pos_tp + all_pos_fp, 1)
    pos_recall = all_pos_tp / max(all_pos_tp + all_pos_fn, 1)
    pos_f1 = 2 * pos_precision * pos_recall / max(pos_precision + pos_recall, 1e-12)
    neg_class_fp_rate = all_neg_pred_pos_pixels / max(all_neg_total_pixels, 1)

    wall_secs = time.perf_counter() - t0
    summary = {
        "checkpoint": str(CHECKPOINT_PATH.relative_to(REPO_ROOT)),
        "training_corpus": (
            "IRSAD 2020-02-14 stratified subset (5,001 of 20,000 images; "
            "seed=42; per scripts/adapt_irsad_to_npz.py + "
            "ml/training/solar/thermal/data/irsad_v1/MANIFEST.json)"
        ),
        "held_out_corpus": (
            f"IRSAD complement of training subset ({len(held_out)} of 20,000 "
            "images; entirely UNUSED in training)"
        ),
        "held_out_evaluation_type": (
            "cross-sample within-corpus. WEAKER than agriculture cross-team "
            "(29 institutions) or methane cross-instrument (satellite vs "
            "airborne). IRSAD is a single corpus from a single team "
            "(Raptor Maps / Bommert et al.); different stratified sample "
            "≠ different team. But it IS held-out data the model has never "
            "seen per the cv-ml hard rule's formal requirement."
        ),
        "n_held_out_images": len(held_out),
        "n_skipped": skipped,
        "decision_threshold": DECISION_THRESHOLD,
        "pixel_micro_metrics_positive_classes_only": {
            "tp": all_pos_tp, "fp": all_pos_fp, "fn": all_pos_fn, "tn": all_pos_tn,
            "precision": float(pos_precision),
            "recall": float(pos_recall),
            "f1": float(pos_f1),
        },
        "negative_classes_false_positive_rate": {
            "n_pixels_predicted_positive": all_neg_pred_pos_pixels,
            "n_total_pixels_across_negative_chips": all_neg_total_pixels,
            "fp_rate": float(neg_class_fp_rate),
        },
        "per_class": per_class_summary,
        "wall_clock_secs": wall_secs,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("IRSAD held-out (cross-sample) evaluation summary")
    logger.info("=" * 60)
    logger.info("n held-out images: %d (skipped %d)", len(held_out), skipped)
    logger.info("")
    logger.info("PIXEL METRICS — POSITIVE-CLASS CHIPS ONLY")
    logger.info("  pos-class pixel F1: %.4f", pos_f1)
    logger.info("  pos-class precision: %.4f", pos_precision)
    logger.info("  pos-class recall: %.4f", pos_recall)
    logger.info("")
    logger.info("NEGATIVE-CLASS FALSE-POSITIVE RATE (lower is better)")
    logger.info("  Negative chips with CNN-predicted plume pixels: %.4f%%",
                100 * neg_class_fp_rate)
    logger.info("  (Negative classes: %s)", ", ".join(sorted(NEGATIVE_CLASSES)))
    logger.info("")
    logger.info("Per-class F1 (sorted, positive classes first):")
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
