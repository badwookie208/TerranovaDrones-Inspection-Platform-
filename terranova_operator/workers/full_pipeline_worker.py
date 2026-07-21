from __future__ import annotations

"""Worker that runs the FULL one-command inspection via ``tnv.run_pipeline``.

Sibling of :class:`ProcessWorker`, which chains only Detect -> Analyze -> Report.
This one owns the whole lifecycle — the ingest-audit gate at the front and the
publishability deliver fork at the back — by wrapping
``tnv.run_pipeline.run_inspection`` so the operator GUI's "Run inspection" action
runs it off the UI thread.

Signal contract (mirrors ``ProcessWorker`` so a panel wires it identically):

* ``stage_started(name)`` / ``stage_finished(name, payload)`` per stage, driven by
  the engine's ``on_stage(name, event)`` callback.
* ``gate_stopped(stage, reason)`` — a gate (bad ingest audit, or no customer record
  at deliver) is a *fix-and-re-run* stop, not a crash. We surface the readable
  reason (Priority #2) instead of letting a ``PipelineGateFailed`` traceback reach
  the operator via the base ``failed`` signal. ``execute`` returns ``None`` in that
  case, so the panel treats a ``None`` result + a ``gate_stopped`` as "stopped at a
  gate" rather than "complete".
* ``finished_work(InspectionResult)`` on a clean run (inherited from the base).
"""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Signal

from tnv.run_pipeline import DeliverOptions, PipelineGateFailed, run_inspection

from terranova_operator.workers.base import PipelineWorker


class FullPipelineWorker(PipelineWorker):
    stage_started = Signal(str)
    stage_finished = Signal(str, object)
    gate_stopped = Signal(str, str)  # (stage, operator-readable reason)

    def __init__(
        self,
        site_dir: Path,
        *,
        frames_dir: Optional[Path] = None,
        deliver: bool = False,
        deliver_options: Optional[DeliverOptions] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._site_dir = Path(site_dir)
        self._frames_dir = Path(frames_dir) if frames_dir is not None else None
        self._deliver = deliver
        self._deliver_options = deliver_options

    def execute(self):
        def on_stage(name: str, event: str) -> None:
            if event == "start":
                self.emit_log(f"-- {name}: starting --")
                self.stage_started.emit(name)
            elif event == "done":
                self.emit_log(f"-- {name}: done --")
                self.stage_finished.emit(name, None)
            elif event == "failed":
                self.emit_log(f"-- {name}: FAILED --")

        try:
            return run_inspection(
                self._site_dir,
                frames_dir=self._frames_dir,
                deliver=self._deliver,
                deliver_options=self._deliver_options,
                on_stage=on_stage,
                should_cancel=self.should_cancel,
            )
        except PipelineGateFailed as exc:
            self.emit_log(f"Stopped at {exc.stage}: {exc.reason}")
            self.gate_stopped.emit(exc.stage, exc.reason)
            return None
