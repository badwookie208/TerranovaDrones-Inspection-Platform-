"""Parser unit tests — no DB."""
from __future__ import annotations

from pathlib import Path

import shapefile

from app.ingestion.legacy_terra_import import (
    map_terra_type,
    parse_defect_csv,
    parse_defect_shapefile,
    scan_terra_folder,
)

FIXTURE_CSV = Path(__file__).parent / "fixtures" / "terra_sample" / "defects.csv"
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "terra_sample"


def test_parse_csv_returns_all_rows():
    defects = parse_defect_csv(FIXTURE_CSV)
    # 10 rows in fixture, all have valid lat/lng → all parsed
    assert len(defects) == 10


def test_parse_csv_maps_aliases():
    # The fixture uses `delta_t` and `defect_id`; the parser should normalize.
    defects = parse_defect_csv(FIXTURE_CSV)
    first = defects[0]
    assert first.external_id == "1"
    assert first.latitude == 36.0010
    assert first.longitude == -115.5012
    assert first.delta_temp_c == 8.3


def test_parse_csv_handles_blank_delta_t():
    # String Outage row has empty delta_t — should be None, not 0
    defects = parse_defect_csv(FIXTURE_CSV)
    string_outage = next(d for d in defects if d.terra_type.lower() == "string outage")
    assert string_outage.delta_temp_c is None
    assert string_outage.affected_modules == 28


def test_parse_csv_skips_malformed_lat_lng(tmp_path):
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text(
        "id,latitude,longitude,defect_type,severity\n"
        "1,not-a-number,not-a-number,Hotspot,2\n"
        "2,36.0,-115.0,Hotspot,3\n"
    )
    defects = parse_defect_csv(bad_csv)
    assert len(defects) == 1
    assert defects[0].external_id == "2"


def test_map_terra_type_known_labels():
    assert map_terra_type("Hotspot") == "hotspot_single"
    assert map_terra_type("Multi-cell Hotspot") == "hotspot_multi"
    assert map_terra_type("STRING OUTAGE") == "string_outage"
    assert map_terra_type("PID") == "pid"
    assert map_terra_type("Bypass Diode") == "bypass_diode"
    assert map_terra_type("Junction Box") == "junction_box"
    assert map_terra_type("Soiling") == "soiling"


def test_map_terra_type_unknown_returns_none():
    assert map_terra_type("UnknownExperimental") is None
    assert map_terra_type("") is None
    assert map_terra_type(None) is None


def test_map_terra_type_accepts_canonical_code():
    # If the source CSV already uses our Terranova codes, the mapper passes through.
    assert map_terra_type("hotspot_multi") == "hotspot_multi"
    assert map_terra_type("string_outage") == "string_outage"


def test_scan_terra_folder_finds_csv_and_tifs():
    out = scan_terra_folder(FIXTURE_DIR)
    assert out.defects_format == "csv"
    assert out.defects_path.name == "defects.csv"
    assert out.thermal_ortho_path is not None
    assert out.rgb_ortho_path is not None
    assert "thermal" in out.thermal_ortho_path.name.lower()
    assert "rgb" in out.rgb_ortho_path.name.lower()


def test_parse_shapefile(tmp_path):
    # Generate a tiny WGS84 point shapefile with 2 defects
    shp_base = tmp_path / "defects"
    w = shapefile.Writer(str(shp_base), shapeType=shapefile.POINT)
    w.field("defect_type", "C", size=64)
    w.field("severity", "N", size=2)
    w.field("delta_t", "F", decimal=2)
    w.field("affected_modules", "N", size=4)
    w.point(-115.5, 36.0)
    w.record("Hotspot", 2, 8.3, 1)
    w.point(-115.51, 36.01)
    w.record("Multi-cell Hotspot", 4, 15.2, 3)
    w.close()

    defects = parse_defect_shapefile(shp_base.with_suffix(".shp"))
    assert len(defects) == 2
    assert defects[0].latitude == 36.0
    assert defects[0].longitude == -115.5
    assert defects[0].terra_type == "Hotspot"
    assert defects[1].affected_modules == 3
    assert defects[1].delta_temp_c == 15.2
