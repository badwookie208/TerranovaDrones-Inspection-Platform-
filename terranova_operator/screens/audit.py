from __future__ import annotations

"""Audit screen — tail of <site>/analysis/audit_log.jsonl.

Replaces the PR #1 placeholder. Pickers for site, event_type, domain,
and severity_min map 1:1 onto :func:`tnv.audit_log.read_events`
parameters; ``Refresh`` rereads the log. Auto-tail (file-watcher
poll) is deliberately not in PR #5 — operators rarely need < 60s
latency on audit visibility, so the simpler refresh-on-click flow
ships first.
"""

from pathlib import Path

from PySide6.QtCore import Qt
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

from terranova_operator.models.audit_model import (
    COLUMN_EVENT_TYPE,
    AuditTableModel,
)
from terranova_operator.services.audit import (
    KNOWN_EVENT_TYPES,
    VALID_DOMAINS,
    VALID_SEVERITIES,
    list_events,
)
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.customers import load_sites

_SEVERITY_ORDER = ("info", "notice", "warning", "error", "critical")


class AuditScreen(QWidget):
    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()
        self._model = AuditTableModel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        # Row 1: site picker
        site_row = QHBoxLayout()
        site_row.addWidget(QLabel("Site:", self))
        self._site_picker = QComboBox(self)
        self._site_picker.setObjectName("auditSitePicker")
        self._site_picker.setMinimumWidth(360)
        self._site_picker.currentIndexChanged.connect(self.refresh)
        site_row.addWidget(self._site_picker)
        site_row.addStretch(1)
        self._refresh_btn = QPushButton("Refresh", self)
        self._refresh_btn.setObjectName("auditRefreshButton")
        self._refresh_btn.clicked.connect(self.refresh)
        site_row.addWidget(self._refresh_btn)
        layout.addLayout(site_row)

        # Row 2: filters
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Event type:", self))
        self._event_filter = QComboBox(self)
        self._event_filter.setObjectName("auditEventFilter")
        self._event_filter.addItem("(any)", "")
        for et in sorted(KNOWN_EVENT_TYPES):
            self._event_filter.addItem(et, et)
        self._event_filter.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._event_filter)

        filter_row.addWidget(QLabel("Domain:", self))
        self._domain_filter = QComboBox(self)
        self._domain_filter.setObjectName("auditDomainFilter")
        self._domain_filter.addItem("(any)", "")
        for d in sorted(VALID_DOMAINS):
            self._domain_filter.addItem(d, d)
        self._domain_filter.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._domain_filter)

        filter_row.addWidget(QLabel("Severity ≥", self))
        self._severity_filter = QComboBox(self)
        self._severity_filter.setObjectName("auditSeverityFilter")
        self._severity_filter.addItem("(any)", "")
        for s in _SEVERITY_ORDER:
            if s in VALID_SEVERITIES:
                self._severity_filter.addItem(s, s)
        self._severity_filter.currentIndexChanged.connect(self.refresh)
        filter_row.addWidget(self._severity_filter)

        filter_row.addStretch(1)
        layout.addLayout(filter_row)

        # Table
        self._table = QTableView(self)
        self._table.setObjectName("auditTable")
        self._table.setModel(self._model)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            COLUMN_EVENT_TYPE, QHeaderView.ResizeMode.Stretch
        )
        layout.addWidget(self._table)

        self._status = QLabel("", self)
        self._status.setObjectName("auditStatus")
        layout.addWidget(self._status)

        self._rebuild_site_picker()
        self.refresh()

    def _rebuild_site_picker(self) -> None:
        self._site_picker.blockSignals(True)
        self._site_picker.clear()
        self._site_picker.addItem("(no site selected)", "")
        for site in load_sites(self._repo_root):
            label = f"{site.short_id}    ({site.customer_slug or 'unassigned'})"
            self._site_picker.addItem(label, site.short_id)
        self._site_picker.blockSignals(False)

    def selected_site_short_id(self) -> str:
        data = self._site_picker.currentData()
        return data if isinstance(data, str) else ""

    def select_site(self, short_id: str) -> None:
        for i in range(self._site_picker.count()):
            if self._site_picker.itemData(i) == short_id:
                self._site_picker.setCurrentIndex(i)
                return

    def refresh(self) -> None:
        short_id = self.selected_site_short_id()
        if not short_id:
            self._model.set_events([])
            self._status.setText("No site selected.")
            return
        site_dir = self._repo_root / "sites" / short_id
        events = list_events(
            site_dir,
            event_type=self._event_filter.currentData() or None,
            domain=self._domain_filter.currentData() or None,
            severity_min=self._severity_filter.currentData() or None,
        )
        self._model.set_events(events)
        self._status.setText(
            f"{len(events)} event{'s' if len(events) != 1 else ''} matching filters "
            f"under {site_dir / 'analysis' / 'audit_log.jsonl'}"
        )

    def model(self) -> AuditTableModel:
        return self._model
