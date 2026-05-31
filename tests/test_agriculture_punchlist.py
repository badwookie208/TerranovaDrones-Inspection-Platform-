"""
Integration tests for tnv.agriculture_punchlist.

Mirrors test_methane_punchlist / test_substation_punchlist — verifies the
masking + audit wiring on the agriculture domain. Masking module itself is
covered by test_masking.py.

Coverage:
  - Each exporter writes a valid file with no policy.
  - export_all writes the three files with the agriculture filename pattern.
  - No [masking] block -> raw values preserved.
  - [masking] block -> coordinate precision rounds + field_name redaction
    works (field_name is the canonical farmer-confidential field per the
    agriculture_punchlist docstring).
  - One data.masked audit event per output format tagged domain="agriculture".
  - Data classification (farmer_confidential vs public) flows through.
  - Per-record masking failure isolates only that record.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook
from shapely.geometry import Point, Polygon

from ml.inference.agriculture import AgricultureDetection
from tnv import agriculture_punchlist as ap
from tnv.agriculture_punchlist import (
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
    field_name: str | None = "North 40",
    head_key: str = "crop_stress",
    crop_type: str = "corn",
    data_classification: str = "farmer_confidential",
    geometry=None,
    vigor_class: str | None = "low",
    mean_ndvi: float | None = 0.42,
    ndvi_deficit: float | None = -0.12,
    severity: str | None = "high",
    plant_count: int | None = None,
    weed_class: str | None = None,
    tenant_id: str = "tenant-x",
) -> AgricultureDetection:
    return AgricultureDetection(
        tenant_id=tenant_id,
        mission_id="mis-1",
        site_id="site-1",
        modality="multispectral",
        crop_type=crop_type,
        geometry=geometry if geometry is not None else Polygon([
            (-93.5, 41.5), (-93.49, 41.5), (-93.49, 41.51), (-93.5, 41.5)
        ]),
        head_key=head_key,
        confidence=0.85,
        data_classification=data_classification,
        model_version=f"agriculture_{head_key}-0.1.0-prod",
        extraction_provenance={"extractor_version": "ag-0.1.0-prod"},
        field_name=field_name,
        vigor_class=vigor_class,
        mean_ndvi=mean_ndvi,
        ndvi_deficit_vs_field_median=ndvi_deficit,
        severity=severity,
        plant_count=plant_count,
        weed_class=weed_class,
    )


@pytest.fixture
def sample_ag() -> list:
    return [
        _make(field_name="North 40", crop_type="corn", severity="high"),
        _make(field_name="South 80", crop_type="soybean",
              head_key="plant_count", plant_count=18500,
              vigor_class=None, mean_ndvi=None, ndvi_deficit=None,
              severity=None),
        _make(field_name="East 20", crop_type="wheat",
              head_key="weed", weed_class="broadleaf",
              vigor_class=None, mean_ndvi=None, ndvi_deficit=None,
              severity="medium"),
    ]


# --------------------------------------------------------------------------- #
# Exporters                                                                    #
# --------------------------------------------------------------------------- #


def test_xlsx_no_policy_writes_three_rows(tmp_path, sample_ag) -> None:
    out = export_xlsx(sample_ag, tmp_path / "a.xlsx")
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "detection_id"
    data_rows = rows[1:]
    assert len(data_rows) == 3
    # field_name flows through (column index 4).
    field_names = {r[4] for r in data_rows}
    assert field_names == {"North 40", "South 80", "East 20"}


def test_geojson_no_policy_carries_features(tmp_path, sample_ag) -> None:
    out = export_geojson(sample_ag, tmp_path / "a.geojson")
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) == 3


def test_kml_no_policy_writes_file(tmp_path, sample_ag) -> None:
    out = export_kml(sample_ag, tmp_path / "a.kml", site_name="Iowa-Farm-1")
    body = out.read_text(encoding="utf-8")
    assert "Iowa-Farm-1" in body or "Agriculture" in body


# --------------------------------------------------------------------------- #
# Masking via export_all                                                       #
# --------------------------------------------------------------------------- #


def test_export_all_writes_agriculture_pattern(tmp_path, sample_ag) -> None:
    out = export_all(sample_ag, tmp_path, short_id="farm", site_name="Iowa-1")
    assert out["xlsx"].name == "farm-agriculture.xlsx"
    assert out["geojson"].name == "farm-agriculture.geojson"
    assert out["kml"].name == "farm-agriculture.kml"


def test_export_all_no_masking_block_preserves_field_name(tmp_path, sample_ag) -> None:
    cfg = {"site": {"short_id": "farm"}}
    out = export_all(sample_ag, tmp_path, short_id="farm", site_name="Iowa-1", site_toml=cfg)
    ws = load_workbook(out["xlsx"]).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    field_names = {r[4] for r in data_rows}
    assert "North 40" in field_names  # not redacted


def test_export_all_with_masking_redacts_field_name(tmp_path, sample_ag) -> None:
    """field_name is the canonical farmer_confidential redact target
    per the agriculture_punchlist docstring."""
    cfg = {"masking": {"redact_metadata_keys": ["field_name"]}}
    out = export_all(sample_ag, tmp_path, short_id="farm", site_name="Iowa-1", site_toml=cfg)
    ws = load_workbook(out["xlsx"]).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    assert all(r[4] == "<redacted>" for r in data_rows)


def test_export_all_with_masking_emits_audit_events_per_format(tmp_path, sample_ag) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {"masking": {"coordinate_precision_m": 1000}}
    export_all(
        sample_ag, site_dir / "deliverable",
        short_id="farm", site_name="Iowa-1",
        site_toml=cfg, site_dir=site_dir,
    )
    events = [
        json.loads(l) for l in (site_dir / "analysis" / "audit_log.jsonl")
        .read_text(encoding="utf-8").splitlines() if l
    ]
    masked = [e for e in events if e["event_type"] == "data.masked"]
    assert len(masked) == 3
    assert all(e["domain"] == "agriculture" for e in masked)


def test_data_classification_flows_through_export(tmp_path, sample_ag) -> None:
    """Customers consuming the export need the data_classification field
    intact to apply downstream handling (CIPSEA / farmer-confidential)."""
    out = export_xlsx(sample_ag, tmp_path / "a.xlsx")
    ws = load_workbook(out).active
    headers = list(ws.iter_rows(values_only=True))[0]
    dc_col = headers.index("data_classification")
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    assert all(r[dc_col] == "farmer_confidential" for r in data_rows)


# --------------------------------------------------------------------------- #
# Per-record failure isolation                                                 #
# --------------------------------------------------------------------------- #


def test_per_record_masking_failure_omits_only_that_record(
    monkeypatch, tmp_path, sample_ag
) -> None:
    real = ap.apply_to
    count = {"n": 0}

    def fail_on_third(record, policy, *, domain):
        count["n"] += 1
        if count["n"] == 3:
            raise ValueError("synthetic boom")
        return real(record, policy, domain=domain)

    monkeypatch.setattr(ap, "apply_to", fail_on_third)

    from tnv.masking import MaskingPolicy
    out = export_xlsx(sample_ag, tmp_path / "a.xlsx",
                      policy=MaskingPolicy(coordinate_precision_m=1000.0))
    ws = load_workbook(out).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    assert len(data_rows) == 2  # 3 inputs - 1 failed
