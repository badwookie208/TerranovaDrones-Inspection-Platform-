from __future__ import annotations

"""Unsaved adjudications must survive navigation, a site rebind, and a close.

🔴 THE DEFECT. `ReviewAdjudicationPanel.refresh()` began with an unconditional
`self._pending = {}`, and the shell calls `refresh()` on EVERY entry into a
pipeline panel (`InspectionIntakeScreen._on_section_changed`). Adjudicate twenty
detections, click Punchlist to check a number, click back — all twenty gone, in
silence, with the stats line resetting to "0 adjudicated · 20 left". Driven
through the real screen before the fix:

    after adjudicating       : 1
    after Punchlist + back   : 0

This is the one screen whose output is irreplaceable human labour. Every verdict
is a field-defect label, and the train-detectors arc exists because we do not
have enough of them; a re-run regenerates `queue.json` but nothing regenerates a
technician's judgement.

🔑 THE FIX PERSISTS RATHER THAN GUARDS. Adjudications live in their own
`adjudications.json` and `save()` merges over what is already there, so writing
partial work is harmless and idempotent — there is no "discard my labels"
workflow for an early save to break. Guarding `refresh()` instead would have
left the same work exposed to a rebind, a close, or a crash.
"""

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tnv.review_queue import capture_review_queue, load_adjudications
from terranova_operator.screens.pipeline_panels.review_adjudication import (
    ReviewAdjudicationPanel,
)


def _make_site(repo_root: Path, n: int = 3, short_id: str = "s1") -> Path:
    site = repo_root / "sites" / short_id
    (site / "analysis").mkdir(parents=True, exist_ok=True)
    (site / "site.toml").write_text(
        f'[site]\nshort_id = "{short_id}"\nname = "S"\n', encoding="utf-8")
    (site / "analysis" / "detect_summary.json").write_text(
        json.dumps({"unpublishable": True, "unpublishable_reasons": ["not -prod"]}),
        encoding="utf-8")
    (site / "analysis" / "anomalies.json").write_text(
        json.dumps([{"id": f"d{i}", "delta_t_c": 9.0 - i} for i in range(n)]),
        encoding="utf-8")
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    return site


def _panel(qtbot, repo_root: Path, short_id: str = "s1") -> ReviewAdjudicationPanel:
    panel = ReviewAdjudicationPanel(repo_root)
    qtbot.addWidget(panel)
    panel.set_site(short_id, "solar")
    return panel


# --------------------------------------------------------------------------- #
# The wipe                                                                     #
# --------------------------------------------------------------------------- #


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


def test_navigating_away_and_back_keeps_every_verdict(qtbot, tmp_path):
    """🔴 THE DEFECT ITSELF. `refresh()` is what a sub-nav click runs."""
    _make_site(tmp_path, n=3)
    panel = _panel(qtbot, tmp_path)
    for i in range(3):
        panel.set_verdict(f"d{i}", "confirmed", "single_cell_hotspot")

    panel.refresh()

    assert len(panel.pending()) == 3
    assert panel.pending()["d0"] == {
        "verdict": "confirmed", "verdict_class": "single_cell_hotspot"}


def test_the_stats_line_does_not_reset(qtbot, tmp_path):
    """The operator's only progress indicator. Reading "0 adjudicated · 3 left"
    after doing three is how the loss was survivable enough to go unnoticed."""
    _make_site(tmp_path, n=3)
    panel = _panel(qtbot, tmp_path)
    for i in range(3):
        panel.set_verdict(f"d{i}", "rejected")
    before = panel._stats_label.text()

    panel.refresh()

    assert panel._stats_label.text() == before
    assert "3 adjudicated" in before


def test_it_survives_a_round_trip_through_the_real_screen(qtbot, tmp_path):
    """End-to-end through the shell that causes it: click another pipeline
    section, then click back. Nothing in the panel's own API is involved."""
    from terranova_operator.screens.inspection_intake import InspectionIntakeScreen

    _make_site(tmp_path, n=2)
    screen = InspectionIntakeScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.open_submitted_inspection("s1") == ""

    panels = screen.pipeline_panels()
    review = next(p for p in panels if p.section_title == "Review queue")
    review_row = screen._intake_panel_count + panels.index(review)
    screen._sub_nav.setCurrentRow(review_row)
    review.set_verdict("d0", "confirmed", "single_cell_hotspot")

    screen._sub_nav.setCurrentRow(review_row - 1)     # Punchlist
    screen._sub_nav.setCurrentRow(review_row)         # back

    assert len(review.pending()) == 1


def test_the_work_is_on_disk_not_merely_in_memory(qtbot, tmp_path):
    """Persisting is the mechanism, so assert the file — an in-memory-only fix
    would still lose everything to a crash or a kill."""
    site = _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")

    panel.refresh()

    assert _decisions(load_adjudications(site)) == {
        "d0": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"}}


def test_clearing_a_verdict_also_sticks(qtbot, tmp_path):
    """A removal is unsaved work too. `save()` is authoritative for loaded ids,
    so the flush is what makes a cleared verdict stay cleared — otherwise the
    reload would helpfully resurrect it from disk."""
    site = _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")
    panel.save()

    panel.set_verdict("d0", None)
    panel.refresh()

    assert "d0" not in panel.pending()
    assert _decisions(load_adjudications(site)) == {}


# --------------------------------------------------------------------------- #
# Not writing when there is nothing to write                                   #
# --------------------------------------------------------------------------- #


def test_mere_navigation_does_not_touch_the_disk(qtbot, tmp_path):
    """Entering the panel and leaving must not create `adjudications.json`.
    A file that appears without the operator deciding anything is a lie about
    the state of the review, and it would show up in every diff and backup."""
    site = _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)

    panel.refresh()
    panel.refresh()

    assert not (site / "review_queue" / "adjudications.json").exists()


def test_pressing_save_clears_the_unsaved_marker(qtbot, tmp_path):
    """The flag's contract, asserted at the moment it changes rather than after
    a later flush happens to clear it. Left set, the panel rewrites an unchanged
    file on every navigation, and any future "you have unsaved work" prompt
    would fire immediately after the operator saved."""
    _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")
    assert panel.has_unsaved_adjudications() is True

    panel.save()

    assert panel.has_unsaved_adjudications() is False


def test_a_verdict_loaded_from_disk_is_not_treated_as_unsaved(qtbot, tmp_path):
    """Overlaying saved verdicts on load must not mark the panel dirty, or every
    visit would rewrite a file whose content did not change."""
    _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")
    panel.save()

    panel.refresh()

    assert panel.has_unsaved_adjudications() is False
    assert len(panel.pending()) == 1, "the saved verdict should still be shown"


# --------------------------------------------------------------------------- #
# Rebind and close                                                             #
# --------------------------------------------------------------------------- #


def test_switching_site_flushes_to_the_OLD_site(qtbot, tmp_path):
    """🔑 The ordering that makes this safe: `PipelinePanelBase.set_site` calls
    `reset_for_new_site()` BEFORE assigning the new short_id, so the flush lands
    in the directory the verdicts belong to. Writing them under site B would be
    worse than losing them — they would be labels attributed to the wrong site,
    and possibly the wrong customer."""
    site_a = _make_site(tmp_path, n=2, short_id="site-a")
    site_b = _make_site(tmp_path, n=2, short_id="site-b")
    panel = _panel(qtbot, tmp_path, "site-a")
    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")

    panel.set_site("site-b", "solar")

    assert _decisions(load_adjudications(site_a)) == {
        "d0": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"}}
    assert load_adjudications(site_b) == {}
    assert panel.pending() == {}, "site A's verdicts must not show under site B"


def test_closing_the_app_flushes(qtbot, tmp_path):
    """`shutdown()` is called for every panel by the shell's closeEvent (#566).
    An operator who adjudicates and then closes the window has done nothing
    wrong."""
    site = _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d1", "unsure")

    panel.shutdown()

    assert _decisions(load_adjudications(site)) == {"d1": {"verdict": "unsure",
                                               "verdict_class": None}}


def test_the_shell_shuts_this_panel_down(qtbot, tmp_path):
    """Pins the wiring, not just the method: `shutdown_panels` iterates every
    panel, so a rename or a moved loop would silently unhook it."""
    from terranova_operator.screens.inspection_intake import InspectionIntakeScreen

    site = _make_site(tmp_path, n=2)
    screen = InspectionIntakeScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    screen.open_submitted_inspection("s1")
    review = next(p for p in screen.pipeline_panels()
                  if p.section_title == "Review queue")
    review.set_verdict("d0", "rejected")

    screen.shutdown_panels()

    assert _decisions(load_adjudications(site)) == {"d0": {"verdict": "rejected",
                                               "verdict_class": None}}


# --------------------------------------------------------------------------- #
# When the flush itself fails                                                  #
# --------------------------------------------------------------------------- #


def test_a_failed_flush_keeps_the_verdicts_on_screen(qtbot, tmp_path, monkeypatch):
    """🔴 The trap in a persist-based fix: if the write fails, `refresh()` must
    not go on to clear anyway — that would convert a disk problem into exactly
    the data loss this whole change exists to prevent. `save()` already raises
    an operator-facing dialog; the panel keeps the work and stays dirty so the
    next flush (or the Save button) retries it."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")

    monkeypatch.setattr(mod.QMessageBox, "critical", lambda *a, **kw: None)
    monkeypatch.setattr(
        mod, "save_adjudications",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("disk full")))

    panel.refresh()

    assert panel.pending()["d0"] == {
        "verdict": "confirmed", "verdict_class": "single_cell_hotspot"}
    assert panel.has_unsaved_adjudications() is True
    assert "NOT saved" in panel.status_text()


def test_a_carried_verdict_wins_over_the_stale_file(qtbot, tmp_path, monkeypatch):
    """The failed write means disk is OLDER than the panel. Re-overlaying it
    would silently revert the operator's change to the previous value while
    leaving the panel looking like it accepted the edit."""
    import terranova_operator.screens.pipeline_panels.review_adjudication as mod

    _make_site(tmp_path, n=2)
    panel = _panel(qtbot, tmp_path)
    panel.set_verdict("d0", "rejected")
    panel.save()                                   # disk now says "rejected"

    panel.set_verdict("d0", "confirmed", "single_cell_hotspot")
    monkeypatch.setattr(mod.QMessageBox, "critical", lambda *a, **kw: None)
    monkeypatch.setattr(
        mod, "save_adjudications",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("disk full")))

    panel.refresh()

    assert panel.pending()["d0"]["verdict"] == "confirmed"
