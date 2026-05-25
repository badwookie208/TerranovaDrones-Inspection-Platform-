"""
TDLAS / laser methane extraction.

The instruments (Pergam Falcon, SeekOps SeekIR, ABB Microguard, etc.) report
path-integrated methane in ppm-metres along a beam that points down from the
drone at the ground. Output here is a geo-tagged sparse point set, one row per
beam measurement, ready for cv-ml's source-finding routine and for downstream
flow-rate estimation against the wind field.

Decisions baked into this module
--------------------------------
- **Output is a GeoDataFrame**, not a raster. TDLAS data is fundamentally
  sparse and irregularly sampled (often along a serpentine flight path).
  Forcing it into a grid loses information. cv-ml's source-finder works
  natively on the point set.
- **Beam path geometry is computed and recorded**, not just the point of
  measurement. The reading is path-integrated, so we record beam_origin (drone
  position), beam_target (where the beam hit the ground, via DEM raycast), and
  beam_path_m (distance). Downstream rate models need this.
- **Wind is attached per-row when fast-changing**, not just once per
  MethaneExtraction. On a long survey leg the wind can rotate; we resample the
  wind series to the measurement timeline.
- **Reference-cell and beam-alignment checks** are pass/fail gates from the
  instrument's own self-test, recorded in `calibration`. If either fails,
  the extraction still emits (for audit) but flags blocking quality issues so
  cv-ml drops it.

What this module does NOT do
----------------------------
- It does not localise the source. That's cv-ml's job (essentially a Bayesian
  inversion over the wind field + point measurements).
- It does not convert ppm-m to ppm. That requires knowing the plume thickness
  along the beam, which only becomes available downstream.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

try:  # pragma: no cover
    import numpy as np
    import pandas as pd
    import geopandas as gpd
    from shapely.geometry import Point
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]
    pd = None  # type: ignore[assignment]
    gpd = None  # type: ignore[assignment]
    Point = None  # type: ignore[assignment]

from .contract import CapturePose, MethaneExtraction, WindVector
from . import quality


__version__ = "0.1.0"


# ---- Tuning knobs --------------------------------------------------------

WGS84_EPSG = 4326
MIN_PPM_M_REPORTABLE = 1.0   # below this, instrument noise dominates
LEG_TIME_GAP_SECONDS = 30.0  # gap > this splits a "survey leg"


# ---- Public API ----------------------------------------------------------


@dataclass
class TDLASExtractionParams:
    """Operator-supplied params for one TDLAS mission's extraction."""

    min_ppm_m_reportable: float = MIN_PPM_M_REPORTABLE
    use_dem_for_beam_target: bool = True
    dem_path: Optional[str] = None  # only used if use_dem_for_beam_target
    leg_time_gap_seconds: float = LEG_TIME_GAP_SECONDS


def extract_survey(
    *,
    measurements_path: str | Path,
    telemetry_path: str | Path,
    ambient_series_path: str | Path,
    wind_series_path: Optional[str | Path],
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    params: Optional[TDLASExtractionParams] = None,
) -> Iterator[MethaneExtraction]:
    """
    Yield one MethaneExtraction per *survey leg*. A leg is a contiguous run
    of measurements with no time gap > ``params.leg_time_gap_seconds``.

    The `data` payload is a GeoDataFrame with columns:

        t_utc                : pandas.Timestamp (UTC)
        lat, lon, alt_m      : drone position at measurement time
        ppm_m                : path-integrated methane in ppm * metres
        beam_path_m          : length of the beam from drone to ground intercept
        beam_origin_xyz      : (lon, lat, alt_m) of beam start (== drone)
        beam_target_xyz      : (lon, lat, ground_alt_m) of beam end
        quality              : per-row int 0-3 (instrument self-reported)
        geometry             : shapely.Point(lon, lat)   # WGS84

    Parameters
    ----------
    measurements_path : Path
        Instrument log. Schema varies by vendor; ``_read_measurements``
        normalises to the canonical schema above.
    telemetry_path : Path
        Drone telemetry (same schema as ogi.py).
    ambient_series_path : Path
        Time-series ambient (T, RH, p). Used to populate each leg's
        ``ambient`` field with the mean over the leg.
    wind_series_path : Path | None
        Time-series wind. When present, each row's wind is resampled to the
        measurement time. When None, the chain falls through to met station /
        HRRR via ``attach_wind`` (not implemented in this scaffold).
    calibration : dict
        Must include ``reference_cell_check_passed`` and
        ``beam_alignment_check_passed`` (per-mission self-test outcomes).
    params : TDLASExtractionParams | None
        Override defaults.

    Yields
    ------
    MethaneExtraction
        One per leg.
    """
    params = params or TDLASExtractionParams()
    measurements_path = Path(measurements_path)
    telemetry_path = Path(telemetry_path)
    ambient_series_path = Path(ambient_series_path)
    raw_paths = [str(measurements_path), str(telemetry_path), str(ambient_series_path)]
    raw_sha256 = {p: _sha256(Path(p)) for p in raw_paths}
    if wind_series_path is not None:
        wind_series_path = Path(wind_series_path)
        raw_paths.append(str(wind_series_path))
        raw_sha256[str(wind_series_path)] = _sha256(wind_series_path)

    # Algorithm outline:
    # 1. Read measurements + telemetry; left-join measurements onto telemetry
    #    on nearest-prior timestamp (tolerance ~50 ms).
    # 2. Compute beam_target by raycasting from (drone_xyz, gimbal_down) onto
    #    DEM. If DEM unavailable, set beam_target = (drone_xyz with alt = 0)
    #    and flag.
    # 3. Resample ambient and (if available) wind onto measurement timestamps.
    # 4. Split into legs on gaps > leg_time_gap_seconds.
    # 5. For each leg, build GeoDataFrame, compute mean pose / mean wind /
    #    mean ambient as the leg's representative values, and yield.

    # TODO: implement
    raw_df = _read_measurements(measurements_path)
    pose_df = _read_telemetry(telemetry_path)
    joined = _join_on_time(raw_df, pose_df, tolerance_ms=50)
    if params.use_dem_for_beam_target and params.dem_path:
        joined = _raycast_beam_targets(joined, dem_path=Path(params.dem_path))
    else:
        joined = _assume_ground_at_zero(joined)

    ambient_df = _read_ambient_series(ambient_series_path)
    wind_df = _read_wind_series(wind_series_path) if wind_series_path else None

    for leg in _split_into_legs(joined, params.leg_time_gap_seconds):
        leg_gdf = _build_leg_gdf(leg)

        # Leg-representative pose (median of leg)
        pose = _representative_pose(leg)
        # Leg-representative ambient (mean over the leg's timespan)
        ambient = _mean_ambient(ambient_df, leg)
        # Leg-representative wind: median speed / circular-mean direction
        wind = _mean_wind(wind_df, leg) if wind_df is not None else None

        # Quality flags: pass calibration self-test + wind + pose checks
        flags = quality.collect_frame_flags(
            pose=pose,
            wind=wind,
            ambient=ambient,
            nuc_age_seconds_at_capture=None,  # N/A for TDLAS
            raw_frame=None,
        )
        if not calibration.get("reference_cell_check_passed", False):
            flags.append("reference_cell_check_failed")
        if not calibration.get("beam_alignment_check_passed", False):
            flags.append("beam_alignment_check_failed")
        flags = sorted(set(flags))

        leg_t_centre = _leg_centre_time(leg)

        yield MethaneExtraction(
            sensor_type="tdlas",
            data=leg_gdf,
            units="ppm_m",
            capture_timestamp_utc=leg_t_centre,
            capture_pose=pose,
            wind=wind,
            ambient=ambient,
            calibration=calibration,
            quality_flags=flags,
            provenance={
                "raw_paths": raw_paths,
                "raw_sha256": raw_sha256,
                "extractor_version": __version__,
                "extractor_params": {
                    "min_ppm_m_reportable": params.min_ppm_m_reportable,
                    "use_dem_for_beam_target": params.use_dem_for_beam_target,
                    "leg_time_gap_seconds": params.leg_time_gap_seconds,
                },
                "model_version": None,
                "tenant_id": tenant_id,
                "site_id": site_id,
                "mission_id": mission_id,
            },
        )


# ---- Internal helpers (stubs) --------------------------------------------


def _read_measurements(path: Path) -> Any:
    """
    Vendor dispatch on file extension / first-line schema. Vendors observed:
      - Pergam Falcon: CSV with TIME, METHANE, R2, ... columns
      - SeekOps SeekIR: HDF5 with /measurements/{t_utc, ppm_m, quality}
      - ABB Microguard: proprietary binary; SDK required
    Returns a normalised pandas.DataFrame with columns:
      t_utc, ppm_m, instrument_quality
    """
    # TODO: implement
    raise NotImplementedError


def _read_telemetry(path: Path) -> Any:
    """Read drone telemetry into a DataFrame; same schema as ogi._make_pose_interpolator."""
    # TODO: implement
    raise NotImplementedError


def _read_ambient_series(path: Path) -> Any:
    """Read ambient T / RH / pressure time-series."""
    # TODO: implement
    raise NotImplementedError


def _read_wind_series(path: Path) -> Any:
    """Read wind speed / direction / gust time-series."""
    # TODO: implement
    raise NotImplementedError


def _join_on_time(measurements: Any, telemetry: Any, *, tolerance_ms: int) -> Any:
    """
    pandas.merge_asof on UTC timestamp with tolerance. Measurements outside
    tolerance get dropped with a warning.
    """
    # TODO: implement
    raise NotImplementedError


def _raycast_beam_targets(joined: Any, *, dem_path: Path) -> Any:
    """
    For each row compute (lon, lat, ground_alt_m) where the beam intersects the
    DEM, assuming gimbal-down (pitch=-90). Records beam_target_xyz and
    beam_path_m. If gimbal is off-nadir, use gimbal pose.
    """
    # TODO: implement using rasterio + a simple downward raycast (or
    #       geographiclib for off-nadir long-range beams).
    raise NotImplementedError


def _assume_ground_at_zero(joined: Any) -> Any:
    """Fallback when no DEM is provided: beam_target = (lon, lat, 0)."""
    # TODO: implement
    raise NotImplementedError


def _split_into_legs(df: Any, gap_seconds: float) -> Iterable[Any]:
    """Yield contiguous-time slices of df, split on any gap > gap_seconds."""
    # TODO: implement
    raise NotImplementedError


def _build_leg_gdf(leg: Any) -> Any:
    """Materialise the canonical GeoDataFrame for one leg (schema in extract_survey docstring)."""
    # TODO: implement; geometry = Point(lon, lat); CRS = EPSG:4326.
    raise NotImplementedError


def _representative_pose(leg: Any) -> CapturePose:
    """Median lat/lon/alt, mean attitude, rtk_fix = ALL rows had fix."""
    # TODO: implement
    raise NotImplementedError


def _mean_ambient(ambient_df: Any, leg: Any) -> dict:
    """Window the ambient time-series to the leg span and average."""
    # TODO: implement; returns dict with the 3 required keys.
    raise NotImplementedError


def _mean_wind(wind_df: Any, leg: Any) -> Optional[WindVector]:
    """Window-and-average wind. Direction uses circular mean."""
    # TODO: implement
    raise NotImplementedError


def _leg_centre_time(leg: Any) -> datetime:
    """Centre timestamp of the leg."""
    # TODO: implement
    raise NotImplementedError


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = ["TDLASExtractionParams", "extract_survey"]
