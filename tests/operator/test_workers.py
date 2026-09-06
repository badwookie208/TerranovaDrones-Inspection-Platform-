from __future__ import annotations

"""Tests for the PipelineWorker(QThread) base + Ingest/Validate workers.

The base-class tests use a trivial in-line subclass so the lifecycle
(started_work → finished_work / failed / cancelled) is exercised
independently of any tnv/ entry point. The two real workers are then
exercised against synthetic-folder fixtures and monkeypatched tnv/
calls so the tests don't depend on a real DJI flight folder or a real
radiometric GeoTIFF.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QObject

from tnv.ingest import IngestReport
from tnv.validate import ValidationResult

from terranova_operator.workers.base import PipelineCancelled, PipelineWorker
from terranova_operator.workers.ingest_worker import IngestWorker
from terranova_operator.workers.validate_worker import ValidateWorker


class _SuccessWorker(PipelineWorker):
    def execute(self) -> str:
        self.emit_log("hello")
        self.emit_progress(50)
        return "ok"


class _FailingWorker(PipelineWorker):
    def execute(self) -> str:
        raise RuntimeError("boom")


class _CancellingWorker(PipelineWorker):
    def execute(self) -> None:
        raise PipelineCancelled()


def test_success_worker_emits_started_then_finished(qtbot):
    worker = _SuccessWorker()
    with qtbot.waitSignal(worker.finished_work, timeout=2000) as blocker:
        worker.start()
    assert blocker.args == ["ok"]


def test_failing_worker_emits_failed_with_type_and_traceback(qtbot):
    worker = _FailingWorker()
    with qtbot.waitSignal(worker.failed, timeout=2000) as blocker:
        worker.start()
    exc_type, message, traceback_text = blocker.args
    assert exc_type == "RuntimeError"
    assert "boom" in traceback_text


def test_cancelled_worker_emits_cancelled_signal(qtbot):
    worker = _CancellingWorker()
    with qtbot.waitSignal(worker.cancelled, timeout=2000):
        worker.start()


def test_progress_signal_is_clamped(qtbot):
    received: list[int] = []

    class _ProgressWorker(PipelineWorker):
        def execute(self) -> None:
            self.emit_progress(-50)
            self.emit_progress(150)

    worker = _ProgressWorker()
    worker.progress.connect(received.append)
    with qtbot.waitSignal(worker.finished_work, timeout=2000):
        worker.start()
    assert received == [0, 100]


def test_ingest_worker_against_synthetic_folder(qtbot, tmp_path):
    # Empty _V/_T pairs are enough to clear the parity check; EXIF
    # reads will fail per-file and surface as warnings, but the
    # report still records the counts and passes overall.
    for i in range(3):
        (tmp_path / f"IMG_{i:04d}_V.JPG").write_bytes(b"")
        (tmp_path / f"IMG_{i:04d}_T.JPG").write_bytes(b"")

    worker = IngestWorker(tmp_path)
    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()
    report: IngestReport = blocker.args[0]
    assert report.visible_count == 3
    assert report.thermal_count == 3
    assert report.parity_ok is True


def test_ingest_worker_emits_log_lines(qtbot, tmp_path):
    (tmp_path / "IMG_0000_V.JPG").write_bytes(b"")
    (tmp_path / "IMG_0000_T.JPG").write_bytes(b"")

    worker = IngestWorker(tmp_path)
    received: list[str] = []
    worker.log.connect(received.append)
    with qtbot.waitSignal(worker.finished_work, timeout=5000):
        worker.start()
    assert any("Auditing flight folder" in line for line in received)
    assert any("Passed:" in line for line in received)


def test_validate_worker_calls_validate_ortho(qtbot, tmp_path, monkeypatch):
    fake_path = tmp_path / "thermal.tif"
    fake_path.write_bytes(b"")
    fake_result = ValidationResult(path=fake_path, passed=True)
    monkeypatch.setattr(
        "terranova_operator.workers.validate_worker.validate_ortho",
        lambda path: fake_result,
    )

    worker = ValidateWorker(fake_path)
    with qtbot.waitSignal(worker.finished_work, timeout=5000) as blocker:
        worker.start()
    assert blocker.args[0] is fake_result


def test_validate_worker_emits_failed_on_underlying_exception(qtbot, tmp_path, monkeypatch):
    def _boom(path):
        raise ValueError("not radiometric")

    monkeypatch.setattr(
        "terranova_operator.workers.validate_worker.validate_ortho", _boom
    )
    worker = ValidateWorker(tmp_path / "thermal.tif")
    with qtbot.waitSignal(worker.failed, timeout=5000) as blocker:
        worker.start()
    exc_type, _msg, _tb = blocker.args
    assert exc_type == "ValueError"


def test_worker_can_be_parented_to_qobject():
    parent = QObject()
    worker = _SuccessWorker(parent=parent)
    assert worker.parent() is parent
