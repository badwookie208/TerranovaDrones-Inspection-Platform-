from __future__ import annotations

"""Base stations screen — QTableView of operator-managed RTK base-station
records with New / Edit / Decommission affordances.

G8 PR β2b. Memo: ``docs/scoping/equipment-catalog-arc-2026-08-09.md``.

Mirrors :class:`AircraftScreen` so the operator's cross-screen muscle memory
holds: filter line edit + button row + sortable proxy + status footer, same
gestures, same copy rhythm. Data comes from
:mod:`terranova_operator.services.basestations`, never from :mod:`tnv.*`
directly — a CLI exit on bad input would kill the operator app.

⚠️ EVERY ROW→RECORD LOOKUP GOES THROUGH ``mapToSource()``.

The table sorts, so a view row and a source row are different numbers the moment
the operator clicks a column header. :meth:`BasestationTableModel.basestation_at`
takes a SOURCE row. #577 fixed exactly this bug elsewhere in the app, where a
sort proxy made a row-index accessor return the NEIGHBOURING record — here that
would decommission the wrong base station. There are two lookups in this file
and both map first; ``test_selection_survives_sorting`` is the guard.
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

from tnv.basestation_profiles import BasestationProfile

from terranova_operator.models.basestation_model import (
    COLUMN_LABEL,
    BasestationTableModel,
)
from terranova_operator.screens.basestation_form import BasestationFormDialog
from terranova_operator.services.basestations import (
    BasestationSaveError,
    decommission_basestation,
    load_basestation_profiles,
)
from terranova_operator.services.config import locate_repo_root


class BasestationsScreen(QWidget):
    """Top-level screen for the **Base stations** nav-rail entry.

    Stateless across refreshes — every :meth:`refresh` re-reads from disk, so an
    external edit (hand-edit of the config file) appears on the next refresh
    without the screen needing a file watcher.
    """

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()

        self._model = BasestationTableModel()
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._model)
        self._proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._proxy.setFilterKeyColumn(-1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.addWidget(QLabel("Base stations", self))
        header_row.addStretch(1)

        purpose_label = QLabel(
            "The RTK base stations your fleet owns. Recording which one "
            "produced a flight's corrections is what makes an RTK claim "
            "traceable. <b>Antenna height and correction source are measured "
            "per flight</b>, not stored here.",
            self,
        )
        purpose_label.setObjectName("basestationPurposeLabel")
        purpose_label.setWordWrap(True)
        purpose_label.setStyleSheet(
            "QLabel { color: #5C6577; font-size: 9pt; padding: 0 0 4px 0; }"
        )

        self._new_btn = QPushButton("New base station…", self)
        self._new_btn.setObjectName("basestationNewButton")
        self._new_btn.clicked.connect(self._open_new_dialog)
        header_row.addWidget(self._new_btn)

        self._edit_btn = QPushButton("Edit selected…", self)
        self._edit_btn.setObjectName("basestationEditButton")
        self._edit_btn.setEnabled(False)
        self._edit_btn.clicked.connect(self._open_edit_dialog)
        header_row.addWidget(self._edit_btn)

        self._decommission_btn = QPushButton("Decommission…", self)
        self._decommission_btn.setObjectName("basestationDecommissionButton")
        self._decommission_btn.setEnabled(False)
        self._decommission_btn.clicked.connect(self._open_decommission_dialog)
        header_row.addWidget(self._decommission_btn)

        self._filter = QLineEdit(self)
        self._filter.setObjectName("basestationFilter")
        self._filter.setPlaceholderText("Filter by serial, name, or model…")
        self._filter.setClearButtonEnabled(True)
        self._filter.setMaximumWidth(280)
        self._filter.textChanged.connect(self._proxy.setFilterFixedString)
        header_row.addWidget(self._filter)
        layout.addLayout(header_row)
        layout.addWidget(purpose_label)

        self._table = QTableView(self)
        self._table.setObjectName("basestationTable")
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
        self._status.setObjectName("basestationStatus")
        layout.addWidget(self._status)

        self.refresh()

    # ------------------------------------------------------------------
    # Public API (consumed by tests + the MainWindow)
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        profiles = load_basestation_profiles(self._repo_root)
        self._model.set_data(profiles)
        active = sum(1 for p in profiles if p.is_active)
        decommissioned = len(profiles) - active
        if not profiles:
            self._status.setText(
                "No base stations recorded yet — click 'New base station…' "
                "to add one. Recording which base station produced a "
                "flight's corrections is what makes an RTK claim traceable."
            )
        else:
            self._status.setText(
                f"{active} active, {decommissioned} decommissioned"
            )
        self._table.sortByColumn(COLUMN_LABEL, Qt.SortOrder.AscendingOrder)

    def model(self) -> BasestationTableModel:
        return self._model

    def selected_basestation(self) -> BasestationProfile | None:
        """The selected record, resolved through the proxy.

        ⚠️ `mapToSource()` is load-bearing: the table sorts, so the view row and
        the source row diverge as soon as a header is clicked. See the module
        docstring.
        """
        index = self._table.currentIndex()
        if not index.isValid():
            return None
        source_index = self._proxy.mapToSource(index)
        return self._model.basestation_at(source_index.row())

    # ------------------------------------------------------------------
    # Internal: button enablement
    # ------------------------------------------------------------------

    def _refresh_action_enabled(self, *_args) -> None:
        profile = self.selected_basestation()
        self._edit_btn.setEnabled(profile is not None)
        # Decommission is only meaningful on an active record. The service
        # layer would reject a repeat anyway, but disabling avoids showing an
        # alarming error dialog for what is a no-op intent.
        self._decommission_btn.setEnabled(
            profile is not None and profile.is_active,
        )

    # ------------------------------------------------------------------
    # Internal: dialog openers + handlers
    # ------------------------------------------------------------------

    def _open_new_dialog(self) -> None:
        dialog = BasestationFormDialog(self._repo_root, parent=self)
        dialog.basestationSaved.connect(self._on_basestation_saved)
        dialog.exec()

    def _open_edit_dialog(self) -> None:
        profile = self.selected_basestation()
        if profile is None:
            return
        dialog = BasestationFormDialog(
            self._repo_root,
            serial_to_edit=profile.serial,
            parent=self,
        )
        dialog.basestationSaved.connect(self._on_basestation_saved)
        dialog.exec()

    def _on_double_clicked(self, proxy_index) -> None:
        if not proxy_index.isValid():
            return
        self._open_edit_dialog()

    def _open_decommission_dialog(self) -> None:
        profile = self.selected_basestation()
        if profile is None:
            return
        if not profile.is_active:
            # Defensive: the button should be disabled, but a programmatic path
            # (test, future automation) could still reach here.
            return
        # No file paths in operator-facing copy (strategic-direction priority 2
        # / the 2026-06-27 newcomer rule) — the retention semantics are stated
        # without naming the storage.
        answer = QMessageBox.question(
            self,
            "Decommission base station?",
            (
                f"Mark {profile.display_label()} as decommissioned?\n\n"
                f"The record is kept so past flights that used this base "
                f"station stay traceable; it is just filtered out of the "
                f"pickers. You can re-add the same serial as a new active "
                f"record if it comes back into service."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            decommission_basestation(
                repo_root=self._repo_root,
                serial=profile.serial,
                audit_emit=_get_audit_emit(),
            )
        except BasestationSaveError as exc:
            QMessageBox.critical(
                self, "Decommission failed",
                f"Could not decommission base station: {exc}",
            )
            return
        self.refresh()

    def _on_basestation_saved(self, serial: str) -> None:
        self.refresh()
        # Move selection onto the saved row so a follow-up Edit re-targets it.
        #
        # ⚠️ This iterates SOURCE rows and maps FORWARD (mapFromSource). The
        # inverse of selected_basestation()'s direction, and equally
        # load-bearing — indexing the proxy with a source row would select a
        # different record once the table is sorted.
        for row in range(self._model.rowCount()):
            profile = self._model.basestation_at(row)
            if profile is not None and profile.serial == serial:
                proxy_index = self._proxy.mapFromSource(
                    self._model.index(row, COLUMN_LABEL),
                )
                if proxy_index.isValid():
                    self._table.setCurrentIndex(proxy_index)
                break


def _get_audit_emit():
    """Late import so widget tests that do not care about audit do not pay the
    import cost."""
    from tnv.audit_log import emit_platform_event
    return emit_platform_event


__all__ = ["BasestationsScreen"]
