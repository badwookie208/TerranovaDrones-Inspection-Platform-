from __future__ import annotations

"""Qt table model for :class:`tnv.basestation_profiles.BasestationProfile`
records.

G8 PR β2a. Mirrors :class:`AircraftTableModel` — reset-based refresh (volumes
are a handful of base stations per operator org, not thousands), ``data()``
returns display strings, and ``basestation_at(row)`` returns the underlying
dataclass for selection-driven actions in the screen.

⚠️ ``basestation_at`` TAKES A **SOURCE** ROW, NOT A VIEW ROW. The β2b screen
puts a :class:`QSortFilterProxyModel` in front of this model, so a view row and
a source row are different numbers the moment the operator clicks a column
header. Every caller must ``mapToSource()`` first. This is not hypothetical:
#577 fixed exactly this bug elsewhere in the app, where a sort proxy made a
row-index accessor return the NEIGHBOURING record. The aircraft screen gets it
right in both of its call sites — checked before mirroring — and β2b must too.
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from tnv.basestation_profiles import BasestationProfile

COLUMN_LABEL = 0
COLUMN_SERIAL = 1
COLUMN_MODEL = 2
COLUMN_TYPICAL_HEIGHT = 3
COLUMN_STATUS = 4

_HEADERS: tuple[str, ...] = (
    "Base station",
    "Serial",
    "Model",
    "Typical antenna height",
    "Status",
)

#: Rendered instead of a number when no prefill has been set.
#:
#: 🔑 "—" rather than "0.00 m". 0.0 is the no-prefill sentinel, and printing it
#: as a height would state that the antenna sat at ground level. That is the
#: fabrication pattern this arc exists to avoid (#590/#591), in the one place a
#: reader is most likely to read a number as a measurement.
NO_PREFILL_DISPLAY = "—"


class BasestationTableModel(QAbstractTableModel):
    def __init__(
        self,
        profiles: list[BasestationProfile] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._profiles: list[BasestationProfile] = list(profiles or [])

    def set_data(self, profiles: list[BasestationProfile]) -> None:
        self.beginResetModel()
        self._profiles = list(profiles)
        self.endResetModel()

    def basestation_at(self, row: int) -> BasestationProfile | None:
        """The profile at *row* — a **source** row. See the module docstring."""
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
        if column == COLUMN_TYPICAL_HEIGHT:
            # Labelled "typical" in the header AND rendered as a prefill, not a
            # measurement — the real height is per-flight (β3).
            if profile.typical_antenna_height_m <= 0:
                return NO_PREFILL_DISPLAY
            return f"{profile.typical_antenna_height_m:.2f} m (typical)"
        if column == COLUMN_STATUS:
            return (
                "Active" if profile.is_active
                else f"Decommissioned {profile.decommissioned_at_utc}"
            )
        return None


__all__ = [
    "COLUMN_LABEL",
    "COLUMN_MODEL",
    "COLUMN_SERIAL",
    "COLUMN_STATUS",
    "COLUMN_TYPICAL_HEIGHT",
    "NO_PREFILL_DISPLAY",
    "BasestationTableModel",
]
