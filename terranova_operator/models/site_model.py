from __future__ import annotations

"""Qt table model for the per-customer site / inspection list.

A "site" in the on-disk layout is one folder per inspection (the folder
name encodes flight date), so a single customer's sites list reads as
their inspection history — most recent flight at the top after sorting
by ``flight_date``. The view layer enables ``setSortingEnabled`` and
the default sort is by flight date descending.

PR #2 ships read-only. The "New Inspection" affordance lives on the
screen, not on the model.
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from terranova_operator.services.customers import Site

COLUMN_NAME = 0
COLUMN_FLIGHT_DATE = 1
COLUMN_CAPACITY_MW = 2
COLUMN_LOCATION = 3
COLUMN_AIRCRAFT = 4
COLUMN_SHORT_ID = 5

_HEADERS: tuple[str, ...] = (
    "Site",
    "Flight date",
    "Capacity MW",
    "Location",
    "Aircraft",
    "Short id",
)


class SiteTableModel(QAbstractTableModel):
    def __init__(self, sites: list[Site] | None = None, parent=None) -> None:
        super().__init__(parent)
        self._sites: list[Site] = list(sites or [])

    def set_sites(self, sites: list[Site]) -> None:
        self.beginResetModel()
        self._sites = list(sites)
        self.endResetModel()

    def site_at(self, row: int) -> Site | None:
        if 0 <= row < len(self._sites):
            return self._sites[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._sites)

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

        site = self._sites[index.row()]
        column = index.column()

        if column == COLUMN_NAME:
            return site.name or site.short_id
        if column == COLUMN_FLIGHT_DATE:
            return site.flight_date
        if column == COLUMN_CAPACITY_MW:
            return f"{site.capacity_mw:g}" if site.capacity_mw else ""
        if column == COLUMN_LOCATION:
            return site.location
        if column == COLUMN_AIRCRAFT:
            return site.aircraft
        if column == COLUMN_SHORT_ID:
            return site.short_id
        return None
