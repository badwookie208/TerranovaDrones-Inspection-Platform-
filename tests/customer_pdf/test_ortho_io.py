from __future__ import annotations

"""Tests for tnv.ortho_io — the orthomosaic geo-header helper."""

from pathlib import Path

import pytest

from tests.customer_pdf.conftest import (
    SYNTH_ORTHO_CRS,
    SYNTH_ORTHO_H,
    SYNTH_ORTHO_ORIGIN_X,
    SYNTH_ORTHO_ORIGIN_Y,
    SYNTH_ORTHO_PIXEL_M,
    SYNTH_ORTHO_W,
)

from tnv.customer_pdf.schema import Coordinates
from tnv.ortho_io import OrthoContext, reproject_coordinates


def test_from_geotiff_reads_crs_and_dimensions(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    assert ctx.crs == SYNTH_ORTHO_CRS
    assert ctx.width_px == SYNTH_ORTHO_W
    assert ctx.height_px == SYNTH_ORTHO_H


def test_from_geotiff_bounds_match_fixture(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    left, bottom, right, top = ctx.bounds
    assert left == pytest.approx(SYNTH_ORTHO_ORIGIN_X)
    assert top == pytest.approx(SYNTH_ORTHO_ORIGIN_Y)
    assert right == pytest.approx(SYNTH_ORTHO_ORIGIN_X + SYNTH_ORTHO_W * SYNTH_ORTHO_PIXEL_M)
    assert bottom == pytest.approx(SYNTH_ORTHO_ORIGIN_Y - SYNTH_ORTHO_H * SYNTH_ORTHO_PIXEL_M)


def test_world_to_pixel_origin(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    pos = ctx.world_to_pixel(SYNTH_ORTHO_ORIGIN_X, SYNTH_ORTHO_ORIGIN_Y)
    assert pos.col == 0
    assert pos.row == 0


def test_world_to_pixel_center(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    center_x = SYNTH_ORTHO_ORIGIN_X + (SYNTH_ORTHO_W / 2) * SYNTH_ORTHO_PIXEL_M
    center_y = SYNTH_ORTHO_ORIGIN_Y - (SYNTH_ORTHO_H / 2) * SYNTH_ORTHO_PIXEL_M
    pos = ctx.world_to_pixel(center_x, center_y)
    assert pos.col == 50
    assert pos.row == 50


def test_world_to_pixel_round_trips_with_pixel_to_world(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    # Pick a pixel, round-trip it; the world coordinate should be the
    # top-left of that pixel (rasterio convention).
    col, row = 17, 42
    x, y = ctx.pixel_to_world(col, row)
    pos = ctx.world_to_pixel(x, y)
    assert pos.col == col
    assert pos.row == row


def test_contains_xy_inside_footprint(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    assert ctx.contains_xy(SYNTH_ORTHO_ORIGIN_X + 1, SYNTH_ORTHO_ORIGIN_Y - 1)
    # Boundary is inclusive.
    assert ctx.contains_xy(SYNTH_ORTHO_ORIGIN_X, SYNTH_ORTHO_ORIGIN_Y)


def test_contains_xy_outside_footprint(synth_ortho_path: Path):
    ctx = OrthoContext.from_geotiff(synth_ortho_path)
    assert not ctx.contains_xy(SYNTH_ORTHO_ORIGIN_X - 1, SYNTH_ORTHO_ORIGIN_Y)
    assert not ctx.contains_xy(SYNTH_ORTHO_ORIGIN_X + SYNTH_ORTHO_W + 1, SYNTH_ORTHO_ORIGIN_Y)


# ---------------------------------------------------------------------------
# Reprojection
# ---------------------------------------------------------------------------


def test_reproject_no_op_when_crs_matches():
    coords = Coordinates(x=500050, y=3499950, crs=SYNTH_ORTHO_CRS)
    out = reproject_coordinates(coords, SYNTH_ORTHO_CRS)
    assert out is coords  # identity when no transform needed


def test_reproject_round_trip_to_wgs84_and_back():
    """Project the synthetic ortho centre into WGS84, then back; the
    output should match the input within sub-meter pyproj round-trip
    drift."""
    center_x = SYNTH_ORTHO_ORIGIN_X + 50.0
    center_y = SYNTH_ORTHO_ORIGIN_Y - 50.0
    in_utm = Coordinates(x=center_x, y=center_y, crs=SYNTH_ORTHO_CRS)
    in_geo = reproject_coordinates(in_utm, "EPSG:4326")
    assert in_geo.crs == "EPSG:4326"
    # Synthetic ortho sits in UTM 13N at roughly -105° meridian, lat 31° N.
    assert -110 < in_geo.x < -100
    assert 30 < in_geo.y < 33

    back = reproject_coordinates(in_geo, SYNTH_ORTHO_CRS)
    assert back.crs == SYNTH_ORTHO_CRS
    assert back.x == pytest.approx(center_x, abs=0.5)
    assert back.y == pytest.approx(center_y, abs=0.5)


def test_reproject_requires_target_crs():
    coords = Coordinates(x=0, y=0, crs="EPSG:4326")
    with pytest.raises(ValueError):
        reproject_coordinates(coords, "")
