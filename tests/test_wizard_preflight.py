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


def _clean_pass_script() -> tuple[str, ...]:
    """Standard happy-path responses: all IEC thresholds satisfied."""
    return (
        "J. Martinez",                # A.1 confirmed_by
        "2026-06-06T14:00:00Z",       # D confirmed_at_utc
        "",                           # A.2 KMZ path (blank → skip)
        "0.88",                       # A.4 emissivity
        "10.0",                       # A.4 reflected_temp_c
        "750",                        # B irradiance
        "3.0",                        # B wind_avg
        "6.0",                        # B wind_gust
        "45",                         # B sun_elevation
        "Clear sky; no soiling.",     # C notes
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
    """Irradiance below threshold → STOP unless overridden."""
    return (
        "J. Martinez",
        "2026-06-06T14:00:00Z",
        "",
        "0.88", "10.0",
        "400",       # irradiance below 600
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
        prompt=_scripted_prompt(*_stop_script()),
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
        prompt=_scripted_prompt(*_stop_script()),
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


def test_wizard_captures_kmz_path(site_dir) -> None:
    script = (
        "J. Martinez", "2026-06-06T14:00:00Z",
        "logs/mission.kmz",      # KMZ path supplied
        "0.88", "10.0",
        "750", "3.0", "6.0", "45",
        "",
    )
    result = run_wizard(
        site_dir, prompt=_scripted_prompt(*script),
        audit_emit=audit_emit,
    )
    assert result.written is True
    assert result.kmz_ingested is True

    import tomllib
    with open(site_dir / "site.toml", "rb") as f:
        doc = tomllib.load(f)
    assert doc["pre_flight_gate"]["dji_pilot2_mission"] == "logs/mission.kmz"

    events = read_events(
        site_dir, event_type="operator.wizard_completed",
    )
    assert events[0]["details"]["kmz_ingested"] is True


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
