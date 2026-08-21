"""Sub-string (bypass-diode) candidate geometry.

Synthetic modules, because the point of these tests is that the RULE behaves as
described — real crops would test the site as much as the code.
"""
from __future__ import annotations

import numpy as np
import pytest

from ml.inference.solar.thermal.submodule import (
    ONE_THIRD_BAND,
    TWO_THIRDS_BAND,
    SubmoduleGeometry,
    hot_geometry,
)

COOL = 40.0
HOT = 50.0          # +10 K, comfortably over the +5 K threshold
SIZE = 60           # 60x60 "module"


def _module(hot_rows: slice | None = None, *, cool: float = COOL) -> np.ndarray:
    t = np.full((SIZE, SIZE), cool, dtype=np.float64)
    if hot_rows is not None:
        t[hot_rows, :] = HOT
    return t


# --------------------------------------------------------------------------- #
# the bands
# --------------------------------------------------------------------------- #

def test_a_contiguous_third_is_a_one_third_candidate():
    """One dead cell string out of three."""
    g = hot_geometry(_module(slice(0, 20)))

    assert g is not None
    assert g.band == "one_third"
    assert g.is_candidate is True
    assert ONE_THIRD_BAND[0] <= g.hot_fraction < ONE_THIRD_BAND[1]


def test_a_contiguous_two_thirds_is_a_two_thirds_candidate():
    """🔴 PR-1 found 115 modules at ~1/3 and ZERO at ~2/3, and could not say
    whether 2/3 faults are rare at that site or whether the heuristic drops
    them. Measured 2026-08-20: NEITHER — its crop-median baseline made the band
    unreachable. This pins that the band is REACHABLE with a frame-wide
    baseline, so a future zero is a fact about the site."""
    g = hot_geometry(_module(slice(0, 40)), baseline_c=COOL)

    assert g is not None
    assert g.band == "two_thirds"
    assert TWO_THIRDS_BAND[0] <= g.hot_fraction < TWO_THIRDS_BAND[1]


def test_a_single_cell_hotspot_is_not_a_candidate():
    """~1/60 of a module. This is the class the rule must NOT fire on."""
    t = _module()
    t[10:18, 10:18] = HOT       # 64 of 3600 px ≈ 1.8%

    g = hot_geometry(t)

    assert g is not None
    assert g.band is None
    assert g.is_candidate is False


def test_a_whole_hot_module_is_not_a_candidate():
    """Above both bands — a uniformly warm module is the uniform_anomaly
    detector's business, not this rule's."""
    g = hot_geometry(_module(slice(0, SIZE), cool=COOL))
    # Everything hot means the MEDIAN is hot too, so nothing exceeds median+5.
    assert g is None


def test_half_a_module_falls_between_the_bands():
    """The bands are deliberately not contiguous — 1/2 is neither 1/3 nor 2/3."""
    g = hot_geometry(_module(slice(0, 30)))

    assert g is not None
    assert g.band is None


# --------------------------------------------------------------------------- #
# contiguity — the property that DEFINES the class
# --------------------------------------------------------------------------- #

def test_scattered_cells_summing_to_a_third_are_not_a_candidate():
    """🔴 The guard that matters. A module speckled with single-cell hotspots
    can sum to a third of its area without a dead string anywhere. The geometry
    that defines this class is that the hot area is ONE contiguous block."""
    t = _module(slice(0, 20))          # one real block at 33% - IN the band
    # …plus scattered cells elsewhere, so the block is no longer the clear
    # majority of what is hot.
    for i in range(6):
        r = 30 + i * 5
        t[r:r + 4, 4:29] = HOT         # 6 x 100 px = 600 px

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    # 🔑 The discriminator: the largest region IS in the band, so the band check
    # alone would accept it. Only `largest_share` rejects it. A version of this
    # test whose scattered patches were each too small to reach the band passed
    # even with the guard deleted - the mutant survived it.
    assert ONE_THIRD_BAND[0] <= g.hot_fraction < ONE_THIRD_BAND[1], (
        f"setup must put the largest region IN the band, got {g.hot_fraction:.3f}")
    assert g.largest_share < 0.70, (
        f"setup must dilute the largest region's share, got {g.largest_share:.3f}")
    assert g.band is None


def test_largest_share_reports_how_concentrated_the_hot_area_is():
    t = _module(slice(0, 20))
    t[50:56, 0:8] = HOT          # a small second blob, big enough to survive opening

    g = hot_geometry(t, baseline_c=COOL)

    assert g is not None
    assert g.largest_share < 1.0
    assert g.largest_share > 0.9   # still dominated by the big region


# --------------------------------------------------------------------------- #
# never raises
# --------------------------------------------------------------------------- #

def test_a_uniform_module_has_no_hot_region():
    assert hot_geometry(_module()) is None


@pytest.mark.parametrize(
    "bad",
    [
        np.zeros((0, 0)),
        np.zeros(10),                       # 1-D
        np.zeros((4, 4, 3)),                # 3-D
        np.full((10, 10), np.nan),
        "not an array",
        None,
    ],
)
def test_malformed_input_yields_none_rather_than_raising(bad):
    """One bad crop must not take down a frame of 58 modules."""
    assert hot_geometry(bad) is None


def test_geometry_is_frozen():
    """The record travels into detection records; it must not be mutated
    downstream."""
    g = SubmoduleGeometry(0.33, 0.9, 2.0, "one_third")
    with pytest.raises(Exception):
        g.hot_fraction = 0.5  # type: ignore[misc]


# --------------------------------------------------------------------------- #
# the baseline collapse — why baseline_c exists
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("hot_rows,frac", [(35, 0.58), (40, 0.67), (45, 0.75)])
def test_the_crop_median_fallback_cannot_see_a_fault_over_half_the_module(
    hot_rows, frac
):
    """🔴 The measurement that explains PR-1's zero.

    With the baseline taken from the crop itself, a region covering more than
    half the module moves the median INTO the hot area, so `>= median + delta`
    matches nothing. The fault does not score low — it disappears entirely.

    This is pinned rather than fixed-and-forgotten because the fallback still
    exists for single-crop analysis, and anyone using it needs to know its
    ceiling is 50% of a module."""
    assert hot_geometry(_module(slice(0, hot_rows))) is None


@pytest.mark.parametrize("hot_rows", [35, 40])
def test_a_frame_wide_baseline_sees_exactly_those_faults(hot_rows):
    """The same crops, with a baseline that does not come from inside them."""
    g = hot_geometry(_module(slice(0, hot_rows)), baseline_c=COOL)

    assert g is not None
    assert g.band == "two_thirds"


def test_an_injected_baseline_is_preferred_over_the_crop_median():
    """Not merely a fallback — when both are available the injected one wins,
    which is what makes the 2/3 band reachable at all."""
    t = _module(slice(0, 40))          # 67% hot, crop median is HOT

    assert hot_geometry(t) is None                       # crop median: blind
    assert hot_geometry(t, baseline_c=COOL) is not None  # frame median: sees it


# --------------------------------------------------------------------------- #
# emission is OFF by default
#
# Measured 2026-08-20: with emission enabled a 20-frame run produced ~2,048
# detections - at least ~100 per frame against a 4.6/frame baseline - and had to
# be killed after 377 MB of thumbnails. PR-1's constants were measured on
# HEAD-DETECTED crops; the emitter runs on HEAD-BLIND modules, where they match a
# large fraction of ordinary modules.
# --------------------------------------------------------------------------- #

def test_emission_is_disabled_by_default():
    """🔴 The guard itself. If this ever reads True without PR-2c having derived
    the constants against labels, a real run emits >100k candidates."""
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    assert detect.SUBMODULE_EMISSION_ENABLED is False


def test_the_geometry_rule_still_works_while_emission_is_off():
    """The rule and its measurement are NOT reverted - only emission is gated.
    PR-2c needs the rule to derive constants against."""
    g = hot_geometry(_module(slice(0, 20)), baseline_c=COOL)

    assert g is not None and g.band == "one_third"


def test_the_band_helper_refuses_while_emission_is_disabled():
    """🔴 THE GATE ITSELF, not the flag's value.

    A crop that unambiguously IS a one-third candidate still yields None,
    because the helper checks the flag before measuring. Asserting only that
    `SUBMODULE_EMISSION_ENABLED is False` passes just as happily when the call
    site ignores the flag - that mutant survived until this test existed."""
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    definitely_a_candidate = _module(slice(0, 20))

    # The pure rule sees it...
    assert hot_geometry(definitely_a_candidate, baseline_c=COOL).band == "one_third"
    # ...and the gated helper refuses anyway.
    assert detect._submodule_band(definitely_a_candidate, COOL) is None


def test_flipping_the_flag_makes_the_helper_answer(monkeypatch):
    """The other half: the gate is what suppresses it, not a broken rule."""
    import importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    monkeypatch.setattr(detect, "SUBMODULE_EMISSION_ENABLED", True)

    assert detect._submodule_band(_module(slice(0, 20)), COOL) == "one_third"


# --------------------------------------------------------------------------- #
# the emitted hint must route to bypass_diode
#
# `record._translate_pattern_hint` already carries `sub_string -> substring`,
# and `PATTERN_TO_CLASS` routes `substring -> bypass_diode` (dT 15-30, High).
# That whole path was wired long ago and never had a producer. Emitting the BAND
# NAME instead translates to None, so the finding arrives hint-less and falls
# through to the dT fallback - where bypass_diode happens to sit first at 15-30,
# classifying correctly BY ACCIDENT inside that band and arbitrarily outside it.
# --------------------------------------------------------------------------- #

def test_the_emitted_hint_routes_to_bypass_diode():
    """End to end through the SHIPPED translation and mapping, not a copy."""
    import importlib

    record = importlib.import_module("ml.inference.solar.thermal.record")
    from tnv.classify import PATTERN_TO_CLASS

    translated = record._translate_pattern_hint("sub_string", "submodule")
    assert translated == "substring"
    assert PATTERN_TO_CLASS[translated] == "bypass_diode"


def test_a_band_name_would_NOT_route_anywhere():
    """🔴 The bug this replaced. Pinned so nobody 'simplifies' the hint back to
    the band name — it fails silently, by arriving hint-less rather than by
    erroring."""
    import importlib

    record = importlib.import_module("ml.inference.solar.thermal.record")

    for band in ("one_third", "two_thirds"):
        assert record._translate_pattern_hint(band, "submodule") is None


def test_the_emitter_sends_that_exact_hint():
    """Reads the source rather than the constant, because the value is written
    inline at the construction site."""
    import inspect, importlib

    detect = importlib.import_module("ml.inference.solar.thermal.detect")
    src = inspect.getsource(detect._emit_submodule_candidate)

    assert 'pattern_hint="sub_string"' in src
    assert "pattern_hint=band" not in src
