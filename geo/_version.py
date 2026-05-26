from __future__ import annotations

"""
Pipeline version registry for the geo layer.

Naming convention
-----------------
``<name>-<semver>-<stage>`` — identical to the ML head registries
(``ml.inference.<domain>._version``) and the flight-ops adapter
registry (``flight_ops._version``). ``stage`` is one of:

- ``scaffold``  — no real implementation; raises NotImplementedError;
                  cannot produce orthomosaics or tile pyramids.
- ``candidate`` — wraps a real vendor tool (NodeODM / Pix4D / OpenDroneMap
                  for stitching; rio-cogeo / gdal2tiles for tiling);
                  tested against vendor emulator / synthetic input.
- ``shadow``    — real production-grade pipeline runs against operator-
                  collected captures; observed-only (no customer
                  deliverable depends on output).
- ``prod``      — customer-deliverable-grade; multi-tenant field-tested.

Per ADR-0030 §"Forward work", a future ``tnv/geo_pipeline.py``
publishability gate (analogous to ``tnv/flight_ops.py``) will refuse to
ingest orthomosaics or tile pyramids from ``-scaffold`` pipelines.

Per ADR-0025 platform-focus strategic pivot, this registry includes
pipelines for the two IN-FOCUS domains (solar + substation). Methane
(oil_gas) + agriculture pipelines stay as placeholder ``__init__.py``
files under ``geo/pipelines/oil_gas/`` + ``geo/pipelines/agriculture/``
with stewardship status callouts; their pipeline classes are NOT
constructed at v0.1.0.

PipelineVersion reuse vs duplication
------------------------------------
We **duplicate** the six-line ``PipelineVersion`` NamedTuple from the
ML registries' ``ModelVersion`` rather than importing. ``geo`` is a
sibling package under the repo root — no silent cross-package import
dependency. The cost is six lines of duplication; the benefit is
package-level isolation. Same trade made across all four ML domain
registries + ``flight_ops._version``.
"""

from typing import NamedTuple


class PipelineVersion(NamedTuple):
    """Structured geo pipeline version identifier.

    Attributes
    ----------
    name:
        Module-style pipeline name (e.g. ``"solar_orthomosaic_stitcher"``).
    semver:
        Semantic version string. Major bumps signal breaking output-format
        changes; minor bumps signal new vendor-tool support; patch bumps
        signal bug-fix-only changes.
    stage:
        One of ``"scaffold"``, ``"candidate"``, ``"shadow"``, ``"prod"``.
        Downstream publishability gates key off this attribute.
    """

    name: str
    semver: str
    stage: str

    def __str__(self) -> str:
        return f"{self.name}-{self.semver}-{self.stage}"


MODEL_VERSION_REGISTRY: dict[str, PipelineVersion] = {
    # Solar orthomosaic stitcher — scaffold. Per ADR-0030 §"Forward work",
    # candidate advancement requires either (a) NodeODM REST API
    # integration OR (b) Pix4D Engine integration OR (c) OpenDroneMap
    # CLI subprocess. Each vendor tool has its own cost + license profile.
    "solar_orthomosaic_stitcher": PipelineVersion(
        "solar_orthomosaic_stitcher", "0.1.0", "scaffold"
    ),
    # Substation orthomosaic stitcher — scaffold. Stitching for substation
    # is structurally different from solar (per-bay tight RTK captures vs
    # continuous-grid coverage). Candidate advancement requires PPK post-
    # processing of RTK base+rover logs BEFORE stitching, per the 5 cm
    # accuracy target documented in geo/pipelines/__init__.py.
    "substation_orthomosaic_stitcher": PipelineVersion(
        "substation_orthomosaic_stitcher", "0.1.0", "scaffold"
    ),
    # Tile pyramid generator — scaffold. Domain-agnostic; takes any
    # COG-format orthomosaic and produces an MBTiles tile pyramid.
    # Candidate advancement requires rio-cogeo + mbutil integration OR
    # gdal2tiles subprocess.
    "tile_pyramid_generator": PipelineVersion(
        "tile_pyramid_generator", "0.1.0", "scaffold"
    ),
}


__all__ = ["MODEL_VERSION_REGISTRY", "PipelineVersion"]
