"""
Unit + integration tests for tnv.analyze.

This is the solar pipeline orchestrator: it reads raw anomalies, runs
classify → production_loss → punchlist exports, and writes the artifacts
the report module consumes.

Coverage:
  - _load_raw_anomalies: required vs optional fields, empty list,
    missing file behaviour.
  - _load_site_cfg: returns dict, raises on missing file.
  - run() end-to-end on a synthetic site_dir:
      * Writes analysis/anomalies.json + analysis/summary.json.
      * Writes deliverable/{xlsx,geojson,kml}.
      * Returns the documented dict shape.
      * Honours site.toml [masking] block (wires it through punchlist
        export_all, which is what PR #16 added).
      * Raises FileNotFoundError when raw_anomalies.json is missing.
  - CLI: usage error, non-directory, happy path.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv import analyze as analyze_mod
from tnv.analyze import (
    _load_raw_anomalies,
    _load_site_cfg,
    _read_publishability,
    cli,
    run,
)
from tnv.classify import RawAnomaly


# --------------------------------------------------------------------------- #
# Site fixture                                                                 #
# --------------------------------------------------------------------------- #


_SITE_TOML = """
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
module_w_dc                  = 400.0
specific_yield_kwh_per_kw    = 1600.0
tariff_usd_per_kwh           = 0.045
performance_ratio            = 0.85

[acquisition]
irradiance_w_per_m2     = 750
wind_avg_m_per_s        = 3.0
wind_gust_m_per_s       = 6.0
reflected_temp_c        = 12
notes                   = ""

# Pre-flight gate (PR #105 — unscoped customer-value item from the
# 2026-06-05 three-perspective evaluation). Synthetic fixture predates
# the gate; explicit bypass + reason so analyze() doesn't refuse to
# run. Production sites set checklist_completed = true after the
# operator transcribes the paper PRE-FLIGHT-INTAKE form.
[pre_flight_gate]
bypass        = true
bypass_reason = "synthetic test fixture; no flight conducted"
"""


_RAW_ANOMALIES = [
    {
        "id": "a-hot",
        "lat": 31.97582,
        "lon": -102.07731,
        "delta_t_c": 22.0,
        "module_id": "MOD-08",
        "inverter_id": "INV-03",
        "string_id": "STR-12",
        "pattern_hints": ["substring"],
    },
    {
        "id": "a-cold",
        "lat": 31.97600,
        "lon": -102.07750,
        "delta_t_c": -10.0,
        "module_id": None,
        "inverter_id": "INV-03",
        "string_id": "STR-13",
        "pattern_hints": ["string_uniform"],
    },
]


def _make_site(tmp_path: Path, *, masking_block: str = "") -> Path:
    site_dir = tmp_path / "synthetic-site"
    site_dir.mkdir()
    (site_dir / "analysis").mkdir()
    (site_dir / "site.toml").write_text(
        _SITE_TOML + masking_block, encoding="utf-8"
    )
    (site_dir / "analysis" / "raw_anomalies.json").write_text(
        json.dumps(_RAW_ANOMALIES), encoding="utf-8"
    )
    return site_dir


# --------------------------------------------------------------------------- #
# _load_raw_anomalies                                                          #
# --------------------------------------------------------------------------- #


def test_load_raw_anomalies_loads_required_fields(tmp_path) -> None:
    p = tmp_path / "raw.json"
    p.write_text(json.dumps(_RAW_ANOMALIES), encoding="utf-8")
    raws = _load_raw_anomalies(p)
    assert len(raws) == 2
    assert isinstance(raws[0], RawAnomaly)
    assert raws[0].id == "a-hot"
    assert raws[0].delta_t_c == 22.0


def test_load_raw_anomalies_applies_defaults_for_optionals(tmp_path) -> None:
    """Records missing optional fields should not crash."""
    minimal = [{"id": "a1", "lat": 0.0, "lon": 0.0, "delta_t_c": 5.0}]
    p = tmp_path / "raw.json"
    p.write_text(json.dumps(minimal), encoding="utf-8")
    [raw] = _load_raw_anomalies(p)
    assert raw.pattern_hints == []
    assert raw.module_id is None
    assert raw.inverter_id is None
    assert raw.string_id is None
    assert raw.rgb_thumbnail is None
    assert raw.thermal_thumbnail is None


def test_load_raw_anomalies_empty_list(tmp_path) -> None:
    p = tmp_path / "raw.json"
    p.write_text("[]", encoding="utf-8")
    assert _load_raw_anomalies(p) == []


def test_load_raw_anomalies_preserves_pattern_hints(tmp_path) -> None:
    rec = [{
        "id": "a1", "lat": 0.0, "lon": 0.0, "delta_t_c": 22.0,
        "pattern_hints": ["substring", "angle_dependent"],
    }]
    p = tmp_path / "raw.json"
    p.write_text(json.dumps(rec), encoding="utf-8")
    [raw] = _load_raw_anomalies(p)
    assert raw.pattern_hints == ["substring", "angle_dependent"]


# --------------------------------------------------------------------------- #
# _load_site_cfg                                                               #
# --------------------------------------------------------------------------- #


def test_load_site_cfg_returns_dict(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    cfg = _load_site_cfg(site_dir)
    assert cfg["site"]["short_id"] == "synth-001"
    assert cfg["loss_model"]["tariff_usd_per_kwh"] == 0.045


def test_load_site_cfg_missing_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        _load_site_cfg(tmp_path)


# --------------------------------------------------------------------------- #
# run() — happy path                                                           #
# --------------------------------------------------------------------------- #


def test_run_writes_anomalies_and_summary_json(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    result = run(site_dir)
    anomalies_json = Path(result["anomalies_json"])
    summary_json = Path(result["summary_json"])
    assert anomalies_json.exists()
    assert summary_json.exists()
    anomalies = json.loads(anomalies_json.read_text(encoding="utf-8"))
    summary = json.loads(summary_json.read_text(encoding="utf-8"))
    assert len(anomalies) == 2
    assert summary["anomaly_count"] == 2


def test_run_writes_three_deliverable_exports(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    result = run(site_dir)
    exports = result["exports"]
    assert set(exports.keys()) == {"xlsx", "geojson", "kml"}
    for path_str in exports.values():
        assert Path(path_str).exists()


def test_run_returns_documented_dict_shape(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    result = run(site_dir)
    for key in ("anomalies_json", "summary_json", "exports",
                "anomaly_count", "annual_loss_usd"):
        assert key in result
    assert result["anomaly_count"] == 2
    assert isinstance(result["annual_loss_usd"], (int, float))


def test_run_anomalies_carry_classification(tmp_path) -> None:
    """End-to-end: the two raw inputs should be classified into the
    pipeline's expected slugs (substring -> bypass_diode, string_uniform
    -> string_outage)."""
    site_dir = _make_site(tmp_path)
    result = run(site_dir)
    anomalies = json.loads(Path(result["anomalies_json"]).read_text(encoding="utf-8"))
    slugs = {a["class_slug"] for a in anomalies}
    assert slugs == {"bypass_diode", "string_outage"}


def test_run_summary_aggregates_loss(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    result = run(site_dir)
    summary = json.loads(Path(result["summary_json"]).read_text(encoding="utf-8"))
    # String outage scales by default_string_size; loss should be positive.
    assert summary["annual_revenue_loss_usd"] > 0
    assert summary["high_severity_count"] >= 1  # both inputs map to "High"


# --------------------------------------------------------------------------- #
# run() — masking integration                                                  #
# --------------------------------------------------------------------------- #


def test_run_passes_site_toml_to_export_all_for_masking(tmp_path) -> None:
    """PR #16 wired masking through analyze -> punchlist. A [masking] block
    in site.toml should produce a redacted address column in the XLSX."""
    masking_block = """
[masking]
redact_metadata_keys = ["address"]
"""
    site_dir = _make_site(tmp_path, masking_block=masking_block)
    result = run(site_dir)
    from openpyxl import load_workbook
    ws = load_workbook(result["exports"]["xlsx"]).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    # Address column is at index 5 after the anomaly-clustering
    # item inserted "Cluster size" at index 2 (was at index 4 after
    # PR γ of the YoY trend arc inserted "Repeat" between ID and
    # Severity, and at index 3 before that).
    assert all(r[5] == "<redacted>" for r in data_rows)


def test_run_masking_emits_data_masked_audit_events(tmp_path) -> None:
    """The audit event flow tested in test_punchlist.py should fire from
    here too — three events (xlsx + geojson + kml)."""
    masking_block = """
[masking]
coordinate_precision_m = 1000
"""
    site_dir = _make_site(tmp_path, masking_block=masking_block)
    run(site_dir)
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    assert audit_path.exists()
    events = [
        json.loads(l) for l in audit_path.read_text(encoding="utf-8").splitlines() if l
    ]
    masked = [e for e in events if e["event_type"] == "data.masked"]
    assert len(masked) == 3
    assert all(e["domain"] == "solar" for e in masked)


# --------------------------------------------------------------------------- #
# run() — error paths                                                          #
# --------------------------------------------------------------------------- #


def test_run_missing_raw_anomalies_raises_with_helpful_message(tmp_path) -> None:
    site_dir = tmp_path / "no-raw"
    site_dir.mkdir()
    (site_dir / "analysis").mkdir()
    (site_dir / "site.toml").write_text(_SITE_TOML, encoding="utf-8")
    with pytest.raises(FileNotFoundError, match="raw_anomalies"):
        run(site_dir)


def test_run_missing_site_toml_raises(tmp_path) -> None:
    site_dir = tmp_path / "no-toml"
    site_dir.mkdir()
    (site_dir / "analysis").mkdir()
    (site_dir / "analysis" / "raw_anomalies.json").write_text("[]", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        run(site_dir)


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def test_cli_returns_2_on_wrong_arg_count(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["prog"])
    assert cli() == 2
    assert "usage:" in capsys.readouterr().err


def test_cli_returns_2_when_arg_is_not_directory(monkeypatch, capsys, tmp_path) -> None:
    not_a_dir = tmp_path / "iam-a-file"
    not_a_dir.write_text("x")
    monkeypatch.setattr("sys.argv", ["prog", str(not_a_dir)])
    assert cli() == 2
    assert "Not a directory" in capsys.readouterr().err


def test_cli_happy_path_returns_0_and_prints_json(monkeypatch, tmp_path, capsys) -> None:
    site_dir = _make_site(tmp_path)
    monkeypatch.setattr("sys.argv", ["prog", str(site_dir)])
    assert cli() == 0
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["anomaly_count"] == 2


# --------------------------------------------------------------------------- #
# Publishability gate (Phase 0, train-detectors arc)                          #
# --------------------------------------------------------------------------- #


def _write_detect_summary(site_dir: Path, *, unpublishable: bool, reasons=None) -> None:
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "detect_summary.json").write_text(
        json.dumps(
            {
                "detection_count": 2,
                "unpublishable": unpublishable,
                "unpublishable_reasons": reasons or [],
            }
        ),
        encoding="utf-8",
    )


def test_read_publishability_missing_summary_is_publishable(tmp_path) -> None:
    # No detect_summary.json (Terra / hand-crafted path) => publishable.
    assert _read_publishability(tmp_path) == (False, [])


def test_read_publishability_malformed_is_publishable(tmp_path) -> None:
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "detect_summary.json").write_text("{not json", encoding="utf-8")
    assert _read_publishability(tmp_path) == (False, [])


def test_read_publishability_reads_unpublishable_and_reasons(tmp_path) -> None:
    _write_detect_summary(
        tmp_path, unpublishable=True, reasons=["non-prod model: hotspot_unet-0.2.0-candidate"]
    )
    unpub, reasons = _read_publishability(tmp_path)
    assert unpub is True
    assert reasons == ["non-prod model: hotspot_unet-0.2.0-candidate"]


def test_run_publishable_exports_to_deliverable(tmp_path) -> None:
    site_dir = _make_site(tmp_path)  # no detect_summary => publishable
    result = run(site_dir)
    assert result["unpublishable"] is False
    assert result["deliverable_dir"].endswith("deliverable")
    assert (site_dir / "deliverable").is_dir()
    assert not (site_dir / "deliverable_unpublishable").exists()
    # Exports actually landed in deliverable/.
    for p in result["exports"].values():
        assert Path(p).is_file()
        assert "deliverable_unpublishable" not in p


def test_run_unpublishable_reroutes_and_writes_readme(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    _write_detect_summary(
        site_dir, unpublishable=True, reasons=["non-prod model: hotspot_unet-0.2.0-candidate"]
    )
    result = run(site_dir)

    assert result["unpublishable"] is True
    assert result["deliverable_dir"].endswith("deliverable_unpublishable")
    # Exports went to the quarantine dir, NOT the customer deliverable/.
    reroute = site_dir / "deliverable_unpublishable"
    assert reroute.is_dir()
    assert not (site_dir / "deliverable").exists()
    for p in result["exports"].values():
        assert Path(p).is_file()
        assert "deliverable_unpublishable" in p
    # README explains the gate + carries the reason.
    readme = reroute / "README.txt"
    assert readme.is_file()
    body = readme.read_text(encoding="utf-8")
    assert "NOT FOR CUSTOMER DELIVERY" in body
    assert "hotspot_unet-0.2.0-candidate" in body


def test_run_publishable_when_detect_summary_says_publishable(tmp_path) -> None:
    site_dir = _make_site(tmp_path)
    _write_detect_summary(site_dir, unpublishable=False)
    result = run(site_dir)
    assert result["unpublishable"] is False
    assert (site_dir / "deliverable").is_dir()
    assert not (site_dir / "deliverable_unpublishable").exists()
