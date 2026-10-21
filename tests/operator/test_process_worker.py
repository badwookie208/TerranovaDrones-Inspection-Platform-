from __future__ import annotations

"""Tests for ProcessWorker — all four verticals.

Solar runs a 3-stage pipeline (Detect / Analyze / Report); methane,
substation, and agriculture each run a 2-stage pipeline
(<Vertical> / Report). The underlying tnv.* calls are monkeypatched
against sentinel returns so the worker's stage_started /
stage_finished signal lifecycle is exercised without spinning up the
real ML inference or rasterio reads.

Sync-start fixture (PR #76)
---------------------------

``ProcessWorker.start`` is monkeypatched module-wide to use
``QTimer.singleShot(0, self.run)`` instead of the real
``QThread.start()``. The signal sequence we're verifying
(``started_work`` → ``stage_started`` → … → ``finished_work``) is
identical either way: ``PipelineWorker.run`` is pure Python and Qt's
signal delivery doesn't care whether the emitter lives on a
worker thread or the main thread. What changes is that we never
spawn an OS thread, so the cumulative QThread shell leak that's
been crashing the Windows runner since PR #55 (chased through PRs
#61 / #62 / #72 / #74) can't accumulate — there's nothing to
accumulate.

Tests that need the *real* QThread lifecycle (start → run on
background thread → join) live in ``test_workers.py`` against the
base :class:`PipelineWorker` and run in the ``operator`` shard. This
file's tests don't exercise the threading aspect; they exercise the
orchestration + dispatch + failure-propagation logic that's pure
Python regardless of which thread it runs on.
"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QTimer

from terranova_operator.workers.process_worker import (
    SOLAR_STAGES,
    ProcessWorker,
    stages_for_vertical,
)


@pytest.fixture(autouse=True)
def _sync_process_worker_start(monkeypatch):
    """Module-wide: every ``ProcessWorker.start()`` call dispatches
    ``run()`` synchronously through ``QTimer.singleShot(0, ...)``
    instead of spawning a native thread. See the module docstring
    for why this is correct."""
    def _sync_start(self) -> None:
        QTimer.singleShot(0, self.run)

    monkeypatch.setattr(ProcessWorker, "start", _sync_start)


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
    exc_type, message, traceback_text = blocker.args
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
    exc_type, message, traceback_text = blocker.args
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
    exc_type, _msg, _tb = blocker.args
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


def test_a_site_toml_without_a_nameplate_is_refused_before_detect(qtbot, tmp_path, monkeypatch):
    """🔴 Silent-failure review: Submit and Run accepted a site Analyze would
    refuse an hour later. The gate runs before Detect; Detect never starts;
    the operator sees the message naming the field."""
    from tnv.errors import OperatorFacingError

    results = _patch_solar_pipeline(monkeypatch)
    (tmp_path / "site.toml").write_text(
        '[site]\nname = "x"\n[loss_model]\ntariff_usd_per_kwh = 0.05\n', encoding="utf-8")
    worker = ProcessWorker(tmp_path, "solar")
    with qtbot.waitSignal(worker.failed, timeout=5000) as blocker:
        worker.start()
    assert blocker.args[0] == "OperatorFacingError"
    assert "module_w_dc" in blocker.args[1] and "no default" in blocker.args[1]
    assert results == {}                                   # Detect never ran


def test_a_site_toml_with_a_nameplate_runs_and_a_site_dir_without_one_is_detects_problem(
    qtbot, tmp_path, monkeypatch,
):
    results = _patch_solar_pipeline(monkeypatch)
    (tmp_path / "site.toml").write_text('[loss_model]\nmodule_w_dc = 405\n', encoding="utf-8")
    worker = ProcessWorker(tmp_path, "solar")
    with qtbot.waitSignal(worker.finished_work, timeout=5000):
        worker.start()
    assert set(results) == {"detect", "analyze", "report"}
