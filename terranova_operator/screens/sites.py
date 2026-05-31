from __future__ import annotations

"""Sites screen — customer picker + per-customer inspection list.

Each row is one site folder under ``<repo>/sites/`` (one folder per
inspection in the platform's data model — the folder name encodes the
flight date). Selecting a customer in the picker repopulates the
table; an "[Unassigned / Demo]" entry surfaces orphan sites whose
``[customer].slug`` is empty or points at no on-disk customer.

The "New Inspection" button is a stub in PR #2: the wizard lands in
PR #4 and the stub click is wired only to assert the affordance is
reachable.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.models.site_model import (
    COLUMN_FLIGHT_DATE,
    COLUMN_NAME,
    SiteTableModel,
)
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.customers import (
    Customer,
    Site,
    load_customers,
    load_sites,
    orphan_sites,
    sites_for_customer,
)

UNASSIGNED_SLUG = "__unassigned__"
UNASSIGNED_LABEL = "[Unassigned / Demo]"


class SitesScreen(QWidget):
    newInspectionRequested = Signal(str)

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()

        self._customers: list[Customer] = []
        self._sites: list[Site] = []

        self._model = SiteTableModel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Customer:", self))

        self._customer_picker = QComboBox(self)
        self._customer_picker.setObjectName("customerPicker")
        self._customer_picker.setMinimumWidth(280)
        self._customer_picker.currentIndexChanged.connect(self._on_customer_changed)
        top_row.addWidget(self._customer_picker)

        top_row.addStretch(1)

        self._new_inspection_btn = QPushButton("New inspection…", self)
        self._new_inspection_btn.setObjectName("newInspectionButton")
        self._new_inspection_btn.clicked.connect(self._on_new_inspection_clicked)
        top_row.addWidget(self._new_inspection_btn)
        layout.addLayout(top_row)

        self._table = QTableView(self)
        self._table.setObjectName("sitesTable")
        self._table.setModel(self._model)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            COLUMN_NAME, QHeaderView.ResizeMode.Stretch
        )
        layout.addWidget(self._table)

        self._status = QLabel("", self)
        self._status.setObjectName("sitesStatus")
        layout.addWidget(self._status)

        self.refresh()

    def refresh(self) -> None:
        self._customers = load_customers(self._repo_root)
        self._sites = load_sites(self._repo_root)
        self._rebuild_customer_picker()
        self._apply_filter()

    def select_customer(self, slug: str) -> None:
        for index in range(self._customer_picker.count()):
            if self._customer_picker.itemData(index) == slug:
                self._customer_picker.setCurrentIndex(index)
                return

    def selected_customer_slug(self) -> str | None:
        data = self._customer_picker.currentData()
        return data if isinstance(data, str) else None

    def site_at_row(self, row: int) -> Site | None:
        return self._model.site_at(row)

    def _rebuild_customer_picker(self) -> None:
        prior_slug = self.selected_customer_slug()
        self._customer_picker.blockSignals(True)
        self._customer_picker.clear()

        known_slugs = {c.slug for c in self._customers}
        orphans = orphan_sites(self._sites, known_slugs)

        for customer in self._customers:
            self._customer_picker.addItem(customer.display_name, customer.slug)
        if orphans:
            self._customer_picker.addItem(UNASSIGNED_LABEL, UNASSIGNED_SLUG)

        if prior_slug is not None:
            for index in range(self._customer_picker.count()):
                if self._customer_picker.itemData(index) == prior_slug:
                    self._customer_picker.setCurrentIndex(index)
                    break

        self._customer_picker.blockSignals(False)

    def _apply_filter(self) -> None:
        slug = self.selected_customer_slug()
        if slug is None:
            self._model.set_sites([])
            self._status.setText("No customer selected.")
            return

        if slug == UNASSIGNED_SLUG:
            known_slugs = {c.slug for c in self._customers}
            visible = orphan_sites(self._sites, known_slugs)
            label = UNASSIGNED_LABEL
        else:
            visible = sites_for_customer(self._sites, slug)
            label = next((c.display_name for c in self._customers if c.slug == slug), slug)

        self._model.set_sites(visible)
        self._table.sortByColumn(COLUMN_FLIGHT_DATE, Qt.SortOrder.DescendingOrder)
        self._status.setText(
            f"{len(visible)} inspection{'s' if len(visible) != 1 else ''} for {label}"
        )

    def _on_customer_changed(self, _index: int) -> None:
        self._apply_filter()

    def _on_new_inspection_clicked(self) -> None:
        slug = self.selected_customer_slug() or ""
        self.newInspectionRequested.emit(slug)
