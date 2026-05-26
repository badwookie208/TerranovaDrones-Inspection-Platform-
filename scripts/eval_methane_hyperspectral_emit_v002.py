from __future__ import annotations

"""
Held-out cross-instrument evaluation per ADR-0011 §Integration Plan Step 8.

Evaluates the AVIRIS-NG-trained ``hyperspectral_plume_detector-0.2.0-candidate``
checkpoint on NASA EMIT L2B Estimated Methane Plume Complexes V002 (DOI
10.5067/EMIT/EMITL2BCH4PLM.002). This is a deliberate out-of-distribution
test: same modality (hyperspectral methane retrieval, ppm·m column density)
but different instrument (satellite ISS vs airborne), different retrieval
algorithm, and different geographic scope (global vs California-only).

Expected outcome: F1 substantially LOWER than the 0.99 in-distribution
AVIRIS-NG val. This is the desired property of a held-out test — if the
CNN scored 0.99 on EMIT too, the AVIRIS-NG val score would be suspect.

Ground truth derivation
=======================
EMIT V002 ships per-plume-complex GeoTIFFs where:
  - nodata pixels (= -9999.0) mark non-plume areas
  - non-nodata pixels carry the matched-filter-retrieved ppm·m
    concentration within EMIT's identified plume polygon

We use the nodata mask as ground-truth: ``plume_pixel = (value != -9999)``.
This is exactly the convention the EMIT product is built around (each
granule = one plume complex; the retrieval has already isolated the
plume).

Honest scope: this is a recall-only test on confirmed plumes. EMIT V002
does not ship "background-only" scenes alongside the plume complexes,
so there's no true-negative pool. We compute F1 per-tile (with both
plume + background pixels in each tile) but the global F1 is dominated
by per-tile balance. Per-tile recall (does the CNN find the plume?)
is the most defensible metric.
"""

import json
import logging
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
import rasterio
import torch
import torch.nn.functional as F

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.oil_gas.methane.models.hyperspectral_plume_detector_neural import (  # noqa: E402
    HyperspectralPlumeDetectorCNN,
)

EMIT_DIR = REPO_ROOT / "_external" / "emit_v002_plume_complexes"
CHECKPOINT_PATH = (
    REPO_ROOT / "ml" / "training" / "oil_gas" / "methane" / "checkpoints"
    / "hyperspectral_plume_detector-0.2.0-candidate.pt"
)
OUT_JSON = (
    REPO_ROOT / "ml" / "training" / "oil_gas" / "methane" / "checkpoints"
    / "eval_emit_v002_held_out.json"
)

# Decision threshold for CNN per-pixel sigmoid output.
DECISION_THRESHOLD: float = 0.5

# EMIT nodata sentinel.
EMIT_NODATA: float = -9999.0


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _load_model() -> HyperspectralPlumeDetectorCNN:
    model = HyperspectralPlumeDetectorCNN()
    state = torch.load(CHECKPOINT_PATH, map_location="cpu", weights_only=True)
    if isinstance(state, dict) and "model_state_dict" in state:
        state = state["model_state_dict"]
    model.load_state_dict(state)
    model.eval()
    return model


def _eval_one_plume(
    tif_path: Path, model: HyperspectralPlumeDetectorCNN
) -> Optional[dict]:
    """Run CNN on a single EMIT plume TIFF; return per-tile metrics."""
    with rasterio.open(tif_path) as src:
        arr = src.read(1).astype(np.float32)

    # Ground truth: pixels with non-nodata values are EMIT-identified plume.
    gt_mask = (arr != EMIT_NODATA).astype(np.uint8)
    # Replace nodata with 0 for the CNN input (the CNN was trained on
    # ppm·m values where non-plume pixels are near-zero or low; -9999
    # would dominate the input signal and produce garbage output).
    input_arr = np.where(arr == EMIT_NODATA, 0.0, arr).astype(np.float32)

    if gt_mask.sum() == 0:
        # No plume pixels (shouldn't happen for EMIT V002 plume complexes,
        # but defensively skip).
        return None

    x = torch.from_numpy(input_arr).unsqueeze(0).unsqueeze(0)
    with torch.no_grad():
        prob = torch.sigmoid(model(x)).squeeze(0).squeeze(0).numpy()

    pred_mask = (prob > DECISION_THRESHOLD).astype(np.uint8)

    tp = int(((pred_mask == 1) & (gt_mask == 1)).sum())
    fp = int(((pred_mask == 1) & (gt_mask == 0)).sum())
    fn = int(((pred_mask == 0) & (gt_mask == 1)).sum())
    tn = int(((pred_mask == 0) & (gt_mask == 0)).sum())

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-12)
    iou = tp / max(tp + fp + fn, 1)

    return {
        "tif_name": tif_path.name,
        "shape": list(arr.shape),
        "gt_plume_pixels": int(gt_mask.sum()),
        "gt_plume_fraction": float(gt_mask.mean()),
        "pred_plume_pixels": int(pred_mask.sum()),
        "pred_plume_fraction": float(pred_mask.mean()),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "iou": float(iou),
        "plume_detected_at_all": int(pred_mask.sum() > 0),
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("eval_methane_hyperspectral_emit_v002")

    if not CHECKPOINT_PATH.is_file():
        logger.error("Checkpoint not found: %s", CHECKPOINT_PATH)
        return 2

    tifs = sorted(EMIT_DIR.glob("*.tif"))
    logger.info("found %d EMIT TIFFs at %s", len(tifs), EMIT_DIR)
    if not tifs:
        logger.error("no EMIT TIFFs to evaluate")
        return 2

    model = _load_model()
    logger.info("loaded checkpoint %s", CHECKPOINT_PATH)

    t0 = time.perf_counter()
    per_plume_results = []
    for tif in tifs:
        r = _eval_one_plume(tif, model)
        if r is not None:
            per_plume_results.append(r)
            logger.info(
                "plume=%s shape=%s gt_pix=%d pred_pix=%d f1=%.4f recall=%.4f iou=%.4f",
                r["tif_name"][-30:], r["shape"], r["gt_plume_pixels"],
                r["pred_plume_pixels"], r["f1"], r["recall"], r["iou"],
            )

    if not per_plume_results:
        logger.error("no per-plume results produced")
        return 1

    # Aggregate metrics.
    total_tp = sum(r["tp"] for r in per_plume_results)
    total_fp = sum(r["fp"] for r in per_plume_results)
    total_fn = sum(r["fn"] for r in per_plume_results)
    total_tn = sum(r["tn"] for r in per_plume_results)
    micro_precision = total_tp / max(total_tp + total_fp, 1)
    micro_recall = total_tp / max(total_tp + total_fn, 1)
    micro_f1 = (
        2 * micro_precision * micro_recall
        / max(micro_precision + micro_recall, 1e-12)
    )
    micro_iou = total_tp / max(total_tp + total_fp + total_fn, 1)

    macro_f1 = float(np.mean([r["f1"] for r in per_plume_results]))
    macro_recall = float(np.mean([r["recall"] for r in per_plume_results]))
    macro_precision = float(np.mean([r["precision"] for r in per_plume_results]))
    macro_iou = float(np.mean([r["iou"] for r in per_plume_results]))

    detected_at_all = sum(r["plume_detected_at_all"] for r in per_plume_results)
    n_plumes = len(per_plume_results)

    wall_secs = time.perf_counter() - t0
    summary = {
        "n_emit_plumes_evaluated": n_plumes,
        "checkpoint": str(CHECKPOINT_PATH.relative_to(REPO_ROOT)),
        "training_corpus": "AVIRIS-NG California 2016-2017 (DOI 10.3334/ORNLDAAC/1727)",
        "held_out_corpus": "NASA EMIT L2B V002 (DOI 10.5067/EMIT/EMITL2BCH4PLM.002)",
        "cross_instrument_evaluation": (
            "airborne AVIRIS-NG (train) → satellite EMIT ISS (eval). "
            "Different sensor + different retrieval algorithm + different "
            "geographic scope (California → global)."
        ),
        "decision_threshold": DECISION_THRESHOLD,
        "micro_f1_pooled_pixels": float(micro_f1),
        "micro_precision_pooled_pixels": float(micro_precision),
        "micro_recall_pooled_pixels": float(micro_recall),
        "micro_iou_pooled_pixels": float(micro_iou),
        "macro_f1_per_plume_avg": macro_f1,
        "macro_precision_per_plume_avg": macro_precision,
        "macro_recall_per_plume_avg": macro_recall,
        "macro_iou_per_plume_avg": macro_iou,
        "plume_detection_rate": detected_at_all / n_plumes,
        "n_plumes_detected_at_all": detected_at_all,
        "wall_clock_secs": wall_secs,
        "per_plume_results": per_plume_results,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("Cross-instrument held-out evaluation summary")
    logger.info("=" * 60)
    logger.info("n_plumes evaluated: %d", n_plumes)
    logger.info("plumes detected (≥1 pixel): %d/%d (%.1f%%)",
                detected_at_all, n_plumes, 100 * detected_at_all / n_plumes)
    logger.info("micro F1 (pooled pixels): %.4f", micro_f1)
    logger.info("micro precision: %.4f recall: %.4f IoU: %.4f",
                micro_precision, micro_recall, micro_iou)
    logger.info("macro F1 (per-plume avg): %.4f", macro_f1)
    logger.info("macro precision: %.4f recall: %.4f IoU: %.4f",
                macro_precision, macro_recall, macro_iou)
    logger.info("written: %s", OUT_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
