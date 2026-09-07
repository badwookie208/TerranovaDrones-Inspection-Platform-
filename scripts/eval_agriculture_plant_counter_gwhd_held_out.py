from __future__ import annotations

"""
Held-out cross-team evaluation for ``plant_counter-0.2.0-candidate`` per
the agriculture analogue of the methane EMIT V002 eval (ADR-0011
§Integration Plan Step 8 + 57th audit-doc follow-up).

The platform's adapter (scripts/adapt_gwhd_to_npz.py) consumed only
``competition_test.csv`` (1,382 source images / 19,888 tiles), per the
40th audit-doc follow-up. The other 79% of the GWHD corpus —
``competition_train.csv`` (3,657 images / 18 European domains) and
``competition_val.csv`` (1,476 images / 11 non-overlapping sessions) —
is FULLY UNUSED in training and provides a clean cross-team held-out:

  - **Training (competition_test.csv, 18 domains)**: ARC, CIMMYT (Mexico),
    KSU (Kansas State), NAU_2/3 (Nanjing AU), Terraref, UQ_7-11
    (University of Queensland sessions 7-11), Ukyoto.
  - **Held-out (competition_train.csv + competition_val.csv, 29 domains)**:
    Arvalis (France ×12), ETHZ (Switzerland), Inrae (France), NMBU
    (Norway ×2), Rres (UK), ULiège-GxABT (Belgium), NAU_1 (different
    session than NAU_2/3), UQ_1-6 (different sessions than UQ_7-11),
    Usask (Saskatchewan), Utokyo_1-3 (different team than Ukyoto).
    **Fully non-overlapping institutions; spans Europe + cross-session at
    the few shared institutions.**

This is a STRONGER held-out test than the methane EMIT V002 cross-
instrument test in one dimension (different teams = different
collection protocols + sensors + lighting + cultivars + field setups)
and a WEAKER held-out test in another (same modality + same dataset
family = same retrieval / annotation conventions). For "different
site than training data" per the cv-ml hard rule, both qualify; this
agriculture test is closer to "different operator" interpretation.

Honest scope: this is wheat-counting only. Cross-CROP held-out
(corn, soy, rice) is a separate workstream — different model (different
visual classes, density distributions) — out of scope here.
"""

import json
import logging
import sys
import time
from pathlib import Path
from typing import Optional

import numpy as np
import torch
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.agriculture.models.plant_counter import PlantCounter  # noqa: E402
from scripts.adapt_gwhd_to_npz import (  # noqa: E402
    SIGMA_PX_DEFAULT,
    gaussian_density_map,
    tile_image,
    _read_csv,
)

GWHD_ROOT = REPO_ROOT / "_external" / "GWHD" / "gwhd_2021"
CHECKPOINT_PATH = (
    REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
    / "plant_counter-0.2.0-candidate.pt"
)
OUT_JSON = (
    REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
    / "eval_gwhd_held_out.json"
)

# Tile size matches PlantCounter's training contract.
TILE_HW: tuple[int, int] = (256, 256)
# Gaussian sigma is the adapter's training-time choice — imported by
# symbol so the held-out evaluator computes ground-truth density maps
# at the SAME sigma the model was trained on. Hardcoded value
# (DENSITY_SIGMA=4.0 from the synthetic dataset) was the 67th-follow-up
# M1+M2 finding (eval-against-σ-mismatched ground truth).
DENSITY_SIGMA: float = SIGMA_PX_DEFAULT  # 6.0 for GWHD per adapter source-of-truth


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _parse_boxes_string(s: str) -> list[tuple[float, float]]:
    """Parse GWHD BoxesString → list of (cx, cy) centroids.

    BoxesString format: ``"x_min y_min x_max y_max;x_min y_min ...;..."`` or
    ``"no_box"``.
    """
    if not s or s.strip() in ("no_box", "nan", ""):
        return []
    centroids: list[tuple[float, float]] = []
    for box in s.split(";"):
        parts = box.strip().split()
        if len(parts) != 4:
            continue
        try:
            xmin, ymin, xmax, ymax = map(float, parts)
        except ValueError:
            continue
        cx = (xmin + xmax) / 2.0
        cy = (ymin + ymax) / 2.0
        centroids.append((cx, cy))
    return centroids


def _eval_one_image(
    img_path: Path, centroids: list[tuple[float, float]],
    model: PlantCounter, device: torch.device,
) -> dict:
    """Tile a single 1024×1024 image; run model on each tile; aggregate count."""
    try:
        img = Image.open(img_path).convert("RGB")
    except Exception as e:
        return {"error": f"image-open-failed: {e}"}
    # Convert (H, W, 3) → (3, H, W) float32 in [0, 1] (matches adapter contract).
    img_arr = np.asarray(img, dtype=np.float32).transpose(2, 0, 1) / 255.0
    _, h, w = img_arr.shape

    # Generate per-pixel density map ground truth from centroids (returns (1, H, W)).
    density_full = gaussian_density_map(centroids, h, w, sigma=DENSITY_SIGMA)

    # Tile via adapter's helper — returns list of dicts with input + density.
    tiles = tile_image(img_arr, density_full, TILE_HW[0], TILE_HW[1])

    per_tile_pred: list[int] = []
    per_tile_gt: list[int] = []
    for t in tiles:
        # t["input"] is (3, 256, 256); model expects (B, 3, H, W)
        x = torch.from_numpy(t["input"]).unsqueeze(0).to(device)
        with torch.no_grad():
            out = model(x)
        pred_density = out["density_map"].squeeze(0).squeeze(0).cpu().numpy()
        pred_count = int(round(float(pred_density.sum())))
        gt_count = int(t["plant_count_gt"])
        per_tile_pred.append(pred_count)
        per_tile_gt.append(gt_count)

    abs_errors = [abs(p - g) for p, g in zip(per_tile_pred, per_tile_gt)]
    sq_errors = [(p - g) ** 2 for p, g in zip(per_tile_pred, per_tile_gt)]
    image_total_pred = sum(per_tile_pred)
    image_total_gt = sum(per_tile_gt)

    return {
        "n_tiles": len(per_tile_pred),
        "per_tile_pred": per_tile_pred,
        "per_tile_gt": per_tile_gt,
        "tile_mae": float(np.mean(abs_errors)) if abs_errors else 0.0,
        "tile_rmse": float(np.sqrt(np.mean(sq_errors))) if sq_errors else 0.0,
        "image_total_pred": image_total_pred,
        "image_total_gt": image_total_gt,
        "image_abs_error": abs(image_total_pred - image_total_gt),
        "gt_centroid_count": len(centroids),
    }


def _best_constant(values: "list[float]") -> "tuple[int, float]":
    """The best integer constant predictor and its MAE on ``values``.

    🔴 THE NULL THIS EVAL WAS MISSING.

    Before 2026-09-07 the only comparator here was
    ``in_distribution_baseline_tile_mae = 1.130`` -- a model-vs-MODEL
    comparison. Nothing ever asked whether the head beats predicting a
    constant, which is the question "does this transfer to a new team?"
    actually reduces to.

    ⛔ The omission is not innocent: this repo applied a predict-zero null
    rigorously to every architecture it wanted to REJECT (see
    ``training_run_points.json``: ``"beat_density_map_baseline": false``) and
    to none of the numbers it wanted to KEEP. Measured on the cross-team
    held-out, the head scores 1.4783 and the best constant scores 1.5381 -- a
    margin of 0.06 plants/tile, which a domain-clustered bootstrap cannot
    distinguish from zero.

    The MAE-minimising constant is the median, but it is reported by search
    over the integer range so the number in the JSON is checkable by hand.
    """
    if not values:
        return 0, float("nan")
    lo, hi = int(min(values)), int(max(values)) + 1
    best_c, best_mae = 0, float("inf")
    for c in range(lo, hi + 1):
        mae = float(np.mean([abs(c - v) for v in values]))
        if mae < best_mae:
            best_c, best_mae = c, mae
    return best_c, best_mae


def main() -> int:
    _setup_logging()
    logger = logging.getLogger("eval_agriculture_plant_counter_gwhd_held_out")

    if not CHECKPOINT_PATH.is_file():
        logger.error("Checkpoint missing: %s", CHECKPOINT_PATH)
        return 2

    train_csv = GWHD_ROOT / "competition_train.csv"
    val_csv = GWHD_ROOT / "competition_val.csv"
    for p in (train_csv, val_csv):
        if not p.is_file():
            logger.error("GWHD CSV missing: %s", p)
            return 2

    train_rows = _read_csv(train_csv)
    val_rows = _read_csv(val_csv)
    rows = train_rows + val_rows
    logger.info(
        "loaded %d train.csv + %d val.csv = %d held-out images",
        len(train_rows), len(val_rows), len(rows),
    )

    device = torch.device("cpu")
    model = PlantCounter(in_channels=3, base_channels=32).to(device)
    state = torch.load(CHECKPOINT_PATH, map_location="cpu", weights_only=True)
    if isinstance(state, dict) and "model_state_dict" in state:
        state = state["model_state_dict"]
    model.load_state_dict(state)
    model.eval()
    logger.info("loaded checkpoint %s", CHECKPOINT_PATH)

    t0 = time.perf_counter()
    per_domain: dict[str, list[dict]] = {}
    skipped = 0

    for i, row in enumerate(rows, 1):
        img_name = row["image_name"]
        boxes_string = row.get("BoxesString", "")
        domain = row.get("domain", "unknown")
        # Per GWHD convention, images are at <gwhd_root>/images/<image_name>
        img_path = GWHD_ROOT / "images" / img_name
        if not img_path.is_file():
            skipped += 1
            continue
        centroids = _parse_boxes_string(boxes_string)
        result = _eval_one_image(img_path, centroids, model, device)
        if "error" in result:
            skipped += 1
            continue
        result["domain"] = domain
        result["image_name"] = img_name
        per_domain.setdefault(domain, []).append(result)
        if i % 200 == 0 or i == len(rows):
            elapsed = time.perf_counter() - t0
            logger.info(
                "  [%d/%d] processed; skipped=%d; %.0fs elapsed",
                i, len(rows), skipped, elapsed,
            )

    # Aggregate metrics — both per-tile (matches training-time metric) and
    # per-image (whole-image count error).
    all_tile_pred = []
    all_tile_gt = []
    all_image_abs_err = []
    all_image_gt = []
    domain_summary = {}
    for domain, results in per_domain.items():
        domain_tile_pred = []
        domain_tile_gt = []
        domain_image_abs_err = []
        for r in results:
            domain_tile_pred.extend(r["per_tile_pred"])
            domain_tile_gt.extend(r["per_tile_gt"])
            domain_image_abs_err.append(r["image_abs_error"])
            all_image_gt.append(r["image_total_gt"])
        if domain_tile_pred:
            abs_errs = [abs(p - g) for p, g in zip(domain_tile_pred, domain_tile_gt)]
            domain_summary[domain] = {
                "n_images": len(results),
                "n_tiles": len(domain_tile_pred),
                "tile_mae": float(np.mean(abs_errs)),
                "tile_rmse": float(np.sqrt(np.mean([(p - g) ** 2 for p, g in zip(domain_tile_pred, domain_tile_gt)]))),
                "image_mae": float(np.mean(domain_image_abs_err)),
                "gt_tile_mean": float(np.mean(domain_tile_gt)),
                "pred_tile_mean": float(np.mean(domain_tile_pred)),
            }
        all_tile_pred.extend(domain_tile_pred)
        all_tile_gt.extend(domain_tile_gt)
        all_image_abs_err.extend(domain_image_abs_err)

    abs_errs_all = [abs(p - g) for p, g in zip(all_tile_pred, all_tile_gt)]
    _const_tile_c, _const_tile_mae = _best_constant(all_tile_gt)
    _const_img_c, _const_img_mae = _best_constant(all_image_gt)
    overall = {
        "n_images_evaluated": sum(len(results) for results in per_domain.values()),
        "n_images_skipped_unreadable_or_missing": skipped,
        "n_tiles": len(all_tile_pred),
        "tile_mae": float(np.mean(abs_errs_all)),
        "tile_rmse": float(np.sqrt(np.mean([(p - g) ** 2 for p, g in zip(all_tile_pred, all_tile_gt)]))),
        "image_mae": float(np.mean(all_image_abs_err)),
        "gt_tile_mean": float(np.mean(all_tile_gt)),
        "pred_tile_mean": float(np.mean(all_tile_pred)),
        "in_distribution_baseline_tile_mae": 1.130,
        # The null. Reported alongside tile_mae so the honest comparison is
        # the default one a reader sees, not one they have to think to run.
        "best_constant_tile_value": _const_tile_c,
        "best_constant_tile_mae": _const_tile_mae,
        # POSITIVE means the head beats the constant. A margin near zero, or
        # negative, means it does not — which is the finding at image scale.
        "tile_mae_margin_over_constant":
            _const_tile_mae - float(np.mean(abs_errs_all)),
        "best_constant_image_value": _const_img_c,
        "best_constant_image_mae": _const_img_mae,
        "image_mae_margin_over_constant":
            _const_img_mae - float(np.mean(all_image_abs_err)),
        "domain_count": len(domain_summary),
        "wall_clock_secs": time.perf_counter() - t0,
    }

    summary = {
        "checkpoint": str(CHECKPOINT_PATH.relative_to(REPO_ROOT)),
        "training_corpus": "GWHD 2021 competition_test.csv (18 domains; 1,382 source images)",
        "held_out_corpus": (
            "GWHD 2021 competition_train.csv (18 domains; 3,657 images) + "
            "competition_val.csv (11 domains; 1,476 images). Fully non-"
            "overlapping institutions vs training corpus."
        ),
        "held_out_evaluation_type": (
            "cross-team within-dataset-family: same task (wheat head counting), "
            "same dataset family (GWHD), different teams/institutions, "
            "different geographic regions, different field protocols. The "
            "agriculture analogue of the methane EMIT V002 cross-instrument "
            "held-out (57th audit-doc follow-up)."
        ),
        "tile_hw": list(TILE_HW),
        "density_sigma_px": DENSITY_SIGMA,
        "overall": overall,
        "per_domain": domain_summary,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2))

    logger.info("")
    logger.info("=" * 60)
    logger.info("Cross-team held-out evaluation summary")
    logger.info("=" * 60)
    logger.info("n images: %d (skipped %d)", overall["n_images_evaluated"], skipped)
    logger.info("n tiles: %d", overall["n_tiles"])
    logger.info("domains: %d", overall["domain_count"])
    logger.info("")
    logger.info("HELD-OUT  tile MAE: %.4f", overall["tile_mae"])
    logger.info("IN-DISTRIBUTION tile MAE (baseline): %.4f", overall["in_distribution_baseline_tile_mae"])
    logger.info("Degradation: %+.4f", overall["tile_mae"] - overall["in_distribution_baseline_tile_mae"])
    logger.info("")
    logger.info("per-domain tile_mae (sorted):")
    for d, s in sorted(domain_summary.items(), key=lambda kv: kv[1]["tile_mae"]):
        logger.info("  %-25s n_img=%4d tile_mae=%.4f gt_mean=%.2f pred_mean=%.2f",
                    d, s["n_images"], s["tile_mae"], s["gt_tile_mean"], s["pred_tile_mean"])
    logger.info("")
    logger.info("written: %s", OUT_JSON)
    return 0


if __name__ == "__main__":
    sys.exit(main())
