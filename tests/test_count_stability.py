"""Tests for :mod:`tnv.count_stability`.

Two disciplines worth stating, because both are easy to lose:

* **This module must not gate.** A test pins that no threshold is applied — the scope
  memo requires a threshold be derived from real runs, and the numbers only start
  accumulating once this ships.
* **An empty run must not report as stable.** Zero anomalies with "±0%" would read as
  a maximally-trustworthy count, which is the opposite of the truth.
"""
from __future__ import annotations

import pytest

from tnv.classify import RawAnomaly, classify
from tnv.cluster import MODULE_WIDTH_M, cluster_anomalies
from tnv.count_stability import (
    NO_RTK_ERROR_BAND_M,
    CountStability,
    assess_count_stability,
    derive_tolerance_band_m,
)


def _anoms(coords, delta_t=12.0):
    raws = [RawAnomaly(id=f"a{i}", lat=la, lon=lo, delta_t_c=delta_t,
                       pattern_hints=["single_cell"])
            for i, (la, lo) in enumerate(coords)]
    return classify(raws)


def _assess(classified, tolerance_m=2.0, basis=None):
    return assess_count_stability(
        classified, tolerance_m=tolerance_m,
        tolerance_basis=basis if basis is not None else {"rtk_status": "no_rtk"},
        cluster_fn=cluster_anomalies)


# --------------------------------------------------------------------------
# Band derivation — never invents an accuracy it wasn't given
# --------------------------------------------------------------------------

def test_non_rtk_uses_the_documented_consumer_gps_band():
    lo, hi, basis = derive_tolerance_band_m(2.0, {"rtk_status": "no_rtk"})
    assert (lo, hi) == NO_RTK_ERROR_BAND_M
    assert basis == "consumer_gps_band"


@pytest.mark.parametrize("basis", [
    None, {}, {"rtk_status": "unknown"}, {"rtk_status": "mixed"},
    {"rtk_status": "rtk"},                                  # RTK but no accuracy sample
    {"rtk_status": "rtk", "aggregate_horizontal_accuracy_m": None},
    {"rtk_status": "rtk", "aggregate_horizontal_accuracy_m": 0},
])
def test_anything_without_a_measured_accuracy_falls_back(basis):
    """Mirrors derive_spatial_tolerance_m: never fabricate an accuracy."""
    lo, hi, b = derive_tolerance_band_m(2.0, basis)
    assert (lo, hi) == NO_RTK_ERROR_BAND_M
    assert b == "consumer_gps_band"


def test_rtk_with_accuracy_uses_a_band_around_the_tolerance():
    lo, hi, basis = derive_tolerance_band_m(
        2.0, {"rtk_status": "rtk", "aggregate_horizontal_accuracy_m": 0.4})
    assert basis == "rtk_accuracy_band"
    assert (lo, hi) == pytest.approx((1.6, 2.4))


def test_rtk_band_never_falls_below_module_width():
    """Below one module width, two detections on the SAME module stop merging."""
    lo, _, _ = derive_tolerance_band_m(
        1.2, {"rtk_status": "rtk", "aggregate_horizontal_accuracy_m": 5.0})
    assert lo == pytest.approx(MODULE_WIDTH_M)


# --------------------------------------------------------------------------
# The statistic
# --------------------------------------------------------------------------

def test_widely_separated_anomalies_are_perfectly_stable():
    """Nothing merges at any tolerance in the band, so the count cannot move."""
    coords = [(32.0 + 0.001 * i, -102.0) for i in range(5)]   # ~111 m apart
    cs = _assess(_anoms(coords))
    assert cs.count_tight == cs.count_loose == 5
    assert cs.band_fraction == 0.0


def test_tightly_packed_anomalies_are_unstable():
    """Spacing inside the band is exactly where merging becomes tolerance-dependent."""
    coords = [(32.0 + 0.000018 * i, -102.0) for i in range(8)]   # ~2 m apart
    cs = _assess(_anoms(coords))
    assert cs.count_tight > cs.count_loose
    assert cs.band_fraction > 0.0


def test_tighter_tolerance_never_yields_fewer_clusters():
    """Monotonicity — a looser tolerance can only merge more."""
    coords = [(32.0 + 0.00002 * i, -102.0) for i in range(10)]
    cs = _assess(_anoms(coords))
    assert cs.count_tight >= cs.count_at_tolerance >= cs.count_loose


def test_empty_run_returns_none_not_a_stable_zero():
    """🔴 '0 findings, ±0%' would read as a maximally trustworthy count."""
    assert assess_count_stability([], tolerance_m=2.0) is None


def test_single_anomaly_is_stable_and_reported():
    cs = _assess(_anoms([(32.0, -102.0)]))
    assert cs.count_at_tolerance == 1
    assert cs.band_fraction == 0.0


# --------------------------------------------------------------------------
# The human-facing phrasing — checked on its ARITHMETIC, not its punctuation
# --------------------------------------------------------------------------

#: Block 072 segment 1, measured 2026-08-06 over 4,957 classified anomalies. The
#: midpoint (1455) is nowhere near the count actually in use (1184), which is the
#: whole reason this phrasing states a range instead of a ±.
BLOCK_072_SEG1 = CountStability(
    tolerance_m=2.0, band_low_m=1.0, band_high_m=3.0,
    count_tight=2257, count_at_tolerance=1184, count_loose=653,
    band_fraction=1.102405498281787, basis="consumer_gps_band",
)


def test_reportable_quotes_the_measured_range_and_the_count_in_use():
    text = BLOCK_072_SEG1.reportable

    assert "653-2257 findings" in text
    assert "1-3 m dedup tolerance" in text
    assert "1184 at the 2 m tolerance used" in text


def test_reportable_never_quotes_a_plus_minus():
    """🔴 THE BUG THIS REPLACES. The old phrasing read '1184 findings (±110%)':

      * ± of a FULL-WIDTH spread, doubling the stated uncertainty (the honest half is
        55%), and
      * a percentage computed against the midpoint 1455 but printed against 1184, so
        a reader reconstructing the interval gets 530-1838 — a range that was never
        measured, and that excludes the true tight end of 2257.

    The predecessor test asserted only that the string contained "±", so it passed on
    both errors. Asserting the ± is ABSENT is what keeps it from coming back.
    """
    text = BLOCK_072_SEG1.reportable

    assert "±" not in text
    assert "%" not in text
    # And specifically not the two numbers the broken form produced.
    assert "110" not in text and "55" not in text


def test_reportable_does_not_print_a_range_when_there_is_none():
    """A stable run should read as one number, not '155-155 findings'."""
    stable = CountStability(
        tolerance_m=2.0, band_low_m=1.0, band_high_m=3.0,
        count_tight=155, count_at_tolerance=155, count_loose=155,
        band_fraction=0.0, basis="consumer_gps_band",
    )

    assert stable.reportable == "155 findings"


def test_band_fraction_stays_a_full_width_spread_over_the_midpoint():
    """🔴 The stored definition is load-bearing and must NOT drift.

    ``band_fraction`` is already persisted in shipped ``summary.json`` files. Quietly
    redefining it (to a half-width, say, or over ``count_at_tolerance``) would leave
    old and new runs incomparable with nothing marking the change. The phrasing above
    was fixed instead, precisely so this number could stay put.
    """
    cs = BLOCK_072_SEG1
    midpoint = (cs.count_tight + cs.count_loose) / 2.0

    assert cs.band_fraction == pytest.approx(
        abs(cs.count_tight - cs.count_loose) / midpoint)
    assert midpoint != cs.count_at_tolerance, (
        "this fixture exists to pin the midpoint-vs-count-in-use gap; a fixture where "
        "they coincide would let the old bug pass"
    )


def test_measurements_are_independent_of_each_other():
    """cluster_anomalies stamps cluster_id in place; a leaked stamp would correlate
    the three measurements this statistic depends on being independent."""
    classified = _anoms([(32.0 + 0.00002 * i, -102.0) for i in range(6)])
    first = _assess(classified)
    second = _assess(classified)          # same objects, run again
    assert first == second


def test_to_dict_is_json_friendly():
    import json
    cs = _assess(_anoms([(32.0, -102.0), (32.001, -102.0)]))
    json.dumps(cs.to_dict())              # must not raise
    assert set(cs.to_dict()) >= {"tolerance_m", "band_low_m", "band_high_m",
                                 "count_tight", "count_at_tolerance", "count_loose",
                                 "band_fraction", "basis"}


# --------------------------------------------------------------------------
# It must NOT gate
# --------------------------------------------------------------------------

def test_module_applies_no_threshold_and_returns_no_verdict():
    """🔴 Reporting only, by design.

    The threshold must be derived from real runs, and those numbers only start
    accumulating once this ships. A pass/fail here would be choosing the answer
    before seeing the data.
    """
    cs = _assess(_anoms([(32.0 + 0.00002 * i, -102.0) for i in range(8)]))
    fields = set(cs.to_dict())
    assert not fields & {"publishable", "ok", "passed", "blocked", "threshold"}
    assert not hasattr(cs, "is_stable")


def test_module_defines_no_threshold_constant():
    """Guards against a threshold quietly appearing without the derivation.

    Checks module ATTRIBUTES, not source text — the docstring necessarily discusses
    thresholds at length, and a substring scan would fire on its own prose.
    """
    import tnv.count_stability as mod
    offenders = [
        n for n in dir(mod)
        if not n.startswith("__")
        and any(w in n.upper() for w in ("THRESHOLD", "MAX_SWING", "LIMIT"))
    ]
    assert not offenders, f"a threshold constant appeared without a derivation: {offenders}"
