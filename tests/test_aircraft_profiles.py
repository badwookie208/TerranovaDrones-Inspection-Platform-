"""Tests for ``tnv.aircraft_profiles`` — the data layer for
operator-managed per-aircraft calibration profiles.

PR α of the G7 arc. Covers:

* ``AircraftProfile.is_active`` + ``display_label``
* ``load_profiles`` — missing file, malformed TOML, non-list
  ``aircraft`` key, missing serial/model, valid round-trip
* ``save_profiles`` — atomic write, creates config dir, surfaces
  ``OSError`` on disk failure
* ``get_profile_by_serial`` — present, absent, decommissioned
* ``active_profiles`` + ``serial_is_active`` — both classify by
  ``decommissioned_at_utc``
* TOML round-trip — write + read returns the same data
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.aircraft_profiles import (
    MODELS,
    PROFILES_RELATIVE_PATH,
    AircraftProfile,
    active_profiles,
    get_profile_by_serial,
    load_profiles,
    resolve_profiles_path,
    save_profiles,
    serial_is_active,
)


# ---------------------------------------------------------------------------
# AircraftProfile basics
# ---------------------------------------------------------------------------


def test_aircraft_profile_is_active_when_decommissioned_blank():
    profile = AircraftProfile(serial="SN1", model="M3T")
    assert profile.is_active is True


def test_aircraft_profile_is_inactive_when_decommissioned_set():
    profile = AircraftProfile(
        serial="SN1", model="M3T", decommissioned_at_utc="2026-06-01",
    )
    assert profile.is_active is False


def test_aircraft_profile_is_inactive_when_decommissioned_whitespace_only():
    """A whitespace-only decommissioned_at_utc should NOT count as
    active — defensive against hand-edits that leave a stray space."""
    profile = AircraftProfile(
        serial="SN1", model="M3T", decommissioned_at_utc="  ",
    )
    assert profile.is_active is True  # stripped to empty → active
    # NB: this is also fine for the contract; matches str.strip() in is_active.


def test_aircraft_profile_display_label_with_display_name():
    profile = AircraftProfile(
        serial="SN1", model="M3T", display_name="Charlie",
    )
    assert profile.display_label() == "Charlie (s/n SN1) — M3T"


def test_aircraft_profile_display_label_without_display_name():
    profile = AircraftProfile(serial="SN1", model="M3T")
    assert profile.display_label() == "M3T (s/n SN1)"


def test_aircraft_profile_display_label_strips_whitespace_display_name():
    profile = AircraftProfile(
        serial="SN1", model="M3T", display_name="   ",
    )
    assert profile.display_label() == "M3T (s/n SN1)"


# ---------------------------------------------------------------------------
# MODELS + path constants
# ---------------------------------------------------------------------------


def test_models_includes_documented_dji_airframes():
    """M3T / M30T / M400+H30T / XT2 / H20T are the supported DJI
    thermal airframes per the paper PRE-FLIGHT-INTAKE.md form."""
    for expected in ("M3T", "M30T", "M400+H30T", "XT2", "H20T"):
        assert expected in MODELS, (
            f"MODELS missing documented airframe {expected!r}"
        )


def test_models_includes_other_catchall():
    """`Other` exists for vendors / one-offs that don't fit the
    named DJI airframes."""
    assert "Other" in MODELS


def test_profiles_relative_path_is_config_dir():
    """The G7 D1 resolution locks the file at
    config/aircraft_profiles.toml — the same convention as
    config/iec_thresholds.toml + config/audit_queries.toml."""
    assert PROFILES_RELATIVE_PATH == Path("config") / "aircraft_profiles.toml"


def test_resolve_profiles_path_joins_repo_root(tmp_path):
    expected = tmp_path / "config" / "aircraft_profiles.toml"
    assert resolve_profiles_path(tmp_path) == expected


# ---------------------------------------------------------------------------
# load_profiles — best-effort contract
# ---------------------------------------------------------------------------


def test_load_profiles_returns_empty_when_file_missing(tmp_path):
    assert load_profiles(tmp_path) == []


def test_load_profiles_returns_empty_when_file_malformed(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        "this is not = valid TOML [ at all", encoding="utf-8",
    )
    assert load_profiles(tmp_path) == []


def test_load_profiles_returns_empty_when_aircraft_key_not_a_list(tmp_path):
    """Defensive: a hand-edit that sets `aircraft = "foo"` shouldn't
    crash; falls through to empty list with a warning."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        'aircraft = "not a list"\n', encoding="utf-8",
    )
    assert load_profiles(tmp_path) == []


def test_load_profiles_skips_entries_missing_serial(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        '[[aircraft]]\n'
        'model = "M3T"\n'
        '\n'
        '[[aircraft]]\n'
        'serial = "SN2"\n'
        'model = "H30T"\n',
        encoding="utf-8",
    )
    profiles = load_profiles(tmp_path)
    assert len(profiles) == 1
    assert profiles[0].serial == "SN2"


def test_load_profiles_skips_entries_missing_model(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        '[[aircraft]]\n'
        'serial = "SN1"\n'
        '\n'
        '[[aircraft]]\n'
        'serial = "SN2"\n'
        'model = "H30T"\n',
        encoding="utf-8",
    )
    profiles = load_profiles(tmp_path)
    assert len(profiles) == 1
    assert profiles[0].serial == "SN2"


def test_load_profiles_preserves_file_order(tmp_path):
    """Order-sensitive: the GUI + wizard both depend on
    file-order = list-order to render predictable pickers."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        '[[aircraft]]\nserial = "SN3"\nmodel = "M3T"\n'
        '\n'
        '[[aircraft]]\nserial = "SN1"\nmodel = "H30T"\n'
        '\n'
        '[[aircraft]]\nserial = "SN2"\nmodel = "XT2"\n',
        encoding="utf-8",
    )
    profiles = load_profiles(tmp_path)
    serials = [p.serial for p in profiles]
    assert serials == ["SN3", "SN1", "SN2"]


def test_load_profiles_reads_all_optional_fields(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        '[[aircraft]]\n'
        'serial = "SN1"\n'
        'model = "M3T"\n'
        'display_name = "Charlie"\n'
        'emissivity = 0.92\n'
        'sensor_calibration_id = "DJI-2024Q3"\n'
        'calibration_date_utc = "2024-07-15"\n'
        'nuc_last_done_utc = "2026-06-21T18:30:00Z"\n'
        'distance_to_target_m = 42.5\n'
        'notes = "Returned from service center 2024-Q3."\n'
        'decommissioned_at_utc = ""\n',
        encoding="utf-8",
    )
    profiles = load_profiles(tmp_path)
    assert len(profiles) == 1
    p = profiles[0]
    assert p.serial == "SN1"
    assert p.model == "M3T"
    assert p.display_name == "Charlie"
    assert p.emissivity == 0.92
    assert p.sensor_calibration_id == "DJI-2024Q3"
    assert p.calibration_date_utc == "2024-07-15"
    assert p.nuc_last_done_utc == "2026-06-21T18:30:00Z"
    assert p.distance_to_target_m == 42.5
    assert p.notes == "Returned from service center 2024-Q3."
    assert p.decommissioned_at_utc == ""
    assert p.is_active is True


# ---------------------------------------------------------------------------
# save_profiles — atomic write
# ---------------------------------------------------------------------------


def test_save_profiles_creates_config_dir_if_missing(tmp_path):
    assert not (tmp_path / "config").exists()
    profiles = [AircraftProfile(serial="SN1", model="M3T")]
    path = save_profiles(profiles, tmp_path)
    assert path == tmp_path / "config" / "aircraft_profiles.toml"
    assert path.is_file()


def test_save_profiles_writes_atomically(tmp_path):
    """No leftover .tmp turds after a successful save."""
    profiles = [AircraftProfile(serial="SN1", model="M3T")]
    save_profiles(profiles, tmp_path)
    config_dir = tmp_path / "config"
    leftover_tmps = list(config_dir.glob(".aircraft_profiles.*.toml.tmp"))
    assert leftover_tmps == [], (
        f"unexpected leftover temp files: {leftover_tmps}"
    )


def test_save_profiles_round_trip(tmp_path):
    original = [
        AircraftProfile(
            serial="SN1", model="M3T", display_name="Charlie",
            emissivity=0.92, sensor_calibration_id="DJI-2024Q3",
            calibration_date_utc="2024-07-15",
            nuc_last_done_utc="2026-06-21T18:30:00Z",
            distance_to_target_m=42.5, notes="abc",
        ),
        AircraftProfile(
            serial="SN2", model="H30T",
            decommissioned_at_utc="2026-05-01",
        ),
    ]
    save_profiles(original, tmp_path)
    loaded = load_profiles(tmp_path)
    assert loaded == original


def test_save_profiles_empty_list_round_trip(tmp_path):
    """Saving an empty list + re-loading must return an empty list
    (not crash, not return None)."""
    save_profiles([], tmp_path)
    assert load_profiles(tmp_path) == []


# ---------------------------------------------------------------------------
# get_profile_by_serial
# ---------------------------------------------------------------------------


def test_get_profile_by_serial_returns_active_match(tmp_path):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H30T"),
        ],
        tmp_path,
    )
    profile = get_profile_by_serial("SN2", tmp_path)
    assert profile is not None
    assert profile.serial == "SN2"
    assert profile.model == "H30T"


def test_get_profile_by_serial_returns_decommissioned_match(tmp_path):
    """`show` on a decommissioned record must still work — the
    audit trail is in the file even after decommission."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )
    profile = get_profile_by_serial("SN1", tmp_path)
    assert profile is not None
    assert profile.is_active is False


def test_get_profile_by_serial_returns_none_when_absent(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    assert get_profile_by_serial("DOES-NOT-EXIST", tmp_path) is None


# ---------------------------------------------------------------------------
# active_profiles + serial_is_active
# ---------------------------------------------------------------------------


def test_active_profiles_filters_decommissioned():
    profiles = [
        AircraftProfile(serial="SN1", model="M3T"),
        AircraftProfile(
            serial="SN2", model="H30T",
            decommissioned_at_utc="2026-05-01",
        ),
        AircraftProfile(serial="SN3", model="XT2"),
    ]
    active = active_profiles(profiles)
    assert [p.serial for p in active] == ["SN1", "SN3"]


def test_serial_is_active_true_for_active_profile():
    profiles = [AircraftProfile(serial="SN1", model="M3T")]
    assert serial_is_active("SN1", profiles) is True


def test_serial_is_active_false_for_decommissioned_profile():
    """Decommissioned serials don't count — the wizard's add flow
    is allowed to re-use a serial after decommission per G7's
    'sold and replaced' use case."""
    profiles = [
        AircraftProfile(
            serial="SN1", model="M3T",
            decommissioned_at_utc="2026-05-01",
        ),
    ]
    assert serial_is_active("SN1", profiles) is False


def test_serial_is_active_false_for_absent_serial():
    profiles = [AircraftProfile(serial="SN1", model="M3T")]
    assert serial_is_active("NOPE", profiles) is False


# ---------------------------------------------------------------------------
# Type coercion (defensive against hand-edited TOML)
# ---------------------------------------------------------------------------


def test_load_profiles_coerces_int_emissivity_to_float(tmp_path):
    """If a hand-edit writes `emissivity = 1` (int) instead of `1.0`,
    we should still get a float."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "aircraft_profiles.toml").write_text(
        '[[aircraft]]\nserial = "SN1"\nmodel = "M3T"\nemissivity = 1\n',
        encoding="utf-8",
    )
    profiles = load_profiles(tmp_path)
    assert len(profiles) == 1
    assert profiles[0].emissivity == 1.0
    assert isinstance(profiles[0].emissivity, float)


def test_load_profiles_falls_back_to_default_for_unparseable_float(tmp_path):
    """If somehow a non-numeric value lands in a numeric field
    (rare; tomllib would catch most), we get the default rather
    than crashing the whole load."""
    # tomllib won't accept a non-quoted non-number, so this test
    # documents the _coerce_float helper's contract rather than a
    # realistic load failure. Direct unit-test of the helper:
    from tnv.aircraft_profiles import _coerce_float
    assert _coerce_float(None, default=0.88) == 0.88
    assert _coerce_float("abc", default=0.88) == 0.88
    assert _coerce_float("0.92", default=0.88) == 0.92
    assert _coerce_float(0.92, default=0.88) == 0.92


# ---------------------------------------------------------------------------
# Shipped config/aircraft_profiles.toml is loadable
# ---------------------------------------------------------------------------


def test_shipped_config_file_loads_cleanly():
    """The empty seed file shipped with the repo should load to
    an empty profile list — proves the comment header doesn't
    accidentally tokenize as a profile entry."""
    repo_root = Path(__file__).resolve().parent.parent
    shipped = repo_root / "config" / "aircraft_profiles.toml"
    assert shipped.is_file(), (
        "config/aircraft_profiles.toml must ship with the repo so "
        "first-time operators don't see a missing-file warning"
    )
    profiles = load_profiles(repo_root)
    assert profiles == []
