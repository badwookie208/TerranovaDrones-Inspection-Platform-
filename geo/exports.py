from __future__ import annotations

"""GIS export functions: GeoJSON, KML/KMZ, Shapefile, GeoPackage, COG, MBTiles.

STATUS: STUBS ONLY — implementation is scheduled as a follow-up refactor.

Intent
------
The four domain punchlist modules (``tnv/*_punchlist.py``) each contain
their own GeoJSON and KML export logic.  This module is the future
consolidated home for all six export formats.  When the refactor lands,
the punchlist modules will become thin re-export shims (same migration
pattern as the _geo.py shims).

Each function below raises ``NotImplementedError`` until it is implemented.

Formats and rationale
---------------------
GeoJSON     Web map display (Mapbox, Leaflet, DeckGL); lingua franca for
            detection payloads sent to the Review UI.
KML/KMZ     Field tablets (DJI Pilot 2, Autel Explorer, Google Earth Pro);
            required by several utility O&M teams.
Shapefile   Legacy utility GIS teams using ArcGIS Desktop / QGIS.  The
            format is a pain (column truncation, no geometry mix) but
            customers ask for it.
GeoPackage  Modern replacement for Shapefile; single-file, full column
            names, multiple layers.  Preferred for internal archival.
COG         Cloud Optimised GeoTIFF for orthomosaic storage on S3 with
            TiTiler dynamic tiling.  Output from the photogrammetry
            pipeline; not produced per-detection.
MBTiles     Offline / disconnected tile serving for field tablets.
            Pre-rendered from the COG via rio-cogeo / mbutil.
"""


__all__ = [
    "export_geojson",
    "export_kml",
    "export_shapefile",
    "export_geopackage",
    "export_cog",
    "export_mbtiles",
]

_REFACTOR_NOTE = (
    "scheduled: pull from tnv/*_punchlist.py in a follow-up refactor"
)


def export_geojson(
    detections: object,
    output_path: str,
    *,
    tenant_id: str,
    site_id: str,
    crs: str = "EPSG:4326",
) -> str:
    """Write detection geometries to a GeoJSON file.

    Raises
    ------
    NotImplementedError
        Until the refactor from tnv/*_punchlist.py is complete.
    """
    raise NotImplementedError(_REFACTOR_NOTE)


def export_kml(
    detections: object,
    output_path: str,
    *,
    tenant_id: str,
    site_id: str,
    include_description: bool = True,
) -> str:
    """Write detection geometries to a KML file (or KMZ if path ends in .kmz).

    Raises
    ------
    NotImplementedError
        Until the refactor from tnv/*_punchlist.py is complete.
    """
    raise NotImplementedError(_REFACTOR_NOTE)


def export_shapefile(
    detections: object,
    output_dir: str,
    layer_name: str,
    *,
    tenant_id: str,
    site_id: str,
    crs: str = "EPSG:4326",
) -> str:
    """Write detection geometries to a Shapefile (.shp + sidecar files).

    Column names are truncated to 10 characters per Shapefile spec.
    A .prj sidecar is always written.

    Raises
    ------
    NotImplementedError
        Until the refactor from tnv/*_punchlist.py is complete.
    """
    raise NotImplementedError(_REFACTOR_NOTE)


def export_geopackage(
    detections: object,
    output_path: str,
    layer_name: str,
    *,
    tenant_id: str,
    site_id: str,
    crs: str = "EPSG:4326",
) -> str:
    """Write detection geometries to a GeoPackage (.gpkg).

    Preferred over Shapefile for new integrations: single file, full column
    names, multiple layers, spatial index.

    Raises
    ------
    NotImplementedError
        Until the refactor from tnv/*_punchlist.py is complete.
    """
    raise NotImplementedError(_REFACTOR_NOTE)


def export_cog(
    raster_path: str,
    output_path: str,
    *,
    overview_levels: list[int] | None = None,
    compress: str = "deflate",
    blocksize: int = 512,
) -> str:
    """Convert a flat GeoTIFF to a Cloud Optimised GeoTIFF (COG).

    Uses rio-cogeo or rasterio directly.  Output is written to S3 or local
    filesystem as specified by ``output_path``.  A STAC item sidecar is NOT
    written here; that is the responsibility of the ingest service.

    Raises
    ------
    NotImplementedError
        Until implemented.
    """
    raise NotImplementedError(_REFACTOR_NOTE)


def export_mbtiles(
    cog_path: str,
    output_path: str,
    *,
    min_zoom: int = 10,
    max_zoom: int = 21,
    tile_format: str = "webp",
) -> str:
    """Generate an MBTiles file from a COG for offline / disconnected tile serving.

    Uses rio-cogeo / mbutil under the hood.  Suitable for pre-loading onto
    field tablets running disconnected tile servers.

    Raises
    ------
    NotImplementedError
        Until implemented.
    """
    raise NotImplementedError(_REFACTOR_NOTE)
