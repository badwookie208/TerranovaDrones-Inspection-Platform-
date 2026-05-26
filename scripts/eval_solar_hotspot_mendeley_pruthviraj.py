from __future__ import annotations

"""
Cross-team distributional held-out for ``hotspot_unet-0.2.0-candidate``
against Mendeley 82vzccxb6y (Pruthviraj et al., Tshwane / Indian solar
field; CC-BY 4.0; 277 LWIR aerial frames).

Per ADR-0012 §First-adoption analysis + the 62nd audit-doc follow-up.

**Honest scope** (carries forward as the 63rd audit-doc follow-up's
load-bearing caveat): this Mendeley archive ships **chronological
thermal aerial frames + per-date hourly irradiance CSVs but NO per-frame
defect-location annotations**. The per-image failure descriptions exist
in the Pruthviraj et al. paper, not in the public data archive. Per the
platform's no-fabricated-metrics discipline, **this eval CANNOT produce
supervised F1 / precision / recall** like the methane EMIT V002 (57th
follow-up) / agriculture GWHD (58th follow-up) / solar IRSAD (59th
follow-up) / substation test.zip (60th follow-up) cross-distribution
held-outs.

What this eval CAN produce honestly:

1. **Cross-team distributional consistency check** — does the trained
   head NOT degenerate on a different camera (Zenmuse XT) + drone (DJI
   Matrice 100) + site (Indian utility-scale field)? The model card's
   59th-follow-up class-semantic limitation is the open question; this
   eval tests whether the limitation manifests the same way under cross-
   team imagery.
2. **Per-frame predicted-plume-area distribution** vs the in-distribution
   IRSAD val distribution. Substantially different distributions
   indicate the model is producing systematically-different predictions
   on cross-team data.
3. **Per-date trend** — does the predicted-plume-area increase over
   time as the paper title suggests failures develop?

Output: a JSON summary + a per-frame predictions table for operator
spot-check. NO supervised metrics.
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
CHECKPOINT_PATH = (
    REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
    / "hotspot_unet-0.2.0-candidate.pt"
)
OUT_JSON = (
    REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
    / "eval_mendeley_pruthviraj.json"
)

# Tile size matches HotspotUNet input contract (256×256; per
# scripts/adapt_irsad_to_npz.py TILE_HW).
TILE_HW: tuple[int, int] = (256, 256)
DECISION_THRESHOLD: float = 0.5


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _date_from_path(jpg_path: Path) -> str:
    """Extract the YYYY_Month_DD from the path; returns 'unknown' if missing."""
    for part in jpg_path.parts:
        m = re.match(r"(\d{4})_([A-Z][a-z]+)_(\d{1,2})", part)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3).zfill(2)}"
    return "unknown"


def _convert_mendeley_frame(jpg_path: Path) -> np.ndarray:
    """Convert a Mendeley 336×256 RGB-saved-as-greyscale thermal JPG to a
    256×256 float32 pseudo-°C input matching what the IRSAD adapter
    produces (per scripts/adapt_irsad_to_npz.py:209)."""
    img = Image.open(jpg_path).convert("L")  # collapse R==G==B to single channel
    # Center-crop 256×256 from the 256×336 native (or resize if needed).
    img_arr = np.asarray(img, dtype=np.uint8)
    h, w = img_arr.shape
    if w >= TILE_HW[1] and h >= TILE_HW[0]:
        y0 = (h - TILE_HW[0]) // 2
        x0 = (w - TILE_HW[1]) // 2
        crop = img_arr[y0:y0 + TILE_HW[0], x0:x0 + TILE_HW[1]]
    else:
        # Resize fallback (shouldn't fire for 256×336 native).
        crop = np.asarray(
            img.resize((TILE_HW[1], TILE_HW[0]), Image.BILINEAR),
            dtype=np.uint8,
        )
    # Match the IRSAD adapter's uint8 → [10°C, 50°C] pseudo-radiometric
    # remap so the model sees inputs in its trained intensity range.
    out = 10.0 + (crop.astype(np.float32) / 255.0) * 40.0
    return out


def _eval_one_frame(
    img_path: Path, model: HotspotUNet, device: torch.device,
) -> dict:
    try:
        image_arr = _convert_mendeley_frame(img_path)
    except Exception as e:
        return {"error": f"image-load-failed: {e}"}
    # Mean-subtract per HotspotUNet's predict-adapter convention.
    image_centred = image_arr - float(image_arr.mean())
    x = torch.from_numpy(image_centred).unsqueeze(0).unsqueeze(0).to(device)
    with torch.no_grad():
        out = model(x)
    prob = torch.sigmoid(out["mask_logits"]).squeeze(0).squeeze(0).cpu().numpy()
    pred_mask = (prob > DECISION_THRESHOLD).astype(np.uint8)
    return {
        "image_path_rel": str(img_path.relative_to(MENDELEY_ROOT)),
        "date": _date_from_path(img_path),
        "input_mean_pseudo_degC": float(image_arr.mean()),
        "input_std_pseudo_degC": float(image_arr.std()),
        "pred_positive_pixels": int(pred_mask.sum()),
        "pred_positive_fraction": float(pred_mask.mean()),
        "pred_max_prob": float(prob.max()),
        "pred_mean_prob": float(prob.mean()),
    }


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("eval_solar_hotspot_mendeley_pruthviraj")

    if not CHECKPOINT_PATH.is_file():
        logger.error("Checkpoint missing: %s", CHECKPOINT_PATH)
        return 2
    if not MENDELEY_ROOT.is_dir():
        logger.error(
            "Mendeley extracted dir missing: %s. Download + extract first.",
            MENDELEY_ROOT,
        )
        return 2

    device = torch.device("cpu")
    model = HotspotUNet(in_channels=1, base_channels=32).to(device)
    state = torch.load(CHECKPOINT_PATH, map_location="cpu", weights_only=True)
    if isinstance(state, dict) and "model_state_dict" in state:
        state = state["model_state_dict"]
    model.load_state_dict(state)
    model.eval()
    logger.info("loaded checkpoint %s", CHECKPOINT_PATH)

    jpgs = sorted(MENDELEY_ROOT.rglob("*.jpg"))
    logger.info("found %d thermal aerial JPGs at %s", len(jpgs), MENDELEY_ROOT)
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
            elapsed = time.perf_counter() - t0
            logger.info(
                "  [%d/%d] processed; errored=%d; %.0fs elapsed",
                i, len(jpgs), errored, elapsed,
            )

    # Aggregate stats.
    pred_areas = [r["pred_positive_pixels"] for r in per_frame]
    pred_fracs = [r["pred_positive_fraction"] for r in per_frame]
    means = [r["input_mean_pseudo_degC"] for r in per_frame]

    # Per-date trend.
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
            "median_input_mean": float(np.median([f["input_mean_pseudo_degC"] for f in frames])),
        }

    # IRSAD val cross-sample reference (from yesterday's 59th follow-up,
    # at eval_irsad_held_out.json). For context, NOT a fair direct
    # comparator because that eval used pixel-level GT.
    irsad_json = (
        REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"
        / "eval_irsad_held_out.json"
    )
    irsad_pos_class_neg_fp_rate = None
    if irsad_json.is_file():
        irsad_data = json.loads(irsad_json.read_text(encoding="utf-8"))
        irsad_pos_class_neg_fp_rate = irsad_data.get(
            "negative_classes_false_positive_rate", {}
        ).get("fp_rate")

    summary = {
        "checkpoint": str(CHECKPOINT_PATH.relative_to(REPO_ROOT)),
        "training_corpus": (
            "IRSAD 2020-02-14 stratified subset (Raptor Maps / Bommert et al. 2020 ICLR; "
            "MIT; per scripts/adapt_irsad_to_npz.py + ADR-0001)"
        ),
        "held_out_corpus": (
            "Mendeley Data 82vzccxb6y (Pruthviraj et al., Tshwane / Indian solar field; "
            "CC-BY 4.0; verified verbatim on host page 2026-05-26 per ADR-0012 §Verification + "
            "62nd audit-doc follow-up)"
        ),
        "held_out_evaluation_type": (
            "cross-team distributional consistency check. "
            "WEAKER than the four supervised held-outs in 57th-60th follow-ups "
            "(those had ground-truth labels; this dataset does NOT ship per-frame "
            "defect annotations — only chronological thermal frames + per-date "
            "irradiance CSVs). The defect descriptions exist in the Pruthviraj et "
            "al. paper but not in the public data archive. This eval is therefore "
            "qualitative-distributional: does the model degenerate on cross-team "
            "data? does its prediction-area distribution look reasonable? does "
            "the per-date trend match a 'failures developing over time' "
            "expectation?"
        ),
        "honest_scope_caveat": (
            "NO supervised F1 / precision / recall computable. Per the platform's "
            "no-fabricated-metrics discipline, this eval is documented as "
            "qualitative-only. Future work could derive ground-truth annotations "
            "by hand from the Pruthviraj et al. paper, or pair this corpus with "
            "PVMD Cand 3 (Mendeley 5ssmfpgrpc) which ships labeled folder structure "
            "but was blocked at Phase A (Mendeley API folder traversal requires "
            "React-app interaction; out of scope for automated workstream)."
        ),
        "n_frames_evaluated": len(per_frame),
        "n_frames_errored": errored,
        "decision_threshold": DECISION_THRESHOLD,
        "input_intensity_remap": "uint8 → [10°C, 50°C] pseudo-radiometric (matches IRSAD adapter)",
        "global_stats": {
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
            "input_mean_pseudo_degC_median": float(np.median(means)),
            "input_mean_pseudo_degC_p10": float(np.percentile(means, 10)),
            "input_mean_pseudo_degC_p90": float(np.percentile(means, 90)),
        },
        "irsad_baseline_context": {
            "in_distribution_irsad_negative_class_fp_rate": irsad_pos_class_neg_fp_rate,
            "interpretation": (
                "59th-follow-up reference: on IRSAD negative-class chips (No-Anomaly, "
                "Offline-Module, Shadowing, Soiling, Vegetation), the model predicts "
                "~4.07% false-positive pixels on average. If the Mendeley cross-team "
                "pred_positive_fraction is dramatically different from that, it "
                "indicates either (a) cross-team distribution shift causes more "
                "spurious activations, (b) Mendeley imagery captures MORE actual "
                "defects than the IRSAD negative-class chip mix, or (c) some mix."
            ),
        },
        "per_date_summary": date_summary,
        "per_frame_predictions": per_frame,
        "wall_clock_secs": time.perf_counter() - t0,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("Mendeley 82vzccxb6y cross-team distributional eval summary")
    logger.info("=" * 60)
    logger.info("n frames: %d (errored %d)", len(per_frame), errored)
    logger.info("")
    logger.info("PREDICTED-PLUME-AREA distribution (cross-team):")
    logger.info("  median: %.1f pixels", summary["global_stats"]["pred_positive_pixels_median"])
    logger.info("  mean:   %.1f pixels", summary["global_stats"]["pred_positive_pixels_mean"])
    logger.info("  p90:    %.1f pixels", summary["global_stats"]["pred_positive_pixels_p90"])
    logger.info("  p99:    %.1f pixels", summary["global_stats"]["pred_positive_pixels_p99"])
    logger.info("  max:    %d pixels", summary["global_stats"]["pred_positive_pixels_max"])
    logger.info("")
    logger.info("Fraction of frames with ANY prediction (>0 pixels): %.4f",
                summary["global_stats"]["fraction_frames_with_predictions"])
    logger.info("")
    logger.info("Per-date frame counts (sorted chronologically):")
    for d in sorted(date_summary.keys()):
        s = date_summary[d]
        logger.info("  %s  n=%3d  median_area=%5.0f  median_frac=%.4f  input_mean=%.1f",
                    d, s["n_frames"], s["median_pred_positive_pixels"],
                    s["median_pred_fraction"], s["median_input_mean"])
    logger.info("")
    logger.info("written: %s", OUT_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
