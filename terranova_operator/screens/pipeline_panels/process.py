from __future__ import annotations

"""Process pipeline panel — standalone QWidget wrapping ProcessWorker.

Equivalent to wizard.py's ``ProcessPage`` but decoupled from the
:class:`QWizard` parent / sibling-page lookup pattern. Takes a
``(short_id, vertical)`` pair via :meth:`set_site`; resolves the
site dir from ``repo_root / "sites" / short_id``; runs the
:class:`ProcessWorker` against it on the operator's click.

Stage progress + log + cancel mirrors the wizard implementation —
same signal contract, same icons.
"""

import logging

# Module-level, defined once, above every use. An undefined `logger` inside an
# `except` raises NameError and takes down the very path it was protecting —
# that shipped once already (#558) and survived review plus a green suite.
logger = logging.getLogger(__name__)

from pathlib import Path

from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from tnv.coverage_notice import COVERAGE_STATUS_SUFFIX, coverage_notice
from tnv._stewardship import STEWARDSHIP_CALLOUT_TEXT, is_stewardship_domain

from terranova_operator.screens._hint_widget import ValidationHintWidget
from terranova_operator.screens.ai_assistant_panel import AIAssistantPanel
from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.error_presenter import present_failure
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase
from terranova_operator.workers.process_worker import (
    ProcessWorker,
    stages_for_vertical,
)


STAGE_STATE_PENDING = "pending"
STAGE_STATE_RUNNING = "running"
STAGE_STATE_DONE = "done"
STAGE_STATE_FAILED = "failed"

_STAGE_PREFIX = {
    STAGE_STATE_PENDING: "[ ]",
    STAGE_STATE_RUNNING: "[…]",
    STAGE_STATE_DONE: "[✓]",
    STAGE_STATE_FAILED: "[✗]",
}


class ProcessPipelinePanel(PipelinePanelBase):
    section_title = "Process"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._worker: ProcessWorker | None = None
        self._stage_states: dict[str, str] = {}
        self._result: dict | None = None
        self._coverage_notice: str | None = None
        self._run_site_dir: Path | None = None
        self._busy: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        self._site_label = QLabel("Site folder:  (submit intake first)", card)
        self._site_label.setObjectName("processSiteLabel")
        card_layout.addWidget(self._site_label)

        self._vertical_label = QLabel("Vertical:     -", card)
        self._vertical_label.setObjectName("processVerticalLabel")
        card_layout.addWidget(self._vertical_label)

        # Stewardship-mode advisory — fires when the site's vertical
        # is in STEWARDSHIP_DOMAINS (methane / agriculture per
        # ADR-0025). Resolved 2026-06-14 newcomer-GUI polish: PR
        # #143 had wired the callout into the customer form's NAICS
        # field, but the equivalent point of action (about to run a
        # stewardship pipeline) had no banner. Reuses the
        # ValidationHintWidget pattern + STEWARDSHIP_CALLOUT_TEXT as
        # the single source of truth shared with the CLI wizard +
        # the customer-form NAICS callout.
        self._stewardship_hint = ValidationHintWidget(
            parent=card, object_name="processStewardshipHint",
        )
        card_layout.addWidget(self._stewardship_hint)

        self._stages_list = QListWidget(card)
        self._stages_list.setObjectName("processStagesList")
        card_layout.addWidget(self._stages_list)

        action_row = QHBoxLayout()
        self._run_btn = QPushButton("Run pipeline", card)
        self._run_btn.setObjectName("processRunButton")
        self._run_btn.setEnabled(False)
        self._run_btn.clicked.connect(self.start_pipeline)
        action_row.addWidget(self._run_btn)
        self._cancel_btn = QPushButton("Cancel", card)
        self._cancel_btn.setObjectName("processCancelButton")
        self._cancel_btn.setProperty("secondary", True)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self._on_cancel)
        action_row.addWidget(self._cancel_btn)
        action_row.addStretch(1)
        self._status_label = QLabel("Idle.", card)
        self._status_label.setObjectName("processStatusLabel")
        action_row.addWidget(self._status_label)
        card_layout.addLayout(action_row)

        self._log = QTextEdit(card)
        self._log.setObjectName("processLog")
        self._log.setReadOnly(True)
        card_layout.addWidget(self._log)

        layout.addWidget(card)

        # PR β'' of the adaptive-assistant arc — collapsible AI
        # assistant panel renders below the Process card. Default
        # collapsed so the operator's primary workflow isn't
        # disrupted; expands on click for a plain-language
        # explanation of calibration warnings from the most-recent
        # pipeline run.
        self._ai_panel = AIAssistantPanel(self)
        layout.addWidget(self._ai_panel)

        layout.addStretch(1)

    # ------------------------------------------------------------------
    # PipelinePanelBase
    # ------------------------------------------------------------------

    def set_site(self, short_id: str, vertical: str) -> None:
        super().set_site(short_id, vertical)
        site_dir = self._resolved_site_dir()
        self._site_label.setText(
            f"Site folder:  {site_dir or '(submit intake first)'}"
        )
        self._vertical_label.setText(f"Vertical:     {vertical or '-'}")

        # Stewardship-mode callout: fires at the point of action
        # (about to run a methane / agriculture pipeline) so the
        # operator sees ADR-0025 referenced inline near the Run
        # button rather than only at customer-onboarding time.
        # Pulls text from tnv._stewardship to stay drift-locked
        # with the CLI wizard + customer-form NAICS callout.
        if is_stewardship_domain(vertical):
            self._stewardship_hint.show_hint(STEWARDSHIP_CALLOUT_TEXT)
        else:
            self._stewardship_hint.clear_hint()

        stages = stages_for_vertical(vertical)
        self._reset_stages(stages)
        self._run_btn.setEnabled(bool(stages) and bool(short_id))

        # Bind the AI assistant panel to the new site. The panel
        # walks the audit log + site.toml internally; rebuilding on
        # set_site means the panel reflects the most-recent run's
        # calibration events when the operator expands it.
        self._ai_panel.set_site(site_dir, repo_root=self._repo_root)

    def shutdown(self) -> None:
        """Forward the app-close teardown to the embedded assistant panel.

        `InspectionIntakeScreen.shutdown_panels` walks the pipeline panels and
        calls `shutdown()` on each; the assistant lives INSIDE this one, so
        without this hop its worker thread is never stopped and Qt prints
        "QThread: Destroyed while thread is still running" on the way out.
        """
        try:
            self._ai_panel.shutdown()
        except Exception:  # noqa: BLE001 - closing must not be blockable
            logger.warning("assistant panel did not shut down", exc_info=True)

    def reset_for_new_site(self) -> None:
        """Same per-run state as the Run panel: the log and status line are
        about the previous site's pipeline, not this one."""
        self._status_label.setText("Idle.")
        self._log.clear()
        self._result = None
        self._coverage_notice = None

    def is_busy(self) -> bool:
        return self._busy

    # ------------------------------------------------------------------
    # public test affordances
    # ------------------------------------------------------------------

    def coverage_notice_text(self) -> str | None:
        return self._coverage_notice

    def stage_state(self, name: str) -> str:
        return self._stage_states.get(name, STAGE_STATE_PENDING)

    def result(self) -> dict | None:
        return self._result

    def start_pipeline(self) -> None:
        if self._busy:
            return
        site_dir = self._resolved_site_dir()
        if site_dir is None or not self._vertical:
            self._status_label.setText("Cannot run: submit intake first.")
            return

        self._busy = True
        self._result = None
        self._coverage_notice = None
        self._run_site_dir = site_dir
        self._run_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._status_label.setText("Running pipeline…")
        self._log.clear()

        worker = ProcessWorker(site_dir, self._vertical)
        worker.log.connect(self._append_log)
        worker.stage_started.connect(self._on_stage_started)
        worker.stage_finished.connect(self._on_stage_finished)
        worker.finished_work.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)
        worker.start()
        self._worker = worker

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------

    def _resolved_site_dir(self) -> Path | None:
        if not self._short_id:
            return None
        return self._repo_root / "sites" / self._short_id

    def _reset_stages(self, stages: tuple[str, ...]) -> None:
        self._stages_list.clear()
        self._stage_states = {name: STAGE_STATE_PENDING for name in stages}
        for name in stages:
            self._stages_list.addItem(self._stage_text(name))

    def _stage_text(self, name: str) -> str:
        state = self._stage_states.get(name, STAGE_STATE_PENDING)
        return f"  {_STAGE_PREFIX[state]}  {name}"

    def _refresh_stage_row(self, name: str) -> None:
        for row in range(self._stages_list.count()):
            item = self._stages_list.item(row)
            if item is None:
                continue
            if name in item.text():
                item.setText(self._stage_text(name))
                break

    def _append_log(self, line: str) -> None:
        self._log.append(line)

    def _on_stage_started(self, name: str) -> None:
        self._stage_states[name] = STAGE_STATE_RUNNING
        self._refresh_stage_row(name)

    def _on_stage_finished(self, name: str, _payload: object) -> None:
        self._stage_states[name] = STAGE_STATE_DONE
        self._refresh_stage_row(name)
        if name == "Detect":
            self._show_coverage_notice()

    def _show_coverage_notice(self) -> None:
        """Put Detect's coverage warning in front of the operator.

        Detect writes it to detect_summary.json and carries on; before
        this, nothing displayed it. Read from the file rather than the
        stage payload so both run panels behave the same.
        """
        # The directory this RUN started on, not whatever site the panel is
        # bound to now: a rebind mid-run must not read another site's summary.
        site_dir = self._run_site_dir
        self._coverage_notice = (
            coverage_notice(site_dir) if site_dir is not None else None
        )
        if self._coverage_notice:
            self._append_log(self._coverage_notice)

    def _on_finished(self, result: object) -> None:
        self._busy = False
        self._cancel_btn.setEnabled(False)
        self._run_btn.setEnabled(True)
        self._status_label.setText(
            "Pipeline complete." + (COVERAGE_STATUS_SUFFIX if self._coverage_notice else "")
        )
        self._result = result if isinstance(result, dict) else {}
        # The run just wrote new calibration audit events; refresh
        # the assistant panel's enablement so the operator sees the
        # explain button activate without having to re-select the site.
        site_dir = self._resolved_site_dir()
        if site_dir is not None:
            self._ai_panel.set_site(site_dir, repo_root=self._repo_root)

    def _on_failed(
        self, exc_type: str, message: str, traceback_text: str
    ) -> None:
        self._busy = False
        self._cancel_btn.setEnabled(False)
        self._run_btn.setEnabled(True)
        for name, state in self._stage_states.items():
            if state == STAGE_STATE_RUNNING:
                self._stage_states[name] = STAGE_STATE_FAILED
                self._refresh_stage_row(name)
        # No traceback in the visible log (GUI-first mandate): plain-language
        # headline + next action; the full trace goes to the error log file.
        headline, action = present_failure(
            exc_type, traceback_text, stage="pipeline", message=message
        )
        self._status_label.setText(f"Failed — {headline}")
        self._append_log(f"{headline} {action}")

    def _on_cancelled(self) -> None:
        self._busy = False
        self._cancel_btn.setEnabled(False)
        self._run_btn.setEnabled(True)
        for name, state in self._stage_states.items():
            if state == STAGE_STATE_RUNNING:
                self._stage_states[name] = STAGE_STATE_PENDING
                self._refresh_stage_row(name)
        self._status_label.setText("Cancelled.")

    def _on_cancel(self) -> None:
        if self._worker is not None and self._busy:
            self._append_log("Cancel requested.")
            self._worker.cancel()
