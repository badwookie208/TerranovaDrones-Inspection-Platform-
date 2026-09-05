"""A bracket max must be bounded by hardware, not by bounding-box area.

`affected_module_count_max` is derived from the finding's polygon area, which is
bounded by nothing physical. Measured on block 072: four findings on the SAME
two circuits carried maxima of 212 / 1620 / 1081 / 181 — and 1620 and 1081
exceed the entire module count of the circuit they sit on. The as-built says
12A072_LBD06 holds 588 modules; a fault on it cannot affect 1620, because there
is no more hardware there to lose.
"""
from __future__ import annotations

import pytest

from tnv.lbd_zones import AMBIGUITY_BAND_M, LbdZone, circuit_module_ceiling


def _z(name, modules, lat_c, lon_c, half_lat=0.00045, half_lon=0.00018):
    return LbdZone(name=name, strings=21, modules=modules, trackers=7,
                   landing=17, trench="T2", lat_c=lat_c, lon_c=lon_c,
                   lat_south=lat_c - half_lat, lat_north=lat_c + half_lat,
                   lon_west=lon_c - half_lon, lon_east=lon_c + half_lon)


def test_a_ceiling_is_returned_for_a_position_on_a_circuit():
    z = [_z("A", 588, 32.0, -102.0)]
    c, basis = circuit_module_ceiling(32.0, -102.0, z)
    assert c == 588 and basis == "inside"


def test_no_topology_gives_no_ceiling_not_a_zero():
    """⚠️ None means UNKNOWN. A 0 would silently zero every bracket."""
    c, basis = circuit_module_ceiling(32.0, -102.0, [])
    assert c is None and basis == "no_data"


def test_off_plan_gives_no_ceiling():
    c, _ = circuit_module_ceiling(33.0, -103.0, [_z("A", 588, 32.0, -102.0)])
    assert c is None


def test_an_ambiguous_position_errs_HIGH_over_the_contenders():
    """🔴 A ceiling that errs low stops being a ceiling. When two circuits are
    both in contention the bound must be the larger of them."""
    small = _z("SMALL", 588, 32.0, -102.0)
    big = _z("BIG", 672, 32.0, -102.0 + 0.00036)   # abutting to the east
    c, basis = circuit_module_ceiling(32.0, -102.0 + 0.00017, [small, big])
    assert basis != "inside"
    assert c == 672, "the ceiling took the nearest zone instead of the largest"


def test_the_real_block_072_circuits_bound_the_impossible_maxima():
    """The two findings that carried 1620 and 1081 sit on circuits of 588."""
    from tnv.lbd_zones import load_zones
    z = load_zones("sites/permian-block072-2026-07-31")
    if not z:
        pytest.skip("as-built topology not on this machine (sites/ is gitignored)")
    for lat, lon in ((32.113356, -102.556144), (32.113148, -102.557027)):
        c, _ = circuit_module_ceiling(lat, lon, z)
        assert c is not None and c < 1081, "no bound applied where one exists"


def test_analyze_only_ever_lowers_a_bracket():
    """A circuit ceiling must never RAISE a max — that would invent modules the
    imagery never saw. Asserted on the source, since the alternative is a
    full-pipeline fixture."""
    import ast as _ast
    import importlib
    import inspect
    mod = importlib.import_module("tnv.analyze")
    tree = _ast.parse(inspect.getsource(mod))
    fn = next(n for n in _ast.walk(tree)
              if isinstance(n, _ast.FunctionDef)
              and n.name == "_apply_circuit_ceiling")
    src = _ast.unparse(fn)
    assert "ceiling < cur" in src, (
        "_apply_circuit_ceiling does not guard that it only lowers")
