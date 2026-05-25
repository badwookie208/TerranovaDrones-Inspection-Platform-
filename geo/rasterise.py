from __future__ import annotations

"""Row-polygon rasterisation helpers for agriculture tile analysis.

This module closes the documented scaffold gap in agriculture's plant_counter
and weed_detector: both models fall back to whole-tile analysis when no
crop-row GeoJSON is supplied.  These helpers let them switch to per-row
analysis in one pipeline pass.

Transform chain
---------------
  Input CRS:   WGS84 / EPSG:4326 (row polygon GeoDataFrame)
  Working CRS: ortho tile CRS (``crs`` parameter) — row geometries are
               reprojected to this CRS before rasterisation so pixel
               coordinates align exactly with the tile.
  Output:      numpy uint8 mask (True/False) or int16 row-ID array;
               both are in the pixel space of the tile described by
               ``geotransform`` + ``tile_shape_hw``.
"""

import logging
from pathlib import Path
from typing import Any

import numpy as np


logger = logging.getLogger(__name__)


__all__ = [
    "read_row_polygons_geojson",
    "row_polygons_to_pixel_mask",
    "row_id_per_pixel",
]


def read_row_polygons_geojson(path: str | Path) -> Any:
    """Load a GeoJSON of crop-row polygons into a GeoDataFrame.

    Validation
    ----------
    - File must exist and contain valid GeoJSON.
    - Every feature must have a Polygon or MultiPolygon geometry.
    - At least one feature must be present.
    - CRS must be WGS84 (EPSG:4326 or OGC:CRS84).  If a different CRS is
      detected a WARNING is logged and the GeoDataFrame is reprojected to
      WGS84 before returning.

    Indexing
    --------
    Returns a GeoDataFrame indexed by ``row_id`` (integer, 1-based).  If the
    GeoJSON properties include a ``row_id`` field it is used; otherwise
    ``row_id`` is auto-assigned sequentially (1, 2, … N).

    Parameters
    ----------
    path:
        Absolute or relative path to the GeoJSON file.

    Returns
    -------
    geopandas.GeoDataFrame indexed by ``row_id`` (int, 1-based) with CRS
    set to EPSG:4326.

    Raises
    ------
    FileNotFoundError
        If ``path`` does not exist.
    ValueError
        If the GeoJSON is invalid, contains no features, or contains
        non-polygon geometries.
    ImportError
        If geopandas is not installed.
    """
    try:
        import geopandas as gpd  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "geopandas is required for read_row_polygons_geojson; "
            "install geopandas>=1.1 (already in requirements.txt)"
        ) from exc

    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Row polygon GeoJSON not found: {path}")

    try:
        gdf = gpd.read_file(str(path))
    except Exception as exc:
        raise ValueError(f"Failed to parse GeoJSON at {path}: {exc}") from exc

    if len(gdf) == 0:
        raise ValueError(f"Row polygon GeoJSON at {path} contains no features")

    # Validate geometry types.
    invalid_types = gdf[
        ~gdf.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
    ]
    if len(invalid_types) > 0:
        bad = invalid_types.geometry.geom_type.unique().tolist()
        raise ValueError(
            f"Row polygon GeoJSON must contain only Polygon / MultiPolygon "
            f"geometries; found: {bad}"
        )

    # Check / normalise CRS.
    if gdf.crs is None:
        logger.warning(
            "read_row_polygons_geojson: GeoJSON at %s has no CRS metadata; "
            "assuming WGS84 (EPSG:4326)",
            path,
        )
        gdf = gdf.set_crs("EPSG:4326")
    else:
        # geopandas may return the full WKT; check the EPSG authority code.
        if gdf.crs.to_epsg() not in (4326, None):
            logger.warning(
                "read_row_polygons_geojson: CRS is %s (not WGS84); reprojecting "
                "to EPSG:4326 before returning",
                gdf.crs,
            )
            gdf = gdf.to_crs("EPSG:4326")

    # Assign row_id index.
    if "row_id" in gdf.columns:
        gdf = gdf.set_index("row_id")
    else:
        gdf.index = range(1, len(gdf) + 1)
        gdf.index.name = "row_id"

    return gdf


def row_polygons_to_pixel_mask(
    row_polygons_wgs84: Any,
    geotransform: tuple[float, ...],
    crs: str,
    tile_shape_hw: tuple[int, int],
) -> np.ndarray:
    """Rasterise row polygons into a binary pixel mask for one ortho tile.

    Returns a boolean numpy array of shape ``tile_shape_hw`` (H, W).
    Pixels inside any row polygon are ``True``; inter-row space and field
    edges are ``False``.

    Transform chain
    ---------------
      Input CRS:   WGS84 / EPSG:4326 (``row_polygons_wgs84``)
      Working CRS: ``crs`` (source ortho tile CRS)
      Output:      pixel mask, pixel space of this tile

    Parameters
    ----------
    row_polygons_wgs84:
        GeoDataFrame returned by :func:`read_row_polygons_geojson`.
    geotransform:
        GDAL 6-tuple geotransform from the ortho tile.
    crs:
        CRS of the ortho tile (e.g. ``"EPSG:32617"``).
    tile_shape_hw:
        (height, width) of the output mask in pixels.

    Returns
    -------
    numpy.ndarray of dtype bool, shape (H, W).
    """
    from geo.transform import geotransform_to_affine  # avoid circular at module load

    try:
        import geopandas as gpd  # type: ignore[import-untyped]
        from rasterio.features import rasterize  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "geopandas and rasterio are required for row_polygons_to_pixel_mask"
        ) from exc

    affine = geotransform_to_affine(geotransform)
    h, w = tile_shape_hw

    # Reproject row geometries to the ortho CRS if necessary.
    if row_polygons_wgs84.crs is not None and row_polygons_wgs84.crs.to_epsg() != _crs_to_epsg(crs):
        rows_reprojected = row_polygons_wgs84.to_crs(crs)
    else:
        rows_reprojected = row_polygons_wgs84

    shapes = (
        (geom, 1)
        for geom in rows_reprojected.geometry
        if geom is not None and not geom.is_empty
    )

    mask = rasterize(
        shapes=shapes,
        out_shape=(h, w),
        transform=affine,
        fill=0,
        dtype=np.uint8,
    )
    return mask.astype(bool)


def row_id_per_pixel(
    row_polygons_wgs84: Any,
    geotransform: tuple[float, ...],
    crs: str,
    tile_shape_hw: tuple[int, int],
) -> np.ndarray:
    """Rasterise row polygons into an int16 row-ID array for one ortho tile.

    Returns a numpy int16 array of shape ``tile_shape_hw`` (H, W).
    Each pixel contains the integer ``row_id`` of the row polygon it falls
    inside.  Pixels outside all row polygons (inter-row space, field edges)
    are set to ``0``.

    When row polygons overlap (unusual but possible with wide-row crops), the
    last geometry written wins (rasterio.features.rasterize behaviour).

    Transform chain
    ---------------
      Same as :func:`row_polygons_to_pixel_mask`.

    Parameters
    ----------
    row_polygons_wgs84:
        GeoDataFrame returned by :func:`read_row_polygons_geojson`.
        The GeoDataFrame index (``row_id``) is used as the burn value.
    geotransform:
        GDAL 6-tuple geotransform from the ortho tile.
    crs:
        CRS of the ortho tile.
    tile_shape_hw:
        (height, width) of the output array in pixels.

    Returns
    -------
    numpy.ndarray of dtype int16, shape (H, W).
    0 = inter-row / outside all row polygons.
    """
    from geo.transform import geotransform_to_affine

    try:
        import geopandas as gpd  # type: ignore[import-untyped]
        from rasterio.features import rasterize  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "geopandas and rasterio are required for row_id_per_pixel"
        ) from exc

    affine = geotransform_to_affine(geotransform)
    h, w = tile_shape_hw

    if row_polygons_wgs84.crs is not None and row_polygons_wgs84.crs.to_epsg() != _crs_to_epsg(crs):
        rows_reprojected = row_polygons_wgs84.to_crs(crs)
    else:
        rows_reprojected = row_polygons_wgs84

    # Burn the row_id index value into each polygon.
    shapes = (
        (geom, int(row_id))
        for row_id, geom in zip(rows_reprojected.index, rows_reprojected.geometry)
        if geom is not None and not geom.is_empty
    )

    result = rasterize(
        shapes=shapes,
        out_shape=(h, w),
        transform=affine,
        fill=0,
        dtype=np.int16,
    )
    return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _crs_to_epsg(crs_str: str) -> int | None:
    """Extract the EPSG integer from a CRS string like 'EPSG:32617', or None."""
    try:
        from pyproj import CRS as ProjCRS  # type: ignore[import-untyped]
        return ProjCRS.from_user_input(crs_str).to_epsg()
    except Exception:
        return None
