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

GSD_RGB = 0.02716 / 3.94


def test_the_measured_block_087_case_reproduces():
    """The number this whole finding rests on: 150 ms at 4.34 m/s is ~94
    visible px, i.e. ~24 thermal px — the size of the offset."""
    px = thermal_visible_capture_skew_px(0.1495, 4.34, GSD_RGB)
    assert px == pytest.approx(94.0, abs=1.5)
    assert px / 3.94 == pytest.approx(23.9, abs=0.5)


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
