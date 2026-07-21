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
    DeliverOptions,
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


# ---------------------------------------------------------------------------
# Deliver stage — the publishability fork (bite 2)
# ---------------------------------------------------------------------------


def _patch_stages(monkeypatch, *, unpublishable):
    """Stub the three core stages; Analyze returns the publishability flag."""
    monkeypatch.setattr(run_pipeline, "detect_run", lambda a: {"anomalies": 1})
    monkeypatch.setattr(run_pipeline, "analyze_run", lambda a: {"unpublishable": unpublishable})
    monkeypatch.setattr(run_pipeline, "report_generate", lambda a: "report.pdf")


def test_no_deliver_by_default(monkeypatch, tmp_path):
    _patch_stages(monkeypatch, unpublishable=False)
    result = run_inspection(tmp_path)  # deliver defaults False
    assert result.shipped is None
    assert result.needs_review is False
    assert "Deliver" not in [s.name for s in result.stages]


def test_deliver_unpublishable_routes_to_review_not_customer(monkeypatch, tmp_path):
    # Today's reality: detector sub-prod -> unpublishable -> review, never shipped.
    _patch_stages(monkeypatch, unpublishable=True)
    result = run_inspection(tmp_path, deliver=True)
    assert result.publishable is False
    assert result.needs_review is True
    assert result.shipped is None  # non-prod output is NEVER shipped to a customer


def test_deliver_publishable_ships_with_resolved_customer(monkeypatch, tmp_path):
    _patch_stages(monkeypatch, unpublishable=False)
    monkeypatch.setattr(run_pipeline, "_resolve_customer_dir", lambda s: tmp_path / "cust")
    ship_calls = []

    def fake_ship(site, customer, **kw):
        ship_calls.append((site, customer, kw))
        return SimpleNamespace(channel=kw.get("channel"))

    monkeypatch.setattr("tnv.delivery.ship.ship", fake_ship)
    result = run_inspection(
        tmp_path, deliver=True, deliver_options=DeliverOptions(channel="email"),
    )
    assert result.publishable is True
    assert result.needs_review is False
    assert result.shipped is not None
    assert len(ship_calls) == 1
    assert ship_calls[0][2]["channel"] == "email"  # opts threaded through to ship()


def test_deliver_publishable_but_no_customer_raises_readable_gate(monkeypatch, tmp_path):
    _patch_stages(monkeypatch, unpublishable=False)
    monkeypatch.setattr(run_pipeline, "_resolve_customer_dir", lambda s: None)
    with pytest.raises(PipelineGateFailed) as ei:
        run_inspection(tmp_path, deliver=True)
    assert ei.value.stage == "Deliver"
    assert "customer" in ei.value.reason.lower()


# ---------------------------------------------------------------------------
# Active-learning capture — Workstream B1 (runs regardless of deliver)
# ---------------------------------------------------------------------------


def _write_analysis(tmp_path, *, unpublishable):
    """Write the on-disk analysis artifacts capture_review_queue reads (the stubbed
    stages don't produce files, so B1 capture no-ops unless these exist)."""
    import json

    (tmp_path / "site.toml").write_text('[site]\nshort_id = "s1"\nname = "S1"\n', encoding="utf-8")
    adir = tmp_path / "analysis"
    adir.mkdir(parents=True, exist_ok=True)
    (adir / "detect_summary.json").write_text(
        json.dumps({"unpublishable": unpublishable, "unpublishable_reasons": ["model not -prod"]}),
        encoding="utf-8",
    )
    (adir / "anomalies.json").write_text(
        json.dumps([{"id": "a1", "delta_t_c": 6.0}, {"id": "a2", "delta_t_c": 9.0}]),
        encoding="utf-8",
    )


def test_unpublishable_run_captures_review_queue_without_deliver(monkeypatch, tmp_path):
    _patch_stages(monkeypatch, unpublishable=True)
    _write_analysis(tmp_path, unpublishable=True)

    result = run_inspection(tmp_path)  # no deliver — capture still runs

    assert result.review_artifact == tmp_path / "review_queue" / "queue.json"
    assert result.review_artifact.is_file()
    assert result.needs_review is True  # capture routes the run to review


def test_publishable_run_captures_nothing(monkeypatch, tmp_path):
    _patch_stages(monkeypatch, unpublishable=False)
    _write_analysis(tmp_path, unpublishable=False)

    result = run_inspection(tmp_path)

    assert result.review_artifact is None
    assert result.needs_review is False
    assert not (tmp_path / "review_queue").exists()
