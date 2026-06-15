from __future__ import annotations

"""Audit screen — tail of <site>/analysis/audit_log.jsonl plus the
cross-site audit-dashboard surface ported from ``tnv.audit_dashboard``.

Single-site mode (the original surface) keeps the
``QFileSystemWatcher`` auto-tail pattern: pickers for site /
event_type / domain / severity_min map 1:1 onto
:func:`tnv.audit_log.read_events` and ``Refresh`` rereads on demand.

Dashboard mode (PR α 2026-06-14) extends the same panel with:

* Saved-queries dropdown — repopulated on every refresh so a TOML
  edit between sessions is immediately visible (Q1 resolution
  2026-06-14).
* Cross-tenant toggle — walks every site regardless of tenant.
  Requires a non-empty operator-name field so the
  ``audit_dashboard.query_run`` meta-audit can attribute the query
  (Q2 resolution 2026-06-14 — mirrors CLI's ``--operator`` gate).
* Nested ``--details.<path>`` filter rows — multi-row pattern matches
  the CLI's repeatable flag.
* CSV export — pass-through to
  :func:`tnv.audit_dashboard.outputs.csv.write_csv` so a GUI-exported
  CSV is byte-identical to a CLI-exported one for the same result set.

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

Auto-tail is single-site only: cross-tenant queries walk many files
and saved queries can have a ``since`` clause that re-scopes the
result set, so the watcher is disabled when dashboard mode is active.
"""

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGroupBox,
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
from terranova_operator.services.audit_dashboard import (
    export_csv,
    list_saved_queries,
    run_dashboard_query,
)
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.customers import load_sites

_SEVERITY_ORDER = ("info", "notice", "warning", "error", "critical")

#: Sentinel itemData for the "(ad-hoc)" entry in the saved-queries
#: dropdown — distinguished from any real query name (saved query
#: names are non-empty strings per the TOML loader contract).
_SAVED_QUERY_ADHOC = ""

#: Sentinel itemData for the disabled "no saved queries" placeholder
#: row. Distinct from the ad-hoc sentinel so the selection-handler
#: knows not to clear `_active_saved_query` when the placeholder is
#: the only thing rendered (the placeholder is unselectable in
#: practice — see `_rebuild_saved_query_picker`).
_SAVED_QUERY_PLACEHOLDER = "__placeholder__"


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

        #: Active saved query (populated from the dropdown on selection;
        #: cleared when "(ad-hoc)" is selected). Drives the query_name
        #: passed to the meta-audit emit.
        self._active_saved_query = None
        #: Rows in the details-filter container. Each row is a
        #: ``(QLineEdit path, QLineEdit value, QPushButton remove)``
        #: tuple. The list is the source of truth — the layout mirrors
        #: it on add/remove.
        self._details_filter_rows: list[tuple[QLineEdit, QLineEdit, QPushButton]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        # Two grouped modes (2026-06-14 newcomer-GUI polish): single-
        # site tail (site picker + auto-tail + refresh) and cross-
        # tenant dashboard (saved-query + cross-tenant + operator +
        # CSV export). Pre-polish, all controls sat in one row with
        # no visual separation, leaving newcomers unsure why the
        # site picker greyed out when cross-tenant flipped on.
        single_site_group = QGroupBox("Single-site tail", self)
        single_site_group.setObjectName("auditSingleSiteGroup")
        single_site_row = QHBoxLayout(single_site_group)
        single_site_row.addWidget(QLabel("Site:", single_site_group))
        self._site_picker = QComboBox(single_site_group)
        self._site_picker.setObjectName("auditSitePicker")
        self._site_picker.setMinimumWidth(360)
        self._site_picker.currentIndexChanged.connect(self.refresh)
        single_site_row.addWidget(self._site_picker)
        single_site_row.addStretch(1)
        self._autotail_check = QCheckBox("Auto-tail", single_site_group)
        self._autotail_check.setObjectName("auditAutotailCheck")
        self._autotail_check.toggled.connect(self._on_autotail_toggled)
        single_site_row.addWidget(self._autotail_check)
        self._refresh_btn = QPushButton("Refresh", single_site_group)
        self._refresh_btn.setObjectName("auditRefreshButton")
        self._refresh_btn.clicked.connect(self.refresh)
        single_site_row.addWidget(self._refresh_btn)
        layout.addWidget(single_site_group)

        dashboard_group = QGroupBox("Cross-tenant dashboard", self)
        dashboard_group.setObjectName("auditDashboardGroup")
        dashboard_row = QHBoxLayout(dashboard_group)
        dashboard_row.addWidget(QLabel("Saved query:", dashboard_group))
        self._saved_query_combo = QComboBox(dashboard_group)
        self._saved_query_combo.setObjectName("auditSavedQueryCombo")
        self._saved_query_combo.setMinimumWidth(220)
        self._saved_query_combo.currentIndexChanged.connect(self._on_saved_query_changed)
        dashboard_row.addWidget(self._saved_query_combo)

        self._cross_tenant_check = QCheckBox("Cross-tenant", dashboard_group)
        self._cross_tenant_check.setObjectName("auditCrossTenantCheck")
        self._cross_tenant_check.toggled.connect(self._on_cross_tenant_toggled)
        dashboard_row.addWidget(self._cross_tenant_check)

        self._operator_label = QLabel("Operator:", dashboard_group)
        self._operator_label.setObjectName("auditOperatorLabel")
        dashboard_row.addWidget(self._operator_label)
        self._operator_edit = QLineEdit(dashboard_group)
        self._operator_edit.setObjectName("auditOperatorEdit")
        self._operator_edit.setMinimumWidth(160)
        self._operator_edit.setPlaceholderText("required for cross-tenant")
        self._operator_edit.textChanged.connect(self._sync_refresh_button_enabled)
        dashboard_row.addWidget(self._operator_edit)

        dashboard_row.addStretch(1)
        self._export_btn = QPushButton("Export CSV…", dashboard_group)
        self._export_btn.setObjectName("auditExportCsvButton")
        self._export_btn.clicked.connect(self._on_export_csv_clicked)
        dashboard_row.addWidget(self._export_btn)
        layout.addWidget(dashboard_group)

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

        # Row 2.5: nested --details.<path> filter rows
        details_header = QHBoxLayout()
        details_header.addWidget(QLabel("Details filters:", self))
        details_header.addStretch(1)
        self._add_details_filter_btn = QPushButton("+ Add details filter", self)
        self._add_details_filter_btn.setObjectName("auditAddDetailsFilterButton")
        self._add_details_filter_btn.clicked.connect(self._on_add_details_filter)
        details_header.addWidget(self._add_details_filter_btn)
        layout.addLayout(details_header)

        self._details_filters_layout = QVBoxLayout()
        self._details_filters_layout.setContentsMargins(0, 0, 0, 0)
        self._details_filters_layout.setSpacing(4)
        layout.addLayout(self._details_filters_layout)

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
        self._rebuild_saved_query_picker()
        self._sync_dashboard_mode_widgets()
        self._sync_refresh_button_enabled()
        self.refresh()

    # ------------------------------------------------------------------
    # site picker
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # saved-queries dropdown (Q1: refresh from disk on every refresh)
    # ------------------------------------------------------------------

    def _rebuild_saved_query_picker(self) -> None:
        """Repopulate the saved-queries combo from disk.

        Resolved per Q1 2026-06-14: always fresh — the catalog rarely
        changes but staleness matters more than read cost. The reload
        preserves the operator's current selection if the name still
        exists; otherwise resets to (ad-hoc).

        Empty-catalog hint (Tier 3 GUI probe 2026-06-15): when no
        saved queries are configured (no `config/audit_queries.toml`
        committed), the dropdown rendered only "(ad-hoc)" with no
        indication the saved-query feature existed. Now a disabled
        placeholder row points operators at the config file.
        """
        from PySide6.QtCore import Qt
        previous = self._saved_query_combo.currentData()
        self._saved_query_combo.blockSignals(True)
        self._saved_query_combo.clear()
        self._saved_query_combo.addItem("(ad-hoc)", _SAVED_QUERY_ADHOC)
        catalog = list_saved_queries(self._repo_root)
        if not catalog:
            self._saved_query_combo.addItem(
                "(no saved queries — define them in config/audit_queries.toml)",
                _SAVED_QUERY_PLACEHOLDER,
            )
            # Disable the placeholder so it's pure hint, not selectable.
            placeholder_model = self._saved_query_combo.model()
            placeholder_index = placeholder_model.index(
                self._saved_query_combo.count() - 1, 0,
            )
            placeholder_model.setData(
                placeholder_index, 0, Qt.ItemDataRole.UserRole - 1,
            )
        for name in sorted(catalog):
            q = catalog[name]
            self._saved_query_combo.addItem(f"{name}  [{q.source}]", name)
        if previous:
            for i in range(self._saved_query_combo.count()):
                if self._saved_query_combo.itemData(i) == previous:
                    self._saved_query_combo.setCurrentIndex(i)
                    break
        self._saved_query_combo.blockSignals(False)

    def _on_saved_query_changed(self) -> None:
        name = self._saved_query_combo.currentData()
        # Placeholder row is unselectable in normal use, but guard the
        # selection path in case a future Qt behaviour quirk lets it
        # through (keyboard navigation, programmatic setCurrentIndex,
        # etc.). Treat as ad-hoc.
        if name == _SAVED_QUERY_PLACEHOLDER:
            self._saved_query_combo.blockSignals(True)
            self._saved_query_combo.setCurrentIndex(0)  # back to (ad-hoc)
            self._saved_query_combo.blockSignals(False)
            self._active_saved_query = None
            self.refresh()
            return
        if not name:
            self._active_saved_query = None
            self.refresh()
            return
        catalog = list_saved_queries(self._repo_root)
        saved = catalog.get(name)
        if saved is None:
            # Stale selection — fall back to ad-hoc.
            self._active_saved_query = None
            self.refresh()
            return
        self._active_saved_query = saved
        self._apply_saved_query_to_widgets(saved)
        self.refresh()

    def _apply_saved_query_to_widgets(self, saved) -> None:
        """Mirror a saved query's filter values into the visible combos
        + details rows so the operator sees what the query is doing.

        The widgets stay enabled so the operator can tighten the query
        at run time (matches CLI behaviour where ``--details.X`` on
        ``run`` overlays the saved query). When the operator changes a
        combo, the active saved query is cleared back to ad-hoc to
        avoid claiming the meta-audit attribution for a mutated query.
        """
        self._set_combo_by_data(self._event_filter, saved.event_type or "")
        self._set_combo_by_data(self._domain_filter, saved.domain or "")
        self._set_combo_by_data(self._severity_filter, saved.severity_min or "")

        # Clear existing details rows, then rebuild from the saved query.
        for path_edit, value_edit, remove_btn in list(self._details_filter_rows):
            self._remove_details_filter_row(path_edit, value_edit, remove_btn)
        for path, value in saved.details.items():
            row = self._append_details_filter_row()
            row[0].setText(path)
            row[1].setText(value)

    @staticmethod
    def _set_combo_by_data(combo: QComboBox, data: str) -> None:
        combo.blockSignals(True)
        try:
            for i in range(combo.count()):
                if combo.itemData(i) == data:
                    combo.setCurrentIndex(i)
                    return
            combo.setCurrentIndex(0)  # fall back to (any)
        finally:
            combo.blockSignals(False)

    # ------------------------------------------------------------------
    # cross-tenant gate (Q2: operator-name required when toggled)
    # ------------------------------------------------------------------

    def _on_cross_tenant_toggled(self, _checked: bool) -> None:
        self._sync_dashboard_mode_widgets()
        self._sync_refresh_button_enabled()
        self.refresh()

    def _sync_dashboard_mode_widgets(self) -> None:
        cross_tenant = self._cross_tenant_check.isChecked()
        # Operator-name field is only meaningful when cross-tenant.
        self._operator_label.setEnabled(cross_tenant)
        self._operator_edit.setEnabled(cross_tenant)
        # Site picker + auto-tail are single-site concepts.
        self._site_picker.setEnabled(not cross_tenant)
        self._autotail_check.setEnabled(not cross_tenant)
        if cross_tenant and self._autotail_check.isChecked():
            self._autotail_check.setChecked(False)

    def _sync_refresh_button_enabled(self) -> None:
        """Refresh button + cross-tenant status sync.

        Cross-tenant mode gates Refresh on a non-empty operator field
        (Q2 resolution 2026-06-14 — mirrors CLI's `--operator` requirement).
        Pre-polish (Tier 3 GUI probe 2026-06-15), the status text was set
        once when cross-tenant flipped on ("Cross-tenant mode: enter an
        operator name to run the query.") and never updated when the
        operator typed their name — the Refresh button enabled but the
        status still said "enter an operator name", contradicting the
        button's enabled state. Now the status updates in lock-step:
        empty operator → "enter an operator name"; non-empty operator
        → "ready (operator: <name>). Click Refresh to run the query."
        Single-site mode leaves the status alone.
        """
        if self._cross_tenant_check.isChecked():
            operator = self._operator_edit.text().strip()
            has_operator = bool(operator)
            self._refresh_btn.setEnabled(has_operator)
            if has_operator:
                self._status.setText(
                    f"Cross-tenant mode — ready (operator: {operator}). "
                    "Click Refresh to run the query."
                )
            else:
                self._status.setText(
                    "Cross-tenant mode: enter an operator name to run the query."
                )
            return
        self._refresh_btn.setEnabled(True)

    # ------------------------------------------------------------------
    # details-filter rows
    # ------------------------------------------------------------------

    def _on_add_details_filter(self) -> None:
        self._append_details_filter_row()

    def _append_details_filter_row(
        self,
    ) -> tuple[QLineEdit, QLineEdit, QPushButton]:
        row_layout = QHBoxLayout()
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(4)

        path_edit = QLineEdit(self)
        path_edit.setObjectName("auditDetailsPathEdit")
        path_edit.setPlaceholderText("dotted.path (e.g. blocked)")
        path_edit.editingFinished.connect(self._on_details_filter_changed)
        row_layout.addWidget(path_edit)

        value_edit = QLineEdit(self)
        value_edit.setObjectName("auditDetailsValueEdit")
        value_edit.setPlaceholderText("value")
        value_edit.editingFinished.connect(self._on_details_filter_changed)
        row_layout.addWidget(value_edit)

        remove_btn = QPushButton("-", self)
        remove_btn.setObjectName("auditDetailsRemoveButton")
        remove_btn.setFixedWidth(24)
        row_layout.addWidget(remove_btn)

        self._details_filters_layout.addLayout(row_layout)
        row = (path_edit, value_edit, remove_btn)
        self._details_filter_rows.append(row)

        remove_btn.clicked.connect(
            lambda *_: self._remove_details_filter_row(path_edit, value_edit, remove_btn)
        )
        return row

    def _remove_details_filter_row(
        self,
        path_edit: QLineEdit,
        value_edit: QLineEdit,
        remove_btn: QPushButton,
    ) -> None:
        for index, row in enumerate(list(self._details_filter_rows)):
            if row == (path_edit, value_edit, remove_btn):
                item = self._details_filters_layout.takeAt(index)
                if item is not None:
                    # Detach + delete the row's children + the layout
                    # itself so Qt frees the widget handles.
                    while item.count():
                        child = item.takeAt(0)
                        widget = child.widget()
                        if widget is not None:
                            widget.setParent(None)
                            widget.deleteLater()
                self._details_filter_rows.pop(index)
                break
        self._on_details_filter_changed()

    def _on_details_filter_changed(self) -> None:
        # Mutating any details row drops the saved-query attribution —
        # the query is no longer the canonical saved version.
        self._clear_active_saved_query_silently()
        self.refresh()

    def _clear_active_saved_query_silently(self) -> None:
        if self._active_saved_query is None:
            return
        self._active_saved_query = None
        self._saved_query_combo.blockSignals(True)
        self._saved_query_combo.setCurrentIndex(0)
        self._saved_query_combo.blockSignals(False)

    def _collect_details_filters(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for path_edit, value_edit, _ in self._details_filter_rows:
            path = path_edit.text().strip()
            value = value_edit.text().strip()
            if not path:
                continue
            out[path] = value
        return out

    # ------------------------------------------------------------------
    # refresh — routes to dashboard service or single-site service
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        # Repopulate the saved-queries dropdown so a TOML edit between
        # sessions is immediately visible (Q1 resolution 2026-06-14).
        self._rebuild_saved_query_picker()

        if self._cross_tenant_check.isChecked():
            self._refresh_cross_tenant()
            return
        self._refresh_single_site()

    def _refresh_single_site(self) -> None:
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

    def _refresh_cross_tenant(self) -> None:
        operator = self._operator_edit.text().strip()
        if not operator:
            self._model.set_events([])
            self._status.setText(
                "Cross-tenant mode: enter an operator name to run the query."
            )
            self._sync_watcher_path()
            return
        details_filters = self._collect_details_filters()
        saved = self._active_saved_query
        try:
            events, metadata = run_dashboard_query(
                self._repo_root,
                tenant=None,
                cross_tenant=True,
                operator=operator,
                event_type=self._event_filter.currentData() or None,
                domain=self._domain_filter.currentData() or None,
                severity_min=self._severity_filter.currentData() or None,
                details_filters=details_filters,
                query_name=saved.name if saved is not None else None,
            )
        except ValueError as exc:
            # _sync_refresh_button_enabled prevents the empty-operator
            # case from reaching the service; this catches any other
            # validation gap (defence-in-depth).
            self._model.set_events([])
            self._status.setText(f"Cross-tenant query rejected: {exc}")
            self._sync_watcher_path()
            return
        self._model.set_events(events)
        query_label = (
            f"saved query {saved.name!r}" if saved is not None else "ad-hoc query"
        )
        self._status.setText(
            f"{len(events)} event{'s' if len(events) != 1 else ''} across "
            f"{metadata.sites_walked} sites "
            f"({metadata.sites_with_audit_log} with audit log) — "
            f"{query_label}, cross-tenant by {operator}"
        )
        # Cross-tenant disables auto-tail (no single file to watch).
        self._sync_watcher_path()

    def model(self) -> AuditTableModel:
        return self._model

    # ------------------------------------------------------------------
    # CSV export
    # ------------------------------------------------------------------

    def _on_export_csv_clicked(self) -> None:
        events = [self._model.event_at(i) for i in range(self._model.rowCount())]
        events = [e for e in events if e is not None]
        if not events:
            QMessageBox.information(
                self,
                "Export CSV",
                "No events in the current view to export. Adjust the "
                "filters or run a query and try again.",
            )
            return
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export audit query as CSV",
            "audit_export.csv",
            "CSV files (*.csv);;All files (*.*)",
        )
        if not path_str:
            return
        out_path = Path(path_str)
        try:
            export_csv(events, out_path)
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Export CSV",
                f"Could not write {out_path}: {exc}",
            )
            return
        self._status.setText(
            f"{self._status.text()}  (exported {len(events)} events to {out_path})"
        )

    def export_csv_to(self, out_path: Path) -> int:
        """Headless export hook for tests — writes the current model's
        events to ``out_path`` and returns the number of rows written.

        The GUI's "Export CSV…" button uses :class:`QFileDialog` to
        pick the destination; tests bypass the dialog and call this
        helper directly so the round-trip is verifiable without
        modal-dialog plumbing.
        """
        events = [self._model.event_at(i) for i in range(self._model.rowCount())]
        events = [e for e in events if e is not None]
        export_csv(events, out_path)
        return len(events)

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
        site selection + auto-tail checkbox state.

        Cross-tenant mode unconditionally clears the watcher — the
        watcher is single-file, the cross-tenant view spans many.
        """
        for path in list(self._watcher.files()):
            self._watcher.removePath(path)
        if self._cross_tenant_check.isChecked():
            return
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
