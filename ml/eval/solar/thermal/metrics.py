from __future__ import annotations

"""
Reference metrics for solar PV thermal-defect evaluation.

All implementations are real (no TODO bodies) because they back the
benchmark runs against the documented eval target (NREL InfraRed Solar
Module Anomaly Dataset, IRSAD-like). Numerical values must be reproducible
across machines.

Metrics provided
----------------
- ``iou`` / ``pixel_precision_recall``: pixel-level segmentation quality.
- ``hotspot_instance_f1``: Hungarian-matched instance F1 over WGS84 polygons.
- ``delta_t_mae``: MAE on the ΔT estimation field (the load-bearing input
  to ``tnv/classify.py``).
- ``detection_latency_histogram``: p50/p90/p99 capture-to-emit latency.
"""

from typing import Iterable, Optional

import numpy as np
from scipy.optimize import linear_sum_assignment
from shapely.geometry.base import BaseGeometry


# --------------------------------------------------------------------------- #
# Pixel-level                                                                  #
# --------------------------------------------------------------------------- #


def iou(pred_mask: np.ndarray, gt_mask: np.ndarray) -> float:
    """Intersection-over-union for two binary masks.

    Both inputs are coerced to bool. Returns 1.0 if both masks are empty
    (no union is unambiguously correct), 0.0 if exactly one is empty.
    """
    if pred_mask.shape != gt_mask.shape:
        raise ValueError(
            f"iou: shape mismatch pred={pred_mask.shape} gt={gt_mask.shape}"
        )
    p = pred_mask.astype(bool)
    g = gt_mask.astype(bool)
    inter = np.logical_and(p, g).sum()
    union = np.logical_or(p, g).sum()
    if union == 0:
        return 1.0
    return float(inter) / float(union)


def pixel_precision_recall(
    pred_mask: np.ndarray, gt_mask: np.ndarray
) -> tuple[float, float]:
    """Pixel-level precision/recall over the foreground class.

    If there are no predicted pixels precision is 1.0 (no false positives);
    if there are no GT pixels recall is 1.0 (nothing to miss).
    """
    if pred_mask.shape != gt_mask.shape:
        raise ValueError(
            f"pixel_precision_recall: shape mismatch pred={pred_mask.shape} "
            f"gt={gt_mask.shape}"
        )
    p = pred_mask.astype(bool)
    g = gt_mask.astype(bool)
    tp = int(np.logical_and(p, g).sum())
    fp = int(np.logical_and(p, ~g).sum())
    fn = int(np.logical_and(~p, g).sum())

    precision = 1.0 if (tp + fp) == 0 else tp / (tp + fp)
    recall = 1.0 if (tp + fn) == 0 else tp / (tp + fn)
    return float(precision), float(recall)


# --------------------------------------------------------------------------- #
# Instance-level (Hungarian-matched)                                           #
# --------------------------------------------------------------------------- #


def _polygon_iou(a: BaseGeometry, b: BaseGeometry) -> float:
    if a.is_empty or b.is_empty:
        return 0.0
    inter = a.intersection(b).area
    union = a.union(b).area
    if union <= 0.0:
        return 0.0
    return float(inter) / float(union)


def hotspot_instance_f1(
    pred_polys: list[BaseGeometry],
    gt_polys: list[BaseGeometry],
    iou_threshold: float = 0.3,
) -> dict:
    """Hungarian-matched instance F1.

    A predicted polygon is a true positive iff it is matched to a ground-truth
    polygon with IoU >= ``iou_threshold``. Matching is one-to-one and optimal
    over the cost matrix ``1 - iou``.
    """
    n_pred = len(pred_polys)
    n_gt = len(gt_polys)

    if n_pred == 0 and n_gt == 0:
        return {
            "precision": 1.0,
            "recall": 1.0,
            "f1": 1.0,
            "matched": 0,
            "unmatched_pred": 0,
            "unmatched_gt": 0,
        }
    if n_pred == 0:
        return {
            "precision": 1.0,
            "recall": 0.0,
            "f1": 0.0,
            "matched": 0,
            "unmatched_pred": 0,
            "unmatched_gt": n_gt,
        }
    if n_gt == 0:
        return {
            "precision": 0.0,
            "recall": 1.0,
            "f1": 0.0,
            "matched": 0,
            "unmatched_pred": n_pred,
            "unmatched_gt": 0,
        }

    iou_matrix = np.zeros((n_pred, n_gt), dtype=np.float64)
    for i, pp in enumerate(pred_polys):
        for j, gp in enumerate(gt_polys):
            iou_matrix[i, j] = _polygon_iou(pp, gp)
    cost = 1.0 - iou_matrix

    row_idx, col_idx = linear_sum_assignment(cost)

    matched = 0
    matched_pred: set[int] = set()
    matched_gt: set[int] = set()
    for r, c in zip(row_idx, col_idx):
        if iou_matrix[r, c] >= iou_threshold:
            matched += 1
            matched_pred.add(int(r))
            matched_gt.add(int(c))

    tp = matched
    fp = n_pred - len(matched_pred)
    fn = n_gt - len(matched_gt)
    precision = 1.0 if (tp + fp) == 0 else tp / (tp + fp)
    recall = 1.0 if (tp + fn) == 0 else tp / (tp + fn)
    f1 = 0.0 if (precision + recall) == 0 else (2 * precision * recall) / (
        precision + recall
    )
    return {
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "matched": int(matched),
        "unmatched_pred": int(fp),
        "unmatched_gt": int(fn),
    }


def pixel_containment_prf(
    pred_polys: list[BaseGeometry],
    gt_polys: list[BaseGeometry],
    containment_frac: float = 0.3,
) -> dict:
    """Per-module containment-matched precision/recall/F1 in PIXEL space.

    The sibling of ``hotspot_instance_f1`` for the crop-to-module detector on a
    per-module gold set (R1 Permian). It deliberately does NOT use IoU: a
    detection is one *whole-module* box and a GT polygon is one *affected
    module*; with no RTK, sub-module IoU is precision we do not have, and the
    measured median detection covers ~29% of a module — so an IoU>=0.3 rule
    would reject up to half of correct matches by construction. Instead a pair
    matches when their overlap covers >= ``containment_frac`` of the smaller
    polygon (one module contained in / coincident with the other). Matching is
    one-to-one and optimal over the overlap area, so two boxes on one module
    cannot both score (collapse-per-module).

    Pixel space is mandatory here: this flight has 1-3 m no-RTK GPS error
    (~68 px), far larger than a module, so a WGS84 match would be smeared by an
    error bigger than the objects. Both ``pred_polys`` and ``gt_polys`` are
    shapely polygons in the same frame's pixel coordinates.
    """
    n_pred, n_gt = len(pred_polys), len(gt_polys)
    if n_pred == 0 and n_gt == 0:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0,
                "matched": 0, "unmatched_pred": 0, "unmatched_gt": 0}
    if n_pred == 0:
        return {"precision": 1.0, "recall": 0.0, "f1": 0.0,
                "matched": 0, "unmatched_pred": 0, "unmatched_gt": n_gt}
    if n_gt == 0:
        return {"precision": 0.0, "recall": 1.0, "f1": 0.0,
                "matched": 0, "unmatched_pred": n_pred, "unmatched_gt": 0}

    overlap = np.zeros((n_pred, n_gt), dtype=np.float64)   # containment fraction
    area = np.zeros((n_pred, n_gt), dtype=np.float64)      # raw intersection area
    for i, pp in enumerate(pred_polys):
        for j, gp in enumerate(gt_polys):
            if pp.is_empty or gp.is_empty or not pp.intersects(gp):
                continue
            inter = pp.intersection(gp).area
            denom = min(pp.area, gp.area)
            area[i, j] = inter
            overlap[i, j] = inter / denom if denom > 0 else 0.0

    # Optimal one-to-one over intersection area; a pair counts only if it also
    # clears the containment fraction (Hungarian maximises area, the frac gates).
    row_idx, col_idx = linear_sum_assignment(-area)
    matched = 0
    matched_pred: set[int] = set()
    matched_gt: set[int] = set()
    for r, c in zip(row_idx, col_idx):
        if overlap[r, c] >= containment_frac:
            matched += 1
            matched_pred.add(int(r))
            matched_gt.add(int(c))

    tp = matched
    fp = n_pred - len(matched_pred)
    fn = n_gt - len(matched_gt)
    precision = 1.0 if (tp + fp) == 0 else tp / (tp + fp)
    recall = 1.0 if (tp + fn) == 0 else tp / (tp + fn)
    f1 = 0.0 if (precision + recall) == 0 else (2 * precision * recall) / (precision + recall)
    return {"precision": float(precision), "recall": float(recall), "f1": float(f1),
            "matched": int(matched), "unmatched_pred": int(fp), "unmatched_gt": int(fn)}


# --------------------------------------------------------------------------- #
# ΔT estimation error                                                          #
# --------------------------------------------------------------------------- #


def delta_t_mae(
    pred_deltas: Iterable[Optional[float]],
    gt_deltas: Iterable[Optional[float]],
) -> dict:
    """Mean absolute error on the ΔT field across matched detection pairs.

    ΔT is the load-bearing input to ``tnv/classify.py``; this metric is what
    we tune against IRSAD-like benchmarks for severity-tier correctness.

    Pairs where either side is ``None`` are skipped (counted in
    ``n_skipped``). Returns ``{"mae", "rmse", "n_compared", "n_skipped"}``.
    """
    pred_list = list(pred_deltas)
    gt_list = list(gt_deltas)
    if len(pred_list) != len(gt_list):
        raise ValueError(
            f"delta_t_mae: length mismatch pred={len(pred_list)} "
            f"gt={len(gt_list)}"
        )

    errors: list[float] = []
    n_skipped = 0
    for p, g in zip(pred_list, gt_list):
        if p is None or g is None:
            n_skipped += 1
            continue
        errors.append(float(p) - float(g))

    if not errors:
        return {
            "mae": float("nan"),
            "rmse": float("nan"),
            "n_compared": 0,
            "n_skipped": int(n_skipped),
        }
    arr = np.array(errors, dtype=np.float64)
    return {
        "mae": float(np.mean(np.abs(arr))),
        "rmse": float(np.sqrt(np.mean(arr ** 2))),
        "n_compared": int(arr.size),
        "n_skipped": int(n_skipped),
    }


# --------------------------------------------------------------------------- #
# Detection latency                                                            #
# --------------------------------------------------------------------------- #


def detection_latency_histogram(events: list[dict]) -> dict:
    """Latency percentiles for capture-to-emit on detection events.

    Each event must carry ``capture_ts`` and ``emit_ts`` as either numeric
    seconds-since-epoch or ``datetime`` objects. Returns p50 / p90 / p99 in
    seconds, plus ``n`` (number of events considered).
    """
    deltas: list[float] = []
    for e in events:
        cap = e.get("capture_ts")
        emit = e.get("emit_ts")
        if cap is None or emit is None:
            continue
        if hasattr(cap, "timestamp"):
            cap = cap.timestamp()
        if hasattr(emit, "timestamp"):
            emit = emit.timestamp()
        deltas.append(float(emit) - float(cap))

    if not deltas:
        return {"p50": float("nan"), "p90": float("nan"), "p99": float("nan"), "n": 0}
    arr = np.array(deltas, dtype=np.float64)
    return {
        "p50": float(np.percentile(arr, 50)),
        "p90": float(np.percentile(arr, 90)),
        "p99": float(np.percentile(arr, 99)),
        "n": int(arr.size),
    }


__all__ = [
    "iou",
    "pixel_precision_recall",
    "hotspot_instance_f1",
    "pixel_containment_prf",
    "delta_t_mae",
    "detection_latency_histogram",
]
