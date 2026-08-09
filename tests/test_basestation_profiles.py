"""RTK base-station profile catalog — the data layer (G8 β1).

Mirrors `tests/test_aircraft_profiles.py`'s concerns where they apply, plus the
two that are specific to this entity:

🔑 A CORRUPT CATALOG MUST NOT STOP AN INSPECTION. Every read path degrades to an
empty list, because returning [] puts the operator back to hand-entry — where
they were before the catalog existed — while raising would block the run.

⚠️ `typical_antenna_height_m` IS A PREFILL, NOT A MEASUREMENT. The real antenna
height is measured at the tripod each setup and recorded per flight (β3). These
tests pin the naming and the 0.0-means-no-prefill contract so a later PR cannot
quietly start treating it as a measured value — which is exactly the defect
class removed from the deliverable in #590/#591 and #571.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.basestation_profiles import (
    MODELS,
    BasestationProfile,
    active_profiles,
    get_profile_by_serial,
    load_profiles,
    resolve_profiles_path,
    save_profiles,
    serial_is_active,
)


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "config" / "basestation_profiles.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# Round trip                                                                   #
# --------------------------------------------------------------------------- #


def test_save_then_load_round_trips_every_field(tmp_path):
    original = [
        BasestationProfile(
            serial="3RTK7X0021884", model="DJI D-RTK 2",
            display_name="Yellow tripod", typical_antenna_height_m=1.8,
            notes="Case B.", decommissioned_at_utc="",
        ),
        BasestationProfile(
            serial="EMLID-RS2-77", model="Emlid Reach RS2",
            decommissioned_at_utc="2026-03-01",
        ),
    ]
    save_profiles(original, tmp_path)
    assert load_profiles(tmp_path) == original


def test_save_preserves_order(tmp_path):
    """Operators curate the picker sequence; insertion order is data."""
    serials = ["C", "A", "B"]
    save_profiles(
        [BasestationProfile(serial=s, model="Other") for s in serials],
        tmp_path,
    )
    assert [p.serial for p in load_profiles(tmp_path)] == serials


def test_save_is_atomic_and_leaves_no_temp_files(tmp_path):
    save_profiles([BasestationProfile(serial="A", model="Other")], tmp_path)
    leftovers = list((tmp_path / "config").glob("*.tmp"))
    assert leftovers == [], leftovers


# --------------------------------------------------------------------------- #
# 🔑 A corrupt catalog degrades; it does not raise                             #
# --------------------------------------------------------------------------- #


def test_a_missing_file_is_an_empty_catalog(tmp_path):
    assert load_profiles(tmp_path) == []


def test_malformed_toml_degrades_to_empty(tmp_path):
    _write(tmp_path, "this is not [ valid toml")
    assert load_profiles(tmp_path) == []


def test_a_wrong_top_level_shape_degrades_to_empty(tmp_path):
    _write(tmp_path, 'basestation = "not a list"\n')
    assert load_profiles(tmp_path) == []


def test_one_corrupt_row_does_not_drop_the_others(tmp_path):
    """⚠️ The point of per-row skipping. A single bad entry must not cost the
    operator their whole catalog mid-job."""
    _write(tmp_path, """
[[basestation]]
serial = "GOOD-1"
model = "DJI D-RTK 2"

[[basestation]]
model = "missing its serial"

[[basestation]]
serial = "GOOD-2"
model = "Emlid Reach RS2"
""")
    assert [p.serial for p in load_profiles(tmp_path)] == ["GOOD-1", "GOOD-2"]


@pytest.mark.parametrize("row", [
    '[[basestation]]\nserial = "X"\n',                    # no model
    '[[basestation]]\nmodel = "DJI D-RTK 2"\n',           # no serial
    '[[basestation]]\nserial = "  "\nmodel = "  "\n',     # whitespace only
])
def test_entries_missing_serial_or_model_are_skipped(tmp_path, row):
    _write(tmp_path, row)
    assert load_profiles(tmp_path) == []


# --------------------------------------------------------------------------- #
# ⚠️ The prefill must stay a prefill                                           #
# --------------------------------------------------------------------------- #


def test_no_antenna_height_means_zero_meaning_NO_PREFILL(tmp_path):
    """0.0 is the "nothing to prefill" sentinel. It must never be written to a
    flight as a measured height — β3's job, pinned here so the contract is
    visible from the data layer."""
    _write(tmp_path, '[[basestation]]\nserial = "X"\nmodel = "Other"\n')
    assert load_profiles(tmp_path)[0].typical_antenna_height_m == 0.0


# ⚠️ Raw TOML values, not derived ones. An earlier version built these by
# repr()-ing Python objects and emitted `= ""n/a""` — invalid TOML. The whole
# FILE then failed to parse and load_profiles returned [], so the test was
# passing or failing on a parse error rather than on the coercion it names.
# The `assert loaded` below is what makes that distinguishable.
@pytest.mark.parametrize("toml_value", [
    '""',           # empty string
    '"n/a"',        # words where a number belongs
    '"tall"',
    '[]',           # an array
    '{ a = 1 }',    # an inline table
])
def test_an_unparseable_height_degrades_to_no_prefill(tmp_path, toml_value):
    _write(tmp_path, f'[[basestation]]\nserial = "X"\nmodel = "Other"\n'
                     f'typical_antenna_height_m = {toml_value}\n')
    loaded = load_profiles(tmp_path)
    assert loaded, (
        "the row was dropped — this test exercises the COERCION, not a parse "
        "failure, and an empty list means it is measuring the wrong thing"
    )
    assert loaded[0].typical_antenna_height_m == 0.0


def test_a_boolean_height_is_not_silently_one_metre(tmp_path):
    """🔴 `float(True)` is 1.0 — a plausible-looking antenna height conjured
    from a typo. Rejected explicitly."""
    _write(tmp_path, '[[basestation]]\nserial = "X"\nmodel = "Other"\n'
                     'typical_antenna_height_m = true\n')
    assert load_profiles(tmp_path)[0].typical_antenna_height_m == 0.0


def test_the_field_is_named_typical_not_antenna_height(tmp_path):
    """⚠️ NAMING IS THE GUARD. A field called `antenna_height_m` on a DEVICE
    record invites exactly the mistake this arc is avoiding: a per-setup
    measurement stored per-device and later reported as measured. If this
    assertion ever needs changing, re-read the module docstring first."""
    assert not hasattr(BasestationProfile(serial="X", model="Other"),
                       "antenna_height_m")
    assert hasattr(BasestationProfile(serial="X", model="Other"),
                   "typical_antenna_height_m")


# --------------------------------------------------------------------------- #
# Active vs decommissioned                                                     #
# --------------------------------------------------------------------------- #


def test_decommissioned_records_are_kept_and_still_resolvable(tmp_path):
    """🔑 A retired base station is still the correct answer for a flight it
    actually flew. Records are retired, never deleted."""
    save_profiles([
        BasestationProfile(serial="OLD", model="DJI D-RTK 2",
                           decommissioned_at_utc="2026-01-05"),
        BasestationProfile(serial="NEW", model="DJI D-RTK 3"),
    ], tmp_path)

    assert [p.serial for p in active_profiles(load_profiles(tmp_path))] == ["NEW"]
    assert get_profile_by_serial("OLD", tmp_path) is not None, (
        "a decommissioned record must still resolve, or historical flights "
        "referencing it become unreadable"
    )
    assert serial_is_active("OLD", load_profiles(tmp_path)) is False
    assert serial_is_active("NEW", load_profiles(tmp_path)) is True


def test_whitespace_only_decommissioned_still_means_active(tmp_path):
    assert BasestationProfile(serial="X", model="Other",
                              decommissioned_at_utc="   ").is_active


def test_an_unknown_serial_resolves_to_none(tmp_path):
    save_profiles([BasestationProfile(serial="A", model="Other")], tmp_path)
    assert get_profile_by_serial("NOPE", tmp_path) is None


def test_serial_matching_is_case_sensitive(tmp_path):
    """Serials are case-meaningful; a case-insensitive match could return the
    wrong physical device."""
    save_profiles([BasestationProfile(serial="abc123", model="Other")], tmp_path)
    assert get_profile_by_serial("ABC123", tmp_path) is None
    assert get_profile_by_serial("abc123", tmp_path) is not None


# --------------------------------------------------------------------------- #
# Labels + the shipped config                                                  #
# --------------------------------------------------------------------------- #


def test_display_label_matches_the_aircraft_picker_format():
    """The two pickers sit in the same app; they must read identically."""
    assert BasestationProfile(
        serial="S1", model="DJI D-RTK 2", display_name="Yellow tripod",
    ).display_label() == "Yellow tripod (s/n S1) — DJI D-RTK 2"
    assert BasestationProfile(
        serial="S1", model="DJI D-RTK 2",
    ).display_label() == "DJI D-RTK 2 (s/n S1)"


def test_the_shipped_config_parses_and_is_empty():
    """The file ships with every example commented out, so a fresh checkout
    behaves exactly as it did before the catalog existed."""
    from tnv.report import find_repo_root

    repo = find_repo_root()
    assert resolve_profiles_path(repo).is_file(), "the config file is missing"
    assert load_profiles(repo) == [], (
        "the shipped catalog is not empty — an example was uncommented"
    )


def test_models_includes_an_escape_hatch():
    """An operator with unlisted hardware must still get a catalog entry."""
    assert "Other" in MODELS
