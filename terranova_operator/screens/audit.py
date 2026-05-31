from __future__ import annotations

"""Audit screen — tail of <site>/analysis/audit_log.jsonl.

Pickers for site / event_type / domain / severity_min map 1:1 onto
:func:`tnv.audit_log.read_events` parameters; ``Refresh`` rereads
the log on demand and the ``Auto-tail`` checkbox installs a
``QFileSystemWatcher`` on the selected site's ``audit_log.jsonl`` so
fresh events surface without a click.

Auto-tail mechanics
-------------------

``QFileSystemWatcher.fileChanged`` can fire repeatedly for a single
logical append (one for the size change, one for the mtime tick, etc.),
and on some platforms removes the watch when the path is deleted /
rotated. We therefore:

  * Use a single-shot :class:`QTimer` to coalesce bursts of
    ``fileChanged`` signals into one refresh.
  * Re-add the watched path if the file vanished and reappeared
    (compaction or rotation).
  * Treat the watcher as dependent on the currently selected site —
    selecting a different site moves the watch.
"""

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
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
    AUTOTAIL_COALESCE_MS = 200

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()
        self._model = AuditTableModel()

        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_watched_file_changed)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(self.AUTOTAIL_COALESCE_MS)
        self._refresh_timer.timeout.connect(self._refresh_from_autotail)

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
        self._autotail_check = QCheckBox("Auto-tail", self)
        self._autotail_check.setObjectName("auditAutotailCheck")
        self._autotail_check.toggled.connect(self._on_autotail_toggled)
        site_row.addWidget(self._autotail_check)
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
            self._sync_watcher_path()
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
            f"{'  (auto-tail on)' if self._autotail_check.isChecked() else ''}"
        )
        self._sync_watcher_path()

    def model(self) -> AuditTableModel:
        return self._model

    # ------------------------------------------------------------------
    # auto-tail mechanics
    # ------------------------------------------------------------------

    def auto_tail_enabled(self) -> bool:
        return self._autotail_check.isChecked()

    def set_auto_tail(self, enabled: bool) -> None:
        self._autotail_check.setChecked(enabled)

    def _on_autotail_toggled(self, _checked: bool) -> None:
        # refresh() updates the watcher, table contents, and status
        # label in one shot so toggling Auto-tail surfaces the latest
        # events immediately and re-prints the "(auto-tail on)" marker.
        self.refresh()

    def _watched_log_path(self) -> Path | None:
        short_id = self.selected_site_short_id()
        if not short_id:
            return None
        return self._repo_root / "sites" / short_id / "analysis" / "audit_log.jsonl"

    def _sync_watcher_path(self) -> None:
        """Reconcile the QFileSystemWatcher's paths with the current
        site selection + auto-tail checkbox state."""
        for path in list(self._watcher.files()):
            self._watcher.removePath(path)
        if not self._autotail_check.isChecked():
            return
        log_path = self._watched_log_path()
        if log_path is None or not log_path.is_file():
            return
        self._watcher.addPath(str(log_path))

    def _on_watched_file_changed(self, path: str) -> None:
        # Coalesce a burst of fileChanged signals into one refresh.
        self._refresh_timer.start()
        # If the watcher dropped the path (rotation / atomic-rename),
        # re-add it so the next append still surfaces.
        if path not in self._watcher.files():
            if Path(path).is_file():
                self._watcher.addPath(path)

    def _refresh_from_autotail(self) -> None:
        if not self._autotail_check.isChecked():
            return
        self.refresh()
