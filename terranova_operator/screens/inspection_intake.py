from __future__ import annotations

import logging

"""Inspection-intake screen.

Replaces the wizard placeholder for the operator's primary entry
flow. Left sub-nav lets the operator jump between five **intake**
sections (Customer & Site → Operator → Terra exports → Acquisition
→ Review/Submit) plus five **pipeline** sections (Run inspection →
Process → Punchlist → Review queue → Deliver) that activate only after
the operator clicks Submit on the Review panel. "Run inspection" is the
one-command action (audit → detect → analyze → report → deliver); the
others are the manual step-by-step surfaces, and "Review queue" is the
active-learning adjudication panel for an unpublishable run's flagged
detections.

Auto-save lifecycle
-------------------

The screen owns one :class:`IntakeDraft` instance. Every intake
panel emits :attr:`IntakePanelBase.fieldChanged` when any of its
fields change. A debounced :class:`QTimer` (default 350 ms)
coalesces a burst of changes into one save call so the operator
doesn't pay a TOML write per keystroke. ``save_draft`` writes to
``sites/<short_id>/.intake-draft.toml`` — see
:mod:`terranova_operator.services.intake_draft`.

Until the operator types a non-empty site short id, the draft has
no persistence path, so the auto-save is suppressed. The status
bar shows a "draft will save once you set one" hint instead.

Pipeline gating
---------------

The pipeline panels (Run inspection / Process / Punchlist / Review
queue / Deliver) are appended to the sub-nav at construction time but their list-items are
flagged as not-enabled. :meth:`_activate_pipeline_panels` calls each
pipeline panel's :meth:`PipelinePanelBase.set_site` with a
``(short_id, vertical)`` pair and re-enables the sub-nav items. The
operator can then click into them in order: Process to run, Punchlist
to review, Deliver to open the bundle folder.

Two things activate them:

* :meth:`_on_submitted` — the intake was just submitted, this sitting.
* :meth:`open_submitted_inspection` — the operator picked an
  already-submitted site on the Sites screen. Submit was once the only
  activator, which made the pipeline unreachable the moment the app
  closed: Submit deletes the draft, so the site was gone from "Continue
  a draft" too, and the only way back to Punchlist or the Review queue
  was to retype the intake and submit over the existing ``site.toml``.
  Adjudication is by definition a later sitting than the flight, so that
  was the normal path, not an edge case.
"""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.intake_panels._base import IntakePanelBase
from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel
from terranova_operator.screens.intake_panels.customer_site import CustomerSitePanel
from terranova_operator.screens.intake_panels.field_tablet import FieldTabletPanel
from terranova_operator.screens.intake_panels.flight_data import FlightDataPanel
from terranova_operator.screens.intake_panels.operator import OperatorPanel
from terranova_operator.screens.intake_panels.review_submit import ReviewSubmitPanel
from terranova_operator.screens.intake_panels.terra_exports import TerraExportsPanel
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase
from terranova_operator.screens.pipeline_panels.deliver import DeliverPanel
from terranova_operator.screens.pipeline_panels.process import ProcessPipelinePanel
from terranova_operator.screens.pipeline_panels.punchlist import PunchlistPanel
from terranova_operator.screens.pipeline_panels.review_adjudication import (
    ReviewAdjudicationPanel,
)

logger = logging.getLogger(__name__)
from terranova_operator.screens.pipeline_panels.run_inspection import RunInspectionPanel
from terranova_operator.services.config import locate_repo_root
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    UnreadableSiteToml,
    load_draft,
    load_submitted_site,
    save_draft,
)


_AUTOSAVE_DEBOUNCE_MS = 350


class InspectionIntakeScreen(QWidget):
    inspectionSubmitted = Signal(str)

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()
        self._draft = IntakeDraft()
        #: short_id of an inspection submitted in this session, or reopened
        #: from the Sites screen. Both mean the same thing for editing: the
        #: authoritative copy is `site.toml`, and anything typed afterwards
        #: reaches it only through Submit.
        self._submitted_short_id: str = ""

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

        # Intake panels (top of sub-nav)
        self._intake_panels: list[IntakePanelBase] = [
            CustomerSitePanel(self._repo_root, parent=self._stack),
            OperatorPanel(parent=self._stack),
            # Before DJI Terra exports on purpose: photos straight off the card
            # is the ordinary case, and a Terra reconstruction is the
            # exception. It is also the panel `tnv/detect.py` sends the
            # operator to by name.
            FlightDataPanel(parent=self._stack),
            TerraExportsPanel(parent=self._stack),
            AcquisitionPanel(parent=self._stack),
            FieldTabletPanel(self._repo_root, parent=self._stack),
            ReviewSubmitPanel(self._repo_root, parent=self._stack),
        ]

        # Pipeline panels (bottom of sub-nav; gated until Submit fires)
        self._pipeline_panels: list[PipelinePanelBase] = [
            RunInspectionPanel(self._repo_root, parent=self._stack),
            ProcessPipelinePanel(self._repo_root, parent=self._stack),
            PunchlistPanel(self._repo_root, parent=self._stack),
            ReviewAdjudicationPanel(self._repo_root, parent=self._stack),
            DeliverPanel(self._repo_root, parent=self._stack),
        ]

        self._all_panels: list[QWidget] = [*self._intake_panels, *self._pipeline_panels]
        self._intake_panel_count = len(self._intake_panels)

        for panel in self._intake_panels:
            self._sub_nav.addItem(QListWidgetItem(panel.section_title))
            self._stack.addWidget(self._scroll_wrap(panel))
            panel.fieldChanged.connect(self._on_panel_field_changed)

        for panel in self._pipeline_panels:
            item = QListWidgetItem(panel.section_title)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self._sub_nav.addItem(item)
            self._stack.addWidget(self._scroll_wrap(panel))

        # ⚠️ Looked up BY TYPE, not by position. These were `[-1]`, `[4]` and
        # `[0]`, so inserting a panel anywhere before them silently rebound
        # them to the wrong widget — inserting the Flight-data panel broke 51
        # tests at once on exactly that. The asserts caught it loudly, which is
        # why this was a bad afternoon rather than a shipped bug; indexing by
        # type removes the trap instead of renumbering it.
        review = self._panel_of_type(ReviewSubmitPanel)
        review.submitted.connect(self._on_submitted)

        # Field-tablet panel re-emits when a pilot's POST lands so we
        # can re-read the draft off disk and refresh the other panels.
        self._field_tablet_panel = self._panel_of_type(FieldTabletPanel)
        self._field_tablet_panel.submissionReceived.connect(
            self._on_field_tablet_submission
        )

        # (see _panel_of_type below)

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


    def _panel_of_type(self, panel_type):
        """The one intake panel of `panel_type`.

        Raises rather than returning None: a wiring mistake must fail at
        construction with the type named, not hand back a silently unconnected
        panel whose signals simply never fire.
        """
        for panel in self._intake_panels:
            if isinstance(panel, panel_type):
                return panel
        raise RuntimeError(f"no intake panel of type {panel_type.__name__}")

    def current_section_index(self) -> int:
        return self._sub_nav.currentRow()

    def current_section_title(self) -> str:
        item = self._sub_nav.currentItem()
        return item.text() if item is not None else ""

    def draft(self) -> IntakeDraft:
        # Pull the latest from every intake panel before returning.
        for panel in self._intake_panels:
            panel.apply_to_draft(self._draft)
        return self._draft

    def load_existing_draft(self, short_id: str) -> bool:
        existing = load_draft(self._repo_root, short_id)
        if existing is None:
            return False
        self._draft = existing
        for panel in self._intake_panels:
            panel.populate_from_draft(self._draft)
        self._refresh_status()
        return True

    def set_initial_customer(self, slug: str) -> None:
        """Hook called by :class:`MainWindow` when the operator clicks
        "New inspection…" on the Sites screen. Pre-selects the
        customer on the Customer & Site panel and switches focus to
        that panel; other intake fields (site name, operator,
        acquisition, etc.) are left alone so any work-in-progress
        draft survives."""
        if not slug:
            return
        customer_site_panel = self._panel_of_type(CustomerSitePanel)
        assert isinstance(customer_site_panel, CustomerSitePanel)
        customer_site_panel.set_customer_slug(slug)
        self._sub_nav.setCurrentRow(0)

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        """Replace the current draft and re-populate every intake panel."""
        self._draft = draft
        for panel in self._intake_panels:
            panel.populate_from_draft(self._draft)
        self._refresh_status()

    def pipeline_panels(self) -> list[PipelinePanelBase]:
        return list(self._pipeline_panels)

    @property
    def _panels(self) -> list[IntakePanelBase]:
        """Backward-compat shim for tests written before the pipeline
        panels existed; ``_panels`` still refers to the five intake
        panels."""
        return self._intake_panels

    # ------------------------------------------------------------------
    # signal handlers
    # ------------------------------------------------------------------

    def _scroll_wrap(self, panel: QWidget) -> QScrollArea:
        """Wrap a panel in a vertical scroll area so content taller than the window
        is reachable (panels have no scrollbars of their own; without this the bottom
        of a long section — fields, stage log, review list — gets clipped)."""
        scroll = QScrollArea(self._stack)
        scroll.setWidgetResizable(True)  # panel fills width, grows vertically
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(panel)
        return scroll

    def _on_section_changed(self, index: int) -> None:
        if 0 <= index < len(self._all_panels):
            for panel in self._intake_panels:
                panel.apply_to_draft(self._draft)
            self._stack.setCurrentIndex(index)
            target = self._all_panels[index]
            if isinstance(target, IntakePanelBase):
                target.populate_from_draft(self._draft)
            elif isinstance(target, PipelinePanelBase):
                if hasattr(target, "refresh"):
                    target.refresh()
        self._refresh_status()

    def _on_panel_field_changed(self) -> None:
        self._save_timer.start()

    def _perform_autosave(self) -> None:
        for panel in self._intake_panels:
            panel.apply_to_draft(self._draft)
        if not self._draft.short_id:
            self._refresh_status()
            return
        try:
            save_draft(self._repo_root, self._draft)
        except (OSError, ValueError) as exc:
            self._status_label.setText(f"Draft save failed: {exc}")
            return
        # Panels are wrapped in QScrollArea, so resolve the panel by index rather
        # than via currentWidget() (which now returns the scroll wrapper).
        idx = self._stack.currentIndex()
        current = self._all_panels[idx] if 0 <= idx < len(self._all_panels) else None
        if isinstance(current, ReviewSubmitPanel):
            current.populate_from_draft(self._draft)
        self._refresh_status()

    def _on_field_tablet_submission(self, short_id: str) -> None:
        """A pilot POST landed at the LAN server. The handler wrote
        the draft to disk; re-load it so the office-side panels show
        the just-arrived values."""
        if not short_id:
            return
        if short_id != self._draft.short_id:
            # Pilot submitted for a different site than the office is
            # currently editing — skip the in-memory swap; the file
            # is on disk for whoever loads that short_id next.
            return
        reloaded = load_draft(self._repo_root, short_id)
        if reloaded is None:
            return
        self._draft = reloaded
        for panel in self._intake_panels:
            panel.populate_from_draft(self._draft)
        self._refresh_status()

    def _on_submitted(self, short_id: str) -> None:
        self._submitted_short_id = short_id
        self._refresh_status()
        self._activate_pipeline_panels(short_id, self._draft.vertical or "solar")
        self.inspectionSubmitted.emit(short_id)

    def _activate_pipeline_panels(self, short_id: str, vertical: str) -> None:
        """Bind every pipeline panel to ``short_id`` and un-grey its sub-nav row.

        Extracted from :meth:`_on_submitted` because Submit used to be the ONLY
        caller — which meant the pipeline was reachable only in the same sitting
        as the intake, and only by submitting. Adjudicating on Tuesday what you
        flew on Monday meant retyping the whole intake and re-submitting over
        your own ``site.toml``. See :meth:`open_submitted_inspection`.
        """
        for offset, panel in enumerate(self._pipeline_panels):
            panel.set_site(short_id, vertical)
            item = self._sub_nav.item(self._intake_panel_count + offset)
            if item is not None:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled)

    def reload_reference_data(self) -> None:
        """Re-read the on-disk lists the intake panels offer as CHOICES.

        Customers, their sites, and aircraft profiles are created on OTHER
        screens. Every picker here was built once in ``__init__`` and
        ``MainWindow`` constructs each screen at startup and never rebuilds it,
        so a record added minutes ago simply did not exist as far as intake was
        concerned until the whole application restarted.

        ⚠️ Reference data ONLY. This must never touch the draft: it runs on every
        entry to the screen, and re-populating fields from disk here would
        discard whatever the operator has typed and not yet saved. The panels
        capture and restore their current selections for the same reason.
        """
        for panel in self._intake_panels:
            reload_fn = getattr(panel, "reload_reference_data", None)
            if callable(reload_fn):
                try:
                    reload_fn()
                except Exception:  # noqa: BLE001 - a stale list beats a dead screen
                    logger.warning("reference reload failed for %s",
                                   type(panel).__name__, exc_info=True)
            aircraft_fn = getattr(panel, "reload_aircraft_profiles", None)
            if callable(aircraft_fn):
                try:
                    aircraft_fn()
                except Exception:  # noqa: BLE001
                    logger.warning("aircraft reload failed for %s",
                                   type(panel).__name__, exc_info=True)

    def busy_panel_title(self) -> str:
        """Title of a pipeline panel with a run in flight, else ``""``.

        Rebinding mid-run would leave the stage list, log and status line
        describing the newly-opened site while the worker thread keeps writing
        into the old one.
        """
        for panel in self._pipeline_panels:
            if panel.is_busy():
                return panel.section_title
        return ""

    def open_submitted_inspection(self, short_id: str) -> str:
        """Reopen an already-submitted inspection: rehydrate the intake panels
        from ``site.toml``, enable the pipeline, and land on Run inspection.

        Returns ``""`` on success, otherwise a sentence to show the operator.
        Deliberately does NOT create a draft — ``populate_from_draft`` does not
        emit ``fieldChanged``, so nothing arms the autosave and the site does
        not reappear under "Continue a draft" merely for having been opened.
        The draft is recreated only if the operator actually edits a field,
        which is the case where wanting it saved is the whole point.
        """
        if not short_id:
            return "No site selected."
        busy = self.busy_panel_title()
        if busy:
            return (
                f"{busy} is still running. Wait for it to finish (or cancel it) "
                f"before opening another inspection."
            )
        try:
            draft = load_submitted_site(self._repo_root, short_id)
        except UnreadableSiteToml as exc:
            logger.warning("could not open inspection %s: %s", short_id, exc)
            return (
                f"'{short_id}' has a site.toml that can't be parsed, so it "
                f"can't be opened without overwriting it: {exc}"
            )
        except Exception as exc:  # noqa: BLE001 — e.g. UnsafeShortId
            logger.warning("could not open inspection %s: %s", short_id, exc)
            return f"'{short_id}' is not a site this app can open."
        if draft is None:
            return (
                f"'{short_id}' has no site.toml yet — its intake was never "
                f"submitted, so there is no inspection to open."
            )

        self.populate_from_draft(draft)
        # Reopening puts the operator in the same position as a fresh Submit:
        # `site.toml` is the authoritative copy and anything typed from here
        # reaches it only through Submit. Without this, an edit made after
        # reopening autosaves to the draft and the status line calls it saved.
        self._submitted_short_id = short_id
        self._activate_pipeline_panels(short_id, draft.vertical or "solar")
        # Land on the first pipeline section rather than back at Customer &
        # Site: an operator opening a submitted site is here for the pipeline.
        self._sub_nav.setCurrentRow(self._intake_panel_count)
        return ""

    def _refresh_status(self) -> None:
        if not self._draft.short_id:
            self._status_label.setText(
                "Draft will save automatically once a site short id is set."
            )
            return
        last = self._draft.last_saved_utc or "(not yet saved)"
        if self._edited_since_submit():
            # 🔴 "last saved" WAS SHOWN HERE TOO, AND IT WAS A LIE.
            #
            # After Submit, a corrected value autosaves to the DRAFT while
            # `site.toml` — the file detect actually reads — keeps the old one.
            # Driven: ambient corrected 33.9 -> 35.5 left site.toml at 33.9 with
            # the status line reading "last saved <timestamp>". The operator has
            # every reason to believe the correction landed; the run uses the old
            # number. Same shape as the stranded pyranometer reading (#555) and
            # the wiped acquisition block (#565): an operator-entered measurement
            # that never reaches the pipeline, behind a surface that says it did.
            self._status_label.setText(
                f"{self._draft.short_id} was submitted — these edits are saved to "
                f"the draft but NOT yet in site.toml. Press Submit to apply them."
            )
            return
        self._status_label.setText(
            f"Draft for {self._draft.short_id} · last saved {last}"
        )

    def _edited_since_submit(self) -> bool:
        """True when the open draft belongs to an inspection already submitted.

        Keyed on the short_id rather than a bare flag so switching to another
        site cannot leave the warning behind on a genuinely unfinished draft.
        """
        return bool(
            self._submitted_short_id
            and self._draft.short_id == self._submitted_short_id
        )

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------

    def shutdown_panels(self) -> None:
        """Stop background work and flush pending saves. Called on app close.

        Two things are lost without this, both silently:

        * the field-tablet uvicorn QThread keeps running and keeps TCP 8765
          bound, so the next launch cannot bind;
        * the 350 ms autosave debounce swallows the operator's last edit if they
          close the window straight after typing.

        Each step is independent and best-effort — one failure must not prevent
        the others, or stop the app closing.
        """
        try:
            if self._save_timer.isActive():
                self._save_timer.stop()
                self._perform_autosave()      # flush, do not discard
        except Exception:
            logger.warning("autosave flush failed on close", exc_info=True)

        for panel in self._all_panels:
            shutdown = getattr(panel, "shutdown", None)
            if not callable(shutdown):
                continue
            try:
                shutdown()
            except Exception:
                logger.warning(
                    "panel %s failed to shut down", type(panel).__name__,
                    exc_info=True)
