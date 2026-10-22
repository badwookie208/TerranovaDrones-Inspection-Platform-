from __future__ import annotations

"""Tests for ReviewAdjudicationPanel — the active-learning label surface (B2).

Builds a real captured queue on disk via tnv.review_queue.capture_review_queue,
then drives the panel's load / verdict-set / save / reload behaviour. Verdict
setting is exercised through the public set_verdict() affordance (combo-widget
interaction is Qt plumbing; the state machine is what matters).
"""

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tnv.review_queue import (
    capture_review_queue,
    load_adjudications,
    save_adjudications,
)
from terranova_operator.screens.pipeline_panels.review_adjudication import (
    ReviewAdjudicationPanel,
)


def _marked(bbox, size=256):
    """Run a blank pixmap through the marker and return (image, magenta count)."""
    from PySide6.QtGui import QColor, QPixmap

    pix = QPixmap(size, size)
    pix.fill(QColor(0, 0, 0))
    out = ReviewAdjudicationPanel._with_defect_marker(pix, bbox)
    img = out.toImage()
    marker = QColor(*ReviewAdjudicationPanel._MARKER_RGB).rgb()
    n = sum(
        1
        for y in range(img.height())
        for x in range(img.width())
        if img.pixel(x, y) == marker
    )
    return img, n


def _decisions(loaded):
    """Decision content only, dropping the time stamps (`decided_at_utc`, the
    save time; `keyed_at_utc`, the keypress — 2026-10-19; `shown_at_utc`, `on_screen_s` and
    `actor`, the keypress's display instant and seat — 2026-10-20).

    `save_adjudications` records a per-verdict decision time (2026-08-22). These
    tests are about the HUMAN JUDGEMENT surviving a navigation / shutdown / crash,
    so they compare the judgement rather than the whole record.
    """
    return {
        did: {k: v for k, v in entry.items() if k not in ("decided_at_utc", "keyed_at_utc", "shown_at_utc", "on_screen_s", "on_item_since_key_s", "actor")}
        for did, entry in (loaded or {}).items()
    }


def test_marker_is_drawn_where_the_head_fired(qapp):
    """The whole point: the adjudicator sees WHICH feature the model meant."""
    img, n = _marked([40, 50, 90, 110])

    assert n > 0, "no marker drawn"
    from PySide6.QtGui import QColor

    marker = QColor(*ReviewAdjudicationPanel._MARKER_RGB).rgb()
    # An OUTLINE, not a fill — the crop underneath has to stay readable, which
    # is the entire reason for drawing a box rather than shading the region.
    assert img.pixel(65, 80) != marker, "marker filled the region instead of outlining it"
    assert img.pixel(65, 50) == marker, "top edge not on the bbox boundary"


def test_no_marker_when_the_bbox_is_absent(qapp):
    """Records predating this field must render exactly as before."""
    _, n = _marked(None)
    assert n == 0


@pytest.mark.parametrize("bbox", [
    [200, 200, 400, 400],      # runs off the right/bottom
    [-10, 5, 50, 60],          # starts off the left
    [90, 50, 40, 110],         # inverted x
    [40, 50, 90],              # wrong arity
])
def test_a_marker_that_cannot_be_placed_is_not_drawn(qapp, bbox):
    """🔴 Wrong-place is worse than absent: an absent marker reads as "not
    recorded", while a misplaced one points the adjudicator at a feature the
    model never flagged — and the resulting label is confidently wrong."""
    _, n = _marked(bbox)
    assert n == 0


def _make_site(repo_root: Path, anomalies: list[dict], short_id: str = "s1",
               max_items=None) -> Path:
    site = repo_root / "sites" / short_id
    (site / "analysis").mkdir(parents=True, exist_ok=True)
    (site / "site.toml").write_text(
        f'[site]\nshort_id = "{short_id}"\nname = "S"\n', encoding="utf-8"
    )
    (site / "analysis" / "detect_summary.json").write_text(
        json.dumps({"unpublishable": True, "unpublishable_reasons": ["model not -prod"]}),
        encoding="utf-8",
    )
    (site / "analysis" / "anomalies.json").write_text(json.dumps(anomalies), encoding="utf-8")
    kw = {} if max_items is None else {"max_items": max_items}
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00", **kw)
    return site


def test_loads_ranked_queue_and_enables_save(qtbot, tmp_path):
    _make_site(tmp_path, [{"id": "mild", "delta_t_c": 2.0}, {"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    assert [it.detection_id for it in panel.items()] == ["hot", "mild"]  # |ΔT| ranked
    assert panel._save_btn.isEnabled()


def test_set_verdict_and_save_persists_to_separate_file(qtbot, tmp_path):
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", "confirmed", "single_cell_hotspot")
    # No rejection_reason key: it is written only when there IS one, so its
    # presence means "recorded" and its absence means "not recorded".
    assert panel.pending()["hot"] == {
        "verdict": "confirmed", "verdict_class": "single_cell_hotspot"
    }

    out = panel.save()
    assert out == site / "review_queue" / "adjudications.json"
    assert out.is_file()
    assert _decisions(load_adjudications(site)) == {
        "hot": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"}
    }
    # queue.json (machine output) is untouched by the save.
    assert (site / "review_queue" / "queue.json").is_file()


def test_failed_save_tells_the_operator_and_keeps_the_verdicts(
    qtbot, tmp_path, monkeypatch,
):
    """A save that fails must never be silent.

    Without handling, the exception escapes the Qt slot: no dialog, the status
    label simply never changes, and an hour of irreplaceable adjudication is
    gone with nothing on screen to say so. The verdicts must also stay in the
    panel so Save can be pressed again.
    """
    from terranova_operator.screens.pipeline_panels import review_adjudication

    _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    panel.set_verdict("hot", "confirmed", "single_cell_hotspot")

    def _boom(*a, **kw):
        raise OSError("No space left on device")

    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(review_adjudication, "save_adjudications", _boom)
    monkeypatch.setattr(
        review_adjudication.QMessageBox, "critical",
        lambda parent, title, text: shown.append((title, text)),
    )

    out = panel.save()

    assert out is None, "a failed save must not return a path"
    assert shown, "the operator must be told the save failed"
    assert "NOT saved" in shown[0][0]
    assert "NOT saved" in panel.status_text()
    # The work survives in the panel, so Save can be retried.
    assert panel.pending()["hot"]["verdict"] == "confirmed"


def test_failed_save_shows_no_traceback(qtbot, tmp_path, monkeypatch):
    """C6 mandate: no Python traceback ever reaches the operator."""
    from terranova_operator.screens.pipeline_panels import review_adjudication

    _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    panel.set_verdict("hot", "confirmed", "single_cell_hotspot")

    def _boom(*a, **kw):
        raise RuntimeError("boom")

    shown: list[str] = []
    monkeypatch.setattr(review_adjudication, "save_adjudications", _boom)
    monkeypatch.setattr(
        review_adjudication.QMessageBox, "critical",
        lambda parent, title, text: shown.append(text),
    )

    panel.save()

    assert shown
    assert "Traceback" not in shown[0]
    assert 'File "' not in shown[0]


def test_saved_verdicts_reload_on_refresh(qtbot, tmp_path):
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    save_adjudications(
        site, {"hot": {"verdict": "rejected", "verdict_class": None}},
        updated_at_utc="2026-07-21T00:00:00+00:00",
    )
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")  # refresh overlays the saved verdict

    assert panel.pending()["hot"]["verdict"] == "rejected"


def test_non_confirmed_verdict_drops_class(qtbot, tmp_path):
    _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", "confirmed", "pid")
    panel.set_verdict("hot", "rejected", "pid")  # class must be dropped
    assert panel.pending()["hot"] == {"verdict": "rejected", "verdict_class": None}


def test_reason_survives_and_then_drops(qtbot, tmp_path):
    """The mirror of the class rule. Changing your mind from rejected to
    confirmed must not leave 'because: ground' attached to a confirmed defect."""
    _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", "rejected", rejection_reason="ground")
    assert panel.pending()["hot"]["rejection_reason"] == "ground"

    panel.set_verdict("hot", "confirmed", "pid", rejection_reason="ground")
    assert "rejection_reason" not in panel.pending()["hot"]


def test_an_unknown_reason_is_refused(qtbot, tmp_path):
    """The vocabulary is what makes these comparable to the gates; a typo must
    not silently become a new category."""
    _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", "rejected", rejection_reason="grund")
    assert "rejection_reason" not in panel.pending()["hot"]


def test_clearing_verdict_removes_it(qtbot, tmp_path):
    _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", "unsure")
    assert "hot" in panel.pending()
    panel.set_verdict("hot", None)  # clear
    assert "hot" not in panel.pending()


def test_save_preserves_orphan_verdicts_from_other_runs(qtbot, tmp_path):
    # A verdict for a detection_id NOT in the current queue (ids churn across runs)
    # must survive a load+Save — the whole point of the separate durable file.
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    save_adjudications(
        site,
        {"orphan_from_last_run": {"verdict": "confirmed", "verdict_class": "pid"}},
        updated_at_utc="2026-07-21T00:00:00+00:00",
    )
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")  # queue has only "hot"; orphan not loaded

    panel.set_verdict("hot", "rejected")
    panel.save()

    saved = load_adjudications(site)
    assert _decisions(saved)["orphan_from_last_run"] == {"verdict": "confirmed", "verdict_class": "pid"}
    assert _decisions(saved)["hot"] == {"verdict": "rejected", "verdict_class": None}


def test_clearing_a_loaded_verdict_removes_it_on_save(qtbot, tmp_path):
    # For ids in the loaded queue the panel is authoritative: clearing then saving
    # must delete the previously-saved verdict (not resurrect it via the merge).
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    save_adjudications(
        site, {"hot": {"verdict": "confirmed", "verdict_class": "pid"}},
        updated_at_utc="2026-07-21T00:00:00+00:00",
    )
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert panel.pending()["hot"]["verdict"] == "confirmed"  # overlaid on load

    panel.set_verdict("hot", None)  # clear
    panel.save()
    assert _decisions(load_adjudications(site)) == {}


def test_a_verdict_another_writer_put_on_a_loaded_unanswered_item_survives_save(qtbot, tmp_path):
    """The assistant's re-class tool (#902) writes a confirmed verdict on an
    item this panel shows as unanswered. The old Save was authoritative for
    every loaded id and dropped it; the panel never had it, so nothing on
    screen said so, and the next analyze run reverted the class."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}, {"id": "mild", "delta_t_c": 2.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert "mild" not in panel.pending()

    # Another writer, after load: a verdict on the item the operator never touched.
    # `source` is neither a decision field nor a keypress field, so nothing in
    # `save_adjudications` would carry it onto a decision-only rewrite: it
    # survives only if the record went back WHOLE.
    save_adjudications(site, {"mild": {"verdict": "confirmed", "verdict_class": "bypass_diode",
                                       "actor": "operator:assistant-seat",
                                       "source": "classify.recategorise"}})
    assert panel._items_list.item(1).text().startswith("[ ]")       # "mild": unanswered on screen
    panel.set_verdict("hot", "rejected", rejection_reason="ground")
    panel.save()

    saved = load_adjudications(site)
    assert _decisions(saved)["mild"] == {"verdict": "confirmed", "verdict_class": "bypass_diode",
                                         "source": "classify.recategorise"}
    assert saved["mild"]["actor"] == "operator:assistant-seat"
    assert _decisions(saved)["hot"] == {"verdict": "rejected", "verdict_class": None,
                                        "rejection_reason": "ground"}
    # ...and the panel now shows it: the ROW is no longer "unanswered".
    assert panel.pending()["mild"] == {"verdict": "confirmed", "verdict_class": "bypass_diode"}
    assert not panel._items_list.item(1).text().startswith("[ ]")


def test_a_newer_disk_verdict_on_an_untouched_loaded_item_wins_over_the_load_snapshot(qtbot, tmp_path):
    """Loaded with X on disk, never touched here, changed to Y on disk by
    another writer: Save must not write the stale X back over Y."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}, {"id": "mild", "delta_t_c": 2.0}])
    save_adjudications(site, {"mild": {"verdict": "unsure"}},
                       updated_at_utc="2026-07-21T00:00:00+00:00")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert panel.pending()["mild"]["verdict"] == "unsure"           # the snapshot

    save_adjudications(site, {"mild": {"verdict": "confirmed", "verdict_class": "pid"}})
    panel.set_verdict("hot", "unsure")
    panel.save()

    assert _decisions(load_adjudications(site))["mild"] == {"verdict": "confirmed", "verdict_class": "pid"}
    assert panel.pending()["mild"] == {"verdict": "confirmed", "verdict_class": "pid"}


def test_an_item_the_operator_decided_here_wins_over_a_newer_disk_record(qtbot, tmp_path):
    """The panel is still authoritative for what the operator did in it."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", "rejected", rejection_reason="ground")
    save_adjudications(site, {"hot": {"verdict": "confirmed", "verdict_class": "pid"}})
    panel.save()

    assert _decisions(load_adjudications(site))["hot"] == {
        "verdict": "rejected", "verdict_class": None, "rejection_reason": "ground"}


def test_an_item_cleared_here_stays_cleared_even_if_disk_gained_one(qtbot, tmp_path):
    """Clearing is an operator decision too: it beats a record another
    writer put on disk after load (the symmetric half of the rule)."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    save_adjudications(site, {"hot": {"verdict": "unsure"}},
                       updated_at_utc="2026-07-21T00:00:00+00:00")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("hot", None)                                  # cleared here
    save_adjudications(site, {"hot": {"verdict": "confirmed", "verdict_class": "pid"}})
    panel.save()

    assert "hot" not in load_adjudications(site)
    assert "hot" not in panel.pending()


def test_a_loaded_item_removed_from_disk_by_another_writer_is_not_resurrected(qtbot, tmp_path):
    """Untouched here and gone from disk: the panel's load snapshot must not
    bring it back, and the row goes back to unanswered."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}, {"id": "mild", "delta_t_c": 2.0}])
    save_adjudications(site, {"mild": {"verdict": "unsure"}},
                       updated_at_utc="2026-07-21T00:00:00+00:00")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert "mild" in panel.pending()

    save_adjudications(site, {})                                    # removed on disk
    panel.set_verdict("hot", "unsure")
    panel.save()

    assert "mild" not in load_adjudications(site)
    assert "mild" not in panel.pending()


def test_after_save_a_verdict_found_through_the_module_id_still_shows(qtbot, tmp_path):
    """A verdict keyed by a PRIOR run's detection id is found on load through
    the module id. The post-save re-read must find it the same way, or the
    row flips to unanswered the moment the operator saves anything else
    (code review 2026-10-22)."""
    site = _make_site(tmp_path, [{"id": "new", "delta_t_c": 9.0, "module_id": "M"},
                                 {"id": "other", "delta_t_c": 2.0}])
    save_adjudications(site, {"old": {"verdict": "confirmed", "verdict_class": "pid",
                                      "module_id": "M"}},
                       updated_at_utc="2026-07-21T00:00:00+00:00")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert panel.pending()["new"]["verdict"] == "confirmed"          # found via module id

    panel.set_verdict("other", "unsure")
    panel.save()

    assert panel.pending()["new"]["verdict"] == "confirmed"
    assert _decisions(load_adjudications(site))["old"]["verdict"] == "confirmed"


def test_clearing_an_unanswered_row_is_not_a_decision(qtbot, tmp_path):
    """Backspace on a row that holds nothing (one past the auto-advance)
    must not make Save delete what another writer put on disk for it."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}, {"id": "mild", "delta_t_c": 2.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    save_adjudications(site, {"mild": {"verdict": "confirmed", "verdict_class": "pid"}})
    panel.set_verdict("mild", None)                                 # nothing to clear
    panel.set_verdict("hot", "unsure")
    panel.save()

    assert _decisions(load_adjudications(site))["mild"] == {"verdict": "confirmed", "verdict_class": "pid"}
    assert panel.pending()["mild"]["verdict"] == "confirmed"


def test_a_clear_the_flush_could_not_write_survives_the_reload(qtbot, tmp_path, monkeypatch):
    """A set verdict is carried in the pending map; a CLEAR lives only in
    the touched set. A failed flush followed by a section click used to
    overlay the disk verdict back and forget the clear."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    save_adjudications(site, {"hot": {"verdict": "unsure"}},
                       updated_at_utc="2026-07-21T00:00:00+00:00")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    panel.set_verdict("hot", None)                                  # cleared here

    real = mod.save_adjudications
    def _boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(mod, "save_adjudications", _boom)
    monkeypatch.setattr(mod.QMessageBox, "critical", lambda *a, **k: None)
    panel.refresh()                                                 # flush fails, reload
    assert "hot" not in panel.pending()
    assert panel.has_unsaved_adjudications()

    monkeypatch.setattr(mod, "save_adjudications", real)
    panel.save()
    assert "hot" not in load_adjudications(site)


def test_a_rejected_verdict_loads_with_its_reason_and_a_non_confirmed_one_drops_its_class(qtbot, tmp_path):
    """The load shape, on load and on the post-save re-read: only a KNOWN
    reason, only on a rejection; a class only on a confirmation."""
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}, {"id": "mild", "delta_t_c": 2.0}])
    save_adjudications(site, {
        "hot": {"verdict": "rejected", "verdict_class": "pid", "rejection_reason": "ground"},
        "mild": {"verdict": "unsure", "verdict_class": "pid"}},
        updated_at_utc="2026-07-21T00:00:00+00:00")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert panel.pending()["hot"] == {"verdict": "rejected", "verdict_class": None,
                                      "rejection_reason": "ground"}
    assert panel.pending()["mild"] == {"verdict": "unsure", "verdict_class": None}

    # Another writer flips them; the post-save re-read applies the same shape.
    save_adjudications(site, {
        "hot": {"verdict": "unsure", "verdict_class": "pid"},
        "mild": {"verdict": "rejected", "verdict_class": "pid", "rejection_reason": "not-a-reason"}})
    panel.save()
    assert panel.pending()["hot"] == {"verdict": "unsure", "verdict_class": None}
    assert panel.pending()["mild"] == {"verdict": "rejected", "verdict_class": None}


def test_a_set_verdict_the_flush_could_not_write_is_saved_by_the_retry_after_a_reload(qtbot, tmp_path, monkeypatch):
    """Failed flush → section click (refresh) → Save again: the verdict must
    reach the file. If the reload forgot that the id was the operator's own
    decision, the retry would write nothing for it and the post-save re-read
    would then drop it from the panel too — "Saved 0 adjudications"."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    panel.set_verdict("hot", "confirmed", "pid")

    real = mod.save_adjudications
    def _boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(mod, "save_adjudications", _boom)
    monkeypatch.setattr(mod.QMessageBox, "critical", lambda *a, **k: None)
    panel.refresh()                                                 # flush fails, reload
    assert panel.pending()["hot"]["verdict"] == "confirmed" and panel.has_unsaved_adjudications()

    monkeypatch.setattr(mod, "save_adjudications", real)
    panel.save()
    assert _decisions(load_adjudications(site))["hot"] == {"verdict": "confirmed", "verdict_class": "pid"}
    assert panel.pending()["hot"]["verdict"] == "confirmed"
    assert panel.has_unsaved_adjudications() is False
    assert panel.status_text().startswith("Saved 1 adjudication")


def test_malformed_saved_verdict_does_not_crash(qtbot, tmp_path):
    # A wrong-typed verdict (schema drift / hand edit) must be ignored, not crash
    # the detail combos on load.
    site = _make_site(tmp_path, [{"id": "hot", "delta_t_c": 9.0}])
    save_adjudications(
        site, {"hot": {"verdict": 5, "verdict_class": None}},  # verdict not a string
        updated_at_utc="2026-07-21T00:00:00+00:00",
    )
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")  # must not raise

    assert "hot" not in panel.pending()  # malformed verdict dropped


def test_live_readout_shows_precision_and_trainability(qtbot, tmp_path):
    _make_site(tmp_path, [{"id": "a", "delta_t_c": 9.0}, {"id": "b", "delta_t_c": 6.0}])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.set_verdict("a", "confirmed", "single_cell_hotspot")  # trainable
    panel.set_verdict("b", "rejected")

    s = panel.summary()
    assert s.confirmed == 1 and s.rejected == 1
    assert s.precision == 0.5
    assert s.trainable == 1
    # The stats line reflects it live (before Save).
    text = panel._stats_label.text()
    assert "precision 50%" in text
    assert "1 trainable" in text


def test_no_queue_shows_message_and_disables_save(qtbot, tmp_path):
    site = tmp_path / "sites" / "s1"
    site.mkdir(parents=True)
    (site / "site.toml").write_text('[site]\nshort_id = "s1"\nname = "S"\n', encoding="utf-8")
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    assert panel.items() == []
    assert not panel._save_btn.isEnabled()


def test_panel_shows_top_n_of_m_when_capped(qtbot, tmp_path):
    anomalies = [{"id": f"a{i}", "delta_t_c": float(i)} for i in range(1, 6)]  # 5 flagged
    _make_site(tmp_path, anomalies, max_items=2)  # cap to top-2 by ΔT
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    assert len(panel.items()) == 2
    assert "top 2 of 5" in panel._stats_label.text()  # cap is visible, not "5 total"


# --------------------------------------------------------------------------
# The marker belongs on the THERMAL pane only (2026-08-12)
# --------------------------------------------------------------------------

def _marker_pixels(label):
    """How many marker-coloured pixels are in this label's pixmap."""
    from PySide6.QtGui import QColor

    pix = label.pixmap()
    if pix is None or pix.isNull():
        return 0
    img = pix.toImage()
    marker = QColor(*ReviewAdjudicationPanel._MARKER_RGB).rgb()
    return sum(1 for y in range(img.height()) for x in range(img.width())
               if img.pixel(x, y) == marker)


def _site_with_real_thumbnails(tmp_path, bbox):
    """A site whose thumbnail paths point at PNGs that actually exist — the
    default fixtures use placeholder paths, and an absent image draws nothing,
    which would make this test pass for the wrong reason."""
    import numpy as np
    import cv2

    site = _make_site(tmp_path, [{"id": "d1", "delta_t_c": 14.0}])
    thumbs = site / "analysis" / "thumbnails"
    thumbs.mkdir(parents=True, exist_ok=True)
    for kind in ("thermal", "rgb"):
        cv2.imwrite(str(thumbs / f"d1_{kind}.png"),
                    np.full((256, 256, 3), 40, dtype=np.uint8))
    (site / "analysis" / "solar_detections.json").write_text(json.dumps([{
        "detection_id": "d1", "defect_bbox_crop_px": bbox,
    }]), encoding="utf-8")
    (site / "analysis" / "anomalies.json").write_text(json.dumps([{
        "id": "d1", "lat": 31.9, "lon": -102.1, "delta_t_c": 14.0,
        "class_slug": "single_cell_hotspot", "class_name": "Single-cell hotspot",
        "severity": "medium", "confidence": 0.4, "priority": "P2",
        "thermal_thumbnail": "thumbnails/d1_thermal.png",
        "rgb_thumbnail": "thumbnails/d1_rgb.png",
    }]), encoding="utf-8")
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    return site


def test_the_marker_is_drawn_on_the_thermal_pane(qtbot, tmp_path):
    _site_with_real_thumbnails(tmp_path, [40, 50, 200, 120])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    assert _marker_pixels(panel._thermal_label) > 0, (
        "the thermal pane must show where the head fired — bbox coordinates are "
        "in THERMAL crop pixels, so they are correct there"
    )


def test_the_marker_is_NOT_drawn_on_the_rgb_pane(qtbot, tmp_path):
    """🔴 defect_bbox_crop_px is in THERMAL crop pixels, and the two crops were
    MEASURED not to frame the same patch (2026-08-12: thermal crops 0.2% ground,
    RGB crops 19.3% dirt, correlation -0.08 over 72 modules through the
    production path).

    Drawing it on the RGB pane pointed an adjudicator at a region the head never
    fired on — in a labelling tool, which manufactures wrong labels. Restore this
    only with a registration fix AND evidence.
    """
    _site_with_real_thumbnails(tmp_path, [40, 50, 200, 120])
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    assert _marker_pixels(panel._rgb_label) == 0, (
        "the RGB crop is not registered to the thermal crop, so a thermal-pixel "
        "bbox drawn on it points somewhere the head never fired"
    )


# ---------------------------------------------------------------------------
# Source frame: "open the larger picture"
# ---------------------------------------------------------------------------


def _site_with_source_frame(tmp_path, frame_name="DJI_0001_T.JPG",
                            frames_dir=None, write_files=("_T",)):
    """A site whose one detection records *frame_name*, with site.toml pointing
    at *frames_dir* and the named files actually created there."""
    site = _make_site(tmp_path, [{"id": "d1", "delta_t_c": 14.0}])
    if frames_dir is None:
        frames_dir = tmp_path / "DCIM"
    frames_dir = Path(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    stem = frame_name[: -len("_T.JPG")] if frame_name.endswith("_T.JPG") else frame_name
    for suffix in write_files:
        (frames_dir / f"{stem}{suffix}.JPG").write_bytes(b"jpegbytes")
    (site / "site.toml").write_text(
        "\n".join([
            "[site]",
            'short_id = "s1"',
            'name = "S"',
            "[detect.rjpeg_frame]",
            f'frames_dir = "{frames_dir.as_posix()}"',
            "",
        ]),
        encoding="utf-8",
    )
    (site / "analysis" / "solar_detections.json").write_text(json.dumps([{
        "detection_id": "d1", "source_frame_name": frame_name,
    }]), encoding="utf-8")
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    return site


def _panel_on(tmp_path, qtbot):
    panel = ReviewAdjudicationPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    return panel


def test_the_facts_line_names_the_source_frame(qtbot, tmp_path):
    """A 256x256 module crop cannot show the row edge, the array geometry or the
    shadow the module sits in — the context that decides several artifact
    classes. Naming the frame is what lets the adjudicator go find it."""
    _site_with_source_frame(tmp_path, "DJI_20260731_0042_T.JPG")
    panel = _panel_on(tmp_path, qtbot)

    assert "DJI_20260731_0042_T.JPG" in panel._facts_label.text()


def test_the_facts_line_says_nothing_when_no_frame_was_recorded(qtbot, tmp_path):
    _make_site(tmp_path, [{"id": "d1", "delta_t_c": 14.0}])
    panel = _panel_on(tmp_path, qtbot)

    assert "frame " not in panel._facts_label.text()
    assert not panel._open_frame_btn.isEnabled()


def test_the_open_button_prefers_the_visible_sibling(qtbot, tmp_path):
    """The _T is a radiometric R-JPEG whose embedded preview is a palette
    rendering; the _V is the photograph that actually shows the surroundings the
    reviewer opened it for."""
    _site_with_source_frame(tmp_path, "DJI_0001_T.JPG", write_files=("_T", "_V"))
    panel = _panel_on(tmp_path, qtbot)

    path = panel.source_frame_path(panel.items()[0])
    assert path is not None and path.name == "DJI_0001_V.JPG"
    assert panel._open_frame_btn.isEnabled()


def test_the_open_button_falls_back_to_the_thermal_frame(qtbot, tmp_path):
    """Thermal-only cards exist. Better the palette rendering than nothing."""
    _site_with_source_frame(tmp_path, "DJI_0001_T.JPG", write_files=("_T",))
    panel = _panel_on(tmp_path, qtbot)

    path = panel.source_frame_path(panel.items()[0])
    assert path is not None and path.name == "DJI_0001_T.JPG"


def test_a_relative_frames_dir_resolves_against_the_site(qtbot, tmp_path):
    """site.toml legitimately holds BOTH forms — absolute for a mounted card
    (D:/DCIM/...) and relative for an ingested copy (raw/thermal). Resolving a
    relative value against the process CWD would look somewhere with nothing to
    do with the flight."""
    site = tmp_path / "sites" / "s1"
    _site_with_source_frame(tmp_path, "DJI_0001_T.JPG",
                            frames_dir=site / "raw" / "thermal")
    # Rewrite the key as the relative form the ingested layout actually uses.
    toml = (site / "site.toml").read_text(encoding="utf-8")
    (site / "site.toml").write_text(
        toml.replace(f'"{(site / "raw" / "thermal").as_posix()}"', '"raw/thermal"'),
        encoding="utf-8",
    )
    assert 'frames_dir = "raw/thermal"' in (site / "site.toml").read_text(encoding="utf-8")
    panel = _panel_on(tmp_path, qtbot)

    path = panel.source_frame_path(panel.items()[0])
    assert path is not None and path.parent == site / "raw" / "thermal"


def test_an_unreachable_frames_dir_disables_the_button_and_says_why(qtbot, tmp_path):
    """The SD card not being mounted is the ORDINARY case, not an error — the
    crops are on disk and review works without it. But a button that silently
    does nothing is worse than a disabled one that explains itself."""
    _site_with_source_frame(tmp_path, "DJI_0001_T.JPG",
                            frames_dir=tmp_path / "DCIM")
    site = tmp_path / "sites" / "s1"
    toml = (site / "site.toml").read_text(encoding="utf-8")
    (site / "site.toml").write_text(
        toml.replace((tmp_path / "DCIM").as_posix(), (tmp_path / "gone").as_posix()),
        encoding="utf-8",
    )
    panel = _panel_on(tmp_path, qtbot)

    assert panel.source_frame_path(panel.items()[0]) is None
    assert not panel._open_frame_btn.isEnabled()
    assert "not reachable" in panel._open_frame_btn.toolTip()


def test_no_frames_dir_configured_does_not_guess_a_directory(qtbot, tmp_path):
    """Non-rjpeg sites (ortho-driven) have no [detect.rjpeg_frame] at all.

    Absent config must not degrade into a plausible-looking default — the decoy
    below is a same-named file in the site directory, which a ``frames_dir or
    "."`` fallback would happily open and present as THE source frame. Showing
    an adjudicator the wrong photograph is worse than showing none.
    """
    _site_with_source_frame(tmp_path, "DJI_0001_T.JPG")
    site = tmp_path / "sites" / "s1"
    (site / "site.toml").write_text(
        '[site]\nshort_id = "s1"\nname = "S"\n', encoding="utf-8")
    (site / "DJI_0001_T.JPG").write_bytes(b"decoy")
    (site / "DJI_0001_V.JPG").write_bytes(b"decoy")
    panel = _panel_on(tmp_path, qtbot)

    assert panel.source_frame_path(panel.items()[0]) is None
    assert not panel._open_frame_btn.isEnabled()


def test_opening_the_frame_hands_the_resolved_file_to_the_desktop(qtbot, tmp_path,
                                                                  monkeypatch):
    """Pins WHICH file gets opened — the whole point of the button."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    opened = []
    monkeypatch.setattr(mod.QDesktopServices, "openUrl",
                        lambda url: opened.append(url.toLocalFile()) or True)
    _site_with_source_frame(tmp_path, "DJI_0001_T.JPG", write_files=("_T", "_V"))
    panel = _panel_on(tmp_path, qtbot)

    panel._open_frame_btn.click()

    assert len(opened) == 1
    assert Path(opened[0]).name == "DJI_0001_V.JPG"
    assert Path(opened[0]).is_file()


# --------------------------------------------------------------------------- #
# what the adjudicator is actually shown about a sub-string candidate
# --------------------------------------------------------------------------- #

class _Item:
    """The fields `_facts_text` reads. A stand-in, because the panel is what is
    under test here, not the queue loader."""

    def __init__(self, **kw):
        base = dict(
            detection_id="d1", delta_t_c=18.0, class_name="Bypass-diode activated",
            peak_temp_c=70.0, address="INV-1", confidence=0.95,
            source_frame_name="DJI_0001_T.JPG", submodule_band=None,
            head_key="hotspot",
        )
        base.update(kw)
        self.__dict__.update(base)


def test_the_facts_line_names_WHICH_BAND(qapp):
    """🔴 The reason emission was turned on. `pattern_hint` is the coarse
    `sub_string` for all three bands, so an adjudicator who cannot see the band
    cannot record which variant they confirmed — and `two_thirds` and
    `half_cut` have never had a verdict at all."""
    text = ReviewAdjudicationPanel._facts_text(
        None, _Item(head_key="submodule", submodule_band="two_thirds"))

    assert "two thirds" in text


def test_a_RULE_candidates_confidence_is_labelled_as_the_CLASS_confidence(qapp):
    """⚠️ Two different quantities share the word 'confidence'. The 0.95 comes
    from `tnv.classify`'s heuristic — the rule's own `sub_string` hint
    corroborating the class that same hint selected — while the detector itself
    reports none. Presenting it as a bare `conf` invites the adjudicator to read
    it as 'the model is 95% sure this is real'."""
    text = ReviewAdjudicationPanel._facts_text(
        None, _Item(head_key="submodule", submodule_band="one_third"))

    assert "class conf" in text
    assert "rule — no model score" in text


def test_a_HEAD_detection_is_unchanged(qapp):
    """The relabelling is scoped to rule-based candidates; it must not restyle
    every other item in the queue."""
    text = ReviewAdjudicationPanel._facts_text(None, _Item())

    assert "conf 0.95" in text
    assert "class conf" not in text
    assert "band" not in text



# --------------------------------------------------------------------------- #
# The fault outline is never SILENT                                            #
# --------------------------------------------------------------------------- #
# ⭐ Standing practice from 2026-08-27: the adjudicator must never have to infer
# which pixels a detection refers to. The magenta box says it when it can be
# drawn; the facts line says it when it cannot. An absent box that says nothing
# is indistinguishable from "nothing to outline", and the guess that follows
# becomes a training label.


def test_the_facts_line_says_the_fault_is_outlined_when_it_IS():
    text = ReviewAdjudicationPanel._facts_text(
        None, _Item(defect_bbox_crop_px=[40, 50, 90, 110]))
    assert "outlined in magenta" in text


def test_the_facts_line_says_NOT_RECORDED_rather_than_going_quiet():
    """The case that used to be silent, and the reason this exists."""
    text = ReviewAdjudicationPanel._facts_text(None, _Item(defect_bbox_crop_px=None))
    assert "NOT RECORDED" in text, (
        "an outline-less crop must SAY so; silence is what forces the guess")


def test_a_box_that_does_not_FIT_the_crop_is_reported_as_REFUSED():
    """🔴 The worst silent case: the crop geometry moved since the run, so the
    recorded box points somewhere the model never fired. Drawing it would aim the
    adjudicator at the wrong feature; drawing nothing without saying so lets them
    believe there was nothing to see."""
    text = ReviewAdjudicationPanel._facts_text(
        None, _Item(defect_bbox_crop_px=[10, 10, 9999, 9999]))
    assert "REFUSED" in text
    assert "geometry changed" in text, "say WHY, or it reads as a bug"


def test_a_malformed_box_is_reported_as_unreadable_not_as_absent():
    text = ReviewAdjudicationPanel._facts_text(
        None, _Item(defect_bbox_crop_px=["a", "b", "c", "d"]))
    assert "unreadable" in text


def test_the_CAPTION_and_the_DRAWING_can_never_disagree():
    """⭐ THE INVARIANT. Both read one decision, so the panel cannot claim an
    outline it did not draw — or draw one it did not announce. Without this the
    two could drift apart and the caption would become the lie."""
    cases = {
        "drawn": [40, 50, 90, 110],
        "absent": None,
        "outside": [10, 10, 9999, 9999],
        "malformed": ["a", "b", "c", "d"],
    }
    for expected, bbox in cases.items():
        status, _ = ReviewAdjudicationPanel._marker_status(bbox, 256, 256)
        assert status == expected, f"{bbox!r} classified {status!r}"

        _, magenta = _marked(bbox)
        drew = magenta > 0
        assert drew is (status == "drawn"), (
            f"status {status!r} but {'drew' if drew else 'drew nothing'} — the "
            f"caption and the image disagree")

        text = ReviewAdjudicationPanel._facts_text(
            None, _Item(defect_bbox_crop_px=bbox))
        assert ReviewAdjudicationPanel._MARKER_CAPTIONS[status] in text


def test_the_box_is_judged_against_the_CROP_geometry_not_the_widget():
    """`defect_bbox_crop_px` is in 256 px crop pixels. Judging it against a
    scaled QLabel would refuse valid boxes on a small window and accept invalid
    ones on a large — a marker whose correctness depended on window size."""
    from terranova_operator.screens.pipeline_panels.review_adjudication import _CROP_PX

    assert _CROP_PX == 256
    status, _ = ReviewAdjudicationPanel._marker_status([0, 0, 256, 256], _CROP_PX, _CROP_PX)
    assert status == "drawn"


def test_the_marker_colour_cannot_be_confused_with_the_THERMAL_palette():
    """⛔ Every other test here reads the colour FROM `_MARKER_RGB`, so all of
    them pass if it is changed to green — measured, that mutation survived the
    whole file. They verify the marker is drawn in whatever colour it is drawn
    in, which is a tautology.

    This one tests the PROPERTY the colour was chosen for: magenta appears
    nowhere in INFERNO (black -> purple -> orange -> yellow), so an outline can
    never be mistaken for hot pixels. A marker that blends into the palette is
    worse than none — the adjudicator would read image content as a machine
    annotation, or vice versa.
    """
    import cv2
    import numpy as np

    ramp = np.arange(256, dtype=np.uint8).reshape(1, 256)
    inferno = cv2.applyColorMap(ramp, cv2.COLORMAP_INFERNO)[0]      # BGR
    marker = np.array(ReviewAdjudicationPanel._MARKER_RGB[::-1], dtype=np.int16)

    d = np.abs(inferno.astype(np.int16) - marker).sum(axis=1)
    assert int(d.min()) > 120, (
        f"the marker colour sits within L1 {int(d.min())} of an INFERNO value "
        f"(index {int(d.argmin())}) — it can be mistaken for thermal content")

    # ⚠️ And the literal, deliberately. The property test above is the
    # substantive one — it rejects orange (L1 16 from INFERNO) and tan (0 from
    # desert) — but it PASSES green, measured. The exact colour is an
    # operator-facing CONVENTION: the owner asked for magenta so that "the
    # magenta box is the machine's guess" needs no explanation at any site, on
    # any crop, in any future panel. Changing it is a workflow change, not a
    # refactor, so it must fail here first.
    assert tuple(ReviewAdjudicationPanel._MARKER_RGB) == (255, 0, 255), (
        "the fault outline is magenta by convention across the platform")


def test_the_marker_colour_cannot_be_confused_with_DESERT_RGB():
    """The other surface it is drawn on. Tan dirt and blue-grey glass are the two
    things a Permian visible crop contains; the marker must be far from both, or
    the outline disappears into exactly the terrain the operator is judging."""
    import numpy as np

    marker = np.array(ReviewAdjudicationPanel._MARKER_RGB, dtype=np.int16)
    scene = {
        "tan dirt": (194, 154, 108),
        "dry grass": (170, 160, 90),
        "module glass": (40, 45, 60),
        "white frame": (245, 245, 245),
        "row shadow": (30, 30, 34),
    }
    for name, rgb in scene.items():
        d = int(np.abs(np.array(rgb, dtype=np.int16) - marker).sum())
        assert d > 150, f"marker is only L1 {d} from {name} {rgb}"
