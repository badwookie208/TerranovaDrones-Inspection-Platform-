from __future__ import annotations

"""
Reference metrics for electrical-substation inspection evaluation.

All implementations are real (no TODO bodies) because they back the
benchmark runs against the IEEE PES Substation Inspection benchmarks.
Numerical values must be reproducible across machines.

Metrics provided
----------------
- ``component_classification_accuracy``: per-class precision/recall and
  macro F1 over the 10-way component class set.
- ``anomaly_f1``: Hungarian-matched instance F1 over WGS84 polygons (used
  for thermal-anomaly, corona, and vegetation heads alike).
- ``neta_tier_confusion_matrix``: 6x6 confusion matrix across NETA tiers
  plus ``None`` (no-tier). Critical for utility customer questionnaires
  — a "major" called "minor" is a different liability than vice-versa.
- ``corona_severity_mae``: MAE on the discharge-intensity field across
  matched corona detection pairs.
"""

from typing import Iterable, Optional, Sequence

import numpy as np
from scipy.optimize import linear_sum_assignment
from shapely.geometry.base import BaseGeometry


# Tier ordering for the NETA confusion matrix. ``None`` is encoded as the
# string ``"none_tier"`` in the matrix index so the JSON serialisation
# survives — the live record carries Python ``None``.
_NETA_TIER_ORDER: tuple[str, ...] = (
    "none_tier",
    "monitor",
    "minor",
    "major",
    "critical",
    "none",   # explicit "below monitor floor" emitted by the bucketing rule
)


# --------------------------------------------------------------------------- #
# Component classification                                                     #
# --------------------------------------------------------------------------- #


def component_classification_accuracy(
    pred_classes: Sequence[str],
    gt_classes: Sequence[str],
) -> dict:
    """Per-class precision / recall + macro F1 over component classes.

    Inputs are equal-length sequences of class-name strings (any string
    is allowed; in practice they will be drawn from
    ``SubstationDetection.component_class``). Classes that appear in
    neither side are omitted.

    Returns ::

        {
          "per_class":   {class_name: {"precision","recall","f1","support"}},
          "macro_f1":    float,
          "micro_accuracy": float,
          "n":           int,
        }
    """
    if len(pred_classes) != len(gt_classes):
        raise ValueError(
            f"component_classification_accuracy: length mismatch "
            f"pred={len(pred_classes)} gt={len(gt_classes)}"
        )
    n = len(pred_classes)
    if n == 0:
        return {
            "per_class": {},
            "macro_f1": float("nan"),
            "micro_accuracy": float("nan"),
            "n": 0,
        }

    labels = sorted(set(pred_classes) | set(gt_classes))
    per_class: dict[str, dict[str, float]] = {}
    f1s: list[float] = []
    correct = 0

    for cls in labels:
        tp = sum(1 for p, g in zip(pred_classes, gt_classes) if p == cls and g == cls)
        fp = sum(1 for p, g in zip(pred_classes, gt_classes) if p == cls and g != cls)
        fn = sum(1 for p, g in zip(pred_classes, gt_classes) if p != cls and g == cls)
        support = sum(1 for g in gt_classes if g == cls)

        precision = 1.0 if (tp + fp) == 0 else tp / (tp + fp)
        recall = 1.0 if (tp + fn) == 0 else tp / (tp + fn)
        f1 = (
            0.0
            if (precision + recall) == 0
            else (2 * precision * recall) / (precision + recall)
        )
        per_class[cls] = {
            "precision": float(precision),
            "recall": float(recall),
            "f1": float(f1),
            "support": int(support),
        }
        # macro F1 weights classes that have GT support
        if support > 0:
            f1s.append(float(f1))

    correct = sum(1 for p, g in zip(pred_classes, gt_classes) if p == g)
    macro_f1 = float(np.mean(f1s)) if f1s else float("nan")
    micro_accuracy = float(correct / n)
    return {
        "per_class": per_class,
        "macro_f1": macro_f1,
        "micro_accuracy": micro_accuracy,
        "n": int(n),
    }


# --------------------------------------------------------------------------- #
# Hungarian-matched anomaly F1                                                  #
# --------------------------------------------------------------------------- #


def _polygon_iou(a: BaseGeometry, b: BaseGeometry) -> float:
    if a.is_empty or b.is_empty:
        return 0.0
    inter = a.intersection(b).area
    union = a.union(b).area
    if union <= 0.0:
        return 0.0
    return float(inter) / float(union)


def anomaly_f1(
    pred_detections: Sequence[BaseGeometry],
    gt_detections: Sequence[BaseGeometry],
    iou_threshold: float = 0.3,
) -> dict:
    """Hungarian-matched instance F1 on WGS84 polygons.

    A predicted polygon is a true positive iff it matches a ground-truth
    polygon at IoU >= ``iou_threshold``. Matching is one-to-one and
    optimal over the cost matrix ``1 - iou`` (linear assignment).
    """
    n_pred = len(pred_detections)
    n_gt = len(gt_detections)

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
    for i, pp in enumerate(pred_detections):
        for j, gp in enumerate(gt_detections):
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
    f1 = (
        0.0
        if (precision + recall) == 0
        else (2 * precision * recall) / (precision + recall)
    )
    return {
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "matched": int(matched),
        "unmatched_pred": int(fp),
        "unmatched_gt": int(fn),
    }


# --------------------------------------------------------------------------- #
# NETA tier confusion matrix                                                    #
# --------------------------------------------------------------------------- #


def neta_tier_confusion_matrix(
    pred_tiers: Sequence[Optional[str]],
    gt_tiers: Sequence[Optional[str]],
) -> dict:
    """6x6 confusion matrix across NETA tiers + ``None``.

    The matrix is keyed by (gt_tier_label, pred_tier_label) where the
    labels are the entries of ``_NETA_TIER_ORDER`` (``None`` is rendered
    as the string ``"none_tier"`` to be JSON-safe).

    Why this metric matters
    -----------------------
    NETA defines an asymmetric cost: a true-critical called "minor" is a
    real-money O&M miss; a true-minor called "critical" wastes a truck
    roll but does not risk equipment damage. Reporting precision/recall
    on a binary "any tier vs none" defeats the point. The confusion
    matrix lets utility customers compute their own asymmetric cost
    function.

    Returns ::

        {
          "labels": list[str],
          "matrix": list[list[int]],     # row=GT, col=Pred
          "n": int,
          "agreement": float,            # fraction of exact matches
        }
    """
    if len(pred_tiers) != len(gt_tiers):
        raise ValueError(
            f"neta_tier_confusion_matrix: length mismatch "
            f"pred={len(pred_tiers)} gt={len(gt_tiers)}"
        )
    labels = list(_NETA_TIER_ORDER)
    idx = {lbl: i for i, lbl in enumerate(labels)}
    matrix = np.zeros((len(labels), len(labels)), dtype=np.int64)

    def _coerce(tier: Optional[str]) -> str:
        if tier is None:
            return "none_tier"
        if tier not in idx:
            # Unknown tier slug — bucket under "none_tier" rather than
            # silently drop. The caller has likely passed an out-of-set
            # value (programming error); we keep it auditable here.
            return "none_tier"
        return tier

    matches = 0
    for p, g in zip(pred_tiers, gt_tiers):
        gi = idx[_coerce(g)]
        pj = idx[_coerce(p)]
        matrix[gi, pj] += 1
        if gi == pj:
            matches += 1

    n = len(pred_tiers)
    agreement = float(matches / n) if n > 0 else float("nan")
    return {
        "labels": labels,
        "matrix": matrix.tolist(),
        "n": int(n),
        "agreement": agreement,
    }


# --------------------------------------------------------------------------- #
# Corona severity MAE                                                           #
# --------------------------------------------------------------------------- #


def corona_severity_mae(
    pred_intensities: Iterable[Optional[float]],
    gt_intensities: Iterable[Optional[float]],
) -> float:
    """Mean absolute error on corona discharge intensities (photons/min).

    Pairs where either side is ``None`` are skipped. Returns ``nan`` when
    no comparable pair exists.

    NOTE: this is a scalar return rather than a dict — the caller can
    wrap into a larger report. The per-pair count + skipped count is
    computed alongside but not surfaced; callers needing those should
    duplicate the loop or call this twice.
    """
    pred_list = list(pred_intensities)
    gt_list = list(gt_intensities)
    if len(pred_list) != len(gt_list):
        raise ValueError(
            f"corona_severity_mae: length mismatch "
            f"pred={len(pred_list)} gt={len(gt_list)}"
        )

    errors: list[float] = []
    for p, g in zip(pred_list, gt_list):
        if p is None or g is None:
            continue
        errors.append(abs(float(p) - float(g)))

    if not errors:
        return float("nan")
    return float(np.mean(errors))


__all__ = [
    "component_classification_accuracy",
    "anomaly_f1",
    "neta_tier_confusion_matrix",
    "corona_severity_mae",
]
