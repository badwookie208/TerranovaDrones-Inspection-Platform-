"""Tests for the commissioning-acceptance wizard (Move #5 Phase 1).

Drives the wizard through its `prompt` + `audit_emit` injection seams (no real
stdin / audit-log file), covering the acceptance-prerequisite gate, the
[commissioning] block write, the override path, and the two audit events.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import tomllib

from tnv.wizard import commissioning_acceptance as ca


def _write_site(tmp_path: Path) -> Path:
    site_dir = tmp_path / "sites" / "acme-solar-2026-05-01"
    site_dir.mkdir(parents=True)
    (site_dir / "site.toml").write_text(
        '[customer]\nslug = "acme"\n\n'
        '[site]\nshort_id = "acme-solar-2026-05-01"\n\n'
        '[flight]\ndate = "2026-05-01"\n',
        encoding="utf-8",
    )
    return site_dir


def _scripted(answers):
    it = iter(answers)
    return lambda _label: next(it)


# Passing answers: energized + 750 W/m^2 (>= 600).
_PASS = ["2026-05-01", "Blattner", "y", "750", "Op Alice"]


class _Recorder:
    def __init__(self):
        self.events = []

    def __call__(self, **kwargs):
        self.events.append(kwargs)


def test_gate_pass_writes_commissioning_block(tmp_path):
    site_dir = _write_site(tmp_path)
    rec = _Recorder()
    result = ca.run_wizard(
        site_dir, prompt=_scripted(_PASS), audit_emit=rec,
    )
    assert result.written is True
    assert result.gate.ok is True

    doc = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    block = doc["commissioning"]
    assert block["acceptance_standard"] == "IEC 62446-1"
    assert block["energization_date"] == "2026-05-01"
    assert block["epc_contractor"] == "Blattner"
    assert block["system_energized"] is True
    assert block["irradiance_w_m2"] == 750.0
    assert block["confirmed_by"] == "Op Alice"
    # Unrelated blocks round-trip untouched.
    assert doc["site"]["short_id"] == "acme-solar-2026-05-01"

    # Both audit events fired: started (entry) + signed_off (success).
    types = [e["event_type"] for e in rec.events]
    assert types == [
        "commissioning.acceptance_started",
        "commissioning.acceptance_signed_off",
    ]
    signed = rec.events[1]
    assert signed["details"]["gate_ok"] is True
    assert signed["actor"] == "tnv.wizard.commissioning_acceptance"


def test_gate_fail_not_energized_writes_nothing(tmp_path):
    site_dir = _write_site(tmp_path)
    rec = _Recorder()
    # system_energized = "n" → STOP.
    answers = ["2026-05-01", "Blattner", "n", "750", "Op Alice"]
    result = ca.run_wizard(site_dir, prompt=_scripted(answers), audit_emit=rec)

    assert result.written is False
    assert result.gate.ok is False
    assert result.aborted_reason == "gate_stop"
    doc = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    assert "commissioning" not in doc
    # Only the started event fired (no signed_off on a STOP).
    assert [e["event_type"] for e in rec.events] == [
        "commissioning.acceptance_started"
    ]


def test_gate_fail_low_irradiance_writes_nothing(tmp_path):
    site_dir = _write_site(tmp_path)
    answers = ["2026-05-01", "Blattner", "y", "400", "Op Alice"]  # < 600
    result = ca.run_wizard(site_dir, prompt=_scripted(answers))
    assert result.written is False
    assert any("irradiance" in f for f in result.gate.failures)


def test_override_records_bypass(tmp_path):
    site_dir = _write_site(tmp_path)
    answers = ["2026-05-01", "Blattner", "n", "400", "Op Alice"]  # both fail
    result = ca.run_wizard(
        site_dir,
        prompt=_scripted(answers),
        allow_noncompliant=True,
        bypass_reason="owner-authorized winter acceptance",
    )
    assert result.written is True
    doc = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    block = doc["commissioning"]
    assert block["bypass"] is True
    assert block["bypass_reason"] == "owner-authorized winter acceptance"
    assert len(block["gate_failures"]) == 2


def test_validate_gate_pure():
    ok = ca.validate_gate(
        ca.CommissioningAnswers(system_energized=True, irradiance_w_m2=650)
    )
    assert ok.ok is True
    bad = ca.validate_gate(
        ca.CommissioningAnswers(system_energized=False, irradiance_w_m2=None)
    )
    assert bad.ok is False
    assert len(bad.failures) == 2


def test_missing_site_toml_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        ca.run_wizard(tmp_path / "nope", prompt=_scripted(_PASS))


def test_cli_allow_noncompliant_requires_reason(tmp_path, capsys):
    from tnv.wizard.cli import cli

    site_dir = _write_site(tmp_path)
    rc = cli(["commissioning-acceptance", str(site_dir), "--allow-noncompliant"])
    assert rc == 2
    assert "requires --bypass-reason" in capsys.readouterr().err
