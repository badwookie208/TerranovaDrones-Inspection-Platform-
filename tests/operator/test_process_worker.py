from __future__ import annotations

"""Tests for ProcessWorker — all four verticals.

Solar runs a 3-stage pipeline (Detect / Analyze / Report); methane,
substation, and agriculture each run a 2-stage pipeline
(<Vertical> / Report). The underlying tnv.* calls are monkeypatched
against sentinel returns so the worker's stage_started /
stage_finished signal lifecycle is exercised without spinning up the
real ML inference or rasterio reads.
"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from terranova_operator.workers.process_worker import (
    SOLAR_STAGES,
    ProcessWorker,
    stages_for_vertical,
)


def _patch_solar_pipeline(monkeypatch, results: dict | None = None):
    results = results if results is not None else {}

    def _detect(site_dir: Path) -> dict:
        return results.setdefault("detect", {"anomalies": 3})

    def _analyze(site_dir: Path) -> dict:
        return results.setdefault("analyze", {"classified": 3})

    def _report(site_dir: Path) -> Path:
        return results.setdefault("report", site_dir / "deliverable" / "report.pdf")

    monkeypatch.setattr("terranova_operator.workers.process_worker.detect_run", _detect)
    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.analyze_run", _analyze
    )
    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.report_generate", _report
    )
    return results


def test_solar_worker_runs_all_three_stages(qtbot, tmp_path, monkeypatch):
    _patch_solar_pipeline(monkeypatch)
    worker = ProcessWorker(tmp_path, "solar")

    stage_events: list[str] = []
    worker.stage_started.connect(lambda name: stage_events.append(f"start:{name}"))
    worker.stage_finished.connect(
        lambda name, _payload: stage_events.append(f"done:{name}")
    )

    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()

    result = blocker.args[0]
    assert set(result.keys()) == {"detect", "analyze", "report"}
    assert stage_events == [
        "start:Detect", "done:Detect",
        "start:Analyze", "done:Analyze",
        "start:Report", "done:Report",
    ]


def test_solar_worker_stage_names_property(tmp_path):
    worker = ProcessWorker(tmp_path, "solar")
    assert worker.stage_names == SOLAR_STAGES


@pytest.mark.parametrize(
    "vertical, expected",
    [
        ("solar", ("Detect", "Analyze", "Report")),
        ("methane", ("Methane", "Report")),
        ("substation", ("Substation", "Report")),
        ("agriculture", ("Agriculture", "Report")),
        ("unknown", ()),
    ],
)
def test_stages_for_vertical(vertical, expected):
    assert stages_for_vertical(vertical) == expected


def test_unknown_vertical_emits_failed_value_error(qtbot, tmp_path):
    worker = ProcessWorker(tmp_path, "not-a-vertical")
    with qtbot.waitSignal(worker.failed, timeout=5000) as blocker:
        worker.start()
    exc_type, traceback_text = blocker.args
    assert exc_type == "ValueError"
    assert "not-a-vertical" in traceback_text


def _patch_domain_pipeline(
    monkeypatch, vertical: str, results: dict | None = None
):
    """Monkeypatch the domain orchestrator + report stage for a non-solar vertical."""
    results = results if results is not None else {}

    def _domain(site_dir):
        return results.setdefault(vertical, {"emissions": 42})

    def _report(site_dir):
        return results.setdefault("report", site_dir / "deliverable" / "report.pdf")

    monkeypatch.setattr(
        f"terranova_operator.workers.process_worker.{vertical}_run", _domain
    )
    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.report_generate", _report
    )
    return results


@pytest.mark.parametrize(
    "vertical, stage_label",
    [
        ("methane", "Methane"),
        ("substation", "Substation"),
        ("agriculture", "Agriculture"),
    ],
)
def test_non_solar_worker_runs_two_stages(
    qtbot, tmp_path, monkeypatch, vertical, stage_label
):
    _patch_domain_pipeline(monkeypatch, vertical)
    worker = ProcessWorker(tmp_path, vertical)

    stage_events: list[str] = []
    worker.stage_started.connect(lambda name: stage_events.append(f"start:{name}"))
    worker.stage_finished.connect(
        lambda name, _payload: stage_events.append(f"done:{name}")
    )

    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()

    result = blocker.args[0]
    assert set(result.keys()) == {vertical, "report"}
    assert stage_events == [
        f"start:{stage_label}", f"done:{stage_label}",
        "start:Report", "done:Report",
    ]


@pytest.mark.parametrize("vertical", ["methane", "substation", "agriculture"])
def test_non_solar_failure_in_domain_stage_propagates(
    qtbot, tmp_path, monkeypatch, vertical
):
    def _boom(site_dir):
        raise RuntimeError(f"{vertical} pipeline failed")

    monkeypatch.setattr(
        f"terranova_operator.workers.process_worker.{vertical}_run", _boom
    )

    worker = ProcessWorker(tmp_path, vertical)
    with qtbot.waitSignal(worker.failed, timeout=5000) as blocker:
        worker.start()
    exc_type, traceback_text = blocker.args
    assert exc_type == "RuntimeError"
    assert vertical in traceback_text


def test_worker_propagates_stage_exception_as_failed(qtbot, tmp_path, monkeypatch):
    _patch_solar_pipeline(monkeypatch)

    def _analyze_boom(site_dir: Path) -> dict:
        raise RuntimeError("classify exploded")

    monkeypatch.setattr(
        "terranova_operator.workers.process_worker.analyze_run", _analyze_boom
    )

    worker = ProcessWorker(tmp_path, "solar")
    with qtbot.waitSignal(worker.failed, timeout=5000) as blocker:
        worker.start()
    exc_type, _tb = blocker.args
    assert exc_type == "RuntimeError"


def test_worker_emits_log_lines_per_stage(qtbot, tmp_path, monkeypatch):
    _patch_solar_pipeline(monkeypatch)
    worker = ProcessWorker(tmp_path, "solar")

    received: list[str] = []
    worker.log.connect(received.append)
    with qtbot.waitSignal(worker.finished_work, timeout=5000):
        worker.start()

    # Each stage emits two log lines (start + complete).
    assert any("Detect: starting" in line for line in received)
    assert any("Detect: complete" in line for line in received)
    assert any("Analyze: starting" in line for line in received)
    assert any("Report: complete" in line for line in received)
