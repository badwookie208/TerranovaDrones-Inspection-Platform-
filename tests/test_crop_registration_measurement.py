from __future__ import annotations

"""Tests for the crop-registration pitch measurement (PR-1).

The measurement's job is to be TRUSTWORTHY, not to produce a number, so most of
these pin the ways it must refuse to answer. A tool that reports a period from a
flat signal would have manufactured exactly the confident-but-wrong figure this
whole arc exists to remove.
"""

import math

import numpy as np
import pytest

from ml.eval.solar.thermal.crop_registration import (
    MIN_PROMINENCE,
    directional_profile,
    map_vector,
    measure_frame,
    period_along,
    period_from_profile,
    row_vectors,
    summarize,
)


def _stripes(period: float, angle_deg: float, size: int = 640) -> np.ndarray:
    """Square wave repeating along *angle_deg* with the given period."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    a = math.radians(angle_deg)
    t = x * math.cos(a) + y * math.sin(a)
    return ((np.sin(2 * math.pi * t / period) > 0) * 1.0).astype(np.float32)


class _Crop:
    def __init__(self, cx, cy, row_index, index_in_row):
        self.cx, self.cy = cx, cy
        self.row_index, self.index_in_row = row_index, index_in_row


# --------------------------------------------------------------------------
# The estimator recovers a KNOWN period — otherwise nothing below means anything
# --------------------------------------------------------------------------

@pytest.mark.parametrize("period", [37.0, 90.0])
@pytest.mark.parametrize("angle", [0.0, 20.0, 90.0, -35.0])
def test_a_known_period_is_recovered_at_any_angle(period, angle):
    got = period_along(_stripes(period, angle), (period * math.cos(math.radians(angle)),
                                                 period * math.sin(math.radians(angle))))
    assert got is not None
    assert got == pytest.approx(period, rel=0.03)


def test_the_rotation_sign_is_the_one_that_recovers_the_truth():
    """Pins the sign in `directional_profile`. The opposite sign still returns a
    number — 37.6 against a truth of 37.0 — so this cannot be checked by asking
    whether an answer came back."""
    period, angle = 37.0, 20.0
    img = _stripes(period, angle)
    right = period_from_profile(directional_profile(img, angle), period * 0.55, period * 1.45)
    wrong = period_from_profile(directional_profile(img, -angle), period * 0.55, period * 1.45)
    assert right == pytest.approx(period, rel=0.01)
    assert abs(wrong - period) > abs(right - period)


# --------------------------------------------------------------------------
# It must REFUSE rather than guess
# --------------------------------------------------------------------------

def test_a_flat_profile_yields_no_period():
    """🔴 The failure path must not produce a number. An argmax over a flat
    autocorrelation is always *some* lag, and reporting it would be a confident
    reading of noise.

    (A constant profile is caught earlier, by the all-zero check; the prominence
    floor is what catches the structured-but-aperiodic cases below.)"""
    assert period_from_profile(np.full(2000, 5.0), 20, 80) is None


def test_a_smooth_aperiodic_profile_yields_no_period():
    """🔴 The case the prominence floor exists for: a profile with plenty of
    variation and no period. A bare argmax returns a lag here every time."""
    t = np.arange(4000, dtype=float)
    ramp = t / 400.0 + 3.0 * np.sin(2 * math.pi * t / 1900.0)   # trend, no short period
    assert period_from_profile(ramp, 20, 80) is None


def test_pure_noise_yields_no_period():
    rng = np.random.default_rng(0)
    assert period_from_profile(rng.normal(size=4000), 20, 80) is None


def test_a_profile_too_short_for_two_periods_yields_no_period():
    assert period_from_profile(np.sin(np.arange(60) / 5.0), 20, 50) is None


def test_an_empty_search_window_yields_no_period():
    assert period_from_profile(np.sin(np.arange(4000) / 5.0), 80, 20) is None


def test_a_peak_just_under_the_prominence_floor_is_refused():
    """Pins MIN_PROMINENCE as load-bearing, not decoration."""
    n = 4000
    t = np.arange(n)
    weak = 0.5 * MIN_PROMINENCE * np.sin(2 * math.pi * t / 40.0)
    rng = np.random.default_rng(1)
    assert period_from_profile(weak + rng.normal(scale=1.0, size=n), 25, 60) is None


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------

def test_row_vectors_reads_across_from_row_centroids():
    """The lone crop in row 2 is a segmenter speck, not a row. Including it would
    drag the row centroid sideways and invent a third across-row vector, so rows
    with a single module are excluded — the fixture has one so that exclusion is
    actually exercised."""
    crops = [_Crop(10 + 30 * i, 100, 0, i) for i in range(4)] + \
            [_Crop(10 + 30 * i, 260, 1, i) for i in range(4)] + \
            [_Crop(900, 300, 2, 0)]
    along, across = row_vectors(crops)
    assert along == pytest.approx((30.0, 0.0))
    assert across == pytest.approx((0.0, 160.0))


def test_row_vectors_ignores_non_adjacent_modules():
    """A gap in index_in_row is a MISSING module, not a wider pitch. Enough gaps
    here that counting them would move the median, not just widen the spread."""
    crops = [_Crop(0, 0, 0, 0), _Crop(30, 0, 0, 1),
             _Crop(150, 0, 0, 5), _Crop(270, 0, 0, 9),
             _Crop(0, 160, 1, 0), _Crop(30, 160, 1, 1)]
    along, _ = row_vectors(crops)
    assert along == pytest.approx((30.0, 0.0)), (
        "spanning a gap reads 120 px as one module pitch, which would inflate "
        "the mapped vector and make a correct mapping look wrong"
    )


def test_row_vectors_returns_none_when_there_is_only_one_row():
    along, across = row_vectors([_Crop(30 * i, 0, 0, i) for i in range(4)])
    assert across is None


def test_map_vector_tracks_the_production_mapping():
    """Taken as a difference of two MAPPED points, so it follows
    _map_thermal_pt_to_visible rather than re-deriving a scale that could drift
    away from it."""
    from ml.inference.solar.thermal.crop_thumbnails import (
        _THERMAL_VFOV, _WIDE_VFOV)

    v = map_vector((0.0, 100.0), (320.0, 256.0), (512, 640), (3000, 4000))
    expected_y = 100.0 * (_THERMAL_VFOV / 512) / (_WIDE_VFOV / 3000)
    assert v[0] == pytest.approx(0.0, abs=1e-6)
    assert v[1] == pytest.approx(expected_y, rel=1e-6)


# --------------------------------------------------------------------------
# End to end, on a synthetic pair with a KNOWN mapping error
# --------------------------------------------------------------------------

def _frame_pair(true_k: float):
    """Thermal mask with rows every 160 px, and a visible frame whose real row
    period is *true_k* times what the production mapping predicts."""
    crops = [_Crop(100 + 40 * i, 100 + 160 * r, r, i)
             for r in range(3) for i in range(6)]
    mask = np.zeros((512, 640), np.float32)
    for r in range(3):
        mask[100 + 160 * r - 30: 100 + 160 * r + 30, :] = 1.0
    mapped = map_vector((0.0, 160.0), (320.0, 256.0), (512, 640), (3000, 4000))
    vis_period = math.hypot(*mapped) * true_k
    vis = _stripes(vis_period, 90.0, size=3000)[:3000, :]
    vis = np.repeat(vis, 1, axis=0)[:3000, :]
    vis = np.tile(vis, (1, 2))[:3000, :4000] * 255.0
    return mask, vis.astype(np.float32), crops


@pytest.mark.parametrize("true_k", [1.0, 1.25])
def test_a_known_mapping_error_is_recovered_end_to_end(true_k):
    mask, vis, crops = _frame_pair(true_k)
    m = measure_frame(mask, vis, crops)
    assert m.across_row is not None and m.across_row.k is not None
    assert m.across_row.k == pytest.approx(true_k, rel=0.06)


def test_the_control_reads_one_on_the_thermal_mask():
    """The control is what licenses the number. On the synthetic mask the
    geometric answer is 160 px by construction, so autocorrelation must agree."""
    mask, vis, crops = _frame_pair(1.0)
    m = measure_frame(mask, vis, crops)
    assert m.control_across is not None
    assert m.control_across == pytest.approx(1.0, rel=0.05)


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def test_summarize_reports_n_beside_every_figure():
    """A median of two is not a measurement; the reader must be able to see it."""
    mask, vis, crops = _frame_pair(1.25)
    s = summarize([measure_frame(mask, vis, crops)])
    for key in ("across_row_k", "across_row_control", "along_row_k", "along_row_control"):
        assert f"{key}".replace("_k", "_n").replace("_control", "_control_n") in s
    assert s["across_row_n"] == 1
    assert s["across_row_k"] == pytest.approx(1.25, rel=0.06)


def test_summarize_reports_none_not_zero_when_nothing_was_measured():
    """🔴 An empty measurement must not summarise as 0.0 — that reads as a
    catastrophic mapping error rather than as no data."""
    s = summarize([])
    assert s["across_row_k"] is None and s["across_row_n"] == 0
    assert s["along_row_k"] is None and s["along_row_n"] == 0


def test_summarize_carries_the_along_row_warning():
    """Along-row pitch is a modelled subdivision of an observed row, so it has no
    thermal control. The summary must say so wherever it is read."""
    s = summarize([])
    assert s["along_row_is_uncontrolled"] is True
    assert "offset" in s["measures"]
