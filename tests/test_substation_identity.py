"""Tests for re-run-survivable substation detection identity.

The property that matters is not "does it match" but "does it REFUSE when it
cannot tell". A substation verdict names a breaker in a document sent to a
utility, so a confidently wrong join is worse than no join: the wrong finding
is actionable and nothing downstream can see that it is wrong.
"""
from __future__ import annotations

import pytest

from tnv.substation_identity import (
    AMBIGUITY_MARGIN,
    DEFAULT_MATCH_TOLERANCE_M,
    asset_key,
    match_by_position,
)


class Det:
    """Minimal stand-in carrying only the fields identity depends on."""

    def __init__(self, lat=32.1199, lon=-102.5346, cls="breaker",
                 bay="Bay 4 / 138kV / Breaker 4-3"):
        self.centroid_lat = lat
        self.centroid_lon = lon
        self.component_class = cls
        self.bay_id = bay


# One degree of latitude is ~111_320 m; this converts metres to a lat offset.
def _lat_offset(metres: float) -> float:
    return metres / 111_320.0


# --------------------------------------------------------------------------
# asset_key
# --------------------------------------------------------------------------

def test_asset_key_is_identical_across_two_runs_of_the_same_component():
    """The whole point: no uuid4, nothing execution-scoped."""
    assert asset_key(Det()) == asset_key(Det())


def test_asset_key_separates_two_components_in_the_same_bay():
    a = Det(lat=32.1199)
    b = Det(lat=32.1199 + _lat_offset(3.0))
    assert asset_key(a) != asset_key(b)


def test_asset_key_separates_two_classes_at_the_same_spot():
    assert asset_key(Det(cls="breaker")) != asset_key(Det(cls="ct_pt"))


def test_asset_key_separates_the_same_position_in_different_bays():
    assert asset_key(Det(bay="Bay 4")) != asset_key(Det(bay="Bay 5"))


@pytest.mark.parametrize("kwargs", [
    {"bay": None}, {"bay": ""}, {"cls": None}, {"lat": None}, {"lon": None},
])
def test_asset_key_returns_None_rather_than_a_PARTIAL_key(kwargs):
    """A half-built key collides with every other half-known detection."""
    assert asset_key(Det(**kwargs)) is None


def test_asset_key_accepts_an_enum_like_component_class():
    class Cls:
        value = "breaker"
    assert asset_key(Det(cls=Cls())) == asset_key(Det(cls="breaker"))


# --------------------------------------------------------------------------
# match_by_position -- the matching itself
# --------------------------------------------------------------------------

def test_matches_the_same_component_jittered_by_RTK_noise():
    """2 cm of RTK jitter must not break the join."""
    cur = Det()
    prior = [Det(lat=32.1199 + _lat_offset(0.02))]
    out = match_by_position(cur, prior)
    assert out.index == 0
    assert out.distance_m < 0.05


def test_picks_the_nearer_of_two_WELL_SEPARATED_candidates():
    cur = Det()
    prior = [
        Det(lat=32.1199 + _lat_offset(5.0)),   # far, outside tolerance
        Det(lat=32.1199 + _lat_offset(0.05)),  # clearly this one
    ]
    assert match_by_position(cur, prior).index == 1


# --------------------------------------------------------------------------
# ...and the refusals, which are the load-bearing half
# --------------------------------------------------------------------------

def test_REFUSES_when_two_candidates_are_comparably_close():
    """Which breaker did the human actually look at? Unknowable -- so refuse.

    `tnv.yoy.anomaly_matcher` would return the nearer of these. That is a
    considered trade at its 5 m solar tolerance and the wrong rule here.
    """
    cur = Det()
    prior = [
        Det(lat=32.1199 + _lat_offset(0.20)),
        Det(lat=32.1199 + _lat_offset(0.30)),   # 1.5x -- inside the 2x margin
    ]
    out = match_by_position(cur, prior)
    assert out.index is None
    assert "ambiguous" in out.reason


def test_an_EXACT_position_hit_is_still_ambiguous_if_a_rival_is_in_tolerance():
    """Guards the divide-by-zero the ratio test would otherwise hit at 0 m."""
    cur = Det()
    prior = [Det(), Det(lat=32.1199 + _lat_offset(0.10))]
    out = match_by_position(cur, prior)
    assert out.index is None
    assert "ambiguous" in out.reason


def test_an_exact_hit_IS_matched_when_the_runner_up_is_outside_tolerance():
    cur = Det()
    prior = [Det(), Det(lat=32.1199 + _lat_offset(5.0))]
    out = match_by_position(cur, prior)
    assert out.index == 0


def test_REFUSES_when_nothing_is_within_tolerance(caplog):
    cur = Det()
    prior = [Det(lat=32.1199 + _lat_offset(2.0))]
    out = match_by_position(cur, prior)
    assert out.index is None
    assert "beyond the" in out.reason
    assert out.distance_m == pytest.approx(2.0, abs=0.05)


def test_REFUSES_when_the_detection_has_no_coordinates():
    out = match_by_position(Det(lat=None), [Det()])
    assert out.index is None
    assert "no usable coordinates" in out.reason


def test_REFUSES_when_no_candidate_has_coordinates():
    out = match_by_position(Det(), [Det(lat=None), Det(lon=None)])
    assert out.index is None
    assert "no candidate" in out.reason


def test_an_empty_candidate_list_REFUSES_rather_than_matching():
    out = match_by_position(Det(), [])
    assert out.index is None


def test_a_different_component_class_at_the_same_spot_does_NOT_match():
    """Keeps a bolted-connection verdict off a CT after a reclassification."""
    out = match_by_position(Det(cls="breaker"), [Det(cls="ct_pt")])
    assert out.index is None
    assert "no candidate" in out.reason


def test_class_matching_can_be_disabled_deliberately():
    out = match_by_position(Det(cls="breaker"), [Det(cls="ct_pt")],
                            require_same_class=False)
    assert out.index == 0


def test_a_bool_is_not_a_latitude():
    """`True` is an int in Python; it must not be read as a coordinate."""
    out = match_by_position(Det(lat=True), [Det()])
    assert out.index is None
    assert "no usable coordinates" in out.reason


def test_the_reason_is_never_empty_on_a_refusal():
    """'No match' and 'matched' must not be distinguishable only by absence."""
    for out in (match_by_position(Det(lat=None), [Det()]),
                match_by_position(Det(), []),
                match_by_position(Det(), [Det(lat=32.1199 + _lat_offset(9.0))])):
        assert out.index is None
        assert out.reason and out.reason != "matched"


def test_tolerance_is_configurable_and_actually_applied():
    cur = Det()
    prior = [Det(lat=32.1199 + _lat_offset(1.5))]
    assert match_by_position(cur, prior).index is None
    assert match_by_position(cur, prior, tolerance_m=3.0).index == 0


def test_the_constants_are_the_ones_the_docstring_justifies():
    """Pins the two numbers so a silent retune shows up as a failing test."""
    assert DEFAULT_MATCH_TOLERANCE_M == 0.5
    assert AMBIGUITY_MARGIN == 2.0
