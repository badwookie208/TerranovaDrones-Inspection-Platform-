from __future__ import annotations

"""Tests for the source-image EXIF GPS reader."""

from pathlib import Path

import pytest

from tnv.customer_pdf.exif_reader import read_exif_gps


def test_read_exif_gps_from_real_jpeg(
    jpeg_with_gps: Path, synth_ortho_path: Path
):
    """The fixture computes its GPS by reprojecting the ortho centre,
    so we recompute the expectation the same way and compare."""
    from tnv.customer_pdf.schema import Coordinates
    from tnv.ortho_io import OrthoContext, reproject_coordinates

    ortho = OrthoContext.from_geotiff(synth_ortho_path)
    cx = (ortho.bounds[0] + ortho.bounds[2]) / 2
    cy = (ortho.bounds[1] + ortho.bounds[3]) / 2
    expected = reproject_coordinates(
        Coordinates(x=cx, y=cy, crs=ortho.crs), "EPSG:4326"
    )

    coords = read_exif_gps(jpeg_with_gps)
    assert coords is not None
    assert coords.crs == "EPSG:4326"
    # ~3 mm WGS84 resolution from the seconds rational denominator 10000.
    assert coords.y == pytest.approx(expected.y, abs=1e-5)
    assert coords.x == pytest.approx(expected.x, abs=1e-5)
    # 1100.5 m above sea level — rational was (11005, 10)
    assert coords.elevation_m == pytest.approx(1100.5, abs=0.01)


def test_read_exif_gps_no_tags_returns_none(jpeg_without_gps: Path):
    assert read_exif_gps(jpeg_without_gps) is None


def test_read_exif_gps_nonexistent_file_returns_none(tmp_path: Path):
    assert read_exif_gps(tmp_path / "missing.jpg") is None


def test_read_exif_gps_non_image_returns_none(tmp_path: Path):
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"\x00\x01\x02not an image")
    # Should not raise; should return None.
    assert read_exif_gps(junk) is None
