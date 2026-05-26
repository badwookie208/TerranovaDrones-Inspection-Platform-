from __future__ import annotations

"""geo.pipelines.substation — substation orthomosaic stitching pipeline.

Per ADR-0030 + ADR-0025 (platform-focus strategic pivot; substation IN FOCUS),
this package houses the substation orthomosaic stitching pipeline. Currently
at scaffold tier; candidate-stage advancement requires operator-side PPK
post-processing + vendor stitching tool integration + reviewer-agent gate-
review specifically covering the NERC CIP classification flow per ADR-0027 +
ADR-0029.

Future: per-bay tiling from tight RTK captures (<5 cm accuracy).
PPK post-processing before stitching. DSM-aware component positioning.
"""

from geo.pipelines.substation.orthomosaic import SubstationOrthomosaicStitchingPipeline

__all__ = ["SubstationOrthomosaicStitchingPipeline"]
