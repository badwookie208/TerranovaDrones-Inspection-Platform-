"""
Hyperspectral methane column-density retrieval.

Input: a calibrated radiance cube (H x W x lambda) from a SWIR push-broom
imager (Headwall co-aligned SWIR, BaySpec OCI-F, or similar). The methane
absorption fingerprint sits in the 2200 - 2400 nm region; sensors that only
cover 900 - 1700 nm cannot retrieve CH4 and will be rejected at validation.

Decisions baked into this module
--------------------------------
- **Retrieval method**: **matched filter** (Thompson et al., 2015; Foote
  et al., 2020). Rationale:
    * Per-pixel cost is a dot product against a precomputed target signature,
      so a 1000 x 600 swath retrieves in seconds on CPU.
    * Background covariance is estimated *from the scene itself*, so it
      naturally handles surface clutter (oil pads have heterogeneous
      reflectance — soil, gravel, vegetation, painted steel).
    * IMAP-DOAS (Frankenberg et al.) is more rigorous but ~50x slower and
      needs a high-quality solar reference; we don't yet have a per-flight
      irradiance measurement.
  Switching to IMAP-DOAS is a one-line dispatch change once we add a
  pyranometer to the payload — see ``RetrievalMethod`` below.
- **Background sample**: the **whole-scene robust covariance** with iterative
  rejection of the brightest 1% (which often contain saturated targets or
  thin clouds). Per-row covariance is faster but bleeds plume signal into
  background when a leg flies along-plume.
- **Output unit**: ``ppm_m`` (path-integrated, identical convention to TDLAS so
  cv-ml can cross-validate). Convert to ``mol_per_m2`` only when requested.

What this module does NOT do
----------------------------
- It does not run atmospheric correction (TOA radiance -> surface
  reflectance). That should happen upstream in ``geo/pipelines/hyperspectral/``
  using ATCOR / FLAASH / 6S. We expect *surface reflectance* or
  *radiance with a documented atmospheric model*.
- It does not run plume detection. cv-ml does that on the retrieved column
  density map.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Literal, Optional

try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

from .contract import CapturePose, MethaneExtraction, WindVector
from . import quality


__version__ = "0.1.0"


# ---- Retrieval config ----------------------------------------------------

RetrievalMethod = Literal["matched_filter", "imap_doas"]

# Methane absorption band relevant for SWIR retrievals
RETRIEVAL_BAND_NM: tuple[float, float] = (2200.0, 2400.0)

# Covariance estimation: trim top X% of pixels (likely targets / clouds)
COVARIANCE_TRIM_TOP_PERCENT: float = 1.0


@dataclass
class HyperspectralExtractionParams:
    """Operator-supplied params for one hyperspectral mission's extraction."""

    method: RetrievalMethod = "matched_filter"
    retrieval_band_nm: tuple[float, float] = RETRIEVAL_BAND_NM
    output_units: Literal["ppm_m", "mol_per_m2"] = "ppm_m"
    covariance_trim_top_percent: float = COVARIANCE_TRIM_TOP_PERCENT
    target_signature_path: Optional[str] = None  # CH4 cross-section LUT


# ---- Public API ----------------------------------------------------------


def extract_swath(
    *,
    cube_path: str | Path,
    wavelength_cal_path: str | Path,
    telemetry_path: str | Path,
    ambient: dict,
    wind: Optional[WindVector],
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    params: Optional[HyperspectralExtractionParams] = None,
) -> Iterator[MethaneExtraction]:
    """
    Retrieve per-pixel CH4 column density for one push-broom swath.

    Output payload is a 2-D float32 ndarray, shape (H, W), in units of
    ``params.output_units``. NaN marks pixels that were masked (saturated,
    bad-band, no-data).

    Algorithm (matched filter)
    --------------------------
    Let r_i be the spectrum at pixel i (shape (n_bands,)), mu be the scene
    mean spectrum, C be the scene covariance, and t be the absorption
    target signature (Beer-Lambert derivative of the CH4 cross-section
    interpolated to the sensor's wavelength grid).

        alpha_i = ( (r_i - mu)^T C^-1 t ) / ( t^T C^-1 t )

    alpha_i has units of "fractional absorption", convert to ppm-m using a
    pre-computed scale factor that depends on solar geometry and surface
    albedo (we use the scene-mean albedo as a first-order constant — flag
    pixels where local albedo deviates > 30% from scene mean).

    Parameters
    ----------
    cube_path : Path
        ENVI .hdr + .dat, NetCDF, or HDF5 cube. Surface reflectance preferred;
        at-sensor radiance accepted with an atmospheric-model entry in
        ``calibration["atmospheric_model"]``.
    wavelength_cal_path : Path
        Per-band centre wavelengths + FWHM. Required for target-signature
        resampling.
    telemetry_path : Path
        Drone telemetry; same schema as ogi.py.
    params : HyperspectralExtractionParams | None
        Override defaults.

    Yields
    ------
    MethaneExtraction
        Typically one per swath. For tiled swaths (very wide collects), yield
        per tile.
    """
    params = params or HyperspectralExtractionParams()
    cube_path = Path(cube_path)
    wavelength_cal_path = Path(wavelength_cal_path)
    telemetry_path = Path(telemetry_path)
    raw_sha256 = {
        str(cube_path): _sha256(cube_path),
        str(wavelength_cal_path): _sha256(wavelength_cal_path),
        str(telemetry_path): _sha256(telemetry_path),
    }

    # 1. Open cube + wavelength cal
    cube, wavelengths = _open_cube(cube_path, wavelength_cal_path)

    # 2. Subset to retrieval band
    band_mask = _band_mask(wavelengths, params.retrieval_band_nm)
    cube_band = _subset(cube, band_mask)
    wl_band = wavelengths[band_mask]

    # 3. Build target signature on the sensor grid
    target = _build_target_signature(wl_band, lut_path=params.target_signature_path)

    # 4. Mask bad / saturated pixels
    valid_mask = _valid_pixel_mask(cube_band)

    # 5. Estimate scene mean and covariance with top-percentile trim
    mu, C = _scene_mean_and_cov(
        cube_band, valid_mask, trim_top_percent=params.covariance_trim_top_percent
    )

    # 6. Dispatch retrieval
    if params.method == "matched_filter":
        alpha = _matched_filter(cube_band, mu, C, target)
    elif params.method == "imap_doas":
        alpha = _imap_doas(cube_band, wl_band, target, ambient)
    else:
        raise ValueError(f"Unknown retrieval method: {params.method}")

    # 7. Convert alpha to column density in requested units
    column = _alpha_to_column_density(
        alpha, ambient=ambient, units=params.output_units
    )
    # NaN out masked pixels
    column = _apply_invalid_mask(column, valid_mask)

    # 8. Centre-of-swath pose
    capture_t = _swath_centre_time(cube_path)
    pose = _swath_centre_pose(telemetry_path, capture_t)

    # 9. Quality flags
    flags = quality.collect_frame_flags(
        pose=pose,
        wind=wind,
        ambient=ambient,
        nuc_age_seconds_at_capture=None,  # N/A
        raw_frame=cube_band,
    )
    if _wavelength_cal_is_stale(calibration):
        flags.append("wavelength_cal_stale")
    flags = sorted(set(flags))

    yield MethaneExtraction(
        sensor_type="hyperspectral",
        data=column,
        units=params.output_units,
        capture_timestamp_utc=capture_t,
        capture_pose=pose,
        wind=wind,
        ambient=ambient,
        calibration=calibration,
        quality_flags=flags,
        provenance={
            "raw_paths": [str(cube_path), str(wavelength_cal_path), str(telemetry_path)],
            "raw_sha256": raw_sha256,
            "extractor_version": __version__,
            "extractor_params": {
                "method": params.method,
                "retrieval_band_nm": list(params.retrieval_band_nm),
                "output_units": params.output_units,
                "covariance_trim_top_percent": params.covariance_trim_top_percent,
                "target_signature_path": params.target_signature_path,
            },
            "model_version": None,
            "tenant_id": tenant_id,
            "site_id": site_id,
            "mission_id": mission_id,
        },
    )


# ---- Internal helpers (stubs) --------------------------------------------


def _open_cube(cube_path: Path, wl_cal_path: Path) -> tuple[Any, Any]:
    """
    Dispatch on file extension:
      - .hdr/.dat -> spectral.io.envi.open
      - .nc       -> xarray.open_dataset
      - .h5/.hdf5 -> h5py.File
    Returns (cube[H, W, n_bands] as float32, wavelengths[n_bands]).
    """
    # TODO: implement
    raise NotImplementedError


def _band_mask(wavelengths: Any, band_nm: tuple[float, float]) -> Any:
    """Boolean mask of bands within the retrieval window."""
    # TODO: return (wavelengths >= band_nm[0]) & (wavelengths <= band_nm[1])
    raise NotImplementedError


def _subset(cube: Any, mask: Any) -> Any:
    """Return cube[:, :, mask]."""
    # TODO: implement
    raise NotImplementedError


def _build_target_signature(wl_band: Any, *, lut_path: Optional[str]) -> Any:
    """
    Interpolate the CH4 absorption cross-section LUT onto the sensor's
    band centres in `wl_band`. Convolve with sensor FWHM if available.
    Returns a 1-D vector of length len(wl_band).
    """
    # TODO: implement; load HITRAN-derived LUT, interpolate, convolve.
    raise NotImplementedError


def _valid_pixel_mask(cube_band: Any) -> Any:
    """Boolean (H, W) mask: True = use this pixel."""
    # TODO: combine saturation, no-data, finite checks.
    raise NotImplementedError


def _scene_mean_and_cov(
    cube_band: Any, valid_mask: Any, *, trim_top_percent: float
) -> tuple[Any, Any]:
    """
    Estimate scene mean spectrum mu (n_bands,) and covariance C (n_bands, n_bands)
    using only valid pixels, with iterative rejection of the top-`trim` percent
    of pixels by Mahalanobis distance (robust covariance).
    """
    # TODO: implement
    raise NotImplementedError


def _matched_filter(cube_band: Any, mu: Any, C: Any, target: Any) -> Any:
    """
    Per-pixel matched filter retrieval. Returns alpha (H, W) float32.

        alpha = (r - mu)^T C^-1 t / (t^T C^-1 t)

    Use the Cholesky solve, not an explicit inverse — C is ill-conditioned at
    band-count > ~30.
    """
    # TODO: implement
    raise NotImplementedError


def _imap_doas(cube_band: Any, wl_band: Any, target: Any, ambient: dict) -> Any:
    """
    IMAP-DOAS retrieval. Not implemented in v1; raises until pyranometer is on
    the payload.
    """
    raise NotImplementedError("IMAP-DOAS requires per-flight irradiance reference")


def _alpha_to_column_density(alpha: Any, *, ambient: dict, units: str) -> Any:
    """
    Convert matched-filter alpha (fractional absorption) to a column density
    in ppm-m (or mol/m^2). Uses scene-mean illumination assumptions; flag in
    quality if local albedo deviates strongly.
    """
    # TODO: implement; needs surface albedo, solar zenith, sensor altitude.
    raise NotImplementedError


def _apply_invalid_mask(column: Any, valid_mask: Any) -> Any:
    """Set ~valid_mask pixels to NaN."""
    # TODO: implement
    raise NotImplementedError


def _swath_centre_time(cube_path: Path) -> datetime:
    """Read the cube's per-line timestamps and return the centre line time."""
    # TODO: implement (vendor-specific metadata).
    raise NotImplementedError


def _swath_centre_pose(telemetry_path: Path, t_utc: datetime) -> CapturePose:
    """Look up drone pose at the swath centre time. Shares interpolator with ogi.py."""
    # TODO: factor out the pose interpolator to a shared helper when adding the
    #       second consumer (this one). Cross-module duplication to avoid for
    #       v1, but call out in README.
    raise NotImplementedError


def _wavelength_cal_is_stale(calibration: dict) -> bool:
    """Return True if wavelength_rmse_nm > 1.0 or cal_date older than 30 days."""
    # TODO: implement
    return False


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "RetrievalMethod",
    "HyperspectralExtractionParams",
    "extract_swath",
]
