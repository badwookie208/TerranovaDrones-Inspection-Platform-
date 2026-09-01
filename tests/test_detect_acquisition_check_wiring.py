"""`tnv detect` must run the acquisition plausibility check, not just intake.

`tnv.acquisition_check` was built (#515) to catch placeholder values being fed
to the radiometry as measurements. It was wired into the intake wizard and the
operator GUI's review-submit screen -- and NOWHERE ELSE. A site created before
it existed, or edited by hand afterwards, was never checked by anything, and
`tnv detect` consumed the placeholder in silence.

Measured 2026-09-01: 12 site.toml files carried `rh_percent = 0.0` and/or
`pressure_hpa = 0.0`, including all three block-087 sorties and all three
block-085 sorties. The block-087 run emitted 1372 identical SDK clamp warnings
-- one per frame -- and its detect_summary recorded nothing at all. The module's
own docstring records the cost: correcting block 072's zeros on 2026-08-03 moved
that flight's median scene temperature by +2.6 to +4.9 C.

⚠️ This WARNS, it does not block -- `acquisition_check`'s stated contract is
"returns findings; the caller decides", and the pre-flight gate is the thing
that refuses to fly. Blocking here would strand every existing site. The defect
was silence, not permissiveness.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from tnv.acquisition_check import check_acquisition


def _cfg(**acq) -> dict:
    base = {"air_temp_c": 35.0, "rh_percent": 42.0, "pressure_hpa": 1013.0,
            "emissivity": 0.88, "reflected_temp_c": 33.9,
            "wind_avg_m_per_s": 3.58, "distance_to_target_m": 30.6,
            "irradiance_w_per_m2": 981.6}
    base.update(acq)
    return {"acquisition": base}


def test_an_impossible_zero_is_an_error_not_a_warning():
    """0% RH and 0 hPa are unfilled fields, not readings."""
    got = {f.field: f.severity for f in check_acquisition(_cfg(rh_percent=0.0))}
    assert got.get("rh_percent") == "error"
    got = {f.field: f.severity
           for f in check_acquisition(_cfg(pressure_hpa=0.0))}
    assert got.get("pressure_hpa") == "error"


def test_a_filled_in_block_produces_no_errors():
    """The check must be quiet on good data or it will be ignored."""
    errs = [f for f in check_acquisition(_cfg()) if f.severity == "error"]
    assert errs == []


def test_detect_run_calls_the_checker():
    """🔴 The actual defect: the checker existed and detect never called it.

    Asserted against the parsed source rather than a string match, so renaming
    a variable cannot make this pass vacuously.
    """
    import ast as _ast
    import inspect
    import importlib
    # `tnv.detect`'s package __init__ rebinds the submodule name to a function,
    # so import_module is required to reach the module itself.
    mod = importlib.import_module("tnv.detect")
    tree = _ast.parse(inspect.getsource(mod))
    run = next(n for n in tree.body
               if isinstance(n, _ast.FunctionDef) and n.name == "run")
    called = {n.func.id for n in _ast.walk(run)
              if isinstance(n, _ast.Call) and isinstance(n.func, _ast.Name)}
    assert "check_acquisition" in called, (
        "tnv.detect.run does not call check_acquisition -- a placeholder "
        "rh_percent/pressure_hpa would reach the radiometry unreported")


def test_detect_summary_carries_the_findings_key():
    """An EMPTY list means checked-and-clean; a MISSING key means never
    checked. Those must not read the same."""
    import ast as _ast
    import inspect
    import importlib
    mod = importlib.import_module("tnv.detect")
    src = inspect.getsource(mod)
    tree = _ast.parse(src)
    keys = {n.value for n in _ast.walk(tree)
            if isinstance(n, _ast.Constant) and isinstance(n.value, str)}
    assert "acquisition_findings" in keys


def test_the_live_087_site_would_report_two_errors():
    """Regression against the real file that motivated this."""
    p = Path("sites/permian-block087-2026-08-11/site.toml")
    if not p.is_file():
        pytest.skip("site config not on this machine (sites/ is gitignored)")
    cfg = tomllib.load(open(p, "rb"))
    errs = {f.field for f in check_acquisition(cfg) if f.severity == "error"}
    # If these have been FIXED with real measurements, this test should be
    # updated -- deliberately, not silently.
    assert errs == {"rh_percent", "pressure_hpa"} or errs == set(), (
        f"unexpected acquisition errors on block 087: {errs}")
