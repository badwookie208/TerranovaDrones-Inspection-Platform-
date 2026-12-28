from __future__ import annotations

"""The coverage warning has to reach a person.

``tnv.detect`` has written ``coverage.coverage_warning`` into
``detect_summary.json`` since 2026-08-02 and, by design, carried on. Nothing read
it. These tests pin the reader: what it says, when it stays silent, and that
"could not check" never looks like "checked and fine".
"""

import json

import numpy as np

from ml.inference.solar.thermal.detect import _sink_frame_coverage
from tnv.coverage_notice import UNREADABLE_NOTICE, coverage_notice
from tnv.detect import _summarize_coverage

from tests.test_coverage_denominator import _Box, _CFG, _box_poses, GSD


def _write(site_dir, summary) -> None:
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "detect_summary.json").write_text(
        summary if isinstance(summary, str) else json.dumps(summary), encoding="utf-8"
    )


def _coverage_for_fill(fill: float) -> dict:
    """A coverage block produced by the REAL summariser, so a renamed key in
    ``tnv.detect`` fails here instead of silencing the notice."""
    sink: list = []
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[: int(fill * 512 * 640)] = True
    for _ in range(5):
        _sink_frame_coverage(sink, mask, [_Box(10, 10)], GSD)
    return _summarize_coverage(sink, _CFG, _box_poses())


def test_no_summary_file_is_silence(tmp_path):
    assert coverage_notice(tmp_path) is None


def test_a_healthy_run_is_silence(tmp_path):
    coverage = _coverage_for_fill(0.336)
    assert "coverage_warning" not in coverage  # the premise
    _write(tmp_path, {"coverage": coverage})
    assert coverage_notice(tmp_path) is None


def test_an_under_masked_run_says_faults_may_be_missing(tmp_path):
    """The block-072 shape: fill ~0.067 against ~0.34 expected."""
    coverage = _coverage_for_fill(0.067)
    assert "coverage_warning" in coverage  # the premise
    _write(tmp_path, {"coverage": coverage})

    notice = coverage_notice(tmp_path)

    assert notice is not None and notice.startswith("Coverage warning:")
    assert "may be missing" in notice
    assert "not on a module" not in notice
    assert "6.7%" in notice
    assert f"{coverage['measured_over_expected']:.2f}x" in notice
    assert "module_w_dc" in notice


def test_an_over_masked_run_says_findings_may_be_off_module(tmp_path):
    coverage = _coverage_for_fill(0.99)
    assert "coverage_warning" in coverage and coverage["measured_over_expected"] > 2.5
    _write(tmp_path, {"coverage": coverage})

    notice = coverage_notice(tmp_path)

    assert notice is not None and "not on a module" in notice
    assert "may be missing" not in notice


def test_a_warning_without_its_numbers_is_passed_on_not_dropped(tmp_path):
    _write(tmp_path, {"coverage": {"coverage_warning": "panel fill is off"}})
    notice = coverage_notice(tmp_path)
    assert notice is not None and "panel fill is off" in notice


def test_a_summary_with_no_coverage_block_is_silence(tmp_path):
    """Orthomosaic and hand-built runs have no per-frame coverage at all."""
    _write(tmp_path, {"detection_count": 3})
    assert coverage_notice(tmp_path) is None


def test_an_unreadable_summary_is_not_silence(tmp_path):
    _write(tmp_path, "{ not json")
    assert coverage_notice(tmp_path) == UNREADABLE_NOTICE


def test_a_malformed_summary_is_not_silence(tmp_path):
    _write(tmp_path, ["a", "list"])
    assert coverage_notice(tmp_path) == UNREADABLE_NOTICE
    _write(tmp_path, {"coverage": "yes"})
    assert coverage_notice(tmp_path) == UNREADABLE_NOTICE
