from __future__ import annotations

"""Shared fixtures for the customer-PDF pipeline tests.

The synthetic ortho fixture sits in EPSG:32613 (UTM Zone 13N — central
Texas / New Mexico panhandle) at a known origin so the reprojection
tests can use real EPSG:4326 → UTM transforms (no monkey-patched pyproj).
A 100 × 100 m footprint at 1 m / pixel keeps the GeoTIFF tiny but big
enough that the pixel-position assertions are unambiguous.
"""

from pathlib import Path

import numpy as np
import pytest


SYNTH_ORTHO_CRS = "EPSG:32613"
SYNTH_ORTHO_ORIGIN_X = 500000.0
SYNTH_ORTHO_ORIGIN_Y = 3500000.0  # top-left in projected CRS (north-up)
SYNTH_ORTHO_PIXEL_M = 1.0
SYNTH_ORTHO_W = 100
SYNTH_ORTHO_H = 100


@pytest.fixture
def synth_ortho_path(tmp_path: Path) -> Path:
    """Write a 100x100 single-band GeoTIFF at a known UTM origin.

    Footprint:
        west  = 500_000
        east  = 500_100
        north = 3_500_000
        south = 3_499_900
    """
    import rasterio
    from rasterio.transform import from_origin

    path = tmp_path / "synth_ortho.tif"
    transform = from_origin(
        SYNTH_ORTHO_ORIGIN_X,
        SYNTH_ORTHO_ORIGIN_Y,
        SYNTH_ORTHO_PIXEL_M,
        SYNTH_ORTHO_PIXEL_M,
    )
    data = np.zeros((SYNTH_ORTHO_H, SYNTH_ORTHO_W), dtype=np.uint8)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=SYNTH_ORTHO_H,
        width=SYNTH_ORTHO_W,
        count=1,
        dtype="uint8",
        crs=SYNTH_ORTHO_CRS,
        transform=transform,
    ) as dst:
        dst.write(data, 1)
    return path


def _decimal_to_dms_rationals(degrees: float):
    """Convert ``+ddd.dddddd`` to a (deg, min, sec_rational) triple
    suitable for the GPS EXIF tags. Seconds use denominator 10000 so
    we get ~3 mm of WGS84 precision — plenty for the resolver test
    where we just need the point to land inside the ortho."""
    from PIL.TiffImagePlugin import IFDRational

    deg_total = abs(degrees)
    d = int(deg_total)
    m_total = (deg_total - d) * 60
    m = int(m_total)
    s = (m_total - m) * 60
    return (
        IFDRational(d, 1),
        IFDRational(m, 1),
        IFDRational(int(round(s * 10000)), 10000),
    )


@pytest.fixture
def jpeg_with_gps(tmp_path: Path, synth_ortho_path: Path) -> Path:
    """Small JPEG whose GPS EXIF resolves to the centre of the
    synthetic ortho's footprint.

    The lat/lon is computed at fixture-build time by reprojecting the
    ortho centre from UTM Zone 13N to WGS84. This guarantees the
    point lands inside the footprint regardless of how small the
    fixture ortho is — the Tier 2 resolver test depends on that.

    Pillow 12.x's EXIF API expects ``IFDRational`` for rational tags;
    tuple form raises ``TypeError`` on 12.x.
    """
    from PIL import Image
    from PIL.ExifTags import IFD
    from PIL.TiffImagePlugin import IFDRational

    from tnv.customer_pdf.schema import Coordinates
    from tnv.ortho_io import OrthoContext, reproject_coordinates

    ortho = OrthoContext.from_geotiff(synth_ortho_path)
    cx = (ortho.bounds[0] + ortho.bounds[2]) / 2
    cy = (ortho.bounds[1] + ortho.bounds[3]) / 2
    geo = reproject_coordinates(
        Coordinates(x=cx, y=cy, crs=ortho.crs), "EPSG:4326"
    )
    lat_ref = "N" if geo.y >= 0 else "S"
    lon_ref = "E" if geo.x >= 0 else "W"

    path = tmp_path / "fixture_with_gps.jpg"
    img = Image.new("RGB", (16, 16), (10, 20, 30))
    exif = img.getexif()
    gps_ifd = exif.get_ifd(IFD.GPSInfo)
    gps_ifd[1] = lat_ref
    gps_ifd[2] = _decimal_to_dms_rationals(geo.y)
    gps_ifd[3] = lon_ref
    gps_ifd[4] = _decimal_to_dms_rationals(geo.x)
    # Altitude 1100.5 m above sea level — single rational, NOT a tuple.
    gps_ifd[5] = b"\x00"  # GPSAltitudeRef: 0 = above sea level
    gps_ifd[6] = IFDRational(11005, 10)
    img.save(path, exif=exif)
    return path


@pytest.fixture
def jpeg_without_gps(tmp_path: Path) -> Path:
    from PIL import Image

    path = tmp_path / "fixture_no_gps.jpg"
    Image.new("RGB", (16, 16), (5, 5, 5)).save(path)
    return path
