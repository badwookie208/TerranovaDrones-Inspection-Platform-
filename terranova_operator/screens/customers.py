from __future__ import annotations

"""Customers screen — QTableView with New + Edit affordances.

Listing path was shipped read-only in PR #31. Create + edit land
here: a button row above the table opens a :class:`CustomerFormDialog`
for either a fresh customer or the currently selected row. On save
the screen refreshes its model so the new / updated row shows
immediately, then re-emits :attr:`customerSelected` so the
MainWindow can route the operator into the Sites view for the new
record if they want to continue with an inspection.

Double-click keeps the original behaviour (navigate to Sites for
the selected customer) — operator's most-common gesture stays the
same; Edit is opt-in via the button.
"""

from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.models.customer_model import (
    COLUMN_NAME,
    COLUMN_SLUG,
    CustomerTableModel,
)
from terranova_operator.screens.customer_form import CustomerFormDialog
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.customer_write import (
    archive_customer,
    can_delete_customer,
)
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

        self._new_btn = QPushButton("New customer…", self)
        self._new_btn.setObjectName("customersNewButton")
        self._new_btn.clicked.connect(self._open_new_dialog)
        header_row.addWidget(self._new_btn)

        self._edit_btn = QPushButton("Edit selected…", self)
        self._edit_btn.setObjectName("customersEditButton")
        self._edit_btn.setEnabled(False)
        self._edit_btn.clicked.connect(self._open_edit_dialog)
        header_row.addWidget(self._edit_btn)

        self._delete_btn = QPushButton("Delete…", self)
        self._delete_btn.setObjectName("customersDeleteButton")
        self._delete_btn.setEnabled(False)
        self._delete_btn.clicked.connect(self._open_delete_dialog)
        header_row.addWidget(self._delete_btn)

        self._filter = QLineEdit(self)
        self._filter.setPlaceholderText("Filter by name or short ID…")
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
        self._table.selectionModel().selectionChanged.connect(self._refresh_edit_enabled)
        self._table.selectionModel().currentRowChanged.connect(self._refresh_edit_enabled)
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
        if not customers:
            self._status.setText("No customers — click 'New customer…' to add one.")
        else:
            self._status.setText(
                f"{len(customers)} customer{'s' if len(customers) != 1 else ''}"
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

    def _refresh_edit_enabled(self, *_args) -> None:
        # Called by both selectionChanged (row select) and currentRowChanged
        # (programmatic setCurrentIndex). One handler keeps the button
        # state honest regardless of which path the user / test took.
        has_selection = self.selected_customer() is not None
        self._edit_btn.setEnabled(has_selection)
        self._delete_btn.setEnabled(has_selection)

    def _on_activated(self, proxy_index) -> None:
        if not proxy_index.isValid():
            return
        source_index = self._proxy.mapToSource(proxy_index)
        customer = self._model.customer_at(source_index.row())
        if customer is not None:
            self.customerSelected.emit(customer.slug)

    def _open_new_dialog(self) -> None:
        dialog = CustomerFormDialog(self._repo_root, parent=self)
        dialog.customerSaved.connect(self._on_customer_saved)
        dialog.exec()

    def _open_edit_dialog(self) -> None:
        customer = self.selected_customer()
        if customer is None:
            return
        dialog = CustomerFormDialog(
            self._repo_root, slug_to_edit=customer.slug, parent=self
        )
        dialog.customerSaved.connect(self._on_customer_saved)
        dialog.exec()

    def _open_delete_dialog(self) -> None:
        customer = self.selected_customer()
        if customer is None:
            return
        allowed, reason = can_delete_customer(self._repo_root, customer.slug)
        if not allowed:
            QMessageBox.information(
                self,
                "Cannot delete customer",
                f"{customer.display_name} ({customer.slug}) cannot be archived "
                f"yet.\n\n{reason}",
            )
            return
        answer = QMessageBox.question(
            self,
            "Archive customer?",
            (
                f"Archive {customer.display_name} ({customer.slug})?\n\n"
                f"The customer directory will be renamed to a hidden "
                f"'.archived-{customer.slug}-<timestamp>' folder under "
                f"customers/. It will disappear from this list but stays on "
                f"disk so you can recover it from a file manager."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            archive_customer(self._repo_root, customer.slug)
        except (OSError, RuntimeError, FileNotFoundError) as exc:
            QMessageBox.critical(
                self, "Archive failed", f"Could not archive customer: {exc}"
            )
            return
        self.refresh()

    def _on_customer_saved(self, slug: str) -> None:
        self.refresh()
        # Move selection onto the saved row so Edit re-targets it cleanly.
        for row in range(self._model.rowCount()):
            if self._model.data(self._model.index(row, COLUMN_SLUG)) == slug:
                proxy_index = self._proxy.mapFromSource(self._model.index(row, COLUMN_NAME))
                if proxy_index.isValid():
                    self._table.setCurrentIndex(proxy_index)
                break
