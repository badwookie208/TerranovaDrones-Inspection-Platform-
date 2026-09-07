from __future__ import annotations

"""Platform-wide pixel <-> world coordinate transforms.

This module is the single authoritative implementation that replaces the four
domain-local ``_geo.py`` stubs in:

  - ml/inference/oil_gas/methane/_geo.py
  - ml/inference/solar/thermal/_geo.py
  - ml/inference/substation/_geo.py
  - ml/inference/agriculture/_geo.py

Those modules are now thin re-export shims that forward to this package so
existing import paths keep working without churn.

Two projection paths
--------------------
ORTHO PATH  — ``geotransform`` + ``crs`` are both present.
  Input CRS:   source ortho CRS (any EPSG/authority code accepted by pyproj)
  Working CRS: source ortho CRS
  Output CRS:  WGS84 / EPSG:4326 (geographic, lon/lat)
  Method:      rasterio Affine applied to pixel centre → (x, y) in source CRS
               → reprojected to EPSG:4326 via pyproj.Transformer (cached).

PER-FRAME PATH  — ``geotransform`` is None, ``pose`` is present.
  Input CRS:   N/A (pixel coords relative to image centre)
  Working CRS: local east/north tangent plane at pose lat/lon
  Output CRS:  WGS84 / EPSG:4326 (geographic, lon/lat)
  Method:      Flat-earth approximation: 60° diagonal FOV (configurable),
               pose altitude AGL, small-angle approximation
               (1° lat = 111 320 m; 1° lon = 111 320 m × cos(lat)).
  AXIS CONVENTION: at yaw=0, the TOP of the frame maps NORTH (ahead) and the
               RIGHT of the frame maps EAST — ordinary north-up/east-right map
               orientation. Measured on real DJI M3T flight data, not assumed;
               the two axes are constrained by *different* observables, so see
               ``_perframe_pixel_to_world_coords`` for both measurements and
               ``tests/test_geo_transform.py`` for the pinned properties. The
               y axis was WRONG before 2026-07-29, which mirrored every R-JPEG
               detection fore/aft about the frame centre.
  LIMITATIONS: This is deliberately approximate.
    - Assumes nadir capture (pitch = -90°).
    - 60° diagonal FOV is a placeholder; real intrinsics vary by camera model.
    - Flat ground at pose lat/lon — terrain relief is ignored.
    - No lens distortion correction.
    - No pose covariance propagation.
    Suitable for: review-UI polygon placement, rough anomaly triage.
    NOT suitable for: survey-grade georeferencing, legal cadastral work.
  Future work: geo.photogrammetry will expose proper forward-projection via
    camera intrinsic matrix + DSM ray intersection (out of scope here).

Transformer caching
-------------------
pyproj.Transformer objects are expensive to construct.  We cache them by
(src_crs_normalised, dst_crs_normalised) in a module-level dict — this is safe
because Transformer objects are thread-safe and immutable after construction.
"""

import logging
import math
from typing import Any

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import transform as shapely_transform


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# ⛔ RETIRED. Kept only so the comment in `_perframe_pixel_to_world_coords`
# has something to point at. It was a placeholder value matching no camera
# in the fleet, and multiplying it by an ellipsoidal altitude produced
# positions ~20x out. Nothing reads it now; do not reintroduce a default
# FOV here -- pass a real `gsd_m_per_px` instead.
_DIAGONAL_FOV_DEG: float = 60.0  # unused
"""Placeholder diagonal FOV in degrees for the per-frame flat-earth path.

Real per-camera intrinsics live in ``tnv.ingest.KNOWN_THERMAL_CAMERAS`` and
will be looked up via ``calibration.camera_model`` once ``geo.photogrammetry``
exposes that lookup.  Matches the value used in all four domain _geo.py stubs.
"""

_METRES_PER_DEG_LAT: float = 111_320.0
"""Approximate metres per degree of latitude at the equator.
Longitude term is scaled by cos(lat) at call time.
Matches the value used in all four domain _geo.py stubs."""


# ---------------------------------------------------------------------------
# Internal transformer cache
# ---------------------------------------------------------------------------

_TRANSFORMER_CACHE: dict[tuple[str, str], Any] = {}
"""Module-level cache: (normalised_src_crs, normalised_dst_crs) -> Transformer.

Populated lazily on first use.  pyproj.Transformer objects are thread-safe
once constructed; no lock is needed for read access in CPython.
"""


def _normalise_crs(crs: str) -> str:
    """Canonicalise a CRS string for cache-key comparison."""
    return (crs or "").upper().replace(" ", "")


def _get_transformer(src_crs: str, dst_crs: str) -> Any:
    """Return a cached ``pyproj.Transformer`` for (src_crs -> dst_crs).

    Raises ``ImportError`` if pyproj is not installed.
    """
    try:
        from pyproj import Transformer  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "pyproj is required for CRS reprojection; "
            "install pyproj>=3.7 (already in requirements.txt)"
        ) from exc

    key = (_normalise_crs(src_crs), _normalise_crs(dst_crs))
    if key not in _TRANSFORMER_CACHE:
        _TRANSFORMER_CACHE[key] = Transformer.from_crs(
            src_crs, dst_crs, always_xy=True
        )
    return _TRANSFORMER_CACHE[key]


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------


def geotransform_to_affine(geotransform: tuple[float, ...]) -> Any:
    """Convert a GDAL 6-tuple geotransform to a ``rasterio.Affine`` object.

    The GDAL geotransform convention is ``(x_origin, x_pixel_size, x_rotation,
    y_origin, y_rotation, y_pixel_size)`` — i.e. ``(c, a, b, f, d, e)`` in
    ``Affine(a, b, c, d, e, f)`` notation.

    This helper is public so callers that need the Affine object directly
    (e.g. for rasterio.features.rasterize) can reuse it without re-importing
    rasterio themselves.

    Raises ``ImportError`` if rasterio is not installed.
    Raises ``ValueError`` if ``geotransform`` is not a 6-element sequence.
    """
    try:
        from rasterio.transform import Affine  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "rasterio is required for geotransform->Affine conversion; "
            "install rasterio>=1.5 (already in requirements.txt)"
        ) from exc

    if len(geotransform) != 6:
        raise ValueError(
            f"geotransform must be a 6-element sequence (GDAL convention: "
            f"x_origin, x_pixel_size, x_rotation, y_origin, y_rotation, y_pixel_size); "
            f"got length {len(geotransform)}"
        )
    # GDAL order: (x_origin, x_scale, x_rot, y_origin, y_rot, y_scale)
    # Affine(a, b, c, d, e, f) = Affine(x_scale, x_rot, x_origin, y_rot, y_scale, y_origin)
    c, a, b, f, d, e = geotransform  # GDAL: c=xoff, a=xscale, b=xskew, f=yoff, d=yskew, e=yscale
    return Affine(a, b, c, d, e, f)


def reproject_geometry(geom: Any, src_crs: str, dst_crs: str) -> Any:
    """Reproject a shapely geometry from ``src_crs`` to ``dst_crs``.

    Uses a cached ``pyproj.Transformer`` (instantiated once per unique CRS pair).
    The transform is applied via ``shapely.ops.transform``, which handles all
    geometry types (Point, Polygon, MultiPolygon, etc.).

    Transform chain
    ---------------
      Input CRS:   ``src_crs`` (any authority code accepted by pyproj)
      Output CRS:  ``dst_crs``

    Raises ``ImportError`` if pyproj is not installed.
    """
    transformer = _get_transformer(src_crs, dst_crs)
    return shapely_transform(transformer.transform, geom)


# ---------------------------------------------------------------------------
# ORTHO PATH (private)
# ---------------------------------------------------------------------------


def _ortho_pixel_polygon_to_wgs84(
    polygon_px: list[tuple[float, float]],
    geotransform: tuple[float, ...],
    crs: str,
) -> Polygon | None:
    """ORTHO PATH: pixel polygon -> WGS84 polygon via affine + reprojection.

    Input CRS:   ``crs`` (source ortho CRS)
    Working CRS: ``crs``
    Output CRS:  WGS84 / EPSG:4326

    Applies pixel-centre offset (+0.5 col, +0.5 row) before the affine
    transform, consistent with the rasterio convention and all four domain stubs.
    """
    if len(polygon_px) < 3:
        return None

    try:
        affine = geotransform_to_affine(geotransform)
    except (ImportError, ValueError) as exc:
        logger.warning("_ortho_pixel_polygon_to_wgs84: geotransform error — %s", exc)
        return None

    src_coords: list[tuple[float, float]] = []
    for col, row in polygon_px:
        # Pixel-centre convention: shift by +0.5 before applying affine.
        # Equivalent to rasterio.transform.xy(..., offset="center"); we hand-roll
        # the affine multiplication to keep this path independent of rasterio
        # when the caller only needs ortho geotransform math.
        x, y = affine * (float(col) + 0.5, float(row) + 0.5)
        src_coords.append((float(x), float(y)))

    crs_norm = _normalise_crs(crs)
    if crs_norm in ("EPSG:4326", "OGC:CRS84"):
        wgs_coords: list[tuple[float, float]] = src_coords
    else:
        try:
            transformer = _get_transformer(crs, "EPSG:4326")
            wgs_coords = [transformer.transform(x, y) for x, y in src_coords]
        except ImportError as exc:
            logger.warning(
                "_ortho_pixel_polygon_to_wgs84: pyproj not available for "
                "reprojection — %s", exc
            )
            return None
        except Exception as exc:
            logger.warning(
                "_ortho_pixel_polygon_to_wgs84: reprojection failed — %s", exc
            )
            return None

    if wgs_coords[0] != wgs_coords[-1]:
        wgs_coords.append(wgs_coords[0])
    try:
        return Polygon(wgs_coords)
    except Exception:  # pragma: no cover - defensive
        return None


def _ortho_pixel_point_to_wgs84(
    pixel_xy: tuple[float, float],
    geotransform: tuple[float, ...],
    crs: str,
) -> Point | None:
    """ORTHO PATH: single pixel -> WGS84 point."""
    col, row = pixel_xy
    try:
        affine = geotransform_to_affine(geotransform)
    except (ImportError, ValueError) as exc:
        logger.warning("_ortho_pixel_point_to_wgs84: geotransform error — %s", exc)
        return None

    x, y = affine * (float(col) + 0.5, float(row) + 0.5)

    crs_norm = _normalise_crs(crs)
    if crs_norm in ("EPSG:4326", "OGC:CRS84"):
        return Point(x, y)
    try:
        transformer = _get_transformer(crs, "EPSG:4326")
        wx, wy = transformer.transform(x, y)
        return Point(wx, wy)
    except Exception as exc:
        logger.warning("_ortho_pixel_point_to_wgs84: reprojection failed — %s", exc)
        return None


# ---------------------------------------------------------------------------
# PER-FRAME PATH (private)
# ---------------------------------------------------------------------------


def _perframe_pixel_to_world_coords(
    pixel_xy_list: list[tuple[float, float]],
    pose: Any,
    image_hw: tuple[int, int],
    gsd_m_per_px: float | None = None,
) -> list[tuple[float, float]] | None:
    """PER-FRAME PATH: convert a list of pixel coords to (lon, lat) world coords.

    APPROXIMATE flat-earth implementation.  See module docstring for limitations.

    Input CRS:   image pixel space (origin = top-left)
    Working CRS: local east/north tangent plane at pose lat/lon
    Output CRS:  WGS84 / EPSG:4326 (geographic, lon first)

    The ``pose`` object is accessed via duck-typing — it must expose:
      - ``lat_deg`` or ``lat``:   WGS84 latitude in degrees
      - ``lon_deg`` or ``lon``:   WGS84 longitude in degrees
      - ``alt_m_wgs84``:          altitude above WGS84 ellipsoid in metres
        (⛔ NOT an AGL proxy -- it is an ellipsoidal height, and this
        function no longer derives scale from it. Pass ``gsd_m_per_px``.)
      - ``yaw_deg`` or ``yaw``:   heading clockwise from north in degrees (optional; 0 if absent)

    Agriculture's ``AgCapturePose`` uses ``lat``/``lon``/``yaw`` spellings;
    all other domains use ``lat_deg``/``lon_deg``/``yaw_deg``.  Both are
    handled via ``getattr`` fallback chains.

    Returns ``None`` — never raises — on missing/invalid pose.
    """
    if pose is None or getattr(pose, "alt_m_wgs84", None) is None:
        return None

    h, w = image_hw
    if gsd_m_per_px is not None and gsd_m_per_px > 0.0:
        ground_m_per_pixel = float(gsd_m_per_px)
    else:
        # 🔴 THIS USED TO GUESS, AND THE GUESS WAS WRONG BY A FACTOR OF ~20.
        #
        #     ifov = deg2rad(_DIAGONAL_FOV_DEG) / hypot(h, w)
        #     ground_m_per_pixel = pose.alt_m_wgs84 * tan(ifov)
        #
        # Two independent errors, compounding:
        #
        #   1. `alt_m_wgs84` is height above the WGS84 ELLIPSOID -- the
        #      extraction contract says so in as many words -- and it was
        #      being used as height above GROUND. At a substation on ~250 m
        #      terrain, a drone 10 m up reports ~226 m. Every polygon came out
        #      ~20x too large and every centroid landed tens of metres away.
        #      The old docstring called the field an "AGL proxy", which is
        #      where the mistake lived.
        #   2. `_DIAGONAL_FOV_DEG = 60.0` is a placeholder, not any camera in
        #      the fleet.
        #
        # ⛔ A wrong position is worse than no position, and worse in the
        # quiet way: the polygon is well-formed, the centroid plots on a map,
        # and nothing about it announces that it is fiction. On a substation
        # it also poisons `tnv/substation_identity.py`, which matches findings
        # BY POSITION.
        #
        # So this refuses. Callers that know their scale pass `gsd_m_per_px`;
        # `thermography/extract/solar/rjpeg.py::_compute_gsd_m_per_px` is the
        # pattern -- real intrinsics, a real AGL, and `(None, ["gsd_unknown"])`
        # rather than a plausible number when it cannot resolve one.
        return None

    # Support both field-name spellings used across the four domains.
    # Agriculture uses lat/lon/yaw; the other three use lat_deg/lon_deg/yaw_deg.
    lat0 = float(getattr(pose, "lat_deg", getattr(pose, "lat", 0.0)))
    lon0 = float(getattr(pose, "lon_deg", getattr(pose, "lon", 0.0)))
    yaw_deg = float(getattr(pose, "yaw_deg", getattr(pose, "yaw", 0.0)))

    yaw_rad = np.deg2rad(yaw_deg)
    cos_y = float(np.cos(yaw_rad))
    sin_y = float(np.sin(yaw_rad))

    cos_lat = float(max(np.cos(np.deg2rad(lat0)), 1e-6))

    world_coords: list[tuple[float, float]] = []
    for px, py in pixel_xy_list:
        # The image y axis is FLIPPED relative to the north/along-track axis:
        # array row indices increase downward, while northing increases upward.
        # x needs no flip. Net effect at yaw=0: top of frame -> north (ahead),
        # right of frame -> east. That is the ordinary north-up/east-right map
        # orientation, which is what a nadir view gives (looking down preserves
        # handedness relative to a map).
        #
        # This is measured, not assumed, and BOTH signs were tested independently
        # because they are constrained by different observables:
        #
        #   y: 81 consecutive frame pairs on the real 2026-07-29 Permian block-85
        #      flight. A fixed ground feature (ORB-matched) projected through two
        #      consecutive poses must land in the same place. Before the flip the
        #      two frames disagreed by p50 6.10 m = 1.99x the 3.07 m inter-frame
        #      step -- the arithmetic signature of a sign error -- and after it
        #      they agree to p50 0.24 m, which is the independently measured
        #      relative-pose floor (0.22 m, PR-0 of the frame-to-frame arc).
        #
        #   x: consecutive frames CANNOT constrain this. They are displaced
        #      almost purely along-track, both frames apply the same x sign, and
        #      a lateral error cancels exactly -- the x hypotheses tie at 0.24 m.
        #      Settled instead on 85 CROSS-PASS pairs (close in space, >40 frames
        #      apart, headings reversed >120 deg), where an x error doubles
        #      rather than cancels:
        #           (+dx, -dy)  1.38 m   <- this
        #           (-dx, -dy) 11.65 m
        #           (+dx, +dy) 19.08 m   <- pre-2026-07-29 behaviour
        #           (-dx, +dy) 22.21 m
        #      (Cross-pass residuals are larger than consecutive ones because
        #      absolute GPS drift accumulates between passes; 1.38 m sits inside
        #      the known 1-3 m non-RTK absolute error.)
        #
        # Consequence of the old y sign: every per-frame (R-JPEG) detection was
        # placed mirrored fore/aft about the frame centre -- up to ~8.5 m out at
        # the frame edge, more than the ~2.3 m row pitch, so detections landed on
        # the wrong panel row. Counts were unaffected, which is why nothing
        # caught it: the error moves a detection without adding or removing one.
        #
        # A different camera family / gimbal mounting needs this re-verified;
        # tests/test_geo_transform.py pins both axes separately.
        dx_pix = float(px) - w / 2.0
        dy_pix = h / 2.0 - float(py)
        # Rotate pixel offsets by yaw to get east/north metres.
        east_m = (dx_pix * cos_y + dy_pix * sin_y) * ground_m_per_pixel
        north_m = (-dx_pix * sin_y + dy_pix * cos_y) * ground_m_per_pixel
        dlat = north_m / _METRES_PER_DEG_LAT
        dlon = east_m / (_METRES_PER_DEG_LAT * cos_lat)
        world_coords.append((lon0 + dlon, lat0 + dlat))

    return world_coords


def _perframe_world_to_pixel_coords(
    lonlat_list: list[tuple[float, float]],
    pose: Any,
    image_hw: tuple[int, int],
    gsd_m_per_px: float | None = None,
) -> list[tuple[float, float]] | None:
    """PER-FRAME PATH: the exact inverse of
    :func:`_perframe_pixel_to_world_coords`.

    Forward, for one pixel::

        dx = px - w/2                    dy = h/2 - py
        east  = ( dx*cos_yaw + dy*sin_yaw) * gsd
        north = (-dx*sin_yaw + dy*cos_yaw) * gsd

    The rotation is orthonormal, so inverting it is a transpose::

        dx = ( east*cos_yaw - north*sin_yaw) / gsd
        dy = ( east*sin_yaw + north*cos_yaw) / gsd

    ⛔ **Why this exists.** The substation thermal-anomaly head is handed
    component polygons in WGS84 and needs the pixels back to read temperatures
    off the °C array. It had no way to do that, so
    ``ThermalAnomalyDetector._polygon_pixel_bbox`` returned ``None`` for every
    component and the head could not emit a record **on any input** -- no peak
    temperature, no ΔT, no NETA severity, for anything in the yard.

    ⚠️ It returned ``None`` for a good reason: what it replaced ignored the
    polygon and returned a fixed rectangle at the centre of the frame, which
    priced every component off the same window. Refusing was right until there
    was something honest to return. This is that something.

    ⚠️ Accurate only when the polygon came from the SAME frame, pose and GSD:
    it is a round trip, not a general georeferencing. Both directions share the
    flat-earth approximation, so the error cancels rather than accumulating.
    Feeding it a polygon from a different frame gives a well-formed and
    meaningless answer.

    Returns ``None`` — never raises — on a missing pose or an unresolvable
    scale, matching the forward direction. See its comment for why a guessed
    scale is worse than no answer.
    """
    if pose is None or getattr(pose, "alt_m_wgs84", None) is None:
        return None
    if gsd_m_per_px is None or not gsd_m_per_px > 0.0:
        return None

    h, w = image_hw
    ground_m_per_pixel = float(gsd_m_per_px)

    lat0 = float(getattr(pose, "lat_deg", getattr(pose, "lat", 0.0)))
    lon0 = float(getattr(pose, "lon_deg", getattr(pose, "lon", 0.0)))
    yaw_deg = float(getattr(pose, "yaw_deg", getattr(pose, "yaw", 0.0)))

    yaw_rad = np.deg2rad(yaw_deg)
    cos_y = float(np.cos(yaw_rad))
    sin_y = float(np.sin(yaw_rad))
    cos_lat = float(max(np.cos(np.deg2rad(lat0)), 1e-6))

    pixels: list[tuple[float, float]] = []
    for lon, lat in lonlat_list:
        north_m = (float(lat) - lat0) * _METRES_PER_DEG_LAT
        east_m = (float(lon) - lon0) * _METRES_PER_DEG_LAT * cos_lat
        dx_pix = (east_m * cos_y - north_m * sin_y) / ground_m_per_pixel
        dy_pix = (east_m * sin_y + north_m * cos_y) / ground_m_per_pixel
        pixels.append((dx_pix + w / 2.0, h / 2.0 - dy_pix))

    return pixels


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def pixel_polygon_to_wgs84(
    polygon_px: list[tuple[float, float]],
    geotransform: tuple[float, ...] | None,
    crs: str | None,
    *,
    pose: Any = None,
    image_hw: tuple[int, int] | None = None,
    gsd_m_per_px: float | None = None,
    frame_index: int | None = None,
) -> Polygon | None:
    """Convert a polygon in pixel coordinates to a WGS84 shapely Polygon.

    This is the universal public entry point replacing all four domain _geo.py
    ``pixel_polygon_to_wgs84`` implementations.

    Dispatch logic
    --------------
    1. If ``geotransform`` and ``crs`` are both present:
       ORTHO PATH — real projection via rasterio Affine + pyproj reprojection.
    2. Else if ``pose`` and ``image_hw`` are present:
       PER-FRAME PATH — flat-earth approximation (approximate, review-UI grade).
       A WARNING is logged so the audit trail captures the fallback.
    3. Else:
       Returns ``None`` and logs a WARNING (no usable spatial context).

    NEVER raises — this function is called per-detection in a tight loop.
    One bad polygon must not kill the batch.

    Parameters
    ----------
    polygon_px:
        Sequence of (col, row) pixel coordinates.  Minimum 3 points.
        Ring closure is applied automatically if missing.
    geotransform:
        GDAL 6-tuple geotransform from the ortho tile's metadata.
        Pass ``None`` to force the per-frame path.
    crs:
        Authority string for the ortho tile's CRS (e.g. ``"EPSG:32617"``).
        Pass ``None`` to force the per-frame path.
    pose:
        Drone pose object with duck-typed fields: ``lat_deg``/``lat``,
        ``lon_deg``/``lon``, ``alt_m_wgs84``, ``yaw_deg``/``yaw``.
        Used only when ``geotransform``/``crs`` are absent.
    image_hw:
        (height, width) of the source image frame in pixels.
        Required for the per-frame path; ignored on the ortho path.
    gsd_m_per_px:
        Ground sampling distance in metres per pixel, pre-computed by the
        extraction pipeline (e.g. from altitude AGL + camera focal length).
        When provided and positive, overrides the FOV-based GSD estimate in
        the per-frame path.
    frame_index:
        Optional frame index for audit log context; does not affect output.

    Returns
    -------
    shapely.Polygon in WGS84 / EPSG:4326, or ``None`` on failure.
    """
    if geotransform is not None and crs is not None:
        return _ortho_pixel_polygon_to_wgs84(polygon_px, geotransform, crs)

    if pose is not None and image_hw is not None:
        logger.warning(
            "pixel_polygon_to_wgs84: falling back to flat-earth per-frame "
            "projection (APPROXIMATE — suitable for review-UI only, not "
            "survey-grade); frame_index=%s, polygon_vertex_count=%d",
            frame_index,
            len(polygon_px),
        )
        world_coords = _perframe_pixel_to_world_coords(
            polygon_px, pose, image_hw, gsd_m_per_px=gsd_m_per_px
        )
        if world_coords is None:
            logger.warning(
                "pixel_polygon_to_wgs84: dropping contour — missing/invalid pose "
                "(pose=%r); frame_index=%s, polygon_vertex_count=%d",
                pose,
                frame_index,
                len(polygon_px),
            )
            return None
        if len(world_coords) < 3:
            return None
        if world_coords[0] != world_coords[-1]:
            world_coords.append(world_coords[0])
        try:
            return Polygon(world_coords)
        except Exception:  # pragma: no cover - defensive
            return None

    logger.warning(
        "pixel_polygon_to_wgs84: dropping contour — no geotransform/crs AND "
        "no pose/image_hw available; frame_index=%s, polygon_vertex_count=%d",
        frame_index,
        len(polygon_px),
    )
    return None


def pixel_point_to_wgs84(
    pixel_xy: tuple[float, float],
    geotransform: tuple[float, ...] | None,
    crs: str | None,
    *,
    pose: Any = None,
    image_hw: tuple[int, int] | None = None,
    gsd_m_per_px: float | None = None,
) -> Point | None:
    """Convert a single pixel coordinate to a WGS84 shapely Point.

    Same two-path dispatch as :func:`pixel_polygon_to_wgs84`.
    Returns ``None`` on failure; never raises.

    Parameters
    ----------
    pixel_xy:
        (col, row) pixel coordinate.
    geotransform, crs, pose, image_hw, gsd_m_per_px:
        Same semantics as :func:`pixel_polygon_to_wgs84`.
    """
    if geotransform is not None and crs is not None:
        return _ortho_pixel_point_to_wgs84(pixel_xy, geotransform, crs)

    if pose is not None and image_hw is not None:
        world_coords = _perframe_pixel_to_world_coords(
            [pixel_xy], pose, image_hw, gsd_m_per_px=gsd_m_per_px
        )
        if world_coords is None or len(world_coords) == 0:
            return None
        try:
            return Point(world_coords[0])
        except Exception:  # pragma: no cover - defensive
            return None

    logger.warning(
        "pixel_point_to_wgs84: no geotransform/crs AND no pose/image_hw; "
        "returning None for pixel_xy=%r",
        pixel_xy,
    )
    return None


def wgs84_to_pixel(
    point_or_polygon_wgs84: Any,
    geotransform: tuple[float, ...],
    crs: str,
) -> Any:
    """Inverse transform: WGS84 geometry -> pixel coordinates.

    Used for cropping ortho tiles by a WGS84 footprint (e.g. a field boundary
    polygon or a bounding box from a frontend query).

    Transform chain
    ---------------
      Input CRS:   WGS84 / EPSG:4326
      Working CRS: ``crs`` (source ortho CRS)
      Output CRS:  pixel space (col, row) — no CRS, relative to this tile

    The inverse affine is applied after reprojecting from EPSG:4326 to ``crs``.

    Raises ``ImportError`` if rasterio or pyproj is not installed.
    Raises ``ValueError`` if the geotransform is not a valid 6-tuple.
    """
    affine = geotransform_to_affine(geotransform)
    inv_affine = ~affine

    crs_norm = _normalise_crs(crs)

    def _to_pixel(xs: Any, ys: Any) -> tuple[Any, Any]:
        # xs, ys are sequences of coordinates passed by shapely.ops.transform
        pixel_cols = []
        pixel_rows = []
        for x, y in zip(xs, ys):
            if crs_norm not in ("EPSG:4326", "OGC:CRS84"):
                transformer = _get_transformer("EPSG:4326", crs)
                x, y = transformer.transform(x, y)
            col, row = inv_affine * (x, y)
            pixel_cols.append(col)
            pixel_rows.append(row)
        return pixel_cols, pixel_rows

    return shapely_transform(_to_pixel, point_or_polygon_wgs84)


# ---------------------------------------------------------------------------
# Methane-specific adapter (preserves the private signature used by
# ogi_plume_unet.py and hyperspectral_plume_detector.py)
# ---------------------------------------------------------------------------


def _pixel_polygon_to_wgs84(
    pose: Any,
    polygon: list[tuple[int, int]],
    image_hw: tuple[int, int],
    *,
    sensor: str | None = None,
    frame_index: int | None = None,
) -> Polygon | None:
    """Adapter preserving the methane-domain private calling convention.

    The methane model heads call:
        _pixel_polygon_to_wgs84(pose, pixel_polygon, image_hw=..., sensor=...)

    with ``pose`` as the FIRST positional argument — opposite to every other
    domain.  This adapter normalises to the shared implementation.

    This function is NOT part of the public geo.transform API.  It is
    re-exported from ml/inference/oil_gas/methane/_geo.py (the shim) so that
    the model heads continue to work without modification.

    The ``sensor`` kwarg is used for audit-log context only; it does not
    affect the projection result.
    """
    return pixel_polygon_to_wgs84(
        polygon,
        None,       # no geotransform — always per-frame for methane OGI
        None,       # no crs
        pose=pose,
        image_hw=image_hw,
        frame_index=frame_index,
    )


__all__ = [
    "geotransform_to_affine",
    "reproject_geometry",
    "pixel_polygon_to_wgs84",
    "pixel_point_to_wgs84",
    "wgs84_to_pixel",
    "_pixel_polygon_to_wgs84",  # methane-domain adapter; keep for shim re-export
]
