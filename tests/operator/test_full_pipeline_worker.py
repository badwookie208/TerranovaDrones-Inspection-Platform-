from __future__ import annotations

"""Tests for FullPipelineWorker — the one-command inspection GUI worker.

Wraps ``tnv.run_pipeline.run_inspection`` (ingest-audit -> detect -> analyze ->
report -> deliver/review). The engine's stage functions are monkeypatched at the
``tnv.run_pipeline`` module level (run_inspection resolves them at call time), so
the worker's signal lifecycle is exercised without real ML / rasterio.

Sync-start fixture: same pattern as test_process_worker.py — ``start`` dispatches
``run()`` via ``QTimer.singleShot(0, ...)`` instead of a native thread, so no
QThread shell accumulates on the Windows runner.
"""

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QTimer

from tnv import run_pipeline
from terranova_operator.workers.full_pipeline_worker import FullPipelineWorker


@pytest.fixture(autouse=True)
def _sync_start(monkeypatch):
    def _sync(self) -> None:
        QTimer.singleShot(0, self.run)

    monkeypatch.setattr(FullPipelineWorker, "start", _sync)


def _patch_stages(monkeypatch, *, unpublishable=True):
    # `on_progress` mirrors the real ``tnv.detect.run`` signature. The worker always
    # supplies a progress callback, so a double that cannot accept one would fail the
    # run for a reason that has nothing to do with what these tests check.
    monkeypatch.setattr(run_pipeline, "detect_run",
                        lambda a, on_progress=None: {"anomalies": 3})
    monkeypatch.setattr(run_pipeline, "analyze_run", lambda a: {"unpublishable": unpublishable})
    monkeypatch.setattr(run_pipeline, "report_generate", lambda a: a / "deliverable" / "report.pdf")


def test_worker_runs_full_span_and_emits_stage_signals(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch)
    worker = FullPipelineWorker(tmp_path)

    events: list[str] = []
    worker.stage_started.connect(lambda n: events.append(f"start:{n}"))
    worker.stage_finished.connect(lambda n, _p: events.append(f"done:{n}"))

    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()

    result = blocker.args[0]
    assert result.completed is True
    assert [s.name for s in result.stages] == ["Detect", "Analyze", "Report"]
    assert events == [
        "start:Detect", "done:Detect",
        "start:Analyze", "done:Analyze",
        "start:Report", "done:Report",
    ]


def test_worker_ingest_gate_emits_readable_gate_stopped(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch)
    monkeypatch.setattr(
        run_pipeline, "audit_folder",
        lambda folder: SimpleNamespace(passed=False, issues=["thermal/visible count mismatch"]),
    )
    worker = FullPipelineWorker(tmp_path, frames_dir=tmp_path / "sd")

    with qtbot.waitSignal(worker.gate_stopped, timeout=5000) as blocker:
        worker.start()
    stage, reason = blocker.args
    assert stage == "Ingest audit"
    assert "mismatch" in reason  # readable reason, not a traceback


def test_worker_deliver_unpublishable_routes_to_review(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch, unpublishable=True)
    worker = FullPipelineWorker(tmp_path, deliver=True)

    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()
    result = blocker.args[0]
    assert result.publishable is False
    assert result.needs_review is True
    assert result.shipped is None  # never ships sub-prod output


def test_worker_emits_log_lines_per_stage(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch)
    worker = FullPipelineWorker(tmp_path)

    received: list[str] = []
    worker.log.connect(received.append)
    with qtbot.waitSignal(worker.finished_work, timeout=5000):
        worker.start()
    assert any("Detect: starting" in line for line in received)
    assert any("Detect: done" in line for line in received)
    assert any("Report: done" in line for line in received)
