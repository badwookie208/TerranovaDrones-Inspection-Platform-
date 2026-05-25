from __future__ import annotations

"""
Compute a multiplicative bias-correction (calibration scale) for the current
``plant_counter-0.2.0-candidate.pt`` checkpoint by running inference on the
val split and writing the inverse-ratio of pred_count_mean to gt_count_mean
into a sidecar JSON.

Output: ``ml/training/agriculture/checkpoints/plant_counter-0.2.0-candidate-calibration.json``

The calibration sidecar is loaded by ``PlantCounter.from_pretrained()`` and
applied inside ``predict()`` so density-map sums match the held-out-set
distribution mean. Cross-domain bias (e.g. wheat vs. corn) is NOT addressed
by this calibration; only systematic under-count within the GWHD distribution.

Reports both raw and calibrated MAE so the operator can see whether
the calibration actually improves the metric (it can hurt if variance
dominates bias).
"""

import json
import sys
from pathlib import Path

import numpy as np
import torch

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from ml.inference.agriculture.models.plant_counter import PlantCounter  # noqa: E402

DATA_VAL = (
    REPO_ROOT / "ml" / "training" / "agriculture" / "data"
    / "plant_counter_gwhd_v1" / "val"
)
CKPT_DIR = REPO_ROOT / "ml" / "training" / "agriculture" / "checkpoints"
CKPT = CKPT_DIR / "plant_counter-0.2.0-candidate.pt"
CALIB_OUT = CKPT_DIR / "plant_counter-0.2.0-candidate-calibration.json"


def main() -> int:
    if not CKPT.exists():
        print(f"ERROR: checkpoint not found at {CKPT}", file=sys.stderr)
        return 1
    if not DATA_VAL.is_dir():
        print(f"ERROR: val dir not found at {DATA_VAL}", file=sys.stderr)
        return 1

    model = PlantCounter(in_channels=3, base_channels=32)
    state = torch.load(CKPT, weights_only=True, map_location="cpu")
    model.load_state_dict(state["model_state_dict"])
    model.eval()

    val_files = sorted(DATA_VAL.glob("*.npz"))
    print(f"Inferencing on {len(val_files)} val tiles...")

    gt_counts: list[float] = []
    pred_counts_raw: list[float] = []
    with torch.no_grad():
        for f in val_files:
            a = np.load(f)
            x = torch.from_numpy(a["input"][None, ...].astype(np.float32))
            out = model(x)
            pred = float(out["density_map"].sum())
            gt = float(a["plant_count_gt"])
            gt_counts.append(gt)
            pred_counts_raw.append(pred)

    gt_arr = np.asarray(gt_counts, dtype=np.float64)
    pred_arr = np.asarray(pred_counts_raw, dtype=np.float64)

    gt_mean = float(gt_arr.mean())
    pred_mean = float(pred_arr.mean())

    if pred_mean <= 0:
        print(
            f"ERROR: pred_count_mean = {pred_mean:.4f} <= 0; "
            "model is degenerate. Calibration would divide by zero.",
            file=sys.stderr,
        )
        return 2

    # Multiplicative scale = gt_mean / pred_mean.
    calibration_scale = gt_mean / pred_mean

    pred_calibrated = pred_arr * calibration_scale
    # Per-tile rounded count error (matches the trainer's reporting).
    raw_mae = float(
        np.mean(np.abs(np.round(pred_arr) - np.round(gt_arr)))
    )
    cal_mae = float(
        np.mean(np.abs(np.round(pred_calibrated) - np.round(gt_arr)))
    )
    raw_rmse = float(
        np.sqrt(np.mean((np.round(pred_arr) - np.round(gt_arr)) ** 2))
    )
    cal_rmse = float(
        np.sqrt(
            np.mean((np.round(pred_calibrated) - np.round(gt_arr)) ** 2)
        )
    )

    print()
    print(f"gt_count_mean           : {gt_mean:.4f}")
    print(f"pred_count_mean (raw)   : {pred_mean:.4f}")
    print(f"calibration_scale       : {calibration_scale:.4f}")
    print(f"pred_count_mean (cal'd) : {pred_mean * calibration_scale:.4f}")
    print()
    print(f"count_mae   raw -> cal  : {raw_mae:.4f} -> {cal_mae:.4f}")
    print(f"count_rmse  raw -> cal  : {raw_rmse:.4f} -> {cal_rmse:.4f}")
    print()

    if cal_mae >= raw_mae:
        print(
            f"WARNING: calibrated MAE ({cal_mae:.4f}) is NOT better than "
            f"raw MAE ({raw_mae:.4f}). Variance dominates bias; calibration "
            "may hurt more than help. Sidecar NOT written.",
            file=sys.stderr,
        )
        return 3

    # Write sidecar.
    sidecar = {
        "calibration_scale": calibration_scale,
        "calibration_method": "multiplicative_bias_correction_v1",
        "calibration_data_root": str(DATA_VAL.relative_to(REPO_ROOT)),
        "n_val_tiles": len(val_files),
        "gt_count_mean": gt_mean,
        "pred_count_mean_raw": pred_mean,
        "pred_count_mean_calibrated": pred_mean * calibration_scale,
        "count_mae_raw": raw_mae,
        "count_mae_calibrated": cal_mae,
        "count_rmse_raw": raw_rmse,
        "count_rmse_calibrated": cal_rmse,
        "checkpoint_basename": CKPT.name,
        "honest_scope": (
            "Calibration is computed on the GWHD val split (same "
            "distribution as training). It corrects systematic "
            "under-count within that distribution but does NOT "
            "address cross-domain bias (wheat -> corn / soy). "
            "Per-tenant deployments with different crops should "
            "re-derive calibration on their own held-out set."
        ),
    }
    CALIB_OUT.write_text(json.dumps(sidecar, indent=2))
    print(f"Wrote calibration sidecar: {CALIB_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
