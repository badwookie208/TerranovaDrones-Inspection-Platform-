"""A computed range must not be reported as a point estimate.

`affected_module_count` comes from `UniformAnomaly.n_distinct_modules`, whose
own docstring says it is "a LOWER BOUND, deliberately" -- a fault larger than one
frame footprint (~21 x 17 m) cannot fit in a single frame, so the count FLOORS
OUT. The floor is the right number to COMPUTE (understating is the safe
direction, and the per-frame count is exact by construction). It is the wrong
number to QUOTE ALONE.

Measured on block 072, the only site where circuits are confirmed open with a
clamp meter:

    headline                     "Estimated annual revenue loss $9,555"
    annual_revenue_loss_usd_max   87,040      <- same dict, never said
    has_loss_range                True
    two confirmed LBDs            ~1,622 modules vs 712 delivered

A 9x range, computed and stored and not stated. A reader takes a single figure
as the estimate rather than as the bottom of one.
"""
from __future__ import annotations

import pytest

from tnv.production_loss import LossModel, summarize


def _model() -> LossModel:
    return LossModel(module_w_dc=400.0, specific_yield_kwh_per_kw=1820.0,
                     tariff_usd_per_kwh=0.035)


class _A:
    """Minimal ClassifiedAnomaly stand-in."""
    def __init__(self, n, n_max=None):
        self.class_slug = "module_outage"
        self.class_name = "Module outage"
        self.severity = "High"
        self.priority = "P0"
        self.delta_t_c = 5.0
        self.affected_module_count = n
        self.affected_module_count_max = n_max
        self.kw_affected = 0.4 * n
        self.kw_affected_max = 0.4 * n_max if n_max else None
        self.annual_loss_usd = 25.48 * n
        self.annual_loss_usd_max = 25.48 * n_max if n_max else 0.0
        self.recommended_action = "x"


def _headline(anoms):
    return summarize(anoms, _model(), inspection_complete=True,
                     coverage={"withheld_count": 0,
                               "not_screened_classes": []})["headline"]


def test_a_range_is_stated_not_just_the_floor():
    """🔴 The block-072 case: floor 62, max 1620."""
    h = _headline([_A(62, 1620)])
    assert " to $" in h, "the headline states only the floor"


def test_the_floor_is_named_as_a_floor():
    """A number a reader will quote must say what kind of number it is."""
    h = _headline([_A(62, 1620)])
    assert "FLOOR" in h


def test_no_range_no_clutter():
    """A fault that fits in one frame has an exact count; do not manufacture
    uncertainty for it."""
    h = _headline([_A(11, None)])
    assert " to $" not in h and "FLOOR" not in h


def test_a_max_equal_to_the_floor_is_not_a_range():
    """`total_annual_usd_max` is clamped upward, so max == floor is the
    no-information case and must read as a point estimate."""
    h = _headline([_A(20, 20)])
    assert " to $" not in h


def test_both_ends_appear_and_in_the_right_order():
    h = _headline([_A(62, 1620)])
    lo = h.index("$" + format(round(25.48 * 62), ","))
    hi = h.index("$" + format(round(25.48 * 1620), ","))
    assert lo < hi, "the range runs backwards in the sentence"


def test_the_range_survives_alongside_the_monitor_clause():
    """Both are appended to the same sentence; neither may eat the other."""
    h = _headline([_A(62, 1620)])
    assert "tariff" in h and " to $" in h
