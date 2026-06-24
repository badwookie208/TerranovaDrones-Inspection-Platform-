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


def test_filter_placeholder_says_short_id_not_slug(qtbot, synthetic_repo):
    """Drift-guard: filter-box placeholder uses 'short ID' phrasing,
    not 'slug', per the 2026-06-24 newcomer assessment."""
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    placeholder = screen._filter.placeholderText()
    assert placeholder == "Filter by name or short ID…", placeholder


def test_status_footer_does_not_leak_repo_path(qtbot, synthetic_repo):
    """Drift-guard: the Customers screen status footer no longer
    surfaces the full filesystem path of the repo. Per the 2026-06-24
    newcomer assessment — a no-code hire reads the path and wonders
    what 'repo' means / whether they're in the wrong folder.
    """
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    text = screen._status.text()
    # The exact text depends on customer count, but it must NEVER
    # contain the repo path or the word 'from'.
    assert str(synthetic_repo) not in text, text
    assert " from " not in text, text


def test_status_footer_empty_state_invites_action(qtbot, tmp_path):
    """The empty-state copy points the operator at the New customer
    button rather than the dev-readable '0 customers loaded from <path>'."""
    screen = CustomersScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    text = screen._status.text()
    assert "New customer" in text, text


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


# ---------------------------------------------------------------------------
# Delete (archive) flow
# ---------------------------------------------------------------------------


def test_delete_button_present_and_disabled_without_selection(
    qtbot, synthetic_repo
):
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen._delete_btn.isEnabled() is False


def test_delete_button_enables_with_selection(qtbot, synthetic_repo):
    from PySide6.QtWidgets import QTableView

    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    table = screen.findChild(QTableView)
    table.setCurrentIndex(table.model().index(0, 0))
    assert screen._delete_btn.isEnabled() is True


def test_delete_blocked_when_customer_has_sites(
    qtbot, synthetic_repo, monkeypatch
):
    """synthetic_repo includes acme with bound sites; clicking Delete
    should surface a "Cannot delete" message and not archive."""
    from PySide6.QtWidgets import QMessageBox, QTableView

    info_calls: list[str] = []
    monkeypatch.setattr(
        "terranova_operator.screens.customers.QMessageBox.information",
        lambda parent, title, text: info_calls.append(text),
    )

    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    table = screen.findChild(QTableView)
    # Find the row whose slug is "acme" so we don't depend on sort order.
    for row in range(screen.model().rowCount()):
        if screen.model().data(screen.model().index(row, 1)) == "acme":  # COLUMN_SLUG = 1
            from terranova_operator.models.customer_model import COLUMN_NAME

            source_index = screen.model().index(row, COLUMN_NAME)
            proxy_index = screen._proxy.mapFromSource(source_index)
            table.setCurrentIndex(proxy_index)
            break

    screen._open_delete_dialog()
    assert info_calls, "expected the block-reason dialog to fire"
    assert "acme-east-2026-03-15" in info_calls[0]

    # Customer directory still present.
    assert (synthetic_repo / "customers" / "acme").is_dir()


def test_delete_archives_when_no_sites_bound(
    qtbot, tmp_path, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox, QTableView

    from tests.operator.conftest import make_synthetic_customer

    make_synthetic_customer(tmp_path, "orphan", legal_name="Orphan Co")

    monkeypatch.setattr(
        "terranova_operator.screens.customers.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Yes,
    )

    screen = CustomersScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    table = screen.findChild(QTableView)
    table.setCurrentIndex(table.model().index(0, 0))

    assert screen.model().rowCount() == 1
    screen._open_delete_dialog()
    assert screen.model().rowCount() == 0
    assert not (tmp_path / "customers" / "orphan").is_dir()
    archived = list((tmp_path / "customers").glob(".archived-orphan-*"))
    assert len(archived) == 1


def test_delete_cancel_keeps_customer(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QTableView

    from tests.operator.conftest import make_synthetic_customer

    make_synthetic_customer(tmp_path, "orphan", legal_name="Orphan Co")

    monkeypatch.setattr(
        "terranova_operator.screens.customers.QMessageBox.question",
        lambda *args, **kwargs: QMessageBox.StandardButton.Cancel,
    )

    screen = CustomersScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    table = screen.findChild(QTableView)
    table.setCurrentIndex(table.model().index(0, 0))

    screen._open_delete_dialog()
    assert (tmp_path / "customers" / "orphan").is_dir()
