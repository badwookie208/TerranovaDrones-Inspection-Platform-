"""
Substation orthomosaic stitching pipeline — scaffold per ADR-0030.

Stitches a set of captures from a substation inspection mission into
a georeferenced orthomosaic + per-bay sub-mosaics. Output is a Cloud
Optimized GeoTIFF + bounding box + GSD metadata.

Why substation-specific
-----------------------
Substations are discrete-component assets, NOT continuous coverage.
The stitching pipeline must handle:

- **Tight RTK captures with PPK post-processing**: 5 cm accuracy
  target per ``geo/pipelines/__init__.py`` documentation. RINEX
  base + rover logs are post-processed BEFORE stitching to remove
  RTK fix drift.
- **Per-bay sub-mosaics**: each bay polygon (from
  ``flight_ops/targets/substation.py::SubstationMissionSpec.bay_polygons_geojson``)
  gets its own sub-mosaic, NOT one big mosaic.
- **Oblique capture handling**: substation inspections use oblique
  gimbal (per ``targets.substation`` 3D-derived pitch); bundle
  adjustment must reconcile oblique + nadir tie-points.
- **NERC CIP classification flow**: per the NERC CIP customer playbook
  + ADR-0027, output Orthomosaic carries the tenant's classification
  intent for downstream publishability-gate enforcement.

Stage
-----
Scaffold. ``stitch()`` raises NotImplementedError.

Candidate advancement requires:
- Operator-side PPK post-processing tool integration.
- Operator-side vendor stitching tool integration.
- Real substation capture set (RTK base + rover logs).
- Reviewer agent gate-review specifically covering the NERC CIP
  classification flow.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from geo._version import MODEL_VERSION_REGISTRY, PipelineVersion
from geo.pipelines.contracts import BoundingBox, Capture, Orthomosaic


class SubstationOrthomosaicStitchingPipeline:
    """Substation orthomosaic stitching pipeline.

    Operator declares ``vendor_tool`` at construction time (e.g.
    ``"NodeODM v3.5 + RTKLIB"``, ``"Pix4D Engine v4.7"``); recorded
    for audit. Currently scaffolded.

    Parameters
    ----------
    vendor_tool:
        Vendor stitching tool identifier (and PPK tool, if separate).
        Recorded for audit trail; not validated at scaffold stage.
    """

    REGISTRY_KEY: str = "substation_orthomosaic_stitcher"

    def __init__(self, *, vendor_tool: str) -> None:
        if not vendor_tool or not vendor_tool.strip():
            raise ValueError(
                "SubstationOrthomosaicStitchingPipeline.vendor_tool must be a non-empty string"
            )
        self.vendor_tool = vendor_tool
        self._pipeline_version: PipelineVersion = MODEL_VERSION_REGISTRY[self.REGISTRY_KEY]

    @property
    def pipeline_version(self) -> PipelineVersion:
        return self._pipeline_version

    @property
    def pipeline_version_str(self) -> str:
        return str(self._pipeline_version)

    def stitch(
        self,
        captures: Iterable[Capture],
        *,
        tenant_id: str,
        mission_id: str,
        site_id: str,
        output_dir: Path,
    ) -> Orthomosaic:
        """Stitch a set of captures into a substation orthomosaic.

        Scaffold stage: not implemented. Per ADR-0030, candidate-stage
        advancement requires operator-side PPK + vendor stitching tool
        integration.

        Raises
        ------
        ValueError
            If tenant_id / mission_id / site_id are empty or whitespace.
        TypeError
            If output_dir is not a ``pathlib.Path``.
        NotImplementedError
            After input validation. Operator-readable message points at
            ADR-0030 + candidate-stage advancement requirements + the
            NERC CIP classification-flow concern.
        """
        # Pre-validation per the scaffold-pre-validation discipline
        # (candidate-promotion-checklist §Code; reviewer-agent 2026-06-30 M1).
        for attr_name, attr_value in (
            ("tenant_id", tenant_id),
            ("mission_id", mission_id),
            ("site_id", site_id),
        ):
            if not attr_value or not str(attr_value).strip():
                raise ValueError(
                    f"SubstationOrthomosaicStitchingPipeline.stitch.{attr_name} "
                    f"must be a non-empty string; got {attr_value!r}"
                )
        if not isinstance(output_dir, Path):
            raise TypeError(
                f"SubstationOrthomosaicStitchingPipeline.stitch.output_dir must "
                f"be a pathlib.Path; got {type(output_dir).__name__}"
            )
        raise NotImplementedError(
            "SubstationOrthomosaicStitchingPipeline.stitch() is not "
            "implemented at the scaffold stage. Per ADR-0030, candidate-"
            "stage advancement requires (a) PPK post-processing tool "
            "integration for 5cm-accuracy RTK fix, (b) vendor stitching "
            "tool integration (NodeODM / Pix4D / OpenDroneMap), and "
            "(c) reviewer-agent gate-review specifically covering the "
            "NERC CIP classification flow per ADR-0027 + ADR-0029. "
            f"Current pipeline version: {self.pipeline_version_str}. See "
            "docs/adr/ADR-0030-geo-pipeline-scaffold.md §'Forward work' "
            "for the migration plan."
        )


__all__ = ["SubstationOrthomosaicStitchingPipeline"]
