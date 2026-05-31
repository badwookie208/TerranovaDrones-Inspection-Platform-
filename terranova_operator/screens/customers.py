from __future__ import annotations

"""Customers screen — read-only QTableView over customers/ on disk.

PR #2 ships read-only: load the customers, render them, emit
``customerSelected(slug)`` when a row is activated, and expose a
filter line edit. New / edit / delete come in a later PR alongside
the form modal and validation wired against bin/tnv-new-customer.ps1
field rules.
"""

from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.models.customer_model import (
    COLUMN_NAME,
    COLUMN_SLUG,
    CustomerTableModel,
)
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.customers import (
    Customer,
    load_customers,
    load_sites,
    site_counts_by_customer,
)


class CustomersScreen(QWidget):
    customerSelected = Signal(str)

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()

        self._model = CustomerTableModel()
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._model)
        self._proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._proxy.setFilterKeyColumn(-1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.addWidget(QLabel("Customers", self))
        header_row.addStretch(1)

        self._filter = QLineEdit(self)
        self._filter.setPlaceholderText("Filter by name or slug…")
        self._filter.setClearButtonEnabled(True)
        self._filter.setMaximumWidth(280)
        self._filter.textChanged.connect(self._proxy.setFilterFixedString)
        header_row.addWidget(self._filter)
        layout.addLayout(header_row)

        self._table = QTableView(self)
        self._table.setObjectName("customersTable")
        self._table.setModel(self._proxy)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            COLUMN_NAME, QHeaderView.ResizeMode.Stretch
        )
        self._table.activated.connect(self._on_activated)
        self._table.doubleClicked.connect(self._on_activated)
        layout.addWidget(self._table)

        self._status = QLabel("", self)
        self._status.setObjectName("customersStatus")
        layout.addWidget(self._status)

        self.refresh()

    def refresh(self) -> None:
        customers = load_customers(self._repo_root)
        sites = load_sites(self._repo_root)
        counts = site_counts_by_customer(sites)
        self._model.set_data(customers, counts)
        self._status.setText(
            f"{len(customers)} customer{'s' if len(customers) != 1 else ''} loaded "
            f"from {self._repo_root}"
        )
        self._table.sortByColumn(COLUMN_NAME, Qt.SortOrder.AscendingOrder)

    def model(self) -> CustomerTableModel:
        return self._model

    def selected_customer(self) -> Customer | None:
        index = self._table.currentIndex()
        if not index.isValid():
            return None
        source_index = self._proxy.mapToSource(index)
        return self._model.customer_at(source_index.row())

    def _on_activated(self, proxy_index) -> None:
        if not proxy_index.isValid():
            return
        source_index = self._proxy.mapToSource(proxy_index)
        customer = self._model.customer_at(source_index.row())
        if customer is not None:
            self.customerSelected.emit(customer.slug)
