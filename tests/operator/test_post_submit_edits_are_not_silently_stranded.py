from __future__ import annotations

"""An edit made after Submit is saved, but it is NOT in site.toml — say so.

🔴 THE DEFECT, and it is not the phantom list entry the audit named. Editing any
field after Submit re-arms the autosave and recreates `.intake-draft.toml`. The
correction lands there; `site.toml` — the file `detect` actually reads — keeps
the old value. Driven before the fix:

    -- after a post-submit correction of ambient 33.9 -> 35.5
       site.toml ambient : 33.9
       draft ambient     : 35.5
       status line       : "Draft for acme-x - last saved 2026-08-08T16:03:23Z"

So the operator corrects a measured value, is told it saved, and the run uses
the old number. That is the same shape as the stranded pyranometer reading
(#555) and the wiped acquisition block (#565): an operator-entered measurement
that never reaches the pipeline, behind a surface claiming it did.

🔑 THE FIX KEEPS THE SAVE AND REMOVES THE LIE. Stopping the autosave — the
literal reading of the finding — would leave the correction in memory only, so
closing the window would lose it silently. That trades a visible wrong number
for an invisible lost one. Instead the draft still holds the edit (nothing is
lost to a crash or a close) and both surfaces now say what it is: the status
line names site.toml as not-yet-updated, and the Sites screen stops filing it
under unfinished work.
"""

import tomllib
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QMessageBox

from tests.operator.conftest import make_synthetic_customer, make_synthetic_site
from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    list_drafts,
    save_draft,
)


@pytest.fixture
def quiet_submit(monkeypatch):
    for name in ("warning", "critical", "information"):
        monkeypatch.setattr(
            f"terranova_operator.screens.intake_panels.review_submit.QMessageBox.{name}",
            lambda *a, **kw: None)
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.review_submit.QMessageBox.question",
        lambda *a, **kw: QMessageBox.StandardButton.Yes)


def _submit(qtbot, repo: Path) -> InspectionIntakeScreen:
    make_synthetic_customer(repo, "acme")
    screen = InspectionIntakeScreen(repo_root=repo)
    qtbot.addWidget(screen)
    screen.populate_from_draft(IntakeDraft(
        short_id="acme-x", customer_slug="acme", site_name="X",
        ambient_c_takeoff=33.9))
    review = screen._intake_panels[-1]
    review.populate_from_draft(screen.draft())
    review._on_submit()
    return screen


def _correct_ambient(screen: InspectionIntakeScreen, value: float) -> None:
    screen._panel_of_type(AcquisitionPanel)._ambient_takeoff.setValue(value)
    screen._save_timer.stop()
    screen._perform_autosave()


# --------------------------------------------------------------------------- #
# The status line                                                              #
# --------------------------------------------------------------------------- #


def test_the_status_line_stops_claiming_the_edit_is_applied(
    qtbot, tmp_path, quiet_submit
):
    """🔴 THE DEFECT. "last saved <timestamp>" next to a value the pipeline will
    not use is the part that makes this cost a flight rather than a click."""
    screen = _submit(qtbot, tmp_path)

    _correct_ambient(screen, 35.5)

    status = screen._status_label.text()
    assert "NOT yet in site.toml" in status
    assert "Press Submit" in status
    assert "last saved" not in status


def test_an_unfinished_draft_still_reads_normally(qtbot, tmp_path):
    """Guards the guard: the warning must not appear on genuinely unfinished
    work, or it becomes noise and stops being read."""
    make_synthetic_customer(tmp_path, "acme")
    screen = InspectionIntakeScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)

    screen.populate_from_draft(IntakeDraft(short_id="acme-new", customer_slug="acme"))

    assert "NOT yet in site.toml" not in screen._status_label.text()


def test_switching_to_another_site_drops_the_warning(qtbot, tmp_path, quiet_submit):
    """🔑 Keyed on short_id, not a bare flag. A sticky flag would label the NEXT
    site's genuinely-unfinished draft as having un-applied edits."""
    screen = _submit(qtbot, tmp_path)
    _correct_ambient(screen, 35.5)
    assert "NOT yet in site.toml" in screen._status_label.text()

    screen.populate_from_draft(IntakeDraft(short_id="acme-other", customer_slug="acme"))

    assert "NOT yet in site.toml" not in screen._status_label.text()


def test_reopening_a_submitted_site_warns_on_edit_too(qtbot, tmp_path, quiet_submit):
    """Reopening (#568) puts the operator in exactly the same position: the
    authoritative copy is site.toml and anything typed reaches it only through
    Submit. The warning has to follow that path, not just the same-session one."""
    _submit(qtbot, tmp_path)
    screen2 = InspectionIntakeScreen(repo_root=tmp_path)
    qtbot.addWidget(screen2)
    assert screen2.open_submitted_inspection("acme-x") == ""

    _correct_ambient(screen2, 36.0)

    assert "NOT yet in site.toml" in screen2._status_label.text()


def test_re_submitting_clears_the_warning_and_applies_the_edit(
    qtbot, tmp_path, quiet_submit
):
    """The way out has to work, or the warning is just an alarm with no off
    switch — and the operator learns to ignore it."""
    screen = _submit(qtbot, tmp_path)
    _correct_ambient(screen, 35.5)

    review = screen._intake_panels[-1]
    review.populate_from_draft(screen.draft())
    review._on_submit()

    doc = tomllib.loads(
        (tmp_path / "sites" / "acme-x" / "site.toml").read_text(encoding="utf-8"))
    assert doc["acquisition"]["ambient_c_takeoff"] == 35.5
    assert not (tmp_path / "sites" / "acme-x" / ".intake-draft.toml").exists()


# --------------------------------------------------------------------------- #
# The edit is still durable — the fix must not trade one loss for another      #
# --------------------------------------------------------------------------- #


def test_the_correction_survives_a_crash(qtbot, tmp_path, quiet_submit):
    """🔑 WHY THE AUTOSAVE WAS KEPT. Stopping it would have left this edit in
    memory only; closing the window would lose it with nothing said, which is
    strictly worse than showing a wrong number."""
    screen = _submit(qtbot, tmp_path)

    _correct_ambient(screen, 35.5)

    draft_file = tmp_path / "sites" / "acme-x" / ".intake-draft.toml"
    assert draft_file.is_file(), "the correction was not persisted anywhere"
    assert tomllib.loads(draft_file.read_text(encoding="utf-8"))[
        "acquisition"]["ambient_c_takeoff"] == 35.5


# --------------------------------------------------------------------------- #
# The Sites screen                                                             #
# --------------------------------------------------------------------------- #


def _drafts_repo(tmp_path: Path) -> Path:
    """One genuinely unfinished intake, and one submitted site with a leftover
    draft — the two states that used to render identically."""
    make_synthetic_customer(tmp_path, "acme")
    (tmp_path / "sites" / "acme-unfinished").mkdir(parents=True)
    save_draft(tmp_path, IntakeDraft(short_id="acme-unfinished",
                                     customer_slug="acme", site_name="Unfinished"))
    make_synthetic_site(tmp_path, "acme-submitted", name="Submitted",
                        customer_slug="acme")
    save_draft(tmp_path, IntakeDraft(short_id="acme-submitted",
                                     customer_slug="acme", site_name="Submitted"))
    return tmp_path


def test_list_drafts_distinguishes_the_two(tmp_path):
    """On disk both are just a draft file. The distinguishing fact is whether a
    site.toml sits beside it."""
    repo = _drafts_repo(tmp_path)

    by_id = {d.short_id: d for d in list_drafts(repo)}

    assert by_id["acme-unfinished"].has_site_toml is False
    assert by_id["acme-submitted"].has_site_toml is True


def test_the_row_says_the_edits_are_not_in_site_toml(qtbot, tmp_path):
    from terranova_operator.screens.sites import SitesScreen

    screen = SitesScreen(repo_root=_drafts_repo(tmp_path))
    qtbot.addWidget(screen)

    texts = [screen._drafts_list.item(i).text()
             for i in range(screen._drafts_list.count())]
    submitted = next(t for t in texts if "acme-submitted" in t)
    unfinished = next(t for t in texts if "acme-unfinished" in t)

    assert "NOT yet in site.toml" in submitted
    assert submitted.startswith("⚠")
    assert "NOT yet in site.toml" not in unfinished


def test_discarding_a_post_submit_draft_says_what_it_keeps(
    qtbot, tmp_path, monkeypatch
):
    """"Delete the unfinished draft" would tell an operator their submitted
    inspection is about to go, which stops them clearing a stale draft they
    genuinely want gone. Only the un-applied edits are discarded."""
    import terranova_operator.screens.sites as mod

    asked: list[str] = []
    monkeypatch.setattr(mod.QMessageBox, "question",
                        lambda *a, **kw: (asked.append(a[2]),
                                          mod.QMessageBox.StandardButton.No)[1])

    screen = mod.SitesScreen(repo_root=_drafts_repo(tmp_path))
    qtbot.addWidget(screen)
    row = next(i for i in range(screen._drafts_list.count())
               if "acme-submitted" in screen._drafts_list.item(i).text())
    screen._drafts_list.setCurrentRow(row)

    screen._on_discard_draft()

    assert "already submitted" in asked[0]
    assert "site.toml are untouched" in asked[0]


def test_discarding_an_unfinished_draft_still_says_it_deletes_the_intake(
    qtbot, tmp_path, monkeypatch
):
    """Guards the guard, in the other direction: an unfinished intake really is
    lost, and softening that message would be its own lie."""
    import terranova_operator.screens.sites as mod

    asked: list[str] = []
    monkeypatch.setattr(mod.QMessageBox, "question",
                        lambda *a, **kw: (asked.append(a[2]),
                                          mod.QMessageBox.StandardButton.No)[1])

    screen = mod.SitesScreen(repo_root=_drafts_repo(tmp_path))
    qtbot.addWidget(screen)
    row = next(i for i in range(screen._drafts_list.count())
               if "acme-unfinished" in screen._drafts_list.item(i).text())
    screen._drafts_list.setCurrentRow(row)

    screen._on_discard_draft()

    assert "unfinished draft" in asked[0]
    assert "already submitted" not in asked[0]
