from __future__ import annotations

"""geo.pipelines — future home for per-domain orthomosaic stitching pipelines.

Sub-packages (to be built)
--------------------------
geo.pipelines.solar
    Multispectral + thermal orthomosaic stitching for solar farm sites.
    SAM-generated panel mask vectorisation, grid snapping, per-panel ID join.

geo.pipelines.substation
    Per-bay tiling from tight RTK captures.  DSM-aware component positioning.
    <5 cm accuracy target requires PPK post-processing before stitching.

geo.pipelines.oil_gas
    Linear-feature mosaicking that handles UTM zone transitions along pipeline
    corridors.  Linear referencing (pipeline_id + chainage) attached to output.

geo.pipelines.agriculture
    VI (NDVI/NDRE) mosaicking from multispectral sensors.  Zonal stats output
    (mean NDVI per management zone polygon) as the primary deliverable.

Out of scope for this pass
--------------------------
No pipeline code is implemented here.  This package exists as a placeholder
so the directory structure documented in CLAUDE.md is present and importable.
When a pipeline is built it will live at geo/pipelines/<domain>/ with its own
__init__.py and a processing script following the platform convention:

  - Input:   raw imagery from S3 (raw bucket), RINEX base + rover logs
  - Steps:   RTK/PPK post-processing -> stitching (NodeODM / Pix4D) ->
             COG conversion -> STAC item creation
  - Output:  COG + COPC written to S3 (processed bucket) with sidecar
             .aux.xml; STAC catalog updated.
"""
