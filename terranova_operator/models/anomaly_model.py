from __future__ import annotations

"""Qt table model for the classified-anomaly punchlist.

Columns mirror what the operator needs to triage a deliverable before
shipping it: address (INV/STR/MOD), class, severity + priority pill,
delta T, confidence, kW affected, annual $ loss. The priority column
paints its background per HelioSight's P0-P3 colors (the salvage
work documented in the project memory — `tnv.classify.SEVERITY_TO_PRIORITY`
is the source of truth for the mapping).
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor

from tnv.classify import ClassifiedAnomaly, SEVERITY_TO_PRIORITY


COLUMN_PRIORITY = 0
COLUMN_ADDRESS = 1
COLUMN_CLASS = 2
COLUMN_SEVERITY = 3
COLUMN_DELTA_T = 4
COLUMN_CONFIDENCE = 5
COLUMN_KW = 6
COLUMN_LOSS = 7

_HEADERS: tuple[str, ...] = (
    "Priority",
    "Address",
    "Class",
    "Severity",
    "ΔT (°C)",
    "Confidence",
    "kW lost",
    "Annual $ loss",
)


_PRIORITY_COLOR: dict[str, QColor] = {
    "P0": QColor(244, 67, 54),   # red 500 — immediate action
    "P1": QColor(255, 152, 0),   # orange 500 — high
    "P2": QColor(255, 235, 59),  # yellow 500 — medium
    "P3": QColor(139, 195, 74),  # light green 500 — low
}


def priority_color(priority: str) -> QColor | None:
    return _PRIORITY_COLOR.get(priority)


class AnomalyTableModel(QAbstractTableModel):
    def __init__(
        self, anomalies: list[ClassifiedAnomaly] | None = None, parent=None
    ) -> None:
        super().__init__(parent)
        self._anomalies: list[ClassifiedAnomaly] = list(anomalies or [])

    def set_anomalies(self, anomalies: list[ClassifiedAnomaly]) -> None:
        self.beginResetModel()
        self._anomalies = list(anomalies)
        self.endResetModel()

    def anomaly_at(self, row: int) -> ClassifiedAnomaly | None:
        if 0 <= row < len(self._anomalies):
            return self._anomalies[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._anomalies)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(_HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return _HEADERS[section]
        return section + 1

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None

        anomaly = self._anomalies[index.row()]
        column = index.column()

        # Trust the priority stored on the anomaly; fall back to the
        # SEVERITY_TO_PRIORITY mapping for older anomalies that predate
        # the HelioSight salvage (priority default = "P3").
        priority = anomaly.priority or SEVERITY_TO_PRIORITY.get(
            anomaly.severity, "P3"
        )

        if role == Qt.ItemDataRole.DisplayRole:
            if column == COLUMN_PRIORITY:
                return priority
            if column == COLUMN_ADDRESS:
                return anomaly.address or anomaly.id
            if column == COLUMN_CLASS:
                return anomaly.class_name
            if column == COLUMN_SEVERITY:
                return anomaly.severity
            if column == COLUMN_DELTA_T:
                return f"{anomaly.delta_t_c:+.1f}"
            if column == COLUMN_CONFIDENCE:
                return f"{anomaly.confidence:.2f}"
            if column == COLUMN_KW:
                return f"{anomaly.kw_affected:.2f}"
            if column == COLUMN_LOSS:
                return f"${anomaly.annual_loss_usd:,.0f}"
            return None

        if role == Qt.ItemDataRole.BackgroundRole and column == COLUMN_PRIORITY:
            color = priority_color(priority)
            return QBrush(color) if color else None

        return None
