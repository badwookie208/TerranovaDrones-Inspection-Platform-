"""The module catalogue: dimensions from a datasheet, not from an inference.

🔴 WHY. `module_width_m` carried 1.13 m for block 087 against a real 1.002 m —
12.8% wrong for six weeks — because it was inferred from that site's own
imagery, whose GSD was ~11% high. It was even "confirmed" once, by an RGB
cross-check that shared the same error. What settled it was the model number on
the back of a panel.

These tests pin the two properties that make the catalogue safe: a site that
does not use it behaves EXACTLY as before, and a site that contradicts it is
refused rather than quietly resolved.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.module_profiles import (
    DIMS_AGREEMENT_TOLERANCE_M,
    ModuleProfile,
    ModuleProfileConflict,
    find_catalog_root,
    get_profile_by_model,
    load_profiles,
    resolve_module_dims,
)

ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------
# 1. the shipped catalogue
# --------------------------------------------------------------------------
def test_the_shipped_catalogue_carries_the_block_087_module():
    profiles = load_profiles(ROOT)
    p = get_profile_by_model("JKM405M-72HL-V", profiles)
    assert p is not None, "the module measured on 2026-08-30 is not in the catalogue"
    # Datasheet: "Dimension 2008x1002x40(mm)".
    assert p.width_m == pytest.approx(1.002)
    assert p.length_m == pytest.approx(2.008)
    assert p.dimensions_source == "datasheet"


@pytest.mark.parametrize("typed", ["JKM405M-72HL-V", "jkm405m-72hl-v",
                                   "  JKM405M-72HL-V  "])
def test_lookup_tolerates_how_an_operator_types_it(typed):
    """It is read off a sticker, often in the field."""
    assert get_profile_by_model(typed, load_profiles(ROOT)) is not None


def test_an_absent_model_is_none_not_a_guess():
    assert get_profile_by_model("NOT-A-REAL-MODEL", load_profiles(ROOT)) is None
    assert get_profile_by_model("", load_profiles(ROOT)) is None


# --------------------------------------------------------------------------
# 2. back-compat — the property that makes this safe to land
# --------------------------------------------------------------------------
def test_a_site_without_a_model_resolves_exactly_as_before():
    """No module_model -> the explicit dims, unchanged. Every existing site."""
    assert resolve_module_dims(
        {"module_width_m": 1.13, "module_length_m": 2.28}) == (1.13, 2.28)
    assert resolve_module_dims({}) is None
    assert resolve_module_dims(None) is None


@pytest.mark.parametrize("bad", [
    {"module_width_m": True, "module_length_m": 2.28},   # TOML true is an int
    {"module_width_m": 0, "module_length_m": 2.28},
    {"module_width_m": -1.0, "module_length_m": 2.28},
    {"module_width_m": "1.13", "module_length_m": 2.28},
    {"module_width_m": 1.13},
])
def test_unusable_explicit_dims_are_none_not_partially_applied(bad):
    assert resolve_module_dims(bad) is None


# --------------------------------------------------------------------------
# 3. the contradiction rule
# --------------------------------------------------------------------------
def test_a_model_alone_takes_the_datasheet_dimensions():
    assert resolve_module_dims(
        {"module_model": "JKM405M-72HL-V"}) == (1.002, 2.008)


def test_a_model_that_AGREES_with_explicit_dims_resolves():
    assert resolve_module_dims({
        "module_model": "JKM405M-72HL-V",
        "module_width_m": 1.002, "module_length_m": 2.008,
    }) == (1.002, 2.008)


def test_a_model_that_CONTRADICTS_explicit_dims_RAISES():
    """⭐ The load-bearing one.

    These dimensions set the pitch that produces module_id, which 1,425
    adjudications join through. Silently preferring either source would
    re-point labels onto different glass and report success. A 0.088% change
    already re-indexed a frame; this is a 12.8% one.
    """
    with pytest.raises(ModuleProfileConflict) as exc:
        resolve_module_dims({
            "module_model": "JKM405M-72HL-V",
            "module_width_m": 1.13, "module_length_m": 2.28,
        })
    msg = str(exc.value)
    assert "JKM405M-72HL-V" in msg
    assert "1.0020" in msg and "1.1300" in msg, (
        "the error must carry BOTH readings, or the operator has to go "
        "looking for the one it did not name")


def test_the_conflict_tolerance_admits_rounding_and_refuses_a_real_change():
    """A millimetre is datasheet rounding. Two is not — 2.278 vs 2.28 was
    measured to re-index modules on 1 of 60 frames."""
    just_inside = 2.008 + DIMS_AGREEMENT_TOLERANCE_M * 0.5
    assert resolve_module_dims({
        "module_model": "JKM405M-72HL-V",
        "module_width_m": 1.002, "module_length_m": just_inside,
    }) == (1.002, 2.008)

    with pytest.raises(ModuleProfileConflict):
        resolve_module_dims({
            "module_model": "JKM405M-72HL-V",
            "module_width_m": 1.002, "module_length_m": 2.008 + 0.002,
        })


def test_an_UNKNOWN_model_falls_back_and_does_not_raise():
    """An incomplete catalogue is not a contradiction. The run continues on the
    site's own dimensions — but it warns, because a silently ignored model
    number would let an operator believe a datasheet was in use."""
    assert resolve_module_dims({
        "module_model": "SOME-UNLISTED-MODULE",
        "module_width_m": 1.13, "module_length_m": 2.28,
    }) == (1.13, 2.28)
    assert resolve_module_dims({"module_model": "SOME-UNLISTED-MODULE"}) is None


# --------------------------------------------------------------------------
# 4. a corrupt catalogue must not stop an inspection
# --------------------------------------------------------------------------
def test_a_missing_or_broken_catalogue_degrades_to_empty(tmp_path):
    assert load_profiles(tmp_path) == []          # no config/ at all

    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "module_profiles.toml").write_text("this is not valid toml [[[",
                                              encoding="utf-8")
    assert load_profiles(tmp_path) == []

    (cfg / "module_profiles.toml").write_text('title = "wrong shape"',
                                              encoding="utf-8")
    assert load_profiles(tmp_path) == []


def test_one_bad_row_does_not_drop_the_others(tmp_path):
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "module_profiles.toml").write_text(
        '[[module]]\nmodel = ""\nwidth_m = 1.0\nlength_m = 2.0\n'
        '[[module]]\nmodel = "NO-DIMS"\n'
        '[[module]]\nmodel = "GOOD"\nmake = "X"\nwidth_m = 1.0\nlength_m = 2.0\n',
        encoding="utf-8")
    got = load_profiles(tmp_path)
    assert [p.model for p in got] == ["GOOD"]


def test_find_catalog_root_locates_the_shipped_catalogue():
    assert find_catalog_root(None) is not None
    assert (find_catalog_root(None) / "config" / "module_profiles.toml").is_file()


# --------------------------------------------------------------------------
# 5. a mistyped cell size is caught by its own arithmetic
# --------------------------------------------------------------------------
def test_the_cell_grid_guard_catches_the_182_vs_166_error():
    """⭐ The exact mistake made on 2026-08-28: an M6 module's grid read as M10.

    6 x 182 = 1092 mm of cells inside a 1002 mm frame is 90 mm of overhang,
    which is impossible and is arithmetic anyone can check.
    """
    right = ModuleProfile(model="m", make="x", width_m=1.002, length_m=2.008,
                          cells_across=6, cell_mm=166.0)
    wrong = ModuleProfile(model="m", make="x", width_m=1.002, length_m=2.008,
                          cells_across=6, cell_mm=182.0)
    assert right.cell_geometry_is_consistent()
    assert not wrong.cell_geometry_is_consistent()


def test_an_absent_cell_grid_is_not_a_wrong_one():
    """Refusing an entry for carrying less detail would push operators toward
    omitting the field, which is worse."""
    assert ModuleProfile(model="m", make="x", width_m=1.0, length_m=2.0,
                         ).cell_geometry_is_consistent()


def test_the_shipped_catalogue_is_internally_consistent():
    """Every shipped row must survive its own guard — otherwise the guard is
    describing a rule the data does not follow."""
    for p in load_profiles(ROOT):
        assert p.cell_geometry_is_consistent(), (
            f"{p.model}: {p.cells_across} x {p.cell_mm} mm does not fit "
            f"{p.width_m * 1000:.0f} mm")
