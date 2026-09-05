"""Tests for ``tnv.wizard.preflight`` (PR α of the operator-wizard arc).

Covers:
* :func:`validate_iec_thresholds` — pure IEC §6.2 gating logic.
* :func:`run_wizard` end-to-end via a stdin-replacement ``prompt``
  callable + a ``tmp_path``-rooted ``site.toml``:
  - Clean-pass path: all thresholds OK → writes a complete
    ``[pre_flight_gate]`` + ``[acquisition]`` block + emits
    ``operator.wizard_completed``.
  - STOP path: irradiance below IEC threshold → wizard writes
    nothing + does NOT emit the audit event.
  - Override path: noncompliant + bypass_reason → wizard writes the
    block with ``bypass = true`` + ``iec_noncompliant = true`` +
    ``iec_failures`` list.
  - Unrelated block preservation: existing ``[customer]`` / ``[site]``
    / ``[flight]`` / ``[loss_model]`` blocks round-trip untouched.
  - KMZ ingest: ``dji_pilot2_mission`` path captured when supplied.
* The ``--allow-noncompliant`` + ``--bypass-reason`` CLI surface
  via ``tnv.wizard.cli.cli``.
"""
from __future__ import annotations

import json
import sys
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
import tomli_w

from tnv.audit_log import emit as audit_emit, read_events
from tnv.wizard.preflight import (
    IEC_IRRADIANCE_MIN_W_M2,
    IEC_SUN_ELEVATION_MIN_DEG,
    IEC_WIND_AVG_MAX_M_S,
    IEC_WIND_GUST_MAX_M_S,
    WizardAnswers,
    run_wizard,
    validate_iec_thresholds,
)


# ---------------------------------------------------------------------------
# validate_iec_thresholds — pure gating logic
# ---------------------------------------------------------------------------


def test_iec_validates_all_thresholds_pass() -> None:
    answers = WizardAnswers(
        irradiance_w_per_m2=750.0,
        wind_avg_m_per_s=3.0,
        wind_gust_m_per_s=6.0,
        sun_elevation_deg=45.0,
    )
    result = validate_iec_thresholds(answers)
    assert result.ok is True
    assert result.failures == ()


def test_iec_irradiance_below_min_fails() -> None:
    answers = WizardAnswers(
        irradiance_w_per_m2=500.0,
        wind_avg_m_per_s=3.0, wind_gust_m_per_s=6.0,
        sun_elevation_deg=45.0,
    )
    result = validate_iec_thresholds(answers)
    assert result.ok is False
    assert any("irradiance" in f for f in result.failures)


def test_iec_wind_avg_over_max_fails() -> None:
    answers = WizardAnswers(
        irradiance_w_per_m2=750.0,
        wind_avg_m_per_s=5.0,  # over IEC_WIND_AVG_MAX_M_S = 4.0
        wind_gust_m_per_s=6.0,
        sun_elevation_deg=45.0,
    )
    result = validate_iec_thresholds(answers)
    assert result.ok is False
    assert any("wind average" in f for f in result.failures)


def test_iec_wind_gust_over_max_fails() -> None:
    answers = WizardAnswers(
        irradiance_w_per_m2=750.0,
        wind_avg_m_per_s=3.0,
        wind_gust_m_per_s=10.0,  # over IEC_WIND_GUST_MAX_M_S = 8.0
        sun_elevation_deg=45.0,
    )
    result = validate_iec_thresholds(answers)
    assert result.ok is False
    assert any("wind gust" in f for f in result.failures)


def test_iec_sun_elevation_below_min_fails() -> None:
    answers = WizardAnswers(
        irradiance_w_per_m2=750.0,
        wind_avg_m_per_s=3.0, wind_gust_m_per_s=6.0,
        sun_elevation_deg=20.0,  # below IEC_SUN_ELEVATION_MIN_DEG = 30
    )
    result = validate_iec_thresholds(answers)
    assert result.ok is False
    assert any("sun elevation" in f for f in result.failures)


def test_iec_multiple_failures_listed() -> None:
    answers = WizardAnswers(
        irradiance_w_per_m2=400.0,
        wind_avg_m_per_s=6.0,
        wind_gust_m_per_s=12.0,
        sun_elevation_deg=15.0,
    )
    result = validate_iec_thresholds(answers)
    assert result.ok is False
    assert len(result.failures) == 4  # All four thresholds fail.


# ---------------------------------------------------------------------------
# run_wizard — fixture + prompt-injection helpers
# ---------------------------------------------------------------------------


def _write_site_toml(path: Path, doc: dict) -> None:
    with open(path, "wb") as f:
        tomli_w.dump(doc, f)


@pytest.fixture
def site_dir(tmp_path) -> Path:
    """Synthetic site_dir with a minimal pre-existing site.toml.
    Mirrors the shape new sites are bootstrapped with by
    ``bin/tnv-new-site.ps1``."""
    site = tmp_path / "wizard-test-site"
    site.mkdir()
    _write_site_toml(
        site / "site.toml",
        {
            "site": {
                "name": "Test", "short_id": "wiz-001",
                "capacity_mw": 75.0, "location": "TX",
            },
            "customer": {"slug": "acme", "name": "Acme Energy"},
            "flight": {
                "date": "2026-06-06", "pilot": "T. Tester",
                "aircraft": "M3T", "altitude_m_agl": 40,
            },
            "loss_model": {
                "module_w_dc": 550, "specific_yield_kwh_per_kw": 2000,
                "tariff_usd_per_kwh": 0.08,
            },
        },
    )
    return site


def _scripted_prompt(*lines: str):
    """Build a ``prompt`` callable that returns the next *lines*
    entry on each call. Mirrors the ``input()`` contract."""
    queue = list(lines)

    def _prompt(_text: str) -> str:
        if not queue:
            raise AssertionError(
                "wizard called prompt() more times than the script provides"
            )
        return queue.pop(0)
    return _prompt


#: Position of the sun-elevation answer inside `_clean_pass_script()`.
#: ⚠️ LOOKED UP, NOT HARD-CODED. Two tests indexed it as `[8]` and broke the day
#: three prompts were inserted above it (2026-09-01, irradiance traceability).
#: A magic index into a prompt script is a silent dependency on the wizard's
#: question ORDER; this fails loudly instead if the answer ever moves or
#: duplicates.
def _sun_elevation_index() -> int:
    script = _clean_pass_script()
    hits = [i for i, v in enumerate(script) if v == "45"]
    assert len(hits) == 1, f"sun-elevation answer is not unique: {hits}"
    return hits[0]


def _clean_pass_script() -> tuple[str, ...]:
    """Standard happy-path responses: all IEC thresholds satisfied.

    PR α.1 added a confirm-before-write prompt at the end; existing
    tests append "y" to accept the write."""
    return (
        "J. Martinez",                # A.1 confirmed_by
        "2026-06-06T14:00:00Z",       # D confirmed_at_utc
        "",                           # A.2 KMZ path (blank → skip)
        "0.88",                       # A.4 emissivity
        "10.0",                       # A.4 reflected_temp_c
        "750",                        # B irradiance
        # The three irradiance-traceability answers, added 2026-09-01. A
        # "clean pass" now RECORDS THE INSTRUMENT: an irradiance value with no
        # device behind it cannot support the IEC TS 62446-3 +/-5% claim, so
        # `acquisition_check` flags it and a script that omitted them would be
        # asserting that gap is what a healthy intake looks like.
        "Apogee MP-100",              # B irradiance instrument
        "MP100-A-1234",               # B its calibration certificate
        "2026-01-15",                 # B its calibration date
        "3.0",                        # B wind_avg
        "6.0",                        # B wind_gust
        "45",                         # B sun_elevation
        "Clear sky; no soiling.",     # C notes
        "y",                          # confirm-before-write (PR α.1)
    )


# ---------------------------------------------------------------------------
# run_wizard — clean-pass path
# ---------------------------------------------------------------------------


def test_wizard_writes_complete_block_on_clean_pass(site_dir) -> None:
    result = run_wizard(
        site_dir,
        prompt=_scripted_prompt(*_clean_pass_script()),
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert result.iec_validation.ok is True

    # Re-read the written TOML + verify block shape.
    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)

    gate = doc["pre_flight_gate"]
    assert gate["checklist_completed"] is True
    assert gate["confirmed_by"] == "J. Martinez"
    assert gate["confirmed_at_utc"] == "2026-06-06T14:00:00Z"
    assert "dji_pilot2_mission" not in gate  # operator left blank
    assert "bypass" not in gate

    acq = doc["acquisition"]
    assert acq["emissivity"] == 0.88
    assert acq["reflected_temp_c"] == 10.0
    assert acq["irradiance_w_per_m2"] == 750.0
    assert acq["wind_avg_m_per_s"] == 3.0
    assert acq["wind_gust_m_per_s"] == 6.0
    assert acq["sun_elevation_deg"] == 45.0
    assert acq["notes"] == "Clear sky; no soiling."


def test_wizard_preserves_unrelated_blocks(site_dir) -> None:
    """Customer / site / flight / loss_model blocks round-trip untouched."""
    run_wizard(
        site_dir,
        prompt=_scripted_prompt(*_clean_pass_script()),
        audit_emit=None,
    )
    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)

    assert doc["customer"]["slug"] == "acme"
    assert doc["customer"]["name"] == "Acme Energy"
    assert doc["site"]["short_id"] == "wiz-001"
    assert doc["site"]["capacity_mw"] == 75.0
    assert doc["flight"]["aircraft"] == "M3T"
    assert doc["flight"]["altitude_m_agl"] == 40
    assert doc["loss_model"]["module_w_dc"] == 550


def test_wizard_emits_audit_event_on_pass(site_dir) -> None:
    run_wizard(
        site_dir,
        prompt=_scripted_prompt(*_clean_pass_script()),
        audit_emit=audit_emit,
    )
    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert len(events) == 1
    event = events[0]
    assert event["severity"] == "info"
    details = event["details"]
    assert details["wizard_kind"] == "preflight"
    assert details["kmz_ingested"] is False
    assert details["noncompliant_override"] is False
    assert details["iec_failures"] == []
    assert details["confirmed_by"] == "J. Martinez"
    # fields_written lists every TOML key the wizard touched.
    assert "pre_flight_gate.checklist_completed" in details["fields_written"]
    assert "acquisition.irradiance_w_per_m2" in details["fields_written"]


# ---------------------------------------------------------------------------
# run_wizard — STOP path (IEC threshold failure, no override)
# ---------------------------------------------------------------------------


def _stop_script() -> tuple[str, ...]:
    """Irradiance below threshold → STOP unless overridden.

    No confirm-before-write entry needed: when the IEC gate trips
    the wizard returns before reaching the confirm prompt. When
    callers pass ``allow_noncompliant=True`` the override path
    continues to the confirm prompt; tests for that case append
    "y" themselves."""
    return (
        "J. Martinez",
        "2026-06-06T14:00:00Z",
        "",
        "0.88", "10.0",
        "400",       # irradiance below 600
        # traceability answers are asked BEFORE the gate is evaluated, so the
        # stop path consumes them too -- the wizard collects, then judges.
        "Apogee MP-100", "MP100-A-1234", "2026-01-15",
        "3.0", "6.0", "45",
        "",
    )


def test_wizard_stop_path_writes_nothing(site_dir) -> None:
    before = (site_dir / "site.toml").read_bytes()
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*_stop_script()),
        audit_emit=audit_emit,
    )
    assert result.written is False
    assert result.iec_validation.ok is False
    assert any("irradiance" in f for f in result.iec_validation.failures)
    # File on disk unchanged.
    after = (site_dir / "site.toml").read_bytes()
    assert before == after


def test_wizard_stop_path_does_not_emit_audit_event(site_dir) -> None:
    run_wizard(
        site_dir, prompt=_scripted_prompt(*_stop_script()),
        audit_emit=audit_emit,
    )
    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert events == []


# ---------------------------------------------------------------------------
# run_wizard — override path
# ---------------------------------------------------------------------------


def test_wizard_override_path_writes_bypass_block(site_dir) -> None:
    result = run_wizard(
        site_dir,
        prompt=_scripted_prompt(*_stop_script(), "y"),  # confirm-write
        allow_noncompliant=True,
        bypass_reason="winter capacity check; irradiance fail expected",
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert result.iec_validation.ok is False

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    gate = doc["pre_flight_gate"]
    assert gate["checklist_completed"] is True
    assert gate["bypass"] is True
    assert gate["bypass_reason"] == (
        "winter capacity check; irradiance fail expected"
    )
    assert gate["iec_noncompliant"] is True
    assert any("irradiance" in f for f in gate["iec_failures"])


def test_wizard_override_records_noncompliant_in_audit(site_dir) -> None:
    run_wizard(
        site_dir,
        prompt=_scripted_prompt(*_stop_script(), "y"),  # confirm-write
        allow_noncompliant=True,
        bypass_reason="winter capacity check",
        audit_emit=audit_emit,
    )
    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert len(events) == 1
    details = events[0]["details"]
    assert details["noncompliant_override"] is True
    assert any("irradiance" in f for f in details["iec_failures"])


# ---------------------------------------------------------------------------
# KMZ path captured when supplied
# ---------------------------------------------------------------------------


def test_wizard_captures_kmz_path_when_file_missing(site_dir) -> None:
    """When the KMZ path is supplied but the file isn't on disk, the
    wizard still captures the path on the gate block + records the
    parse failure on the audit event. The [flight] auto-populate flow
    is skipped (no values to propose), so the script shape is the
    same as the clean-pass case + a final confirm."""
    script = (
        "J. Martinez", "2026-06-06T14:00:00Z",
        "logs/mission.kmz",      # path supplied but file doesn't exist
        "0.88", "10.0",
        "750", "Apogee MP-100", "MP100-A-1234", "2026-01-15",
        "3.0", "6.0", "45",
        "",
        "y",                     # confirm-before-write
    )
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script),
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert result.kmz_ingested is True
    assert result.kmz_parsed is False

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert doc["pre_flight_gate"]["dji_pilot2_mission"] == "logs/mission.kmz"

    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert events[0]["details"]["kmz_ingested"] is True
    assert events[0]["details"]["kmz_parsed"] is False
    assert events[0]["details"]["flight_fields_from_kmz"] == []


# ---------------------------------------------------------------------------
# Wizard refuses to bootstrap a missing site.toml
# ---------------------------------------------------------------------------


def test_wizard_raises_on_missing_site_toml(tmp_path) -> None:
    empty_site = tmp_path / "no-site-toml"
    empty_site.mkdir()
    with pytest.raises(FileNotFoundError, match="site.toml not found"):
        run_wizard(empty_site, prompt=lambda _: "")


# ---------------------------------------------------------------------------
# CLI surface (argparse + exit codes)
# ---------------------------------------------------------------------------


def test_cli_rejects_allow_noncompliant_without_reason(
    site_dir, capsys,
) -> None:
    from tnv.wizard.cli import cli
    rc = cli([
        "preflight", str(site_dir),
        "--allow-noncompliant",
    ])
    captured = capsys.readouterr()
    assert rc == 2
    assert "requires --bypass-reason" in captured.err


def test_cli_rejects_non_directory(tmp_path, capsys) -> None:
    from tnv.wizard.cli import cli
    rc = cli(["preflight", str(tmp_path / "missing")])
    captured = capsys.readouterr()
    assert rc == 2
    assert "is not a directory" in captured.err


def test_cli_runs_preflight_subcommand(site_dir, capsys, monkeypatch) -> None:
    """Drive the full CLI surface end-to-end. ``input()`` is
    monkeypatched to feed the scripted clean-pass responses."""
    from tnv.wizard import cli as cli_module

    script = list(_clean_pass_script())

    def _fake_input(_prompt: str) -> str:
        return script.pop(0)

    monkeypatch.setattr("builtins.input", _fake_input)
    rc = cli_module.cli(["preflight", str(site_dir)])
    captured = capsys.readouterr()
    assert rc == 0
    assert "wrote" in captured.out
    assert "pre_flight_gate.checklist_completed" in captured.out


# ---------------------------------------------------------------------------
# PR α.1 — KMZ auto-populate of the [flight] block
# ---------------------------------------------------------------------------


_WAYLINES_XML_FOR_WIZARD = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"
     xmlns:wpml="http://www.dji.com/wpmz/1.0.2">
  <Document>
    <wpml:missionConfig>
      <wpml:globalHeight>42.0</wpml:globalHeight>
      <wpml:autoFlightSpeed>5.5</wpml:autoFlightSpeed>
      <wpml:globalWaypointHeadingAngle>120.0</wpml:globalWaypointHeadingAngle>
      <wpml:gimbalPitchAngle>-90.0</wpml:gimbalPitchAngle>
      <wpml:imageInterval>2.5</wpml:imageInterval>
      <wpml:overlap>
        <wpml:orthoLidarOverlapW>80.0</wpml:orthoLidarOverlapW>
        <wpml:orthoLidarOverlapH>75.0</wpml:orthoLidarOverlapH>
      </wpml:overlap>
    </wpml:missionConfig>
    <wpml:Placemark><wpml:index>0</wpml:index></wpml:Placemark>
  </Document>
</kml>
"""


def _write_kmz_in_site(site_dir: Path, relpath: str = "logs/mission.kmz") -> str:
    import zipfile
    kmz_path = site_dir / relpath
    kmz_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(kmz_path, "w") as zf:
        zf.writestr("wpmz/waylines.wpml", _WAYLINES_XML_FOR_WIZARD)
    return relpath


def test_wizard_auto_populates_flight_block_from_parseable_kmz(site_dir) -> None:
    """Real KMZ on disk + operator accepts the [flight] auto-populate
    prompt + presses Enter on every per-field default → [flight] block
    in site.toml carries the KMZ values + audit event lists every
    field in flight_fields_from_kmz."""
    relpath = _write_kmz_in_site(site_dir)
    script = (
        "J. Martinez",                # confirmed_by
        "2026-06-06T14:00:00Z",       # confirmed_at_utc
        relpath,                      # KMZ path (exists on disk)
        "y",                          # use KMZ values for [flight]?
        "",                           # altitude default
        "",                           # gimbal pitch default
        "",                           # photo interval default
        "",                           # speed default
        "",                           # course angle default
        "",                           # side overlap default
        "",                           # front overlap default
        "0.88", "10.0",
        "750", "Apogee MP-100", "MP100-A-1234", "2026-01-15",
        "3.0", "6.0", "45",
        "",
        "y",                          # confirm-before-write
    )
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script),
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert result.kmz_ingested is True
    assert result.kmz_parsed is True
    # All seven KMZ-known fields accepted from the controller's
    # values.
    assert set(result.answers.flight_fields_from_kmz) == {
        "altitude_m_agl", "gimbal_pitch_deg", "photo_interval_s",
        "speed_m_s", "course_angle_deg", "side_overlap_pct",
        "front_overlap_pct",
    }

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    flight = doc["flight"]
    assert flight["altitude_m_agl"] == 42.0
    assert flight["gimbal_pitch_deg"] == -90.0
    assert flight["photo_interval_s"] == 2.5
    assert flight["flight_speed_m_s"] == 5.5
    assert flight["course_angle_deg"] == 120.0
    assert flight["side_overlap_pct"] == 80.0
    assert flight["front_overlap_pct"] == 75.0
    # Pre-existing [flight] fields round-trip untouched.
    assert flight["aircraft"] == "M3T"
    assert flight["pilot"] == "T. Tester"
    assert flight["date"] == "2026-06-06"

    # Audit event records the per-field KMZ provenance.
    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert events[0]["details"]["kmz_parsed"] is True
    assert set(events[0]["details"]["flight_fields_from_kmz"]) == {
        "altitude_m_agl", "gimbal_pitch_deg", "photo_interval_s",
        "speed_m_s", "course_angle_deg", "side_overlap_pct",
        "front_overlap_pct",
    }


def test_wizard_operator_overrides_kmz_altitude(site_dir) -> None:
    """Operator types a new altitude value instead of accepting the
    KMZ default → [flight].altitude_m_agl = the typed value + the
    audit event omits altitude_m_agl from flight_fields_from_kmz
    (the field is auditable as 'operator confirmed via keyboard')."""
    relpath = _write_kmz_in_site(site_dir)
    script = (
        "J. Martinez", "2026-06-06T14:00:00Z",
        relpath,
        "y",                          # use KMZ values
        "45",                         # override altitude (KMZ says 42)
        "", "", "", "", "", "",       # accept remaining KMZ defaults
        "0.88", "10.0",
        "750", "Apogee MP-100", "MP100-A-1234", "2026-01-15",
        "3.0", "6.0", "45",
        "",
        "y",
    )
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script),
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert "altitude_m_agl" not in result.answers.flight_fields_from_kmz
    assert "gimbal_pitch_deg" in result.answers.flight_fields_from_kmz

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert doc["flight"]["altitude_m_agl"] == 45.0


def test_wizard_operator_declines_kmz_block(site_dir) -> None:
    """Operator answers 'n' to 'use KMZ values?' → [flight] block
    KMZ-known fields stay at the existing site.toml values + the
    flight_fields_from_kmz list is empty."""
    relpath = _write_kmz_in_site(site_dir)
    script = (
        "J. Martinez", "2026-06-06T14:00:00Z",
        relpath,
        "n",                          # decline KMZ values
        "0.88", "10.0",
        "750", "Apogee MP-100", "MP100-A-1234", "2026-01-15",
        "3.0", "6.0", "45",
        "",
        "y",
    )
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script),
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert result.answers.flight_fields_from_kmz == ()

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    # site_dir fixture sets altitude_m_agl = 40; KMZ would have
    # overwritten to 42 if accepted.
    assert doc["flight"]["altitude_m_agl"] == 40


# ---------------------------------------------------------------------------
# Confirm-before-write
# ---------------------------------------------------------------------------


def test_wizard_confirm_declined_writes_nothing(site_dir) -> None:
    """Operator answers 'n' at the confirm-before-write prompt →
    no TOML written, no audit event emitted, aborted_reason set."""
    script = (
        "J. Martinez", "2026-06-06T14:00:00Z",
        "",
        "0.88", "10.0",
        "750", "Apogee MP-100", "MP100-A-1234", "2026-01-15",
        "3.0", "6.0", "45",
        "",
        "n",                          # decline write
    )
    before = (site_dir / "site.toml").read_bytes()
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script),
        audit_emit=audit_emit,
    )
    assert result.written is False
    assert result.aborted_reason == "confirm_declined"
    # File on disk unchanged.
    after = (site_dir / "site.toml").read_bytes()
    assert before == after
    # No audit event emitted on the abort path.
    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert events == []


def test_wizard_iec_stop_path_records_aborted_reason(site_dir) -> None:
    """Existing STOP path (IEC threshold failure, no override) now
    populates aborted_reason='iec_stop' so the operator-visible
    surface can distinguish it from confirm_declined."""
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*_stop_script()),
        audit_emit=audit_emit,
    )
    assert result.written is False
    assert result.aborted_reason == "iec_stop"


# ---------------------------------------------------------------------------
# PR β polish — PRE-FLIGHT-INTAKE-COMPLETED.toml.example drift guard
# ---------------------------------------------------------------------------


def test_preflight_intake_completed_example_parses_as_toml() -> None:
    """The hand-edit reference at
    customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example must
    parse as valid TOML so an operator copy-pasting from it can't
    introduce a syntax error. Drift guard against a future edit that
    breaks the example."""
    import tomllib
    from pathlib import Path

    example = (
        Path(__file__).resolve().parent.parent
        / "customers" / "_template"
        / "PRE-FLIGHT-INTAKE-COMPLETED.toml.example"
    )
    assert example.is_file(), f"example file missing: {example}"
    doc = tomllib.loads(example.read_text(encoding="utf-8"))

    # The three blocks the wizard would write.
    assert "pre_flight_gate" in doc
    assert "acquisition" in doc
    assert "flight" in doc
    # Load-bearing checklist field that unlocks tnv.analyze.
    assert doc["pre_flight_gate"].get("checklist_completed") is True


# ---------------------------------------------------------------------------
# Sun elevation derived from the frames (PR-1 of the intake auto-population arc)
# ---------------------------------------------------------------------------


def _fake_derivation(min_deg=67.0, median_deg=69.2, max_deg=71.0):
    """A stand-in FlightSunElevation. The astronomy itself is covered by
    tests/test_solar_position.py; these tests cover the WIRING."""
    from datetime import datetime, timezone

    from tnv.solar_position import FlightSunElevation
    return FlightSunElevation(
        min_deg=min_deg, median_deg=median_deg, max_deg=max_deg,
        n_frames_used=25,
        first_utc=datetime(2026, 7, 31, 17, 35, 43, tzinfo=timezone.utc),
        last_utc=datetime(2026, 7, 31, 17, 59, 43, tzinfo=timezone.utc),
        lat_deg=32.1125, lon_deg=-102.5557,
    )


def _script_accepting_derived_sun() -> tuple[str, ...]:
    """Clean-pass script, but pressing Enter at the sun prompt to accept."""
    lines = list(_clean_pass_script())
    lines[_sun_elevation_index()] = ""   # accept the offered default
    return tuple(lines)


def _add_frames_dir(site_dir: Path, frames_dir: str) -> None:
    with open(site_dir / "site.toml", "a", encoding="utf-8") as f:
        f.write(f'\n[detect.rjpeg_frame]\nframes_dir = "{frames_dir}"\n')


def test_sun_elevation_default_comes_from_the_frames(site_dir, monkeypatch) -> None:
    """Enter at the sun prompt accepts the DERIVED value, not a typed one."""
    _add_frames_dir(site_dir, "D:/DCIM/whatever")
    import tnv.solar_position as sp
    monkeypatch.setattr(sp, "derive_flight_sun_elevation", lambda *a, **k: _fake_derivation())

    result = run_wizard(
        site_dir,
        prompt=_scripted_prompt(*_script_accepting_derived_sun()),
        audit_emit=audit_emit,
    )
    assert result.written is True

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    # The MINIMUM is what lands, because the IEC criterion is a floor.
    assert doc["acquisition"]["sun_elevation_deg"] == 67.0
    assert result.answers.sun_elevation_from_frames is True


def test_typed_sun_elevation_is_not_marked_as_derived(site_dir, monkeypatch) -> None:
    """Provenance must track how the value was OBTAINED, not what it equals.

    Mirrors the KMZ rule: a typed value that happens to match the derived one
    still counts as typed, because the operator took responsibility for it.
    """
    _add_frames_dir(site_dir, "D:/DCIM/whatever")
    import tnv.solar_position as sp
    monkeypatch.setattr(sp, "derive_flight_sun_elevation", lambda *a, **k: _fake_derivation())

    script = list(_clean_pass_script())
    script[_sun_elevation_index()] = "67.0"  # the SAME number offered
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script), audit_emit=audit_emit)

    assert result.answers.sun_elevation_deg == 67.0
    assert result.answers.sun_elevation_from_frames is False


def test_no_frames_dir_leaves_behaviour_unchanged(site_dir) -> None:
    """Sites without a configured frames dir behave exactly as before."""
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*_clean_pass_script()), audit_emit=audit_emit)
    assert result.written is True
    assert result.answers.sun_elevation_deg == 45.0
    assert result.answers.sun_elevation_from_frames is False


def test_derivation_failure_never_blocks_the_wizard(site_dir, monkeypatch) -> None:
    """A convenience must not be able to take down the pre-flight gate."""
    _add_frames_dir(site_dir, "D:/DCIM/whatever")
    import tnv.solar_position as sp

    def explode(*a, **k):
        raise OSError("SD card yanked mid-read")
    monkeypatch.setattr(sp, "derive_flight_sun_elevation", explode)

    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*_clean_pass_script()), audit_emit=audit_emit)
    assert result.written is True
    assert result.answers.sun_elevation_deg == 45.0
    assert result.answers.sun_elevation_from_frames is False


def test_disagreement_with_stored_value_is_surfaced(site_dir, monkeypatch, capsys) -> None:
    """A stored value that contradicts the frames must be shown, not silently replaced."""
    _add_frames_dir(site_dir, "D:/DCIM/whatever")
    with open(site_dir / "site.toml", "a", encoding="utf-8") as f:
        f.write('\n[acquisition]\nsun_elevation_deg = 41.0\n')
    import tnv.solar_position as sp
    monkeypatch.setattr(sp, "derive_flight_sun_elevation", lambda *a, **k: _fake_derivation())

    run_wizard(site_dir, prompt=_scripted_prompt(*_script_accepting_derived_sun()),
               audit_emit=audit_emit)
    out = capsys.readouterr().out
    assert "41.0" in out and "disagrees" in out


def test_provenance_reaches_the_audit_payload(site_dir, monkeypatch, tmp_path) -> None:
    """Compliance must be able to tell a computed gate value from an estimated one."""
    _add_frames_dir(site_dir, "D:/DCIM/whatever")
    import tnv.solar_position as sp
    monkeypatch.setattr(sp, "derive_flight_sun_elevation", lambda *a, **k: _fake_derivation())

    captured: list[dict] = []

    def spy(*args, **kwargs):
        captured.append(kwargs.get("details") or {})

    run_wizard(site_dir, prompt=_scripted_prompt(*_script_accepting_derived_sun()),
               audit_emit=spy)
    assert any(d.get("sun_elevation_from_frames") is True for d in captured)


# ---------------------------------------------------------------------------
# Acquisition plausibility findings surfaced at confirm-before-write (PR-2)
# ---------------------------------------------------------------------------


def _script_with_bad_humidity() -> tuple[str, ...]:
    """Clean-pass script; the implausible value is injected into site.toml."""
    return _clean_pass_script()


def test_placeholder_zeros_are_surfaced_before_write(site_dir, capsys) -> None:
    """rh_percent = 0.0 must be shown to the operator, not silently written."""
    with open(site_dir / "site.toml", "a", encoding="utf-8") as f:
        f.write('\n[acquisition]\nrh_percent = 0.0\npressure_hpa = 0.0\n')

    run_wizard(site_dir, prompt=_scripted_prompt(*_clean_pass_script()),
               audit_emit=audit_emit)
    out = capsys.readouterr().out
    assert "rh_percent" in out and "pressure_hpa" in out
    assert "physically impossible" in out


def test_findings_do_not_block_the_write(site_dir) -> None:
    """These are advisory. The operator may have measured something unusual."""
    with open(site_dir / "site.toml", "a", encoding="utf-8") as f:
        f.write('\n[acquisition]\nrh_percent = 0.0\n')

    result = run_wizard(site_dir, prompt=_scripted_prompt(*_clean_pass_script()),
                        audit_emit=audit_emit)
    assert result.written is True


def test_healthy_config_prints_no_findings_block(site_dir, capsys) -> None:
    """A checker that shouts on healthy input gets ignored, and then catches nothing."""
    run_wizard(site_dir, prompt=_scripted_prompt(*_clean_pass_script()),
               audit_emit=audit_emit)
    out = capsys.readouterr().out
    assert "look wrong" not in out


def test_a_broken_checker_cannot_take_down_the_wizard(site_dir, monkeypatch) -> None:
    """An advisory that can crash the wizard is worse than no advisory."""
    import tnv.acquisition_check as ac

    def explode(*a, **k):
        raise RuntimeError("checker bug")
    monkeypatch.setattr(ac, "check_acquisition", explode)

    result = run_wizard(site_dir, prompt=_scripted_prompt(*_clean_pass_script()),
                        audit_emit=audit_emit)
    assert result.written is True


# ---------------------------------------------------------------------------
# IEC gate fails CLOSED on unrecorded conditions (fixed 2026-08-03)
# ---------------------------------------------------------------------------


def _all_conditions_recorded(**overrides) -> WizardAnswers:
    base = dict(irradiance_w_per_m2=750.0, wind_avg_m_per_s=3.0,
                wind_gust_m_per_s=6.0, sun_elevation_deg=45.0)
    base.update(overrides)
    return WizardAnswers(**base)


def test_all_conditions_recorded_and_in_band_passes():
    assert validate_iec_thresholds(_all_conditions_recorded()).ok is True


@pytest.mark.parametrize("missing", [
    "irradiance_w_per_m2", "wind_avg_m_per_s", "wind_gust_m_per_s", "sun_elevation_deg",
])
def test_every_unrecorded_condition_fails_the_gate(missing):
    """An unmeasured condition is UNVERIFIED, not satisfied.

    Before 2026-08-03 only irradiance failed closed; wind and sun elevation used
    `is not None and >`, so absent meant PASS. A flight where nobody measured the
    wind cleared the wind check.
    """
    result = validate_iec_thresholds(_all_conditions_recorded(**{missing: None}))
    assert result.ok is False, f"{missing}=None must fail the gate, not pass it"
    assert any("not recorded" in f for f in result.failures)


def test_unrecorded_and_out_of_band_are_distinct_failures():
    """They call for different actions: go measure it, versus do not fly."""
    absent = validate_iec_thresholds(_all_conditions_recorded(wind_avg_m_per_s=None))
    too_high = validate_iec_thresholds(_all_conditions_recorded(wind_avg_m_per_s=99.0))
    assert any("not recorded" in f for f in absent.failures)
    assert not any("not recorded" in f for f in too_high.failures)
    assert any("maximum" in f for f in too_high.failures)


def test_failure_message_points_at_the_documented_escape_hatch():
    """An operator who genuinely cannot measure must be told the supported path."""
    result = validate_iec_thresholds(_all_conditions_recorded(wind_gust_m_per_s=None))
    assert any("--allow-noncompliant" in f for f in result.failures)


def test_absent_sun_elevation_mentions_that_it_is_derivable():
    """It is derived from the frames, so the fix is usually 'configure frames_dir'."""
    result = validate_iec_thresholds(_all_conditions_recorded(sun_elevation_deg=None))
    msg = next(f for f in result.failures if "sun elevation" in f)
    assert "DERIVED" in msg


def test_all_conditions_absent_reports_all_four():
    """One field at a time would send the operator back four times."""
    result = validate_iec_thresholds(WizardAnswers())
    assert len([f for f in result.failures if "not recorded" in f]) == 4
