from __future__ import annotations

"""geo.pipelines.solar — solar farm orthomosaic stitching pipeline.

Per ADR-0030 + ADR-0025 (platform-focus strategic pivot; solar IN FOCUS),
this package houses the solar orthomosaic stitching pipeline. Currently
at scaffold tier (NotImplementedError); candidate-stage advancement
requires operator-side vendor tool integration.

Future: multispectral + thermal orthomosaic stitching for solar farm
sites, SAM panel-mask vectorisation, grid snapping, per-panel ID joins.
"""

from geo.pipelines.solar.orthomosaic import SolarOrthomosaicStitchingPipeline

__all__ = ["SolarOrthomosaicStitchingPipeline"]
