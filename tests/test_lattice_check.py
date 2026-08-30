"""The lattice self-check: does the imagery agree with the declared module?

🔴 WHY. Nothing ever compared a computed length against a known one, so a ~11%
GSD error survived six weeks and made `module_width_m` 12.8% wrong. Once a site
names its module, the module lattice is a ruler in every frame.

These tests pin the three properties that make the check trustworthy: it fires
on the error it was built for, it REFUSES to make a claim on thin data rather
than reporting agreement, and both of its gates are load-bearing.
"""
from __future__ import annotations

import numpy as np
import pytest

from tnv.lattice_check import (
    MATERIAL_DISCREPANCY,
    MIN_ROWS,
    MIN_Z,
    assess_lattice,
)


def _rows(factor: float, n: int = 200, scatter: float = 0.01, seed: int = 1):
    """*n* rows whose measured pitch sits *factor* off the expectation."""
    rng = np.random.default_rng(seed)
    expected = np.full(n, 37.0)
    measured = expected * factor * (1.0 + rng.normal(0, scatter, n))
    return measured, expected


# --------------------------------------------------------------------------
# 1. it fires on the error it exists for, and stays quiet otherwise
# --------------------------------------------------------------------------
def test_it_catches_the_error_it_was_built_for():
    """The 2026-08-11 sortie ran ~11-12% high on all three of its flights."""
    r = assess_lattice(*_rows(1.12))
    assert r is not None and r.disagrees
    assert r.factor == pytest.approx(1.12, abs=0.01)
    assert "disagrees" in r.message
    assert "gsd_calibration" in r.message, (
        "the operator needs to be told what would reconcile them")


def test_a_flight_that_agrees_is_quiet():
    r = assess_lattice(*_rows(1.005))
    assert r is not None and not r.disagrees
    assert "agree" in r.message


def test_the_direction_of_the_error_does_not_matter():
    """A GSD that is too SMALL is just as wrong as one too large."""
    r = assess_lattice(*_rows(0.88))
    assert r is not None and r.disagrees
    assert r.factor == pytest.approx(0.88, abs=0.01)


# --------------------------------------------------------------------------
# 2. ⭐ absent must not read as agreement
# --------------------------------------------------------------------------
def test_thin_data_yields_NO_VERDICT_not_agreement():
    """A handful of rows can produce any median. `None` means "no claim"; if
    this returned a passing check it would be the failure path producing the
    value that means fine — the platform's signature defect."""
    measured, expected = _rows(1.12, n=MIN_ROWS - 1)
    assert assess_lattice(measured, expected) is None


def test_an_empty_run_yields_no_verdict():
    assert assess_lattice([], []) is None


def test_rows_that_cannot_be_measured_are_dropped_not_counted():
    measured, expected = _rows(1.12, n=200)
    measured = measured.copy()
    measured[:100] = np.nan
    measured[100:150] = 0.0
    r = assess_lattice(measured, expected)
    assert r is not None
    assert r.n_rows == 50, "unusable rows must not inflate the row count"


# --------------------------------------------------------------------------
# 3. both gates are load-bearing, and they do DIFFERENT jobs
# --------------------------------------------------------------------------
def test_a_discrepancy_the_ROWS_DO_NOT_SUPPORT_does_not_warn():
    """⭐ The z gate's real envelope, measured rather than assumed.

    ⚠️ It is NARROWER than it looks. The bootstrap SE of a median falls as
    1/sqrt(n), so at 355 rows even a scatter of 0.9 still yields z = 4.1 and
    warns — measured 2026-08-30 while writing this test, against my own
    expectation that it would be suppressed.

    Where z actually binds is a MODEST discrepancy that the rows disagree about,
    on a smallish sample: the case where a median lands above the floor by luck.
    That is the case pinned here.
    """
    rng = np.random.default_rng(3)
    expected = np.full(60, 37.0)
    measured = expected * rng.normal(1.08, 0.6, 60)
    r = assess_lattice(measured, expected)
    assert r is not None
    assert abs(r.factor - 1.0) > MATERIAL_DISCREPANCY or r.z < MIN_Z
    assert not r.disagrees, (
        "the rows disagree far too much to support a claim about the GSD")


def test_a_tiny_but_HIGHLY_significant_discrepancy_does_not_warn():
    """⭐ The floor's job. Over hundreds of rows a 1% offset is statistically
    overwhelming and operationally meaningless — and the estimator itself reads
    ~1.4% low by construction, so a purely statistical test would warn on every
    flight forever."""
    r = assess_lattice(*_rows(1.014, n=500, scatter=0.005))
    assert r is not None
    assert r.z > MIN_Z, "this should be statistically clear-cut"
    assert not r.disagrees, "yet it is below the effect-size floor"


def test_the_floor_is_where_it_says_it_is():
    just_under = assess_lattice(*_rows(1.0 + MATERIAL_DISCREPANCY * 0.8,
                                       n=400, scatter=0.005))
    just_over = assess_lattice(*_rows(1.0 + MATERIAL_DISCREPANCY * 1.5,
                                      n=400, scatter=0.005))
    assert not just_under.disagrees
    assert just_over.disagrees


# --------------------------------------------------------------------------
# 4. the API refuses to average across a climb
# --------------------------------------------------------------------------
def test_expected_must_be_PER_ROW_not_a_scalar():
    """`expected_px` varies with altitude. A single scalar would silently
    average across a climb — flight 006 spanned 17-30 m."""
    with pytest.raises(ValueError, match="per-row"):
        assess_lattice([37.0] * 100, [37.0])


def test_a_flight_that_changes_altitude_is_handled_row_by_row():
    """Same physical factor at every altitude must read as one factor."""
    rng = np.random.default_rng(5)
    expected = rng.uniform(25.0, 50.0, 300)      # a climb
    measured = expected * 1.11
    r = assess_lattice(measured, expected)
    assert r.factor == pytest.approx(1.11, abs=0.005)
    assert r.disagrees


# --------------------------------------------------------------------------
# 5. it reports a remedy but never applies one
# --------------------------------------------------------------------------
def test_the_suggested_calibration_is_reported_and_is_the_reciprocal():
    r = assess_lattice(*_rows(1.12))
    assert r.suggested_gsd_calibration == pytest.approx(1.0 / r.factor)
    assert r.suggested_gsd_calibration == pytest.approx(0.893, abs=0.01)


def test_the_verdict_is_reproducible():
    """An audit line that changes between identical runs is not evidence."""
    a, b = _rows(1.09, seed=11)
    assert assess_lattice(a, b).as_dict() == assess_lattice(a, b).as_dict()


def test_as_dict_carries_every_number_the_operator_needs():
    d = assess_lattice(*_rows(1.12)).as_dict()
    assert set(d) >= {"factor", "standard_error", "z", "n_rows", "disagrees",
                      "suggested_gsd_calibration", "message"}


# --------------------------------------------------------------------------
# 6. ⭐ IT IS ACTUALLY CALLED
#
# This module already carries one estimator that "exists, is exported, is
# tested, and is called NOWHERE in production" (estimate_row_phase_px). A
# self-check nobody runs is worth nothing, so the wiring is pinned here.
# --------------------------------------------------------------------------
def test_the_frame_detector_collects_samples_into_the_sink():
    """`_detect_per_module` must offer and populate `lattice_sink`."""
    import importlib
    import inspect

    # NB: `from ml.inference.solar.thermal import detect` binds the FUNCTION,
    # which the package re-exports and which shadows the module of the same
    # name. Import the module explicitly.
    md = importlib.import_module("ml.inference.solar.thermal.detect")

    sig = inspect.signature(md._detect_per_module)
    assert "lattice_sink" in sig.parameters, (
        "the frame detector no longer accepts a lattice sink, so nothing "
        "collects the self-check's raw material")
    src = inspect.getsource(md._detect_per_module)
    assert "measure_row_periods(" in src and "lattice_sink.extend(" in src, (
        "the sink is accepted but never filled")


def test_the_run_creates_the_sink_passes_it_and_summarises_it():
    import inspect

    from tnv import detect as td

    src = inspect.getsource(td)
    assert "lattice_sink=lattice_samples" in src, (
        "the run does not pass its sink to the detector")
    assert '"lattice_check": _summarize_lattice(' in src, (
        "the collected samples never reach the run summary")
    assert "_gsd_calibration_from_cfg(cfg))" in src, (
        "the summary is built without the calibration, so factor_raw cannot be "
        "computed and a corrected site hides its altitude-reference error")


def test_the_run_summary_reports_no_verdict_rather_than_agreement():
    """🔑 The whole point. A run with nothing to measure must not render as a
    passing check."""
    from tnv.detect import _summarize_lattice

    assert _summarize_lattice([]) is None
    assert _summarize_lattice([(37.0, 33.0)] * (MIN_ROWS - 1)) is None


def test_the_run_summary_carries_the_verdict_when_there_is_one():
    from tnv.detect import _summarize_lattice

    bad = _summarize_lattice([(37.0, 33.0)] * 200)
    assert bad is not None and bad["disagrees"] is True
    assert bad["suggested_gsd_calibration"] == pytest.approx(0.892, abs=0.005)

    good = _summarize_lattice([(37.0, 37.1)] * 200)
    assert good is not None and good["disagrees"] is False


def test_measuring_a_frame_with_no_gsd_yields_nothing_not_a_guess():
    from ml.inference.solar.thermal.module_crops import measure_row_periods

    blank = np.zeros((64, 64), dtype=np.uint8)
    assert measure_row_periods(blank, blank.astype(float), None) == []
    assert measure_row_periods(blank, blank.astype(float), 0.03) == []


# --------------------------------------------------------------------------
# 7. ⭐ factor_raw — the altitude reference stays auditable after correction
#
# On the site a calibration was FITTED to, `factor` equals 1 by construction,
# so a quiet check there is not independent evidence that the barometric zero
# is good. factor_raw divides the calibration back out and keeps reporting it.
# --------------------------------------------------------------------------
def test_a_calibrated_site_still_reports_its_raw_altitude_error():
    from tnv.detect import _summarize_lattice

    # block 087 as it now runs: expected computed with the calibrated gsd
    r = _summarize_lattice([(37.63, 37.49)] * 200, 0.894)
    assert r["disagrees"] is False, "the correction is holding, so no disagreement"
    assert r["factor_raw"] == pytest.approx(1.123, abs=0.01), (
        "the ~12% altitude-reference error was absorbed by the calibration and "
        "is no longer visible anywhere")
    assert r["raw_altitude_reference_suspect"] is True


def test_a_healthy_site_is_clean_on_both_factors():
    from tnv.detect import _summarize_lattice

    r = _summarize_lattice([(37.63, 37.55)] * 200, 1.0)
    assert r["disagrees"] is False
    assert r["raw_altitude_reference_suspect"] is False
    assert r["factor_raw"] == pytest.approx(r["factor"])


def test_an_uncalibrated_site_reports_no_raw_factor_rather_than_a_fake_one():
    """No calibration means factor IS the raw factor; inventing a second field
    equal to the first would imply an audit that did not happen."""
    from tnv.detect import _summarize_lattice

    r = _summarize_lattice([(37.63, 33.52)] * 200)
    assert "factor_raw" not in r and "raw_altitude_reference_suspect" not in r


def test_a_wrong_calibration_still_trips_the_main_check():
    """⭐ Refutes the review claim that the check goes quiet on a bad
    calibration. Measured: over- and under-correction both land outside the
    floor, because the measured pitch in PIXELS is fixed by the image."""
    from tnv.lattice_check import assess_lattice

    measured, expected_true = 37.63, 37.49          # correctly calibrated
    for bad_cal, truth in ((0.80, 0.894), (0.95, 0.894)):
        scale = bad_cal / truth
        r = assess_lattice([measured] * 200, [expected_true / scale] * 200)
        assert r.disagrees, f"calibration {bad_cal} should not have passed"
