from __future__ import annotations

"""Aircraft screen — QTableView of operator-managed calibration
profiles with New / Edit / Decommission affordances.

PR β of the G7 arc. Mirrors :class:`CustomersScreen`'s structure
(filter line edit + button row + sortable proxy + status footer)
to keep the operator's cross-screen muscle memory intact. The
underlying data comes from :mod:`tnv.aircraft_profiles` via the
Qt-free wrapper :mod:`terranova_operator.services.aircraft`; CLI
parity is :class:`tnv.wizard.aircraft.run_wizard`.

Layout choices match the operator-GUI parity arc's UX bar
(strategic-direction priority 2 — fresh-hire-with-no-coding
operator can operate):

* New / Edit / Decommission buttons in a header row with the
  same visual rhythm as :class:`CustomersScreen`.
* Empty-state status copy points the operator at the New button
  + cites the config-file fallback for power-users (matches
  AcquisitionPanel's empty-state shape from PR #157).
* Status footer ``N active, M decommissioned`` — no filesystem
  path leakage (per the 2026-06-24 newcomer-polish rule).
* Picker is decommission-as-row-action rather than a separate
  flow because the form already opens on edit + the
  decommission action is once-per-aircraft-lifetime.
"""

from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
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

from tnv.aircraft_profiles import AircraftProfile

from terranova_operator.models.aircraft_model import (
    COLUMN_LABEL,
    AircraftTableModel,
)
from terranova_operator.screens.aircraft_form import AircraftFormDialog
from terranova_operator.services.aircraft import (
    AircraftSaveError,
    decommission_aircraft,
    load_aircraft_profiles,
)
from terranova_operator.services.config import locate_repo_root


class AircraftScreen(QWidget):
    """Top-level screen for the **Aircraft** nav-rail entry.

    Stateless across refreshes — every :meth:`refresh` re-loads
    profiles from disk, so an external edit (CLI wizard, hand-edit
    of ``config/aircraft_profiles.toml``) shows up on the next
    refresh without the screen needing a file watcher.
    """

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()

        self._model = AircraftTableModel()
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._model)
        self._proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._proxy.setFilterKeyColumn(-1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.addWidget(QLabel("Aircraft", self))
        header_row.addStretch(1)

        # S2.1 of the 2026-06-27 newcomer assessment: populated screen
        # had no header description, so an operator landing on the
        # table after the empty state was gone lost the context for
        # what the screen DOES. The empty-state copy already pointed
        # at the Acquisition panel; replicate that pointer here so
        # the populated screen carries the same context.
        purpose_label = QLabel(
            "Profiles auto-fill calibration fields in "
            "<b>New Inspection → Acquisition conditions</b>. Add or "
            "update a profile here; the next inspection picks up the "
            "defaults.",
            self,
        )
        purpose_label.setObjectName("aircraftPurposeLabel")
        purpose_label.setWordWrap(True)
        purpose_label.setStyleSheet(
            "QLabel { color: #5C6577; font-size: 9pt; padding: 0 0 4px 0; }"
        )

        self._new_btn = QPushButton("New aircraft…", self)
        self._new_btn.setObjectName("aircraftNewButton")
        self._new_btn.clicked.connect(self._open_new_dialog)
        header_row.addWidget(self._new_btn)

        self._edit_btn = QPushButton("Edit selected…", self)
        self._edit_btn.setObjectName("aircraftEditButton")
        self._edit_btn.setEnabled(False)
        self._edit_btn.clicked.connect(self._open_edit_dialog)
        header_row.addWidget(self._edit_btn)

        self._decommission_btn = QPushButton("Decommission…", self)
        self._decommission_btn.setObjectName("aircraftDecommissionButton")
        self._decommission_btn.setEnabled(False)
        self._decommission_btn.clicked.connect(self._open_decommission_dialog)
        header_row.addWidget(self._decommission_btn)

        self._filter = QLineEdit(self)
        self._filter.setObjectName("aircraftFilter")
        self._filter.setPlaceholderText("Filter by serial, name, or model…")
        self._filter.setClearButtonEnabled(True)
        self._filter.setMaximumWidth(280)
        self._filter.textChanged.connect(self._proxy.setFilterFixedString)
        header_row.addWidget(self._filter)
        layout.addLayout(header_row)
        layout.addWidget(purpose_label)

        self._table = QTableView(self)
        self._table.setObjectName("aircraftTable")
        self._table.setModel(self._proxy)
        self._table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows,
        )
        self._table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection,
        )
        self._table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers,
        )
        self._table.setSortingEnabled(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            COLUMN_LABEL, QHeaderView.ResizeMode.Stretch,
        )
        self._table.doubleClicked.connect(self._on_double_clicked)
        self._table.selectionModel().selectionChanged.connect(
            self._refresh_action_enabled,
        )
        self._table.selectionModel().currentRowChanged.connect(
            self._refresh_action_enabled,
        )
        layout.addWidget(self._table)

        self._status = QLabel("", self)
        self._status.setObjectName("aircraftStatus")
        layout.addWidget(self._status)

        self.refresh()

    # ------------------------------------------------------------------
    # Public API (consumed by tests + the MainWindow)
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        profiles = load_aircraft_profiles(self._repo_root)
        self._model.set_data(profiles)
        active = sum(1 for p in profiles if p.is_active)
        decommissioned = len(profiles) - active
        if not profiles:
            self._status.setText(
                "No aircraft profiles defined yet — click 'New "
                "aircraft…' to add one. Profiles let the Acquisition "
                "panel autofill calibration fields per aircraft."
            )
        else:
            self._status.setText(
                f"{active} active, {decommissioned} decommissioned"
            )
        self._table.sortByColumn(
            COLUMN_LABEL, Qt.SortOrder.AscendingOrder,
        )

    def model(self) -> AircraftTableModel:
        return self._model

    def selected_aircraft(self) -> AircraftProfile | None:
        index = self._table.currentIndex()
        if not index.isValid():
            return None
        source_index = self._proxy.mapToSource(index)
        return self._model.aircraft_at(source_index.row())

    # ------------------------------------------------------------------
    # Internal: button enablement
    # ------------------------------------------------------------------

    def _refresh_action_enabled(self, *_args) -> None:
        profile = self.selected_aircraft()
        self._edit_btn.setEnabled(profile is not None)
        # Decommission is only meaningful on an active profile; an
        # already-decommissioned record's button stays disabled so
        # the operator can't accidentally re-decommission (the service
        # layer would reject anyway, but disabling avoids the alarming
        # error dialog for a no-op intent).
        self._decommission_btn.setEnabled(
            profile is not None and profile.is_active,
        )

    # ------------------------------------------------------------------
    # Internal: dialog openers + handlers
    # ------------------------------------------------------------------

    def _open_new_dialog(self) -> None:
        dialog = AircraftFormDialog(self._repo_root, parent=self)
        dialog.aircraftSaved.connect(self._on_aircraft_saved)
        dialog.exec()

    def _open_edit_dialog(self) -> None:
        profile = self.selected_aircraft()
        if profile is None:
            return
        dialog = AircraftFormDialog(
            self._repo_root,
            serial_to_edit=profile.serial,
            parent=self,
        )
        dialog.aircraftSaved.connect(self._on_aircraft_saved)
        dialog.exec()

    def _on_double_clicked(self, proxy_index) -> None:
        if not proxy_index.isValid():
            return
        # Double-click opens the form for the row — same gesture as
        # the Customers screen's "double-click to act on this row".
        self._open_edit_dialog()

    def _open_decommission_dialog(self) -> None:
        profile = self.selected_aircraft()
        if profile is None:
            return
        if not profile.is_active:
            # Defensive: button should be disabled, but a programmatic
            # path (test, future automation) could still reach here.
            return
        # S2.2 of the 2026-06-27 newcomer assessment: prior dialog
        # text leaked the file path `config/aircraft_profiles.toml`,
        # which violates strategic-direction priority 2 (no file
        # paths in operator-facing copy). Rewrite without naming the
        # file; the audit-trail-retention semantics are preserved
        # without referencing the storage medium.
        answer = QMessageBox.question(
            self,
            "Decommission aircraft?",
            (
                f"Mark {profile.display_label()} as decommissioned?\n\n"
                f"The profile stays as an audit-trail record but is "
                f"filtered out of the Acquisition-panel picker. You "
                f"can still re-add the same serial as a new active "
                f"profile (drone-sold-and-replaced case)."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            decommission_aircraft(
                repo_root=self._repo_root,
                serial=profile.serial,
                audit_emit=_get_audit_emit(),
            )
        except AircraftSaveError as exc:
            QMessageBox.critical(
                self, "Decommission failed",
                f"Could not decommission aircraft: {exc}",
            )
            return
        self.refresh()

    def _on_aircraft_saved(self, serial: str) -> None:
        self.refresh()
        # Move selection onto the saved row so a follow-up Edit
        # re-targets it cleanly.
        for row in range(self._model.rowCount()):
            profile = self._model.aircraft_at(row)
            if profile is not None and profile.serial == serial:
                proxy_index = self._proxy.mapFromSource(
                    self._model.index(row, COLUMN_LABEL),
                )
                if proxy_index.isValid():
                    self._table.setCurrentIndex(proxy_index)
                break


def _get_audit_emit():
    """Late import of the audit emit so widget tests that don't
    care about audit don't pay the import cost. Returns the real
    function in production; tests can swap via :func:`patch.object`."""
    from tnv.audit_log import emit_platform_event
    return emit_platform_event
