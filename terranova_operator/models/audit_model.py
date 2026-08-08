from __future__ import annotations

"""Qt table model for audit-log events.

Columns mirror the audit-event schema in :mod:`tnv.audit_log` (see
the module docstring there for the canonical event shape). The
Severity column paints its background per severity tier so warnings
and errors stand out when scanning a long log.
"""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from terranova_operator.models._sortable import (
    SortableTableModel,
    as_float,
    as_text,
)
from PySide6.QtGui import QBrush, QColor

COLUMN_TIMESTAMP = 0
COLUMN_SEVERITY = 1
COLUMN_DOMAIN = 2
COLUMN_EVENT_TYPE = 3
COLUMN_ACTOR = 4
COLUMN_SITE = 5
COLUMN_DETAILS = 6

_HEADERS: tuple[str, ...] = (
    "Timestamp (UTC)",
    "Severity",
    "Domain",
    "Event type",
    "Actor",
    "Site",
    "Details",
)

_SEVERITY_COLOR: dict[str, QColor] = {
    "critical": QColor(244, 67, 54),
    "error":    QColor(255, 152, 0),
    "warning":  QColor(255, 235, 59),
    "notice":   QColor(220, 240, 220),
    "info":     QColor(245, 245, 245),
}


class AuditTableModel(SortableTableModel):
    def __init__(self, events: list[dict] | None = None, parent=None) -> None:
        super().__init__(parent)
        self._events: list[dict] = list(events or [])

    #: Events are plain dicts off the audit log, so every key goes through
    #: `.get` — a missing field must sort, not raise.
    SORT_KEYS = {
        COLUMN_TIMESTAMP: lambda e: as_text(e.get("timestamp_utc")),
        COLUMN_SEVERITY: lambda e: as_text(e.get("severity")),
        COLUMN_DOMAIN: lambda e: as_text(e.get("domain")),
        COLUMN_EVENT_TYPE: lambda e: as_text(e.get("event_type")),
        COLUMN_ACTOR: lambda e: as_text(e.get("actor")),
        COLUMN_SITE: lambda e: as_text(e.get("site_id")),
    }

    def _rows(self) -> list:
        return self._events

    def _set_rows(self, rows: list) -> None:
        self._events = list(rows)

    def set_events(self, events: list[dict]) -> None:
        self.beginResetModel()
        self._events = list(events)
        self.endResetModel()

    def event_at(self, row: int) -> dict | None:
        if 0 <= row < len(self._events):
            return self._events[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._events)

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

        event = self._events[index.row()]
        column = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if column == COLUMN_TIMESTAMP:
                return str(event.get("timestamp_utc", ""))
            if column == COLUMN_SEVERITY:
                return str(event.get("severity", ""))
            if column == COLUMN_DOMAIN:
                return str(event.get("domain", ""))
            if column == COLUMN_EVENT_TYPE:
                return str(event.get("event_type", ""))
            if column == COLUMN_ACTOR:
                return str(event.get("actor", ""))
            if column == COLUMN_SITE:
                return str(event.get("site_id", ""))
            if column == COLUMN_DETAILS:
                details = event.get("details") or {}
                if not isinstance(details, dict):
                    return str(details)
                return ", ".join(f"{k}={v}" for k, v in details.items())
            return None

        if role == Qt.ItemDataRole.BackgroundRole and column == COLUMN_SEVERITY:
            color = _SEVERITY_COLOR.get(event.get("severity", ""))
            return QBrush(color) if color else None

        return None
