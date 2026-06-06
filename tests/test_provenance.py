"""Tests for the radiometric provenance appendix.

Covers:
* :func:`tnv.provenance.build_provenance_report` — reads the three
  calibration / extraction events out of an audit log + projects them
  to the appendix dataclass. Each event is optional; all three absent
  yields a blank report with ``available=False``.
* :func:`tnv.provenance.provenance_template_payload` — projects the
  dataclass into a Jinja2-friendly dict the templates consume.
* End-to-end PDF rendering (`tnv.report.render_html`) + portal
  rendering (`tnv.customer_portal.render_portal`) both populate the
  appendix section from the audit log.

Pure unit work — no network IO, no PDF binary, no Edge invocation.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tnv.audit_log import emit as audit_emit
from tnv.provenance import (
    CalibrationField,
    ProvenanceReport,
    build_provenance_report,
    provenance_template_payload,
)


# ---------------------------------------------------------------------------
# build_provenance_report — empty / absent audit log
# ---------------------------------------------------------------------------


def test_build_provenance_report_returns_unavailable_when_no_audit_log(
    tmp_path,
) -> None:
    report = build_provenance_report(tmp_path)
    assert report.available is False
    assert report.sdk_shim_label == ""
    assert report.formula_version == ""
    assert report.calibration_fields == ()


def test_build_provenance_report_unavailable_when_audit_log_has_unrelated_events(
    tmp_path,
) -> None:
    # Audit log exists + has events, but none of the three provenance
    # event types. Still surfaces as unavailable so the template doesn't
    # render a half-populated appendix.
    audit_emit(
        tmp_path,
        event_type="pipeline.run_started",
        severity="info",
        tenant_id="acme",
        site_id="acme-001",
        mission_id="2026-06-06",
        domain="solar",
        actor="test",
        details={},
    )
    report = build_provenance_report(tmp_path)
    assert report.available is False


# ---------------------------------------------------------------------------
# Helpers — emit the three provenance events for tests
# ---------------------------------------------------------------------------


def _emit_source_resolved(site_dir: Path, **overrides) -> None:
    details = {
        "emissivity_source": "acquisition",
        "emissivity_value": 0.88,
        "sensor_calibration_id_source": "acquisition",
        "calibration_date_source": "acquisition",
        "nuc_last_done_source": "exif",
        "nuc_last_done_value": "2026-05-30T14:22:00+00:00",
    }
    details.update(overrides)
    audit_emit(
        site_dir,
        event_type="calibration.source_resolved",
        severity="info",
        tenant_id="acme",
        site_id="acme-001",
        mission_id="2026-06-06",
        domain="solar",
        actor="test",
        details=details,
    )


def _emit_atmospheric(site_dir: Path, **overrides) -> None:
    details = {
        "rh_percent": 45.0,
        "air_temp_c": 28.0,
        "pressure_hpa": 1013.25,
        "distance_m": 40.0,
        "distance_source": "exif",
        "transmittance": 0.92,
        "formula_version": "iec-ts-62446-3-annex-b-flir-atm-v1",
    }
    details.update(overrides)
    audit_emit(
        site_dir,
        event_type="calibration.atmospheric_transmittance_resolved",
        severity="info",
        tenant_id="acme",
        site_id="acme-001",
        mission_id="2026-06-06",
        domain="solar",
        actor="test",
        details=details,
    )


def _emit_radiometric(site_dir: Path, **overrides) -> None:
    details = {
        "frame_count": 1240,
        "vendor_counts": {"dji": 1240},
        "planck_constants_sample": {"R1": 16923, "R2": 0.0123, "B": 1428.0, "F": 1.0, "O": -7340},
        "per_pixel_stats": {"min_c": -8.0, "max_c": 87.0, "mean_c": 41.0, "frames_with_stats": 1240},
        "formula_version": "flir-atm-via-flirpy-0.6",
    }
    details.update(overrides)
    audit_emit(
        site_dir,
        event_type="extraction.radiometric_inverted",
        severity="info",
        tenant_id="acme",
        site_id="acme-001",
        mission_id="2026-06-06",
        domain="substation",
        actor="test",
        details=details,
    )


# ---------------------------------------------------------------------------
# build_provenance_report — present events
# ---------------------------------------------------------------------------


def test_build_with_all_three_events_present(tmp_path) -> None:
    _emit_source_resolved(tmp_path)
    _emit_atmospheric(tmp_path)
    _emit_radiometric(tmp_path)

    report = build_provenance_report(tmp_path)

    assert report.available is True
    assert "DJI Thermal SDK" in report.sdk_shim_label
    assert report.vendor_counts == {"dji": 1240}
    assert report.frame_count == 1240
    assert report.formula_version == "iec-ts-62446-3-annex-b-flir-atm-v1"
    assert "IEC TS 62446-3" in report.formula_label
    assert report.transmittance == 0.92
    assert report.distance_m == 40.0
    assert "EXIF" in report.distance_source_label

    # Five rows: emissivity, sensor_calibration_id, calibration_date, NUC,
    # distance (since atmospheric event is present).
    names = [f.field_name for f in report.calibration_fields]
    assert names == [
        "Emissivity", "Sensor calibration ID", "Sensor calibration date",
        "Last NUC", "Distance (atmospheric correction)",
    ]

    emissivity_row = report.calibration_fields[0]
    assert emissivity_row.value == "0.88"
    assert emissivity_row.source == "acquisition"
    assert "Operator-supplied" in emissivity_row.source_label

    nuc_row = report.calibration_fields[3]
    assert nuc_row.source == "exif"
    assert "EXIF-derived" in nuc_row.source_label
    assert nuc_row.value == "2026-05-30T14:22:00+00:00"


def test_build_with_source_resolved_only_skips_distance_row(tmp_path) -> None:
    # Ortho-only / pre-shim site: only calibration.source_resolved fires.
    # The appendix renders the four calibration rows + an empty SDK
    # identity (radiometric_inverted absent → unknown / IEC fallback).
    _emit_source_resolved(tmp_path)
    report = build_provenance_report(tmp_path)

    assert report.available is True
    # Distance row is gated on atmospheric event presence.
    assert len(report.calibration_fields) == 4
    assert report.distance_m is None
    assert report.transmittance is None
    assert report.formula_version == ""


def test_build_with_atmospheric_event_only_uses_iec_label(tmp_path) -> None:
    # R-JPEG run without the SDK-shim emit yet (solar today per the
    # SDK-shim memo's Q1 deferral). The formula version is on file +
    # the appendix labels the SDK as IEC Annex B.
    _emit_atmospheric(tmp_path)
    report = build_provenance_report(tmp_path)

    assert report.available is True
    assert "IEC TS 62446-3" in report.sdk_shim_label
    assert report.vendor_counts == {}
    assert report.frame_count == 0
    assert report.formula_version == "iec-ts-62446-3-annex-b-flir-atm-v1"


def test_build_uses_last_event_when_multiple_present(tmp_path) -> None:
    # Re-running detect against the same site appends fresh events.
    # The appendix surfaces the latest run's provenance so a parameter
    # change is reflected in the next report.
    _emit_source_resolved(tmp_path, emissivity_value=0.85)
    _emit_source_resolved(tmp_path, emissivity_value=0.92)
    report = build_provenance_report(tmp_path)

    assert report.calibration_fields[0].value == "0.92"


def test_build_handles_missing_value_fields(tmp_path) -> None:
    # NUC missing + emissivity fell back to IEC default.
    _emit_source_resolved(
        tmp_path,
        emissivity_source="iec_default",
        nuc_last_done_source="missing",
        nuc_last_done_value=None,
    )
    report = build_provenance_report(tmp_path)
    assert report.available is True

    emissivity = report.calibration_fields[0]
    assert "IEC" in emissivity.source_label

    nuc = report.calibration_fields[3]
    assert nuc.source == "missing"
    assert nuc.value == "Not recorded"


def test_build_handles_malformed_vendor_counts(tmp_path) -> None:
    # vendor_counts written by a future emit may carry non-int values
    # under malformed conditions; the coercion just drops them.
    _emit_radiometric(
        tmp_path, vendor_counts={"dji": "not-a-number", "flir": 240},
    )
    report = build_provenance_report(tmp_path)
    assert report.vendor_counts == {"flir": 240}


# ---------------------------------------------------------------------------
# provenance_template_payload
# ---------------------------------------------------------------------------


def test_template_payload_unavailable_carries_safe_defaults() -> None:
    payload = provenance_template_payload(ProvenanceReport(available=False))
    assert payload["available"] is False
    assert payload["sdk_shim_label"] == ""
    assert payload["vendor_counts"] == {}
    assert payload["transmittance_pct"] == ""
    assert payload["calibration_fields"] == []


def test_template_payload_formats_transmittance_as_percent(tmp_path) -> None:
    _emit_atmospheric(tmp_path, transmittance=0.873)
    report = build_provenance_report(tmp_path)
    payload = provenance_template_payload(report)
    assert payload["transmittance_pct"] == "87.3%"


def test_template_payload_projects_calibration_fields(tmp_path) -> None:
    _emit_source_resolved(tmp_path)
    payload = provenance_template_payload(build_provenance_report(tmp_path))
    fields = payload["calibration_fields"]
    assert isinstance(fields, list)
    assert all(set(f.keys()) == {"field_name", "value", "source", "source_label"} for f in fields)


# ---------------------------------------------------------------------------
# PDF render integration
# ---------------------------------------------------------------------------


@pytest.fixture
def synthetic_site(tmp_path) -> Path:
    """Minimal site_dir the renderer can consume — copies the shape
    `tests/test_report.py::synthetic_site` uses so the test stays in
    lockstep with the canonical renderer fixture."""
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "analysis").mkdir()
    site_dir.joinpath("site.toml").write_text(
        """
[site]
name        = "Synthetic"
short_id    = "synth-001"
capacity_mw = 100
location    = "TX"

[customer]
slug      = ""
name      = "Test Customer"
logo_path = ""

[flight]
date              = "2026-05-30"
pilot             = "A. Pilot"
pilot_credential  = "Part 107"
aircraft          = "M3T"
altitude_m_agl    = 40
thermal_gsd_cm    = 4.7
overlap           = "80 / 80"
photogrammetry    = "DJI Terra"

[loss_model]
module_w_dc                  = 550
specific_yield_kwh_per_kw    = 1800
tariff_usd_per_kwh           = 0.052
performance_ratio            = 0.83

[acquisition]
irradiance_w_per_m2     = 750
wind_avg_m_per_s        = 3.0
wind_gust_m_per_s       = 6.0
ambient_c_takeoff       = 28
ambient_c_landing       = 30
reflected_temp_c        = 12
notes                   = ""
""".strip(),
        encoding="utf-8",
    )
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps([{
            "id": "a1", "lat": 32.0, "lon": -102.0, "delta_t_c": 22.0,
            "class_slug": "bypass_diode", "class_name": "Bypass diode",
            "severity": "High", "confidence": 0.95,
            "recommended_action": "Replace module",
            "production_derate": 0.33,
            "address": "INV-01 / STR-01 / MOD-01",
            "kw_affected": 0.4, "annual_loss_usd": 30.0, "priority": "P0",
        }]),
        encoding="utf-8",
    )
    (site_dir / "analysis" / "summary.json").write_text(
        json.dumps({
            "anomaly_count": 1, "high_severity_count": 1,
            "affected_kw": 0.4, "annual_revenue_loss_usd": 30.0,
            "p1_recoverable_annual_usd": 30.0,
            "by_class": [{
                "class_slug": "bypass_diode", "class_name": "Bypass diode",
                "severity": "High", "priority": "P0", "count": 1,
                "kw_affected": 0.4, "annual_loss_usd": 30.0,
            }],
            "priority_actions": [],
            "headline": "1 anomaly identified.",
        }),
        encoding="utf-8",
    )
    return site_dir


def test_render_html_includes_appendix_header_when_audit_log_absent(
    synthetic_site,
) -> None:
    from tnv.report import render_html
    html = render_html(synthetic_site, generated_at="2026-06-06 22:30").read_text("utf-8")
    assert "Appendix A — Radiometric provenance" in html
    assert "No audit-log provenance recorded" in html


def test_render_html_includes_appendix_summary_when_events_present(
    synthetic_site,
) -> None:
    from tnv.report import render_html
    _emit_source_resolved(synthetic_site)
    _emit_atmospheric(synthetic_site)
    _emit_radiometric(synthetic_site)

    html = render_html(synthetic_site, generated_at="2026-06-06 22:30").read_text("utf-8")
    assert "Appendix A — Radiometric provenance" in html
    assert "DJI Thermal SDK" in html
    # Calibration table populates with the source labels.
    assert "Operator-supplied (intake)" in html
    assert "EXIF-derived (per-frame DJI tag)" in html
    # IEC formula version surfaces in the summary card.
    assert "iec-ts-62446-3-annex-b-flir-atm-v1" in html
    # Frame count + transmittance render.
    assert "1240" in html
    assert "92.0%" in html


# ---------------------------------------------------------------------------
# Customer portal render integration
# ---------------------------------------------------------------------------


def test_render_portal_includes_appendix_when_audit_log_absent(
    synthetic_site,
) -> None:
    from tnv.customer_portal import render_portal
    html = render_portal(synthetic_site, generated_at="2026-06-06 22:30").read_text("utf-8")
    assert "Appendix A — Radiometric provenance" in html
    assert "No audit-log provenance recorded" in html


def test_render_portal_includes_appendix_summary_when_events_present(
    synthetic_site,
) -> None:
    from tnv.customer_portal import render_portal
    _emit_source_resolved(synthetic_site)
    _emit_atmospheric(synthetic_site)
    _emit_radiometric(synthetic_site)

    html = render_portal(synthetic_site, generated_at="2026-06-06 22:30").read_text("utf-8")
    assert "Appendix A — Radiometric provenance" in html
    assert "DJI Thermal SDK" in html
    assert "Operator-supplied (intake)" in html
    assert "EXIF-derived (per-frame DJI tag)" in html
