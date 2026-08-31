"""Tests for tnv.grid_remap — the exact old-grid to new-grid module mapping.

The unit under test is a REFUSAL policy as much as a mapping, so most of these
check that it declines rather than guesses. A mis-joined verdict is a wrong
finding on a real defect: strictly worse than a missing one.
"""

from __future__ import annotations

import logging

import pytest

from tnv.grid_remap import (
    DEFAULT_TOLERANCE_PX,
    Remap,
    build_module_id_remap,
    polygon_centroid,
)


def _det(frame, module, x, y, half=2.0):
    """A detection whose pixel_polygon is a small square centred on (x, y)."""
    return {"frame_id": frame, "module_id": module,
            "pixel_polygon": [[x - half, y - half], [x + half, y - half],
                              [x + half, y + half], [x - half, y + half]]}


# --------------------------------------------------------------------------- #
# polygon_centroid
# --------------------------------------------------------------------------- #

def test_centroid_of_a_square():
    assert polygon_centroid([[0, 0], [4, 0], [4, 4], [0, 4]]) == (2.0, 2.0)


@pytest.mark.parametrize("bad", [[], None, "nope", [[1]], [["a", "b"]]])
def test_an_unusable_polygon_is_None_not_a_default_point(bad):
    """A default like (0, 0) would put every malformed record in one corner and
    let them vote for each other."""
    assert polygon_centroid(bad) is None


# --------------------------------------------------------------------------- #
# the happy path, and the re-key it exists to measure
# --------------------------------------------------------------------------- #

def test_a_module_that_did_not_move_maps_to_itself():
    old = [_det("F1", "F1:r1m3", 100, 100)]
    new = [_det("F1", "F1:r1m3", 100.5, 100.5)]
    r = build_module_id_remap(old, new)
    assert r.by_module == {"F1:r1m3": "F1:r1m3"}
    assert (r.unchanged, r.rekeyed) == (1, 0)


def test_a_REKEYED_module_is_mapped_to_its_new_name():
    """The whole point: the glass did not move, the index did."""
    old = [_det("F1", "F1:r1m3", 100, 100)]
    new = [_det("F1", "F1:r1m4", 100, 100)]
    r = build_module_id_remap(old, new)
    assert r.by_module == {"F1:r1m3": "F1:r1m4"}
    assert (r.unchanged, r.rekeyed) == (0, 1)
    assert r.rekey_fraction == 1.0


def test_frame_id_scopes_the_match():
    """Same pixel position in a DIFFERENT frame is different glass."""
    old = [_det("F1", "F1:r1m3", 100, 100)]
    new = [_det("F2", "F2:r1m3", 100, 100)]
    r = build_module_id_remap(old, new)
    assert r.by_module == {}
    assert r.unmatched == 1


# --------------------------------------------------------------------------- #
# refusals
# --------------------------------------------------------------------------- #

def test_a_defect_beyond_TOLERANCE_is_unmatched_not_snapped():
    old = [_det("F1", "F1:r1m3", 100, 100)]
    new = [_det("F1", "F1:r1m4", 100 + DEFAULT_TOLERANCE_PX + 1, 100)]
    r = build_module_id_remap(old, new)
    assert (r.mapped, r.unmatched) == (0, 1)


def test_TWO_candidates_inside_the_tolerance_refuse_rather_than_take_the_nearest():
    """Nearest-wins lets a neighbouring defect capture the vote. Both sit inside
    the tolerance, so which one is 'the same defect' is not established."""
    old = [_det("F1", "F1:r1m3", 100, 100)]
    new = [_det("F1", "F1:r1m4", 101, 100), _det("F1", "F1:r1m9", 103, 100)]
    r = build_module_id_remap(old, new)
    assert (r.mapped, r.unmatched) == (0, 1)


def test_a_SPLIT_vote_across_one_module_is_refused_not_resolved_by_majority():
    """Two detections on one old module pointing at two different new modules is
    evidence the geometry moved — the case this exists to catch. A majority vote
    would paper over it."""
    old = [_det("F1", "F1:r1m3", 100, 100), _det("F1", "F1:r1m3", 300, 300),
           _det("F1", "F1:r1m3", 500, 500)]
    new = [_det("F1", "F1:r1m4", 100, 100), _det("F1", "F1:r1m4", 300, 300),
           _det("F1", "F1:r1m7", 500, 500)]
    r = build_module_id_remap(old, new)
    assert r.by_module == {}
    assert r.ambiguous == 1


def test_a_record_missing_its_key_fields_cannot_vote():
    old = [{"frame_id": "F1", "module_id": "F1:r1m3"},          # no polygon
           {"frame_id": "F1", "pixel_polygon": [[1, 1]]}]        # no module_id
    r = build_module_id_remap(old, [_det("F1", "F1:r1m3", 1, 1)])
    assert r.considered == 0


def test_a_nonpositive_tolerance_is_refused():
    with pytest.raises(ValueError, match="positive"):
        build_module_id_remap([], [], tolerance_px=0)


# --------------------------------------------------------------------------- #
# "mapped nothing" must not read as "nothing moved"
# --------------------------------------------------------------------------- #

def test_rekey_fraction_is_None_when_nothing_mapped_not_zero():
    """0.0 means 'measured, and nothing moved'. None means 'no measurement'."""
    assert Remap().rekey_fraction is None
    assert Remap(by_module={"a": "a"}, unchanged=1).rekey_fraction == 0.0


def test_mapping_nothing_is_LOUD(caplog):
    old = [_det("F1", "F1:r1m3", 100, 100)]
    new = [_det("F2", "F2:r1m3", 100, 100)]
    with caplog.at_level(logging.WARNING, logger="tnv.grid_remap"):
        build_module_id_remap(old, new)
    assert "mapped NOTHING" in caplog.text


def test_an_empty_comparison_says_nothing_at_all(caplog):
    """Nothing considered is not a finding, and must not warn as though it were."""
    with caplog.at_level(logging.WARNING, logger="tnv.grid_remap"):
        r = build_module_id_remap([], [])
    assert r.considered == 0
    assert "mapped NOTHING" not in caplog.text
