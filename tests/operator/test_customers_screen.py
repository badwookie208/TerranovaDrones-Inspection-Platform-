from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QModelIndex

from terranova_operator.screens.customers import CustomersScreen


def test_screen_loads_customers_from_repo(qtbot, synthetic_repo):
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 2


def test_filter_narrows_visible_rows(qtbot, synthetic_repo):
    from PySide6.QtWidgets import QLineEdit, QTableView

    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    line_edit = screen.findChild(QLineEdit)
    line_edit.setText("acme")

    table = screen.findChild(QTableView)
    assert table.model().rowCount() == 1


def test_double_click_emits_customer_selected(qtbot, synthetic_repo):
    from PySide6.QtWidgets import QTableView

    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    table = screen.findChild(QTableView)
    first_proxy_index = table.model().index(0, 0)
    with qtbot.waitSignal(screen.customerSelected, timeout=500) as blocker:
        screen._on_activated(first_proxy_index)
    assert blocker.args[0] in {"acme", "permian"}


def test_activated_with_invalid_index_does_not_emit(qtbot, synthetic_repo):
    screen = CustomersScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)
    received = []
    screen.customerSelected.connect(received.append)
    screen._on_activated(QModelIndex())
    assert received == []
