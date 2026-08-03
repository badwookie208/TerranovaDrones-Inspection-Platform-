from __future__ import annotations

"""
`estimate_row_period_px` — measuring the module period from the row itself.

The pipeline infers module pitch from the row's measured DEPTH times the module aspect
ratio (`derive_pitch_px`), so it inherits any error in the mask's extent. On block 072
that derived pitch runs ~12% above the period actually present in the imagery, in the
same direction on every row, and over a 20 m row the accumulated drift reaches ~1.2 m —
which is why crops land on the wrong module and 9 of 11 confirmed bad diodes produce no
detection at all.

This estimator reads the period off the row's own intensity profile instead. It is NOT
wired in yet; it ships with the measurement harness so it is under test before it is
allowed to move a single crop.

The tests pin the two properties that matter:

* it RECOVERS a known period, including one that differs from the expected value — the
  whole point is disagreeing with `derive_pitch_px` when the imagery disagrees;
* it DECLINES rather than guessing on a profile with no period. A confidently wrong
  period mis-slices every module in the row, so silence has to be an available answer.
"""

import numpy as np
import pytest

from ml.inference.solar.thermal.module_crops import estimate_row_period_px


def _square_profile(period, n_periods=12, duty=0.18, amp=1.0):
    """A row: bright module, dark inter-module gap, repeated."""
    gap = max(1, int(round(period * duty)))
    unit = np.concatenate([np.zeros(gap), np.full(int(round(period)) - gap, amp)])
    return np.tile(unit, n_periods).astype(float)


@pytest.mark.parametrize("period", [28, 34, 37, 45])
def test_recovers_a_known_period(period):
    got, conf = estimate_row_period_px(_square_profile(period), expected_px=period)
    assert got is not None
    assert abs(got - period) <= 1.0, f"recovered {got} for a true period of {period}"
    assert conf > 0.25, "real rows measured 0.169-0.836; noise 0.08-0.16"


def test_recovers_a_period_that_DISAGREES_with_the_expected_value():
    """The reason this exists: block 072's imagery says ~33 px where the code says 37.5.

    An estimator that merely echoed `expected_px` would look correct on every test and
    fix nothing.
    """
    got, _conf = estimate_row_period_px(_square_profile(33), expected_px=37.5)
    assert got is not None and abs(got - 33) <= 1.5, got


def test_flat_profile_declines_instead_of_guessing():
    got, conf = estimate_row_period_px(np.full(400, 55.0), expected_px=37.5)
    assert got is None and conf == 0.0


@pytest.mark.parametrize("seed", range(6))
def test_pure_noise_is_not_reported_as_confident(seed):
    """The first confidence metric FAILED this and it is why the metric changed.

    peak-over-mean-in-window scored noise 2.2-3.9 and real rows 3.4-3.7 -- overlapping,
    so it would have accepted noise as a confident period. Absolute peak height
    separates: noise 0.08-0.16, real rows 0.169-0.836.
    """
    rng = np.random.default_rng(seed)
    _got, conf = estimate_row_period_px(rng.normal(size=400), expected_px=37.5)
    assert conf < 0.25, f"noise scored {conf:.3f}; real rows sit above 0.25"


def test_too_short_a_profile_declines():
    assert estimate_row_period_px(np.arange(5.0), expected_px=37.5) == (None, 0.0)


def test_non_finite_input_declines():
    p = _square_profile(34)
    p[10] = np.nan
    assert estimate_row_period_px(p, expected_px=34) == (None, 0.0)


def test_search_window_prevents_locking_onto_a_harmonic():
    """Autocorrelation also peaks at 2x the period; the bound must exclude it."""
    got, _ = estimate_row_period_px(_square_profile(34), expected_px=34)
    assert got is not None and got < 1.6 * 34


def test_estimator_is_not_wired_in_yet():
    """PR-0 is a scoreboard: nothing may move a crop until PR-1 does it deliberately."""
    import inspect

    from ml.inference.solar.thermal import module_crops

    src = inspect.getsource(module_crops.module_crops_from_mask)
    for fn in ("estimate_row_period_px", "estimate_row_phase_px"):
        assert fn not in src, (
            f"{fn} is wired into subdivision. Measured 2026-08-02: the crops are "
            "already within 0.25 m of the marked fault and 100% panel, so there is no "
            "alignment problem to fix — the 1.66 m that motivated one was a lat/lon "
            "projection artifact in the measurement. Wiring this in needs new evidence "
            "and its own A/B."
        )
