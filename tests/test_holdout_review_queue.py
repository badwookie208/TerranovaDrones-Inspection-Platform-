"""A holdout adjudicated in the wrong order is not a holdout.

🔴 WHY THIS QUEUE EXISTS. `tnv.holdout` defines the evaluation holdout
as the fully-adjudicated PREFIX of the draw order, because a prefix of a
randomly ordered sample is itself a random sample. The shipped review queue
orders by `artifact_score` — the model's own opinion — and caps at 500.

So working the ordinary queue produces labels scattered through the draw, and
`prefix_len` stays 0 no matter how many evenings go into it. Measured
2026-09-04: 112 labels already existed on block 087, from draw position 13 to
595, and the adjudicated prefix was **0**. The trainer correctly reported no
holdout and persisted no threshold — after the work had been done.

⚠️ The failure is silent in the direction that costs the most: the
operator sees a normal-looking queue, answers hundreds of items, and the sample
they were building never comes into existence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.review_queue import (
    capture_holdout_queue,
    capture_review_queue,
    load_review_queue,
)


def _site(tmp_path: Path, n=10, *, fabricated=None, module_ids=True) -> Path:
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    anomalies, dets = [], []
    for i in range(n):
        anomalies.append({
            "id": f"cur{i}", "module_id": (f"m{i}" if module_ids else None),
            "delta_t_c": 10.0 + i, "class_slug": "single_cell_hotspot",
            "class_name": "Single-cell hotspot", "severity": "Medium-High",
            "priority": "P2", "lat": 32.0, "lon": -102.0,
        })
        dets.append({
            "detection_id": f"cur{i}", "module_id": f"m{i}",
            # DESCENDING score, so an artifact_score ordering would REVERSE the
            # draw order. That is what makes the order assertions meaningful.
            "artifact_score": 1.0 - i / 100.0,
            "crop_fabricated_fraction": (fabricated or {}).get(i, 0.0),
            "peak_temp_c": 60.0, "baseline_temp_c": 48.0,
            "source_frame_name": f"F{i}.JPG",
        })
    (site / "analysis" / "anomalies.json").write_text(
        json.dumps(anomalies), encoding="utf-8")
    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": {}}), encoding="utf-8")
    return site


def _draw(tmp_path: Path, order, *, module_ids=True) -> Path:
    p = tmp_path / "draw.json"
    p.write_text(json.dumps({"members": [
        {"detection_id": f"cur{i}",
         "module_id": (f"m{i}" if module_ids else None)} for i in order]}),
        encoding="utf-8")
    return p


def test_the_queue_is_in_DRAW_order_not_score_order(tmp_path):
    """🔴 THE WHOLE POINT. The fixture's scores descend with index, so a
    score-ordered queue is the reverse of the draw. If this ever passes by
    coincidence the fixture is broken, not the code."""
    site = _site(tmp_path, 10)
    # A deliberately shuffled draw: neither ascending index nor score order.
    order = [7, 2, 9, 0, 5, 1, 8, 3, 6, 4]
    capture_holdout_queue(site, _draw(tmp_path, order))
    q = load_review_queue(site)
    assert [i.detection_id for i in q.items] == [f"cur{i}" for i in order]
    assert [i.draw_position for i in q.items] == list(range(10))


def test_the_model_s_opinion_is_BLINDED(tmp_path):
    """⚠️ The ordering leaks the score even when the number is hidden, so
    draw order is the primary defence and this is the second. `class_slug` goes
    too: on block 087, 246 reportable multi-cell rows carry an *inspector*
    class — a previous verdict by the same person, which re-anchors them on
    their own earlier call rather than giving independent evidence."""
    site = _site(tmp_path, 5)
    capture_holdout_queue(site, _draw(tmp_path, range(5)))
    q = load_review_queue(site)
    for it in q.items:
        assert it.artifact_score is None
        assert it.class_slug is None and it.class_name is None
        assert it.severity is None and it.priority is None
    # ...and the things an adjudicator actually judges on are STILL there.
    assert all(i.delta_t_c is not None for i in q.items)
    assert all(i.peak_temp_c is not None for i in q.items)


def test_the_queue_is_NOT_capped(tmp_path):
    """DEFAULT_MAX_REVIEW_ITEMS is 500 and the draw is larger. A cap here does
    not shorten the queue, it makes the tail unadjudicatable forever."""
    from tnv.review_queue import DEFAULT_MAX_REVIEW_ITEMS

    n = DEFAULT_MAX_REVIEW_ITEMS + 60
    site = _site(tmp_path, n)
    capture_holdout_queue(site, _draw(tmp_path, range(n)))
    q = load_review_queue(site)
    assert len(q.items) == n
    assert q.max_items is None


def test_an_UNJUDGEABLE_crop_is_still_SHOWN(tmp_path):
    """🔴 The one place this departs from `capture_review_queue`, and it
    is not an oversight.

    That function drops crops above MAX_ADJUDICABLE_FABRICATED_FRACTION — right
    for an active-learning queue, fatal here. 69 of the first 600 exceed it,
    and a member the queue never shows can never be adjudicated, so the prefix
    would stop dead at the first one with no way for the owner past it. They
    are shown; the operator marks them `unsure`, which `tnv.holdout` counts as
    coverage precisely so a hard crop cannot truncate the sample.
    """
    site = _site(tmp_path, 5, fabricated={2: 0.9})
    capture_holdout_queue(site, _draw(tmp_path, range(5)))
    q = load_review_queue(site)
    assert len(q.items) == 5, "a member was dropped and the prefix can never pass it"
    assert q.items[2].crop_fabricated_fraction == 0.9, (
        "and the operator must be able to SEE why it is unjudgeable")


def test_a_member_that_does_not_resolve_is_COUNTED_not_compacted(tmp_path):
    """A member with no live detection can never be adjudicated, so the prefix
    stops there permanently. It must be visible as a gap: `total_flagged` keeps
    the drawn count, so `capped` is True and the panel says how many are
    missing."""
    site = _site(tmp_path, 5)
    p = tmp_path / "draw.json"
    p.write_text(json.dumps({"members": [
        {"detection_id": "cur0", "module_id": "m0"},
        {"detection_id": "ghost", "module_id": "m404"},
        {"detection_id": "cur1", "module_id": "m1"}]}), encoding="utf-8")
    capture_holdout_queue(site, p)
    q = load_review_queue(site)
    assert len(q.items) == 2 and q.total_flagged == 3
    assert q.capped is True


def test_the_member_join_survives_a_re_detect(tmp_path):
    """`detection_id` is uuid4 and survives 0 of 102 re-runs; `module_id`
    survives 101 of 101. A draw written before a re-detect must still resolve,
    or the queue empties itself exactly when it is needed."""
    site = _site(tmp_path, 5)
    p = tmp_path / "draw.json"
    # Draw-time ids that no longer exist; only the module_ids carry.
    p.write_text(json.dumps({"members": [
        {"detection_id": "OLD-a", "module_id": "m3"},
        {"detection_id": "OLD-b", "module_id": "m1"}]}), encoding="utf-8")
    capture_holdout_queue(site, p)
    q = load_review_queue(site)
    assert [i.detection_id for i in q.items] == ["cur3", "cur1"]


def test_a_legacy_bare_list_holdout_is_REFUSED_not_silently_reordered(tmp_path):
    """A pre-2026-09-04 holdout is a bare list of ids with no draw order, so
    there is no prefix to present. Building a queue from it would invent an
    order and call it the sample."""
    site = _site(tmp_path, 5)
    p = tmp_path / "old.json"
    p.write_text(json.dumps(["cur0", "cur1"]), encoding="utf-8")
    assert capture_holdout_queue(site, p) is None


# --------------------------------------------------------------------------- #
# the guard: a pipeline run must not destroy an evaluation sample              #
# --------------------------------------------------------------------------- #

def test_a_pipeline_run_REFUSES_to_overwrite_a_holdout_queue(tmp_path):
    """🔴 `capture_review_queue` runs on every `tnv run`, and overwriting
    is CORRECT for the active-learning queue. A holdout queue is the opposite:
    a fixed sample whose membership and order ARE the measurement, holding
    hours of human judgement in progress. Replacing it silently would destroy
    the sample and reinstate the score ordering it exists to escape — and the
    operator would see a queue that looked entirely normal."""
    site = _site(tmp_path, 5)
    # ⚠️ The site must be one that WOULD capture, or this test passes
    # whether the guard fires or not: with no detect_summary.json the run is
    # publishable with nothing withheld, and `capture_review_queue` returns
    # None on its own. Verified by mutation — without this the guard could be
    # deleted and the test stayed green.
    (site / "analysis" / "detect_summary.json").write_text(
        json.dumps({"unpublishable": True,
                    "unpublishable_reasons": ["candidate model"]}),
        encoding="utf-8")
    assert capture_review_queue(site, force=True) is not None, (
        "fixture does not capture at all; the guard test would be vacuous")

    capture_holdout_queue(site, _draw(tmp_path, range(5)))
    before = (site / "review_queue" / "queue.json").read_text(encoding="utf-8")

    assert capture_review_queue(site) is None
    assert (site / "review_queue" / "queue.json").read_text(encoding="utf-8") == before


def test_force_lets_the_owner_deliberately_restore_the_normal_queue(tmp_path):
    """The refusal must be overridable, or the only way back is deleting a
    file by hand — and a guard people route around is worse than none."""
    site = _site(tmp_path, 5)
    (site / "analysis" / "detect_summary.json").write_text(
        json.dumps({"unpublishable": True,
                    "unpublishable_reasons": ["candidate model"]}),
        encoding="utf-8")
    capture_holdout_queue(site, _draw(tmp_path, range(5)))
    assert capture_review_queue(site, force=True) is not None
    assert load_review_queue(site).queue_kind == "active_learning"


def test_queue_kind_is_READ_BACK_not_defaulted(tmp_path):
    """The guard above reads this off disk. A loader that quietly returned
    "active_learning" would hand every caller the wrong artifact kind while
    looking like it had read the file — and the guard would never fire."""
    site = _site(tmp_path, 5)
    capture_holdout_queue(site, _draw(tmp_path, range(5)), prefix_target=3)
    q = load_review_queue(site)
    assert q.queue_kind == "holdout"
    assert q.holdout_prefix_target == 3
    assert q.holdout_source


# --------------------------------------------------------------------------- #
# what the operator is told                                                    #
# --------------------------------------------------------------------------- #

def test_the_panel_reports_the_PREFIX_not_the_answered_count(tmp_path, qtbot):
    """🔴 The distinction the whole arc rests on. 112 scattered labels
    gave a prefix of 0; a progress figure that counted them would tell the
    operator they were 37% done while the holdout was empty."""
    from terranova_operator.screens.pipeline_panels.review_adjudication import (
        ReviewAdjudicationPanel,
    )

    site = _site(tmp_path, 10)
    capture_holdout_queue(site, _draw(tmp_path, range(10)), prefix_target=8)
    panel = ReviewAdjudicationPanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel._items = list(load_review_queue(site).items)
    panel._queue_kind = "holdout"
    panel._prefix_target = 8
    # Answered: 0, 1, 2 ... then a GAP at 3 ... then 7 and 8.
    panel._pending = {f"cur{i}": {"verdict": "confirmed"} for i in (0, 1, 2, 7, 8)}
    assert panel._adjudicated_prefix_len() == 3, (
        "counted answered items instead of the unbroken run from the top")
    text = panel._stats_text()
    assert "DRAW ORDER" in text and "from the top" in text
    assert "first 3 answered in order" in text
    assert "ranked by" not in text, (
        "the holdout is not ranked by anything, and saying so is a false "
        "statement about what the operator is looking at")


def test_an_unsure_still_ADVANCES_the_prefix_in_the_panel(tmp_path, qtbot):
    """`unsure` means the adjudicator looked and could not decide. That is
    coverage — otherwise one unjudgeable crop stalls the operator's progress
    display at that position with no way past it."""
    from terranova_operator.screens.pipeline_panels.review_adjudication import (
        ReviewAdjudicationPanel,
    )

    site = _site(tmp_path, 5)
    capture_holdout_queue(site, _draw(tmp_path, range(5)))
    panel = ReviewAdjudicationPanel(repo_root=tmp_path)
    qtbot.addWidget(panel)
    panel._items = list(load_review_queue(site).items)
    panel._pending = {"cur0": {"verdict": "confirmed"},
                      "cur1": {"verdict": "unsure"},
                      "cur2": {"verdict": "rejected"}}
    assert panel._adjudicated_prefix_len() == 3


# --------------------------------------------------------------------------- #
# the duplicate-verdict trap the holdout queue would otherwise have armed      #
# --------------------------------------------------------------------------- #

def test_the_panel_SEES_a_verdict_recorded_before_the_re_detect(tmp_path, qtbot):
    """🔴🔴 Measured on the real block-087 holdout queue: **30 of the
    first 200 already carried a verdict and the panel showed 0 of them.**

    A verdict is keyed by the `detection_id` current when it was recorded, and
    `detection_id` survives 0 of 102 re-detects. So `saved.get(detection_id)`
    misses on every previously judged item and it renders as UNANSWERED — the
    operator re-judges work already done, and each save used to mint a SECOND
    record on the same module, which is the state the trainer refuses on.
    """
    from terranova_operator.screens.pipeline_panels.review_adjudication import (
        ReviewAdjudicationPanel,
    )

    repo = tmp_path / "repo"
    (repo / "sites").mkdir(parents=True)
    site = _site(repo / "sites", 5)          # -> repo/sites/site
    capture_holdout_queue(site, _draw(tmp_path, range(5)))
    # A verdict recorded under an id that no longer exists, carrying module_id.
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(
        {"adjudications": {"OLD-xyz": {"verdict": "rejected",
                                       "rejection_reason": "ground",
                                       "module_id": "m2"}}}), encoding="utf-8")

    panel = ReviewAdjudicationPanel(repo)
    qtbot.addWidget(panel)
    panel.set_site("site", "solar")
    assert panel._pending.get("cur2", {}).get("verdict") == "rejected", (
        "the panel did not find the existing verdict, so the operator would "
        "re-judge it and mint a duplicate")


def test_saving_MERGES_onto_the_existing_record_for_a_module(tmp_path):
    """⛔ The corruption the line above prevents, guarded at the write.

    Without this, judging an item whose module already carries a verdict under
    an older id leaves BOTH records. The module can then be attributed to
    neither, `tnv.holdout` blocks it, the trainer refuses — and re-adjudicating
    could not clear it, because a further look minted a further record.
    """
    from tnv.review_queue import load_adjudications, save_adjudications

    site = _site(tmp_path, 3)
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(
        {"adjudications": {"OLD-xyz": {"verdict": "rejected",
                                       "module_id": "m1"}}}), encoding="utf-8")

    save_adjudications(site, {"cur1": {"verdict": "confirmed",
                                       "verdict_class": "single_cell_hotspot",
                                       "module_id": "m1"}})
    out = load_adjudications(site)
    mods = [r.get("module_id") for r in out.values()]
    assert mods.count("m1") == 1, f"a duplicate was minted: {out}"
    # Merged onto the EXISTING key: the 1,275 pre-existing verdicts are keyed
    # by it, and re-keying them as a side effect of one save would be a bulk
    # rewrite of human judgement.
    assert "OLD-xyz" in out and out["OLD-xyz"]["verdict"] == "confirmed"
    assert out["OLD-xyz"]["superseded_verdict"] == "rejected", (
        "a changed verdict is a fact about the corpus and must not vanish")


def test_a_module_with_no_prior_record_is_saved_under_its_own_key(tmp_path):
    """The merge must not fire when there is nothing to merge with."""
    from tnv.review_queue import load_adjudications, save_adjudications

    site = _site(tmp_path, 3)
    save_adjudications(site, {"cur1": {"verdict": "rejected",
                                       "module_id": "m1"}})
    out = load_adjudications(site)
    assert list(out) == ["cur1"]
