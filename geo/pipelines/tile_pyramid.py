"""
Tile pyramid generation pipeline — scaffold per ADR-0030.

Takes an Orthomosaic (Cloud Optimized GeoTIFF) and produces an MBTiles
tile pyramid suitable for online or offline (field-tablet) tile
serving.

Why domain-agnostic
-------------------
Tile pyramid generation operates at the raster level — the input is a
COG, output is MBTiles. It doesn't know or care which domain produced
the source orthomosaic. Solar + substation + (future) methane +
agriculture orthomosaics all feed the same generator.

Stage
-----
Scaffold. ``generate()`` raises NotImplementedError.

Candidate advancement requires:
- rio-cogeo + mbutil integration (Python-native), OR
- gdal2tiles subprocess (CLI), OR
- TiTiler server-side tile generation (eliminates pre-rendering for
  online-only deployments).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from geo._version import MODEL_VERSION_REGISTRY, PipelineVersion
from geo.pipelines.contracts import BoundingBox, Orthomosaic, TileFormat, TilePyramid


DEFAULT_MIN_ZOOM: int = 10
DEFAULT_MAX_ZOOM: int = 21
DEFAULT_TILE_FORMAT: TileFormat = "webp"


class TilePyramidPipeline:
    """Tile pyramid generation pipeline (domain-agnostic).

    Operator declares ``vendor_tool`` at construction time (e.g.
    ``"rio-cogeo + mbutil"``, ``"gdal2tiles"``, ``"TiTiler"``);
    recorded for audit. Currently scaffolded.

    Parameters
    ----------
    vendor_tool:
        Vendor tile-generation tool identifier. Recorded for audit
        trail; not validated at scaffold stage.
    """

    REGISTRY_KEY: str = "tile_pyramid_generator"

    def __init__(self, *, vendor_tool: str) -> None:
        if not vendor_tool or not vendor_tool.strip():
            raise ValueError(
                "TilePyramidPipeline.vendor_tool must be a non-empty string"
            )
        self.vendor_tool = vendor_tool
        self._pipeline_version: PipelineVersion = MODEL_VERSION_REGISTRY[self.REGISTRY_KEY]

    @property
    def pipeline_version(self) -> PipelineVersion:
        return self._pipeline_version

    @property
    def pipeline_version_str(self) -> str:
        return str(self._pipeline_version)

    def generate(
        self,
        orthomosaic: Orthomosaic,
        *,
        output_dir: Path,
        min_zoom: int = DEFAULT_MIN_ZOOM,
        max_zoom: int = DEFAULT_MAX_ZOOM,
        tile_format: TileFormat = DEFAULT_TILE_FORMAT,
    ) -> TilePyramid:
        """Generate an MBTiles tile pyramid from an Orthomosaic.

        Scaffold stage: not implemented. Per ADR-0030 §"Forward work",
        candidate-stage advancement requires operator-side tile-
        generation tool integration.

        Parameters
        ----------
        orthomosaic:
            Source orthomosaic (must be a valid COG).
        output_dir:
            Directory where the MBTiles file is written.
        min_zoom, max_zoom:
            Zoom-level range to generate. Defaults: 10-21.
        tile_format:
            ``webp`` (default; best compression for satellite/aerial),
            ``png`` (lossless), or ``jpeg`` (smallest, lossy).

        Raises
        ------
        NotImplementedError
            Always. Operator-readable message points at ADR-0030 +
            candidate-stage advancement requirements.
        """
        if min_zoom < 0 or min_zoom > 24:
            raise ValueError(f"min_zoom={min_zoom} outside [0, 24]")
        if max_zoom < min_zoom:
            raise ValueError(f"max_zoom={max_zoom} < min_zoom={min_zoom}")
        if max_zoom > 24:
            raise ValueError(f"max_zoom={max_zoom} > 24 (Web Mercator max)")
        if tile_format not in ("webp", "png", "jpeg"):
            raise ValueError(
                f"tile_format={tile_format!r} not in {{webp, png, jpeg}}"
            )

        raise NotImplementedError(
            "TilePyramidPipeline.generate() is not implemented at the "
            "scaffold stage. Per ADR-0030, candidate-stage advancement "
            "requires operator-side tile-generation tool integration "
            "(rio-cogeo + mbutil OR gdal2tiles OR TiTiler). Current "
            f"pipeline version: {self.pipeline_version_str}. See "
            "docs/adr/ADR-0030-geo-pipeline-scaffold.md §'Forward work' "
            "for the migration plan."
        )


__all__ = [
    "TilePyramidPipeline",
    "DEFAULT_MIN_ZOOM",
    "DEFAULT_MAX_ZOOM",
    "DEFAULT_TILE_FORMAT",
]
