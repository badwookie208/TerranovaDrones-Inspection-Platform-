from __future__ import annotations

"""Sites screen — customer picker + per-customer inspection list.

Each row is one site folder under ``<repo>/sites/`` (one folder per
inspection in the platform's data model — the folder name encodes the
flight date). Selecting a customer in the picker repopulates the
table; an "[Unassigned / Demo]" entry surfaces orphan sites whose
``[customer].slug`` is empty or points at no on-disk customer.

The "New Inspection" button is a stub in PR #2: the wizard lands in
PR #4 and the stub click is wired only to assert the affordance is
reachable.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.models.site_model import (
    COLUMN_FLIGHT_DATE,
    COLUMN_NAME,
    SiteTableModel,
)
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.intake_draft import (
    DraftSummary,
    delete_draft,
    list_drafts,
)
from terranova_operator.services.customers import (
    Customer,
    Site,
    load_customers,
    load_sites,
    orphan_sites,
    sites_for_customer,
)

UNASSIGNED_SLUG = "__unassigned__"
UNASSIGNED_LABEL = "[Unassigned / Demo]"


class SitesScreen(QWidget):
    newInspectionRequested = Signal(str)
    #: Emitted with a draft's short_id when the operator picks it from the
    #: "Continue a draft" list to resume an unfinished inspection.
    resumeDraftRequested = Signal(str)
    #: Emitted with a site's short_id when the operator opens an inspection
    #: that has ALREADY been submitted, to get at the pipeline panels (Run /
    #: Process / Punchlist / Review queue / Deliver). A submitted site has no
    #: draft, so "Continue a draft" above can never list it — without this
    #: there was no route back into the pipeline once the app closed.
    openInspectionRequested = Signal(str)

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()

        self._customers: list[Customer] = []
        self._sites: list[Site] = []

        self._model = SiteTableModel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("Customer:", self))

        self._customer_picker = QComboBox(self)
        self._customer_picker.setObjectName("customerPicker")
        self._customer_picker.setMinimumWidth(280)
        self._customer_picker.currentIndexChanged.connect(self._on_customer_changed)
        top_row.addWidget(self._customer_picker)

        top_row.addStretch(1)

        self._open_inspection_btn = QPushButton("Open inspection", self)
        self._open_inspection_btn.setObjectName("openInspectionButton")
        self._open_inspection_btn.setProperty("secondary", True)
        self._open_inspection_btn.setToolTip(
            "Open the selected site's pipeline — Run, Process, Punchlist, "
            "Review queue and Deliver — without redoing its intake."
        )
        self._open_inspection_btn.setEnabled(False)
        self._open_inspection_btn.clicked.connect(self._on_open_inspection_clicked)
        top_row.addWidget(self._open_inspection_btn)

        self._new_inspection_btn = QPushButton("New inspection…", self)
        self._new_inspection_btn.setObjectName("newInspectionButton")
        self._new_inspection_btn.clicked.connect(self._on_new_inspection_clicked)
        top_row.addWidget(self._new_inspection_btn)
        layout.addLayout(top_row)

        # "Continue a draft" — unfinished (auto-saved, not-yet-submitted) intakes.
        # A draft file exists only while an inspection is in progress (Submit
        # promotes it to site.toml and deletes the draft), so this lists exactly
        # the work an operator can pick back up. Hidden when there are none.
        self._drafts: list[DraftSummary] = []
        drafts_header = QHBoxLayout()
        self._drafts_label = QLabel("Continue a draft", self)
        self._drafts_label.setToolTip(
            "Unfinished intakes, plus any submitted inspection whose later "
            "edits have not been applied to site.toml yet (marked ⚠).")
        self._drafts_label.setObjectName("draftsLabel")
        drafts_header.addWidget(self._drafts_label)
        drafts_header.addStretch(1)
        self._discard_draft_btn = QPushButton("Discard", self)
        self._discard_draft_btn.setObjectName("discardDraftButton")
        self._discard_draft_btn.setProperty("secondary", True)
        self._discard_draft_btn.setEnabled(False)
        self._discard_draft_btn.clicked.connect(self._on_discard_draft)
        drafts_header.addWidget(self._discard_draft_btn)
        layout.addLayout(drafts_header)

        self._drafts_list = QListWidget(self)
        self._drafts_list.setObjectName("draftsList")
        self._drafts_list.setMaximumHeight(140)
        self._drafts_list.itemDoubleClicked.connect(self._on_draft_double_clicked)
        self._drafts_list.currentRowChanged.connect(self._on_draft_selection_changed)
        layout.addWidget(self._drafts_list)

        self._table = QTableView(self)
        self._table.setObjectName("sitesTable")
        self._table.setModel(self._model)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(
            COLUMN_NAME, QHeaderView.ResizeMode.Stretch
        )
        self._table.doubleClicked.connect(self._on_site_double_clicked)
        selection = self._table.selectionModel()
        if selection is not None:
            selection.selectionChanged.connect(self._on_site_selection_changed)
        layout.addWidget(self._table)

        self._status = QLabel("", self)
        self._status.setObjectName("sitesStatus")
        layout.addWidget(self._status)

        self.refresh()

    def refresh(self) -> None:
        self._customers = load_customers(self._repo_root)
        self._sites = load_sites(self._repo_root)
        self._rebuild_customer_picker()
        self._apply_filter()
        self._refresh_drafts()

    def _refresh_drafts(self) -> None:
        self._drafts = list_drafts(self._repo_root)
        self._drafts_list.clear()
        for d in self._drafts:
            item = QListWidgetItem(self._draft_row_text(d))
            item.setData(Qt.ItemDataRole.UserRole, d.short_id)
            self._drafts_list.addItem(item)
        has_drafts = bool(self._drafts)
        self._drafts_label.setVisible(has_drafts)
        self._drafts_list.setVisible(has_drafts)
        self._discard_draft_btn.setVisible(has_drafts)
        self._discard_draft_btn.setEnabled(False)

    def _draft_row_text(self, d: DraftSummary) -> str:
        who = d.customer_name or d.customer_slug or "(no customer)"
        site = d.site_name or d.short_id
        when = "not yet saved" if not d.last_saved_utc else (
            "saved " + d.last_saved_utc.replace("T", " ").replace("Z", " UTC")
        )
        # 🔴 TWO DIFFERENT THINGS USED TO RENDER IDENTICALLY HERE.
        #
        # A draft beside a `site.toml` is not unfinished work — that inspection
        # was submitted and this file holds a correction made afterwards, which
        # `site.toml` (the file detect reads) does NOT have. Listing it as "a
        # draft" invited the operator to treat a stale-pipeline warning as a
        # to-do item, and the row said "saved <timestamp>" while the run kept
        # using the old value.
        if d.has_site_toml:
            return (f"⚠  {d.short_id}  ·  {who}  ·  {site}  ·  "
                    f"submitted, with edits NOT yet in site.toml  ·  {when}")
        return f"{d.short_id}  ·  {who}  ·  {site}  ·  {when}"

    def _selected_draft(self) -> DraftSummary | None:
        short_id = self._selected_draft_short_id()
        return next((d for d in self._drafts if d.short_id == short_id), None)

    def select_customer(self, slug: str) -> None:
        for index in range(self._customer_picker.count()):
            if self._customer_picker.itemData(index) == slug:
                self._customer_picker.setCurrentIndex(index)
                return

    def selected_customer_slug(self) -> str | None:
        data = self._customer_picker.currentData()
        return data if isinstance(data, str) else None

    def site_at_row(self, row: int) -> Site | None:
        return self._model.site_at(row)

    def selected_site(self) -> Site | None:
        """The site under the table's current row, or ``None``."""
        selection = self._table.selectionModel()
        if selection is None or not selection.hasSelection():
            return None
        rows = selection.selectedRows()
        if not rows:
            return None
        return self._model.site_at(rows[0].row())

    def selected_short_id(self) -> str | None:
        """The selected site's short_id.

        ``MainWindow._resolve_selected_site_dir`` has looked this method up
        with ``getattr(..., None)`` since it was written, and it did not exist —
        so the AI assistant's site context silently resolved to ``None`` on
        that path every time. Adding it here is what makes both callers work.
        """
        site = self.selected_site()
        return site.short_id if site is not None else None

    def _rebuild_customer_picker(self) -> None:
        prior_slug = self.selected_customer_slug()
        self._customer_picker.blockSignals(True)
        self._customer_picker.clear()

        known_slugs = {c.slug for c in self._customers}
        orphans = orphan_sites(self._sites, known_slugs)

        for customer in self._customers:
            self._customer_picker.addItem(customer.display_name, customer.slug)
        if orphans:
            self._customer_picker.addItem(UNASSIGNED_LABEL, UNASSIGNED_SLUG)

        if prior_slug is not None:
            for index in range(self._customer_picker.count()):
                if self._customer_picker.itemData(index) == prior_slug:
                    self._customer_picker.setCurrentIndex(index)
                    break

        self._customer_picker.blockSignals(False)

    def _apply_filter(self) -> None:
        slug = self.selected_customer_slug()
        if slug is None:
            self._model.set_sites([])
            self._status.setText("No customer selected.")
            return

        if slug == UNASSIGNED_SLUG:
            known_slugs = {c.slug for c in self._customers}
            visible = orphan_sites(self._sites, known_slugs)
            label = UNASSIGNED_LABEL
        else:
            visible = sites_for_customer(self._sites, slug)
            label = next((c.display_name for c in self._customers if c.slug == slug), slug)

        self._model.set_sites(visible)
        self._table.sortByColumn(COLUMN_FLIGHT_DATE, Qt.SortOrder.DescendingOrder)
        self._status.setText(
            f"{len(visible)} inspection{'s' if len(visible) != 1 else ''} for {label}"
        )
        # The rows just changed underneath any previous selection.
        self._on_site_selection_changed()

    def _on_customer_changed(self, _index: int) -> None:
        self._apply_filter()

    def _on_new_inspection_clicked(self) -> None:
        slug = self.selected_customer_slug() or ""
        self.newInspectionRequested.emit(slug)

    # -- Open an already-submitted inspection ----------------------------

    def _on_site_selection_changed(self, *_args) -> None:
        self._open_inspection_btn.setEnabled(self.selected_short_id() is not None)

    def _on_open_inspection_clicked(self) -> None:
        short_id = self.selected_short_id()
        if short_id:
            self.openInspectionRequested.emit(short_id)

    def _on_site_double_clicked(self, index) -> None:
        """Double-click a row opens it, matching the drafts list above."""
        site = self._model.site_at(index.row()) if index.isValid() else None
        if site is not None and site.short_id:
            self.openInspectionRequested.emit(site.short_id)

    # -- Continue-a-draft ------------------------------------------------

    def drafts(self) -> list[DraftSummary]:
        return list(self._drafts)

    def _selected_draft_short_id(self) -> str | None:
        item = self._drafts_list.currentItem()
        if item is None:
            return None
        sid = item.data(Qt.ItemDataRole.UserRole)
        return sid if isinstance(sid, str) and sid else None

    def _on_draft_double_clicked(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(sid, str) and sid:
            self.resumeDraftRequested.emit(sid)

    def _on_draft_selection_changed(self, _row: int) -> None:
        self._discard_draft_btn.setEnabled(self._selected_draft_short_id() is not None)

    def discard_draft(self, short_id: str) -> None:
        """Delete an unfinished draft and refresh. Public so tests can call it
        without the modal confirmation the Discard button shows."""
        if not short_id:
            return
        delete_draft(self._repo_root, short_id)
        self.refresh()

    def _on_discard_draft(self) -> None:
        short_id = self._selected_draft_short_id()
        if not short_id:
            return
        # The two cases need different words. Discarding an unfinished intake
        # throws away the whole inspection; discarding a post-submit draft throws
        # away only the un-applied edits and leaves site.toml exactly as it is.
        # Telling an operator their submitted inspection is about to be deleted
        # would stop them clearing a stale draft they genuinely want gone.
        selected = self._selected_draft()
        if selected is not None and selected.has_site_toml:
            body = (
                f"'{short_id}' was already submitted. Discarding drops only the "
                f"edits made since then — the ones not yet applied to site.toml. "
                f"The submitted inspection and its site.toml are untouched."
                f"\n\nThis can't be undone."
            )
        else:
            body = f"Delete the unfinished draft '{short_id}'? This can't be undone."
        resp = QMessageBox.question(
            self,
            "Discard draft?",
            body,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resp == QMessageBox.StandardButton.Yes:
            self.discard_draft(short_id)
