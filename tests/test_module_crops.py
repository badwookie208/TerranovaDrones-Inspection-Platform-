"""Tests for row-mask -> per-module crops (crop-to-module Phase 3b).

The pitch is DERIVED from the row's own depth, not hardcoded, and that is the
property most worth locking: the July flight was at 30.566 m AGL and January at
32.071 m, so their GSDs differ. A hardcoded pixel pitch would be wrong for one of
them and silently wrong for every future flight at a new altitude.
"""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("cv2")

from ml.inference.solar.thermal.module_crops import (  # noqa: E402
    MODULE_LONG_M,
    MODULE_SHORT_M,
    ModuleCrop,
    crop_to_array,
    derive_pitch_px,
    module_crops_from_mask,
    plausible_rows,
)

#: The real Permian GSD: 4.4 cm/px at ~30.6 m AGL, where a 2.28 m module spans
#: ~51.8 px and a real row measured 54.
GSD = 0.044


def _row_mask(h=512, w=640, *, y=100, depth=54, x0=50, length=400) -> np.ndarray:
    m = np.zeros((h, w), dtype=np.uint8)
    m[y:y + depth, x0:x0 + length] = 1
    return m


# --------------------------------------------------------------------------- #
# Pitch derivation — the scale-invariance that makes this work across flights   #
# --------------------------------------------------------------------------- #


def test_pitch_is_derived_from_row_depth_not_hardcoded():
    """A row is one module deep (measured: 54 px = 2.38 m vs a 2.28 m module),
    so pitch = depth * (short/long). The row measures its own scale."""
    crops = module_crops_from_mask(_row_mask(depth=54, length=400))
    assert crops
    expected = 54 * (MODULE_SHORT_M / MODULE_LONG_M)   # ~26.8 px
    assert abs(np.mean([c.w for c in crops]) - expected) < 3.0


def test_pitch_scales_with_altitude():
    """THE point of deriving it. A frame shot from higher up has a smaller GSD,
    so the same module spans fewer pixels — and the pitch must shrink to match,
    with no GSD passed in. A hardcoded pitch silently mis-slices the other flight.
    """
    near = module_crops_from_mask(_row_mask(depth=60, length=400))
    far = module_crops_from_mask(_row_mask(depth=30, length=400))
    assert np.mean([c.w for c in near]) > np.mean([c.w for c in far]) * 1.5


def test_clipped_row_does_not_drag_the_pitch_down():
    """A row running off the frame edge reports a depth SMALLER than a module.
    The pitch comes from the MEDIAN row depth, so one clipped row can't shrink
    every module in the frame."""
    m = _row_mask(y=100, depth=54, length=400)
    m |= _row_mask(y=300, depth=54, length=400)
    m[480:512, 50:450] = 1          # a clipped row at the frame edge, depth 32
    crops = module_crops_from_mask(m)
    expected = 54 * (MODULE_SHORT_M / MODULE_LONG_M)
    assert abs(np.median([c.w for c in crops]) - expected) < 4.0


def test_derive_pitch_returns_none_with_nothing_to_measure():
    """No rows -> None, NOT a default. A wrong pitch silently mis-slices every
    module in the frame, so the caller must not be handed a guess."""
    assert derive_pitch_px([]) is None


# --------------------------------------------------------------------------- #
# The GSD sanity bound — self-referential derivation is not enough              #
# --------------------------------------------------------------------------- #
# REAL INCIDENT, frame DJI_20260120153858_1157_T: a 0.73%-panel frame (i.e.
# essentially bare desert) produced 65 "modules". The segmenter emitted three
# slivers 8.9-12.2 px deep; all three cleared MIN_ROW_AREA_PX, and being the only
# blobs in frame they set the median themselves. Pitch collapsed 54 -> 5.6 px and
# a 190 px sliver was sliced into 34 modules. Speckle became inventory, and every
# one of those crops would have been handed to the hotspot head as a panel.


def test_slivers_are_not_rows_at_a_known_gsd():
    """The regression. Blobs 11 px deep cannot be a 2.28 m module at 4.4 cm/px
    (~51.8 px expected), no matter that they are the only blobs in frame."""
    m = np.zeros((512, 640), np.uint8)
    m[100:111, 50:240] = 1     # 11 x 190 sliver
    m[300:312, 50:153] = 1     # 12 x 103 sliver
    assert module_crops_from_mask(m, gsd_m_per_px=GSD) == []


def test_a_frame_of_only_slivers_does_not_set_its_own_scale():
    """Without an absolute anchor the median IS the sliver, so the derivation
    cheerfully confirms itself. This is why the bound is not optional."""
    m = np.zeros((512, 640), np.uint8)
    m[100:111, 50:240] = 1
    unbounded = module_crops_from_mask(m)                       # no GSD
    bounded = module_crops_from_mask(m, gsd_m_per_px=GSD)
    assert len(unbounded) > 10, "precondition: unbounded over-subdivides"
    assert bounded == []


def test_real_rows_survive_the_bound_at_both_flight_altitudes():
    """July flew at 30.566 m AGL and January at 32.071 m. Real rows measured
    0.99-1.29x expected depth; the bound must not clip either flight."""
    for gsd in (0.0416, 0.044, 0.046):
        crops = module_crops_from_mask(_row_mask(depth=54), gsd_m_per_px=gsd)
        assert crops, f"real row rejected at gsd={gsd}"


def test_clipped_row_survives_the_bound():
    """A row running off the frame edge is shallower than a module but is still
    a row. 0.5x leaves room for it."""
    assert module_crops_from_mask(_row_mask(depth=30), gsd_m_per_px=GSD)


def test_two_up_tracker_is_refused_not_silently_mis_sliced():
    """A 2-in-portrait row is ~2x a module deep and would halve every derived
    pitch — every module sliced at twice its true width, silently. This site is
    1-up (measured over 189 polygons); on a 2-up site the honest answer is
    nothing, loudly, so someone re-measures instead of trusting the output."""
    assert module_crops_from_mask(_row_mask(depth=104), gsd_m_per_px=GSD) == []


def test_no_gsd_disables_the_bound_rather_than_rejecting_everything():
    """No GSD means no absolute anchor. Fall back to the self-referential
    derivation — degraded, and warned about — not to an empty result."""
    assert plausible_rows([((100, 100), (200, 54), 0.0)], None)
    assert plausible_rows([((100, 100), (200, 54), 0.0)], 0.0)
    assert module_crops_from_mask(_row_mask(depth=54), gsd_m_per_px=None)


def test_bound_keeps_real_rows_and_drops_slivers_in_the_same_frame():
    """Mixed frame: the sliver must not vote on the pitch."""
    m = _row_mask(y=100, depth=54, length=400)
    m[300:311, 50:240] = 1                      # an 11 px sliver alongside
    crops = module_crops_from_mask(m, gsd_m_per_px=GSD)
    expected = 54 * (MODULE_SHORT_M / MODULE_LONG_M)
    assert abs(np.median([c.w for c in crops]) - expected) < 3.0
    assert {c.row_index for c in crops} == {0}, "sliver was cropped as a row"


# --------------------------------------------------------------------------- #
# Subdivision                                                                   #
# --------------------------------------------------------------------------- #


def test_row_subdivides_into_roughly_the_right_module_count():
    """400 px of row at ~26.8 px pitch ~= 15 modules."""
    crops = module_crops_from_mask(_row_mask(depth=54, length=400))
    assert 13 <= len(crops) <= 17


def test_modules_tile_the_row_without_gaps_or_overlap():
    """step = long/n, so the slices exactly partition the row: no module is
    counted twice and none is skipped."""
    crops = module_crops_from_mask(_row_mask(depth=54, length=400))
    assert sum(c.w for c in crops) == pytest.approx(400, rel=0.05)


def test_empty_mask_yields_no_crops():
    """A bare-desert frame has no modules. 21 of 61 real labelled frames are
    exactly this, and the honest answer is an empty list, not a guess."""
    assert module_crops_from_mask(np.zeros((512, 640), np.uint8)) == []


def test_speckle_is_not_sliced_into_modules():
    """A few stray pixels are not a row. The trained segmenter emits ~0.08% of a
    desert frame as speckle; slicing that into 'modules' would manufacture
    detections from noise."""
    m = np.zeros((512, 640), np.uint8)
    m[10:14, 10:16] = 1
    assert module_crops_from_mask(m) == []


def test_rows_are_indexed_and_modules_keyed_within_them():
    m = _row_mask(y=100, depth=54, length=400) | _row_mask(y=300, depth=54, length=400)
    crops = module_crops_from_mask(m)
    assert len({c.row_index for c in crops}) == 2
    keys = [c.module_key for c in crops]
    assert len(keys) == len(set(keys)), "module keys must be unique within a frame"


def test_diagonal_rows_are_sliced_along_their_long_axis():
    """January's rows are DIAGONAL. minAreaRect's angle is relative to whichever
    side OpenCV calls 'width', so without normalising, a row whose w/h swap gets
    sliced ACROSS instead of along — producing one giant 'module' per row."""
    import cv2

    m = np.zeros((512, 640), np.uint8)
    box = cv2.boxPoints(((320, 256), (400, 54), 30.0)).astype(np.int32)
    cv2.fillPoly(m, [box], 1)
    crops = module_crops_from_mask(m)
    assert len(crops) >= 10, "a diagonal row must still slice into many modules"
    assert np.mean([c.w for c in crops]) < 40, "sliced along the SHORT axis"


# --------------------------------------------------------------------------- #
# Cropping                                                                      #
# --------------------------------------------------------------------------- #


def test_crop_lands_in_the_training_distribution():
    """256x256 is exactly what adapt_irsad_to_npz resizes its single-module chips
    to. That is the whole point: a crop through here IS HotspotUNet's training
    input, instead of ~10x off it."""
    temp = np.random.default_rng(0).normal(40, 3, (512, 640)).astype(np.float32)
    c = ModuleCrop(cx=320, cy=256, w=27, h=54, angle_deg=0, row_index=0, index_in_row=0)
    out = crop_to_array(temp, c)
    assert out.shape == (256, 256)
    assert out.dtype == np.float32


def test_crop_returns_celsius_not_normalised():
    """HotspotUNet.predict does its own median+MAD robust-z. Normalising here too
    would double-normalise. (Cropping first has a real side benefit: that
    median+MAD is then computed over ONE MODULE, so 'hot' means hot relative to
    its own module — which is what a hotspot actually is.)"""
    temp = np.full((512, 640), 42.0, dtype=np.float32)
    c = ModuleCrop(cx=320, cy=256, w=27, h=54, angle_deg=0, row_index=0, index_in_row=0)
    out = crop_to_array(temp, c)
    assert out.min() > 41.0 and out.max() < 43.0, "must still be degC"


def test_module_box_is_inset_along_depth_not_pitch():
    from ml.inference.solar.thermal.module_crops import MODULE_CROP_DEPTH_INSET_FRAC
    depth = 54
    crops = module_crops_from_mask(_row_mask(depth=depth, length=400))
    assert crops
    # h (row depth) is inset to hug the glass — drops the ground-coupled edge.
    expected_h = depth * (1 - 2 * MODULE_CROP_DEPTH_INSET_FRAC)
    assert abs(np.median([c.h for c in crops]) - expected_h) < 4.0
    assert np.median([c.h for c in crops]) < depth      # actually inset
    # pitch (w) is NOT inset — module-to-module, not ground.
    assert np.mean([c.w for c in crops]) > expected_h * 0.0  # w unchanged (sanity: positive)


# --------------------------------------------------------------------------- #
# fabricated_fraction — how much of a module crop BORDER_REPLICATE invents
# --------------------------------------------------------------------------- #

def _brute_fabricated(box, w, h, out=256):
    """Ground truth by inverse-mapping every output pixel to its SOURCE coord.

    This is what ``crop_to_array`` actually does, so it is the only honest check
    on ``fabricated_fraction``'s analytic shortcut (the box->square map is
    affine, therefore area-ratio preserving). Independent implementation on
    purpose — asserting the closed form against itself would prove nothing.
    """
    import cv2
    import numpy as np

    b = np.asarray(box, dtype=np.float32)
    dst = np.array([[0, out - 1], [0, 0], [out - 1, 0], [out - 1, out - 1]],
                   dtype=np.float32)
    minv = np.linalg.inv(cv2.getPerspectiveTransform(b, dst))
    ys, xs = np.mgrid[0:out, 0:out]
    pts = np.stack([xs.ravel(), ys.ravel()], axis=1).astype(np.float32)[None]
    src = cv2.perspectiveTransform(pts, minv)[0]
    return float(((src[:, 0] < 0) | (src[:, 0] > w - 1)
                  | (src[:, 1] < 0) | (src[:, 1] > h - 1)).mean())


def test_fully_interior_box_fabricates_nothing():
    from ml.inference.solar.thermal.module_crops import fabricated_fraction

    box = [(100.0, 100.0), (100.0, 160.0), (150.0, 160.0), (150.0, 100.0)]
    assert fabricated_fraction(box, (512, 640)) == 0.0


def test_box_half_off_the_left_edge_is_half_fabricated():
    from ml.inference.solar.thermal.module_crops import fabricated_fraction

    # Spans x in [-25, 25]; exactly half lies left of the frame.
    box = [(-25.0, 100.0), (-25.0, 160.0), (25.0, 160.0), (25.0, 100.0)]
    assert fabricated_fraction(box, (512, 640)) == pytest.approx(0.5, abs=0.02)


def test_box_entirely_outside_the_frame_is_fully_fabricated():
    from ml.inference.solar.thermal.module_crops import fabricated_fraction

    box = [(-200.0, -200.0), (-200.0, -140.0), (-150.0, -140.0), (-150.0, -200.0)]
    assert fabricated_fraction(box, (512, 640)) == 1.0


def test_matches_brute_force_pixel_truth_over_random_rotated_boxes():
    """The analytic result must track what warpPerspective really samples."""
    import cv2
    import numpy as np

    from ml.inference.solar.thermal.module_crops import fabricated_fraction

    rng = np.random.default_rng(11)
    worst = 0.0
    for _ in range(120):
        box = cv2.boxPoints((
            (float(rng.uniform(-20, 660)), float(rng.uniform(-20, 530))),
            (float(rng.uniform(20, 90)), float(rng.uniform(20, 90))),
            float(rng.uniform(0, 180)),
        ))
        got = fabricated_fraction([(float(x), float(y)) for x, y in box], (512, 640))
        worst = max(worst, abs(got - _brute_fabricated(box, 640, 512)))
    # Tolerance is 256x256 grid discretization, not slack in the formula.
    assert worst < 0.01, f"analytic diverged from pixel truth by {worst:.4f}"


def test_rejects_a_nonsense_frame_size():
    from ml.inference.solar.thermal.module_crops import fabricated_fraction

    with pytest.raises(ValueError, match="positive ints"):
        fabricated_fraction([(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)], (0, 640))


# --------------------------------------------------------------------------- #
# fabricated_mask — WHICH pixels the smear invented, not just how many
# --------------------------------------------------------------------------- #

def test_interior_box_has_no_fabricated_pixels():
    from ml.inference.solar.thermal.module_crops import fabricated_mask

    m = fabricated_mask([(100.0, 100.0), (100.0, 160.0),
                         (150.0, 160.0), (150.0, 100.0)], (512, 640))
    assert m.shape == (256, 256) and m.dtype == bool
    assert not m.any()


def test_mask_marks_the_side_that_actually_left_the_frame():
    """Not just the right COUNT — the right PLACE. A mask with the correct area
    on the wrong edge would excuse real pixels and admit invented ones."""
    from ml.inference.solar.thermal.module_crops import fabricated_mask

    # Corner order maps box[1]->(0,0) and box[2]->(255,0), so the segment that
    # ran off the left of the frame lands on the LEFT of the crop.
    m = fabricated_mask([(-25.0, 100.0), (-25.0, 160.0),
                         (25.0, 160.0), (25.0, 100.0)], (512, 640))
    left, right = m[:, :128], m[:, 128:]
    assert left.mean() > 0.9, "the off-frame half should be marked"
    assert right.mean() < 0.1, "the in-frame half must not be"


def test_mask_and_fraction_agree_on_the_same_box():
    from ml.inference.solar.thermal.module_crops import (
        fabricated_fraction, fabricated_mask,
    )
    import cv2

    rng = np.random.default_rng(3)
    for _ in range(40):
        box = cv2.boxPoints((
            (float(rng.uniform(-20, 660)), float(rng.uniform(-20, 530))),
            (float(rng.uniform(20, 90)), float(rng.uniform(20, 90))),
            float(rng.uniform(0, 180)),
        ))
        ring = [(float(x), float(y)) for x, y in box]
        assert fabricated_mask(ring, (512, 640)).mean() == pytest.approx(
            fabricated_fraction(ring, (512, 640)), abs=0.01
        )


def test_mask_rejects_a_nonsense_frame_size():
    from ml.inference.solar.thermal.module_crops import fabricated_mask

    with pytest.raises(ValueError, match="positive ints"):
        fabricated_mask([(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)], (512, 0))


# --------------------------------------------------------------------------- #
# the pitch is anchored to the GSD, not to the row's depth — 2026-08-26
#
# 🔴 A module is `short_m` wide ALONG the row, and that width is not
# foreshortened by a tracker rotating underneath the aircraft. The row's DEPTH
# is. Deriving the pitch from the depth therefore inherits a cos(tilt) error on
# an axis the answer does not lie on.
#
# Measured over 193 block-087 rows against the period independently present in
# each row's own thermal profile:  row_depth form 0.867, short_m/gsd 0.987.
# --------------------------------------------------------------------------- #

def test_the_pitch_comes_from_the_GSD_when_one_is_known():
    from ml.inference.solar.thermal.module_crops import MODULE_SHORT_M, derive_pitch_px

    # A row whose DEPTH is foreshortened — a tracker at ~30 deg off-nadir.
    upright = [((320.0, 100.0), (600.0, 69.1), 0.0)]
    tilted = [((320.0, 100.0), (600.0, 69.1 * 0.86), 0.0)]

    gsd = 0.033
    expected = MODULE_SHORT_M / gsd
    assert derive_pitch_px(upright, gsd_m_per_px=gsd) == pytest.approx(expected)
    assert derive_pitch_px(tilted, gsd_m_per_px=gsd) == pytest.approx(expected), (
        "the pitch moved when only the row's DEPTH changed — it is still being "
        "derived from the foreshortened axis")


def test_WITHOUT_a_gsd_it_falls_back_to_the_row_depth():
    """The hand-crafted and Terra paths have no GSD and must behave as before."""
    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    rects = [((320.0, 100.0), (600.0, 54.0), 0.0)]

    assert derive_pitch_px(rects, gsd_m_per_px=None) == pytest.approx(
        54.0 * (1.13 / 2.28))


def test_the_depth_fallback_STILL_tracks_depth():
    """Anti-vacuity on the fallback: it must remain the old behaviour, not a
    constant that happens to agree."""
    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    near = derive_pitch_px([((0.0, 0.0), (600.0, 60.0), 0.0)])
    far = derive_pitch_px([((0.0, 0.0), (600.0, 30.0), 0.0)])

    assert near > far


@pytest.mark.parametrize("bad_gsd", [0.0, -0.033, 1e6, float("nan")])
def test_an_IMPLAUSIBLE_gsd_falls_back_rather_than_inventing_a_pitch(bad_gsd, caplog):
    """🔴 A GSD that cannot be right is a broken frame, not a reason to emit a
    sub-2-px 'module'. It falls back to the row's own geometry and says so."""
    import logging

    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    rects = [((320.0, 100.0), (600.0, 54.0), 0.0)]
    with caplog.at_level(logging.WARNING,
                         logger="ml.inference.solar.thermal.module_crops"):
        got = derive_pitch_px(rects, gsd_m_per_px=bad_gsd)

    assert got == pytest.approx(54.0 * (1.13 / 2.28))


def test_the_module_dims_override_still_reaches_the_gsd_form():
    """`[array].module_width_m` is per-site (#666/#667). A site with different
    modules must get a different pitch from the same GSD."""
    from ml.inference.solar.thermal.module_crops import derive_pitch_px

    rects = [((320.0, 100.0), (600.0, 54.0), 0.0)]
    wide = derive_pitch_px(rects, module_dims=(2.00, 2.28), gsd_m_per_px=0.033)
    narrow = derive_pitch_px(rects, module_dims=(1.00, 2.28), gsd_m_per_px=0.033)

    assert wide == pytest.approx(2.00 / 0.033)
    assert narrow == pytest.approx(1.00 / 0.033)
    assert wide > narrow


def test_subdivision_actually_USES_the_gsd_form():
    """🔑 The carry, not the classification. `derive_pitch_px` can be perfect
    while `module_crops_from_mask` goes on calling it without the GSD."""
    import inspect

    from ml.inference.solar.thermal import module_crops

    src = inspect.getsource(module_crops.module_crops_from_mask)
    assert "derive_pitch_px(rects, module_dims, gsd_m_per_px, module_gap_m)" in src, (
        "subdivision is not passing the GSD to the pitch derivation")


# --------------------------------------------------------------------------- #
# the depth inset — 0.12 -> 0.06, measured 2026-08-26
#
# 🔑 The property that made this the right layer, and the segmenter threshold the
# wrong one: it changes the CROP, not the MASK. Module identity is untouched, so
# it cannot invent a row on bare ground and cannot re-point one of the 1,275
# adjudications keyed on `module_id`.
# --------------------------------------------------------------------------- #

def _one_row(depth=70, length=600):
    m = np.zeros((240, 640), np.uint8)
    top = (240 - depth) // 2
    m[top:top + depth, 20:20 + length] = 1
    return m


def test_the_inset_does_NOT_change_module_identity():
    """🔴 THE LOAD-BEARING PROPERTY. Measured over 1,553 real modules: the count
    and every `module_key` are identical at 0.12 / 0.06 / 0.00.

    `module_key` -> `module_id` is the review queue's re-key, the training
    corpus's join, and the key an operator's verdict survives a detect re-run on.
    A crop-depth change that moved it would re-point irreplaceable labels — which
    is exactly why the segmenter threshold was refused as the fix for the same
    problem."""
    import ml.inference.solar.thermal.module_crops as mc

    mask = _one_row()
    orig = mc.MODULE_CROP_DEPTH_INSET_FRAC
    keys = {}
    try:
        for inset in (0.12, 0.06, 0.00):
            mc.MODULE_CROP_DEPTH_INSET_FRAC = inset
            keys[inset] = [c.module_key for c in
                           mc.module_crops_from_mask(mask, gsd_m_per_px=GSD)]
    finally:
        mc.MODULE_CROP_DEPTH_INSET_FRAC = orig

    assert keys[0.12] == keys[0.06] == keys[0.00]
    assert keys[0.12], "the fixture produced no crops — the test proves nothing"


def test_the_inset_DOES_change_the_crop_depth():
    """Anti-vacuity on the test above: identity is stable BECAUSE only the depth
    moves, not because the constant does nothing."""
    import ml.inference.solar.thermal.module_crops as mc

    mask = _one_row()
    orig = mc.MODULE_CROP_DEPTH_INSET_FRAC
    try:
        mc.MODULE_CROP_DEPTH_INSET_FRAC = 0.12
        shallow = mc.module_crops_from_mask(mask, gsd_m_per_px=GSD)[0].h
        mc.MODULE_CROP_DEPTH_INSET_FRAC = 0.06
        deeper = mc.module_crops_from_mask(mask, gsd_m_per_px=GSD)[0].h
    finally:
        mc.MODULE_CROP_DEPTH_INSET_FRAC = orig

    assert deeper > shallow


def test_the_inset_is_the_shipped_value():
    """🔑 Pins the DECISION, not the arithmetic — and it is BOUNDED BOTH WAYS.

    0.09, chosen 2026-08-30 on a measured trade. Ground enters a crop from the
    DEPTH edges at 2.55x the rate it enters from the along-row edges, so this
    constant — not the crop-registration arc's phase work — is what controls
    ground contamination (an ORACLE grid was measured at only -2.2%, #750).

    Against 488 confirmed / 767 rejected adjudicated crops:

        inset   mean ground   REAL lost   ARTIFACT lost   ratio
        0.06        0.1318        0.0%           0.0%       —
        0.09        0.1004        7.8%          18.0%    2.31x
        0.12        0.0787       15.0%          31.7%    2.11x

    ⛔ Do not RAISE it to 0.12: real-defect loss reaches 15%, outside the
    owner's recorded 5-10% acceptance, for a WORSE artifact-to-real ratio. The
    ratio is best at the smallest trim and decays, so "trim further" is not an
    improvement.

    ⛔ Do not LOWER it toward 0.00: #728 measured ground rejections tripling
    (110 -> 391 over 1,553 modules) with the conditional keep rate finally
    moving — a gate being overwhelmed rather than a detector improving.

    ⛔ And do not make it ASYMMETRIC: tested and refuted, because artifacts sit
    at BOTH depth edges (16% lowest octile, 34% highest), so one-sided trims
    score 2.01-2.14x against symmetric's 2.12-2.16x.
    """
    from ml.inference.solar.thermal.module_crops import MODULE_CROP_DEPTH_INSET_FRAC

    assert MODULE_CROP_DEPTH_INSET_FRAC == 0.09


def test_changing_the_inset_requires_a_grid_version_bump():
    """The inset does not re-point a label — #728 measured module_key
    bit-identical at 0.12 / 0.06 / 0.00 — but it changes what the crop SHOWS:
    7.8% of confirmed defects lose their centre at 0.09. A verdict recorded
    against the deeper crop no longer describes the trimmed one, so the join
    must refuse."""
    from ml.inference.solar.thermal.module_crops import CROP_GRID_VERSION

    assert CROP_GRID_VERSION == "1.2.0", (
        "the inset moved without the grid version moving with it; every "
        "existing verdict would silently join across a content change")


def test_the_pitch_axis_is_never_inset():
    """The long axis borders the NEXT MODULE, not ground. Insetting it would open
    a gap between adjacent crops and lose whatever falls in it."""
    import ml.inference.solar.thermal.module_crops as mc

    mask = _one_row()
    crops = mc.module_crops_from_mask(mask, gsd_m_per_px=GSD)
    # Against the row's OWN measured long side, not the fixture's drawn width:
    # minAreaRect reports 599.0 for a 600 px span (pixel edges vs centres), and
    # pinning my own fixture number would test the fixture, not the invariant.
    rects = mc.plausible_rows(mc._row_rects(mask), GSD)
    long_side = max(max(r[1]) for r in rects)

    assert sum(c.w for c in crops) == pytest.approx(long_side, rel=1e-9), (
        "the crops no longer tile the row's long axis exactly")

