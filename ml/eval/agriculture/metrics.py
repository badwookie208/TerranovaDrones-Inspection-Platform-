from __future__ import annotations

"""
Reference metrics for agriculture inspection eval.

All implementations are real (no TODO bodies). No fabricated outputs.

Metrics provided
----------------
- ``vigor_iou``                — per-class + mean IoU for crop-stress 4-class
                                 segmentation (``high``, ``medium``, ``low``,
                                 ``none``).
- ``plant_count_mae_mape``     — MAE + MAPE on plant-count regressions,
                                 guarded against zero-GT (per-row).
- ``weed_coverage_correlation`` — Pearson correlation on weed coverage
                                 fractions.
- ``population_per_acre_error`` — same as ``plant_count_mae_mape`` but on
                                 the per-acre rate.
"""

from typing import Sequence

import numpy as np


# --------------------------------------------------------------------------- #
# Crop-stress vigor IoU                                                        #
# --------------------------------------------------------------------------- #


def vigor_iou(
    pred_mask: np.ndarray, gt_mask: np.ndarray, n_classes: int = 4
) -> dict[str, float]:
    """Per-class IoU + mean IoU on a 4-class vigor segmentation.

    Inputs are int arrays of identical shape with values in ``[0, n_classes-1]``.
    Returns ``{"iou_class_0", ..., "iou_class_{n-1}", "mean_iou", "valid_class_count"}``.

    A class with empty union (no GT pixels AND no prediction) is treated as
    NaN and excluded from the mean — it contributes nothing to the IoU signal
    and otherwise inflates the mean spuriously toward 1.0.
    """
    if pred_mask.shape != gt_mask.shape:
        raise ValueError(
            f"vigor_iou: shape mismatch pred={pred_mask.shape} gt={gt_mask.shape}"
        )
    p = pred_mask.astype(np.int64)
    g = gt_mask.astype(np.int64)

    per_class: dict[str, float] = {}
    ious: list[float] = []
    for c in range(n_classes):
        pc = p == c
        gc = g == c
        inter = np.logical_and(pc, gc).sum()
        union = np.logical_or(pc, gc).sum()
        if union == 0:
            per_class[f"iou_class_{c}"] = float("nan")
        else:
            iou = float(inter) / float(union)
            per_class[f"iou_class_{c}"] = iou
            ious.append(iou)

    per_class["mean_iou"] = float(np.mean(ious)) if ious else float("nan")
    per_class["valid_class_count"] = float(len(ious))
    return per_class


# --------------------------------------------------------------------------- #
# Plant-count MAE / MAPE                                                       #
# --------------------------------------------------------------------------- #


def plant_count_mae_mape(
    pred_counts: Sequence[float], gt_counts: Sequence[float]
) -> dict[str, float]:
    """MAE + MAPE on a sequence of (pred, gt) plant counts.

    MAPE is computed only over GT > 0 entries (to avoid divide-by-zero on
    empty rows / tiles); ``n_compared`` reports how many entries actually
    contributed to the MAPE term.

    Returns ``{"mae", "mape", "n_compared", "n_total"}``.
    """
    p = np.asarray(list(pred_counts), dtype=np.float64)
    g = np.asarray(list(gt_counts), dtype=np.float64)
    if p.shape != g.shape:
        raise ValueError(
            f"plant_count_mae_mape: shape mismatch pred={p.shape} gt={g.shape}"
        )
    if p.size == 0:
        return {
            "mae": float("nan"),
            "mape": float("nan"),
            "n_compared": 0.0,
            "n_total": 0.0,
        }

    abs_err = np.abs(p - g)
    mae = float(abs_err.mean())

    valid = g > 0
    if valid.any():
        mape = float(np.mean(abs_err[valid] / g[valid]))
    else:
        mape = float("nan")

    return {
        "mae": mae,
        "mape": mape,
        "n_compared": float(int(valid.sum())),
        "n_total": float(p.size),
    }


# --------------------------------------------------------------------------- #
# Weed coverage correlation                                                    #
# --------------------------------------------------------------------------- #


def weed_coverage_correlation(
    pred_coverage: Sequence[float], gt_coverage: Sequence[float]
) -> float:
    """Pearson correlation on weed coverage fractions.

    Returns NaN if there are fewer than 2 paired observations or if either
    series has zero variance (e.g. all-zeros).
    """
    p = np.asarray(list(pred_coverage), dtype=np.float64)
    g = np.asarray(list(gt_coverage), dtype=np.float64)
    if p.shape != g.shape:
        raise ValueError(
            f"weed_coverage_correlation: shape mismatch pred={p.shape} gt={g.shape}"
        )
    if p.size < 2:
        return float("nan")
    if float(np.std(p)) == 0.0 or float(np.std(g)) == 0.0:
        return float("nan")
    return float(np.corrcoef(p, g)[0, 1])


# --------------------------------------------------------------------------- #
# Population-per-acre error                                                    #
# --------------------------------------------------------------------------- #


def population_per_acre_error(
    pred_pop: Sequence[float], gt_pop: Sequence[float]
) -> dict[str, float]:
    """MAE + MAPE on per-acre plant population.

    Identical shape contract to :func:`plant_count_mae_mape` but the inputs
    are population *rates* (plants per acre). USDA NASS reports stand-count
    targets in plants-per-acre; this is the operationally meaningful error
    band.
    """
    p = np.asarray(list(pred_pop), dtype=np.float64)
    g = np.asarray(list(gt_pop), dtype=np.float64)
    if p.shape != g.shape:
        raise ValueError(
            f"population_per_acre_error: shape mismatch pred={p.shape} gt={g.shape}"
        )
    if p.size == 0:
        return {
            "mae": float("nan"),
            "mape": float("nan"),
            "n_compared": 0.0,
            "n_total": 0.0,
        }
    abs_err = np.abs(p - g)
    mae = float(abs_err.mean())
    valid = g > 0
    mape = (
        float(np.mean(abs_err[valid] / g[valid])) if valid.any() else float("nan")
    )
    return {
        "mae": mae,
        "mape": mape,
        "n_compared": float(int(valid.sum())),
        "n_total": float(p.size),
    }


__all__ = [
    "vigor_iou",
    "plant_count_mae_mape",
    "weed_coverage_correlation",
    "population_per_acre_error",
]
