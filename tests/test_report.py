"""
Unit tests for tnv.report.

Coverage:
  - Repo-root and Edge-binary discovery helpers.
  - Branding / customer-logo cascade (site override -> profile -> convention).
  - Conditions table: shape, per-row pass/fail, thresholds sourced from
    config/iec_thresholds.toml (drift guard — these used to be hardcoded).
  - Aircraft -> equipment mapping for the three branches (M3T, M400, other).
  - End-to-end render_html on a synthetic site_dir.
  - html_to_pdf surfaces Edge stderr cleanly on subprocess failure
    (regression test — used to be swallowed inside CalledProcessError).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tnv import report as report_mod
from tnv.report import (
    _build_conditions_table,
    _load_customer_profile,
    _load_iec_thresholds,
    _resolve_customer_logo,
    _terranova_branding,
    find_edge,
    find_repo_root,
    html_to_pdf,
    render_html,
)


# --------------------------------------------------------------------------- #
# Repo-root + Edge discovery                                                   #
# --------------------------------------------------------------------------- #


def test_find_repo_root_locates_project() -> None:
    """Walks up from tnv/report.py until it sees DESIGN.md + templates/."""
    root = find_repo_root()
    assert (root / "DESIGN.md").exists()
    assert (root / "templates").is_dir()


def test_find_edge_returns_first_existing(monkeypatch, tmp_path) -> None:
    fake_edge = tmp_path / "msedge.exe"
    fake_edge.write_bytes(b"")
    monkeypatch.setattr(report_mod, "EDGE_PATHS", [str(fake_edge)])
    assert find_edge() == fake_edge


def test_find_edge_raises_when_no_path_exists(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(report_mod, "EDGE_PATHS", [str(tmp_path / "nowhere.exe")])
    with pytest.raises(FileNotFoundError, match="Microsoft Edge"):
        find_edge()


# --------------------------------------------------------------------------- #
# Branding + customer logo cascade                                             #
# --------------------------------------------------------------------------- #


def test_terranova_branding_finds_logo_when_present(tmp_path) -> None:
    (tmp_path / "assets").mkdir()
    logo = tmp_path / "assets" / "terranova_logo.png"
    logo.write_bytes(b"\x89PNG\r\n\x1a\n")
    assert _terranova_branding(tmp_path) == {"logo_path": str(logo)}


def test_terranova_branding_empty_when_missing(tmp_path) -> None:
    assert _terranova_branding(tmp_path) == {"logo_path": ""}


def test_load_customer_profile_none_for_empty_slug(tmp_path) -> None:
    assert _load_customer_profile(tmp_path, "") is None


def test_load_customer_profile_none_when_file_missing(tmp_path) -> None:
    assert _load_customer_profile(tmp_path, "ghost-customer") is None


def test_load_customer_profile_loads_when_present(tmp_path) -> None:
    cust_dir = tmp_path / "customers" / "acme"
    cust_dir.mkdir(parents=True)
    (cust_dir / "customer.toml").write_text(
        '[branding]\nlogo_path = "logo.png"\n', encoding="utf-8"
    )
    profile = _load_customer_profile(tmp_path, "acme")
    assert profile is not None
    assert profile["branding"]["logo_path"] == "logo.png"


def test_resolve_customer_logo_prefers_profile_path(tmp_path) -> None:
    cust_dir = tmp_path / "customers" / "acme"
    cust_dir.mkdir(parents=True)
    target = cust_dir / "brand.png"
    target.write_bytes(b"")
    profile = {"branding": {"logo_path": "brand.png"}}
    assert _resolve_customer_logo(tmp_path, "acme", profile) == str(target)


def test_resolve_customer_logo_falls_back_to_convention(tmp_path) -> None:
    cust_dir = tmp_path / "customers" / "acme"
    cust_dir.mkdir(parents=True)
    convention = cust_dir / "logo.png"
    convention.write_bytes(b"")
    # Profile path empty -> should hit the convention.
    profile = {"branding": {"logo_path": ""}}
    assert _resolve_customer_logo(tmp_path, "acme", profile) == str(convention)


def test_resolve_customer_logo_empty_when_no_candidates(tmp_path) -> None:
    (tmp_path / "customers" / "acme").mkdir(parents=True)
    profile = {"branding": {}}
    assert _resolve_customer_logo(tmp_path, "acme", profile) == ""


def test_resolve_customer_logo_empty_when_profile_none(tmp_path) -> None:
    assert _resolve_customer_logo(tmp_path, "acme", None) == ""


def test_resolve_customer_logo_empty_when_slug_empty(tmp_path) -> None:
    assert _resolve_customer_logo(tmp_path, "", {"branding": {}}) == ""


# --------------------------------------------------------------------------- #
# IEC thresholds: drift guard between config and report                        #
# --------------------------------------------------------------------------- #


def test_load_iec_thresholds_reads_real_config() -> None:
    """The real iec_thresholds.toml is shipped with the repo."""
    iec = _load_iec_thresholds(find_repo_root())
    assert iec["irradiance_min_w_per_m2"] == 600
    assert iec["wind_avg_max_m_per_s"] == 4.0
    assert iec["wind_gust_max_m_per_s"] == 8.0


def test_load_iec_thresholds_empty_when_no_config(tmp_path) -> None:
    """Defensive: if running outside a repo, return {} instead of raising."""
    assert _load_iec_thresholds(tmp_path) == {}


# --------------------------------------------------------------------------- #
# Conditions table                                                             #
# --------------------------------------------------------------------------- #


def test_conditions_table_has_six_rows() -> None:
    site_cfg = {"acquisition": {}}
    rows = _build_conditions_table(site_cfg, find_repo_root())
    assert len(rows) == 6


def test_conditions_table_missing_values_fail(tmp_path) -> None:
    """An EMPTY ``[acquisition]`` means nothing was recorded — every
    quantitative row must fail.

    🔴 THIS TEST USED TO ASSERT THE BUG::

        # Wind rows pass because 0 <= max — that's a "no wind" reading, not a defect.
        assert by_param["Wind speed (average)"]["passed"] is True

    The fixture is ``{"acquisition": {}}`` — ABSENT, not a recorded zero — so the
    comment described a reading that does not exist. That is the conflation
    itself: ``.get(key, 0)`` turned "nobody measured the wind" into "the wind
    measured 0 m/s", and because wind is a MAXIMUM threshold the invented zero
    was the best possible score. IEC TS 62446-3 REQUIRES wind to be measured, so
    the row printed a non-conformance as conformant.

    The genuine "no wind is not a defect" case is a RECORDED 0.0, which still
    passes — see the test below and ``tests/test_wind_rows_fail_closed.py``.
    """
    rows = _build_conditions_table({"acquisition": {}}, find_repo_root())
    by_param = {r["parameter"]: r for r in rows}
    assert by_param["Irradiance (plane of array)"]["passed"] is False
    assert by_param["Reflected apparent temperature"]["passed"] is False
    assert by_param["Wind speed (average)"]["passed"] is False
    assert by_param["Wind gust"]["passed"] is False


def test_a_recorded_dead_calm_still_passes() -> None:
    """The distinction the test above turns on: a RECORDED 0.0 is a
    measurement, and dead calm is the ideal condition for thermography."""
    rows = _build_conditions_table(
        {"acquisition": {"wind_avg_m_per_s": 0.0, "wind_gust_m_per_s": 0.0}},
        find_repo_root(),
    )
    by_param = {r["parameter"]: r for r in rows}
    assert by_param["Wind speed (average)"]["passed"] is True
    assert by_param["Wind gust"]["passed"] is True


def test_conditions_table_passes_in_range_values() -> None:
    site_cfg = {
        "acquisition": {
            "irradiance_w_per_m2": 750,
            "wind_avg_m_per_s": 3.0,
            "wind_gust_m_per_s": 6.5,
            "reflected_temp_c": 12.0,
        }
    }
    rows = _build_conditions_table(site_cfg, find_repo_root())
    by_param = {r["parameter"]: r for r in rows}
    assert by_param["Irradiance (plane of array)"]["passed"] is True
    assert by_param["Wind speed (average)"]["passed"] is True
    assert by_param["Wind gust"]["passed"] is True
    assert by_param["Reflected apparent temperature"]["passed"] is True


def test_conditions_table_irradiance_threshold_sourced_from_toml() -> None:
    """Drift guard: the >= 600 W/m^2 string is built from the TOML value,
    not hardcoded. If anyone bumps iec_thresholds.toml the report follows."""
    rows = _build_conditions_table({"acquisition": {}}, find_repo_root())
    irr_row = next(r for r in rows if r["parameter"].startswith("Irradiance"))
    iec = _load_iec_thresholds(find_repo_root())
    assert str(iec["irradiance_min_w_per_m2"]) in irr_row["required"]


def test_conditions_table_emissivity_value_sourced_from_toml() -> None:
    rows = _build_conditions_table({"acquisition": {}}, find_repo_root())
    emis_row = next(r for r in rows if r["parameter"].startswith("Emissivity"))
    iec = _load_iec_thresholds(find_repo_root())
    assert str(iec["emissivity_pv_glass"]) in emis_row["measured"]


def test_conditions_table_reflected_temp_25_fails_as_default_marker() -> None:
    """25 °C is the IEC-default-bad sentinel — operator didn't actually measure."""
    site_cfg = {"acquisition": {"reflected_temp_c": 25}}
    rows = _build_conditions_table(site_cfg, find_repo_root())
    refl = next(r for r in rows if r["parameter"].startswith("Reflected"))
    assert refl["passed"] is False


# --------------------------------------------------------------------------- #
# Aircraft -> equipment mapping (via render_html)                              #
# --------------------------------------------------------------------------- #


@pytest.fixture
def synthetic_site(tmp_path) -> Path:
    """Build a minimal but valid site_dir the renderer can consume."""
    site_dir = tmp_path / "synthetic-site"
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
        json.dumps([
            {
                "id": "a1", "lat": 32.0, "lon": -102.0, "delta_t_c": 22.0,
                "class_slug": "bypass_diode",
                "class_name": "Bypass diode",
                "severity": "High",
                "confidence": 0.95,
                "recommended_action": "Replace module",
                "production_derate": 0.33,
                "address": "INV-01 / STR-01 / MOD-01",
                "kw_affected": 0.4,
                "annual_loss_usd": 30.0,
                "priority": "P0",
            }
        ]),
        encoding="utf-8",
    )
    (site_dir / "analysis" / "summary.json").write_text(
        json.dumps({
            "anomaly_count": 1,
            "high_severity_count": 1,
            "affected_kw": 0.4,
            "annual_revenue_loss_usd": 30.0,
            "p1_recoverable_annual_usd": 30.0,
            "by_class": [{
                "class_slug": "bypass_diode",
                "class_name": "Bypass diode",
                "severity": "High",
                "priority": "P0",
                "count": 1,
                "kw_affected": 0.4,
                "annual_loss_usd": 30.0,
            }],
            "priority_actions": [],
            "headline": "1 anomaly identified, 1 requiring near-term intervention.",
        }),
        encoding="utf-8",
    )
    return site_dir


def test_render_html_writes_deliverable(synthetic_site: Path) -> None:
    html_path = render_html(synthetic_site)
    assert html_path.exists()
    assert html_path.name == "synth-001-inspection-report.html"
    # CSS copied alongside so the <link> resolves on disk.
    assert (synthetic_site / "deliverable" / "report.css").exists()


def test_render_html_contains_site_and_customer(synthetic_site: Path) -> None:
    html_path = render_html(synthetic_site)
    body = html_path.read_text(encoding="utf-8")
    assert "Synthetic" in body
    assert "Test Customer" in body
    assert "SYNTH-001" in body  # report.id = short_id.upper()


def test_render_html_aircraft_m3t_payload_label(synthetic_site: Path) -> None:
    body = render_html(synthetic_site).read_text(encoding="utf-8")
    assert "DJI M3T integrated" in body
    assert "640 x 512" in body


def test_render_html_aircraft_m400_payload_label(synthetic_site: Path) -> None:
    site_toml = synthetic_site / "site.toml"
    site_toml.write_text(
        site_toml.read_text(encoding="utf-8").replace(
            'aircraft          = "M3T"', 'aircraft          = "M400 H30T"'
        ),
        encoding="utf-8",
    )
    body = render_html(synthetic_site).read_text(encoding="utf-8")
    assert "DJI H30T" in body
    assert "1280 x 1024" in body


def test_render_html_aircraft_unknown_falls_through(synthetic_site: Path) -> None:
    site_toml = synthetic_site / "site.toml"
    site_toml.write_text(
        site_toml.read_text(encoding="utf-8").replace(
            'aircraft          = "M3T"', 'aircraft          = "Custom-X"'
        ),
        encoding="utf-8",
    )
    body = render_html(synthetic_site).read_text(encoding="utf-8")
    # Falls through to passing aircraft string as payload + "Not specified" sensor.
    assert "Custom-X" in body


# --------------------------------------------------------------------------- #
# html_to_pdf: stderr surfacing (regression)                                   #
# --------------------------------------------------------------------------- #


def test_html_to_pdf_surfaces_edge_stderr(monkeypatch, tmp_path) -> None:
    """Regression: Edge failures used to bubble up as bare CalledProcessError
    with stderr hidden inside the exception. Now they raise RuntimeError
    with the decoded stderr in the message."""
    fake_edge = tmp_path / "msedge.exe"
    fake_edge.write_bytes(b"")
    monkeypatch.setattr(report_mod, "EDGE_PATHS", [str(fake_edge)])

    def fake_run(*args, **kwargs):
        raise subprocess.CalledProcessError(
            returncode=1,
            cmd=args[0] if args else [],
            output=b"",
            stderr=b"edge died: out of memory",
        )

    monkeypatch.setattr(report_mod.subprocess, "run", fake_run)

    html_path = tmp_path / "x.html"
    html_path.write_text("<html/>", encoding="utf-8")

    with pytest.raises(RuntimeError) as exc_info:
        html_to_pdf(html_path)
    assert "edge died: out of memory" in str(exc_info.value)
    assert "exit 1" in str(exc_info.value)


def test_html_to_pdf_raises_when_pdf_not_produced(monkeypatch, tmp_path) -> None:
    """Successful subprocess but no PDF on disk -> RuntimeError, not silent."""
    fake_edge = tmp_path / "msedge.exe"
    fake_edge.write_bytes(b"")
    monkeypatch.setattr(report_mod, "EDGE_PATHS", [str(fake_edge)])

    def noop_run(*args, **kwargs):
        return subprocess.CompletedProcess(args=args, returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(report_mod.subprocess, "run", noop_run)

    html_path = tmp_path / "x.html"
    html_path.write_text("<html/>", encoding="utf-8")
    with pytest.raises(RuntimeError, match="did not produce a PDF"):
        html_to_pdf(html_path)


# --------------------------------------------------------------------------- #
# Determinism                                                                  #
# --------------------------------------------------------------------------- #


def test_render_html_with_explicit_timestamp_is_byte_deterministic(
    synthetic_site: Path,
) -> None:
    """Two render_html calls with the same generated_at against the
    same synthetic site_dir must produce byte-identical HTML.
    Closes the demo-bundle drift where re-running the generator
    rewrote the inspection report with only a timestamp change."""
    first = render_html(synthetic_site, generated_at="2026-05-31 17:04").read_bytes()
    second = render_html(synthetic_site, generated_at="2026-05-31 17:04").read_bytes()
    assert first == second


def test_render_html_embeds_passed_timestamp(synthetic_site: Path) -> None:
    body = render_html(
        synthetic_site, generated_at="2026-12-31 23:59"
    ).read_text(encoding="utf-8")
    assert "2026-12-31 23:59" in body


def test_render_html_default_timestamp_uses_now(synthetic_site: Path) -> None:
    """When generated_at is omitted the wall-clock fallback fires —
    preserves the CLI / wizard behaviour."""
    body = render_html(synthetic_site).read_text(encoding="utf-8")
    import re

    assert re.search(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", body)


def test_generate_threads_generated_at_through(
    synthetic_site: Path, monkeypatch
) -> None:
    """tnv.report.generate forwards generated_at to render_html so the
    PDF wrapper preserves determinism too. We stub html_to_pdf so the
    test doesn't actually require Edge."""
    captured: dict[str, str | None] = {}

    real_render_html = report_mod.render_html

    def spy_render(site_dir, *, generated_at=None):
        captured["generated_at"] = generated_at
        return real_render_html(site_dir, generated_at=generated_at)

    monkeypatch.setattr(report_mod, "render_html", spy_render)
    monkeypatch.setattr(
        report_mod, "html_to_pdf", lambda html_path: html_path.with_suffix(".pdf")
    )

    report_mod.generate(synthetic_site, generated_at="2026-05-31 17:04")
    assert captured["generated_at"] == "2026-05-31 17:04"
