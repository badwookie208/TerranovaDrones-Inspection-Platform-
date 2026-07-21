from __future__ import annotations

"""One-command inspection pipeline engine (automation arc, Workstream A / A1).

Scoping: ``docs/scoping/automation-and-active-learning-arc-2026-07-20.md``.

Today the operator drives the lifecycle in ~3 separate steps (ingest audit, then
the GUI Process panel's Detect→Analyze→Report chain, then a separate Deliver).
This module is the **shared engine** that chains them into one action, so both
surfaces call the same code:

* the GUI "Run inspection" action (a ``PipelineWorker`` wraps ``run_inspection``
  and forwards its callbacks to the progress UI), and
* the power-user CLI ``tnv run <site>``.

Qt-agnostic on purpose: the engine is a plain function taking two callbacks
(``on_stage`` for progress, ``should_cancel`` for cooperative cancel) so it has no
PySide6 dependency and is unit-testable without a GUI. This mirrors how
``terranova_operator/workers/process_worker.py`` already chains the middle three
stages — and it keeps the **module-level ``tnv.*`` imports** so the operator test
suite can ``monkeypatch.setattr(tnv.run_pipeline.<stage>_run, ...)`` (the same
name-resolution-at-call-time reason documented in ``process_worker``).

Gate-aware by design (Strategic Priority #2 — readable errors, no tracebacks in
the operator's face):

* **Ingest audit gate** — a thermal/visible parity or EXIF failure stops BEFORE a
  wasted detect run, raising ``PipelineGateFailed`` with the audit's own issue
  text. The audited folder is the SAME ``[detect.rjpeg_frame].frames_dir`` detect
  will read (detect.py:167-175), so the audit is meaningful.
* **Publishability gate** — handled downstream by ``tnv.analyze`` (PR #377): a
  non-``prod`` model reroutes the export to ``deliverable_unpublishable/`` and the
  deliver step (A1-continued) forks on it — review vs. customer. The engine does
  NOT ship non-``prod`` output.

Scope note: customer/site scaffolding and the IEC pre-flight gate need operator
input (IEC conditions cannot be invented) and stay as the guided intake that
*feeds* this run. "One command from SD card" = for an already-configured site,
run the automatable span ingest-audit → report in one action.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# Module-level so tests can monkeypatch the names (see docstring + process_worker).
from tnv.ingest import audit_folder
from tnv.detect import run as detect_run
from tnv.analyze import run as analyze_run
from tnv.report import generate as report_generate


#: Ordered stage labels the engine runs. "Ingest audit" is present only when a
#: ``frames_dir`` is supplied to audit; the caller uses this for a progress UI.
STAGES: tuple[str, ...] = ("Ingest audit", "Detect", "Analyze", "Report")

#: on_stage(stage_name, event) — event in {"start", "done", "failed"}. Optional.
StageCallback = Callable[[str, str], None]
#: should_cancel() -> bool, polled between stages for cooperative cancel.
CancelCheck = Callable[[], bool]


class PipelineGateFailed(Exception):
    """A gate stopped the run with an operator-readable reason (not a traceback).

    Carries the ``stage`` that gated and a plain-language ``reason`` so the GUI can
    show "Ingest audit — thermal/visible frame count mismatch" instead of a stack.
    """

    def __init__(self, stage: str, reason: str) -> None:
        self.stage = stage
        self.reason = reason
        super().__init__(f"{stage}: {reason}")


class PipelineCancelled(Exception):
    """Raised when ``should_cancel()`` returns True at a checkpoint between stages.
    Mirrors ``terranova_operator.workers.base.PipelineCancelled`` so the GUI worker
    can translate it into the ``cancelled`` signal."""


@dataclass
class StageOutcome:
    name: str
    result: object = None


@dataclass
class InspectionResult:
    """What the engine ran. ``report`` is ``tnv.report.generate``'s return; the
    deliver decision (publishable → ship vs. → review) is the caller's next step,
    A1-continued."""

    site_dir: Path
    stages: list[StageOutcome] = field(default_factory=list)
    completed: bool = False

    @property
    def report(self) -> object:
        for s in self.stages:
            if s.name == "Report":
                return s.result
        return None


def _emit(on_stage: Optional[StageCallback], name: str, event: str) -> None:
    if on_stage is not None:
        on_stage(name, event)


def _checkpoint(should_cancel: Optional[CancelCheck]) -> None:
    if should_cancel is not None and should_cancel():
        raise PipelineCancelled()


def _run_stage(name: str, fn, arg, results: InspectionResult,
               on_stage: Optional[StageCallback]) -> object:
    _emit(on_stage, name, "start")
    try:
        result = fn(arg)
    except PipelineGateFailed:
        _emit(on_stage, name, "failed")
        raise
    except Exception:
        _emit(on_stage, name, "failed")
        raise
    results.stages.append(StageOutcome(name, result))
    _emit(on_stage, name, "done")
    return result


def run_inspection(
    site_dir: str | Path,
    *,
    frames_dir: Optional[str | Path] = None,
    on_stage: Optional[StageCallback] = None,
    should_cancel: Optional[CancelCheck] = None,
) -> InspectionResult:
    """Run the automatable inspection span for one configured site.

    Parameters
    ----------
    site_dir : path
        A scaffolded site directory (``site.toml`` present, ``[detect]`` configured).
    frames_dir : path | None
        The R-JPEG frames folder to AUDIT before detecting — must be the same folder
        as ``[detect.rjpeg_frame].frames_dir`` (the caller resolves it from config).
        ``None`` skips the audit (detect still validates its own config); pass it to
        get the fail-before-wasted-detect gate.
    on_stage, should_cancel : callbacks
        Progress + cooperative cancel; see the type aliases above.

    Returns
    -------
    InspectionResult
        Per-stage outcomes; ``completed`` True once Report returns. The publishability
        fork + deliver is the caller's next step (A1-continued).

    Raises
    ------
    PipelineGateFailed
        The ingest audit did not pass (operator-readable reason).
    PipelineCancelled
        The operator cancelled between stages.
    """
    site_dir = Path(site_dir)
    results = InspectionResult(site_dir=site_dir)

    if frames_dir is not None:
        _emit(on_stage, "Ingest audit", "start")
        report = audit_folder(Path(frames_dir))
        if not getattr(report, "passed", False):
            _emit(on_stage, "Ingest audit", "failed")
            issues = getattr(report, "issues", None) or ["flight folder failed the ingest audit"]
            raise PipelineGateFailed("Ingest audit", "; ".join(str(i) for i in issues))
        results.stages.append(StageOutcome("Ingest audit", report))
        _emit(on_stage, "Ingest audit", "done")

    _checkpoint(should_cancel)
    _run_stage("Detect", detect_run, site_dir, results, on_stage)
    _checkpoint(should_cancel)
    _run_stage("Analyze", analyze_run, site_dir, results, on_stage)
    _checkpoint(should_cancel)
    _run_stage("Report", report_generate, site_dir, results, on_stage)

    results.completed = True
    return results


def cli(argv: list[str] | None = None) -> int:
    """Power-user CLI for the one-command inspection (``tnv run <site_dir>``).

    The GUI "Run inspection" action is the canonical operator surface (Priority
    #2); this shim is the debug/power-user path and shares the same engine.
    """
    import argparse
    import logging
    import os
    import sys

    prog = os.environ.get("TNV_CLI_PROG", "python -m tnv run")
    parser = argparse.ArgumentParser(
        prog=prog,
        description="One-command inspection for a configured site: "
        "ingest audit -> detect -> analyze -> report.",
    )
    parser.add_argument("site_dir", help="Scaffolded site directory (site.toml configured).")
    parser.add_argument(
        "--frames-dir", default=None,
        help="R-JPEG frames folder to audit before detecting (the site's "
        "[detect.rjpeg_frame].frames_dir). Omit to skip the pre-detect audit.",
    )
    args = parser.parse_args(list(sys.argv[1:]) if argv is None else argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger("tnv.run")

    def on_stage(name: str, event: str) -> None:
        marker = {"start": "starting", "done": "done", "failed": "FAILED"}.get(event, event)
        log.info("-- %s: %s --", name, marker)

    try:
        result = run_inspection(args.site_dir, frames_dir=args.frames_dir, on_stage=on_stage)
    except PipelineGateFailed as exc:
        # Readable, operator-facing — no traceback (Priority #2).
        print(f"\nStopped at {exc.stage}: {exc.reason}", file=sys.stderr)
        return 1
    except PipelineCancelled:
        print("\nCancelled.", file=sys.stderr)
        return 130

    print(f"\nInspection complete — {len(result.stages)} stages ran. Report: {result.report}")
    print("Next: review the deliverable, then Deliver (GUI) or `tnv delivery <site_dir>`.")
    return 0


__all__ = [
    "STAGES",
    "StageCallback",
    "CancelCheck",
    "PipelineGateFailed",
    "PipelineCancelled",
    "StageOutcome",
    "InspectionResult",
    "run_inspection",
    "cli",
]
