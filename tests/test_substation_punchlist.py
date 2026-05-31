"""
Integration tests for tnv.substation_punchlist.

Mirrors test_methane_punchlist — verifies the masking + audit wiring on
the substation domain. Masking module itself is covered by test_masking.py.

Coverage:
  - Each exporter writes a valid file with no policy.
  - export_all writes the three files with the substation filename pattern.
  - No [masking] block -> raw values preserved.
  - [masking] block -> coordinate precision rounds + bay_id redaction works.
  - One data.masked audit event per output format tagged domain="substation".
  - NERC CIP classification flows through to the export columns.
  - Per-record masking failure isolates only that record.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook
from shapely.geometry import Point

from ml.inference.substation import SubstationDetection
from tnv import substation_punchlist as sp
from tnv.substation_punchlist import (
    export_all,
    export_geojson,
    export_kml,
    export_xlsx,
)


# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #


def _make(
    *,
    bay_id: str = "BAY-A1",
    bay_name: str | None = "Bay Alpha 1",
    severity_tier: str | None = "minor",
    peak_temp_c: float | None = 45.0,
    nerc_cip: str = "BCSI",
    head_key: str = "thermal_anomaly",
    tenant_id: str = "tenant-x",
) -> SubstationDetection:
    return SubstationDetection(
        tenant_id=tenant_id,
        mission_id="mis-1",
        site_id="site-1",
        modality="thermal",
        bay_id=bay_id,
        bay_name=bay_name,
        voltage_level_kv=138.0,
        component_class="bushing",
        component_material="porcelain",
        geometry=Point(-95.42, 29.76),
        confidence=0.88,
        nerc_cip_classification=nerc_cip,
        model_version="substation_thermal-0.1.0-prod",
        head_key=head_key,
        extraction_provenance={"extractor_version": "substation-0.1.0-prod"},
        peak_temp_c=peak_temp_c,
        delta_t_phase_c=8.0 if peak_temp_c else None,
        severity_tier=severity_tier,
    )


@pytest.fixture
def sample_substation() -> list:
    return [
        _make(bay_id="BAY-A1", severity_tier="critical", peak_temp_c=85.0),
        _make(bay_id="BAY-A2", severity_tier="minor", peak_temp_c=42.0),
        _make(bay_id="BAY-B1", severity_tier="monitor", peak_temp_c=None,
              head_key="component"),
    ]


# --------------------------------------------------------------------------- #
# Exporters                                                                    #
# --------------------------------------------------------------------------- #


def test_xlsx_no_policy_writes_three_rows(tmp_path, sample_substation) -> None:
    out = export_xlsx(sample_substation, tmp_path / "s.xlsx")
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "detection_id"
    data_rows = rows[1:]
    assert len(data_rows) == 3
    # NERC CIP classification flows through.
    assert all(r[17] == "BCSI" for r in data_rows)  # nerc_cip_classification col


def test_geojson_no_policy_carries_features(tmp_path, sample_substation) -> None:
    out = export_geojson(sample_substation, tmp_path / "s.geojson")
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) == 3


def test_kml_no_policy_writes_file(tmp_path, sample_substation) -> None:
    out = export_kml(sample_substation, tmp_path / "s.kml", site_name="Houston-Sub")
    body = out.read_text(encoding="utf-8")
    assert "Substation Detections" in body or "Houston-Sub" in body


# --------------------------------------------------------------------------- #
# Masking via export_all                                                       #
# --------------------------------------------------------------------------- #


def test_export_all_writes_substation_pattern(tmp_path, sample_substation) -> None:
    out = export_all(sample_substation, tmp_path, short_id="ercot", site_name="Sub-1")
    assert out["xlsx"].name == "ercot-substation.xlsx"
    assert out["geojson"].name == "ercot-substation.geojson"
    assert out["kml"].name == "ercot-substation.kml"


def test_export_all_no_masking_block_preserves_bay_id(tmp_path, sample_substation) -> None:
    cfg = {"site": {"short_id": "ercot"}}
    out = export_all(sample_substation, tmp_path,
                     short_id="ercot", site_name="Sub-1", site_toml=cfg)
    body = json.loads(out["geojson"].read_text(encoding="utf-8"))
    bay_ids = {f["properties"].get("bay_id") for f in body["features"]}
    assert "BAY-A1" in bay_ids


def test_export_all_with_masking_redacts_bay_metadata(tmp_path, sample_substation) -> None:
    """The default substation example in masking.py mentions bay_id + bay_name
    as the canonical redact_metadata_keys for this domain."""
    cfg = {"masking": {"redact_metadata_keys": ["bay_id", "bay_name"]}}
    out = export_all(sample_substation, tmp_path,
                     short_id="ercot", site_name="Sub-1", site_toml=cfg)
    ws = load_workbook(out["xlsx"]).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    # bay_id is column index 4, bay_name index 5.
    assert all(r[4] == "<redacted>" for r in data_rows)
    assert all(r[5] == "<redacted>" for r in data_rows)


def test_export_all_with_masking_emits_audit_events_per_format(
    tmp_path, sample_substation
) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {"masking": {"coordinate_precision_m": 1000}}
    export_all(
        sample_substation, site_dir / "deliverable",
        short_id="ercot", site_name="Sub-1",
        site_toml=cfg, site_dir=site_dir,
    )
    events = [
        json.loads(l) for l in (site_dir / "analysis" / "audit_log.jsonl")
        .read_text(encoding="utf-8").splitlines() if l
    ]
    masked = [e for e in events if e["event_type"] == "data.masked"]
    assert len(masked) == 3
    assert all(e["domain"] == "substation" for e in masked)


def test_export_all_no_audit_when_noop_policy(tmp_path, sample_substation) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    export_all(
        sample_substation, site_dir / "deliverable",
        short_id="ercot", site_name="Sub-1",
        site_toml={}, site_dir=site_dir,
    )
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    if audit_path.exists():
        events = [json.loads(l) for l in audit_path.read_text(encoding="utf-8").splitlines() if l]
        assert not any(e.get("event_type") == "data.masked" for e in events)


# --------------------------------------------------------------------------- #
# Per-record failure isolation                                                 #
# --------------------------------------------------------------------------- #


def test_per_record_masking_failure_omits_only_that_record(
    monkeypatch, tmp_path, sample_substation
) -> None:
    real = sp.apply_to
    count = {"n": 0}

    def fail_on_first(record, policy, *, domain):
        count["n"] += 1
        if count["n"] == 1:
            raise ValueError("synthetic boom")
        return real(record, policy, domain=domain)

    monkeypatch.setattr(sp, "apply_to", fail_on_first)

    from tnv.masking import MaskingPolicy
    out = export_xlsx(sample_substation, tmp_path / "s.xlsx",
                      policy=MaskingPolicy(coordinate_precision_m=1000.0))
    ws = load_workbook(out).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    assert len(data_rows) == 2  # 3 inputs - 1 failed
