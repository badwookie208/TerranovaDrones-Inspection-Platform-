"""Tests for the operator-side Terra parser port (``tnv/terra_ingest.py``).

Mirrors ``terranova/backend/tests/test_ingestion_parser.py`` so the port is
proven to behave identically to the backend original it must stay in sync with.
Fixtures are built inline via ``tmp_path`` (the operator test package has no
committed Terra fixture folder); the shapefile test is skipped where pyshp is
absent (the tnv CI shard), matching the lazy-import design.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tnv.terra_ingest import (
    map_terra_type,
    parse_defect_csv,
    parse_defects,
    scan_terra_folder,
)

# A 10-row Terra CSV using deliberately messy real-world column aliases
# (`defect_id`, `delta_t`, `lat`/`lng`) and one blank delta_t (string outage).
_SAMPLE_CSV = (
    "defect_id,lat,lng,defect_type,severity,delta_t,affected_modules\n"
    "1,36.0010,-115.5012,Hotspot,2,8.3,1\n"
    "2,36.0011,-115.5013,Multi-cell Hotspot,4,15.2,3\n"
    "3,36.0012,-115.5014,Bypass Diode,3,25.0,1\n"
    "4,36.0013,-115.5015,String Outage,5,,28\n"
    "5,36.0014,-115.5016,PID,3,4.1,12\n"
    "6,36.0015,-115.5017,Cell Crack,2,3.0,1\n"
    "7,36.0016,-115.5018,Soiling,1,1.2,6\n"
    "8,36.0017,-115.5019,Vegetation,2,2.5,4\n"
    "9,36.0018,-115.5020,Junction Box,4,30.0,1\n"
    "10,36.0019,-115.5021,Hotspot,2,9.9,1\n"
)


def _write_csv(dirpath: Path) -> Path:
    dirpath.mkdir(parents=True, exist_ok=True)
    csv_path = dirpath / "defects.csv"
    csv_path.write_text(_SAMPLE_CSV, encoding="utf-8")
    return csv_path


# --------------------------------------------------------------------------- #
# CSV parsing                                                                 #
# --------------------------------------------------------------------------- #

def test_parse_csv_returns_all_rows(tmp_path):
    defects = parse_defect_csv(_write_csv(tmp_path))
    assert len(defects) == 10  # all rows have valid lat/lng


def test_parse_csv_maps_aliases(tmp_path):
    # The fixture uses `delta_t` and `defect_id`; the parser normalizes them.
    defects = parse_defect_csv(_write_csv(tmp_path))
    first = defects[0]
    assert first.external_id == "1"
    assert first.latitude == 36.0010
    assert first.longitude == -115.5012
    assert first.delta_temp_c == 8.3


def test_parse_csv_handles_blank_delta_t(tmp_path):
    # String Outage row has empty delta_t → None, not 0.
    defects = parse_defect_csv(_write_csv(tmp_path))
    string_outage = next(d for d in defects if d.terra_type.lower() == "string outage")
    assert string_outage.delta_temp_c is None
    assert string_outage.affected_modules == 28


def test_parse_csv_skips_malformed_lat_lng(tmp_path):
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text(
        "id,latitude,longitude,defect_type,severity\n"
        "1,not-a-number,not-a-number,Hotspot,2\n"
        "2,36.0,-115.0,Hotspot,3\n",
        encoding="utf-8",
    )
    defects = parse_defect_csv(bad_csv)
    assert len(defects) == 1
    assert defects[0].external_id == "2"


def test_parse_csv_utf8_bom_tolerated(tmp_path):
    # Terra exports on Windows often carry a UTF-8 BOM; the reader uses
    # utf-8-sig so the first header isn't corrupted into "﻿defect_id".
    bom_csv = tmp_path / "bom.csv"
    bom_csv.write_bytes(b"\xef\xbb\xbf" + _SAMPLE_CSV.encode("utf-8"))
    defects = parse_defect_csv(bom_csv)
    assert len(defects) == 10
    assert defects[0].external_id == "1"


# --------------------------------------------------------------------------- #
# Type mapping                                                                #
# --------------------------------------------------------------------------- #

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


# --------------------------------------------------------------------------- #
# Folder scan + dispatch                                                      #
# --------------------------------------------------------------------------- #

def test_scan_terra_folder_finds_csv_and_tifs(tmp_path):
    _write_csv(tmp_path)
    (tmp_path / "result_thermal.tif").write_bytes(b"\x00")
    (tmp_path / "result_rgb.tif").write_bytes(b"\x00")

    out = scan_terra_folder(tmp_path)

    assert out.defects_format == "csv"
    assert out.defects_path.name == "defects.csv"
    assert out.thermal_ortho_path is not None
    assert out.rgb_ortho_path is not None
    assert "thermal" in out.thermal_ortho_path.name.lower()
    assert "rgb" in out.rgb_ortho_path.name.lower()


def test_scan_terra_folder_missing_dir_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        scan_terra_folder(tmp_path / "does-not-exist")


def test_scan_terra_folder_no_defects_file_raises(tmp_path):
    (tmp_path / "notes.txt").write_text("no defects here", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        scan_terra_folder(tmp_path)


def test_parse_defects_dispatches_csv(tmp_path):
    _write_csv(tmp_path)
    out = scan_terra_folder(tmp_path)
    defects = parse_defects(out)
    assert len(defects) == 10


# --------------------------------------------------------------------------- #
# Shapefile (skipped where pyshp is unavailable — e.g. the tnv CI shard)      #
# --------------------------------------------------------------------------- #

def test_parse_shapefile(tmp_path):
    shapefile = pytest.importorskip("shapefile")  # pyshp
    from tnv.terra_ingest import parse_defect_shapefile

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
