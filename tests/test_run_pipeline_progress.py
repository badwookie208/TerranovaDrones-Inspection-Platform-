"""The pipeline engine forwards frame-level progress from Detect — and only then.

Detect is ~95% of a run's wall clock, so ``on_stage`` (which fires at stage EDGES) is
not enough on its own: it leaves the operator watching one "running" row for an hour.
``on_progress`` reports from inside the stage.

The second test here is the compatibility half. Every existing caller and every test
double passes a one-argument callable for a stage, so the engine must not start handing
detect a keyword it never asked for.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv import run_pipeline


@pytest.fixture
def stages(monkeypatch):
    """Stand in for the three stages; record what Detect was called with."""
    calls: dict[str, object] = {}

    def _detect(site_dir, **kwargs):
        calls["detect_kwargs"] = kwargs
        cb = kwargs.get("on_progress")
        if cb is not None:
            for i in range(1, 4):
                cb(i, 3)
        return {"anomalies": 0}

    monkeypatch.setattr(run_pipeline, "detect_run", _detect)
    monkeypatch.setattr(run_pipeline, "analyze_run", lambda a: {"unpublishable": True})
    monkeypatch.setattr(run_pipeline, "report_generate", lambda a: a / "report.pdf")
    return calls


def test_detect_progress_reaches_the_caller_tagged_with_its_stage(
        stages, tmp_path: Path):
    seen: list[tuple[str, int, int]] = []

    run_pipeline.run_inspection(tmp_path, on_progress=lambda s, d, t: seen.append((s, d, t)))

    assert seen == [("Detect", 1, 3), ("Detect", 2, 3), ("Detect", 3, 3)], (
        "progress must arrive stage-tagged, so a panel can attribute it to a row"
    )


def test_detect_is_called_exactly_as_before_when_nobody_wants_progress(
        stages, tmp_path: Path):
    """🔴 The kwarg must not leak into the default path.

    Stages are routinely stood in for by one-argument callables — passing
    ``on_progress=None`` to those is a TypeError that would take down every run that
    did not ask for a progress bar.
    """
    run_pipeline.run_inspection(tmp_path)

    assert stages["detect_kwargs"] == {}
