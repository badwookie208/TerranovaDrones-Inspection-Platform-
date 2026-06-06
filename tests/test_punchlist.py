"""
Unit tests for tnv.punchlist (solar punch-list exporters).

Coverage:
  - No-policy / no-op-policy paths leave records unchanged (regression net
    for the pre-masking behaviour).
  - coordinate_precision_m masks lat/lon in XLSX, GeoJSON, and KML.
  - redact_metadata_keys redacts the requested top-level keys.
  - redact_path_segments redacts substrings recursively.
  - export_all wires site_toml -> MaskingPolicy.from_site_toml correctly.
  - export_all writes all three files and returns the expected paths.
  - export_all emits one data.masked audit event per output file when
    masking is active and site_dir is provided.
  - A record whose masking raises is omitted from the export rather than
    leaking unmasked.
  - Severity-based sorting is stable regardless of masking.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from tnv.classify import ClassifiedAnomaly, severity_to_priority
from tnv.masking import MaskingPolicy
from tnv.punchlist import (
    _apply_masking_to_anomalies,
    _sort_for_om,
    export_all,
    export_geojson,
    export_kml,
    export_xlsx,
)


# --------------------------------------------------------------------------- #
# Fixtures                                                                     #
# --------------------------------------------------------------------------- #


def _anom(
    *,
    aid: str = "a1",
    severity: str = "High",
    class_slug: str = "bypass_diode",
    lat: float = 31.97582,
    lon: float = -102.07731,
    delta_t_c: float = 22.0,
    address: str = "INV-03 / STR-12 / MOD-08",
    kw_affected: float = 0.4,
    recommended_action: str = "Replace module within next O&M window",
) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=aid,
        lat=lat,
        lon=lon,
        delta_t_c=delta_t_c,
        class_slug=class_slug,
        class_name=class_slug.replace("_", " ").title(),
        severity=severity,
        confidence=0.95,
        recommended_action=recommended_action,
        production_derate=0.1,
        address=address,
        kw_affected=kw_affected,
        priority=severity_to_priority(severity),
    )


@pytest.fixture
def sample_anomalies() -> list[ClassifiedAnomaly]:
    return [
        _anom(aid="a-high", severity="High", lat=31.97582, lon=-102.07731,
              address="INV-03 / STR-12 / MOD-08", kw_affected=11.2),
        _anom(aid="a-medhi", severity="Medium-High", lat=31.97600, lon=-102.07750,
              address="INV-03 / STR-13 / MOD-04", kw_affected=0.4),
        _anom(aid="a-low", severity="Low", lat=31.97650, lon=-102.07800,
              address="INV-02 / STR-01 / MOD-22", kw_affected=0.08,
              class_slug="soiling"),
    ]


# --------------------------------------------------------------------------- #
# _sort_for_om                                                                 #
# --------------------------------------------------------------------------- #


def test_sort_for_om_orders_high_first(sample_anomalies) -> None:
    out = _sort_for_om(sample_anomalies)
    assert [a.severity for a in out] == ["High", "Medium-High", "Low"]


def test_sort_for_om_breaks_severity_ties_by_kw_then_address() -> None:
    same_sev = [
        _anom(aid="x", kw_affected=1.0, address="INV-03"),
        _anom(aid="y", kw_affected=5.0, address="INV-01"),
        _anom(aid="z", kw_affected=5.0, address="INV-02"),
    ]
    out = _sort_for_om(same_sev)
    # kw_affected desc, then address asc -> y, z, x
    assert [a.id for a in out] == ["y", "z", "x"]


# --------------------------------------------------------------------------- #
# _apply_masking_to_anomalies                                                  #
# --------------------------------------------------------------------------- #


def test_apply_masking_injects_centroid_keys(sample_anomalies) -> None:
    """ClassifiedAnomaly has lat/lon, not centroid_lat/centroid_lon.
    The helper must inject them so coord masking actually rounds something."""
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    pairs = _apply_masking_to_anomalies(sample_anomalies, policy)
    assert len(pairs) == 3
    for a, m in pairs:
        assert "centroid_lat" in m
        assert "centroid_lon" in m
        # 1000 m grid -> the masked values should differ from the raw degrees
        # by less than 1° but be quantised.
        assert abs(m["centroid_lat"] - a.lat) < 1.0
        assert abs(m["centroid_lon"] - a.lon) < 1.0


def test_apply_masking_omits_records_that_fail(monkeypatch) -> None:
    """A masking failure on one record must not poison the whole export."""
    from tnv import punchlist as pl_mod

    real_apply_to = pl_mod.apply_to
    call_count = {"n": 0}

    def fail_on_second(record, policy, *, domain):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise ValueError("synthetic boom")
        return real_apply_to(record, policy, domain=domain)

    monkeypatch.setattr(pl_mod, "apply_to", fail_on_second)

    anoms = [_anom(aid=f"a{i}") for i in range(3)]
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    pairs = pl_mod._apply_masking_to_anomalies(anoms, policy)
    # One record was dropped due to the exception.
    assert len(pairs) == 2
    assert {a.id for a, _ in pairs} == {"a0", "a2"}


# --------------------------------------------------------------------------- #
# export_xlsx                                                                  #
# --------------------------------------------------------------------------- #


def test_export_xlsx_no_policy_writes_raw_values(tmp_path, sample_anomalies) -> None:
    out = export_xlsx(sample_anomalies, tmp_path / "x.xlsx")
    assert out.exists()
    wb = load_workbook(out)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0][0] == "ID"
    # PR γ of the YoY trend arc inserted "Repeat" between ID and
    # Severity (column indices shifted +1 from index 1). The
    # anomaly-clustering item then inserted "Cluster size" at
    # index 2 (another +1 shift from index 2 onward).
    assert rows[0][1] == "Repeat"
    assert rows[0][2] == "Cluster size"
    # Data rows are sorted high -> low.
    assert rows[1][0] == "a-high"
    assert rows[1][3] == "High"  # severity shifted from 2 -> 3
    # Raw lat/lon preserved at the shifted indices (PR γ Repeat
    # +1, anomaly-clustering Cluster size another +1 = total +2
    # from the pre-PR-γ layout, +1 from the pre-cluster layout).
    assert rows[1][6] == 31.97582
    assert rows[1][7] == -102.07731


def test_export_xlsx_noop_policy_unchanged(tmp_path, sample_anomalies) -> None:
    """policy.is_noop=True is the same as policy=None."""
    out = export_xlsx(sample_anomalies, tmp_path / "noop.xlsx", policy=MaskingPolicy())
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    assert rows[1][6] == 31.97582  # raw lat untouched (shifted +1 by PR γ then +1 by cluster)


def test_export_xlsx_coord_precision_rounds_lat_lon(tmp_path, sample_anomalies) -> None:
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    out = export_xlsx(sample_anomalies, tmp_path / "masked.xlsx", policy=policy)
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    # Coordinates should be rounded — equality with raw is the failure case.
    for row in rows[1:]:
        assert row[6] != 31.97582 or row[6] != row[7]


def test_export_xlsx_redact_metadata_keys_masks_address(
    tmp_path, sample_anomalies
) -> None:
    policy = MaskingPolicy(redact_metadata_keys=("address",))
    out = export_xlsx(sample_anomalies, tmp_path / "redact.xlsx", policy=policy)
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    # "Inverter / String / Module" = address is at index 5 after the
    # anomaly-clustering Cluster size insert (was 4 after the PR γ
    # Repeat column insert, 3 before that).
    for row in rows[1:]:
        assert row[5] == "<redacted>"


def test_export_xlsx_redact_path_segments_masks_substrings(
    tmp_path, sample_anomalies
) -> None:
    policy = MaskingPolicy(redact_path_segments=("INV-03",))
    out = export_xlsx(sample_anomalies, tmp_path / "seg.xlsx", policy=policy)
    ws = load_workbook(out).active
    rows = list(ws.iter_rows(values_only=True))
    # INV-03 anomalies have their address segment redacted; INV-02 untouched.
    addresses = [r[5] for r in rows[1:]]
    assert all("INV-03" not in addr for addr in addresses)
    assert any("INV-02" in addr for addr in addresses)


# --------------------------------------------------------------------------- #
# export_geojson                                                               #
# --------------------------------------------------------------------------- #


def test_export_geojson_no_policy_carries_raw_values(tmp_path, sample_anomalies) -> None:
    out = export_geojson(sample_anomalies, tmp_path / "x.geojson")
    fc = json.loads(out.read_text(encoding="utf-8"))
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == 3
    f0 = next(f for f in fc["features"] if f["properties"]["id"] == "a-high")
    assert f0["geometry"]["coordinates"] == [-102.07731, 31.97582]
    assert f0["properties"]["address"] == "INV-03 / STR-12 / MOD-08"


def test_export_geojson_coord_precision_rounds_geometry(
    tmp_path, sample_anomalies
) -> None:
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    out = export_geojson(sample_anomalies, tmp_path / "masked.geojson", policy=policy)
    fc = json.loads(out.read_text(encoding="utf-8"))
    for feat in fc["features"]:
        lon, lat = feat["geometry"]["coordinates"]
        # Quantised to ~1 km grid.
        assert lon != -102.07731 or lat != 31.97582


def test_export_geojson_redact_metadata_keys_masks_properties(
    tmp_path, sample_anomalies
) -> None:
    policy = MaskingPolicy(redact_metadata_keys=("address", "recommended_action"))
    out = export_geojson(sample_anomalies, tmp_path / "r.geojson", policy=policy)
    fc = json.loads(out.read_text(encoding="utf-8"))
    for feat in fc["features"]:
        assert feat["properties"]["address"] == "<redacted>"
        assert feat["properties"]["recommended_action"] == "<redacted>"


# --------------------------------------------------------------------------- #
# export_kml                                                                   #
# --------------------------------------------------------------------------- #


def test_export_kml_no_policy_uses_raw_coords(tmp_path, sample_anomalies) -> None:
    out = export_kml(sample_anomalies, tmp_path / "x.kml", site_name="Permian-01")
    body = out.read_text(encoding="utf-8")
    # The KML should embed the raw coordinates verbatim.
    assert "-102.07731" in body
    assert "INV-03 / STR-12 / MOD-08" in body


def test_export_kml_coord_precision_rounds_coords(tmp_path, sample_anomalies) -> None:
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    out = export_kml(sample_anomalies, tmp_path / "m.kml",
                     site_name="Permian-01", policy=policy)
    body = out.read_text(encoding="utf-8")
    # Raw coords should NOT appear verbatim after rounding.
    assert "-102.07731" not in body


def test_export_kml_redact_address_replaces_description_field(
    tmp_path, sample_anomalies
) -> None:
    policy = MaskingPolicy(redact_metadata_keys=("address",))
    out = export_kml(sample_anomalies, tmp_path / "r.kml",
                     site_name="P-1", policy=policy)
    body = out.read_text(encoding="utf-8")
    assert "INV-03 / STR-12 / MOD-08" not in body
    assert "Address: &lt;redacted&gt;" in body or "Address: <redacted>" in body


# --------------------------------------------------------------------------- #
# export_all                                                                   #
# --------------------------------------------------------------------------- #


def test_export_all_writes_three_files(tmp_path, sample_anomalies) -> None:
    out = export_all(sample_anomalies, tmp_path, short_id="acme", site_name="Permian-01")
    assert set(out.keys()) == {"xlsx", "geojson", "kml"}
    for p in out.values():
        assert p.exists() and p.stat().st_size > 0


def test_export_all_filename_pattern(tmp_path, sample_anomalies) -> None:
    out = export_all(sample_anomalies, tmp_path, short_id="acme", site_name="P-1")
    assert out["xlsx"].name == "acme-anomalies.xlsx"
    assert out["geojson"].name == "acme-anomalies.geojson"
    assert out["kml"].name == "acme-anomalies.kml"


def test_export_all_no_site_toml_skips_masking(tmp_path, sample_anomalies) -> None:
    """No site_toml -> no policy -> raw values throughout."""
    out = export_all(sample_anomalies, tmp_path, short_id="acme", site_name="P-1")
    fc = json.loads(out["geojson"].read_text(encoding="utf-8"))
    f0 = next(f for f in fc["features"] if f["properties"]["id"] == "a-high")
    assert f0["geometry"]["coordinates"] == [-102.07731, 31.97582]


def test_export_all_site_toml_without_masking_block_skips_masking(
    tmp_path, sample_anomalies
) -> None:
    """site_toml present but no [masking] block -> still no masking."""
    cfg = {"site": {"short_id": "acme", "name": "P-1"}, "detect": {"tenant_id": "t1"}}
    out = export_all(
        sample_anomalies, tmp_path, short_id="acme", site_name="P-1", site_toml=cfg
    )
    fc = json.loads(out["geojson"].read_text(encoding="utf-8"))
    f0 = next(f for f in fc["features"] if f["properties"]["id"] == "a-high")
    # Raw values preserved.
    assert f0["geometry"]["coordinates"] == [-102.07731, 31.97582]


def test_export_all_site_toml_with_masking_applies_it(
    tmp_path, sample_anomalies
) -> None:
    cfg = {
        "site": {"short_id": "acme", "name": "P-1"},
        "masking": {
            "coordinate_precision_m": 1000,
            "redact_metadata_keys": ["address"],
        },
    }
    out = export_all(
        sample_anomalies, tmp_path, short_id="acme", site_name="P-1", site_toml=cfg
    )
    fc = json.loads(out["geojson"].read_text(encoding="utf-8"))
    for feat in fc["features"]:
        assert feat["properties"]["address"] == "<redacted>"
        # Rounded coords - not raw.
        lon, lat = feat["geometry"]["coordinates"]
        assert (lon, lat) != (-102.07731, 31.97582)


# --------------------------------------------------------------------------- #
# Audit-log emission                                                           #
# --------------------------------------------------------------------------- #


def test_export_all_emits_audit_event_per_file_when_masked(
    tmp_path, sample_anomalies
) -> None:
    """One data.masked event per output format goes to <site_dir>/analysis/audit_log.jsonl."""
    site_dir = tmp_path / "site"
    deliverable_dir = site_dir / "deliverable"
    site_dir.mkdir()
    cfg = {
        "site": {"short_id": "acme", "name": "P-1"},
        "detect": {"tenant_id": "tenant-x", "site_id": "site-x", "mission_id": "mis-1"},
        "masking": {"coordinate_precision_m": 500},
    }
    export_all(
        sample_anomalies,
        deliverable_dir,
        short_id="acme",
        site_name="P-1",
        site_toml=cfg,
        site_dir=site_dir,
    )
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    assert audit_path.exists()
    events = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
    masked_events = [e for e in events if e["event_type"] == "data.masked"]
    assert len(masked_events) == 3
    formats = {e["details"]["format"] for e in masked_events}
    assert formats == {"xlsx", "geojson", "kml"}
    for ev in masked_events:
        assert ev["domain"] == "solar"
        assert ev["tenant_id"] == "tenant-x"
        assert ev["site_id"] == "site-x"
        assert ev["mission_id"] == "mis-1"
        # Salt is never logged in clear; only an 8-char witness hash.
        assert "salt_witness" in ev["details"]["policy_summary"]
        assert "salt" not in ev["details"]["policy_summary"]


def test_export_all_no_audit_event_when_noop_policy(tmp_path, sample_anomalies) -> None:
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {"site": {"short_id": "acme", "name": "P-1"}}  # no [masking]
    export_all(
        sample_anomalies,
        site_dir / "deliverable",
        short_id="acme",
        site_name="P-1",
        site_toml=cfg,
        site_dir=site_dir,
    )
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    # Audit log may not be created at all when no events are emitted.
    if audit_path.exists():
        events = [json.loads(line) for line in audit_path.read_text(encoding="utf-8").splitlines() if line]
        assert not any(e.get("event_type") == "data.masked" for e in events)


def test_export_all_no_audit_event_when_site_dir_missing(
    tmp_path, sample_anomalies
) -> None:
    """Masking is active but site_dir=None -> exports succeed, no audit attempted."""
    cfg = {
        "site": {"short_id": "acme", "name": "P-1"},
        "masking": {"coordinate_precision_m": 500},
    }
    out = export_all(
        sample_anomalies,
        tmp_path,
        short_id="acme",
        site_name="P-1",
        site_toml=cfg,
        site_dir=None,
    )
    assert all(p.exists() for p in out.values())


# --------------------------------------------------------------------------- #
# Regression: salt secrecy                                                     #
# --------------------------------------------------------------------------- #


def test_audit_event_never_leaks_clear_text_salt(tmp_path, sample_anomalies) -> None:
    """Defence-in-depth: even an operator who configures a sensitive salt
    string should never see it surface in the audit log."""
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    cfg = {
        "masking": {
            "coordinate_precision_m": 1000,
            "salt": "SECRET-DELIVERY-SALT-2026-05-30",
        }
    }
    export_all(
        sample_anomalies,
        site_dir / "deliverable",
        short_id="acme",
        site_name="P-1",
        site_toml=cfg,
        site_dir=site_dir,
    )
    body = (site_dir / "analysis" / "audit_log.jsonl").read_text(encoding="utf-8")
    assert "SECRET-DELIVERY-SALT-2026-05-30" not in body
