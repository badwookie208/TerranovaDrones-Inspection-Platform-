"""Tests for the pre-flight gate + DJI Pilot 2 KMZ ingest.

Covers:
* :func:`tnv.preflight.read_preflight_checklist` — TOML block
  projection + gate_satisfied logic (confirmed | bypass+reason | else).
* :func:`tnv.preflight.parse_dji_pilot2_mission` — KMZ parsing
  against a hand-built fixture; missing file / corrupt zip / missing
  waylines.wpml / bad XML all surface as parse_error (never raise).
* :func:`tnv.preflight.run_preflight_gate` — block / pass paths;
  mismatches between site.toml [flight] + KMZ values; audit emit.
* :func:`tnv.preflight.enforce_preflight_gate` — raises
  PreflightGateError when blocked.
* End-to-end ``tnv.analyze.run`` rejects un-confirmed sites and runs
  on bypassed sites.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from tnv.audit_log import emit as audit_emit, read_events
from tnv.preflight import (
    DjiMissionTemplate,
    PreflightChecklist,
    PreflightGateError,
    PreflightGateResult,
    enforce_preflight_gate,
    parse_dji_pilot2_mission,
    read_preflight_checklist,
    run_preflight_gate,
)


# ---------------------------------------------------------------------------
# read_preflight_checklist + gate_satisfied
# ---------------------------------------------------------------------------


def test_read_checklist_empty_when_block_missing() -> None:
    checklist = read_preflight_checklist({})
    assert checklist.checklist_completed is False
    assert checklist.bypass is False
    assert checklist.gate_satisfied is False


def test_read_checklist_projects_all_fields() -> None:
    cfg = {
        "pre_flight_gate": {
            "checklist_completed": True,
            "confirmed_by": "J. Martinez",
            "confirmed_at_utc": "2026-05-30T12:00:00Z",
            "dji_pilot2_mission": "logs/mission.kmz",
        }
    }
    checklist = read_preflight_checklist(cfg)
    assert checklist.checklist_completed is True
    assert checklist.confirmed_by == "J. Martinez"
    assert checklist.confirmed_at_utc == "2026-05-30T12:00:00Z"
    assert checklist.dji_pilot2_mission_path == "logs/mission.kmz"
    assert checklist.gate_satisfied is True


def test_gate_satisfied_via_bypass_requires_reason() -> None:
    # bypass=true with empty reason → still blocks.
    blocking = PreflightChecklist(bypass=True, bypass_reason="")
    assert blocking.gate_satisfied is False
    # bypass=true with reason → passes.
    passing = PreflightChecklist(bypass=True, bypass_reason="legacy fixture")
    assert passing.gate_satisfied is True


# ---------------------------------------------------------------------------
# parse_dji_pilot2_mission
# ---------------------------------------------------------------------------


_WAYLINES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"
     xmlns:wpml="http://www.dji.com/wpmz/1.0.2">
  <Document>
    <wpml:missionConfig>
      <wpml:globalHeight>40.0</wpml:globalHeight>
      <wpml:autoFlightSpeed>5.0</wpml:autoFlightSpeed>
      <wpml:globalWaypointHeadingAngle>90.0</wpml:globalWaypointHeadingAngle>
      <wpml:gimbalPitchAngle>-90.0</wpml:gimbalPitchAngle>
      <wpml:imageInterval>2.0</wpml:imageInterval>
      <wpml:imageFormat>wide,ir</wpml:imageFormat>
      <wpml:overlap>
        <wpml:orthoLidarOverlapW>80.0</wpml:orthoLidarOverlapW>
        <wpml:orthoLidarOverlapH>80.0</wpml:orthoLidarOverlapH>
      </wpml:overlap>
    </wpml:missionConfig>
    <wpml:Placemark><wpml:index>0</wpml:index></wpml:Placemark>
    <wpml:Placemark><wpml:index>1</wpml:index></wpml:Placemark>
    <wpml:Placemark><wpml:index>2</wpml:index></wpml:Placemark>
  </Document>
</kml>
"""


def _write_kmz(path: Path, xml: str = _WAYLINES_XML) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("wpmz/waylines.wpml", xml)
    return path


def test_parse_kmz_extracts_all_fields(tmp_path) -> None:
    kmz = _write_kmz(tmp_path / "mission.kmz")
    mission = parse_dji_pilot2_mission(kmz)

    assert mission.available is True
    assert mission.parse_error == ""
    assert mission.altitude_m_agl == 40.0
    assert mission.gimbal_pitch_deg == -90.0
    assert mission.photo_interval_s == 2.0
    assert mission.auto_flight_speed_m_s == 5.0
    assert mission.course_angle_deg == 90.0
    assert mission.side_overlap_pct == 80.0
    assert mission.front_overlap_pct == 80.0
    assert mission.payload_image_format == "wide,ir"
    assert mission.waypoint_count == 3


def test_parse_kmz_missing_file_returns_error(tmp_path) -> None:
    mission = parse_dji_pilot2_mission(tmp_path / "nope.kmz")
    assert mission.available is False
    assert "file not found" in mission.parse_error


def test_parse_kmz_bad_zip_returns_error(tmp_path) -> None:
    kmz = tmp_path / "bad.kmz"
    kmz.write_bytes(b"not a zip")
    mission = parse_dji_pilot2_mission(kmz)
    assert mission.available is False
    assert "bad zip" in mission.parse_error


def test_parse_kmz_missing_waylines_returns_error(tmp_path) -> None:
    kmz = tmp_path / "no-waylines.kmz"
    with zipfile.ZipFile(kmz, "w") as zf:
        zf.writestr("wpmz/template.kml", "<kml/>")
    mission = parse_dji_pilot2_mission(kmz)
    assert mission.available is False
    assert "member missing" in mission.parse_error


def test_parse_kmz_bad_xml_returns_error(tmp_path) -> None:
    kmz = _write_kmz(tmp_path / "bad-xml.kmz", xml="<not><valid>")
    mission = parse_dji_pilot2_mission(kmz)
    assert mission.available is False
    assert "XML parse error" in mission.parse_error


def test_parse_kmz_missing_optional_fields_falls_through(tmp_path) -> None:
    xml = """<?xml version="1.0"?>
<kml xmlns="http://www.opengis.net/kml/2.2"
     xmlns:wpml="http://www.dji.com/wpmz/1.0.2">
  <Document><wpml:missionConfig/></Document>
</kml>
"""
    kmz = _write_kmz(tmp_path / "minimal.kmz", xml=xml)
    mission = parse_dji_pilot2_mission(kmz)
    assert mission.available is True
    assert mission.altitude_m_agl is None
    assert mission.gimbal_pitch_deg is None
    assert mission.waypoint_count == 0


# ---------------------------------------------------------------------------
# run_preflight_gate
# ---------------------------------------------------------------------------


def _audit_recorded(site_dir: Path) -> list[dict]:
    return read_events(site_dir, event_type="pipeline.preflight_gate_fired")


def test_run_gate_blocks_when_checklist_absent(tmp_path) -> None:
    result = run_preflight_gate(tmp_path, {}, audit_emit=audit_emit)
    assert result.blocked is True
    assert any("checklist confirmation" in r for r in result.reasons)

    events = _audit_recorded(tmp_path)
    assert len(events) == 1
    assert events[0]["severity"] == "warning"
    assert events[0]["details"]["blocked"] is True


def test_run_gate_blocks_when_bypass_lacks_reason(tmp_path) -> None:
    cfg = {"pre_flight_gate": {"bypass": True, "bypass_reason": ""}}
    result = run_preflight_gate(tmp_path, cfg, audit_emit=audit_emit)
    assert result.blocked is True
    assert any("bypass_reason" in r for r in result.reasons)


def test_run_gate_passes_when_checklist_confirmed(tmp_path) -> None:
    cfg = {
        "pre_flight_gate": {
            "checklist_completed": True,
            "confirmed_by": "J. Martinez",
            "confirmed_at_utc": "2026-05-30T12:00:00Z",
        },
        "site": {"short_id": "test"},
    }
    result = run_preflight_gate(tmp_path, cfg, audit_emit=audit_emit)
    assert result.blocked is False
    assert result.reasons == ()

    events = _audit_recorded(tmp_path)
    assert len(events) == 1
    assert events[0]["severity"] == "info"
    assert events[0]["details"]["blocked"] is False
    assert events[0]["details"]["confirmed_by"] == "J. Martinez"


def test_run_gate_passes_with_bypass_and_reason(tmp_path) -> None:
    cfg = {
        "pre_flight_gate": {
            "bypass": True,
            "bypass_reason": "legacy historical fixture",
        }
    }
    result = run_preflight_gate(tmp_path, cfg, audit_emit=audit_emit)
    assert result.blocked is False

    events = _audit_recorded(tmp_path)
    assert events[0]["details"]["bypass"] is True
    assert events[0]["details"]["bypass_reason"] == "legacy historical fixture"


def test_run_gate_with_kmz_detects_altitude_mismatch(tmp_path) -> None:
    kmz = _write_kmz(tmp_path / "mission.kmz")
    cfg = {
        "pre_flight_gate": {
            "checklist_completed": True,
            "dji_pilot2_mission": "mission.kmz",
        },
        "flight": {
            "altitude_m_agl": 60,  # Mission template says 40; 20 m drift.
            "gimbal_pitch_deg": -90,
        },
    }
    result = run_preflight_gate(tmp_path, cfg, audit_emit=audit_emit)
    assert result.blocked is False  # Mismatches don't block.
    assert any("altitude mismatch" in m for m in result.mismatches)
    # KMZ ingest fields populate on the result + audit event.
    assert result.mission.altitude_m_agl == 40.0
    events = _audit_recorded(tmp_path)
    assert events[0]["details"]["dji_pilot2_mission_available"] is True
    assert events[0]["details"]["mismatches"]


def test_run_gate_with_kmz_no_mismatch_when_aligned(tmp_path) -> None:
    kmz = _write_kmz(tmp_path / "mission.kmz")
    cfg = {
        "pre_flight_gate": {
            "checklist_completed": True,
            "dji_pilot2_mission": "mission.kmz",
        },
        "flight": {"altitude_m_agl": 40, "gimbal_pitch_deg": -90},
    }
    result = run_preflight_gate(tmp_path, cfg, audit_emit=audit_emit)
    assert result.blocked is False
    assert result.mismatches == ()


def test_run_gate_with_missing_kmz_does_not_block(tmp_path) -> None:
    cfg = {
        "pre_flight_gate": {
            "checklist_completed": True,
            "dji_pilot2_mission": "missing.kmz",
        }
    }
    result = run_preflight_gate(tmp_path, cfg, audit_emit=audit_emit)
    assert result.blocked is False  # KMZ is best-effort context.
    assert result.mission.available is False
    assert "file not found" in result.mission.parse_error


# ---------------------------------------------------------------------------
# enforce_preflight_gate
# ---------------------------------------------------------------------------


def test_enforce_raises_when_blocked(tmp_path) -> None:
    with pytest.raises(PreflightGateError) as excinfo:
        enforce_preflight_gate(tmp_path, {})
    assert "pre-flight gate blocked" in str(excinfo.value)
    assert excinfo.value.result.blocked is True


def test_gate_error_message_includes_wizard_fix_path(tmp_path) -> None:
    """PR β of the operator-wizard arc points the operator at the
    interactive wizard from the gate-error message; the new-hire
    review's #1 friction point was 'the gate fires but I don't know
    how to satisfy it'. Form updated 2026-06-24 (PR ε of the
    GUI-replaces-CLI doc audit follow-on arc): the GUI panel is
    named first; the shim form `tnv wizard preflight` is the CLI
    fallback."""
    with pytest.raises(PreflightGateError) as excinfo:
        enforce_preflight_gate(tmp_path, {})
    msg = str(excinfo.value)
    # GUI panel named first.
    assert "New Inspection" in msg and "Acquisition conditions" in msg
    # CLI fallback uses the shim form.
    assert "tnv wizard preflight" in msg
    # The paper-form reference for the toml block layout.
    assert "PRE-FLIGHT-INTAKE-COMPLETED.toml.example" in msg


def test_enforce_returns_result_when_passing(tmp_path) -> None:
    cfg = {"pre_flight_gate": {"checklist_completed": True}}
    result = enforce_preflight_gate(tmp_path, cfg)
    assert isinstance(result, PreflightGateResult)
    assert result.blocked is False


# ---------------------------------------------------------------------------
# End-to-end with tnv.analyze.run
# ---------------------------------------------------------------------------


_ANALYZE_SITE_TOML_NO_GATE = """
[site]
name        = "Synthetic"
short_id    = "synth-001"
capacity_mw = 100
location    = "TX"

[customer]
slug      = ""
name      = "Test Customer"

[flight]
date              = "2026-05-30"
aircraft          = "M3T"
altitude_m_agl    = 40

[loss_model]
module_w_dc                  = 400.0
specific_yield_kwh_per_kw    = 1600.0
tariff_usd_per_kwh           = 0.045
performance_ratio            = 0.85

[acquisition]
irradiance_w_per_m2     = 750
"""


_ANALYZE_RAW_ANOMALIES = [
    {
        "id": "a1", "lat": 32.0, "lon": -102.0, "delta_t_c": 22.0,
        "module_id": "MOD-08", "inverter_id": "INV-03",
        "string_id": "STR-12",
    },
]


def _make_analyze_site(tmp_path: Path, *, gate_block: str = "") -> Path:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "analysis").mkdir()
    (site_dir / "site.toml").write_text(
        _ANALYZE_SITE_TOML_NO_GATE + gate_block, encoding="utf-8",
    )
    (site_dir / "analysis" / "raw_anomalies.json").write_text(
        json.dumps(_ANALYZE_RAW_ANOMALIES), encoding="utf-8",
    )
    return site_dir


def test_analyze_run_raises_when_gate_blocks(tmp_path) -> None:
    from tnv.analyze import run
    site_dir = _make_analyze_site(tmp_path)
    with pytest.raises(PreflightGateError):
        run(site_dir)


def test_analyze_run_succeeds_with_bypass(tmp_path) -> None:
    from tnv.analyze import run
    gate = """
[pre_flight_gate]
bypass        = true
bypass_reason = "synthetic test fixture"
"""
    site_dir = _make_analyze_site(tmp_path, gate_block=gate)
    result = run(site_dir)
    assert result["anomaly_count"] == 1
    # Gate emit landed in the audit log on the pass path.
    events = _audit_recorded(site_dir)
    assert len(events) == 1
    assert events[0]["details"]["blocked"] is False
