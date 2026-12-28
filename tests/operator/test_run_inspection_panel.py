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


# ---------------------------------------------------------------------------
# Coverage warning — Detect writes it to detect_summary.json and carries on;
# until 2026-12-28 no screen showed it.
# ---------------------------------------------------------------------------

_WARNING_SUMMARY = {
    "coverage": {
        "panel_area_fraction_median": 0.067,
        "expected_panel_area_fraction": 0.3369,
        "measured_over_expected": 0.199,
        "coverage_warning": "panel fill 0.067 is 0.20x the 0.337 expected",
    }
}


def _detect_writing(summary):
    import json

    def _detect(site_dir, on_progress=None):
        (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
        (site_dir / "analysis" / "detect_summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )
        return {"anomalies": 2}

    return _detect


def test_a_coverage_warning_reaches_the_log_and_the_status_line(
    qtbot, tmp_path, monkeypatch
):
    _patch_stages(monkeypatch, unpublishable=True)
    monkeypatch.setattr(run_pipeline, "detect_run", _detect_writing(_WARNING_SUMMARY))
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    notice = panel.coverage_notice_text()
    assert notice is not None and "may be missing" in notice
    assert notice in panel._log.toPlainText()
    assert panel.status_text().startswith("Complete.")
    assert "Coverage notice" in panel.status_text()


def test_a_run_without_a_coverage_warning_says_nothing_about_coverage(
    qtbot, tmp_path, monkeypatch
):
    _patch_stages(monkeypatch, unpublishable=True)
    monkeypatch.setattr(
        run_pipeline, "detect_run",
        _detect_writing({"coverage": {
            "frames_measured": 40, "panel_area_fraction_median": 0.336,
            "expected_panel_area_fraction": 0.3369, "measured_over_expected": 0.997,
            "expected_basis": "nameplate / flight bounding box"}}),
    )
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    assert panel.coverage_notice_text() is None
    assert panel.status_text() == "Complete."
    assert "overage" not in panel._log.toPlainText()


def test_the_coverage_notice_does_not_follow_the_operator_to_another_site(
    qtbot, tmp_path, monkeypatch
):
    """Binding the panel to a different site clears the previous site's notice."""
    _patch_stages(monkeypatch, unpublishable=True)
    monkeypatch.setattr(run_pipeline, "detect_run", _detect_writing(_WARNING_SUMMARY))
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    (tmp_path / "sites" / "s2").mkdir(parents=True)
    (tmp_path / "sites" / "s2" / "site.toml").write_text(
        '[customer]\nslug = "c1"\n', encoding="utf-8")
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)
    assert panel.coverage_notice_text() is not None

    panel.set_site("s2", "solar")

    assert panel.coverage_notice_text() is None
    assert "overage" not in panel.status_text()


def test_the_notice_is_read_from_the_site_the_run_started_on(
    qtbot, tmp_path, monkeypatch
):
    """A rebind while Detect is running must not read the other site's summary."""
    _patch_stages(monkeypatch, unpublishable=True)
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")
    write = _detect_writing(_WARNING_SUMMARY)

    def _detect(site_dir, on_progress=None):
        panel._short_id = "somewhere-else"   # what a mid-run rebind does
        return write(site_dir)

    monkeypatch.setattr(run_pipeline, "detect_run", _detect)
    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    assert panel.coverage_notice_text() is not None


def test_a_delivered_run_does_not_say_read_before_delivering(qtbot, tmp_path):
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel._coverage_notice = "Coverage warning: x"

    panel._on_finished(SimpleNamespace(shipped=object(), needs_review=False))

    text = panel.status_text()
    assert text.startswith("Complete — delivered to the customer.")
    assert "DELIVERED" in text and "before" not in text


def test_a_run_routed_to_review_keeps_both_messages(qtbot, tmp_path):
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel._coverage_notice = "Coverage warning: x"

    panel._on_finished(SimpleNamespace(shipped=None, needs_review=True))

    text = panel.status_text()
    assert "routed to review" in text and "Coverage notice" in text


def test_a_gate_stop_after_detect_still_mentions_the_notice(qtbot, tmp_path):
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel._stage_states = {"Deliver": "running"}
    panel._coverage_notice = "Coverage warning: x"

    panel._on_gate_stopped("Deliver", "no customer record")

    text = panel.status_text()
    assert text.startswith("Stopped at Deliver: no customer record")
    assert "Coverage notice" in text
