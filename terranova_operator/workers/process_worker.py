from __future__ import annotations

"""Worker that runs the end-to-end pipeline against a site dir.

Solar is the only 3-stage vertical:

  1. Detect   -> tnv.detect.run(site_dir)        ML inference + raw anomalies
  2. Analyze  -> tnv.analyze.run(site_dir)       classify + production_loss + punchlist
  3. Report   -> tnv.report.generate(site_dir)   Jinja2 HTML + Edge headless PDF

Methane / substation / agriculture each ship as a single
domain-orchestrator + the shared report step:

  1. <Vertical>  -> tnv.<vertical>.run(site_dir)     full domain pipeline
  2. Report      -> tnv.report.generate(site_dir)    PDF deliverable

Each stage emits :attr:`stage_started(name)` before the underlying
call and :attr:`stage_finished(name)` after a successful return. A
stage that raises propagates as :attr:`failed` on the base class —
partial work is not rolled back; the operator inspects the log and
re-runs after fixing the input.

Why the dispatch is name-based rather than table-driven
-------------------------------------------------------

Earlier drafts stored ``(stage_label, callable)`` tuples in a
module-level dict so :meth:`execute` could iterate. That captured the
underlying ``tnv.*`` callables at import time, which made the test
suite's ``monkeypatch.setattr`` calls (which only rebind the
module-level name, not the dict's snapshot) silently fall through to
the real ``rasterio`` / ML paths. The current shape passes the
callable straight into :meth:`_run_domain` from :meth:`execute`, so
Python resolves the global at call time and tests can monkeypatch
``terranova_operator.workers.process_worker.<vertical>_run`` the way
the rest of the operator suite does.
"""

from pathlib import Path

from tnv.agriculture import run as agriculture_run
from tnv.analyze import run as analyze_run
from tnv.detect import run as detect_run
from tnv.methane import run as methane_run
from tnv.nameplate import require_module_nameplate
from tnv.report import generate as report_generate
from tnv.substation import run as substation_run

from PySide6.QtCore import Signal

from terranova_operator.workers.base import PipelineCancelled, PipelineWorker


SOLAR_STAGES: tuple[str, ...] = ("Detect", "Analyze", "Report")

_NON_SOLAR_STAGE_LABELS: dict[str, str] = {
    "methane": "Methane",
    "substation": "Substation",
    "agriculture": "Agriculture",
}


def stages_for_vertical(vertical: str) -> tuple[str, ...]:
    """Return the ordered stage labels :class:`ProcessWorker` will run
    for ``vertical``. Empty tuple if the vertical isn't supported."""
    if vertical == "solar":
        return SOLAR_STAGES
    if vertical in _NON_SOLAR_STAGE_LABELS:
        return (_NON_SOLAR_STAGE_LABELS[vertical], "Report")
    return ()


class ProcessWorker(PipelineWorker):
    stage_started = Signal(str)
    stage_finished = Signal(str, object)

    def __init__(self, site_dir: Path, vertical: str, parent=None) -> None:
        super().__init__(parent)
        self._site_dir = Path(site_dir)
        self._vertical = vertical

    @property
    def stage_names(self) -> tuple[str, ...]:
        return stages_for_vertical(self._vertical)

    def execute(self) -> dict:
        if self._vertical == "solar":
            return self._run_solar()
        if self._vertical == "methane":
            return self._run_domain("Methane", methane_run)
        if self._vertical == "substation":
            return self._run_domain("Substation", substation_run)
        if self._vertical == "agriculture":
            return self._run_domain("Agriculture", agriculture_run)
        raise ValueError(
            f"Unknown vertical {self._vertical!r}. Supported: "
            f"solar, {', '.join(_NON_SOLAR_STAGE_LABELS)}."
        )

    def _run_solar(self) -> dict:
        results: dict[str, object] = {}
        # 🔴 The nameplate gate runs HERE, before an hour of Detect: Analyze
        # would refuse the same site after it (silent-failure review
        # 2026-10-20). A site dir with no site.toml is Detect's own error
        # to report; a site.toml that cannot be parsed is too.
        self._require_nameplate()
        self._run_stage("Detect", detect_run, results)
        self._check_cancel()
        self._run_stage("Analyze", analyze_run, results)
        self._check_cancel()
        self._run_stage("Report", report_generate, results)
        return results

    def _require_nameplate(self) -> None:
        import tomllib

        path = self._site_dir / "site.toml"
        if not path.is_file():
            return
        try:
            with open(path, "rb") as fh:
                cfg = tomllib.load(fh)
        except (OSError, ValueError):
            return                                   # Detect reports an unreadable site.toml
        require_module_nameplate(cfg)

    def _run_domain(self, stage_label: str, orchestrator) -> dict:
        results: dict[str, object] = {}
        self._run_stage(stage_label, orchestrator, results)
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
