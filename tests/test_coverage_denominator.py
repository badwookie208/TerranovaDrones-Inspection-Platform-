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
