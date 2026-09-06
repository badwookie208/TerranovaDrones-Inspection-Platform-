"""Tests for the substation review queue.

The properties that matter are the ones that keep a queue from quietly
shrinking or mis-filing a verdict. A queue that loses items silently looks
exactly like a site with fewer problems.
"""
from __future__ import annotations

import json

import pytest

from tnv.substation_review import (
    REVIEW_QUEUE_DIRNAME,
    SUBSTATION_QUEUE_FILENAME,
    build_queue,
    capture_substation_review_queue,
    load_substation_adjudications,
    queue_sort_key,
    SubstationReviewItem,
)


def det(lat=32.1199, lon=-102.5346, cls="breaker", bay="Bay 4",
        dt_phase=None, dt_amb=None, tier=None, conf=0.9, did="d1"):
    return {
        "detection_id": did,
        "bay_id": bay,
        "bay_name": bay,
        "component_class": cls,
        "component_material": "painted_steel",
        "centroid_lat": lat,
        "centroid_lon": lon,
        "peak_temp_c": 80.0,
        "delta_t_phase_c": dt_phase,
        "delta_t_ambient_c": dt_amb,
        "severity_tier": tier,
        "confidence": conf,
        "model_version": "component_classifier-0.2.0-candidate",
        "head_key": "thermal_anomaly",
    }


def _lat_off(m):
    return m / 111_320.0


# --------------------------------------------------------------------------
# Identity, not detection_id
# --------------------------------------------------------------------------

def test_the_queue_is_keyed_by_asset_key_not_detection_id():
    """detection_id is a fresh uuid4 per run; 0 of 102 survived on solar."""
    q = build_queue([det(did="uuid-run-1")], site_short_id="s")
    assert q.items[0].asset_key
    assert "uuid-run-1" not in q.items[0].asset_key


def test_the_same_component_gets_the_same_key_across_two_runs():
    a = build_queue([det(did="run-a")], site_short_id="s").items[0]
    b = build_queue([det(did="run-b")], site_short_id="s").items[0]
    assert a.asset_key == b.asset_key
    assert a.detection_id != b.detection_id


# --------------------------------------------------------------------------
# Nothing disappears silently
# --------------------------------------------------------------------------

def test_an_unkeyable_detection_is_COUNTED_not_silently_dropped():
    q = build_queue([det(), det(bay=None, lat=32.12)], site_short_id="s")
    assert len(q.items) == 1
    assert q.unkeyable_excluded == 1


def test_a_non_dict_entry_is_counted_too():
    q = build_queue([det(), "not a detection", None], site_short_id="s")
    assert len(q.items) == 1
    assert q.unkeyable_excluded == 2


def test_a_duplicate_key_removes_BOTH_copies_and_says_so():
    """Which observation did the reviewer look at? Unknowable -- drop both.

    Keeping the first would let a verdict attach to the wrong observation of
    the same component, which is worse than no match.
    """
    q = build_queue([det(did="a"), det(did="b")], site_short_id="s")
    assert q.items == []
    assert q.duplicate_key_excluded == 2


def test_a_cap_is_never_silent():
    dets = [det(lat=32.1199 + _lat_off(3.0 * i), did=str(i)) for i in range(5)]
    q = build_queue(dets, site_short_id="s", max_items=2)
    assert len(q.items) == 2
    assert q.total_flagged == 5      # "top 2 of 5" stays recoverable
    assert q.max_items == 2


def test_uncapped_total_equals_len_items():
    dets = [det(lat=32.1199 + _lat_off(3.0 * i), did=str(i)) for i in range(3)]
    q = build_queue(dets, site_short_id="s")
    assert q.total_flagged == len(q.items) == 3
    assert q.max_items is None


# --------------------------------------------------------------------------
# Ordering -- and the absent-is-not-zero rule
# --------------------------------------------------------------------------

def test_a_higher_severity_tier_outranks_a_lower_one():
    a = det(lat=32.1199, tier="critical", dt_amb=45.0, did="a")
    b = det(lat=32.1199 + _lat_off(3.0), tier="minor", dt_amb=5.0, did="b")
    q = build_queue([b, a], site_short_id="s")
    assert q.items[0].severity_tier == "critical"


def test_a_larger_delta_t_outranks_a_smaller_one_at_equal_tier():
    a = det(lat=32.1199, dt_amb=50.0, did="a")
    b = det(lat=32.1199 + _lat_off(3.0), dt_amb=10.0, did="b")
    q = build_queue([b, a], site_short_id="s")
    assert q.items[0].delta_t_ambient_c == 50.0


def test_an_UNMEASURED_detection_does_not_sort_as_though_it_were_COOL():
    """No tier and no dT is unmeasured, not fine.

    NETA severity is unavailable whenever no same-class peer is in frame,
    which is common and says nothing about the fault. If absent sorted as
    0.0 it would land below every measured-and-mild finding and be the first
    thing a cap discards -- burying exactly what nobody has looked at.
    """
    measured_mild = det(lat=32.1199, dt_amb=1.0, did="mild")
    unmeasured = det(lat=32.1199 + _lat_off(3.0), dt_amb=None, tier=None,
                     did="unknown")
    q = build_queue([measured_mild, unmeasured], site_short_id="s")
    # Measured items lead; the unmeasured one is still PRESENT and reviewable.
    assert [i.detection_id for i in q.items] == ["mild", "unknown"]
    assert len(q.items) == 2


def test_unmeasured_items_are_ordered_among_themselves_by_confidence():
    a = det(lat=32.1199, dt_amb=None, tier=None, conf=0.4, did="lo")
    b = det(lat=32.1199 + _lat_off(3.0), dt_amb=None, tier=None, conf=0.95,
            did="hi")
    q = build_queue([a, b], site_short_id="s")
    assert [i.detection_id for i in q.items] == ["hi", "lo"]


def test_the_larger_of_the_two_delta_ts_is_used():
    it = SubstationReviewItem(asset_key="k", delta_t_phase_c=3.0,
                              delta_t_ambient_c=40.0)
    assert queue_sort_key(it)[2] == 40.0


def test_a_negative_delta_t_ranks_on_magnitude():
    it = SubstationReviewItem(asset_key="k", delta_t_ambient_c=-30.0)
    assert queue_sort_key(it)[2] == 30.0


def test_a_bool_is_not_a_delta_t():
    it = SubstationReviewItem(asset_key="k", delta_t_ambient_c=True)
    assert queue_sort_key(it)[0] == 0      # still counts as unmeasured


# --------------------------------------------------------------------------
# On-disk behaviour
# --------------------------------------------------------------------------

def test_capture_writes_a_queue_that_does_not_collide_with_solars(tmp_path):
    site = tmp_path / "sub-site"
    (site / "analysis").mkdir(parents=True)
    (site / "analysis" / "substation_detections.json").write_text(
        json.dumps([det()]), encoding="utf-8")
    (site / "analysis" / "substation_summary.json").write_text(
        json.dumps({"site_id": "sub-1",
                    "unpublishable_reasons": ["scaffold extractor_version"]}),
        encoding="utf-8")

    q = capture_substation_review_queue(site)
    out = site / REVIEW_QUEUE_DIRNAME / SUBSTATION_QUEUE_FILENAME
    assert out.is_file()

    # 🔴 PIN THE ACTUAL PATH, both halves. An earlier version of this test
    # asserted only that solar's `review_queue/queue.json` was absent -- which
    # this module never writes regardless of what its own filename is, so
    # renaming the constant to "queue.json" left the test green. A mutation
    # caught that. The invariant worth holding is that BOTH the directory and
    # the filename are substation-specific, so neither artefact can ever be
    # mistaken for the other's if the two ever share a site.
    assert out.relative_to(site).as_posix() == (
        "substation_review_queue/substation_queue.json")
    assert not (site / "review_queue").exists()

    assert q.unpublishable_reasons == ["scaffold extractor_version"]
    assert json.loads(out.read_text(encoding="utf-8"))["items"][0]["asset_key"]


def test_capture_on_a_site_with_no_detections_yields_an_empty_queue(tmp_path):
    site = tmp_path / "empty"
    (site / "analysis").mkdir(parents=True)
    q = capture_substation_review_queue(site)
    assert q.items == []
    assert q.total_flagged == 0
    assert q.unkeyable_excluded == 0


def test_absent_adjudications_read_as_empty_not_as_confirmed(tmp_path):
    assert load_substation_adjudications(tmp_path) == {}


def test_adjudications_are_read_from_the_substation_file(tmp_path):
    d = tmp_path / REVIEW_QUEUE_DIRNAME
    d.mkdir(parents=True)
    (d / "substation_adjudications.json").write_text(
        json.dumps({"adjudications": {"Bay 4|breaker|32.119900|-102.534600":
                                      {"verdict": "confirmed"}}}),
        encoding="utf-8")
    adj = load_substation_adjudications(tmp_path)
    assert adj["Bay 4|breaker|32.119900|-102.534600"]["verdict"] == "confirmed"


def test_a_corrupt_adjudications_file_reads_as_empty_not_as_a_crash(tmp_path):
    d = tmp_path / REVIEW_QUEUE_DIRNAME
    d.mkdir(parents=True)
    (d / "substation_adjudications.json").write_text("{not json",
                                                     encoding="utf-8")
    assert load_substation_adjudications(tmp_path) == {}


# --------------------------------------------------------------------------
# NERC CIP travels with the record
# --------------------------------------------------------------------------

def test_the_nerc_cip_classification_is_carried_on_the_item():
    """It must travel WITH the detection, not be re-read at export time.

    The classification that applied when the detection was MADE governs it.
    Re-reading site.toml later would let an edit retroactively declassify
    records captured under a stricter setting.
    """
    d = det()
    d["nerc_cip_classification"] = "BCSI"
    q = build_queue([d], site_short_id="s")
    assert q.items[0].nerc_cip_classification == "BCSI"


def test_a_missing_classification_is_None_not_public():
    """None means UNKNOWN, and unknown is not permission."""
    q = build_queue([det()], site_short_id="s")
    assert q.items[0].nerc_cip_classification is None
