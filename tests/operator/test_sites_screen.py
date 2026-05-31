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
