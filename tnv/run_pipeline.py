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
* **Active-learning capture** (Workstream B1) — when the run is unpublishable, its
  flagged detections are captured into ``review_queue/queue.json`` (``tnv.review_queue``)
  for human adjudication instead of being dropped. This runs after Report regardless
  of ``deliver`` — the flywheel must turn on every unpublishable run.

Scope note: customer/site scaffolding and the IEC pre-flight gate need operator
input (IEC conditions cannot be invented) and stay as the guided intake that
*feeds* this run. "One command from SD card" = for an already-configured site,
run the automatable span ingest-audit → report in one action.
"""

import tomllib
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
#: on_progress(stage_name, done, total) — WITHIN a stage, unlike on_stage which fires
#: only at its edges. Detect is ~95% of a run's wall clock, so stage-edge events alone
#: leave the operator watching a "running" row for an hour with no way to tell a slow
#: run from a hung one. Only Detect reports today; the signature is stage-tagged so
#: another long stage can start reporting without a callback change.
ProgressCallback = Callable[[str, int, int], None]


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
    Deliver stage (when ``deliver=True``) forks on publishability into ``shipped``
    (customer) or ``needs_review`` (routed to Workstream B, never shipped)."""

    site_dir: Path
    stages: list[StageOutcome] = field(default_factory=list)
    completed: bool = False
    #: None until Analyze runs; then True/False from the publishability gate.
    publishable: Optional[bool] = None
    #: The ShipResult when the deliverable was shipped to a customer; else None.
    shipped: object = None
    #: True when the run was unpublishable and routed to review (Workstream B),
    #: NOT shipped. The active-learning capture step consumes these.
    needs_review: bool = False
    #: Path to the captured review queue (``review_queue/queue.json``) when the run
    #: was unpublishable and its detections were captured for adjudication (B1);
    #: None on a publishable run or when there was nothing to capture.
    review_artifact: Optional[Path] = None

    def _stage_result(self, name: str) -> object:
        for s in self.stages:
            if s.name == name:
                return s.result
        return None

    @property
    def report(self) -> object:
        return self._stage_result("Report")


@dataclass
class DeliverOptions:
    """Delivery parameters for the optional Deliver stage; defaults mirror the GUI
    Deliver panel (``pipeline_panels/deliver.py``). The GUI/CLI supply the operator's
    choices. ``pre_flight_checklist_completed`` defaults True because a successful
    Detect means the IEC pre-flight gate already passed (detect.py enforces it) — but
    the caller may override."""

    channel: str = "signed_link"  # "signed_link" (S3) or "email"
    sensitivity_class: str = "farmer_confidential"
    pre_flight_checklist_completed: bool = True
    actor: str = "operator"


def _resolve_customer_dir(site_dir: Path) -> Optional[Path]:
    """``site.toml [customer].slug`` -> ``<repo>/customers/<slug>/`` (mirrors the GUI
    Deliver panel's resolution). Returns None for an orphan/missing customer record."""
    import tomllib

    site_toml = site_dir / "site.toml"
    if not site_toml.is_file():
        return None
    try:
        with open(site_toml, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return None
    slug = ((data.get("customer") or {}).get("slug") or "").strip()
    if not slug:
        return None
    customer_dir = site_dir.resolve().parent.parent / "customers" / slug
    return customer_dir if customer_dir.is_dir() else None


def _emit(on_stage: Optional[StageCallback], name: str, event: str) -> None:
    if on_stage is not None:
        on_stage(name, event)


def _checkpoint(should_cancel: Optional[CancelCheck]) -> None:
    if should_cancel is not None and should_cancel():
        raise PipelineCancelled()


def _run_stage(name: str, fn, arg, results: InspectionResult,
               on_stage: Optional[StageCallback], **fn_kwargs) -> object:
    _emit(on_stage, name, "start")
    try:
        result = fn(arg, **fn_kwargs)
    except PipelineGateFailed:
        _emit(on_stage, name, "failed")
        raise
    except Exception:
        _emit(on_stage, name, "failed")
        raise
    results.stages.append(StageOutcome(name, result))
    _emit(on_stage, name, "done")
    return result


def _deliver(site_dir: Path, results: InspectionResult, opts: DeliverOptions,
             on_stage: Optional[StageCallback]) -> None:
    """The publishability fork (the automation arc's key integration point).

    Publishable -> ship to the customer. NOT publishable (or unknown) -> route to
    review (``needs_review``, Workstream B); the engine never ships non-``prod``
    output. Today the detector is sub-``prod`` so every run routes to review — which
    is exactly the active-learning capture step, not a failure."""
    _emit(on_stage, "Deliver", "start")
    if not results.publishable:  # False or None -> do not ship (safe default)
        results.needs_review = True
        _emit(on_stage, "Deliver", "done")
        return
    customer_dir = _resolve_customer_dir(site_dir)
    if customer_dir is None:
        _emit(on_stage, "Deliver", "failed")
        raise PipelineGateFailed(
            "Deliver",
            "site.toml is missing [customer].slug or customers/<slug>/ does not exist "
            "— wire the site to a customer record before delivering.",
        )
    # Late import keeps boto3/smtplib out of the engine import graph until egress.
    from tnv.delivery.ship import ship

    results.shipped = ship(
        site_dir,
        customer_dir,
        channel=opts.channel,
        pre_flight_checklist_completed=opts.pre_flight_checklist_completed,
        sensitivity_class=opts.sensitivity_class,
        actor=opts.actor,
    )
    _emit(on_stage, "Deliver", "done")


def configured_frames_dir(site_dir: "str | Path") -> "Path | None":
    """The site's ``[detect.rjpeg_frame].frames_dir``, or None.

    None means "this site does not detect from R-JPEG frames, or has not been
    told where they are" — not "skip the check because it is inconvenient".

    🔑 ONE resolver, used by BOTH front doors. The GUI's Run-inspection panel
    read this out of ``site.toml`` and fed it to the ingest audit; the CLI did
    not, so ``tnv run <site>`` silently skipped the audit that the button
    performs — while START-HERE.md presents the two as equivalent. The parity
    check that gate runs is the one that catches a flight flown with the
    thermal payload off, which has already cost a real sortie. A private copy
    in the Qt module could not be reached from the CLI at all.
    """
    site_toml = Path(site_dir) / "site.toml"
    if not site_toml.is_file():
        return None
    try:
        with open(site_toml, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        # Unreadable config is detect's problem to report, with its own
        # operator-facing message — not a reason to invent a frames folder.
        return None
    frames = ((data.get("detect") or {}).get("rjpeg_frame") or {}).get("frames_dir")
    return Path(frames) if frames else None


def run_inspection(
    site_dir: str | Path,
    *,
    frames_dir: Optional[str | Path] = None,
    skip_audit: bool = False,
    deliver: bool = False,
    deliver_options: Optional[DeliverOptions] = None,
    on_stage: Optional[StageCallback] = None,
    should_cancel: Optional[CancelCheck] = None,
    on_progress: Optional[ProgressCallback] = None,
) -> InspectionResult:
    """Run the automatable inspection span for one configured site.

    Parameters
    ----------
    site_dir : path
        A scaffolded site directory (``site.toml`` present, ``[detect]`` configured).
    frames_dir : path | None
        The R-JPEG frames folder to AUDIT before detecting. ``None`` means
        "resolve it from ``[detect.rjpeg_frame].frames_dir``" — it no longer
        means "skip the audit". Pass a path only to audit a DIFFERENT folder
        than the site is configured with.
    skip_audit : bool
        Explicitly run without the pre-detect audit. This is the only way to
        skip it now. It used to be the default whenever the caller simply did
        not pass ``frames_dir``, which is how ``tnv run`` came to omit the
        visible/thermal parity gate that the GUI button applies — a flight flown
        with the thermal payload off produced a clean-looking run.
    deliver : bool
        When True, run the Deliver stage after Report: ship to the customer if the
        run is publishable, else set ``needs_review`` (unpublishable -> Workstream B).
        Default False (run through Report only).
    deliver_options : DeliverOptions | None
        Channel / sensitivity / actor for the ship; defaults to ``DeliverOptions()``.
    on_stage, should_cancel : callbacks
        Progress + cooperative cancel; see the type aliases above.
    on_progress : callback | None
        Frame-level progress WITHIN Detect — ``(stage, done, total)``. Optional, and
        best-effort: detect swallows anything this raises rather than losing the run.

    Returns
    -------
    InspectionResult
        Per-stage outcomes; ``completed`` True once the run finishes. ``publishable``
        is set after Analyze; ``shipped`` / ``needs_review`` reflect the Deliver fork.

    Raises
    ------
    PipelineGateFailed
        The ingest audit did not pass, or (in Deliver) no customer record resolves.
    PipelineCancelled
        The operator cancelled between stages.
    """
    site_dir = Path(site_dir)
    results = InspectionResult(site_dir=site_dir)

    # Resolve from the site's own config unless the caller passed a folder or
    # asked to skip. A site that does not detect from frames still resolves to
    # None and runs no audit — same as before for those.
    if frames_dir is None and not skip_audit:
        frames_dir = configured_frames_dir(site_dir)

    if frames_dir is not None and not skip_audit:
        _emit(on_stage, "Ingest audit", "start")
        report = audit_folder(Path(frames_dir))
        if not getattr(report, "passed", False):
            _emit(on_stage, "Ingest audit", "failed")
            issues = getattr(report, "issues", None) or ["flight folder failed the ingest audit"]
            raise PipelineGateFailed("Ingest audit", "; ".join(str(i) for i in issues))
        results.stages.append(StageOutcome("Ingest audit", report))
        _emit(on_stage, "Ingest audit", "done")

    _checkpoint(should_cancel)
    # The kwarg is passed ONLY when a caller actually wants progress, so the default
    # path calls detect exactly as it always did — which also keeps every test double
    # that stands in for a stage with a one-argument callable working.
    #
    # The stage name is tagged here rather than inside detect: detect counts frames and
    # has no business knowing what the pipeline calls the step it runs inside.
    detect_kwargs = {}
    if on_progress is not None:
        detect_kwargs["on_progress"] = (
            lambda done, total: on_progress("Detect", done, total)
        )
    _run_stage("Detect", detect_run, site_dir, results, on_stage, **detect_kwargs)
    _checkpoint(should_cancel)
    analyze_result = _run_stage("Analyze", analyze_run, site_dir, results, on_stage)
    # The publishability gate lives in tnv.analyze (PR #377): its result carries
    # `unpublishable`, so the deliver fork needs no new gate logic here.
    if isinstance(analyze_result, dict) and "unpublishable" in analyze_result:
        results.publishable = not bool(analyze_result["unpublishable"])
    _checkpoint(should_cancel)
    _run_stage("Report", report_generate, site_dir, results, on_stage)

    # Active-learning capture (Workstream B1): an unpublishable run's flagged
    # detections are captured for human adjudication instead of being dropped. This
    # runs regardless of `deliver` — the flywheel must turn on every unpublishable
    # run, not only when the operator opts to deliver. It is a no-op (returns None)
    # on a publishable run or when there is nothing to review. A write failure here
    # is deliberately NOT swallowed: it only does IO on an unpublishable run (which
    # never ships), so failing loud surfaces a real disk/permission error without
    # ever blocking a customer delivery — do not wrap this in a bare except.
    from tnv.review_queue import capture_review_queue

    results.review_artifact = capture_review_queue(site_dir)
    if results.review_artifact is not None:
        results.needs_review = True

    if deliver:
        _checkpoint(should_cancel)
        _deliver(site_dir, results, deliver_options or DeliverOptions(), on_stage)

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
        help="Audit a DIFFERENT frames folder than the site is configured with. "
        "Omitting this resolves [detect.rjpeg_frame].frames_dir from site.toml "
        "— it does not skip the audit.",
    )
    parser.add_argument(
        "--skip-audit", action="store_true",
        help="Run without the pre-detect ingest audit. The audit catches a "
        "flight flown with the thermal payload off; skipping it is now an "
        "explicit choice rather than the default.",
    )
    parser.add_argument(
        "--deliver", action="store_true",
        help="After the report, ship to the customer IF the run is publishable; "
        "otherwise route it to review (the detector is currently sub-prod, so runs "
        "route to review, not the customer).",
    )
    parser.add_argument(
        "--channel", choices=("signed_link", "email"), default="signed_link",
        help="Delivery channel when --deliver ships (default: signed_link / S3).",
    )
    parser.add_argument(
        "--sensitivity", default="farmer_confidential",
        help="Sensitivity class stamped on the delivery (default: farmer_confidential).",
    )
    args = parser.parse_args(list(sys.argv[1:]) if argv is None else argv)

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger("tnv.run")

    def on_stage(name: str, event: str) -> None:
        marker = {"start": "starting", "done": "done", "failed": "FAILED"}.get(event, event)
        log.info("-- %s: %s --", name, marker)

    try:
        result = run_inspection(
            args.site_dir,
            frames_dir=args.frames_dir,
            skip_audit=args.skip_audit,
            deliver=args.deliver,
            deliver_options=DeliverOptions(channel=args.channel, sensitivity_class=args.sensitivity),
            on_stage=on_stage,
        )
    except PipelineGateFailed as exc:
        # Readable, operator-facing — no traceback (Priority #2).
        print(f"\nStopped at {exc.stage}: {exc.reason}", file=sys.stderr)
        return 1
    except PipelineCancelled:
        print("\nCancelled.", file=sys.stderr)
        return 130

    print(f"\nInspection complete — {len(result.stages)} stages ran. Report: {result.report}")
    if result.review_artifact is not None:
        print(f"Unpublishable run (detector not -prod) — detections captured for "
              f"review: {result.review_artifact}")
    if args.deliver and result.shipped is not None:
        print(f"Delivered to the customer via {getattr(result.shipped, 'channel', args.channel)}.")
    elif args.deliver and result.needs_review:
        print("Not delivered: routed to review for active-learning adjudication.")
    elif result.review_artifact is None:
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
    "DeliverOptions",
    "run_inspection",
    "cli",
]
