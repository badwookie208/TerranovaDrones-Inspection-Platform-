from __future__ import annotations

"""Orthomosaic IO + geospatial helpers.

Consolidates the CRS / affine / bounds reading that today lives split
across :mod:`tnv.validate` and (in future PRs) the rendering layer.
The orthomosaic is the spatial ground truth for the customer-PDF
pipeline (see :mod:`tnv.customer_pdf`); every finding gets reprojected
into the ortho's CRS before being placed.

This module does not modify the existing read paths in
:mod:`tnv.validate` / :mod:`tnv.report`; it ships as a new utility
those modules can adopt later. Stitcher-agnostic — works with any
GeoTIFF (Pix4D, DroneDeploy, ODM, Metashape).
"""

from dataclasses import dataclass
from pathlib import Path

from tnv.customer_pdf.schema import Coordinates, PixelPosition


@dataclass(frozen=True)
class OrthoContext:
    """Cached geospatial metadata for an orthomosaic GeoTIFF.

    Built once via :meth:`from_geotiff` and passed to the
    coordinate-resolution chain so we don't reopen the raster per
    finding. The raster pixels themselves aren't loaded — only the
    geo-header.

    Fields
    ------
    path:
        Absolute path to the GeoTIFF on disk.
    crs:
        EPSG-style CRS string (e.g. ``"EPSG:32613"``) for the ortho
        coordinate system. Empty string when the raster lacks a CRS
        (treat as a hard error upstream — the resolver can't place
        anything against a CRS-less ortho).
    affine:
        Six-tuple ``(a, b, c, d, e, f)`` from rasterio's
        :class:`Affine` transform. For typical north-up orthos
        ``b == d == 0``, ``a > 0``, ``e < 0`` (rows count down in
        world Y as they count up in image Y).
    width_px / height_px:
        Raster dimensions in pixels.
    bounds:
        ``(left, bottom, right, top)`` in ortho CRS units.
    """

    path: Path
    crs: str
    affine: tuple[float, float, float, float, float, float]
    width_px: int
    height_px: int
    bounds: tuple[float, float, float, float]

    @classmethod
    def from_geotiff(cls, path: Path) -> OrthoContext:
        """Open ``path`` with rasterio and snapshot the geo-header."""
        import rasterio

        path = Path(path)
        with rasterio.open(path) as src:
            transform = src.transform
            return cls(
                path=path,
                crs=str(src.crs) if src.crs else "",
                affine=(
                    transform.a,
                    transform.b,
                    transform.c,
                    transform.d,
                    transform.e,
                    transform.f,
                ),
                width_px=int(src.width),
                height_px=int(src.height),
                bounds=(
                    float(src.bounds.left),
                    float(src.bounds.bottom),
                    float(src.bounds.right),
                    float(src.bounds.top),
                ),
            )

    # ------------------------------------------------------------------
    # geometry
    # ------------------------------------------------------------------

    def contains_xy(self, x: float, y: float) -> bool:
        """True iff ``(x, y)`` (in ortho CRS) lies inside the ortho
        footprint (inclusive on all four edges)."""
        left, bottom, right, top = self.bounds
        return left <= x <= right and bottom <= y <= top

    def world_to_pixel(self, x: float, y: float) -> PixelPosition:
        """Convert ortho-CRS ``(x, y)`` to pixel ``(col, row)``.

        Inverts the 2D affine. For typical north-up orthos this
        collapses to ``col = (x - c) / a, row = (y - f) / e`` — but
        the general inverse is implemented so non-axis-aligned
        rasters (rotated drone strips, registered Metashape output)
        also work.
        """
        a, b, c, d, e, f = self.affine
        det = a * e - b * d
        if det == 0:
            raise ValueError(
                f"world_to_pixel: degenerate affine for {self.path} (det=0)"
            )
        col = (e * (x - c) - b * (y - f)) / det
        row = (-d * (x - c) + a * (y - f)) / det
        return PixelPosition(col=int(round(col)), row=int(round(row)))

    def pixel_to_world(self, col: float, row: float) -> tuple[float, float]:
        """Inverse of :meth:`world_to_pixel`; primarily used in tests."""
        a, b, c, d, e, f = self.affine
        x = a * col + b * row + c
        y = d * col + e * row + f
        return x, y


# ---------------------------------------------------------------------------
# CRS reprojection
# ---------------------------------------------------------------------------


def reproject_coordinates(coords: Coordinates, target_crs: str) -> Coordinates:
    """Reproject ``coords`` into ``target_crs``.

    Uses pyproj with ``always_xy=True`` so the ``(x, y) = (lon, lat)``
    convention is consistent for both geographic and projected CRSes.
    Returns a new :class:`Coordinates`; the input is not mutated.
    A no-op when ``coords.crs`` already matches ``target_crs``.
    """
    if not target_crs:
        raise ValueError("reproject_coordinates: target_crs is required")
    if coords.crs == target_crs:
        return coords
    from pyproj import Transformer

    transformer = Transformer.from_crs(coords.crs, target_crs, always_xy=True)
    new_x, new_y = transformer.transform(coords.x, coords.y)
    return Coordinates(
        x=float(new_x),
        y=float(new_y),
        crs=target_crs,
        elevation_m=coords.elevation_m,
    )
