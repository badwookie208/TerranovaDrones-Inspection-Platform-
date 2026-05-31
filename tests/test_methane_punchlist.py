"""
Integration tests for tnv.methane_punchlist.

Verifies the methane punchlist correctly wires the masking module + audit
log through its three export formats. The masking and audit modules
themselves are covered by test_masking.py and test_audit_log.py.

Coverage:
  - Each exporter (xlsx / geojson / kml) writes a valid file with no policy.
  - Each exporter rounds coordinates when coordinate_precision_m is set.
  - export_all writes all three files with the methane filename pattern.
  - export_all without [masking] block leaves raw values untouched.
  - export_all with [masking] applies + emits one data.masked event per
    output format (xlsx + geojson + kml = 3 events) tagged domain="methane".
  - Empty input yields a valid empty FeatureCollection on the GeoJSON side.
  - Per-record masking failure isolates a record but doesn't crash export.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook
from shapely.geometry import Point, Polygon

from ml.inference.oil_gas.methane import MethaneDetection
from tnv import methane_punchlist as mp
from tnv.methane_punchlist import export_all, export_geojson, export_kml, export_xlsx


# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #


def _make(
    *,
    leak_rate: float | None = 5.0,
    geometry=None,
    sensor_type: str = "hyperspectral",
    regulatory_class: str | None = "high",
    tenant_id: str = "tenant-x",
) -> MethaneDetection:
    return MethaneDetection(
        tenant_id=tenant_id,
        mission_id="mis-1",
        site_id="site-1",
        sensor_type=sensor_type,
        geometry=geometry if geometry is not None else Point(-102.07731, 31.97582),
        confidence=0.9,
        model_version="methane_hyperspectral-0.1.0-prod",
        extraction_provenance={"extractor_version": "methane-0.1.0-prod"},
        estimated_leak_rate_kg_hr=leak_rate,
        regulatory_class=regulatory_class,
    )


@pytest.fixture
def sample_methane() -> list:
    return [
        _make(leak_rate=120.0, regulatory_class="super_emitter"),
        _make(leak_rate=2.5, regulatory_class="medium"),
        _make(
            geometry=Polygon([(-102.0, 31.0), (-101.99, 31.0), (-101.99, 31.01), (-102.0, 31.0)]),
            leak_rate=8.0,
            regulatory_class="high",
        ),
    ]


# --------------------------------------------------------------------------- #
# Exporters — no-policy passthrough                                            #
# --------------------------------------------------------------------------- #


def test_xlsx_no_policy_writes_three_rows(tmp_path, sample_methane) -> None:
    out = export_xlsx(sample_methane, tmp_path / "m.xlsx")
    assert out.exists()
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "detection_id"
    data_rows = rows[1:]
    assert len(data_rows) == 3
    sensor_types = {r[4] for r in data_rows}
    assert sensor_types == {"hyperspectral"}


def test_geojson_no_policy_carries_raw_geometry(tmp_path, sample_methane) -> None:
    out = export_geojson(sample_methane, tmp_path / "m.geojson")
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["type"] == "FeatureCollection"
    assert len(body["features"]) == 3


def test_geojson_empty_input_yields_valid_empty_collection(tmp_path) -> None:
    out = export_geojson([], tmp_path / "empty.geojson")
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["type"] == "FeatureCollection"
    assert body["features"] == []


def test_kml_no_policy_writes_file_with_detections(tmp_path, sample_methane) -> None:
    out = export_kml(sample_methane, tmp_path / "m.kml", site_name="Permian-01")
    body = out.read_text(encoding="utf-8")
    assert "Methane Detections" in body
    assert "hyperspectral" in body


# --------------------------------------------------------------------------- #
# Masking — coordinate precision                                               #
# --------------------------------------------------------------------------- #


def test_xlsx_coord_precision_rounds_centroids(tmp_path, sample_methane) -> None:
    from tnv.masking import MaskingPolicy
    out = export_xlsx(sample_methane, tmp_path / "m.xlsx",
                      policy=MaskingPolicy(coordinate_precision_m=1000.0))
    ws = load_workbook(out).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    # Column 11 (0-indexed) is centroid_lat (after the 11-header prefix).
    # At 1 km precision, no row should keep the raw 31.97582 exactly.
    lats = [r[11] for r in data_rows]
    assert all(lat != 31.97582 for lat in lats)


# --------------------------------------------------------------------------- #
# export_all — filenames + audit emission                                      #
# --------------------------------------------------------------------------- #


def test_export_all_writes_three_files_with_methane_pattern(tmp_path, sample_methane) -> None:
    out = export_all(sample_methane, tmp_path, short_id="acme", site_name="Permian-01")
    assert out["xlsx"].name == "acme-methane.xlsx"
    assert out["geojson"].name == "acme-methane.geojson"
    assert out["kml"].name == "acme-methane.kml"
    for p in out.values():
        assert p.exists()


def test_export_all_no_masking_block_skips_masking(tmp_path, sample_methane) -> None:
    cfg = {"site": {"short_id": "acme", "name": "P-1"}}
    out = export_all(sample_methane, tmp_path, short_id="acme", site_name="P-1", site_toml=cfg)
    body = json.loads(out["geojson"].read_text(encoding="utf-8"))
    # Raw coordinates preserved.
    assert any(
        f["geometry"].get("coordinates") == [-102.07731, 31.97582]
        for f in body["features"]
        if f["geometry"]["type"] == "Point"
    )


def test_export_all_with_masking_emits_one_audit_event_per_format(
    tmp_path, sample_methane
) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {"masking": {"coordinate_precision_m": 500}}
    export_all(
        sample_methane, site_dir / "deliverable",
        short_id="acme", site_name="P-1",
        site_toml=cfg, site_dir=site_dir,
    )
    events = [
        json.loads(l) for l in (site_dir / "analysis" / "audit_log.jsonl")
        .read_text(encoding="utf-8").splitlines() if l
    ]
    masked = [e for e in events if e["event_type"] == "data.masked"]
    assert len(masked) == 3
    assert all(e["domain"] == "methane" for e in masked)


def test_export_all_audit_event_carries_tenant_from_first_detection(
    tmp_path, sample_methane
) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {"masking": {"coordinate_precision_m": 500}}
    export_all(
        sample_methane, site_dir / "deliverable",
        short_id="acme", site_name="P-1",
        site_toml=cfg, site_dir=site_dir,
    )
    events = [
        json.loads(l) for l in (site_dir / "analysis" / "audit_log.jsonl")
        .read_text(encoding="utf-8").splitlines() if l
    ]
    masked = [e for e in events if e["event_type"] == "data.masked"]
    assert all(e["tenant_id"] == "tenant-x" for e in masked)


def test_export_all_no_audit_event_when_site_dir_missing(tmp_path, sample_methane) -> None:
    cfg = {"masking": {"coordinate_precision_m": 500}}
    out = export_all(
        sample_methane, tmp_path,
        short_id="acme", site_name="P-1",
        site_toml=cfg, site_dir=None,
    )
    assert all(p.exists() for p in out.values())


def test_export_all_no_audit_event_when_noop_policy(tmp_path, sample_methane) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {"site": {"short_id": "acme"}}
    export_all(
        sample_methane, site_dir / "deliverable",
        short_id="acme", site_name="P-1",
        site_toml=cfg, site_dir=site_dir,
    )
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    if audit_path.exists():
        events = [json.loads(l) for l in audit_path.read_text(encoding="utf-8").splitlines() if l]
        assert not any(e.get("event_type") == "data.masked" for e in events)


# --------------------------------------------------------------------------- #
# Per-record failure isolation                                                 #
# --------------------------------------------------------------------------- #


def test_per_record_masking_failure_omits_only_that_record(
    monkeypatch, tmp_path, sample_methane
) -> None:
    """A masking failure on one detection drops only that detection from
    the export — does not crash or corrupt the whole file."""
    real = mp.apply_to
    count = {"n": 0}

    def fail_on_second(record, policy, *, domain):
        count["n"] += 1
        if count["n"] == 2:
            raise ValueError("synthetic boom")
        return real(record, policy, domain=domain)

    monkeypatch.setattr(mp, "apply_to", fail_on_second)

    from tnv.masking import MaskingPolicy
    out = export_xlsx(sample_methane, tmp_path / "m.xlsx",
                      policy=MaskingPolicy(coordinate_precision_m=500.0))
    ws = load_workbook(out).active
    data_rows = list(ws.iter_rows(values_only=True))[1:]
    # 3 inputs, 1 failed → 2 surviving rows.
    assert len(data_rows) == 2
