from __future__ import annotations

"""Two independent module counts, reported as a pair, because each fails on a shape
the other survives.

* ``n_distinct_modules`` — the largest number resolved in any ONE frame. Exact and
  GPS-free, but a frame covers ~21 x 17 m, so it floors out on a fault LONGER than
  a frame.
* ``n_modules_from_extent`` — ``extent_m / MODULE_SHORT_M``. Follows a fault of any
  length, but it is LINEAR, so it misses the extra rows of a fault that is WIDE.

Block 072's 11 reported outages are the fixture below: they agree to **1% in
aggregate** (334 vs 339) while spanning **0.33x to 1.54x** per cluster. That aggregate
number has been quoted in ``uniform_anomaly``'s own docstring as validation since it
was written — and it is cancellation between two opposite errors, not accuracy. These
tests exist so nobody collapses the pair back into one number on the strength of it.
"""

import pytest

pytest.importorskip("torch")

from ml.inference.solar.thermal.module_crops import MODULE_SHORT_M
from ml.inference.solar.thermal.uniform_anomaly import ModuleObservation, UniformAnomaly

M_PER_DEG = 111_320.0
LAT0, LON0 = 32.1131, -102.5570


def _line(n_modules: int, n_frames: int = 1, pitch_m: float = MODULE_SHORT_M):
    """``n_modules`` in a straight row, split across ``n_frames`` frames."""
    mods = []
    for i in range(n_modules):
        mods.append(ModuleObservation(
            lat=LAT0 + (i * pitch_m) / M_PER_DEG, lon=LON0,
            median_temp_c=60.0, frame_order=i % n_frames,
            frame_id=f"f{i % n_frames}",
            pixel_box=((0, 0), (1, 0), (1, 1), (0, 1)), frame_hw=(512, 640)))
    return UniformAnomaly(modules=mods, mean_excess_k=6.0)


def test_a_fault_longer_than_a_frame_floors_the_per_frame_count():
    """The failure mode of counting inside one frame: 40 modules spread over 8 frames
    resolve at most 5 per frame, while the extent still measures the real length."""
    a = _line(40, n_frames=8)

    assert a.n_distinct_modules == 5              # capped by frame coverage
    assert a.n_modules_from_extent == pytest.approx(39, abs=1)
    assert a.module_count_is_ambiguous is True


def test_a_fault_inside_one_frame_agrees_with_itself():
    a = _line(18, n_frames=1)

    assert a.n_distinct_modules == 18
    assert a.n_modules_from_extent == pytest.approx(17, abs=1)
    assert a.module_count_is_ambiguous is False   # within 1.5x


def test_the_extent_estimate_misses_extra_rows():
    """The OPPOSITE failure: a wide, short fault. Three rows of 6 modules sit inside
    one frame, so the per-frame count sees all 18 while the linear extent measures
    only the diagonal — the shape that makes block 072's outage 1 read 70 vs 23."""
    mods = []
    for row in range(3):
        for i in range(6):
            mods.append(ModuleObservation(
                lat=LAT0 + (i * MODULE_SHORT_M) / M_PER_DEG,
                lon=LON0 + (row * 6.0) / M_PER_DEG,     # 6 m row spacing
                median_temp_c=60.0, frame_order=0, frame_id="f0",
                pixel_box=((0, 0), (1, 0), (1, 1), (0, 1)), frame_hw=(512, 640)))
    a = UniformAnomaly(modules=mods, mean_excess_k=6.0)

    assert a.n_distinct_modules == 18
    assert a.n_modules_from_extent < 18           # linear measure, misses the rows


def test_block072_ratios_are_reproduced_and_the_aggregate_hides_them():
    """🔴 The regression fixture. Real reported outages: (per-frame, extent_m).

    If someone later 'simplifies' to whichever number looks tidier, this is the
    evidence that the aggregate agreement they will cite is two opposite errors
    cancelling.
    """
    measured = [(70, 26), (67, 91), (62, 101), (20, 29), (19, 33), (18, 19),
                (18, 19), (18, 21), (16, 17), (15, 17), (11, 10)]

    ratios = [(e / MODULE_SHORT_M) / n for n, e in measured]
    assert min(ratios) < 0.4, "outage 1 is multi-row: linear estimate undercounts 3x"
    assert max(ratios) > 1.5, "outage 5 is long and thin: per-frame count undercounts"

    total_frame = sum(n for n, _ in measured)
    total_extent = sum(e / MODULE_SHORT_M for _, e in measured)
    assert abs(total_extent / total_frame - 1.0) < 0.05, (
        "the aggregate agrees to ~1% — which is precisely why it must not be used "
        "to justify dropping one of the two counts")


def test_ambiguity_flag_is_symmetric():
    """Disagreement matters whichever number is larger."""
    long_thin = _line(40, n_frames=8)
    assert long_thin.n_distinct_modules < long_thin.n_modules_from_extent
    assert long_thin.module_count_is_ambiguous is True

    # The reverse case: the same modules, with the extent forced small.
    a = _line(18, n_frames=1)

    class _Squashed(UniformAnomaly):
        @property
        def extent_m(self):
            return 1.0
    squashed = _Squashed(modules=a.modules, mean_excess_k=6.0)
    assert squashed.n_distinct_modules > squashed.n_modules_from_extent
    assert squashed.module_count_is_ambiguous is True


def test_an_empty_or_degenerate_group_does_not_claim_ambiguity():
    empty = UniformAnomaly(modules=[], mean_excess_k=0.0)

    assert empty.n_modules_from_extent == 0
    assert empty.module_count_is_ambiguous is False
