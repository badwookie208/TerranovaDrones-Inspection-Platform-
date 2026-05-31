from __future__ import annotations

"""Integration tests for the New + Edit affordances added to the
Customers screen in this PR. The general read-only screen behaviour
is still covered by test_customers_screen.py.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.screens.customers import CustomersScreen
from terranova_operator.services.customer_write import slug_exists


def test_new_button_present_and_enabled(qtbot, synthetic_repo):
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen._new_btn.isEnabled() is True


def test_edit_button_disabled_with_no_selection(qtbot, synthetic_repo):
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen._edit_btn.isEnabled() is False


def test_edit_button_enables_when_row_selected(qtbot, synthetic_repo):
    from PySide6.QtCore import QItemSelection, QItemSelectionModel
    from PySide6.QtWidgets import QTableView

    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    table = screen.findChild(QTableView)
    proxy_index = table.model().index(0, 0)
    # selectionChanged fires when the selection model emits — drive it
    # through select(QItemSelection, flags) which is the API the lambda
    # is connected to.
    selection = QItemSelection(proxy_index, proxy_index)
    table.selectionModel().select(
        selection,
        QItemSelectionModel.SelectionFlag.ClearAndSelect
        | QItemSelectionModel.SelectionFlag.Rows,
    )
    table.setCurrentIndex(proxy_index)
    assert screen._edit_btn.isEnabled() is True


def test_on_customer_saved_refreshes_and_selects(qtbot, tmp_path, monkeypatch):
    # Empty repo so save creates a brand new customer; the screen should
    # then refresh and the new row should be selectable.
    screen = CustomersScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 0

    # Side-step the dialog: drive _on_customer_saved against a real
    # on-disk save the screen would have triggered.
    from terranova_operator.services.customer_write import (
        CustomerPayload,
        save_customer,
    )

    save_customer(
        tmp_path,
        CustomerPayload(slug="acme", legal_name="Acme Energy"),
    )
    screen._on_customer_saved("acme")
    assert screen.model().rowCount() == 1
    assert slug_exists(tmp_path, "acme")


def test_open_dialogs_can_be_constructed(qtbot, synthetic_repo, monkeypatch):
    """Both _open_new_dialog and _open_edit_dialog construct a dialog
    without exec; we monkeypatch exec to avoid blocking the test."""
    from terranova_operator.screens.customer_form import CustomerFormDialog
    from PySide6.QtWidgets import QTableView

    monkeypatch.setattr(CustomerFormDialog, "exec", lambda self: 0)
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    # Select a row to enable edit.
    table = screen.findChild(QTableView)
    table.setCurrentIndex(table.model().index(0, 0))

    # Should not raise.
    screen._open_new_dialog()
    screen._open_edit_dialog()
