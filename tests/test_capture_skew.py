"""The two cameras do not fire together, and that is the offset.

🔴 Seven investigations across this arc looked for a cause of the
thermal↔visible offset "drifting 0 → −20 px within a single flight". Parallax,
NUC/FFC, vertical speed, gimbal yaw and altitude were each measured and ruled
out. HORIZONTAL speed was never examined — and neither was the fact that the
two exposures are ~150 ms apart.

Measured on block 087 sortie 1, `drone-dji:UTCAtExposure` on 38 frame pairs:
`t_V − t_T` median 149.5 ms (44–189, sd 21.8), ground speed 4.34 m/s ⇒
`|v|·dt / GSD_rgb` = 94 visible px = **23.9 thermal px**.

⭐ It reproduces the signature exactly: `v` collapses to zero at every
row-end turn while `dt` varies independently, so the offset is ~24 thermal px
at cruise and ~0 in the turns. That is what was seen and called drift. The
arc's hover figures (24.0 px n=78, 25.3 px n=42, flat 20–30 m) are the v≈0
case — the fixed boresight with the motion term absent.

⭐ Replicated with ZERO free parameters on a different flight, site and
date (block 072, 2026-07-31): predicted 88.9 visible px from XMP alone against
88.0 measured by image matching, corr +0.920, permutation p = 0.0145.

⚠️ n = 6 on that replication. The median point prediction agreeing to 1%
is the claim; the fitted slope and intercept are not determined at that n.
"""
from __future__ import annotations

import pathlib

import pytest

from ml.inference.solar.thermal.crop_thumbnails import (
    capture_skew_from_xmp,
    thermal_visible_capture_skew_px,
)

from ml.inference.solar.thermal.crop_thumbnails import (  # noqa: E402
    _THERMAL_TO_VISIBLE_RATIO,
)

#: Derived from the module's own ratio rather than a literal copy, so these
#: figures track the constant instead of going stale beside it.
GSD_RGB = 0.02716 / _THERMAL_TO_VISIBLE_RATIO


def test_the_measured_block_087_case_reproduces():
    """The number this whole finding rests on: 150 ms at 4.34 m/s is ~94
    visible px, i.e. ~24 thermal px — the size of the offset."""
    px = thermal_visible_capture_skew_px(0.1495, 4.34, GSD_RGB)
    assert px == pytest.approx(94.0, abs=1.5)
    assert px / _THERMAL_TO_VISIBLE_RATIO == pytest.approx(23.9, abs=0.5)


def test_it_goes_to_ZERO_in_the_turns():
    """⭐ Why it looked like drift. Ground speed collapses at every row
    end, so the same flight shows ~24 thermal px on the lines and ~0 in the
    turns — with altitude and gimbal yaw unchanged, which is exactly the
    combination the arc measured and could not explain."""
    assert thermal_visible_capture_skew_px(0.1495, 0.0, GSD_RGB) == 0.0


def test_dt_alone_moves_it_by_the_measured_spread():
    """`dt` has sd 21.8 ms independently of speed, which is ±14 visible px at
    cruise — so the offset wanders frame to frame even at constant velocity."""
    lo = thermal_visible_capture_skew_px(0.1495 - 0.0218, 4.34, GSD_RGB)
    hi = thermal_visible_capture_skew_px(0.1495 + 0.0218, 4.34, GSD_RGB)
    assert (hi - lo) / 2 == pytest.approx(13.7, abs=2.0)


@pytest.mark.parametrize("dt,v,gsd", [
    (None, 4.34, GSD_RGB),
    (0.15, None, GSD_RGB),
    (0.15, 4.34, None),
    (0.15, 4.34, 0.0),
])
def test_a_missing_term_is_NONE_never_zero(dt, v, gsd):
    """⚠️ An unmeasured skew is not a zero one. Returning 0.0 would let a
    caller apply "no correction" while believing it had been measured — the
    failure path producing the value that means fine, which is this platform's
    own recurring generator."""
    assert thermal_visible_capture_skew_px(dt, v, gsd) is None


def test_the_skew_is_read_from_the_VISIBLE_sibling_too():
    """🔑 Why it stayed invisible for weeks: the quantity is a DIFFERENCE
    between two files, and every instrument in this arc looked at one of them.
    The thermal extraction path still never opens the `_V.JPG`."""
    d = pathlib.Path("G:/tests/8-11-2026/DCIM/DJI_202608111411_001_087a")
    t = d / "DJI_20260811142204_0221_T.JPG"
    if not t.is_file():
        pytest.skip("flight frames not on this machine")
    got = capture_skew_from_xmp(t, t.with_name(t.name.replace("_T.JPG", "_V.JPG")))
    assert got["dt_s"] is not None and 0.02 < got["dt_s"] < 1.0
    assert got["ground_speed_m_per_s"] is not None


def test_unreadable_files_yield_None_rather_than_raising(tmp_path):
    """A thumbnail path that does not exist, or a JPEG with no XMP, must not
    sink a detect run."""
    a = tmp_path / "a.jpg"
    a.write_bytes(b"not a jpeg")
    got = capture_skew_from_xmp(a, tmp_path / "missing.jpg")
    assert got["dt_s"] is None and got["ground_speed_m_per_s"] is None


# --------------------------------------------------------------------------- #
# the correction, wired into the warp                                          #
# --------------------------------------------------------------------------- #

import numpy as np  # noqa: E402

from ml.inference.solar.thermal.crop_thumbnails import (  # noqa: E402
    capture_skew_offset_px,
    resolve_visible_frame,
    resolve_visible_frame_path,
    warp_visible_to_crop,
)

_BOX = [[300, 240], [300, 270], [340, 270], [340, 240]]


def _frame():
    v = np.zeros((3000, 4000, 3), np.uint8)
    v[1400:1600, 1900:2100] = 255      # a bright patch to move off
    return v


def test_the_warp_MOVES_when_a_skew_is_supplied():
    """The correction has to reach the pixels. A parameter that is accepted and
    ignored looks exactly like one that is applied."""
    a = warp_visible_to_crop(_frame(), _BOX, (512, 640))
    b = warp_visible_to_crop(_frame(), _BOX, (512, 640), skew_px=(-4.0, 96.0))
    assert a is not None and b is not None
    assert float(a.mean()) != float(b.mean())


def test_NO_skew_leaves_the_mapping_exactly_as_it_was():
    """⚠️ The fail-safe direction. A frame whose XMP cannot be read must
    get today's behaviour, not a correction assembled from defaults — and a
    caller that could not measure the skew must not get to act as though it
    measured zero."""
    a = warp_visible_to_crop(_frame(), _BOX, (512, 640))
    b = warp_visible_to_crop(_frame(), _BOX, (512, 640), skew_px=None)
    assert np.array_equal(a, b)


def test_the_offset_vector_points_ALONG_TRACK_with_dy_POSITIVE():
    """🔴 THE SIGN, WHICH WAS MEASURED RATHER THAN DERIVED. A sign error
    here doubles the offset instead of removing it.

    Measured on block 087 sortie 3, 75 frames clearing the offset instrument's
    guards: dy p50 **+96.0 px, positive on 75 of 75**; dx p50 −4.0 (sd 10.0)
    against a 4.4° crab between course and gimbal yaw.
    """
    import math

    import ml.inference.solar.thermal.crop_thumbnails as CT

    def fake(_t, _v):
        return {"dt_s": 0.1495, "ground_speed_m_per_s": 4.34,
                "gimbal_yaw_deg": "-107.8", "crab_rad": math.radians(4.4)}

    real = CT.capture_skew_from_xmp
    CT.capture_skew_from_xmp = fake
    try:
        dx, dy = CT.capture_skew_offset_px("t", "v", 0.0302)
    finally:
        CT.capture_skew_from_xmp = real
    assert dy > 0, "dy must be POSITIVE — 75 of 75 measured frames were"
    # 84 px at the RAW GSD (3.02 cm/px). Production applies the site's
    # `gsd_calibration = 0.894` inside `rjpeg.py`, so the value that actually
    # reaches this function is 2.696 cm/px and the prediction is 94 px against
    # a measured 96. Both are asserted, because confusing the two is exactly
    # the mistake that produced a false "the GSD is unresolved" caveat.
    assert dy == pytest.approx(84.4, rel=0.05)
    assert -20 < dx < 0, "cross-track is small and negative at a +4.4 deg crab"
    assert abs(dx) < 0.2 * dy, "the cross-track term must not dominate"


def test_the_CALIBRATED_gsd_is_what_production_passes_and_it_predicts_96():
    """✅ The GSD was settled by the owner's tape measure on 2026-08-30
    (nameplate 2008x1002 mm, tape 1001.7x2006.6 mm, agreeing to 1.4 mm), and
    `rjpeg.py` applies `gsd_calibration` at the single point the GSD is
    produced. 3.02 cm/px is the RAW value; production sees 2.696.

    A scratch harness that calls `extract_frame` with a bare
    `RJPEGExtractionParams()` gets the raw number and silently understates the
    correction -- which is how a false "~11% unresolved GSD" caveat got written
    into this module.
    """
    import math

    import ml.inference.solar.thermal.crop_thumbnails as CT

    def fake(_t, _v):
        return {"dt_s": 0.1495, "ground_speed_m_per_s": 4.34,
                "gimbal_yaw_deg": "-107.8", "crab_rad": math.radians(4.4)}

    real = CT.capture_skew_from_xmp
    CT.capture_skew_from_xmp = fake
    try:
        _, dy = CT.capture_skew_offset_px("t", "v", 0.0302 * 0.894)
    finally:
        CT.capture_skew_from_xmp = real
    assert dy == pytest.approx(94.0, rel=0.05), (
        "the calibrated GSD must predict ~94 px against a measured 96")


@pytest.mark.parametrize("gsd", [None, 0.0, -1.0])
def test_a_missing_or_absurd_gsd_yields_no_correction(gsd):
    assert capture_skew_offset_px("t", "v", gsd) is None


def test_the_visible_SIBLING_PATH_survives_alongside_the_array(tmp_path):
    """🔑 Why the skew went unnoticed for weeks: it is a DIFFERENCE
    BETWEEN TWO FILES, and `resolve_visible_frame` returned only the decoded
    array — the path of the second file was dropped on the floor, so no
    instrument in this arc ever held both."""
    t = tmp_path / "DJI_0001_T.JPG"
    v = tmp_path / "DJI_0001_V.JPG"
    t.write_bytes(b"x")
    v.write_bytes(b"y")
    got = resolve_visible_frame_path({"raw_paths": [str(t)]})
    assert got is not None
    assert got[0] == t and got[1] == v


@pytest.mark.parametrize("name", ["DJI_0003_T.jpg", "DJI_0004_t.JPG"])
def test_the_ARRAY_resolver_never_returns_the_THERMAL_as_its_own_sibling(
        tmp_path, name):
    """🔴 The guard above lived in `resolve_visible_frame_path` and was
    never back-ported to `resolve_visible_frame`, which is the one `detect`
    actually calls for the RGB crop.

    `str.replace` on a case that does not match is a NO-OP, and the entry test
    matches on `.upper()` — so a `_T.jpg` path fell through every pattern and
    the candidate came back as the thermal file itself. It exists, so it was
    opened and returned. Every RGB gate would then run on a false-colour render
    of the thermal image it is meant to be independent of, and `is_ground_crop`
    would be asked whether a thermal palette looks like tan desert.

    Parametrised over both mixed cases because the entry test admits both.
    """
    import cv2
    import numpy as np

    t = tmp_path / name
    cv2.imwrite(str(t), np.full((8, 8, 3), 40, np.uint8))
    assert t.is_file(), "the thermal file must exist, or this cannot fail"
    assert resolve_visible_frame({"raw_paths": [str(t)]}) is None


def test_no_visible_sibling_yields_None_not_a_guess(tmp_path):
    t = tmp_path / "DJI_0002_T.JPG"
    t.write_bytes(b"x")
    assert resolve_visible_frame_path({"raw_paths": [str(t)]}) is None
    assert resolve_visible_frame_path({}) is None
