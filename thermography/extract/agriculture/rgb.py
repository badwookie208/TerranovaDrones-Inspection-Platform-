"""
RGB agriculture extraction.

Inputs
------
A stitched high-resolution true-colour ortho from a DJI P1, Zenmuse, or
Sony A7-class on heavy-lift platform. Per-frame RGB extraction is NOT
exposed at v1 — the operational pattern is one stitched ortho per field.

Decisions baked into this module
--------------------------------
- **No spectral index computation.** RGB is for plant-count, weed-mapping,
  and stand-establishment downstream — all visual / texture / shape
  classification, not index-based agronomy. No VRI / TGI / VARI is emitted
  by this extractor (the well-known RGB-based "vegetation indices" are
  poor proxies that we explicitly do not encourage operators to rely on).

- **Tile size 1024 x 1024 with 64 px overlap.** Same as multispectral and
  solar. RGB ortho GSD is typically 0.5-2 cm/px; at 1 cm/px a 1024-tile
  covers ~10 m of crop which is enough for several rows of context for a
  weed-mapping model.

- **Units carried explicitly.** Most stitching tools write uint8 sRGB; if
  the operator turned on DJI's "linear" output (rare; eats colour fidelity)
  the calibration record will carry that and the extractor emits
  ``"linear"``. cv-ml branches on the unit string for any colour-space
  aware preprocessing.

- **No NUC / panel-reference gate.** RGB ortho radiometry is not
  panel-referenced; the relevant quality gates are GSD, wind, motion blur,
  saturation, and growth-stage / crop-type context.

What this module does NOT do
----------------------------
- Per-frame RGB extraction (not exposed at v1).
- Photogrammetry / stitching (separate pipeline owns).
- Per-plant detection or counting (cv-ml owns).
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

try:  # pragma: no cover
    import rasterio
    from rasterio.windows import Window
except Exception:  # pragma: no cover
    rasterio = None  # type: ignore[assignment]
    Window = None  # type: ignore[assignment]

from .contract import (
    AgAmbient,
    AgCapturePose,
    AgFieldContext,
    AgricultureExtraction,
)
from . import quality


__version__ = "0.1.0"

logger = logging.getLogger(__name__)


# ---- Tuning knobs ---------------------------------------------------------

DEFAULT_TILE_SIZE: int = 1024
DEFAULT_TILE_OVERLAP: int = 64


# ---- Public params --------------------------------------------------------


@dataclass
class RGBExtractionParams:
    """Operator-supplied params for one RGB mission's extraction."""

    tile_size_px: int = DEFAULT_TILE_SIZE
    tile_overlap_px: int = DEFAULT_TILE_OVERLAP
    # When True, the ortho is read as float32 in [0, 1] (linear); otherwise
    # uint8 sRGB. Set from the calibration record / stitching tool config.
    output_units: Literal["uint8", "linear"] = "uint8"


# ---- Public API -----------------------------------------------------------


def extract_rgb_ortho(
    *,
    ortho_path: str | Path,
    ambient: AgAmbient,
    field_context: AgFieldContext,
    calibration: dict,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    data_classification: Optional[str] = None,
    params: Optional[RGBExtractionParams] = None,
) -> Iterator[AgricultureExtraction]:
    """Yield per-tile RGB extractions over a stitched ortho.

    Parameters
    ----------
    ortho_path : Path
        Three-band stitched RGB ortho GeoTIFF (band order R, G, B by
        convention; the extractor reads by band index and re-keys).
    ambient : AgAmbient
        Environmental record (used for the wind + RH quality gates).
    field_context : AgFieldContext
        Agronomic context.
    calibration : dict
        See contract docstring. RGB requires only ``focal_length_mm``
        on top of the common keys.
    tenant_id, site_id, mission_id : str
        Working-agreement #2 isolation IDs.
    data_classification : str | None
        See multispectral extractor docstring.
    params : RGBExtractionParams | None
        Override defaults.

    Yields
    ------
    AgricultureExtraction
        One per tile.
    """
    params = params or RGBExtractionParams()
    ortho_path = Path(ortho_path)
    raw_sha256: dict[str, str] = {str(ortho_path): _sha256(ortho_path)}

    dc_default_applied = data_classification is None
    effective_dc = data_classification or "farmer_confidential"

    if rasterio is None:
        raise NotImplementedError(
            "rasterio binding required for RGB ortho read — install rasterio."
        )

    # Algorithm outline (mirror multispectral.extract_multispectral_ortho):
    # 1. Open ortho with rasterio; pull CRS, geotransform, GSD.
    # 2. Iterate tiles with overlap.
    # 3. For each tile:
    #      a. Read three bands into (H, W) uint8 or float32.
    #      b. Build data dict {"red": ..., "green": ..., "blue": ...}.
    #      c. Build units dict mirroring data with params.output_units.
    #      d. Compute tile bounds + best-effort pose at tile centre.
    #      e. Run quality.collect_frame_flags.
    #      f. Yield AgricultureExtraction.

    # TODO: implement
    #   with rasterio.open(ortho_path) as src:
    #       crs = src.crs.to_string() if src.crs else None
    #       transform = src.transform
    #       gsd = float(abs(transform.a))
    #       survey_midpoint = _ortho_capture_midpoint(src)
    #       for win in _iter_tile_windows(
    #           src.width, src.height,
    #           params.tile_size_px, params.tile_overlap_px,
    #       ):
    #           red = src.read(1, window=win)
    #           green = src.read(2, window=win)
    #           blue = src.read(3, window=win)
    #           data = {"red": red, "green": green, "blue": blue}
    #           units = {k: params.output_units for k in data}
    #           pose = _pose_at_tile_centre(transform, win, src.crs)
    #           tile_bounds = _window_bounds(transform, win)
    #           flags = quality.collect_frame_flags(
    #               pose=pose,
    #               ambient=ambient,
    #               field_context=field_context,
    #               calibration=calibration,
    #               provenance={"data_classification": effective_dc},
    #               modality="rgb",
    #               gsd_m_per_px=gsd,
    #               raw_frame=red,
    #               data_classification_default_applied=dc_default_applied,
    #           )
    #           yield AgricultureExtraction(
    #               modality="rgb",
    #               data=data,
    #               units=units,
    #               capture_timestamp_utc=survey_midpoint,
    #               capture_pose=pose,
    #               gsd_m_per_px=gsd,
    #               ambient=ambient,
    #               field_context=field_context,
    #               calibration=calibration,
    #               crs=crs,
    #               geotransform=tuple(transform)[:6],
    #               tile_bounds=tile_bounds,
    #               quality_flags=flags,
    #               provenance={
    #                   "raw_paths": [str(ortho_path)],
    #                   "raw_sha256": raw_sha256,
    #                   "extractor_version": __version__,
    #                   "extractor_params": {
    #                       "tile_size_px": params.tile_size_px,
    #                       "tile_overlap_px": params.tile_overlap_px,
    #                       "output_units": params.output_units,
    #                   },
    #                   "model_version": None,
    #                   "tenant_id": tenant_id,
    #                   "site_id": site_id,
    #                   "mission_id": mission_id,
    #                   "data_classification": effective_dc,
    #               },
    #           )

    raise NotImplementedError(
        "RGB ortho window read binding required (rasterio). See "
        "multispectral.extract_multispectral_ortho for the parallel pattern."
    )
    yield  # pragma: no cover — keep this a generator for static analysis


# ---- Internal helpers ----------------------------------------------------


def _sha256(path: Path) -> str:
    """Stream-hash a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


__all__ = [
    "RGBExtractionParams",
    "extract_rgb_ortho",
    "DEFAULT_TILE_SIZE",
    "DEFAULT_TILE_OVERLAP",
]
