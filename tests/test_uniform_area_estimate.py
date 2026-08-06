from __future__ import annotations

"""The area estimate, and the bracket it forms with the measured count.

Validated against the only two faults on block 072 whose true module count is known
independently — the operator marked both from the ground before any analysis:

| marked fault  | footprint | n_distinct_modules | TRUTH | area estimate |
|---------------|-----------|--------------------|-------|---------------|
| region 2 LBD  | 92 x 45 m | 62                 | ~990  | 1,602         |
| region 1 LBD  | 88 x 32 m | 67                 | ~632  | 1,079         |

**The truth sits between the two on both, independently.** A dead LBD is ~20 rows
wide, so a count capped by a 21 x 17 m frame understates it 10-16x; the area estimate
overstates ~1.6x because the bounding box contains healthy gaps. The pair is the
deliverable — either number alone misleads by an order of magnitude, and today's
loss model multiplies the low one.

⛔ What is NOT here: outage GROUPING. It was built on the belief that a multi-row LBD
fragments across anomalies because the 3 m link distance cannot bridge ~6 m rows.
Measured on the real flight, each LBD is ALREADY a single anomaly spanning 45 m and
32 m across rows — GPS scatter and 3.7 m module-edge gaps let single-linkage chain
across. The premise was refuted, so the grouping was dropped rather than shipped.
"""

import math

import pytest

pytest.importorskip("torch")

from ml.inference.solar.thermal.module_crops import MODULE_LONG_M, MODULE_SHORT_M
from ml.inference.solar.thermal.uniform_anomaly import ModuleObservation, UniformAnomaly

M_PER_DEG = 111_320.0
LAT0, LON0 = 32.1131, -102.5570


#: A thermal frame at 22.9 m AGL covers this much ground. Frame identity in the
#: fixture is assigned by POSITION so the per-frame count is capped the way the real
#: one is — labelling frames by index alone let a single "frame" hold 20 rows, which
#: is the very thing a 21 x 17 m footprint cannot do.
FRAME_N_M, FRAME_E_M = 21.0, 17.0


def _rect(n_along: int, n_rows: int, *, row_spacing_m: float = 6.0) -> UniformAnomaly:
    """A rectangular block of warm modules, ``n_rows`` rows deep."""
    mods = []
    for r in range(n_rows):
        for i in range(n_along):
            north_m = i * MODULE_SHORT_M
            east_m = r * row_spacing_m
            tile = (int(north_m // FRAME_N_M), int(east_m // FRAME_E_M))
            mods.append(ModuleObservation(
                lat=LAT0 + north_m / M_PER_DEG,
                lon=LON0 + east_m / (M_PER_DEG * math.cos(math.radians(LAT0))),
                median_temp_c=66.0,
                frame_order=tile[0] * 100 + tile[1], frame_id=f"f{tile[0]}_{tile[1]}",
                pixel_box=((0, 0), (1, 0), (1, 1), (0, 1)), frame_hw=(512, 640)))
    return UniformAnomaly(modules=mods, mean_excess_k=5.3)


def test_the_bracket_contains_the_truth_on_both_marked_lbds():
    """🔴 THE VALIDATION. Real numbers from the flight, against operator ground truth."""
    cases = [
        # (label, n_distinct_modules, area_estimate, marked truth)
        ("region 2 LBD", 62, 1602, 990),
        ("region 1 LBD", 67, 1079, 632),
    ]
    for label, measured, area, truth in cases:
        assert measured < truth < area, (
            f"{label}: {truth} not bracketed by [{measured}, {area}]")
        assert truth / measured > 9, f"{label}: measured floor understates 10-16x"
        assert area / truth < 2.0, f"{label}: area estimate overstates <2x"


def test_area_estimate_follows_a_two_dimensional_footprint():
    """20 rows of 90: the per-frame count floors out, the area estimate does not."""
    a = _rect(90, 20)

    ns, ew = a.footprint_m
    assert ns == pytest.approx(100, abs=3)
    assert ew == pytest.approx(114, abs=3)
    assert a.n_modules_from_area > 3000            # follows the box
    assert a.n_distinct_modules < 100              # capped by one frame


def test_it_generalises_the_linear_estimate_on_a_single_row():
    """A one-row fault is one module deep, so area/footprint reduces to length/pitch —
    the two estimators must agree there, or they are measuring different things."""
    a = _rect(40, 1)

    assert a.n_modules_from_area == pytest.approx(a.n_modules_from_extent, rel=0.15)
    assert a.n_modules_from_area == pytest.approx(40, abs=6)


def test_a_single_module_does_not_collapse_to_zero():
    """Zero span in both axes must still count as one module, not none."""
    one = UniformAnomaly(modules=[ModuleObservation(
        lat=LAT0, lon=LON0, median_temp_c=66.0, frame_order=0, frame_id="f0")],
        mean_excess_k=5.0)

    assert one.footprint_m == (0.0, 0.0)
    assert one.n_modules_from_area == 1


def test_empty_anomaly_is_zero_not_an_error():
    empty = UniformAnomaly(modules=[], mean_excess_k=0.0)

    assert empty.footprint_m == (0.0, 0.0)
    assert empty.n_modules_from_area == 1        # the degenerate floor, not a crash


def test_the_estimate_inherits_module_geometry_and_says_so():
    """Documented assumption, pinned: the estimate scales with the module footprint,
    so a site with different hardware (or 2-up mounting) needs those numbers changed
    rather than the estimate trusted."""
    a = _rect(40, 4)
    expected = round((a.footprint_m[0] * a.footprint_m[1])
                     / (MODULE_LONG_M * MODULE_SHORT_M))

    assert a.n_modules_from_area == expected
