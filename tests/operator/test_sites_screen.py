from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QTableView

from terranova_operator.screens.sites import (
    UNASSIGNED_LABEL,
    UNASSIGNED_SLUG,
    SitesScreen,
)


def test_picker_lists_customers_and_orphan_bucket(qtbot, synthetic_repo):
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    picker = screen._customer_picker
    labels = [picker.itemText(i) for i in range(picker.count())]
    assert UNASSIGNED_LABEL in labels
    # Two real customers + the orphan bucket.
    assert picker.count() == 3


def test_selecting_customer_filters_table(qtbot, synthetic_repo):
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.select_customer("acme")
    table = screen.findChild(QTableView)
    assert table.model().rowCount() == 2


def test_unassigned_bucket_shows_orphan_sites(qtbot, synthetic_repo):
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.select_customer(UNASSIGNED_SLUG)
    table = screen.findChild(QTableView)
    assert table.model().rowCount() == 2


def test_new_inspection_emits_with_selected_customer(qtbot, synthetic_repo):
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    screen.select_customer("permian")
    with qtbot.waitSignal(screen.newInspectionRequested, timeout=500) as blocker:
        screen._new_inspection_btn.click()
    assert blocker.args[0] == "permian"


def test_select_unknown_customer_is_a_noop(qtbot, synthetic_repo):
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    initial_slug = screen.selected_customer_slug()
    screen.select_customer("nonexistent-customer")
    assert screen.selected_customer_slug() == initial_slug


# ---------------------------------------------------------------------------
# "Continue a draft" — resume + discard unfinished inspections
# ---------------------------------------------------------------------------

from terranova_operator.services.intake_draft import (
    IntakeDraft,
    has_draft,
    save_draft,
)


def _save_draft(repo, short_id, **kw):
    d = IntakeDraft(short_id=short_id, customer_slug="acme",
                    customer_name="Acme Energy", site_name=kw.get("site_name", "Block"))
    save_draft(repo, d)
    return d


def test_no_drafts_hides_continue_section(qtbot, synthetic_repo):
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen.drafts() == []
    assert screen._drafts_list.isHidden()
    assert screen._drafts_label.isHidden()


def test_drafts_listed_when_present(qtbot, synthetic_repo):
    _save_draft(synthetic_repo, "acme-a-2026-05-31", site_name="Block A")
    _save_draft(synthetic_repo, "acme-b-2026-06-01", site_name="Block B")
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert {d.short_id for d in screen.drafts()} == {"acme-a-2026-05-31", "acme-b-2026-06-01"}
    assert not screen._drafts_list.isHidden()
    assert screen._drafts_list.count() == 2


def test_double_click_draft_emits_resume(qtbot, synthetic_repo):
    _save_draft(synthetic_repo, "acme-resume-2026-05-31")
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    item = screen._drafts_list.item(0)
    with qtbot.waitSignal(screen.resumeDraftRequested, timeout=2000) as blocker:
        screen._drafts_list.itemDoubleClicked.emit(item)
    assert blocker.args == ["acme-resume-2026-05-31"]


def test_selecting_a_draft_enables_discard(qtbot, synthetic_repo):
    _save_draft(synthetic_repo, "acme-sel-2026-05-31")
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert not screen._discard_draft_btn.isEnabled()  # nothing selected yet
    screen._drafts_list.setCurrentRow(0)
    assert screen._discard_draft_btn.isEnabled()


def test_discard_draft_deletes_file_and_refreshes(qtbot, synthetic_repo):
    _save_draft(synthetic_repo, "acme-del-2026-05-31")
    screen = SitesScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert has_draft(synthetic_repo, "acme-del-2026-05-31")

    screen.discard_draft("acme-del-2026-05-31")  # public path (no modal)

    assert not has_draft(synthetic_repo, "acme-del-2026-05-31")
    assert screen.drafts() == []
    assert screen._drafts_list.isHidden()  # section hides again when empty
