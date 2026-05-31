from __future__ import annotations

"""Inspection-intake screen.

Replaces the wizard placeholder for the operator's primary entry
flow. Left sub-nav lets the operator jump between five sections of
the intake (Customer & Site → Operator → Terra exports → Acquisition
→ Review/Submit); right side hosts the active section panel.

Auto-save lifecycle
-------------------

The screen owns one :class:`IntakeDraft` instance. Every panel
emits :attr:`fieldChanged` when any of its fields change. A
debounced :class:`QTimer` (default 350 ms) coalesces a burst of
changes into one save call so the operator doesn't pay a TOML write
per keystroke. ``save_draft`` writes to
``sites/<short_id>/.intake-draft.toml`` — see
:mod:`terranova_operator.services.intake_draft`.

Until the operator types a non-empty site short id, the draft has
no persistence path, so the auto-save is suppressed. The status bar
shows ``(no short id — draft will save once you set one)`` instead.
"""

from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.intake_panels._base import IntakePanelBase
from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel
from terranova_operator.screens.intake_panels.customer_site import CustomerSitePanel
from terranova_operator.screens.intake_panels.operator import OperatorPanel
from terranova_operator.screens.intake_panels.review_submit import ReviewSubmitPanel
from terranova_operator.screens.intake_panels.terra_exports import TerraExportsPanel
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    load_draft,
    save_draft,
)


_AUTOSAVE_DEBOUNCE_MS = 350


class InspectionIntakeScreen(QWidget):
    inspectionSubmitted = Signal(str)

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()
        self._draft = IntakeDraft()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Left sub-nav
        self._sub_nav = QListWidget(self)
        self._sub_nav.setObjectName("intakeSubNav")
        self._sub_nav.setFixedWidth(200)
        self._sub_nav.currentRowChanged.connect(self._on_section_changed)

        # Right side: stack of panels + status bar
        right = QWidget(self)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._stack = QStackedWidget(right)
        self._stack.setObjectName("intakeStack")
        right_layout.addWidget(self._stack, stretch=1)

        self._status_label = QLabel("", right)
        self._status_label.setObjectName("intakeStatusBar")
        self._status_label.setContentsMargins(16, 6, 16, 6)
        right_layout.addWidget(self._status_label)

        layout.addWidget(self._sub_nav)
        layout.addWidget(right, stretch=1)

        # Build panels
        self._panels: list[IntakePanelBase] = [
            CustomerSitePanel(self._repo_root, parent=self._stack),
            OperatorPanel(parent=self._stack),
            TerraExportsPanel(parent=self._stack),
            AcquisitionPanel(parent=self._stack),
            ReviewSubmitPanel(self._repo_root, parent=self._stack),
        ]
        for panel in self._panels:
            self._sub_nav.addItem(QListWidgetItem(panel.section_title))
            self._stack.addWidget(panel)
            panel.fieldChanged.connect(self._on_panel_field_changed)

        # Review panel emits "submitted" when the operator clicks Submit.
        review = self._panels[-1]
        assert isinstance(review, ReviewSubmitPanel)
        review.submitted.connect(self._on_submitted)

        # Auto-save debounce timer
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(_AUTOSAVE_DEBOUNCE_MS)
        self._save_timer.timeout.connect(self._perform_autosave)

        # Initial state
        self._sub_nav.setCurrentRow(0)
        self._refresh_status()

    # ------------------------------------------------------------------
    # public test affordances
    # ------------------------------------------------------------------

    def current_section_index(self) -> int:
        return self._sub_nav.currentRow()

    def current_section_title(self) -> str:
        item = self._sub_nav.currentItem()
        return item.text() if item is not None else ""

    def draft(self) -> IntakeDraft:
        # Pull the latest from every panel before returning.
        for panel in self._panels:
            panel.apply_to_draft(self._draft)
        return self._draft

    def load_existing_draft(self, short_id: str) -> bool:
        existing = load_draft(self._repo_root, short_id)
        if existing is None:
            return False
        self._draft = existing
        for panel in self._panels:
            panel.populate_from_draft(self._draft)
        self._refresh_status()
        return True

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        """Replace the current draft and re-populate every panel."""
        self._draft = draft
        for panel in self._panels:
            panel.populate_from_draft(self._draft)
        self._refresh_status()

    # ------------------------------------------------------------------
    # signal handlers
    # ------------------------------------------------------------------

    def _on_section_changed(self, index: int) -> None:
        # Pull the active panel's state into the draft before switching
        # so the Review panel always shows the latest values.
        if 0 <= index < len(self._panels):
            for panel in self._panels:
                panel.apply_to_draft(self._draft)
            self._stack.setCurrentIndex(index)
            self._panels[index].populate_from_draft(self._draft)
        self._refresh_status()

    def _on_panel_field_changed(self) -> None:
        self._save_timer.start()

    def _perform_autosave(self) -> None:
        for panel in self._panels:
            panel.apply_to_draft(self._draft)
        if not self._draft.short_id:
            self._refresh_status()
            return
        try:
            save_draft(self._repo_root, self._draft)
        except (OSError, ValueError) as exc:
            self._status_label.setText(f"Draft save failed: {exc}")
            return
        # Refresh review panel summary if it's currently selected.
        current = self._stack.currentWidget()
        if isinstance(current, ReviewSubmitPanel):
            current.populate_from_draft(self._draft)
        self._refresh_status()

    def _on_submitted(self, short_id: str) -> None:
        self._refresh_status()
        self.inspectionSubmitted.emit(short_id)

    def _refresh_status(self) -> None:
        if not self._draft.short_id:
            self._status_label.setText(
                "Draft will save automatically once a site short id is set."
            )
            return
        last = self._draft.last_saved_utc or "(not yet saved)"
        self._status_label.setText(
            f"Draft for {self._draft.short_id} · last saved {last}"
        )
