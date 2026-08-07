from __future__ import annotations

"""Tests for RunInspectionPanel — the one-command GUI action (A1 bite 3b).

Drives the panel end-to-end with FullPipelineWorker sync-started (QTimer.singleShot
pattern) and the engine stages monkeypatched at tnv.run_pipeline module level, so the
panel's stage-checklist / status / gate handling is exercised without real ML.
"""

from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QTimer

from tnv import run_pipeline
from terranova_operator.screens.pipeline_panels.run_inspection import RunInspectionPanel
from terranova_operator.workers.full_pipeline_worker import FullPipelineWorker


@pytest.fixture(autouse=True)
def _sync_start(monkeypatch):
    monkeypatch.setattr(
        FullPipelineWorker, "start", lambda self: QTimer.singleShot(0, self.run)
    )


def _patch_stages(monkeypatch, *, unpublishable=True):
    # `on_progress` mirrors the real ``tnv.detect.run`` signature — the panel's worker
    # always supplies one (see test_run_inspection_progress.py).
    monkeypatch.setattr(run_pipeline, "detect_run",
                        lambda a, on_progress=None: {"anomalies": 2})
    monkeypatch.setattr(run_pipeline, "analyze_run", lambda a: {"unpublishable": unpublishable})
    monkeypatch.setattr(run_pipeline, "report_generate", lambda a: a / "report.pdf")


def _site(tmp_path, toml_body: str) -> None:
    (tmp_path / "sites" / "s1").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sites" / "s1" / "site.toml").write_text(toml_body, encoding="utf-8")


def test_set_site_enables_run_and_plans_stages(qtbot, tmp_path):
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert panel._run_btn.isEnabled()
    # No frames_dir configured -> no Ingest-audit stage; no deliver -> no Deliver.
    assert panel.stage_state("Detect") == "pending"
    assert panel.stage_state("Report") == "pending"


def test_run_without_deliver_completes_to_report(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch, unpublishable=True)
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")  # Deliver unchecked -> no fork

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    result = panel.result()
    assert result.completed is True
    assert result.needs_review is False  # Deliver stage never ran
    assert panel.stage_state("Report") == "done"
    assert panel.status_text() == "Complete."


def test_run_with_deliver_routes_to_review_when_unpublishable(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch, unpublishable=True)
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    panel._deliver_check.setChecked(True)  # opt into delivery

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    result = panel.result()
    assert result.needs_review is True  # unpublishable -> review, never shipped
    assert result.shipped is None
    assert "review" in panel.status_text().lower()


def test_ingest_gate_shows_readable_stop(qtbot, tmp_path, monkeypatch):
    _patch_stages(monkeypatch)
    monkeypatch.setattr(
        run_pipeline, "audit_folder",
        lambda folder: SimpleNamespace(passed=False, issues=["thermal/visible mismatch"]),
    )
    _site(tmp_path, '[customer]\nslug = "c1"\n\n[detect.rjpeg_frame]\nframes_dir = "D:/DCIM/x"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    assert panel.stage_state("Ingest audit") == "pending"  # planned because frames_dir set

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    assert panel.stage_state("Ingest audit") == "failed"
    assert "Stopped at Ingest audit" in panel._status_label.text()
    assert "mismatch" in panel._status_label.text()
    assert panel.stage_state("Detect") == "pending"  # never reached


def test_run_failure_surfaces_plain_language_not_traceback(
    qtbot, tmp_path, monkeypatch
):
    """C6: this panel's docstring promises 'no terminal, no traceback'. A stage that
    RAISES (not a gate stop) must surface a plain-language line in the log, never the
    stack trace or the raw exception message."""

    def _boom(_a, on_progress=None):
        raise ValueError("synthetic detect failure")

    monkeypatch.setattr(run_pipeline, "detect_run", _boom)
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    assert "Failed" in panel._status_label.text()
    log_text = panel._log.toPlainText()
    assert "Traceback" not in log_text
    assert "synthetic detect failure" not in log_text  # raw exception message
    assert "This step didn't finish." in log_text  # generic plain-language headline
