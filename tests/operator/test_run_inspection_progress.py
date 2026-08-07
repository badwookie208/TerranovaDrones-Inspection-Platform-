from __future__ import annotations

"""The operator panel shows frame-level progress on the running stage row.

The GUI half of the progress work. Detect runs for ~an hour on a block-072-sized
flight, and until now the panel showed ``[…] Detect`` for that whole hour — an
operator on a field laptop could not tell a slow run from a hung one.

The panel reuses the same estimator as the CLI bar (``tnv.progress.RollingETA``), so
the two surfaces cannot drift apart in what they claim.
"""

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


def _site(tmp_path, toml_body: str) -> None:
    (tmp_path / "sites" / "s1").mkdir(parents=True, exist_ok=True)
    (tmp_path / "sites" / "s1" / "site.toml").write_text(toml_body, encoding="utf-8")


def _row_text(panel, name: str) -> str:
    for row in range(panel._stages_list.count()):
        item = panel._stages_list.item(row)
        if item is not None and name in item.text():
            return item.text()
    raise AssertionError(f"no stage row for {name}")


def _patch_stages(monkeypatch, *, n_frames=30):
    def _detect(site_dir, **kwargs):
        cb = kwargs.get("on_progress")
        if cb is not None:
            for i in range(1, n_frames + 1):
                cb(i, n_frames)
        return {"anomalies": 0}

    monkeypatch.setattr(run_pipeline, "detect_run", _detect)
    monkeypatch.setattr(run_pipeline, "analyze_run", lambda a: {"unpublishable": True})
    monkeypatch.setattr(run_pipeline, "report_generate", lambda a: a / "report.pdf")


def test_the_detect_row_carries_a_count_while_it_runs(qtbot, tmp_path, monkeypatch):
    """🔴 THE POINT: the row has to say something during the hour it is working."""
    _patch_stages(monkeypatch)
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    seen: list[str] = []
    # Capture the row mid-stage: by the time the run finishes, Detect is done and the
    # tail is (correctly) gone, so asserting at the end would prove nothing.
    panel._stages_list.itemChanged.connect(
        lambda item: seen.append(item.text()))
    original = panel._on_stage_progress

    def _spy(name, done, total):
        original(name, done, total)
        seen.append(_row_text(panel, name))

    panel._on_stage_progress = _spy
    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    detect_rows = [t for t in seen if "Detect" in t and "/" in t]
    assert detect_rows, f"the Detect row never showed a frame count; saw {seen}"
    assert "30/30" in detect_rows[-1]
    assert "left" in detect_rows[-1] or "estimating" in detect_rows[-1], (
        "a count with no time estimate does not answer 'how long?'"
    )


def test_a_finished_stage_does_not_keep_a_progress_tail(qtbot, tmp_path, monkeypatch):
    """A row frozen at '1455/1455' reads as still-running. Done means done."""
    _patch_stages(monkeypatch)
    _site(tmp_path, '[customer]\nslug = "c1"\n')
    panel = RunInspectionPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.set_site("s1", "solar")

    panel.start_inspection()
    qtbot.waitUntil(lambda: not panel._busy, timeout=5000)

    assert panel.stage_state("Detect") == "done"
    assert "/" not in _row_text(panel, "Detect")
