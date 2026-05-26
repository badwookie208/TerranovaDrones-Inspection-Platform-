from __future__ import annotations

"""
Cross-team distributional eval for the class-aware
``hotspot_unet-0.3.0-candidate`` (or 0.3.0a-diagnostic) on Mendeley
82vzccxb6y (Pruthviraj et al.) — same methodology as the 63rd-follow-up
v0.2.0 eval (`eval_solar_hotspot_mendeley_pruthviraj.py`).

The critical comparator is the **predicted-plume-fraction**: v0.2.0 fired
on 100% of frames with a median 31% per-frame fraction (~8× the IRSAD
val negative-class FP rate of 4.07%). If the Stage 2 architecture revision
worked, v0.3.0 should:
  - Reduce fraction-frames-with-predictions below 100%
  - Reduce median pred fraction substantially toward IRSAD's ~4%

This is still a qualitative-distributional check (no per-frame GT exists
in the public archive) — the no-fabricated-metrics caveat from the 63rd
follow-up still applies.
"""

import json
import logging
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402

MENDELEY_ROOT = (
    REPO_ROOT / "_external" / "mendeley_pruthviraj_82vzccxb6y"
    / "extracted" / "PV_images_failures"
)
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
CANDIDATE_PATH = CKPT_DIR / "hotspot_unet-0.3.0-candidate.pt"
DIAGNOSTIC_PATH = CKPT_DIR / "hotspot_unet-0.3.0a-diagnostic.pt"
OUT_JSON = CKPT_DIR / "eval_mendeley_pruthviraj_v030.json"
V020_BASELINE_JSON = CKPT_DIR / "eval_mendeley_pruthviraj.json"

TILE_HW: tuple[int, int] = (256, 256)
DECISION_THRESHOLD: float = 0.5


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _date_from_path(jpg_path: Path) -> str:
    for part in jpg_path.parts:
        m = re.match(r"(\d{4})_([A-Z][a-z]+)_(\d{1,2})", part)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3).zfill(2)}"
    return "unknown"


def _convert_mendeley_frame(jpg_path: Path) -> np.ndarray:
    img = Image.open(jpg_path).convert("L")
    img_arr = np.asarray(img, dtype=np.uint8)
    h, w = img_arr.shape
    if w >= TILE_HW[1] and h >= TILE_HW[0]:
        y0 = (h - TILE_HW[0]) // 2
        x0 = (w - TILE_HW[1]) // 2
        crop = img_arr[y0:y0 + TILE_HW[0], x0:x0 + TILE_HW[1]]
    else:
        crop = np.asarray(
            img.resize((TILE_HW[1], TILE_HW[0]), Image.BILINEAR),
            dtype=np.uint8,
        )
    return 10.0 + (crop.astype(np.float32) / 255.0) * 40.0


def _eval_one_frame(img_path: Path, model: HotspotUNet, device: torch.device) -> dict:
    try:
        image_arr = _convert_mendeley_frame(img_path)
    except Exception as e:
        return {"error": f"image-load-failed: {e}"}
    image_centred = image_arr - float(image_arr.mean())
    x = torch.from_numpy(image_centred).unsqueeze(0).unsqueeze(0).to(device)
    with torch.no_grad():
        out = model(x)
    prob_main = torch.sigmoid(out["mask_logits"]).squeeze(0).squeeze(0).cpu().numpy()
    pred_mask = (prob_main > DECISION_THRESHOLD).astype(np.uint8)
    record = {
        "image_path_rel": str(img_path.relative_to(MENDELEY_ROOT)),
        "date": _date_from_path(img_path),
        "input_mean_pseudo_degC": float(image_arr.mean()),
        "input_std_pseudo_degC": float(image_arr.std()),
        "pred_positive_pixels": int(pred_mask.sum()),
        "pred_positive_fraction": float(pred_mask.mean()),
        "pred_max_prob": float(prob_main.max()),
        "pred_mean_prob": float(prob_main.mean()),
    }
    # Aux-head diagnostics ONLY when the model carries an aux head (65th-
    # follow-up M3 fix — eval supports both aux and non-aux checkpoints).
    if "aux_logits" in out:
        prob_aux = torch.sigmoid(out["aux_logits"]).squeeze(0).squeeze(0).cpu().numpy()
        pred_aux_mask = (prob_aux > DECISION_THRESHOLD).astype(np.uint8)
        record.update({
            "aux_positive_pixels": int(pred_aux_mask.sum()),
            "aux_positive_fraction": float(pred_aux_mask.mean()),
            "aux_max_prob": float(prob_aux.max()),
        })
    return record


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("eval_solar_hotspot_mendeley_pruthviraj_v030")

    if CANDIDATE_PATH.is_file():
        ckpt_path = CANDIDATE_PATH
        ckpt_label = "0.3.0-candidate (promoted)"
    elif DIAGNOSTIC_PATH.is_file():
        ckpt_path = DIAGNOSTIC_PATH
        ckpt_label = "0.3.0a-diagnostic (NOT promoted)"
    else:
        logger.error("Neither candidate nor diagnostic checkpoint exists")
        return 2

    if not MENDELEY_ROOT.is_dir():
        logger.error("Mendeley extracted dir missing: %s", MENDELEY_ROOT)
        return 2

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
    logger.info("loaded %s", ckpt_label)

    jpgs = sorted(MENDELEY_ROOT.rglob("*.jpg"))
    logger.info("found %d thermal aerial JPGs", len(jpgs))
    if not jpgs:
        return 1

    t0 = time.perf_counter()
    per_frame: list[dict] = []
    errored = 0
    for i, jpg in enumerate(jpgs, 1):
        r = _eval_one_frame(jpg, model, device)
        if "error" in r:
            errored += 1
            continue
        per_frame.append(r)
        if i % 50 == 0 or i == len(jpgs):
            logger.info("  [%d/%d] processed; errored=%d; %.0fs elapsed",
                        i, len(jpgs), errored, time.perf_counter() - t0)

    pred_areas = [r["pred_positive_pixels"] for r in per_frame]
    pred_fracs = [r["pred_positive_fraction"] for r in per_frame]
    aux_areas = [r["aux_positive_pixels"] for r in per_frame if "aux_positive_pixels" in r]
    aux_fracs = [r["aux_positive_fraction"] for r in per_frame if "aux_positive_fraction" in r]

    by_date: dict[str, list[dict]] = defaultdict(list)
    for r in per_frame:
        by_date[r["date"]].append(r)
    date_summary = {}
    for d, frames in sorted(by_date.items()):
        if not frames:
            continue
        areas = [f["pred_positive_pixels"] for f in frames]
        date_summary[d] = {
            "n_frames": len(frames),
            "median_pred_positive_pixels": float(np.median(areas)),
            "mean_pred_positive_pixels": float(np.mean(areas)),
            "max_pred_positive_pixels": int(max(areas)),
            "median_pred_fraction": float(np.median([f["pred_positive_fraction"] for f in frames])),
            "median_aux_fraction": (
                float(np.median([f["aux_positive_fraction"] for f in frames if "aux_positive_fraction" in f]))
                if any("aux_positive_fraction" in f for f in frames) else None
            ),
            "median_input_mean": float(np.median([f["input_mean_pseudo_degC"] for f in frames])),
        }

    v020_baseline = None
    if V020_BASELINE_JSON.is_file():
        v020_data = json.loads(V020_BASELINE_JSON.read_text(encoding="utf-8"))
        v020_baseline = {
            "pred_positive_pixels_median": v020_data["global_stats"]["pred_positive_pixels_median"],
            "pred_positive_fraction_median": v020_data["global_stats"]["pred_positive_fraction_median"],
            "fraction_frames_with_predictions": v020_data["global_stats"]["fraction_frames_with_predictions"],
        }

    summary = {
        "checkpoint": str(ckpt_path.relative_to(REPO_ROOT)),
        "checkpoint_label": ckpt_label,
        "held_out_corpus": "Mendeley Data 82vzccxb6y (Pruthviraj et al.; CC-BY 4.0)",
        "evaluation_type": (
            "cross-team distributional consistency check. v0.3.0 (class-aware aux_head) "
            "vs v0.2.0 baseline (63rd audit-doc follow-up). NO supervised metrics — "
            "no per-frame GT in the public archive."
        ),
        "n_frames_evaluated": len(per_frame),
        "n_frames_errored": errored,
        "decision_threshold": DECISION_THRESHOLD,
        "global_stats_main_head": {
            "pred_positive_pixels_median": float(np.median(pred_areas)),
            "pred_positive_pixels_mean": float(np.mean(pred_areas)),
            "pred_positive_pixels_max": int(max(pred_areas)),
            "pred_positive_pixels_p90": float(np.percentile(pred_areas, 90)),
            "pred_positive_pixels_p99": float(np.percentile(pred_areas, 99)),
            "pred_positive_fraction_median": float(np.median(pred_fracs)),
            "pred_positive_fraction_mean": float(np.mean(pred_fracs)),
            "n_frames_with_zero_predictions": int(np.sum(np.array(pred_areas) == 0)),
            "n_frames_with_predictions": int(np.sum(np.array(pred_areas) > 0)),
            "fraction_frames_with_predictions": float(np.mean(np.array(pred_areas) > 0)),
        },
        "global_stats_aux_head_diagnostic": {
            "aux_head_present": bool(aux_areas),
            "aux_positive_pixels_median": float(np.median(aux_areas)) if aux_areas else None,
            "aux_positive_pixels_mean": float(np.mean(aux_areas)) if aux_areas else None,
            "aux_positive_fraction_median": float(np.median(aux_fracs)) if aux_fracs else None,
            "aux_positive_fraction_mean": float(np.mean(aux_fracs)) if aux_fracs else None,
            "interpretation": (
                "The aux_head is supervised on negative-class chip masks. "
                "If the architecture revision is working, the aux_head should "
                "fire MORE on cross-team frames the model considers 'heterogeneous "
                "but not defects' — and the main mask_head should fire LESS than "
                "the v0.2.0 baseline."
            ),
        },
        "v020_baseline_comparison": v020_baseline,
        "per_date_summary": date_summary,
        "per_frame_predictions": per_frame,
        "wall_clock_secs": time.perf_counter() - t0,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("Mendeley cross-team — v0.3.0 vs v0.2.0 baseline")
    logger.info("=" * 60)
    logger.info("checkpoint: %s", ckpt_label)
    logger.info("")
    logger.info("MAIN-HEAD (defect) PREDICTIONS:")
    logger.info("  median pred fraction: %.4f", summary["global_stats_main_head"]["pred_positive_fraction_median"])
    logger.info("  fraction of frames with predictions: %.4f",
                summary["global_stats_main_head"]["fraction_frames_with_predictions"])
    if v020_baseline:
        logger.info("")
        logger.info("v0.2.0 BASELINE (63rd follow-up):")
        logger.info("  median pred fraction: %.4f", v020_baseline["pred_positive_fraction_median"])
        logger.info("  fraction of frames with predictions: %.4f", v020_baseline["fraction_frames_with_predictions"])
        delta_frac = (
            summary["global_stats_main_head"]["pred_positive_fraction_median"]
            - v020_baseline["pred_positive_fraction_median"]
        )
        logger.info("  delta median pred fraction: %+.4f", delta_frac)
    logger.info("")
    aux_median = summary["global_stats_aux_head_diagnostic"]["aux_positive_fraction_median"]
    if aux_median is not None:
        logger.info("AUX-HEAD (heterogeneity) DIAGNOSTIC:")
        logger.info("  median aux fraction: %.4f", aux_median)
    else:
        logger.info("AUX-HEAD: not present in this checkpoint")
    logger.info("")
    logger.info("written: %s", OUT_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
