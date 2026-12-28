from __future__ import annotations

"""Run-inspection pipeline panel — the one-command action (automation arc A1 bite 3b).

The canonical GUI surface for "SD card -> delivered report" (Priority #2 — GUI-first;
`tnv run` is the power-user shim). One **Run inspection** button drives the whole
lifecycle via :class:`FullPipelineWorker` (ingest-audit gate -> detect -> analyze ->
report -> deliver/review) off the UI thread, instead of the operator clicking through
the separate Process and Deliver panels.

Mirrors :class:`ProcessPipelinePanel`'s stage-checklist + log + cancel shape and wires
:class:`FullPipelineWorker` the same way it wires ``ProcessWorker`` — plus the worker's
``gate_stopped`` signal, so a failed ingest audit or missing customer record shows a
readable status line (not a traceback).

The ingest-audit gate is fed the site's own ``[detect.rjpeg_frame].frames_dir`` (read
from ``site.toml``), so "from the SD card" needs no extra operator input — the frames
source is already configured at intake.
"""

import time
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from tnv.coverage_notice import (
    COVERAGE_DELIVERED_SUFFIX,
    COVERAGE_STATUS_SUFFIX,
    coverage_notice,
)
from tnv.progress import RollingETA, format_eta
from tnv.run_pipeline import DeliverOptions, configured_frames_dir

from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.error_presenter import present_failure
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase
from terranova_operator.workers.full_pipeline_worker import FullPipelineWorker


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


#: The GUI and the CLI resolve the frames folder through the SAME function.
#: This module used to own a private copy, which the CLI could not import (it
#: lives behind PySide6) — so `tnv run` silently skipped the ingest audit this
#: panel performs. See `tnv.run_pipeline.configured_frames_dir`.
_configured_frames_dir = configured_frames_dir


class RunInspectionPanel(PipelinePanelBase):
    section_title = "Run inspection"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._worker: FullPipelineWorker | None = None
        self._stage_states: dict[str, str] = {}
        #: Per-stage "312/1455  ~52 min left" tail, and the estimator behind it.
        self._stage_progress: dict[str, str] = {}
        self._stage_etas: dict[str, RollingETA] = {}
        self._result: object = None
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
        self._site_label.setObjectName("runSiteLabel")
        card_layout.addWidget(self._site_label)

        self._intro = QLabel(
            "One action: ingest audit → detect → analyze → report. Tick Deliver "
            "below to also ship the bundle (routes to review while the detector "
            "isn't production-grade). A failed check stops with a plain-language "
            "reason — no terminal, no traceback.",
            card,
        )
        self._intro.setWordWrap(True)
        card_layout.addWidget(self._intro)

        self._deliver_check = QCheckBox("Deliver to the customer on completion", card)
        self._deliver_check.setObjectName("runDeliverCheck")
        card_layout.addWidget(self._deliver_check)

        self._stages_list = QListWidget(card)
        self._stages_list.setObjectName("runStagesList")
        card_layout.addWidget(self._stages_list)

        action_row = QHBoxLayout()
        self._run_btn = QPushButton("Run inspection", card)
        self._run_btn.setObjectName("runInspectionButton")
        self._run_btn.setEnabled(False)
        self._run_btn.clicked.connect(self.start_inspection)
        action_row.addWidget(self._run_btn)
        self._cancel_btn = QPushButton("Cancel", card)
        self._cancel_btn.setObjectName("runCancelButton")
        self._cancel_btn.setProperty("secondary", True)
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.clicked.connect(self._on_cancel)
        action_row.addWidget(self._cancel_btn)
        action_row.addStretch(1)
        self._status_label = QLabel("Idle.", card)
        self._status_label.setObjectName("runStatusLabel")
        action_row.addWidget(self._status_label)
        card_layout.addLayout(action_row)

        self._log = QTextEdit(card)
        self._log.setObjectName("runLog")
        self._log.setReadOnly(True)
        card_layout.addWidget(self._log)

        layout.addWidget(card)
        layout.addStretch(1)

    # ------------------------------------------------------------------
    # PipelinePanelBase
    # ------------------------------------------------------------------

    def set_site(self, short_id: str, vertical: str) -> None:
        super().set_site(short_id, vertical)
        site_dir = self._resolved_site_dir()
        self._site_label.setText(f"Site folder:  {site_dir or '(submit intake first)'}")
        self._reset_stages(self._planned_stages())
        self._run_btn.setEnabled(bool(short_id))

    def reset_for_new_site(self) -> None:
        """The log and the status line describe a RUN, and a run belongs to one
        site. ``_reset_stages`` already clears the stage list; these two were
        left showing the previous site's outcome — most misleadingly
        "Complete — delivered to the customer." above a site that has never
        been run, let alone delivered."""
        self._status_label.setText("Idle.")
        self._log.clear()
        self._result = None
        self._coverage_notice = None

    def is_busy(self) -> bool:
        return self._busy

    # ------------------------------------------------------------------
    # public test affordances
    # ------------------------------------------------------------------

    def stage_state(self, name: str) -> str:
        return self._stage_states.get(name, STAGE_STATE_PENDING)

    def result(self) -> object:
        return self._result

    def coverage_notice_text(self) -> str | None:
        return self._coverage_notice

    def status_text(self) -> str:
        return self._status_label.text()

    def start_inspection(self) -> None:
        if self._busy:
            return
        site_dir = self._resolved_site_dir()
        if site_dir is None:
            self._status_label.setText("Cannot run: submit intake first.")
            return

        frames_dir = _configured_frames_dir(site_dir)
        deliver = self._deliver_check.isChecked()

        self._busy = True
        self._result = None
        self._coverage_notice = None
        self._run_site_dir = site_dir
        self._run_btn.setEnabled(False)
        self._cancel_btn.setEnabled(True)
        self._status_label.setText("Running…")
        self._log.clear()
        self._reset_stages(self._planned_stages())

        worker = FullPipelineWorker(
            site_dir,
            frames_dir=frames_dir,
            deliver=deliver,
            deliver_options=DeliverOptions() if deliver else None,
        )
        worker.log.connect(self._append_log)
        worker.stage_started.connect(self._on_stage_started)
        worker.stage_progress.connect(self._on_stage_progress)
        worker.stage_finished.connect(self._on_stage_finished)
        worker.gate_stopped.connect(self._on_gate_stopped)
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

    def _planned_stages(self) -> tuple[str, ...]:
        """Stages the next run will show, based on the site config + Deliver toggle."""
        stages: list[str] = []
        site_dir = self._resolved_site_dir()
        if site_dir is not None and _configured_frames_dir(site_dir) is not None:
            stages.append("Ingest audit")
        stages += ["Detect", "Analyze", "Report"]
        if self._deliver_check.isChecked():
            stages.append("Deliver")
        return tuple(stages)

    def _reset_stages(self, stages: tuple[str, ...]) -> None:
        self._stages_list.clear()
        self._stage_states = {name: STAGE_STATE_PENDING for name in stages}
        for name in stages:
            self._stages_list.addItem(self._stage_text(name))

    def _stage_text(self, name: str) -> str:
        state = self._stage_states.get(name, STAGE_STATE_PENDING)
        text = f"  {_STAGE_PREFIX[state]}  {name}"
        # The progress tail belongs to the RUNNING stage only: leaving "1455/1455"
        # frozen on a finished row reads like the stage is still going.
        if state == STAGE_STATE_RUNNING:
            tail = self._stage_progress.get(name)
            if tail:
                text += f"   {tail}"
        return text

    def _refresh_stage_row(self, name: str) -> None:
        for row in range(self._stages_list.count()):
            item = self._stages_list.item(row)
            if item is not None and name in item.text():
                item.setText(self._stage_text(name))
                return

    def _append_log(self, line: str) -> None:
        self._log.append(line)

    def _on_stage_started(self, name: str) -> None:
        self._stage_states[name] = STAGE_STATE_RUNNING
        self._stage_etas.pop(name, None)      # a re-run starts its own estimate
        self._stage_progress.pop(name, None)
        self._refresh_stage_row(name)

    def _on_stage_progress(self, name: str, done: int, total: int) -> None:
        """Frame-level progress for the running stage.

        Fires once per frame (~1,500 a run). Repainting a list row that often is
        wasted work on the UI thread, so the row is rewritten every 10 frames and on
        the last one — still well under a second between updates at observed rates.
        """
        eta = self._stage_etas.get(name)
        if eta is None or eta.total != total:
            eta = self._stage_etas[name] = RollingETA(total)
        eta.tick(time.monotonic())
        self._stage_progress[name] = (
            f"{done}/{total}  {format_eta(eta.eta_s)}" if total
            else f"{done}  {format_eta(eta.eta_s)}"
        )
        if done % 10 == 0 or done == total:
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

    def _on_gate_stopped(self, stage: str, reason: str) -> None:
        # Readable stop (Priority #2): mark the gating stage failed + show the reason.
        self._stage_states[stage] = STAGE_STATE_FAILED
        self._refresh_stage_row(stage)
        self._status_label.setText(
            f"Stopped at {stage}: {reason}"
            + (COVERAGE_STATUS_SUFFIX if self._coverage_notice else "")
        )

    def _on_finished(self, result: object) -> None:
        self._busy = False
        self._cancel_btn.setEnabled(False)
        self._run_btn.setEnabled(True)
        self._result = result
        if result is None:
            # A gate stopped it; _on_gate_stopped already set the status line.
            return
        if getattr(result, "shipped", None) is not None:
            self._status_label.setText("Complete — delivered to the customer.")
        elif getattr(result, "needs_review", False):
            self._status_label.setText(
                "Complete — routed to review (detector not -prod), not delivered."
            )
        else:
            self._status_label.setText("Complete.")
        if self._coverage_notice:
            # Appended, never replacing: whether the run was delivered or routed
            # to review is still the first thing the operator needs to read.
            delivered = getattr(result, "shipped", None) is not None
            self._status_label.setText(
                self._status_label.text()
                + (COVERAGE_DELIVERED_SUFFIX if delivered else COVERAGE_STATUS_SUFFIX)
            )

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
        # No traceback in the visible log (this panel's docstring already promises
        # "no terminal, no traceback"): plain-language headline + next action; the
        # full trace goes to the error log file.
        headline, action = present_failure(
            exc_type, traceback_text, stage="inspection", message=message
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
