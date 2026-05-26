"""
Solar orthomosaic stitching pipeline — scaffold per ADR-0030.

Stitches a set of nadir + near-nadir captures from a solar farm
inspection mission into a georeferenced orthomosaic. Output is a
Cloud Optimized GeoTIFF + bounding box + GSD metadata.

Why solar-specific
------------------
Solar farms are continuous-coverage assets with regular geometry
(panels arranged in rows). The stitching pipeline can exploit:

- **Boustrophedon flight pattern** (per ``flight_ops/targets/solar_array.py``)
  → high front-overlap + side-overlap → predictable bundle adjustment.
- **Panel-row priors**: SAM-generated panel-mask vectorisation feeds
  grid snapping; per-panel ID joins downstream.
- **Multispectral + thermal pairing**: thermal-band orthomosaic + RGB
  ortho both produced from the same flight (different sensor channels);
  spatial alignment per-panel is critical for thermal-defect attribution.

Stage
-----
Scaffold. ``stitch()`` raises NotImplementedError.

Candidate advancement requires:
- Operator-side vendor tool integration (NodeODM REST API / Pix4D Engine
  / OpenDroneMap CLI). Cost-gated.
- Real solar capture set tested end-to-end.
- Reviewer agent gate-review.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from geo._version import MODEL_VERSION_REGISTRY, PipelineVersion
from geo.pipelines.contracts import BoundingBox, Capture, Orthomosaic


class SolarOrthomosaicStitchingPipeline:
    """Solar farm orthomosaic stitching pipeline.

    Operator declares ``vendor_tool`` at construction time (e.g.
    ``"NodeODM v3.5"``, ``"Pix4D Engine v4.7"``, ``"OpenDroneMap v3.5"``);
    recorded for audit. Currently scaffolded — see module docstring +
    ADR-0030.

    Parameters
    ----------
    vendor_tool:
        Vendor stitching tool identifier. Recorded for audit trail; not
        validated at scaffold stage.
    """

    REGISTRY_KEY: str = "solar_orthomosaic_stitcher"

    def __init__(self, *, vendor_tool: str) -> None:
        if not vendor_tool or not vendor_tool.strip():
            raise ValueError(
                "SolarOrthomosaicStitchingPipeline.vendor_tool must be a non-empty string"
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
        """Stitch a set of captures into a solar farm orthomosaic.

        Scaffold stage: not implemented. Per ADR-0030 §"Forward work",
        candidate-stage advancement requires operator-side vendor tool
        integration.

        Raises
        ------
        ValueError
            If tenant_id / mission_id / site_id are empty or whitespace.
        TypeError
            If output_dir is not a ``pathlib.Path``.
        NotImplementedError
            After input validation. Operator-readable message points at
            ADR-0030 + candidate-stage advancement requirements.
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
                    f"SolarOrthomosaicStitchingPipeline.stitch.{attr_name} must "
                    f"be a non-empty string; got {attr_value!r}"
                )
        if not isinstance(output_dir, Path):
            raise TypeError(
                f"SolarOrthomosaicStitchingPipeline.stitch.output_dir must be a "
                f"pathlib.Path; got {type(output_dir).__name__}"
            )
        raise NotImplementedError(
            "SolarOrthomosaicStitchingPipeline.stitch() is not implemented "
            "at the scaffold stage. Per ADR-0030, candidate-stage "
            "advancement requires operator-side vendor tool integration "
            "(NodeODM REST API / Pix4D Engine / OpenDroneMap CLI). "
            f"Current pipeline version: {self.pipeline_version_str}. See "
            "docs/adr/ADR-0030-geo-pipeline-scaffold.md §'Forward work' "
            "for the migration plan."
        )


__all__ = ["SolarOrthomosaicStitchingPipeline"]
