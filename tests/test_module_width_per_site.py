from __future__ import annotations

"""Per-site module width: site.toml [array].module_width_m overriding the
platform global.

`tnv.cluster.MODULE_WIDTH_M = 1.13` came from the IRSAD hand-labelled polygons —
a DIFFERENT site — and every customer site silently inherited it as the floor for
cluster tolerance, count stability and YoY matching. These pin that a site can
now state its own, that a site which does NOT is unaffected, and that a nonsense
value is refused rather than passed through.
"""

import json
import math

import pytest

from tnv.cluster import (
    MODULE_WIDTH_M,
    RTK_TOLERANCE_ACCURACY_MULTIPLIER,
    derive_spatial_tolerance_m,
    derive_yoy_tolerance_m,
    read_module_width_m,
    yoy_tolerance_for_pair,
)


def _site(tmp_path, body: str, name: str = "s", rtk: bool = False):
    d = tmp_path / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "site.toml").write_text(body, encoding="utf-8")
    if rtk:
        # Without this the pair falls to NO_RTK_SPATIAL_TOLERANCE_M and the
        # quadrature (2.83 m) swamps any plausible module width, so the floor
        # never binds and the test cannot see which width was chosen.
        (d / "analysis").mkdir(exist_ok=True)
        (d / "analysis" / "detect_summary.json").write_text(json.dumps({"rtk": {
            "status": "rtk", "aggregate_horizontal_accuracy_m": 0.02,
            "accuracy_sample_count": 10, "pose_count": 100}}), encoding="utf-8")
    return d


_RTK = {"status": "rtk", "aggregate_horizontal_accuracy_m": 0.02,
        "accuracy_sample_count": 10, "pose_count": 100}


# --------------------------------------------------------------------------
# The reader
# --------------------------------------------------------------------------

def test_a_site_can_state_its_own_module_width(tmp_path):
    d = _site(tmp_path, '[site]\nshort_id="s"\n[array]\nmodule_width_m = 1.98\n')
    assert read_module_width_m(d) == pytest.approx(1.98)


def test_a_site_without_the_array_section_returns_None(tmp_path):
    """None, not MODULE_WIDTH_M — the caller decides the fallback, so absence
    stays distinguishable from a site that happens to state 1.13."""
    d = _site(tmp_path, '[site]\nshort_id="s"\n')
    assert read_module_width_m(d) is None


def test_a_missing_site_toml_returns_None(tmp_path):
    assert read_module_width_m(tmp_path / "nope") is None


def test_malformed_toml_returns_None_rather_than_raising(tmp_path):
    d = _site(tmp_path, "[site\nthis is not toml")
    assert read_module_width_m(d) is None


@pytest.mark.parametrize("value", [99.0, 0.0, -1.0, 0.01, 8.5])
def test_an_implausible_width_is_REFUSED(tmp_path, value):
    """🔴 A width of 0 collapses the tolerance floor and merges every detection
    in a frame into one cluster; a width of 99 merges a whole row. Both are more
    damaging than the default, so a nonsense entry is treated as no entry.

    ⚠️ This path RAISED NameError when first written (the module had no logger)
    — a crash reachable only from a typo'd site.toml in the field, in a function
    whose contract is never-raises.
    """
    d = _site(tmp_path, f'[site]\nshort_id="s"\n[array]\nmodule_width_m = {value}\n')
    assert read_module_width_m(d) is None


def test_a_boolean_is_not_a_width(tmp_path):
    """TOML `true` is an int in Python. Without the bool check it would pass the
    isinstance test and become a 1.0 m module."""
    d = _site(tmp_path, '[site]\nshort_id="s"\n[array]\nmodule_width_m = true\n')
    assert read_module_width_m(d) is None


# --------------------------------------------------------------------------
# Threading it through the tolerances
# --------------------------------------------------------------------------

def test_omitting_the_width_reproduces_the_platform_default_EXACTLY():
    """🔑 The regression guard for every existing site. None must be
    indistinguishable from passing the global."""
    a = derive_spatial_tolerance_m(_RTK, None)
    b = derive_spatial_tolerance_m(_RTK, MODULE_WIDTH_M)
    assert a[0] == b[0]
    assert a[1] == b[1]


def test_a_wider_module_raises_the_tolerance_floor():
    """The floor exists so two detections on the SAME module still merge. A site
    with wider modules needs a wider floor or it splits one defect into two."""
    narrow, _ = derive_spatial_tolerance_m(_RTK, 1.13)
    wide, _ = derive_spatial_tolerance_m(_RTK, 2.40)
    assert narrow == pytest.approx(1.13)
    assert wide == pytest.approx(2.40)
    assert wide > narrow


def test_the_width_does_not_override_a_LARGER_accuracy_derived_tolerance():
    """The width is a FLOOR, not a setting. A poor RTK fix must still widen the
    tolerance beyond it."""
    rtk = dict(_RTK, aggregate_horizontal_accuracy_m=3.0)
    tol, _ = derive_spatial_tolerance_m(rtk, 1.13)
    assert tol == pytest.approx(RTK_TOLERANCE_ACCURACY_MULTIPLIER * 3.0)
    assert tol > 1.13


def test_the_basis_dict_carries_the_resolved_width():
    """count_stability floors its band with this rather than re-reading site.toml,
    so the band and the tolerance it brackets cannot be floored differently."""
    _, basis = derive_spatial_tolerance_m(_RTK, 2.40)
    assert basis["module_width_m"] == pytest.approx(2.40)
    _, default_basis = derive_spatial_tolerance_m(_RTK, None)
    assert default_basis["module_width_m"] == pytest.approx(MODULE_WIDTH_M)


def test_the_yoy_floor_uses_the_site_width():
    combined, _ = derive_yoy_tolerance_m(_RTK, _RTK, 2.40)
    # max -> both legs floor at 2.40 -> quadrature 3.39;
    # min -> 1.13 legs -> 1.60. Without the RTK summaries above both
    # collapse to the no-RTK quadrature 2.83 and the test sees nothing.
    assert combined == pytest.approx(math.sqrt(2) * 2.40, rel=1e-3)


def test_a_yoy_pair_that_DISAGREES_takes_the_larger(tmp_path):
    """Under-flooring merges two real modules into one finding — the damaging
    direction — so a disagreement resolves upward, not by averaging."""
    cur = _site(tmp_path, '[site]\nshort_id="a"\n[array]\nmodule_width_m = 1.13\n', "cur", rtk=True)
    pri = _site(tmp_path, '[site]\nshort_id="b"\n[array]\nmodule_width_m = 2.40\n', "pri", rtk=True)
    combined, _ = yoy_tolerance_for_pair(cur, pri)
    # max -> both legs floor at 2.40 -> quadrature 3.39;
    # min -> 1.13 legs -> 1.60. Without the RTK summaries above both
    # collapse to the no-RTK quadrature 2.83 and the test sees nothing.
    assert combined == pytest.approx(math.sqrt(2) * 2.40, rel=1e-3)


# --------------------------------------------------------------------------
# count_stability's band
# --------------------------------------------------------------------------

def test_count_stability_floors_its_band_at_the_SITE_width():
    from tnv.count_stability import derive_tolerance_band_m

    basis = {"rtk_status": "rtk", "aggregate_horizontal_accuracy_m": 5.0,
             "module_width_m": 2.40}
    lo, _hi, _label = derive_tolerance_band_m(2.5, basis)
    assert lo == pytest.approx(2.40), "the site width must be the floor"


def test_count_stability_falls_back_when_the_basis_has_no_width():
    from tnv.count_stability import derive_tolerance_band_m

    lo, _hi, _ = derive_tolerance_band_m(2.5, {"rtk_status": "rtk",
                                         "aggregate_horizontal_accuracy_m": 5.0})
    assert lo == pytest.approx(MODULE_WIDTH_M)
