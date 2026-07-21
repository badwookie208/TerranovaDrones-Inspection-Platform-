"""Unit tests for the one-command inspection engine (tnv.run_pipeline).

The engine chains the real tnv.* stages; here we monkeypatch each stage's
module-level name in tnv.run_pipeline (the same name-resolution-at-call-time
pattern the operator worker suite relies on) so the chain, the ingest gate, and
cooperative cancel are tested without real imagery or ML.
"""
from types import SimpleNamespace

import pytest

from tnv import run_pipeline
from tnv.run_pipeline import (
    PipelineCancelled,
    PipelineGateFailed,
    run_inspection,
)


@pytest.fixture
def stage_spy(monkeypatch):
    """Replace each pipeline stage with a recorder; returns the call log."""
    calls: list[str] = []

    def rec(name, ret):
        def _fn(arg):
            calls.append(name)
            return ret
        return _fn

    monkeypatch.setattr(run_pipeline, "detect_run", rec("detect", {"anomalies": 3}))
    monkeypatch.setattr(run_pipeline, "analyze_run", rec("analyze", {"loss_kw": 1.2}))
    monkeypatch.setattr(run_pipeline, "report_generate", rec("report", "report.pdf"))
    return calls


def test_runs_the_three_stages_in_order(stage_spy, tmp_path):
    result = run_inspection(tmp_path)
    assert stage_spy == ["detect", "analyze", "report"]
    assert result.completed is True
    assert result.report == "report.pdf"
    assert [s.name for s in result.stages] == ["Detect", "Analyze", "Report"]


def test_ingest_audit_gate_blocks_before_detect(stage_spy, monkeypatch, tmp_path):
    monkeypatch.setattr(
        run_pipeline, "audit_folder",
        lambda folder: SimpleNamespace(passed=False, issues=["thermal/visible count mismatch"]),
    )
    with pytest.raises(PipelineGateFailed) as ei:
        run_inspection(tmp_path, frames_dir=tmp_path / "sd")
    assert ei.value.stage == "Ingest audit"
    assert "mismatch" in ei.value.reason
    assert stage_spy == []  # detect never ran — the whole point of the gate


def test_ingest_audit_pass_proceeds(stage_spy, monkeypatch, tmp_path):
    monkeypatch.setattr(
        run_pipeline, "audit_folder",
        lambda folder: SimpleNamespace(passed=True, issues=[]),
    )
    result = run_inspection(tmp_path, frames_dir=tmp_path / "sd")
    assert stage_spy == ["detect", "analyze", "report"]
    assert result.stages[0].name == "Ingest audit"
    assert result.completed is True


def test_cancel_between_stages_stops_early(stage_spy, tmp_path):
    # Cancel becomes true after the first stage (detect); analyze/report must not run.
    state = {"n": 0}

    def should_cancel():
        state["n"] += 1
        return state["n"] > 1  # first checkpoint (before detect) passes, next cancels

    with pytest.raises(PipelineCancelled):
        run_inspection(tmp_path, should_cancel=should_cancel)
    assert stage_spy == ["detect"]  # analyze + report never ran


def test_on_stage_callback_reports_start_and_done(stage_spy, tmp_path):
    events: list[tuple[str, str]] = []
    run_inspection(tmp_path, on_stage=lambda name, ev: events.append((name, ev)))
    assert ("Detect", "start") in events
    assert ("Detect", "done") in events
    assert ("Report", "done") in events
    # done follows start for each stage
    assert events.index(("Detect", "start")) < events.index(("Detect", "done"))


def test_gate_failure_emits_failed_event(stage_spy, monkeypatch, tmp_path):
    monkeypatch.setattr(
        run_pipeline, "audit_folder",
        lambda folder: SimpleNamespace(passed=False, issues=["bad EXIF"]),
    )
    events: list[tuple[str, str]] = []
    with pytest.raises(PipelineGateFailed):
        run_inspection(tmp_path, frames_dir=tmp_path, on_stage=lambda n, e: events.append((n, e)))
    assert ("Ingest audit", "failed") in events
