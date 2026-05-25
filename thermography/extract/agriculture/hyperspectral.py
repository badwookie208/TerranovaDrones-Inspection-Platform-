"""
Hyperspectral agriculture extraction.

Inputs
------
A calibrated radiance or reflectance cube ``(H, W, B)`` from a VIS-NIR
narrowband imager (Headwall Nano-Hyperspec, BaySpec OCI series, or
equivalent) plus a per-band wavelength axis. For ag work the cube typically
spans ~400-1000 nm VIS-NIR with B in [100, 400] bands.

This is structurally similar to ``thermography/extract/methane/hyperspectral.py``
but the retrieval target is different: we are computing **surface reflectance
per band**, not a methane column density. There is no matched-filter
projection onto an absorption fingerprint — the per-band reflectance IS the
output, with the agronomic interpretation (chlorophyll content, water
content, disease marker bands) running downstream in cv-ml.

Decisions baked into this module
--------------------------------
- **Panel-reference reflectance retrieval**. Same convention as the
  multispectral extractor but in the full spectral domain. For each band
  ``b``::

      reflectance(b)[y, x] = radiance(b)[y, x] / panel_radiance(b) * panel_reflectance(b)

  When the panel capture is missing OR the cube is delivered already in
  reflectance, the function passes through unchanged and either raises
  ``panel_reflectance_missing`` (blocking) or skips the step (when
  ``params.cube_is_already_reflectance`` is True).

- **Per-tile yield**. Hyperspectral cubes are large (a 600 x 5000 swath at
  270 bands is ~3 GB float32) so we yield per-tile (default
  ``HYPERSPECTRAL_TILE_SPATIAL_PX`` = 512 — smaller than multispectral's
  1024 because the depth dimension blows up tile memory). Spectral depth
  is preserved per tile.

- **Wavelength axis carried explicitly**. Stored as ``data["wavelengths_nm"]``
  (shape ``(B,)`` float32). cv-ml uses this to band-pass-mask its
  classifier features at inference time.

- **Optional broadband index synthesis**. Hyperspectral cubes can have
  broadband multispectral channels synthesised by integrating across the
  band axis at canonical centres (e.g. NIR = mean over 800-880 nm). When
  ``params.synthesise_broadband_indices`` is True the extractor produces
  the same VI suite (NDVI / NDRE / GNDVI / SAVI / MCARI) by integration +
  ``vi.compute_standard_vis``. Skipped by default because the agronomic
  interpretation pipeline downstream usually wants the full cube anyway.

What this module does NOT do
----------------------------
- It does not run atmospheric correction (TOA radiance -> surface
  reflectance beyond the panel-reference step). For high-altitude or
  high-aerosol collects this is insufficient and an ATCOR / FLAASH / 6S
  step upstream is required; we accept either output and record the
  ``atmospheric_model`` key in ``calibration`` for audit.
- It does not run vegetation classification, disease classification, or
  any other downstream interpretation. cv-ml owns those.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator, Literal, Optional

try:  # pragma: no cover
    import numpy as np
except Exception:  # pragma: no cover
    np = None  # type: ignore[assignment]

from .contract import (
    AgAmbient,
    AgCapturePose,
    AgFieldContext,
    AgricultureExtraction,
)
from . import quality
from . import vi as vi_module


__version__ = "0.1.0"

logger = logging.getLogger(__name__)


# ---- Tuning knobs ---------------------------------------------------------

HYPERSPECTRAL_TILE_SPATIAL_PX: int = 512
HYPERSPECTRAL_TILE_OVERLAP_PX: int = 32

# Canonical broadband centres for optional VI synthesis. Each tuple is
# (low_nm, high_nm) and the synthesised band is the mean reflectance over
# the inclusive band range. Picked to match the MicaSense RedEdge-MX
# band centres / FWHM as closely as possible so synthesised VIs are
# comparable to a multispectral baseline.
BROADBAND_SYNTHESIS_CENTRES_NM: dict[str, tuple[float, float]] = {
    "blue":     (465.0, 485.0),
    "green":    (550.0, 570.0),
    "red":      (660.0, 680.0),
    "red_edge": (715.0, 735.0),
    "nir":      (820.0, 860.0),
}


# ---- Public params --------------------------------------------------------


@dataclass
class HyperspectralExtractionParams:
    """Operator-supplied params for one hyperspectral mission's extraction."""

    tile_spatial_px: int = HYPERSPECTRAL_TILE_SPATIAL_PX
    tile_overlap_px: int = HYPERSPECTRAL_TILE_OVERLAP_PX
    output_units: Literal["reflectance", "radiance"] = "reflectance"
    cube_is_already_reflectance: bool = False
    synthesise_broadband_indices: bool = False
    savi_L: float = 0.5


# ---- Public API -----------------------------------------------------------


def extract_hyperspectral_cube(
    *,
    cube_path: str | Path,
    wavelength_cal_path: str | Path,
    panel_reflectance_cube_path: Optional[str | Path],
    ambient: AgAmbient,
    field_context: AgFieldContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    data_classification: Optional[str] = None,
    params: Optional[HyperspectralExtractionParams] = None,
) -> Iterator[AgricultureExtraction]:
    """Yield per-tile hyperspectral extractions over a VIS-NIR cube.

    Parameters
    ----------
    cube_path : Path
        ENVI .hdr + .dat, NetCDF, or HDF5 cube. Float32 (H, W, B).
    wavelength_cal_path : Path
        Per-band centre wavelengths (+ optionally FWHM). Required.
    panel_reflectance_cube_path : Path | None
        Path to a calibration-panel cube captured before / after the
        survey. None raises ``panel_reflectance_missing`` (blocking).
    ambient : AgAmbient
        Environmental record.
    field_context : AgFieldContext
        Agronomic context.
    calibration : dict
        See contract docstring. Hyperspectral requires the wavelength-cal
        keys + the panel-cube path.
    tenant_id, site_id, mission_id : str
        Working-agreement #2 isolation IDs.
    data_classification : str | None
        See multispectral extractor docstring.
    params : HyperspectralExtractionParams | None
        Override defaults.

    Yields
    ------
    AgricultureExtraction
        One per spatial tile. ``data["cube"]`` is (H, W, B) float32 and
        ``data["wavelengths_nm"]`` is the (B,) float32 wavelength axis.

    Notes
    -----
    Algorithm:
      1. Open cube + wavelength cal (vendor-specific; stubbed).
      2. Open panel cube and compute per-band panel reference radiance
         vector p(b). The panel-reflectance vector r_panel(b) is from the
         calibration certificate (Spectralon or equivalent).
      3. For each spatial tile:
           a. Read cube[tile, :, :, :] and panel-divide:
                reflectance[y, x, b] = cube[y, x, b] * r_panel(b) / p(b)
           b. Mask saturated / invalid pixels to NaN.
           c. If synthesise_broadband_indices: integrate to broadband,
              compute VIs via vi.compute_standard_vis, attach to data.
           d. Compose AgricultureExtraction with ``data`` containing the
              cube + wavelengths + optional broadband indices.
           e. Yield.
    """
    params = params or HyperspectralExtractionParams()
    cube_path = Path(cube_path)
    wavelength_cal_path = Path(wavelength_cal_path)
    panel_path = (
        Path(panel_reflectance_cube_path)
        if panel_reflectance_cube_path is not None
        else None
    )

    raw_sha256: dict[str, str] = {
        str(cube_path): _sha256(cube_path),
        str(wavelength_cal_path): _sha256(wavelength_cal_path),
    }
    if panel_path is not None:
        raw_sha256[str(panel_path)] = _sha256(panel_path)

    dc_default_applied = data_classification is None
    effective_dc = data_classification or "farmer_confidential"

    # 1. Open cube + wavelength cal — vendor SDK binding required.
    cube, wavelengths = _open_cube(cube_path, wavelength_cal_path)

    # 2. Panel reference.
    panel_reference: Optional["np.ndarray"] = None
    if panel_path is not None and not params.cube_is_already_reflectance:
        try:
            panel_reference = _compute_panel_reference_cube(
                panel_path,
                wavelengths=wavelengths,
                certificate_reflectance=calibration.get(
                    "panel_certificate_reflectance"
                ),
            )
        except NotImplementedError:
            logger.warning(
                "Panel-reference SDK binding not wired; panel_path=%s. "
                "Yielding tiles with raw radiance — downstream MUST treat "
                "as uncalibrated.", panel_path,
            )

    # 3. Tile iteration.
    # TODO: implement
    #   capture_t = _cube_capture_midpoint(cube_path)
    #   pose = _pose_for_cube_centre(...)
    #   gsd = _cube_gsd(cube_path)
    #   crs, geotransform = _cube_geotransform(cube_path)
    #   for tile_idx, tile_box in enumerate(_iter_cube_tiles(
    #       cube, params.tile_spatial_px, params.tile_overlap_px
    #   )):
    #       tile_cube = _read_cube_tile(cube, tile_box)
    #       if panel_reference is not None:
    #           tile_cube = _apply_panel_reference_cube(tile_cube, panel_reference)
    #       tile_cube = _mask_saturated_to_nan(tile_cube)
    #
    #       data = {"cube": tile_cube, "wavelengths_nm": wavelengths}
    #       units = {"cube": params.output_units, "wavelengths_nm": "nm"}
    #
    #       if params.synthesise_broadband_indices:
    #           broadband = _synthesise_broadband(tile_cube, wavelengths)
    #           vis = vi_module.compute_standard_vis(
    #               broadband, savi_L=params.savi_L,
    #           )
    #           # Attach the synthesised broadband channels too so cv-ml can
    #           # cross-check the synthesised VI against the broadband band.
    #           for k, arr in broadband.items():
    #               data[k] = arr
    #               units[k] = "reflectance"
    #           for k, arr in vis.items():
    #               data[k] = arr
    #               units[k] = "unitless"
    #
    #       flags = quality.collect_frame_flags(
    #           pose=pose,
    #           ambient=ambient,
    #           field_context=field_context,
    #           calibration=calibration,
    #           provenance={"data_classification": effective_dc},
    #           modality="hyperspectral",
    #           gsd_m_per_px=gsd,
    #           panel_image_path=str(panel_path) if panel_path else None,
    #           panel_capture_timestamp_utc=calibration.get(
    #               "panel_capture_timestamp_utc"
    #           ),
    #           survey_midpoint_utc=capture_t,
    #           data_classification_default_applied=dc_default_applied,
    #       )
    #
    #       yield AgricultureExtraction(
    #           modality="hyperspectral",
    #           data=data,
    #           units=units,
    #           capture_timestamp_utc=capture_t,
    #           capture_pose=pose,
    #           gsd_m_per_px=gsd,
    #           ambient=ambient,
    #           field_context=field_context,
    #           calibration=calibration,
    #           crs=crs,
    #           geotransform=geotransform,
    #           tile_bounds=_tile_bounds(tile_box, geotransform),
    #           quality_flags=flags,
    #           provenance={
    #               "raw_paths": [str(cube_path), str(wavelength_cal_path)]
    #                             + ([str(panel_path)] if panel_path else []),
    #               "raw_sha256": raw_sha256,
    #               "extractor_version": __version__,
    #               "extractor_params": {
    #                   "tile_spatial_px": params.tile_spatial_px,
    #                   "tile_overlap_px": params.tile_overlap_px,
    #                   "output_units": params.output_units,
    #                   "cube_is_already_reflectance":
    #                       params.cube_is_already_reflectance,
    #                   "synthesise_broadband_indices":
    #                       params.synthesise_broadband_indices,
    #                   "savi_L": params.savi_L,
    #               },
    #               "model_version": None,
    #               "tenant_id": tenant_id,
    #               "site_id": site_id,
    #               "mission_id": mission_id,
    #               "data_classification": effective_dc,
    #           },
    #       )

    raise NotImplementedError(
        "Hyperspectral cube read requires vendor SDK binding "
        "(spectral.io.envi / xarray / h5py). See methane.hyperspectral for "
        "the parallel cube-read pattern."
    )
    yield  # pragma: no cover — keep this a generator for static analysis


# ---- Internal helpers (stubs) --------------------------------------------


def _open_cube(cube_path: Path, wl_cal_path: Path):
    """Dispatch on file extension and return (cube, wavelengths_nm)."""
    # TODO: implement
    #   .hdr/.dat -> spectral.io.envi.open
    #   .nc       -> xarray.open_dataset
    #   .h5/.hdf5 -> h5py.File
    raise NotImplementedError(
        "Hyperspectral cube SDK binding required (spectral / xarray / h5py)."
    )


def _compute_panel_reference_cube(
    panel_cube_path: Path,
    *,
    wavelengths,
    certificate_reflectance,
):
    """Return per-band panel reference radiance vector.

    Algorithm:
      1. Open the panel cube.
      2. Identify the panel ROI (bright-pixel mode or operator-defined mask).
      3. Take the median across the ROI per band -> ``p(b)``.
      4. Resample ``certificate_reflectance`` to the sensor wavelength grid.
      5. Return the radiance reference + certificate vector so the
         per-tile divide can be done with one multiply per band.

    Returns
    -------
    np.ndarray
        Shape (B,) float32, ratio ``certificate_reflectance / panel_radiance``.
        Per-pixel reflectance is ``tile_cube * this`` (broadcast over B).
    """
    raise NotImplementedError(
        "Panel-reference cube retrieval requires cube SDK binding. "
        "See README for the algorithm outline."
    )


def _synthesise_broadband(tile_cube, wavelengths) -> dict:
    """Integrate the cube over canonical broadband centres.

    Returns
    -------
    dict[str, np.ndarray]
        Per-band synthesised reflectance arrays (mean over the wavelength
        window in BROADBAND_SYNTHESIS_CENTRES_NM).
    """
    # TODO: implement
    #   import numpy as np
    #   out = {}
    #   for name, (lo, hi) in BROADBAND_SYNTHESIS_CENTRES_NM.items():
    #       mask = (wavelengths >= lo) & (wavelengths <= hi)
    #       if not mask.any(): continue
    #       out[name] = tile_cube[:, :, mask].mean(axis=2).astype(np.float32)
    #   return out
    raise NotImplementedError


def _sha256(path: Path) -> str:
    """Stream-hash a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "HyperspectralExtractionParams",
    "extract_hyperspectral_cube",
    "HYPERSPECTRAL_TILE_SPATIAL_PX",
    "HYPERSPECTRAL_TILE_OVERLAP_PX",
    "BROADBAND_SYNTHESIS_CENTRES_NM",
]
