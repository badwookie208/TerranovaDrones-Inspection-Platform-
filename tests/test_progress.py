from __future__ import annotations

"""Progress + ETA for the long detect stage.

Detect runs 1,300-2,000 frames for ~an hour and, until now, said "starting" and then
nothing — an operator could not tell a slow run from a hung one.

The estimate is deliberately a ROLLING one. Frame cost varies by a large factor within
a single flight (a bare-desert transit frame exits early; a frame with ~60 modules runs
the crop-to-module head on each), so a total-elapsed average lags whenever the terrain
changes. These tests pin that behaviour, because "it lags" is exactly the kind of thing
that looks fine in a demo and misleads in the field.
"""

import pytest

from tnv.progress import RollingETA, format_eta, render_bar


def _run(eta: RollingETA, deltas, t0: float = 1000.0) -> float:
    t = t0
    eta.tick(t)                       # first frame establishes the clock only
    for d in deltas:
        t += d
        eta.tick(t)
    return t


def test_no_estimate_until_there_is_a_basis():
    """🔴 '0 min left' on frame one is worse than no estimate."""
    eta = RollingETA(total=100)
    assert eta.eta_s is None
    assert format_eta(eta.eta_s) == "estimating..."

    eta.tick(1000.0)                  # one frame: still nothing timed
    assert eta.eta_s is None


def test_a_steady_run_estimates_correctly():
    eta = RollingETA(total=100)
    _run(eta, [2.0] * 9)              # 10 frames done, 2 s each

    assert eta.done == 10
    assert eta.remaining == 90
    assert eta.rate_per_s == pytest.approx(0.5)
    assert eta.eta_s == pytest.approx(180.0)      # 90 frames / 0.5 per s


def test_the_rolling_window_follows_a_slowdown():
    """🔴 THE POINT. The aircraft moves from bare desert onto dense array: frames get
    5x more expensive. The estimate must follow, not average the cheap section in."""
    eta = RollingETA(total=200, window=10)
    _run(eta, [0.5] * 40)             # cheap section
    fast_eta = eta.eta_s
    _run(eta, [2.5] * 15, t0=eta._last_t)   # dense section

    assert fast_eta is not None
    assert eta.eta_s is not None
    # A whole-run average would still be dominated by the 40 cheap frames.
    whole_run_rate = eta.done / (2.5 * 15 + 0.5 * 40)
    assert eta.rate_per_s < whole_run_rate * 0.75, (
        "the estimate is still averaging in the cheap section it has left behind")


def test_the_window_is_bounded():
    """Memory and responsiveness both depend on it not growing with the run."""
    eta = RollingETA(total=10_000, window=10)
    _run(eta, [1.0] * 500)

    assert len(eta._window) == 10


def test_a_backwards_clock_cannot_produce_a_wild_estimate():
    """Non-positive deltas are dropped rather than dividing by ~zero."""
    eta = RollingETA(total=100)
    eta.tick(1000.0)
    eta.tick(999.0)                   # clock went backwards
    eta.tick(999.0)                   # and repeated

    assert eta.eta_s is None or eta.eta_s >= 0


def test_remaining_never_goes_negative():
    eta = RollingETA(total=3)
    _run(eta, [1.0] * 9)              # more ticks than total

    assert eta.remaining == 0
    assert eta.eta_s == 0 or eta.eta_s == pytest.approx(0.0)


@pytest.mark.parametrize("secs,expected", [
    (None, "estimating..."),
    (12, "<1 min left"),
    (90, "~2 min left"),
    (3120, "~52 min left"),
    (7200, "~2h left"),
    (7860, "~2h 11m left"),
])
def test_format_is_rounded_to_the_minute(secs, expected):
    """Never to the second: this is an extrapolation from a varying rate, and
    second-level precision would imply a certainty it does not have."""
    assert format_eta(secs) == expected


def test_the_bar_reads_at_a_glance():
    line = render_bar(312, 1455, 3120.0)

    assert "312/1455" in line
    assert "21%" in line
    assert "~52 min left" in line
    assert line.startswith("[") and "#" in line and "-" in line


def test_one_hundred_percent_means_finished():
    """🔴 Found by previewing the real shape, not by review: a ROUNDED percentage
    reads '100%' on the second-to-last frame of a 1,455-frame flight. An operator who
    walks away on that comes back to a run that was still going."""
    assert " 99%" in render_bar(1454, 1455, 30.0)
    assert "100%" in render_bar(1455, 1455, 0.0)
    # And the bar graphic has to agree with the number sitting next to it.
    assert "-" in render_bar(1454, 1455, 30.0), "a full bar at 99% says finished"
    assert "-" not in render_bar(1455, 1455, 0.0)


def test_the_bar_handles_the_edges():
    assert "  0%" in render_bar(0, 100, None)
    assert "100%" in render_bar(100, 100, 0.0)
    # An unknown total must not crash or claim a percentage it cannot know.
    assert "?%" in render_bar(7, 0, None)
    # Overshoot is clamped rather than printing 140%.
    assert "100%" in render_bar(140, 100, 0.0)
