from __future__ import annotations

"""geo.pipelines — per-domain orthomosaic stitching + tile pyramid generation.

Per ADR-0030 (2026-06-27) + ADR-0025 (platform-focus strategic pivot;
2026-06-21).

Sub-packages
------------
geo.pipelines.solar
    Multispectral + thermal orthomosaic stitching for solar farm sites.
    Solar IN FOCUS per ADR-0025. Scaffold class present:
    ``SolarOrthomosaicStitchingPipeline``.

geo.pipelines.substation
    Per-bay tiling from tight RTK captures.  DSM-aware component positioning.
    <5 cm accuracy target requires PPK post-processing before stitching.
    Substation IN FOCUS per ADR-0025. Scaffold class present:
    ``SubstationOrthomosaicStitchingPipeline``.

geo.pipelines.oil_gas
    STEWARDSHIP per ADR-0025. Placeholder only; no pipeline class
    constructed. Reactivation requires ADR-0025 supersession.

geo.pipelines.agriculture
    STEWARDSHIP per ADR-0025. Placeholder only; no pipeline class
    constructed. Reactivation requires ADR-0025 supersession.

geo.pipelines.contracts
    Vendor-agnostic data contracts: BoundingBox, Capture, Orthomosaic,
    TilePyramid. Used by all domain pipelines + the domain-agnostic
    TilePyramidPipeline.

geo.pipelines.tile_pyramid
    Domain-agnostic tile pyramid generation. Takes an Orthomosaic
    (Cloud Optimized GeoTIFF) and produces an MBTiles tile pyramid
    for online or offline tile serving. Scaffold class:
    ``TilePyramidPipeline``.

Pipeline convention
-------------------
All pipeline classes share the shape:

  - Constructor takes ``vendor_tool: str`` (operator-side tool identifier
    for audit; recorded at construction time)
  - ``pipeline_version`` + ``pipeline_version_str`` properties from
    ``geo._version.MODEL_VERSION_REGISTRY``
  - Domain-specific entry method (``stitch()`` / ``generate()``)
    currently raising NotImplementedError at scaffold tier

Per ADR-0030 §"Forward work", candidate-stage advancement requires
operator-side vendor tool integration:
  - Input:   raw imagery from S3 (raw bucket), RINEX base + rover logs
  - Steps:   RTK/PPK post-processing -> stitching (NodeODM / Pix4D) ->
             COG conversion -> STAC item creation -> MBTiles generation
  - Output:  COG + MBTiles written to S3 (processed bucket) with sidecar
             .aux.xml; STAC catalog updated.
"""

from geo.pipelines.contracts import (
    BoundingBox,
    Capture,
    Orthomosaic,
    TileFormat,
    TilePyramid,
)
from geo.pipelines.tile_pyramid import (
    DEFAULT_MAX_ZOOM,
    DEFAULT_MIN_ZOOM,
    DEFAULT_TILE_FORMAT,
    TilePyramidPipeline,
)

__all__ = [
    "BoundingBox",
    "Capture",
    "Orthomosaic",
    "TileFormat",
    "TilePyramid",
    "TilePyramidPipeline",
    "DEFAULT_MIN_ZOOM",
    "DEFAULT_MAX_ZOOM",
    "DEFAULT_TILE_FORMAT",
]
