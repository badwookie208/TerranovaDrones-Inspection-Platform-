"""Tests for ``ml.eval.solar.thermal.metrics.pixel_containment_prf``.

The containment matcher is the load-bearing scorer for the R1 Permian gold-set
eval (``ml/eval/solar/thermal/gold_set_pixel_eval.py``). It deliberately is NOT
IoU: with no RTK, sub-module geometry is precision we do not have, so a whole
predicted-module box matches a GT affected-module box when their overlap covers
>= ``containment_frac`` of the smaller polygon. The properties locked here are the
ones the eval's honesty depends on:

* the degenerate empty cases return the documented boundary values,
* a coincident box is a clean match,
* an overlap *below* the containment fraction must NOT match (a near-miss is a
  miss — otherwise precision is inflated for free),
* matching is one-to-one, so two boxes on one module collapse to a single true
  positive (the module is the unit a technician replaces, not the blob), and
* per-class recall is recoverable by filtering GT to a class and re-matching —
  exactly how the harness computes ``recall_by_class``.
"""
from __future__ import annotations

from shapely.geometry import Polygon

from ml.eval.solar.thermal.metrics import pixel_containment_prf


def _box(x0: float, y0: float, x1: float, y1: float) -> Polygon:
    """Axis-aligned rectangle in pixel space."""
    return Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


# --------------------------------------------------------------------------- #
# Degenerate / empty cases                                                     #
# --------------------------------------------------------------------------- #


def test_both_empty_is_vacuously_perfect():
    """No predictions and no GT: nothing to get wrong. Matches the sibling
    ``hotspot_instance_f1`` convention so a clean frame does not read as a miss."""
    out = pixel_containment_prf([], [])
    assert out["precision"] == 1.0
    assert out["recall"] == 1.0
    assert out["f1"] == 1.0
    assert out["matched"] == 0
    assert out["unmatched_pred"] == 0
    assert out["unmatched_gt"] == 0


def test_no_predictions_on_a_defect_frame_is_zero_recall():
    """A clean-precision (no false positives) but zero-recall frame: the detector
    stayed silent where there was a real defect."""
    out = pixel_containment_prf([], [_box(0, 0, 10, 10)])
    assert out["precision"] == 1.0
    assert out["recall"] == 0.0
    assert out["f1"] == 0.0
    assert out["matched"] == 0
    assert out["unmatched_gt"] == 1


def test_predictions_on_a_clean_frame_are_all_false_positives():
    """Flagging modules on a verified-clean frame is pure precision loss."""
    out = pixel_containment_prf([_box(0, 0, 10, 10), _box(20, 20, 30, 30)], [])
    assert out["precision"] == 0.0
    assert out["recall"] == 1.0
    assert out["matched"] == 0
    assert out["unmatched_pred"] == 2


# --------------------------------------------------------------------------- #
# Matching behaviour                                                           #
# --------------------------------------------------------------------------- #


def test_coincident_box_is_a_clean_match():
    """A predicted module box coincident with the GT affected module: overlap is
    100% of the smaller, well over the 0.3 fraction -> one true positive."""
    gt = _box(0, 0, 10, 10)
    pred = _box(0, 0, 10, 10)
    out = pixel_containment_prf([pred], [gt])
    assert out["matched"] == 1
    assert out["precision"] == 1.0
    assert out["recall"] == 1.0
    assert out["f1"] == 1.0
    assert out["unmatched_pred"] == 0
    assert out["unmatched_gt"] == 0


def test_partial_containment_above_fraction_matches():
    """Overlap of 50% of the smaller polygon clears the default 0.3 fraction.

    GT [0,10]x[0,10] (area 100); pred [5,15]x[0,10] (area 100); intersection is
    [5,10]x[0,10] = 50, so overlap = 50/100 = 0.5 >= 0.3.
    """
    out = pixel_containment_prf([_box(5, 0, 15, 10)], [_box(0, 0, 10, 10)])
    assert out["matched"] == 1
    assert out["recall"] == 1.0
    assert out["precision"] == 1.0


def test_near_miss_below_fraction_does_not_match():
    """Overlap below the containment fraction is a MISS, not a match.

    GT [0,10]x[0,10] (area 100); pred [8,18]x[0,10]; intersection [8,10]x[0,10]
    = 20, so overlap = 20/100 = 0.2 < 0.3. Counting it would inflate precision
    for free — exactly the failure the fraction gate exists to prevent.
    """
    out = pixel_containment_prf([_box(8, 0, 18, 10)], [_box(0, 0, 10, 10)])
    assert out["matched"] == 0
    assert out["precision"] == 0.0
    assert out["recall"] == 0.0
    assert out["unmatched_pred"] == 1
    assert out["unmatched_gt"] == 1


def test_custom_fraction_is_honoured():
    """The same 0.2-overlap near-miss matches once the fraction is lowered to 0.2,
    proving the threshold is the gate (and default-0.3 was really rejecting it)."""
    pred, gt = _box(8, 0, 18, 10), _box(0, 0, 10, 10)
    assert pixel_containment_prf([pred], [gt], containment_frac=0.3)["matched"] == 0
    assert pixel_containment_prf([pred], [gt], containment_frac=0.2)["matched"] == 1


def test_two_boxes_on_one_module_collapse_to_one_true_positive():
    """One-to-one matching: two predicted boxes both overlapping a single GT
    module yield ONE true positive and one false positive, never two TPs. The
    module (not the blob) is the unit, so a doubled detection must not double the
    credit or the recall."""
    gt = _box(0, 0, 10, 10)
    pred_a = _box(0, 0, 10, 10)          # coincident
    pred_b = _box(2, 2, 12, 12)          # heavily overlapping the same module
    out = pixel_containment_prf([pred_a, pred_b], [gt])
    assert out["matched"] == 1
    assert out["unmatched_pred"] == 1
    assert out["recall"] == 1.0          # the one module was found
    assert out["precision"] == 0.5       # but one of the two boxes is spurious


def test_optimal_assignment_pairs_each_box_to_its_own_module():
    """With two GT modules and two well-placed predictions, the optimal one-to-one
    assignment matches both — it must not waste both preds on one module."""
    gts = [_box(0, 0, 10, 10), _box(100, 100, 110, 110)]
    preds = [_box(0, 0, 10, 10), _box(100, 100, 110, 110)]
    out = pixel_containment_prf(preds, gts)
    assert out["matched"] == 2
    assert out["precision"] == 1.0
    assert out["recall"] == 1.0


# --------------------------------------------------------------------------- #
# Per-class recall, the way the harness derives it                             #
# --------------------------------------------------------------------------- #


def test_per_class_recall_via_gt_filtering():
    """The harness reports per-class recall by re-running the matcher with GT
    restricted to one class and ALL predictions. This reproduces that: a diode
    module is detected, a single_cell module is missed.

    GT: diode at [0,10]x[0,10] (detected), single_cell at [100,110]x[100,110]
    (no nearby prediction). One prediction, coincident with the diode.
    """
    gt_polys = [_box(0, 0, 10, 10), _box(100, 100, 110, 110)]
    gt_classes = ["diode", "single_cell"]
    preds = [_box(0, 0, 10, 10)]

    diode_gt = [g for g, c in zip(gt_polys, gt_classes) if c == "diode"]
    cell_gt = [g for g, c in zip(gt_polys, gt_classes) if c == "single_cell"]

    diode = pixel_containment_prf(preds, diode_gt)
    cell = pixel_containment_prf(preds, cell_gt)

    assert diode["matched"] == 1 and diode["recall"] == 1.0   # diode found
    assert cell["matched"] == 0 and cell["recall"] == 0.0     # single_cell missed
