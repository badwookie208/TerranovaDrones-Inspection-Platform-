"""
Validated radiometric orthomosaic solar PV thermal extraction.

This is the production path for ~90% of operator runs: the field crew flies
the site, Terra / Pix4D stitches the per-frame R-JPEGs into a radiometric
GeoTIFF (single-band float32, °C), and ``tnv.validate.validate_ortho`` gates
the output before any quantitative inspection runs against it.

Decisions baked into this module
--------------------------------
- **Reuse tnv.validate.validate_ortho**: this module never re-implements the
  validation checks (single-band, float32, GSD, plausibility) — it calls
  ``validate_ortho()`` and refuses to yield if ``passed == False``, raising
  ``OrthoValidationError`` with the issues list. Solar is the one domain
  where importing from ``tnv/`` is the right call.

- **Tile size 1024 x 1024 with 64 px overlap**: large enough that a typical
  panel (1.7 x 1.0 m at 3 cm/px ≈ 57 x 33 px) is fully resolved many times
  over inside a tile, small enough that downstream cv-ml models can batch
  several tiles into one GPU forward pass. The 64-px overlap is chosen so
  module-edge detections at a tile seam are not cut: a fully-clipped
  detection would lose its panel-grid context and the IEC classifier would
  miss its reference. Tiles at the right / bottom edge of the ortho may be
  smaller; we do not pad.

- **Per-tile geotransform + tile_bounds**: cv-ml needs pixel->world without
  re-opening the GeoTIFF (the source raster may be 50 GB). Both forms are
  emitted because tile_bounds is sufficient for the polygon-stitch step in
  the geospatial pipeline while geotransform lets cv-ml's detector head
  reuse its standard rasterio-style affine math.

- **CRS preserved as-is**: whatever Terra / Pix4D wrote (typically UTM zone
  for the site or EPSG:4326 for global mosaics). The downstream geospatial
  agent normalises to the project CRS; we do not re-project here.

- **GSD per tile**: pulled from the rasterio transform of the source ortho
  (not per-tile-recomputed); the GSD is the same across the whole ortho
  because the source is a single resampled raster. The GSD compliance check
  is delegated to ``tnv.validate`` upstream and re-flagged here via
  ``radiometric_validation_failed`` if it fails.

What this module does NOT do
----------------------------
- It does not re-project. CRS normalisation is the geospatial agent's job.
- It does not run detection. cv-ml owns that.
- It does not classify severity. ΔT thresholds are ``tnv/classify.py``.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

# Lazy heavy imports — see contract.py rationale.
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

# Note: ``tnv.validate.validate_ortho`` is imported lazily inside
# ``extract_tiles`` rather than at module top. The validator pulls in
# numpy + rasterio, which we already gate above; keeping the import lazy
# means this package stays importable from a thin scheduler worker even
# when those heavy deps are not installed.

from .contract import (
    SolarAmbient,
    SolarCalibration,
    SolarThermalExtraction,
    IEC_TS_62446_3_MAX_GSD_M_PER_PX,
)
from . import quality


__version__ = "0.1.0"


# ---------------------------------------------------------------------------
# Tunable defaults
# ---------------------------------------------------------------------------

DEFAULT_TILE_SIZE: int = 1024
"""Pixel size of the square tile yielded to cv-ml. 1024 keeps a typical
PV module fully resolved and a GPU batch of tiles inside ~8 GB VRAM at
fp16."""

DEFAULT_TILE_OVERLAP: int = 64
"""Pixel overlap between adjacent tiles. Sized to preserve module-edge
context for detections that would otherwise straddle a seam."""


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class OrthoValidationError(RuntimeError):
    """Raised when ``tnv.validate.validate_ortho`` fails on the input.

    The validation issues are exposed on ``.issues`` so callers (batch
    pipeline, review UI) can render them without re-running the validator.
    """

    def __init__(self, ortho_path: Path, issues: list[str]):
        self.ortho_path = ortho_path
        self.issues = issues
        joined = "\n  - ".join(issues) if issues else "(no detail)"
        super().__init__(
            f"Radiometric ortho failed validation: {ortho_path}\n  - {joined}"
        )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


@dataclass
class OrthoExtractionParams:
    """Operator-supplied parameters for ortho tiling.

    Attributes
    ----------
    tile_size : int
        Square tile side length in pixels. Default 1024.
    tile_overlap : int
        Overlap between adjacent tiles in pixels. Default 64.
    output_dtype : str
        Numpy dtype of the per-tile array yielded to cv-ml. Default
        ``"float32"`` — the source ortho is already float32 °C.
    skip_empty_tiles : bool
        If True, tiles that are entirely no-data / masked are not yielded.
        Default True — they carry no IEC signal and just waste cv-ml batches.
    """

    tile_size: int = DEFAULT_TILE_SIZE
    tile_overlap: int = DEFAULT_TILE_OVERLAP
    output_dtype: str = "float32"
    skip_empty_tiles: bool = True


def extract_tiles(
    *,
    ortho_path: str | Path,
    ambient: SolarAmbient,
    calibration: SolarCalibration,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    params: Optional[OrthoExtractionParams] = None,
) -> Iterator[SolarThermalExtraction]:
    """Generator over ortho tiles, each as a ``SolarThermalExtraction``.

    For one ortho the pipeline is:

      1. Call ``tnv.validate.validate_ortho(ortho_path)``. If
         ``result.passed == False``, raise ``OrthoValidationError``. (We
         deliberately raise rather than yielding tiles tagged
         ``radiometric_validation_failed`` — a failed validation means
         downstream tiles would be meaningless.)
      2. Open the ortho with rasterio, capture CRS / transform / shape.
      3. Compute the tile grid: stride = ``tile_size - tile_overlap``, row
         and column starts in ``[0, height)`` / ``[0, width)``.
      4. For each tile:
            a. Read ``Window`` and convert to float32 °C array.
            b. If ``skip_empty_tiles`` and all-no-data, skip.
            c. Compute the tile geotransform from the source transform +
               window offset.
            d. Compute tile bounds from the transform + tile shape.
            e. Run ``quality.collect_environment_flags(...)`` with the
               mission-level ambient + calibration. (Tile-level NUC and
               RTK are not meaningful for orthos — Terra has already
               applied per-frame NUC and the ortho's geolocation is the
               averaged RTK fix.)
            f. Yield a ``SolarThermalExtraction``.

    Parameters
    ----------
    ortho_path : Path
        Path to the radiometric ortho GeoTIFF (Terra ``result.tif`` /
        Pix4D thermal reflectance map).
    ambient : SolarAmbient
        Mission-level environment record.
    calibration : SolarCalibration
        Mission-level calibration record. ``nuc_last_done_utc`` is typically
        ``None`` for the ortho path (per-frame NUC is baked in upstream).
    tenant_id, site_id, mission_id : str
        Tenant-isolation working-agreement #2.
    params : OrthoExtractionParams | None
        Override defaults; see dataclass.

    Yields
    ------
    SolarThermalExtraction
        One per tile, in row-major order.

    Raises
    ------
    OrthoValidationError
        If ``tnv.validate.validate_ortho`` fails. Carries ``.issues``.
    RuntimeError
        If rasterio is not installed in the runtime environment.
    """
    if rasterio is None:  # pragma: no cover - environment guard
        raise RuntimeError(
            "rasterio is required for ortho extraction; "
            "install it and re-run, or use the rjpeg path."
        )

    params = params or OrthoExtractionParams()
    ortho_path = Path(ortho_path)

    # --- (1) Gate via tnv.validate. The validator carries the canonical
    # IEC TS 62446-3 GSD check; we do not reimplement. Lazy import so this
    # module stays importable without numpy/rasterio installed.
    from tnv.validate import validate_ortho
    validation = validate_ortho(ortho_path)
    if not validation.passed:
        raise OrthoValidationError(ortho_path, list(validation.issues))

    raw_sha = {str(ortho_path): _sha256(ortho_path)}

    with rasterio.open(ortho_path) as src:
        H, W = src.height, src.width
        src_transform = src.transform
        src_crs = str(src.crs) if src.crs else None
        gsd_m_per_px = max(abs(src_transform.a), abs(src_transform.e))

        # Mission capture timestamp. Orthos do not carry per-pixel time;
        # use the file mtime as a worst-case proxy. The mission planner
        # should override via the calling pipeline once it has the real
        # mission start UTC.
        capture_utc = datetime.fromtimestamp(
            ortho_path.stat().st_mtime, tz=timezone.utc
        )

        # --- (3) Tile grid
        stride = params.tile_size - params.tile_overlap
        if stride <= 0:
            raise ValueError(
                f"tile_overlap ({params.tile_overlap}) must be smaller "
                f"than tile_size ({params.tile_size})."
            )

        row_starts = list(range(0, H, stride))
        col_starts = list(range(0, W, stride))

        # --- (4) Per-tile yield
        for row_off in row_starts:
            tile_h = min(params.tile_size, H - row_off)
            if tile_h <= 0:
                continue
            for col_off in col_starts:
                tile_w = min(params.tile_size, W - col_off)
                if tile_w <= 0:
                    continue

                # (4a) Read window
                # TODO: implement
                #   window = Window(col_off, row_off, tile_w, tile_h)
                #   arr = src.read(1, window=window, masked=True)
                #   if hasattr(arr, "filled"):
                #       data_c = arr.filled(np.nan).astype(params.output_dtype, copy=False)
                #   else:
                #       data_c = arr.astype(params.output_dtype, copy=False)
                #
                # (4b) Skip empty tile
                #   if params.skip_empty_tiles and not np.isfinite(data_c).any():
                #       continue
                #
                # (4c) Tile geotransform — offset the source transform by the
                # window's pixel coords.
                #   tile_transform = src_transform * rasterio.Affine.translation(col_off, row_off)
                #   geotransform = (
                #       tile_transform.a, tile_transform.b, tile_transform.c,
                #       tile_transform.d, tile_transform.e, tile_transform.f,
                #   )
                #
                # (4d) Tile bounds — apply the tile transform to the four
                # corners of the (tile_w, tile_h) tile.
                #   minx = tile_transform.c
                #   maxy = tile_transform.f
                #   maxx = minx + tile_w * tile_transform.a
                #   miny = maxy + tile_h * tile_transform.e
                #   tile_bounds = (
                #       min(minx, maxx), min(miny, maxy),
                #       max(minx, maxx), max(miny, maxy),
                #   )
                #
                # (4e) Quality flags — environment only at tile level.
                #   flags = quality.collect_environment_flags(
                #       ambient=ambient,
                #       calibration=calibration,
                #       gsd_m_per_px=gsd_m_per_px,
                #   )
                #   # If upstream validation issued warnings (gsd marginal,
                #   # value-range odd) they have been logged on the
                #   # ValidationResult — propagate the most actionable as
                #   # flags here as the contract evolves.
                #
                # (4f) Yield
                #   yield SolarThermalExtraction(
                #       source_type="validated_ortho",
                #       data=data_c,
                #       crs=src_crs,
                #       geotransform=geotransform,
                #       tile_bounds=tile_bounds,
                #       gsd_m_per_px=gsd_m_per_px,
                #       capture_timestamp_utc=capture_utc,
                #       capture_pose=None,
                #       ambient=ambient,
                #       calibration=calibration,
                #       quality_flags=flags,
                #       provenance={
                #           "raw_paths": [str(ortho_path)],
                #           "raw_sha256": raw_sha,
                #           "extractor_version": __version__,
                #           "extractor_params": {
                #               "tile_size": params.tile_size,
                #               "tile_overlap": params.tile_overlap,
                #               "output_dtype": params.output_dtype,
                #               "tile_row_off": row_off,
                #               "tile_col_off": col_off,
                #               "source_crs": src_crs,
                #               "source_shape": (H, W),
                #               "source_gsd_m_per_px": gsd_m_per_px,
                #           },
                #           "model_version": None,
                #           "tenant_id": tenant_id,
                #           "site_id": site_id,
                #           "mission_id": mission_id,
                #       },
                #   )
                raise NotImplementedError(
                    "Ortho tile read body pending — see algorithm outline "
                    "in thermography/extract/solar/ortho.py:extract_tiles. "
                    "Validation gate already passed via tnv.validate."
                )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    """Stream-hash a file. Orthos can be tens of GB — keep this streaming."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Future work
# ---------------------------------------------------------------------------
# TODO: FLIR R-JPEG support (Vue Pro, Boson, T-series) lives in a future
# `thermography/extract/solar/flir_rjpeg.py`. The contract type is the same;
# the inversion library is `flirpy` rather than the DJI Thermal SDK.

__all__ = [
    "OrthoExtractionParams",
    "OrthoValidationError",
    "extract_tiles",
    "DEFAULT_TILE_SIZE",
    "DEFAULT_TILE_OVERLAP",
]
