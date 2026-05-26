from __future__ import annotations

"""TerraNova Drones — platform-wide geospatial package.

Sub-modules
-----------
geo.transform   Core pixel <-> world coordinate transforms (ORTHO and PER-FRAME paths).
geo.metrics     Area, distance, and centroid helpers.
geo.utm         UTM zone lookup by lon/lat.
geo.rasterise   Row-polygon rasterisation for agriculture tile analysis.
geo.exports     Export stubs: GeoJSON, KML, Shapefile, GeoPackage, COG, MBTiles.
geo.pipelines   Domain-specific orthomosaic stitching pipelines (future home).

CRS convention
--------------
- Input/output for world coordinates: WGS84 / EPSG:4326 (geographic).
- Area / distance work: UTM zone of centroid, or EPSG:6933 EASE-Grid 2.0 as fallback.
- Every function documents input CRS, working CRS, and output CRS.
- Source CRS is always recorded in output file metadata — never silently reprojected.
"""

from geo._version import MODEL_VERSION_REGISTRY, PipelineVersion

__all__ = [
    "MODEL_VERSION_REGISTRY",
    "PipelineVersion",
    "transform",
    "metrics",
    "utm",
    "rasterise",
    "exports",
]
