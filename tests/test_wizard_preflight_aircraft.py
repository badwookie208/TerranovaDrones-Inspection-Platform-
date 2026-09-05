"""Tests for the PR δ aircraft-profile picker in
``tnv.wizard.preflight`` — CLI parity with PR γ's AcquisitionPanel
autofill.

Covers:

* Picker is skipped when no profiles defined (empty fleet operator
  sees zero behavior change)
* Picker lists active profiles + (none) row 0; decommissioned
  profiles excluded
* Default index = last-used aircraft when cached; falls back to
  (none) when cache empty / serial not in active list
* Picking a profile autofills 5 fields onto WizardAnswers +
  updates the last-used cache + emits
  acquisition.aircraft_profile_applied (same payload shape as
  GUI surface)
* Picking (none) leaves fields unset + clears cache + does NOT
  emit
* _project_to_toml writes the four new [acquisition] keys when
  set
* Confirm-before-write summary includes "aircraft profile applied"
  line for picked profiles
* End-to-end run via run_wizard with a real site fixture
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from tnv.aircraft_profiles import AircraftProfile, save_profiles
from tnv.last_aircraft_cache import save_last_aircraft
from tnv.wizard.preflight import (
    WizardAnswers,
    _pick_aircraft_for_preflight,
    _project_to_toml,
    run_wizard,
)
from tnv.wizard.preflight import IECValidation


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def repo_with_site(tmp_path):
    """A tmp_path with the minimal `config/` + `sites/<id>/` shape
    `_resolve_repo_root` walks up to find."""
    (tmp_path / "config").mkdir()
    (tmp_path / "sites").mkdir()
    site_dir = tmp_path / "sites" / "acme-east-2026-06-27"
    site_dir.mkdir()
    (site_dir / "site.toml").write_text(
        '[customer]\nslug = "acme"\n', encoding="utf-8",
    )
    return tmp_path, site_dir


@pytest.fixture
def isolated_user_home(tmp_path, monkeypatch):
    """Point ~ at tmp_path so cache lives in test scope."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def emit_recorder(monkeypatch):
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    monkeypatch.setattr(
        "tnv.audit_log.emit_platform_event", _record,
    )
    return emitted


def _make_prompt(answers: list[str]):
    iterator = iter(answers)

    def _prompt(label: str) -> str:
        try:
            return next(iterator)
        except StopIteration:
            raise IndexError(
                f"prompt called with {label!r} but no more scripted "
                "answers available"
            )

    return _prompt


# ---------------------------------------------------------------------------
# _pick_aircraft_for_preflight
# ---------------------------------------------------------------------------


def test_picker_skipped_when_no_profiles_defined(
    repo_with_site, isolated_user_home, emit_recorder,
):
    """Empty-fleet operators see the wizard work exactly as
    pre-PR-δ — no aircraft prompt, no events."""
    _, site_dir = repo_with_site
    prompt = _make_prompt([])  # should never be called

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is None
    assert emit_recorder == []


def test_picker_excludes_decommissioned_profiles(
    repo_with_site, isolated_user_home, emit_recorder,
):
    repo_root, site_dir = repo_with_site
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(
                serial="SN2", model="H20T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        repo_root,
    )
    captured_output: list[str] = []
    with patch("builtins.print", side_effect=lambda *a, **k: captured_output.append(" ".join(str(x) for x in a))):
        prompt = _make_prompt(["1"])
        result = _pick_aircraft_for_preflight(prompt, site_dir)
    # Decommissioned serial must not appear in the menu text.
    full_text = "\n".join(captured_output)
    assert "SN1" in full_text
    assert "SN2" not in full_text
    assert result is not None
    assert result.serial == "SN1"


def test_picker_defaults_to_last_used_serial(
    repo_with_site, isolated_user_home, emit_recorder,
):
    """Pressing Enter at the picker prompt accepts the last-used
    aircraft's row index."""
    repo_root, site_dir = repo_with_site
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        repo_root,
    )
    save_last_aircraft("SN2")
    prompt = _make_prompt([""])  # Enter = accept default

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is not None
    assert result.serial == "SN2"


def test_picker_falls_back_to_none_when_cache_serial_unknown(
    repo_with_site, isolated_user_home, emit_recorder,
):
    repo_root, site_dir = repo_with_site
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], repo_root,
    )
    save_last_aircraft("DECOMMISSIONED-LONG-AGO")
    prompt = _make_prompt([""])  # accept default

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is None
    assert emit_recorder == []  # (none) doesn't emit


def test_picker_re_prompts_on_out_of_range_input(
    repo_with_site, isolated_user_home, emit_recorder,
):
    repo_root, site_dir = repo_with_site
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], repo_root,
    )
    # 2 profiles + (none) → valid range [0, 1]. "5" is out of range.
    prompt = _make_prompt(["5", "1"])

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is not None
    assert result.serial == "SN1"


def test_picker_re_prompts_on_non_numeric_input(
    repo_with_site, isolated_user_home, emit_recorder,
):
    repo_root, site_dir = repo_with_site
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], repo_root,
    )
    prompt = _make_prompt(["abc", "1"])

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is not None
    assert result.serial == "SN1"


def test_picker_zero_returns_none_and_does_not_emit(
    repo_with_site, isolated_user_home, emit_recorder,
):
    """Picking 0 = (none) clears cache + does NOT emit per the
    'clearing isn't applying' narrative."""
    repo_root, site_dir = repo_with_site
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], repo_root,
    )
    save_last_aircraft("SN1")
    prompt = _make_prompt(["0"])

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is None
    assert emit_recorder == []
    from tnv.last_aircraft_cache import load_last_aircraft_serial
    assert load_last_aircraft_serial() == ""


def test_picker_emits_audit_event_with_full_payload(
    repo_with_site, isolated_user_home, emit_recorder,
):
    repo_root, site_dir = repo_with_site
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
                emissivity=0.92,
            ),
        ],
        repo_root,
    )
    prompt = _make_prompt(["1"])

    result = _pick_aircraft_for_preflight(prompt, site_dir)

    assert result is not None
    assert len(emit_recorder) == 1
    event = emit_recorder[0]
    assert event["event_type"] == "acquisition.aircraft_profile_applied"
    assert event["severity"] == "info"
    assert event["actor"] == "tnv.wizard.preflight"
    assert event["details"]["serial"] == "SN1"
    assert event["details"]["model"] == "M3T"
    assert event["details"]["display_name"] == "Charlie"
    assert set(event["details"]["applied_fields"]) == {
        "emissivity",
        "sensor_calibration_id",
        "calibration_date_utc",
        "nuc_last_done_utc",
        "distance_to_target_m",
    }


def test_picker_updates_last_used_cache_on_pick(
    repo_with_site, isolated_user_home, emit_recorder,
):
    repo_root, site_dir = repo_with_site
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        repo_root,
    )
    prompt = _make_prompt(["2"])

    _pick_aircraft_for_preflight(prompt, site_dir)

    from tnv.last_aircraft_cache import load_last_aircraft_serial
    assert load_last_aircraft_serial() == "SN2"


# ---------------------------------------------------------------------------
# _project_to_toml — new acquisition fields land
# ---------------------------------------------------------------------------


def test_project_to_toml_writes_aircraft_autofill_fields():
    answers = WizardAnswers(
        confirmed_by="alice",
        confirmed_at_utc="2026-06-27T12:00:00Z",
        emissivity=0.92,
        reflected_temp_c=22.0,
        irradiance_w_per_m2=820.0,
        wind_avg_m_per_s=2.4,
        wind_gust_m_per_s=4.1,
        sun_elevation_deg=47.0,
        aircraft_serial="SN1",
        aircraft_model="M3T",
        aircraft_display_name="Charlie",
        sensor_calibration_id="DJI-2024Q3-1245",
        calibration_date_utc="2024-07-15",
        nuc_last_done_utc="2026-06-21T18:30:00Z",
        distance_to_target_m=42.0,
    )
    doc = _project_to_toml(
        existing={}, answers=answers, iec=IECValidation(ok=True),
    )
    acq = doc["acquisition"]
    assert acq["emissivity"] == 0.92
    assert acq["sensor_calibration_id"] == "DJI-2024Q3-1245"
    assert acq["calibration_date_utc"] == "2024-07-15"
    assert acq["nuc_last_done_utc"] == "2026-06-21T18:30:00Z"
    assert acq["distance_to_target_m"] == 42.0


def test_project_to_toml_omits_autofill_fields_when_unset():
    """No aircraft picked → the 4 new keys stay absent so the
    existing site.toml values round-trip untouched."""
    answers = WizardAnswers(
        confirmed_by="alice",
        confirmed_at_utc="2026-06-27T12:00:00Z",
        emissivity=0.88,
        reflected_temp_c=22.0,
        irradiance_w_per_m2=820.0,
        wind_avg_m_per_s=2.4,
        wind_gust_m_per_s=4.1,
        sun_elevation_deg=47.0,
        # sensor_calibration_id / calibration_date_utc / nuc / distance
        # all default to None.
    )
    existing = {
        "acquisition": {
            "sensor_calibration_id": "PRE-EXISTING-CAL",
            "calibration_date_utc": "2023-01-15",
        },
    }
    doc = _project_to_toml(
        existing=existing, answers=answers, iec=IECValidation(ok=True),
    )
    acq = doc["acquisition"]
    # Pre-existing values preserved (round-trip).
    assert acq["sensor_calibration_id"] == "PRE-EXISTING-CAL"
    assert acq["calibration_date_utc"] == "2023-01-15"
    # nuc_last_done_utc never existed → still absent.
    assert "nuc_last_done_utc" not in acq


def test_project_to_toml_writes_empty_string_when_profile_field_blank():
    """An aircraft profile with a blank sensor_calibration_id should
    still write an empty string to TOML so the detect pipeline's
    source map records 'missing' for the field rather than picking
    up a stale pre-existing value."""
    answers = WizardAnswers(
        confirmed_by="alice",
        confirmed_at_utc="2026-06-27T12:00:00Z",
        emissivity=0.88,
        reflected_temp_c=22.0,
        irradiance_w_per_m2=820.0,
        wind_avg_m_per_s=2.4,
        wind_gust_m_per_s=4.1,
        sun_elevation_deg=47.0,
        aircraft_serial="SN1",
        aircraft_model="M3T",
        sensor_calibration_id="",  # blank, but set
        calibration_date_utc="",
    )
    doc = _project_to_toml(
        existing={"acquisition": {"sensor_calibration_id": "OLD-CAL"}},
        answers=answers,
        iec=IECValidation(ok=True),
    )
    acq = doc["acquisition"]
    # Blank-from-profile WINS over pre-existing — the operator
    # explicitly picked a profile with no factory cal ID, so OLD-CAL
    # is no longer the right answer.
    assert acq["sensor_calibration_id"] == ""
    assert acq["calibration_date_utc"] == ""


# ---------------------------------------------------------------------------
# End-to-end run_wizard with picker
# ---------------------------------------------------------------------------


def test_run_wizard_end_to_end_with_aircraft_pick(
    repo_with_site, isolated_user_home, emit_recorder,
):
    """Full wizard flow: pick aircraft → autofill emissivity → IEC
    pass → confirm-write Y → site.toml has all 5 autofilled fields."""
    repo_root, site_dir = repo_with_site
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
                emissivity=0.92,
                sensor_calibration_id="DJI-2024Q3-1245",
                calibration_date_utc="2024-07-15",
                nuc_last_done_utc="2026-06-21T18:30:00Z",
                distance_to_target_m=42.0,
            ),
        ],
        repo_root,
    )
    prompt = _make_prompt([
        "alice",                       # confirmed_by
        "",                            # confirmed_at_utc (default = now)
        "",                            # dji_pilot2_mission_path (blank)
        "1",                           # aircraft picker → SN1
        "",                            # emissivity (Enter → 0.92 from profile)
        "22",                          # reflected_temp_c
        "820",                         # irradiance
        "Apogee MP-100",               # irradiance instrument
        "MP100-A-1234",                # its calibration certificate
        "2026-01-15",                  # its calibration date
        "2.4",                         # wind avg
        "4.1",                         # wind gust
        "47",                          # sun elevation
        "",                            # notes
        "y",                           # confirm write
    ])

    result = run_wizard(site_dir, prompt=prompt)

    assert result.written is True
    assert result.aborted_reason == ""

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        written = tomllib.load(f)
    acq = written["acquisition"]
    assert acq["emissivity"] == 0.92  # from profile, operator accepted
    assert acq["sensor_calibration_id"] == "DJI-2024Q3-1245"
    assert acq["calibration_date_utc"] == "2024-07-15"
    assert acq["nuc_last_done_utc"] == "2026-06-21T18:30:00Z"
    assert acq["distance_to_target_m"] == 42.0

    # Audit emit fired exactly once.
    assert len(emit_recorder) == 1
    assert emit_recorder[0]["event_type"] == "acquisition.aircraft_profile_applied"


def test_run_wizard_end_to_end_with_none_picked(
    repo_with_site, isolated_user_home, emit_recorder,
):
    """Picking (none) leaves the 4 new fields untouched + existing
    site.toml values round-trip."""
    repo_root, site_dir = repo_with_site
    # Seed a pre-existing acquisition block with an existing sensor cal
    # ID so we can prove it round-trips.
    (site_dir / "site.toml").write_text(
        '[customer]\nslug = "acme"\n\n'
        '[acquisition]\n'
        'sensor_calibration_id = "EXISTING-CAL"\n',
        encoding="utf-8",
    )
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], repo_root,
    )
    prompt = _make_prompt([
        "alice",
        "",
        "",
        "0",          # aircraft picker → (none)
        "0.88",
        "22",
        "820",
        "Apogee MP-100", "MP100-A-1234", "2026-01-15",   # irradiance traceability
        "2.4",
        "4.1",
        "47",
        "",
        "y",
    ])

    result = run_wizard(site_dir, prompt=prompt)

    assert result.written is True

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        written = tomllib.load(f)
    acq = written["acquisition"]
    # Pre-existing value preserved.
    assert acq["sensor_calibration_id"] == "EXISTING-CAL"
    # No new keys from the picker.
    assert "nuc_last_done_utc" not in acq
    assert "distance_to_target_m" not in acq

    # (none) → no audit emit
    assert emit_recorder == []
