from __future__ import annotations

"""Render resolved findings onto an orthomosaic.

Reads the GeoTIFF via rasterio (preserving the band layout), promotes
to RGBA in memory, lets the chosen asset plugin draw markers + labels
via Pillow, and writes:

* ``<out_dir>/<ortho_stem>-labeled.png`` — annotated PNG for the
  client review packet (lossless, easy to view, no geo-metadata).
* ``<out_dir>/<ortho_stem>-labeled.tif`` — annotated GeoTIFF with the
  original CRS + affine intact so downstream geospatial steps (PR E
  Streamlit map, customer GIS handoff) can keep the spatial info.

Skips any finding without a ``pixel_position`` set — those didn't
resolve through PR B's chain and need manual placement; the PR E
review panel surfaces them in its "needs placement" list. **UNRESOLVED
findings with no pixel_position do NOT appear on the map** — drawing
them at (0, 0) would be misleading and the brief calls out manual
placement for that case.
"""

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tnv.customer_pdf.rendering.asset_plugins import (
    AssetPlugin,
    default_plugin,
)
from tnv.customer_pdf.rendering.palette import SeverityPalette
from tnv.customer_pdf.schema import Finding

logger = logging.getLogger(__name__)


_LABEL_FONT_SIZE = 12


@dataclass(frozen=True)
class RenderResult:
    """Paths the renderer wrote, plus per-source counts (handy for the
    operator-facing summary)."""

    png_path: Path
    geotiff_path: Path
    rendered_count: int
    skipped_unplaced: int


def render_labels_on_ortho(
    ortho_path: Path,
    findings: list[Finding],
    out_dir: Path,
    *,
    plugin: AssetPlugin | None = None,
    palette: SeverityPalette | None = None,
    font: ImageFont.ImageFont | None = None,
) -> RenderResult:
    """Annotate ``ortho_path`` with each finding's marker + label.

    Parameters
    ----------
    ortho_path:
        GeoTIFF orthomosaic (the same one PR B's resolver anchored
        against).
    findings:
        Resolved findings; only those with ``pixel_position`` set are
        drawn. The unplaced ones are counted into
        :attr:`RenderResult.skipped_unplaced` so the operator can act
        on them.
    out_dir:
        Directory to write the PNG + GeoTIFF outputs into. Created if
        it doesn't exist.
    plugin:
        Asset plugin; defaults to the solar plugin from
        :func:`tnv.customer_pdf.rendering.asset_plugins.default_plugin`.
    palette:
        Severity → color mapping; defaults to
        :class:`SeverityPalette`'s built-in palette.
    font:
        Pillow font used for component-ID labels and the source
        badge. Defaults to ``ImageFont.load_default(size=12)``.
    """
    ortho_path = Path(ortho_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    plugin = plugin or default_plugin()
    palette = palette or SeverityPalette()
    font = font or ImageFont.load_default(size=_LABEL_FONT_SIZE)

    rgba, profile = _load_ortho_rgba(ortho_path)
    image = Image.fromarray(rgba, mode="RGBA")
    draw = ImageDraw.Draw(image)

    rendered = 0
    skipped = 0
    for finding in findings:
        if finding.pixel_position is None:
            skipped += 1
            continue
        plugin.render_marker(
            draw,
            x_px=finding.pixel_position.col,
            y_px=finding.pixel_position.row,
            finding=finding,
            palette=palette,
            font=font,
        )
        rendered += 1

    stem = ortho_path.stem
    png_path = out_dir / f"{stem}-labeled.png"
    image.save(png_path, format="PNG")

    geotiff_path = out_dir / f"{stem}-labeled.tif"
    _save_geotiff(image, profile, geotiff_path)

    return RenderResult(
        png_path=png_path,
        geotiff_path=geotiff_path,
        rendered_count=rendered,
        skipped_unplaced=skipped,
    )


# ---------------------------------------------------------------------------
# Raster IO helpers — rasterio is the spatial ground-truth library;
# Pillow handles the actual drawing.
# ---------------------------------------------------------------------------


def _load_ortho_rgba(ortho_path: Path) -> tuple[np.ndarray, dict]:
    """Read the ortho and return an ``(H, W, 4)`` uint8 RGBA array +
    the rasterio profile dict (needed to write the labeled GeoTIFF
    with the original CRS + affine)."""
    import rasterio

    with rasterio.open(ortho_path) as src:
        bands = src.read()  # (bands, H, W)
        profile = dict(src.profile)

    bands = bands.astype(np.uint8, copy=False)
    if bands.ndim == 2:
        bands = bands[np.newaxis, :, :]
    n_bands, height, width = bands.shape

    if n_bands == 1:
        # Single-band greyscale → stretch to RGB.
        rgb = np.stack([bands[0]] * 3, axis=-1)
    elif n_bands == 3:
        rgb = np.transpose(bands, (1, 2, 0))
    elif n_bands == 4:
        rgb = np.transpose(bands[:3], (1, 2, 0))
    else:
        # Multi-band other than 1/3/4 — first three bands.
        rgb = np.transpose(bands[:3], (1, 2, 0))

    alpha = np.full((height, width, 1), 255, dtype=np.uint8)
    rgba = np.concatenate([rgb, alpha], axis=-1)
    return rgba, profile


def _save_geotiff(image: Image.Image, profile: dict, out_path: Path) -> None:
    """Write the labeled image as a 3-band GeoTIFF with the source
    ortho's CRS + affine preserved. Strips alpha — most GIS tooling
    expects 3-band RGB GeoTIFFs and the alpha was just for Pillow's
    composite path."""
    import rasterio

    rgb = np.asarray(image.convert("RGB"))  # (H, W, 3) uint8
    out_profile = dict(profile)
    out_profile.update(
        {
            "driver": "GTiff",
            "count": 3,
            "dtype": "uint8",
            "height": rgb.shape[0],
            "width": rgb.shape[1],
        }
    )
    if "nodata" in out_profile:
        # 0 nodata propagated from a single-band greyscale source would
        # cause GIS viewers to render the labels as transparent — strip.
        out_profile.pop("nodata")

    bands = np.transpose(rgb, (2, 0, 1))
    with rasterio.open(out_path, "w", **out_profile) as dst:
        dst.write(bands)
