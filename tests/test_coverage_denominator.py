from __future__ import annotations

"""
The coverage denominator (2026-08-02).

``detect_summary.json`` reported how many modules were EXAMINED with nothing to divide
it by, so every count the platform produced was of unknown completeness. The block-072
A/B made the cost concrete: the shipped segmenter examined **20.5 modules per frame
against a true ~110** -- an ~81% silent miss that appeared in no output field and was
invisible until two checkpoints were run side by side.

These tests pin the three things that make the number honest rather than merely present:

1. It is measured on ONE geometry basis. The first cut divided ``modules_examined`` by
   an area-derived module count; the subdivision insets its boxes relative to a nominal
   2.28 x 1.13 m module, so on real frames that "yield" came out at **2.65** -- above 1,
   i.e. nonsense. A denominator that reads as coverage but is not is worse than none.
2. The summary SAYS what it cannot see: panels the mask never found (that is segmenter
   recall, which needs ground truth), and distinct modules (unresolvable without RTK).
3. It is a DIAGNOSTIC and must never sink a detect run.
"""

import numpy as np

from ml.inference.solar.thermal.detect import _sink_frame_coverage
from tnv.detect import _summarize_coverage

GSD = 0.033


class _Box:
    """Stand-in for a ModuleCrop -- only w/h are read."""

    def __init__(self, w, h):
        self.w, self.h = w, h


def test_cropped_fraction_is_measured_on_one_geometry_basis():
    """Crop-box area over masked area, both from the same frame, so it cannot exceed 1."""
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[:4000] = True
    sink: list = []
    _sink_frame_coverage(sink, mask, [_Box(40, 25), _Box(40, 25)], GSD)   # 2000 px
    out = _summarize_coverage(sink)
    assert out["cropped_area_fraction"] == 0.5
    assert out["cropped_area_fraction"] <= 1.0


def test_masked_panel_that_never_became_a_crop_is_visible():
    """The failure this exists to surface: the mask found it, nothing cropped it."""
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[:8000] = True
    sink: list = []
    _sink_frame_coverage(sink, mask, [_Box(40, 25)], GSD)     # 1000 of 8000 px
    out = _summarize_coverage(sink)
    assert out["cropped_area_fraction"] == 0.125, "an 87.5% loss must be visible"


def test_panel_area_fraction_is_the_block072_tell():
    """The single-run number that would have caught the ~81% miss: 0.076 vs 0.339."""
    sparse = np.zeros((512, 640), dtype=bool)
    sparse.reshape(-1)[: int(0.076 * 512 * 640)] = True
    sink: list = []
    _sink_frame_coverage(sink, sparse, [_Box(10, 10)], GSD)
    assert abs(_summarize_coverage(sink)["panel_area_fraction_median"] - 0.076) < 0.001


def test_empty_mask_frame_does_not_divide_by_zero():
    sink: list = []
    _sink_frame_coverage(sink, np.zeros((512, 640), dtype=bool), [], GSD)
    out = _summarize_coverage(sink)
    assert out["cropped_area_fraction"] is None
    assert out["frames_with_modules"] == 0


def test_no_frames_measured_is_stated_not_faked():
    out = _summarize_coverage([])
    assert out["frames_measured"] == 0
    assert "cropped_area_fraction" not in out, "absent data must not read as a ratio"


def test_summary_states_what_it_does_NOT_measure():
    """The caveats are load-bearing, not decoration.

    Without them this number reads as site coverage, which it is not: it cannot see
    panels the mask never found, and its counts are module-FRAME observations rather
    than distinct modules.
    """
    sink: list = []
    _sink_frame_coverage(sink, np.ones((512, 640), dtype=bool), [_Box(40, 25)], GSD)
    out = _summarize_coverage(sink)
    assert "mask->crop" in out["measures"]
    assert "recall" in out["does_not_measure"]
    assert "RTK" in out["not_distinct_modules"]


def test_coverage_is_a_diagnostic_and_never_sinks_a_run():
    """A bad mask must cost the frame's coverage record, not the frame's detections."""
    sink: list = []
    _sink_frame_coverage(sink, object(), [_Box(4, 4)], GSD)   # not array-like
    assert sink == []
    _sink_frame_coverage(None, np.ones((8, 8), dtype=bool), [_Box(4, 4)], GSD)  # no sink


# --- expected panel fill: an ABSOLUTE reference --------------------------------
# A flight-RELATIVE test cannot do this job. Measured on block 072, "frame far below
# the flight median" fires 8/50 under the BROKEN segmenter and 8/50 under the good
# one -- the under-masking is uniform, so the median moves with it and nothing
# deviates. The reference has to come from outside the run.


class _Pose:
    """Field names MUST match SolarCapturePose (lat_deg / lon_deg).

    An earlier version of both this double and the code under test used
    `.latitude` / `.longitude`. The unit tests passed -- because the double agreed
    with the bug -- and the real run silently reported "too few poses to bound the
    flight", which reads as a correct decline. Only the end-to-end run exposed it.
    """

    def __init__(self, lat, lon):
        self.lat_deg, self.lon_deg = lat, lon


_CFG = {"site": {"capacity_mw": 3.11}, "loss_model": {"module_w_dc": 400}}


def _box_poses(width_m=369.0, height_m=158.0, n=40):
    """Poses tracing a bounding box of a known ground size."""
    m = 111_320.0
    return [_Pose(32.11 + (height_m * (i % 2)) / m,
                  -102.55 + (width_m * (i // 2) / max(n // 2 - 1, 1)) / (m * 0.847))
            for i in range(n)]


def test_expected_fill_comes_from_nameplate_and_needs_no_new_config():
    """capacity_mw and module_w_dc already live in site.toml."""
    from tnv.detect import _expected_panel_fill

    exp, basis = _expected_panel_fill(_CFG, _box_poses())
    assert exp is not None and 0.2 < exp < 0.6, exp
    assert "nameplate" in basis


def test_expected_fill_declines_rather_than_guessing():
    """No capacity, no reference — it must not invent one."""
    from tnv.detect import _expected_panel_fill

    assert _expected_panel_fill({}, _box_poses())[0] is None
    assert _expected_panel_fill(_CFG, [])[0] is None
    assert _expected_panel_fill(_CFG, _box_poses()[:2])[0] is None


def test_a_uniformly_under_masking_run_is_warned_about():
    """The block-072 failure: fill ~0.067 against ~0.34 expected, uniform so a
    flight-relative rule is blind to it."""
    sink: list = []
    broken = np.zeros((512, 640), dtype=bool)
    broken.reshape(-1)[: int(0.067 * 512 * 640)] = True
    for _ in range(5):
        _sink_frame_coverage(sink, broken, [_Box(10, 10)], GSD)
    out = _summarize_coverage(sink, _CFG, _box_poses())
    assert out["measured_over_expected"] < 0.4
    assert "coverage_warning" in out


def test_a_healthy_run_is_not_warned_about():
    """Good runs measured 0.275-0.353 across three real segments; none may warn."""
    for fill in (0.275, 0.336, 0.353):
        sink: list = []
        good = np.zeros((512, 640), dtype=bool)
        good.reshape(-1)[: int(fill * 512 * 640)] = True
        for _ in range(5):
            _sink_frame_coverage(sink, good, [_Box(10, 10)], GSD)
        out = _summarize_coverage(sink, _CFG, _box_poses())
        assert "coverage_warning" not in out, f"false alarm at real fill {fill}"


def test_expected_fill_is_absent_not_faked_when_undecidable():
    """Coverage still reports; it simply carries no reference."""
    sink: list = []
    _sink_frame_coverage(sink, np.ones((512, 640), dtype=bool), [_Box(40, 25)], GSD)
    out = _summarize_coverage(sink, None, None)
    assert "expected_panel_area_fraction" not in out
    assert "coverage_warning" not in out
    assert out["panel_area_fraction_median"] == 1.0


# --------------------------------------------------------------------------
# The FLIGHT denominator (2026-08-12) -- frames that never reached this block
# --------------------------------------------------------------------------

def _sink_n(n, fill=0.3):
    sink: list = []
    mask = np.zeros((512, 640), dtype=bool)
    mask.reshape(-1)[: int(fill * 512 * 640)] = True
    for _ in range(n):
        _sink_frame_coverage(sink, mask, [_Box(10, 10)], GSD)
    return sink


def test_frames_that_never_reached_coverage_are_counted():
    """🔴 Block 087 seg 3: 231 measured of 432 flown, because a BLOCKING quality flag
    makes detect return [] for that frame and it contributes no coverage row.

    `frames_measured: 231` alone is indistinguishable from a complete measurement of a
    231-frame flight."""
    out = _summarize_coverage(_sink_n(231), frames_flown=432)

    assert out["frames_measured"] == 231
    assert out["frames_flown"] == 432
    assert out["frames_not_measured"] == 201
    assert out["frames_not_measured_fraction"] == 0.4653


def test_a_complete_run_says_so_rather_than_staying_silent():
    """The healthy case must be positively stated, or 'no gap reported' and 'gap not
    measured' look identical."""
    out = _summarize_coverage(_sink_n(100), frames_flown=100)

    assert out["frames_not_measured"] == 0
    assert out["frames_not_measured_fraction"] == 0.0


def test_zero_measured_out_of_a_real_flight_is_not_blamed_on_the_ortho_path():
    """🔴 The branch where a missing denominator does the most damage: every frame
    blocked reads as 'ortho path, or no segmenter' -- a benign explanation for a run
    that analysed nothing."""
    out = _summarize_coverage([], frames_flown=432)

    assert out["frames_measured"] == 0
    assert out["frames_flown"] == 432
    assert out["frames_not_measured"] == 432
    assert "432 frames flown" in out["note"]


def test_the_denominator_is_absent_not_invented_when_unknown():
    """Callers that cannot supply it (the existing tests, the ortho path) must not get
    a fabricated one -- None, never a copy of frames_measured, which would assert a
    completeness nobody measured."""
    out = _summarize_coverage(_sink_n(5))

    assert out["frames_flown"] is None
    assert out["frames_not_measured"] is None
    assert out["frames_not_measured_fraction"] is None
