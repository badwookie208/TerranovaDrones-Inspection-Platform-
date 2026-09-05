from __future__ import annotations

"""Tests for the crop-registration pitch measurement (PR-1).

The measurement's job is to be TRUSTWORTHY, not to produce a number, so most of
these pin the ways it must refuse to answer. A tool that reports a period from a
flat signal would have manufactured exactly the confident-but-wrong figure this
whole arc exists to remove.
"""

import math

import numpy as np
import pytest

from ml.eval.solar.thermal.crop_registration import (
    MIN_PROMINENCE,
    directional_profile,
    map_vector,
    measure_frame,
    period_along,
    period_from_profile,
    row_vectors,
    summarize,
)


def _stripes(period: float, angle_deg: float, size: int = 640) -> np.ndarray:
    """Square wave repeating along *angle_deg* with the given period."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    a = math.radians(angle_deg)
    t = x * math.cos(a) + y * math.sin(a)
    return ((np.sin(2 * math.pi * t / period) > 0) * 1.0).astype(np.float32)


class _Crop:
    def __init__(self, cx, cy, row_index, index_in_row):
        self.cx, self.cy = cx, cy
        self.row_index, self.index_in_row = row_index, index_in_row


# --------------------------------------------------------------------------
# The estimator recovers a KNOWN period — otherwise nothing below means anything
# --------------------------------------------------------------------------

@pytest.mark.parametrize("period", [37.0, 90.0])
@pytest.mark.parametrize("angle", [0.0, 20.0, 90.0, -35.0])
def test_a_known_period_is_recovered_at_any_angle(period, angle):
    got = period_along(_stripes(period, angle), (period * math.cos(math.radians(angle)),
                                                 period * math.sin(math.radians(angle))))
    assert got is not None
    assert got == pytest.approx(period, rel=0.03)


def test_the_rotation_sign_is_the_one_that_recovers_the_truth():
    """Pins the sign in `directional_profile`. The opposite sign still returns a
    number — 37.6 against a truth of 37.0 — so this cannot be checked by asking
    whether an answer came back."""
    period, angle = 37.0, 20.0
    img = _stripes(period, angle)
    right = period_from_profile(directional_profile(img, angle), period * 0.55, period * 1.45)
    wrong = period_from_profile(directional_profile(img, -angle), period * 0.55, period * 1.45)
    assert right == pytest.approx(period, rel=0.01)
    assert abs(wrong - period) > abs(right - period)


# --------------------------------------------------------------------------
# It must REFUSE rather than guess
# --------------------------------------------------------------------------

def test_a_flat_profile_yields_no_period():
    """🔴 The failure path must not produce a number. An argmax over a flat
    autocorrelation is always *some* lag, and reporting it would be a confident
    reading of noise.

    (A constant profile is caught earlier, by the all-zero check; the prominence
    floor is what catches the structured-but-aperiodic cases below.)"""
    assert period_from_profile(np.full(2000, 5.0), 20, 80) is None


def test_a_smooth_aperiodic_profile_yields_no_period():
    """🔴 The case the prominence floor exists for: a profile with plenty of
    variation and no period. A bare argmax returns a lag here every time."""
    t = np.arange(4000, dtype=float)
    ramp = t / 400.0 + 3.0 * np.sin(2 * math.pi * t / 1900.0)   # trend, no short period
    assert period_from_profile(ramp, 20, 80) is None


def test_pure_noise_yields_no_period():
    rng = np.random.default_rng(0)
    assert period_from_profile(rng.normal(size=4000), 20, 80) is None


def test_a_profile_too_short_for_two_periods_yields_no_period():
    assert period_from_profile(np.sin(np.arange(60) / 5.0), 20, 50) is None


def test_an_empty_search_window_yields_no_period():
    assert period_from_profile(np.sin(np.arange(4000) / 5.0), 80, 20) is None


def test_a_peak_just_under_the_prominence_floor_is_refused():
    """Pins MIN_PROMINENCE as load-bearing, not decoration."""
    n = 4000
    t = np.arange(n)
    weak = 0.5 * MIN_PROMINENCE * np.sin(2 * math.pi * t / 40.0)
    rng = np.random.default_rng(1)
    assert period_from_profile(weak + rng.normal(scale=1.0, size=n), 25, 60) is None


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------

def test_row_vectors_reads_across_from_row_centroids():
    """The lone crop in row 2 is a segmenter speck, not a row. Including it would
    drag the row centroid sideways and invent a third across-row vector, so rows
    with a single module are excluded — the fixture has one so that exclusion is
    actually exercised."""
    crops = [_Crop(10 + 30 * i, 100, 0, i) for i in range(4)] + \
            [_Crop(10 + 30 * i, 260, 1, i) for i in range(4)] + \
            [_Crop(900, 300, 2, 0)]
    along, across = row_vectors(crops)
    assert along == pytest.approx((30.0, 0.0))
    assert across == pytest.approx((0.0, 160.0))


def test_row_vectors_ignores_non_adjacent_modules():
    """A gap in index_in_row is a MISSING module, not a wider pitch. Enough gaps
    here that counting them would move the median, not just widen the spread."""
    crops = [_Crop(0, 0, 0, 0), _Crop(30, 0, 0, 1),
             _Crop(150, 0, 0, 5), _Crop(270, 0, 0, 9),
             _Crop(0, 160, 1, 0), _Crop(30, 160, 1, 1)]
    along, _ = row_vectors(crops)
    assert along == pytest.approx((30.0, 0.0)), (
        "spanning a gap reads 120 px as one module pitch, which would inflate "
        "the mapped vector and make a correct mapping look wrong"
    )


def test_row_vectors_returns_none_when_there_is_only_one_row():
    along, across = row_vectors([_Crop(30 * i, 0, 0, i) for i in range(4)])
    assert across is None


def test_map_vector_tracks_the_production_mapping():
    """Taken as a difference of two MAPPED points, so it follows
    _map_thermal_pt_to_visible rather than re-deriving a scale that could drift
    away from it.

    ⚠️ This assertion used to RE-DERIVE the scale from the FOV constants
    — the exact thing the docstring says it exists not to do — so it pinned the
    helper to one implementation of the mapping rather than to the mapping. It
    failed when the mapping was corrected, which is a test that had drifted
    into asserting the formula instead of the contract.
    """
    from ml.inference.solar.thermal.crop_thumbnails import (
        _map_thermal_pt_to_visible)

    origin, thw, vhw = (320.0, 256.0), (512, 640), (3000, 4000)
    v = map_vector((0.0, 100.0), origin, thw, vhw)
    a = _map_thermal_pt_to_visible(origin[0], origin[1], thw, vhw)
    b = _map_thermal_pt_to_visible(origin[0] + 0.0, origin[1] + 100.0, thw, vhw)
    assert v[0] == pytest.approx(b[0] - a[0], abs=1e-6)
    assert v[1] == pytest.approx(b[1] - a[1], rel=1e-9)


def test_the_thermal_to_visible_mapping_is_ISOTROPIC():
    """🔴 It was 4.11% anisotropic — x 4.0776 against y 3.9168 — and it
    cannot be.

    Both cameras look down the same optical axis with square pixels, so the
    thermal→visible pixel ratio is ONE number. A 4% aspect distortion between
    the axes is not a property of the optics; it is two hand-derived FOV pairs
    being mutually inconsistent. Nothing measured it, and it shipped.

    The measured ratio is 3.932 (module-seam period, n=40 frames, reproduced
    2026-09-04) and 3.948 ± 0.029 (panel-mask registration, n=30). The old y
    scale sat inside that; the old x scale sat outside it.
    """
    from ml.inference.solar.thermal.crop_thumbnails import (
        _map_thermal_pt_to_visible)

    thw, vhw = (512, 640), (3000, 4000)
    cx, cy = _map_thermal_pt_to_visible(320.0, 256.0, thw, vhw)
    assert (cx, cy) == pytest.approx((2000.0, 1500.0)), "centre must map to centre"

    sx = _map_thermal_pt_to_visible(420.0, 256.0, thw, vhw)[0] - cx
    sy = _map_thermal_pt_to_visible(320.0, 356.0, thw, vhw)[1] - cy
    assert sx == pytest.approx(sy, rel=1e-9), (
        f"anisotropic mapping: x {sx / 100:.4f} vs y {sy / 100:.4f} per thermal px")
    # ⚠️ Reads the CONSTANT, not a literal copy of it. A duplicated
    # 3.94 here silently became stale when the ratio moved to 3.956, and a
    # test that pins a stale copy of a production value with enough slack to
    # keep passing is worse than no test: it reads as a guard on the number.
    # The band below is a SANITY range -- it catches an absurd value (the
    # rejected EXIF 3.657, or the old anisotropic 4.078) without pretending to
    # adjudicate between the four determinations, which the sweep could not do
    # either (3.956 vs 3.94, p = 0.186).
    from ml.inference.solar.thermal.crop_thumbnails import (
        _THERMAL_TO_VISIBLE_RATIO)

    assert sx / 100.0 == pytest.approx(_THERMAL_TO_VISIBLE_RATIO, rel=1e-9)
    assert 3.90 < _THERMAL_TO_VISIBLE_RATIO < 4.00, (
        "the ratio left the range every measurement of it agrees on")


def test_the_mapping_rescales_with_the_visible_frame_size():
    """The ratio was measured at thermal 640×512 → visible 4000×3000. A
    different visible resolution must rescale it, not silently inherit a
    constant that belonged to another sensor mode."""
    from ml.inference.solar.thermal.crop_thumbnails import (
        _map_thermal_pt_to_visible)

    thw = (512, 640)
    a = _map_thermal_pt_to_visible(420.0, 256.0, thw, (3000, 4000))[0] - 2000.0
    b = _map_thermal_pt_to_visible(420.0, 256.0, thw, (6048, 8064))[0] - 4032.0
    assert b == pytest.approx(a * (8064 / 4000), rel=1e-9)


# --------------------------------------------------------------------------
# End to end, on a synthetic pair with a KNOWN mapping error
# --------------------------------------------------------------------------

def _frame_pair(true_k: float):
    """Thermal mask with rows every 160 px, and a visible frame whose real row
    period is *true_k* times what the production mapping predicts."""
    crops = [_Crop(100 + 40 * i, 100 + 160 * r, r, i)
             for r in range(3) for i in range(6)]
    mask = np.zeros((512, 640), np.float32)
    for r in range(3):
        mask[100 + 160 * r - 30: 100 + 160 * r + 30, :] = 1.0
    mapped = map_vector((0.0, 160.0), (320.0, 256.0), (512, 640), (3000, 4000))
    vis_period = math.hypot(*mapped) * true_k
    vis = _stripes(vis_period, 90.0, size=3000)[:3000, :]
    vis = np.repeat(vis, 1, axis=0)[:3000, :]
    vis = np.tile(vis, (1, 2))[:3000, :4000] * 255.0
    return mask, vis.astype(np.float32), crops


@pytest.mark.parametrize("true_k", [1.0, 1.25])
def test_a_known_mapping_error_is_recovered_end_to_end(true_k):
    mask, vis, crops = _frame_pair(true_k)
    m = measure_frame(mask, vis, crops)
    assert m.across_row is not None and m.across_row.k is not None
    assert m.across_row.k == pytest.approx(true_k, rel=0.06)


def test_the_control_reads_one_on_the_thermal_mask():
    """The control is what licenses the number. On the synthetic mask the
    geometric answer is 160 px by construction, so autocorrelation must agree."""
    mask, vis, crops = _frame_pair(1.0)
    m = measure_frame(mask, vis, crops)
    assert m.control_across is not None
    assert m.control_across == pytest.approx(1.0, rel=0.05)


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def test_summarize_reports_n_beside_every_figure():
    """A median of two is not a measurement; the reader must be able to see it."""
    mask, vis, crops = _frame_pair(1.25)
    s = summarize([measure_frame(mask, vis, crops)])
    for key in ("across_row_k", "across_row_control", "along_row_k", "along_row_control"):
        assert f"{key}".replace("_k", "_n").replace("_control", "_control_n") in s
    assert s["across_row_n"] == 1
    assert s["across_row_k"] == pytest.approx(1.25, rel=0.06)


def test_summarize_reports_none_not_zero_when_nothing_was_measured():
    """🔴 An empty measurement must not summarise as 0.0 — that reads as a
    catastrophic mapping error rather than as no data."""
    s = summarize([])
    assert s["across_row_k"] is None and s["across_row_n"] == 0
    assert s["along_row_k"] is None and s["along_row_n"] == 0


def test_summarize_carries_the_along_row_warning():
    """Along-row pitch is a modelled subdivision of an observed row, so it has no
    thermal control. The summary must say so wherever it is read."""
    s = summarize([])
    assert s["along_row_is_uncontrolled"] is True
    assert "offset" in s["measures"]


# ==========================================================================
# PR-2: the offset
# ==========================================================================

from ml.eval.solar.thermal.crop_registration import (   # noqa: E402
    MAX_OFFSET_PITCH_FRACTION,
    MIN_MATCH_RATIO,
    OffsetMeasurement,
    match_with_guard,
    measure_frame_offset,
    summarize_offsets,
    thermal_in_visible_grid,
)


def _periodic_only(size=(760, 1000), pitch=90):
    """Rows and nothing else — the mid-array case, genuinely ambiguous."""
    h, w = size
    img = np.full((h, w), 200.0, np.float32)
    for y in range(0, h, pitch):
        img[y:y + pitch // 2, :] = 60.0
    return img


def _scene(size=(760, 1000), pitch=90):
    """The same array plus what an edge-of-array frame actually holds: bare
    ground over a third of the frame with real texture, and a vehicle parked on
    it. Proportions follow the 2026-08-12 hover frames, where the truck spans
    roughly a sixth of the frame width — small enough that the guard still has
    work to do, large enough that the answer is genuinely determined."""
    h, w = size
    img = _periodic_only(size, pitch)
    rng = np.random.default_rng(7)
    # Bare ground is strongly mottled in thermal — the inter-row gaps are not
    # identical to one another, which is most of what breaks the row-to-row
    # ambiguity on real frames.
    # Amplitude 45 is not a tuning knob: it is the level at which this synthetic
    # reproduces the peak/runner-up ratios MEASURED on the real 2026-08-12 hover
    # frames (1.6-1.85). At 18 the ratio lands on 1.448, right against the 1.45
    # guard, which would make the test flaky rather than meaningful.
    ground = img > 150.0
    img[ground] += rng.normal(0, 45, int(ground.sum()))
    edge = int(w * 0.62)
    img[:, edge:] = 210.0 + rng.normal(0, 45, (h, w - edge))
    img[260:430, int(w * 0.70):int(w * 0.86)] = 25.0     # the vehicle
    img[430:470, int(w * 0.72):int(w * 0.80)] = 45.0     # its shadow
    return img.astype(np.float32)


def _place(template, canvas_hw, at):
    canvas = np.full(canvas_hw, 128.0, np.float32)
    x, y = at
    canvas[y:y + template.shape[0], x:x + template.shape[1]] = template
    return canvas


# --- the control: a known offset must come back exactly -------------------

def _visible_with_offset(temp, truth, down=4, vis_hw=(3000, 4000)):
    """A visible frame built by pushing *temp* through the PRODUCTION mapping and
    then displacing it by *truth* pixels. Round-trips the real resample path, so
    it exercises the patch-origin arithmetic rather than skipping to the match."""
    import cv2
    patch, tx, ty = thermal_in_visible_grid(temp, temp.shape[:2], vis_hw, down)
    assert patch is not None
    small = np.full((vis_hw[0] // down, vis_hw[1] // down), 128.0, np.float32)
    x = tx + truth[0] // down
    y = ty + truth[1] // down
    small[y:y + patch.shape[0], x:x + patch.shape[1]] = patch
    return cv2.resize(small, (vis_hw[1], vis_hw[0]), interpolation=cv2.INTER_NEAREST)


@pytest.mark.parametrize("truth", [(0, 0), (12, -8), (-24, 16), (60, 44)])
def test_a_known_offset_is_recovered_end_to_end(truth):
    """🔑 The control for the whole PR-2 number, and it must run through
    `measure_frame_offset` — a constant error in the patch-origin arithmetic
    would produce a beautifully consistent offset that is entirely fictional,
    and calling the matcher directly would never touch that code."""
    temp = _scene(size=(512, 640))
    vis = _visible_with_offset(temp, truth)
    got = measure_frame_offset(temp, vis, row_pitch_visible_px=900.0)
    assert got is not None, "the planted patch must be found"
    assert (got.dx, got.dy) == pytest.approx(truth, abs=5)


# --- the guard that PR-2 exists for --------------------------------------

def test_a_purely_periodic_scene_is_refused():
    """🔴🔴 The finding this guard encodes: an array is periodic, so a
    translation against it is determined only MODULO the row pitch. Without
    this, matching returned |d| ~822 px with dx alternating +820/-820 and a
    median of +28 px that was two opposite clusters cancelling."""
    scene = _periodic_only()
    tmpl = scene[120:600, 150:800]
    canvas = _place(tmpl, (760, 1000), (150, 200))
    assert match_with_guard(canvas, tmpl, 60) is None


def test_a_non_periodic_feature_makes_the_same_scene_measurable():
    """The companion to the test above: identical geometry, one vehicle added,
    and the answer becomes unique. Pins that the guard refuses AMBIGUITY rather
    than refusing everything."""
    scene = _scene()
    tmpl = scene[120:600, 150:800]
    canvas = _place(tmpl, (760, 1000), (150, 200))
    assert match_with_guard(canvas, tmpl, 60) is not None


def test_the_ratio_threshold_is_load_bearing():
    assert MIN_MATCH_RATIO > 1.0


# --- refusal paths -------------------------------------------------------

def test_a_flat_template_is_refused():
    assert match_with_guard(_scene(), np.full((50, 50), 7.0, np.float32), 30) is None


def test_a_template_larger_than_the_search_image_is_refused():
    """⚠️ cv2 does NOT raise here — measured: it returns a result array anyway,
    so without this guard an oversized template yields a confident coordinate in
    a search space that cannot contain it. The fixture uses a template that
    correlates strongly, so the ratio guard would not have caught it."""
    scene = _scene()
    bigger = np.pad(scene, ((40, 40), (60, 60)), mode="edge")
    assert bigger.shape[0] > scene.shape[0] and bigger.shape[1] > scene.shape[1]
    assert match_with_guard(scene, bigger, 60) is None


def test_an_empty_template_is_refused():
    """Reaches cv2 as a hard error rather than a 'cannot measure' without the
    size check, so this pins the size half of the degenerate-template guard."""
    assert match_with_guard(_scene(), np.zeros((0, 0), np.float32), 30) is None


def test_a_match_into_pure_noise_is_refused():
    rng = np.random.default_rng(3)
    scene = _scene()
    assert match_with_guard(rng.normal(scale=40, size=(760, 1000)).astype(np.float32),
                            scene[120:600, 150:800], 60) is None


def test_a_unique_but_WEAK_match_is_refused():
    """🔴 The case MIN_MATCH_PEAK exists for, distinct from ambiguity: exactly one
    location wins — so the ratio guard is satisfied — but the correlation itself
    is feeble. A unique answer is not the same as a right one."""
    rng = np.random.default_rng(11)
    tmpl = _scene()[120:600, 150:800]
    canvas = rng.normal(loc=128, scale=60, size=(760, 1000)).astype(np.float32)
    # bury the template at 4% amplitude: unique, but far below the peak floor
    canvas[200:200 + tmpl.shape[0], 150:150 + tmpl.shape[1]] += 0.04 * (tmpl - tmpl.mean())
    got = match_with_guard(canvas, tmpl, 60)
    assert got is None


# --- resampling ----------------------------------------------------------

def test_the_thermal_patch_lands_where_the_mapping_says():
    """The mapped thermal FOV is narrower than the visible one, so the patch must
    sit INSIDE the visible frame with room around it — that room is the search
    range, and without it no offset could be found at all."""
    temp = np.random.default_rng(0).normal(50, 5, (512, 640)).astype(np.float32)
    patch, x0, y0 = thermal_in_visible_grid(temp, (512, 640), (3000, 4000), down=4)
    assert patch is not None
    assert x0 > 0 and y0 > 0
    assert x0 + patch.shape[1] < 4000 // 4
    assert y0 + patch.shape[0] < 3000 // 4


def test_a_thermal_patch_too_small_to_match_is_refused():
    patch, _, _ = thermal_in_visible_grid(np.zeros((512, 640), np.float32),
                                          (512, 640), (60, 80), down=4)
    assert patch is None


def test_measure_frame_offset_refuses_a_frame_it_cannot_resolve():
    temp = np.zeros((512, 640), np.float32)          # flat -> nothing to match
    vis = np.zeros((3000, 4000), np.float32)
    assert measure_frame_offset(temp, vis, row_pitch_visible_px=600.0) is None


# --- reporting -----------------------------------------------------------

def test_summarize_offsets_reports_none_not_zero_when_nothing_measured():
    """🔴 A zero offset is a specific claim — that the mapping is perfect. It
    must never be how the code says 'no data'."""
    s = summarize_offsets([None, None])
    assert s["dx"] is None and s["dy"] is None and s["magnitude"] is None
    assert s["n"] == 0 and s["n_refused"] == 2


def test_summarize_offsets_counts_what_it_refused():
    ok = OffsetMeasurement(dx=-20.0, dy=16.0, peak=0.65, ratio=1.7)
    s = summarize_offsets([ok, None, ok])
    assert s["n"] == 2 and s["n_refused"] == 1
    assert s["dx"] == pytest.approx(-20.0) and s["dy"] == pytest.approx(16.0)
    assert s["magnitude"] == pytest.approx(math.hypot(20.0, 16.0))


def test_an_offset_beyond_half_a_row_pitch_is_refused():
    """🔴🔴 The ceiling, added after a real leak. On 2026-08-13 a 4-frame bin
    returned dx = -852 px — almost exactly one row pitch — while PASSING the
    ratio guard. The ratio test asks whether ONE peak dominates; it cannot tell
    which lattice cell that peak sits in. Half a row pitch is where a genuine
    offset stops being distinguishable from a one-row hop, so past it the answer
    is reported as unmeasurable, not as a large offset."""
    temp = _scene(size=(512, 640))
    # Pitch is held FIXED at 600 px, because it also sets the runner-up
    # suppression radius — varying it would leave the ratio guard, not the
    # ceiling, deciding the outcome (measured: it does). Only the offset moves.
    small = _visible_with_offset(temp, (200, 150))         # |d| = 250, under 300
    large = _visible_with_offset(temp, (320, 240))         # |d| = 400, over 300
    assert measure_frame_offset(temp, small, row_pitch_visible_px=600.0) is not None
    assert measure_frame_offset(temp, large, row_pitch_visible_px=600.0) is None, (
        "an offset past half a row pitch is indistinguishable from a one-row "
        "hop and must be reported as unmeasurable, not as a large offset"
    )


def test_the_offset_ceiling_is_a_fraction_of_the_pitch_not_a_constant():
    """It has to scale with the array: the same 850 px offset is fatal on a 900
    px pitch and unremarkable on a 4000 px one."""
    assert 0.0 < MAX_OFFSET_PITCH_FRACTION <= 0.5
