from __future__ import annotations

"""Worker that runs the solar end-to-end pipeline against a site dir.

PR 4c lands the solar vertical only. The pipeline is:

  1. Detect  -> tnv.detect.run(site_dir)        ML inference + raw anomalies
  2. Analyze -> tnv.analyze.run(site_dir)       classify + production_loss + punchlist
  3. Report  -> tnv.report.generate(site_dir)   Jinja2 HTML + Edge headless PDF

Each stage emits :attr:`stage_started(name)` before the underlying
call and :attr:`stage_finished(name)` after a successful return. A
stage that raises propagates as :attr:`failed` on the base class
(``PipelineWorker.failed``) — partial work is not rolled back; the
operator inspects the log and re-runs after fixing the input.

Non-solar verticals (methane, substation, agriculture) raise
``NotImplementedError`` from :meth:`execute`; the corresponding
orchestrators land in a follow-up PR that wires ``tnv.methane`` etc.
This keeps PR 4c reviewable in one sitting.
"""

from pathlib import Path

from tnv.analyze import run as analyze_run
from tnv.detect import run as detect_run
from tnv.report import generate as report_generate

from terranova_operator.workers.base import PipelineCancelled, PipelineWorker
from PySide6.QtCore import Signal


SOLAR_STAGES: tuple[str, ...] = ("Detect", "Analyze", "Report")


class ProcessWorker(PipelineWorker):
    stage_started = Signal(str)
    stage_finished = Signal(str, object)

    def __init__(self, site_dir: Path, vertical: str, parent=None) -> None:
        super().__init__(parent)
        self._site_dir = Path(site_dir)
        self._vertical = vertical

    @property
    def stage_names(self) -> tuple[str, ...]:
        if self._vertical == "solar":
            return SOLAR_STAGES
        return ()

    def execute(self) -> dict:
        if self._vertical != "solar":
            raise NotImplementedError(
                f"Process page only supports solar in PR 4c; "
                f"{self._vertical} orchestrator lands in a follow-up. "
                "See VERTICAL_CHOICES in terranova_operator.screens.wizard."
            )

        results: dict[str, object] = {}

        self._run_stage("Detect", detect_run, results)
        self._check_cancel()

        self._run_stage("Analyze", analyze_run, results)
        self._check_cancel()

        self._run_stage("Report", report_generate, results)
        return results

    def _run_stage(self, name: str, fn, results: dict[str, object]) -> None:
        self.emit_log(f"-- {name}: starting --")
        self.stage_started.emit(name)
        result = fn(self._site_dir)
        results[name.lower()] = result
        self.emit_log(f"-- {name}: complete --")
        self.stage_finished.emit(name, result)

    def _check_cancel(self) -> None:
        if self.should_cancel():
            self.emit_log("Cancel requested by operator.")
            raise PipelineCancelled()
