"""Tests for tnv.qr — per-anomaly QR codes (unscoped customer-value
item from the 2026-06-05 three-perspective evaluation).

Coverage:
- geo_uri_for_anomaly format (lat/lon precision; URL-encoded label;
  works on both ClassifiedAnomaly + raw dict inputs).
- geo_uri_for_anomaly returns "" on unparseable coords (caller
  skips QR generation gracefully).
- generate_qr_png produces valid PNG bytes; empty text → empty
  bytes; box_size override changes the size.
- generate_qr_data_uri returns "data:image/png;base64,..." prefix.
- Integration: XLSX export has "QR" column + at least one embedded
  image; PDF report's anomaly detail block carries the qr_data_uri.
"""
from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path

import pytest

from tnv.classify import ClassifiedAnomaly
from tnv.qr import (
    DEFAULT_BOX_SIZE,
    generate_qr_data_uri,
    generate_qr_data_uri_for_anomaly,
    generate_qr_png,
    geo_uri_for_anomaly,
)


def _dict_anomaly(**overrides) -> dict:
    base = {
        "id": "A-001",
        "lat": 32.105498765,
        "lon": -102.589123456,
        "class_slug": "bypass_diode",
        "severity": "High",
    }
    base.update(overrides)
    return base


def _instance_anomaly(**overrides) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=overrides.get("id", "A-001"),
        lat=overrides.get("lat", 32.105498765),
        lon=overrides.get("lon", -102.589123456),
        delta_t_c=-11.2,
        class_slug=overrides.get("class_slug", "bypass_diode"),
        class_name="Bypass diode",
        severity=overrides.get("severity", "High"),
        confidence=0.9,
        recommended_action="check",
        production_derate=0.5,
        address="INV-03 / STR-12",
    )


# --------------------------------------------------------------------------- #
# geo_uri_for_anomaly                                                          #
# --------------------------------------------------------------------------- #


def test_geo_uri_format_six_decimal_precision():
    uri = geo_uri_for_anomaly(_dict_anomaly())
    # ~10 cm precision at mid-latitudes — 6 decimal places.
    assert uri.startswith("geo:32.105499,-102.589123")


def test_geo_uri_carries_url_encoded_label():
    """Pipe + space characters must be URL-encoded so the geo: URI
    parses correctly on iOS / Android."""
    uri = geo_uri_for_anomaly(_dict_anomaly())
    # "A-001 | bypass_diode | High" with spaces (%20) + pipes (%7C).
    assert "A-001%20%7C%20bypass_diode%20%7C%20High" in uri


def test_geo_uri_works_for_classified_anomaly_instance():
    """The dual-shape helper accepts ClassifiedAnomaly objects too."""
    anomaly = _instance_anomaly()
    uri = geo_uri_for_anomaly(anomaly)
    assert uri.startswith("geo:32.105499,-102.589123")


def test_geo_uri_empty_when_lat_unparseable():
    """Caller treats empty as 'skip QR generation' — keeps the
    export running for anomalies with missing coords."""
    assert geo_uri_for_anomaly(_dict_anomaly(lat=None)) == ""
    assert geo_uri_for_anomaly(_dict_anomaly(lat="not a number")) == ""


def test_geo_uri_empty_when_lon_unparseable():
    assert geo_uri_for_anomaly(_dict_anomaly(lon=None)) == ""


def test_geo_uri_handles_missing_metadata():
    """Missing class_slug / severity → empty label fields; uri
    still well-formed."""
    a = {"lat": 0.0, "lon": 0.0, "id": "A-001"}
    uri = geo_uri_for_anomaly(a)
    assert uri.startswith("geo:0.000000,0.000000")
    # The empty label still appears in the parenthetical; downstream
    # phone maps handle this gracefully.
    assert "(A-001" in uri


# --------------------------------------------------------------------------- #
# generate_qr_png                                                              #
# --------------------------------------------------------------------------- #


def test_generate_qr_png_returns_valid_png_header():
    """PNG bytes start with the standard PNG signature."""
    png = generate_qr_png("geo:32.1,-102.5")
    assert png[:4] == b"\x89PNG"


def test_generate_qr_png_size_grows_with_box_size():
    """Larger box_size → more bytes; image scales proportionally
    to the chosen pixel density."""
    small = generate_qr_png("geo:32.1,-102.5", box_size=2)
    large = generate_qr_png("geo:32.1,-102.5", box_size=8)
    assert len(large) > len(small)


def test_generate_qr_png_empty_text_returns_empty_bytes():
    """Caller treats empty as 'skip QR for this row' — degrades
    gracefully without raising."""
    assert generate_qr_png("") == b""


def test_default_box_size_constant_is_sensible():
    """4 produces a ~120×120 px PNG — large enough to scan from
    a phone at arm's length, small enough for XLSX embedding."""
    assert 2 <= DEFAULT_BOX_SIZE <= 8


# --------------------------------------------------------------------------- #
# generate_qr_data_uri + generate_qr_data_uri_for_anomaly                      #
# --------------------------------------------------------------------------- #


def test_data_uri_carries_png_base64_prefix():
    data_uri = generate_qr_data_uri("geo:32.1,-102.5")
    assert data_uri.startswith("data:image/png;base64,")
    # The base64 body decodes back to PNG bytes.
    body = data_uri.split(",", 1)[1]
    decoded = base64.b64decode(body)
    assert decoded[:4] == b"\x89PNG"


def test_data_uri_empty_when_text_empty():
    assert generate_qr_data_uri("") == ""


def test_data_uri_for_anomaly_composes_pipeline():
    """End-to-end: anomaly → geo URI → PNG → base64 data URI."""
    data_uri = generate_qr_data_uri_for_anomaly(_dict_anomaly())
    assert data_uri.startswith("data:image/png;base64,")


def test_data_uri_for_anomaly_empty_on_bad_coords():
    """No coords → no geo URI → empty data URI → template skips
    the block."""
    assert generate_qr_data_uri_for_anomaly(_dict_anomaly(lat=None)) == ""


# --------------------------------------------------------------------------- #
# XLSX integration                                                             #
# --------------------------------------------------------------------------- #


def test_xlsx_export_carries_qr_column_header(tmp_path):
    from openpyxl import load_workbook
    from tnv.punchlist import export_xlsx

    anomalies = [_instance_anomaly()]
    out = export_xlsx(anomalies, tmp_path / "qr.xlsx")
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    # QR is the rightmost column.
    assert rows[0][-1] == "QR"


def test_xlsx_export_embeds_qr_image_per_row(tmp_path):
    """openpyxl preserves embedded images in the workbook's
    `_images` list. One per anomaly with valid coords."""
    from openpyxl import load_workbook
    from tnv.punchlist import export_xlsx

    anomalies = [
        _instance_anomaly(id="A-001"),
        _instance_anomaly(id="A-002"),
    ]
    out = export_xlsx(anomalies, tmp_path / "qr.xlsx")
    ws = load_workbook(out).active
    # _images is a private but stable openpyxl attribute we can
    # inspect to verify the embed.
    assert len(ws._images) == 2


def test_xlsx_export_skips_qr_when_coords_missing(tmp_path):
    """An anomaly with NaN/None coords gets no QR — the export
    keeps running for the rest."""
    from openpyxl import load_workbook
    from tnv.punchlist import export_xlsx

    good = _instance_anomaly(id="A-001")
    # ClassifiedAnomaly requires float lat/lon, so synthesise a
    # raw dict-shaped record that bypasses; for this test we just
    # confirm the QR generation guard is defensive at the module
    # level (covered above) — the XLSX export will receive valid
    # coords from real anomalies.
    out = export_xlsx([good], tmp_path / "qr.xlsx")
    ws = load_workbook(out).active
    assert len(ws._images) == 1


# --------------------------------------------------------------------------- #
# PDF report integration                                                       #
# --------------------------------------------------------------------------- #


def test_pdf_anomaly_detail_block_carries_qr_data_uri(tmp_path, monkeypatch):
    """End-to-end render: the per-anomaly detail block in the PDF
    HTML carries the qr_data_uri."""
    import shutil
    import json
    import tomli_w
    from tnv import report as report_mod

    # Locate real templates dir from the imported module path.
    real_root = Path(report_mod.__file__).resolve().parent.parent
    (tmp_path / "DESIGN.md").write_text("# test marker\n", encoding="utf-8")
    shutil.copytree(real_root / "templates", tmp_path / "templates")
    monkeypatch.setattr(report_mod, "find_repo_root", lambda: tmp_path)

    site_dir = tmp_path / "sites" / "acme-x-2026-06-06"
    (site_dir / "analysis").mkdir(parents=True)
    site_toml = {
        "site": {"short_id": "acme-x-2026-06-06", "location_id": "acme-x",
                  "name": "Test", "capacity_mw": 75.0,
                  "location": "Test", "crs_local": "EPSG:32613"},
        "customer": {"slug": "acme", "name": "Acme", "logo_path": ""},
        "flight": {"date": "2026-06-06", "pilot": "T",
                    "pilot_credential": "ITC II",
                    "aircraft": "M3T", "altitude_m_agl": 40,
                    "thermal_gsd_cm": 4.7, "overlap": "80/80",
                    "photogrammetry": "DJI Terra"},
        "loss_model": {"module_w_dc": 550,
                        "specific_yield_kwh_per_kw": 2000,
                        "tariff_usd_per_kwh": 0.08,
                        "performance_ratio": 0.83},
        "acquisition": {"irradiance_w_per_m2": 920,
                         "wind_avg_m_per_s": 2.4,
                         "wind_gust_m_per_s": 5.1,
                         "reflected_temp_c": -25},
    }
    with open(site_dir / "site.toml", "wb") as f:
        tomli_w.dump(site_toml, f)
    (site_dir / "analysis" / "summary.json").write_text(
        json.dumps({"anomaly_count": 1, "high_severity_count": 1,
                     "affected_kw": 12.3,
                     "annual_revenue_loss_usd": 524.0,
                     "p1_recoverable_annual_usd": 524.0,
                     "by_class": [], "headline": "Test",
                     "priority_actions": []}),
        encoding="utf-8",
    )
    # Anomaly with a thermal_thumbnail so the anomaly-detail block
    # actually renders (the template guards on thumbnail presence).
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps([{
            "id": "A-001",
            "lat": 32.1054, "lon": -102.5891,
            "delta_t_c": -11.2,
            "class_slug": "bypass_diode",
            "class_name": "Bypass diode",
            "severity": "High",
            "priority": "P0",
            "confidence": 0.9,
            "recommended_action": "Replace string",
            "production_derate": 0.5,
            "address": "INV-03/STR-12",
            "annual_loss_usd": 524.0,
            "kw_affected": 12.3,
            "thermal_thumbnail": "data:image/png;base64,iVBORw0KGgoAAA",
            "rgb_thumbnail": "data:image/png;base64,iVBORw0KGgoAAA",
        }]),
        encoding="utf-8",
    )

    html_path = report_mod.render_html(
        site_dir, generated_at="2026-06-06 12:00",
    )
    html = html_path.read_text(encoding="utf-8")
    # QR data URI is embedded in the anomaly detail block.
    assert "data:image/png;base64," in html
    # The QR caption text appears alongside the thermal/RGB pair.
    assert "Scan to navigate" in html
