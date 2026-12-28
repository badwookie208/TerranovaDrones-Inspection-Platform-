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
    assert coverage["measured_over_expected"] is not None  # ...and it WAS checked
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


# --- "no warning" because the check never ran is not "fine" ------------------


def _unchecked_coverage(cfg) -> dict:
    """The real summariser on an under-masked flight it cannot check."""
    sink: list = []
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[: int(0.067 * 512 * 640)] = True
    for _ in range(5):
        _sink_frame_coverage(sink, mask, [_Box(10, 10)], GSD)
    return _summarize_coverage(sink, cfg, _box_poses())


def test_an_under_masked_run_on_a_site_with_no_capacity_is_not_silence(tmp_path):
    """The block-072 fill on a site.toml with no capacity_mw: Detect cannot derive
    an expected fill, writes no warning, and the reader must still speak."""
    coverage = _unchecked_coverage({"loss_model": {"module_w_dc": 400}})
    assert "coverage_warning" not in coverage  # the premise
    _write(tmp_path, {"coverage": coverage})

    notice = coverage_notice(tmp_path)

    assert notice is not None and notice.startswith("Coverage was not checked")
    assert "capacity_mw" in notice


def test_too_few_poses_is_reported_with_its_reason(tmp_path):
    sink: list = []
    _sink_frame_coverage(sink, np.ones((8, 8), dtype=bool), [_Box(4, 4)], GSD)
    coverage = _summarize_coverage(sink, _CFG, _box_poses()[:2])
    _write(tmp_path, {"coverage": coverage})

    notice = coverage_notice(tmp_path)

    assert notice is not None and "too few poses" in notice


def test_a_flight_where_no_frame_was_measured_is_a_warning(tmp_path):
    coverage = _summarize_coverage([], _CFG, _box_poses(), frames_flown=432)
    assert coverage["frames_measured"] == 0  # the premise
    _write(tmp_path, {"coverage": coverage})

    notice = coverage_notice(tmp_path)

    assert notice is not None and "none of the 432 frames" in notice


def test_the_orthomosaic_path_is_silence(tmp_path):
    """No frames and no flight count: there is no per-frame coverage to check."""
    coverage = _summarize_coverage([], _CFG, [])
    _write(tmp_path, {"coverage": coverage})
    assert coverage_notice(tmp_path) is None


# --- frames dropped before detection -----------------------------------------
# Block 087 sortie 3 lost 201 of 432 frames to a per-frame quality flag. The
# run-level gate is 50 %, so the run carried on, and the fill figure is computed
# over the kept frames only -- it cannot show the loss.


def _healthy_with_drops(flown: int, kept: int) -> dict:
    sink: list = []
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[: int(0.336 * 512 * 640)] = True
    for _ in range(kept):
        _sink_frame_coverage(sink, mask, [_Box(10, 10)], GSD)
    coverage = _summarize_coverage(sink, _CFG, _box_poses(), frames_flown=flown)
    assert "coverage_warning" not in coverage  # fill is fine; only frames are lost
    return coverage


def test_a_run_that_lost_nearly_half_its_frames_says_so(tmp_path):
    _write(tmp_path, {
        "coverage": _healthy_with_drops(432, 231),
        "quality_flag_frame_counts": {
            "scene_temps_implausible": 201, "rtk_absent_acknowledged": 432},
    })

    notice = coverage_notice(tmp_path)

    assert notice is not None
    assert "201 of the 432 frames flown (47%)" in notice
    assert "201 for scene temperatures" in notice
    assert "may be missing" in notice  # kept neighbours can overlap: not "are"
    assert "432 for" not in notice  # a non-blocking flag is not a reason


def test_ordinary_frame_loss_is_silence(tmp_path):
    """The worst complete-looking run on record lost 19.1 %."""
    _write(tmp_path, {"coverage": _healthy_with_drops(1000, 807)})
    assert coverage_notice(tmp_path) is None


def test_the_dropped_frames_line_is_added_to_the_fill_warning_not_instead(tmp_path):
    sink: list = []
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[: int(0.067 * 512 * 640)] = True
    for _ in range(5):
        _sink_frame_coverage(sink, mask, [_Box(10, 10)], GSD)
    coverage = _summarize_coverage(sink, _CFG, _box_poses(), frames_flown=10)
    assert "coverage_warning" in coverage
    _write(tmp_path, {"coverage": coverage})

    lines = coverage_notice(tmp_path).split("\n")

    assert len(lines) == 2
    assert "5 of the 10 frames flown" in lines[0]
    assert "may be missing" in lines[1]


def test_an_older_summary_without_frames_flown_uses_the_extraction_count(tmp_path):
    """Sortie 3's own summary predates ``frames_flown``."""
    coverage = _healthy_with_drops(432, 231)
    for key in ("frames_flown", "frames_not_measured", "frames_not_measured_fraction"):
        coverage.pop(key, None)
    _write(tmp_path, {"coverage": coverage, "total_extractions": 432})

    assert "201 of the 432 frames flown" in coverage_notice(tmp_path)


def test_no_flight_count_at_all_is_not_guessed(tmp_path):
    coverage = _healthy_with_drops(432, 231)
    for key in ("frames_flown", "frames_not_measured", "frames_not_measured_fraction"):
        coverage.pop(key, None)
    _write(tmp_path, {"coverage": coverage})
    assert coverage_notice(tmp_path) is None


def test_every_blocking_flag_has_plain_words():
    from thermography.extract.solar.quality import BLOCKING_FLAGS
    from tnv.coverage_notice import BLOCKING_FLAG_WORDS

    assert set(BLOCKING_FLAG_WORDS) == set(BLOCKING_FLAGS)


def test_the_notice_starts_just_above_a_quarter_of_the_frames(tmp_path):
    _write(tmp_path, {"coverage": _healthy_with_drops(100, 75)})
    assert coverage_notice(tmp_path) is None
    _write(tmp_path, {"coverage": _healthy_with_drops(100, 74)})
    assert "26 of the 100 frames flown" in coverage_notice(tmp_path)


def test_a_real_orthomosaic_run_is_silence(tmp_path):
    """Detect passes frames_flown=1 for an ortho with an empty sink; without
    site.toml saying so, that reads as "none of the 1 frames were measured"."""
    coverage = _summarize_coverage([], _CFG, [], frames_flown=1)
    _write(tmp_path, {"coverage": coverage})
    assert "none of the 1 frames" in coverage_notice(tmp_path)  # doubt keeps the warning

    (tmp_path / "site.toml").write_text(
        '[detect]\nsource_type = "validated_ortho"\n', encoding="utf-8")
    assert coverage_notice(tmp_path) is None


def test_a_frame_run_that_measured_nothing_still_warns(tmp_path):
    (tmp_path / "site.toml").write_text(
        '[detect]\nsource_type = "rjpeg_frame"\n', encoding="utf-8")
    _write(tmp_path, {"coverage": _summarize_coverage([], _CFG, [], frames_flown=432)})
    assert "none of the 432 frames" in coverage_notice(tmp_path)
