from __future__ import annotations

"""Qt table model exposing :class:`terranova_operator.services.customers.Customer`
records to ``QTableView``.

The model takes a customer list and a ``{slug: site_count}`` map computed
once at construction time; refreshes happen by calling :meth:`set_data`,
which emits ``modelReset`` so any attached view re-renders. The reset
pattern is sufficient at the volumes the office operator sees (tens of
customers) and avoids the bookkeeping of fine-grained ``dataChanged``
emissions; revisit if a fleet-scale customer adds thousands of rows.
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from terranova_operator.services.customers import Customer

COLUMN_NAME = 0
COLUMN_SLUG = 1
COLUMN_SITES = 2
COLUMN_CAPACITY_MW = 3
COLUMN_CADENCE = 4
COLUMN_ONBOARDED = 5

_HEADERS: tuple[str, ...] = (
    "Customer",
    "Short ID",
    "Sites",
    "Portfolio MW",
    "Cadence",
    "Onboarded",
)


class CustomerTableModel(QAbstractTableModel):
    def __init__(
        self,
        customers: list[Customer] | None = None,
        site_counts: dict[str, int] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._customers: list[Customer] = list(customers or [])
        self._site_counts: dict[str, int] = dict(site_counts or {})

    def set_data(
        self, customers: list[Customer], site_counts: dict[str, int]
    ) -> None:
        self.beginResetModel()
        self._customers = list(customers)
        self._site_counts = dict(site_counts)
        self.endResetModel()

    def customer_at(self, row: int) -> Customer | None:
        if 0 <= row < len(self._customers):
            return self._customers[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._customers)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(_HEADERS)

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return _HEADERS[section]
        return section + 1

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role != Qt.ItemDataRole.DisplayRole:
            return None

        customer = self._customers[index.row()]
        column = index.column()

        if column == COLUMN_NAME:
            return customer.display_name
        if column == COLUMN_SLUG:
            return customer.slug
        if column == COLUMN_SITES:
            return self._site_counts.get(customer.slug, 0)
        if column == COLUMN_CAPACITY_MW:
            return f"{customer.total_capacity_mw:g}" if customer.total_capacity_mw else ""
        if column == COLUMN_CADENCE:
            return customer.inspection_cadence
        if column == COLUMN_ONBOARDED:
            return customer.date_onboarded
        return None
