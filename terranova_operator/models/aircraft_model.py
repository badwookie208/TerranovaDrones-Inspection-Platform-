from __future__ import annotations

"""Qt table model for :class:`tnv.aircraft_profiles.AircraftProfile`
records.

Mirrors :class:`terranova_operator.models.customer_model.CustomerTableModel`'s
shape — reset-based refresh (volumes are tens of profiles per
operator org, not thousands) + ``data()`` returns display strings
+ ``aircraft_at(row)`` returns the underlying dataclass for
selection-driven actions in the screen.
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from tnv.aircraft_profiles import AircraftProfile

COLUMN_LABEL = 0
COLUMN_SERIAL = 1
COLUMN_MODEL = 2
COLUMN_NUC = 3
COLUMN_CAL_DATE = 4
COLUMN_STATUS = 5

_HEADERS: tuple[str, ...] = (
    "Aircraft",
    "Serial",
    "Model",
    "Last NUC",
    "Last factory cal",
    "Status",
)


class AircraftTableModel(QAbstractTableModel):
    def __init__(
        self,
        profiles: list[AircraftProfile] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._profiles: list[AircraftProfile] = list(profiles or [])

    def set_data(self, profiles: list[AircraftProfile]) -> None:
        self.beginResetModel()
        self._profiles = list(profiles)
        self.endResetModel()

    def aircraft_at(self, row: int) -> AircraftProfile | None:
        if 0 <= row < len(self._profiles):
            return self._profiles[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._profiles)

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
        profile = self._profiles[index.row()]
        column = index.column()
        if column == COLUMN_LABEL:
            return profile.display_name or profile.serial
        if column == COLUMN_SERIAL:
            return profile.serial
        if column == COLUMN_MODEL:
            return profile.model
        if column == COLUMN_NUC:
            return profile.nuc_last_done_utc
        if column == COLUMN_CAL_DATE:
            return profile.calibration_date_utc
        if column == COLUMN_STATUS:
            return (
                "Active" if profile.is_active
                else f"Decommissioned {profile.decommissioned_at_utc}"
            )
        return None


__all__ = [
    "COLUMN_CAL_DATE",
    "COLUMN_LABEL",
    "COLUMN_MODEL",
    "COLUMN_NUC",
    "COLUMN_SERIAL",
    "COLUMN_STATUS",
    "AircraftTableModel",
]
