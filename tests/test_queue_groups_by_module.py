"""One queue item per physical module, not one per frame that saw it.

`module_id` is `sha256(frame bytes)[:12] + ":r{row}m{index}"` — FRAME-LOCAL. So
a module seen in five frames produced **five queue items**, at scattered points
in the queue, showing crops from five different angles. A reviewer met the same
glass five times and had no way to know.

⭐ MEASURED ON BLOCK 087: **11 modules were confirmed as two DIFFERENT
classes** that way. 7 of the 11 are `bypass_diode` vs `multi_cell_hotspot` —
which is what one physical fault looks like from two viewpoints, since a diode
activation warms a whole substring. Those 11 are withheld from the customer
document and no mechanical rule can settle them (0 of 11 have differing
timestamps on every verdict; majority vote leaves 6 tied).

⛔ THIS IS THE ROOT CAUSE. #833 stopped the duplicates reaching a customer;
this stops the contradictory verdicts being created.

⚠️ THE HOLDOUT QUEUE IS DELIBERATELY NOT GROUPED. Grouping changes membership
and renumbers positions, and `capture_holdout_queue` says in its own
words that renumbering "would make the queue disagree with the draw about what
position 40 means". The holdout carries the same duplication (567 clusters
across 600 members, ρ 0.72) and fixing it redefines the HOLDOUT — a separate
decision, with the adjudicated prefix riding on it.
"""

import json

import pytest

from tnv.review_queue import ReviewItem, _group_items_by_module


def _item(did, module_id, dt=10.0, thumb=None):
    return ReviewItem(detection_id=did, module_id=module_id, delta_t_c=dt,
                      thermal_thumbnail=thumb or ("%s_t.png" % did),
                      rgb_thumbnail="%s_r.png" % did)


def _enrich(*rows):
    """`detection_id -> detection` for the ids given, with their tracks."""
    return {did: {"detection_id": did, "track_id": track,
                  "source_frame_name": "F%s.JPG" % did}
            for did, track in rows}


# --------------------------------------------------------------------------
# One module, one decision
# --------------------------------------------------------------------------

def test_views_of_one_module_collapse_to_one_item(tmp_path):
    """🔴 THE DEFECT. Four frames of one module were four queue items."""
    items = [_item("a", "f0:r0m0"), _item("b", "f1:r0m0"),
             _item("c", "f2:r0m0"), _item("d", "f3:r0m0")]
    out = _group_items_by_module(
        items, _enrich(("a", "trk:X"), ("b", "trk:X"),
                       ("c", "trk:X"), ("d", "trk:X")), tmp_path)
    assert len(out) == 1
    assert len(out[0].observations) == 3


def test_the_best_ranked_view_is_the_one_shown(tmp_path):
    """The caller has already sorted by the ranking that decides what a
    reviewer sees first, so the representative is the best view of that module
    rather than an arbitrary one."""
    items = [_item("best", "f0:r0m0"), _item("worse", "f1:r0m0")]
    out = _group_items_by_module(
        items, _enrich(("best", "trk:X"), ("worse", "trk:X")), tmp_path)
    assert out[0].detection_id == "best"


def test_distinct_modules_are_never_merged(tmp_path):
    """⛔ THE CONTROL, AND THE DANGEROUS DIRECTION. Over-merging costs a label
    on a module nobody then reviews."""
    items = [_item("a", "f0:r0m0"), _item("b", "f0:r0m1"),
             _item("c", "f0:r0m2")]
    out = _group_items_by_module(
        items, _enrich(("a", "trk:X"), ("b", "trk:Y"), ("c", "trk:Z")),
        tmp_path)
    assert len(out) == 3
    assert all(not i.observations for i in out)


def test_an_item_with_no_track_is_kept_not_dropped(tmp_path):
    """⚠️ FAILS OPEN. Grouping is a convenience for the reviewer; dropping a
    module because its track is unknown would cost a label."""
    items = [_item("a", "f0:r0m0"), _item("untracked", "f1:r9m9")]
    out = _group_items_by_module(items, _enrich(("a", "trk:X")), tmp_path)
    assert {i.detection_id for i in out} == {"a", "untracked"}


def test_two_untracked_items_never_collapse_into_each_other(tmp_path):
    """`None` is not a group. Keying untracked items together would merge
    unrelated modules — the worst possible failure of this function."""
    items = [_item("p", "f0:r0m0"), _item("q", "f1:r5m5")]
    out = _group_items_by_module(items, {}, tmp_path)
    assert len(out) == 2


# --------------------------------------------------------------------------
# What rides along
# --------------------------------------------------------------------------

def test_every_other_view_is_carried(tmp_path):
    """A reviewer decides once, seeing every view — which is the thing the
    queue never let them do."""
    items = [_item("a", "f0:r0m0", dt=12.0), _item("b", "f1:r0m0", dt=7.0)]
    out = _group_items_by_module(
        items, _enrich(("a", "trk:X"), ("b", "trk:X")), tmp_path)
    obs = out[0].observations[0]
    assert obs["detection_id"] == "b"
    assert obs["module_id"] == "f1:r0m0"
    assert obs["delta_t_c"] == 7.0
    assert obs["thermal_thumbnail"] and obs["rgb_thumbnail"]
    assert obs["source_frame_name"] == "Fb.JPG"


def test_the_other_views_are_hottest_first(tmp_path):
    """The reviewer should reach the clearest view first."""
    items = [_item("a", "m0", dt=20.0), _item("b", "m1", dt=5.0),
             _item("c", "m2", dt=15.0)]
    out = _group_items_by_module(
        items, _enrich(("a", "trk:X"), ("b", "trk:X"), ("c", "trk:X")),
        tmp_path)
    assert [o["delta_t_c"] for o in out[0].observations] == [15.0, 5.0]


def test_the_track_is_recorded_on_the_item(tmp_path):
    items = [_item("a", "f0:r0m0")]
    out = _group_items_by_module(items, _enrich(("a", "trk:X")), tmp_path)
    assert out[0].track_id == "trk:X"


def test_the_item_survives_a_round_trip(tmp_path):
    """The queue is written as JSON and read back by the panel; a field that
    does not serialise is a field the reviewer never sees."""
    items = [_item("a", "m0"), _item("b", "m1")]
    out = _group_items_by_module(
        items, _enrich(("a", "trk:X"), ("b", "trk:X")), tmp_path)
    d = json.loads(json.dumps(out[0].to_dict()))
    assert d["track_id"] == "trk:X"
    assert len(d["observations"]) == 1


# --------------------------------------------------------------------------
# Where it sits in the pipeline
# --------------------------------------------------------------------------

def test_grouping_runs_before_the_cap():
    """⭐ Otherwise the freed slots do not refill and repeat views of a module
    already in the queue keep pushing distinct modules off the end — the same
    ordering lesson as the screening dedupe."""
    import inspect

    from tnv import review_queue

    src = inspect.getsource(review_queue.capture_review_queue)
    assert src.index("_group_items_by_module(") < src.index("total_flagged = len(items)")


def test_the_holdout_queue_is_not_grouped():
    """⛔ THE ONE THIS MUST NOT TOUCH. Grouping changes membership and
    renumbers positions, and the holdout is the fully-adjudicated PREFIX of the
    draw order — `capture_holdout_queue` says renumbering "would make the
    queue disagree with the draw about what position 40 means".

    The holdout has the same duplication and fixing it redefines the holdout,
    with 172 adjudications riding on the current prefix. Not a code decision.
    """
    import inspect

    from tnv import review_queue

    src = inspect.getsource(review_queue.capture_holdout_queue)
    assert "_group_items_by_module" not in src


# --------------------------------------------------------------------------
# The panel must not re-create the defect
# --------------------------------------------------------------------------

def test_the_panel_resolves_a_verdict_across_the_other_views():
    """🔴 WITHOUT THIS, GROUPING RE-CREATES THE BUG IT FIXES. A module judged
    through one view would render UNANSWERED under another, and the operator
    would judge it a second time — which is how block 087 got 11 modules
    confirmed as two different classes."""
    import inspect

    from terranova_operator.screens.pipeline_panels.review_adjudication import (
        ReviewAdjudicationPanel,
    )

    # The lookup is one helper, used by the load AND the post-save re-read
    # (#903): the behaviour, not the source, is what is pinned. No Qt object
    # is constructed; the helper is static.
    item = ReviewItem(detection_id="new-view", module_id="m-new", delta_t_c=9.0,
                      observations=[{"detection_id": "other-view", "module_id": "m-other"}])
    saved = {"other-view": {"verdict": "confirmed", "verdict_class": "pid"}}
    found = ReviewAdjudicationPanel._disk_record_for(item, saved, ReviewAdjudicationPanel._by_module_index(saved))
    assert found == saved["other-view"]
    by_mod_only = {"k": {"verdict": "rejected", "module_id": "m-other"}}
    assert ReviewAdjudicationPanel._disk_record_for(
        item, by_mod_only, ReviewAdjudicationPanel._by_module_index(by_mod_only)) == by_mod_only["k"]
    assert ReviewAdjudicationPanel._disk_record_for(item, {}, {}) is None
    for method in (ReviewAdjudicationPanel.refresh, ReviewAdjudicationPanel.save):
        assert "_disk_record_for(" in inspect.getsource(method), method.__name__


def test_the_row_says_how_many_views_the_decision_covers():
    """A row is now a module, not a frame. A reviewer who does not know that
    judges the crop in front of them."""
    from terranova_operator.screens.pipeline_panels.review_adjudication import (
        ReviewAdjudicationPanel,
    )

    one = ReviewItem(detection_id="abcdef123456", module_id="m", delta_t_c=9.0)
    many = ReviewItem(detection_id="abcdef123456", module_id="m", delta_t_c=9.0,
                      observations=[{"detection_id": "x"},
                                    {"detection_id": "y"}])
    # ⛔ No Qt object is constructed: `_row_text` reads only `self._pending`,
    # and building a real widget here would make this a GUI test for a string.
    class _Stub:
        _pending: dict = {}
    stub = _Stub()

    assert "views" not in ReviewAdjudicationPanel._row_text(stub, one)
    assert "(3 views)" in ReviewAdjudicationPanel._row_text(stub, many)


# --------------------------------------------------------------------------
# ⛔ THE WIRING. Everything above tests the helper; a mutation proved that
# insufficient — short-circuiting the CALL inside `capture_review_queue` left
# all 13 green, because the strongest check up there only reads source ORDER
# and the mutant kept the call in the text. "The filter was correct and
# unused" is the #825 defect, and this is where it would hide.
# --------------------------------------------------------------------------

def _captured_site(tmp_path):
    """A real unpublishable run whose four anomalies are two modules."""
    analysis = tmp_path / "analysis"
    analysis.mkdir(parents=True)
    (tmp_path / "site.toml").write_text(
        '[site]\nshort_id = "grouped"\nname = "Grouped"\n', encoding="utf-8")
    (analysis / "detect_summary.json").write_text(
        json.dumps({"unpublishable": True,
                    "unpublishable_reasons": ["model not -prod"]}),
        encoding="utf-8")

    anoms, dets = [], []
    #: two views of module A, two of module B
    for did, track, dt in (("a1", "trk:A", 12.0), ("a2", "trk:A", 8.0),
                           ("b1", "trk:B", 11.0), ("b2", "trk:B", 7.0)):
        anoms.append({
            "id": did, "lat": 31.9, "lon": -102.1, "delta_t_c": dt,
            "class_slug": "single_cell_hotspot",
            "class_name": "Single-cell hotspot", "severity": "medium",
            "confidence": 0.42, "recommended_action": "inspect",
            "production_derate": 0.0, "address": "INV-03",
            "module_id": "f%s:r0m0" % did, "priority": "P2",
            "rgb_thumbnail": "thumbs/%s_rgb.png" % did,
            "thermal_thumbnail": "thumbs/%s_t.png" % did,
        })
        dets.append({"detection_id": did, "track_id": track,
                     "module_id": "f%s:r0m0" % did, "delta_t_c": dt,
                     "source_frame_name": "F_%s.JPG" % did,
                     "artifact_score": 0.001})
    (analysis / "anomalies.json").write_text(json.dumps(anoms),
                                             encoding="utf-8")
    (analysis / "solar_detections.json").write_text(json.dumps(dets),
                                                    encoding="utf-8")
    return tmp_path


def test_capture_actually_groups(tmp_path):
    """🔴 THE ONE THAT CATCHES A SHORT-CIRCUITED CALL. Four anomalies, two
    physical modules, two queue items."""
    from tnv.review_queue import capture_review_queue, load_review_queue

    site = _captured_site(tmp_path)
    assert capture_review_queue(site, max_items=None) is not None

    queue = load_review_queue(site)
    assert len(queue.items) == 2, (
        "capture emitted %d items for 2 physical modules — the grouping call "
        "is not reached" % len(queue.items))
    assert all(len(i.observations) == 1 for i in queue.items)
    assert {i.track_id for i in queue.items} == {"trk:A", "trk:B"}


def test_capture_keeps_the_hotter_view_of_each_module(tmp_path):
    from tnv.review_queue import capture_review_queue, load_review_queue

    site = _captured_site(tmp_path)
    capture_review_queue(site, max_items=None)
    shown = {i.track_id: i.detection_id for i in load_review_queue(site).items}
    assert shown == {"trk:A": "a1", "trk:B": "b1"}


def test_the_cap_counts_modules_not_frames(tmp_path):
    """⭐ Grouping runs BEFORE the cap, so a cap of 2 yields two DISTINCT
    modules rather than two views of one."""
    from tnv.review_queue import capture_review_queue, load_review_queue

    site = _captured_site(tmp_path)
    capture_review_queue(site, max_items=2)
    queue = load_review_queue(site)
    assert len({i.track_id for i in queue.items}) == 2
