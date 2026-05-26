"""
Vendor-agnostic data contracts for the geo pipeline layer.

Per ADR-0030, these dataclasses are the canonical interchange types
between the flight-ops layer (which produces captures), the geo
pipelines (which consume captures + produce orthomosaics + tile
pyramids), and downstream consumers (review UI; tnv/ delivery layer;
ml.inference georeferencing utilities).

Tenant isolation
----------------
Every dataclass with tenant scope enforces non-empty ``tenant_id`` /
``mission_id`` / ``site_id`` via ``__post_init__``. Same pattern as
``MethaneDetection``, ``SolarDetection``, ``Mission``, ``TelemetryRecord``.
Working agreement #2.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional


TileFormat = Literal["webp", "png", "jpeg"]


# --------------------------------------------------------------------------- #
# Bounding box
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned bounding box in WGS84 (EPSG:4326).

    Convention: (min_lat, min_lon, max_lat, max_lon) with -90 <= lat <= 90,
    -180 <= lon <= 180. ``min_lat <= max_lat`` and ``min_lon <= max_lon``
    enforced at construction.
    """

    min_lat: float
    min_lon: float
    max_lat: float
    max_lon: float

    def __post_init__(self) -> None:
        for attr, name in (
            (self.min_lat, "min_lat"),
            (self.max_lat, "max_lat"),
        ):
            if not (-90.0 <= attr <= 90.0):
                raise ValueError(f"BoundingBox.{name}={attr} outside [-90, 90]")
        for attr, name in (
            (self.min_lon, "min_lon"),
            (self.max_lon, "max_lon"),
        ):
            if not (-180.0 <= attr <= 180.0):
                raise ValueError(f"BoundingBox.{name}={attr} outside [-180, 180]")
        if self.min_lat > self.max_lat:
            raise ValueError(
                f"BoundingBox.min_lat={self.min_lat} > max_lat={self.max_lat}"
            )
        if self.min_lon > self.max_lon:
            raise ValueError(
                f"BoundingBox.min_lon={self.min_lon} > max_lon={self.max_lon}"
            )

    @property
    def centroid_lat(self) -> float:
        return (self.min_lat + self.max_lat) / 2.0

    @property
    def centroid_lon(self) -> float:
        return (self.min_lon + self.max_lon) / 2.0


# --------------------------------------------------------------------------- #
# Capture
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Capture:
    """A single captured image from a drone mission.

    Inputs to geo pipelines. The tenant + mission + site identifiers
    propagate from the upstream ``flight_ops.Mission``; the per-image
    pose comes from the drone's telemetry stream at capture time
    (NOT from the planned Waypoint — the actual pose may differ from
    the planned pose due to wind / RTK fix / operator intervention).
    """

    image_path: Path
    tenant_id: str
    mission_id: str
    site_id: str
    capture_lat: float
    capture_lon: float
    capture_alt_m_wgs84: float
    yaw_deg: float  # 0-360 from true north
    gimbal_pitch_deg: float  # typically -90 (nadir) for orthomosaic input
    focal_length_px: float  # focal length in pixels (sensor-projected)
    sensor_width_px: int
    sensor_height_px: int
    captured_at_utc: datetime
    rtk_fix: Optional[str] = None  # "fixed" / "float" / "single" / "none"

    def __post_init__(self) -> None:
        for attr in ("tenant_id", "mission_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"Capture.{attr} must be a non-empty string; got {value!r}"
                )
        if not (-90.0 <= self.capture_lat <= 90.0):
            raise ValueError(f"Capture.capture_lat={self.capture_lat} outside [-90, 90]")
        if not (-180.0 <= self.capture_lon <= 180.0):
            raise ValueError(
                f"Capture.capture_lon={self.capture_lon} outside [-180, 180]"
            )
        if not (0.0 <= self.yaw_deg < 360.0):
            raise ValueError(f"Capture.yaw_deg={self.yaw_deg} outside [0, 360)")
        if not (-90.0 <= self.gimbal_pitch_deg <= 30.0):
            raise ValueError(
                f"Capture.gimbal_pitch_deg={self.gimbal_pitch_deg} outside [-90, 30]"
            )
        if self.focal_length_px <= 0:
            raise ValueError(
                f"Capture.focal_length_px={self.focal_length_px} must be > 0"
            )
        if self.sensor_width_px <= 0 or self.sensor_height_px <= 0:
            raise ValueError(
                f"Capture sensor dimensions ({self.sensor_width_px}, "
                f"{self.sensor_height_px}) must be positive"
            )


# --------------------------------------------------------------------------- #
# Orthomosaic
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Orthomosaic:
    """A georeferenced orthorectified mosaic produced by a stitching pipeline.

    Output of ``geo.pipelines.<domain>.orthomosaic.*StitchingPipeline.stitch()``.
    Consumed by ``geo.pipelines.tile_pyramid.TilePyramidPipeline.generate()``,
    by ``geo.exports.export_cog()``, and by the review UI for map display.

    Per the platform convention (``geo/__init__.py``), the orthomosaic is
    written to disk as a Cloud Optimized GeoTIFF; the ``output_path``
    points at that file. CRS is canonically WGS84 (EPSG:4326) for
    interchange; internally the stitching pipeline may use UTM.
    """

    output_path: Path
    tenant_id: str
    mission_id: str
    site_id: str
    bounding_box: BoundingBox
    crs: str  # canonical "EPSG:4326"
    gsd_cm_per_px: float  # ground sample distance
    capture_count: int  # how many Captures contributed
    pipeline_version: str  # canonical "<name>-<semver>-<stage>"
    vendor_tool: str  # e.g. "NodeODM v3.5", "Pix4D Engine v4.7"
    created_at_utc: datetime

    def __post_init__(self) -> None:
        for attr in ("tenant_id", "mission_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"Orthomosaic.{attr} must be a non-empty string; got {value!r}"
                )
        if self.gsd_cm_per_px <= 0:
            raise ValueError(
                f"Orthomosaic.gsd_cm_per_px={self.gsd_cm_per_px} must be > 0"
            )
        if self.capture_count <= 0:
            raise ValueError(
                f"Orthomosaic.capture_count={self.capture_count} must be > 0"
            )


# --------------------------------------------------------------------------- #
# Tile pyramid
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class TilePyramid:
    """An MBTiles tile pyramid generated from an Orthomosaic.

    Output of ``geo.pipelines.tile_pyramid.TilePyramidPipeline.generate()``.
    Consumed by the review UI (online or offline tile serving), field
    tablets running disconnected tile servers, and by ``geo.exports.export_mbtiles()``.
    """

    output_path: Path
    tenant_id: str
    mission_id: str
    site_id: str
    source_orthomosaic_path: Path
    bounding_box: BoundingBox
    min_zoom: int
    max_zoom: int
    tile_format: TileFormat
    pipeline_version: str
    vendor_tool: str
    created_at_utc: datetime

    def __post_init__(self) -> None:
        for attr in ("tenant_id", "mission_id", "site_id"):
            value = getattr(self, attr)
            if not value or not value.strip():
                raise ValueError(
                    f"TilePyramid.{attr} must be a non-empty string; got {value!r}"
                )
        if self.min_zoom < 0 or self.min_zoom > 24:
            raise ValueError(
                f"TilePyramid.min_zoom={self.min_zoom} outside [0, 24]"
            )
        if self.max_zoom < self.min_zoom:
            raise ValueError(
                f"TilePyramid.max_zoom={self.max_zoom} < min_zoom={self.min_zoom}"
            )
        if self.max_zoom > 24:
            raise ValueError(
                f"TilePyramid.max_zoom={self.max_zoom} > 24 (Web Mercator max)"
            )
        if self.tile_format not in ("webp", "png", "jpeg"):
            raise ValueError(
                f"TilePyramid.tile_format={self.tile_format!r} not in "
                "{'webp', 'png', 'jpeg'}"
            )


__all__ = [
    "BoundingBox",
    "Capture",
    "Orthomosaic",
    "TilePyramid",
    "TileFormat",
]
