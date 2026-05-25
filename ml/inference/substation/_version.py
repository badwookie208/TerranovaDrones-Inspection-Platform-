from __future__ import annotations

"""
Model version registry for electrical-substation inspection heads.

Naming convention
-----------------
``<name>-<semver>-<stage>`` — identical to the methane and solar registries
(``ml.inference.oil_gas.methane._version``,
``ml.inference.solar.thermal._version``). ``stage`` is one of:

- ``scaffold``  — placeholder; no real weights; cannot be surfaced to customers.
- ``candidate`` — trained but not yet shadow-tested.
- ``shadow``    — running in shadow mode against production; not yet promoted.
- ``prod``      — promoted; safe for customer deliverables (utility O&M
                  reports, NETA MTS-2019 §9 punch-lists, NERC CIP-aligned
                  evidence packages).

Downstream code in ``tnv/substation.py`` enforces that ``-scaffold`` rows
never land in customer-facing deliverables — the publishability gate splits
each ``model_version`` string on the final dash-separated token and refuses
to publish when stage != ``"prod"``. For substation work the gate is
strictly tighter than the methane / solar gates because of the NERC CIP
imagery-classification overlay (see `tnv/substation.py`).

ModelVersion reuse vs duplication
---------------------------------
We **duplicate** the six-line ``ModelVersion`` ``NamedTuple`` from the
methane and solar registries rather than importing from either. Substation
is a sibling domain under ``ml.inference`` and we do not want a silent
cross-domain import dependency: if either of the sibling registry files
ever moves or changes semantics, substation should not break. The cost is
six lines of duplication; the benefit is package-level isolation between
domains. This is the same trade made in
``ml.inference.solar.thermal._version`` — see the docstring there for the
prior precedent.
"""

from typing import NamedTuple


class ModelVersion(NamedTuple):
    """Structured model-version identifier.

    Attributes
    ----------
    name:
        Module-style head name (e.g. ``"component_classifier"``).
    semver:
        Semantic version string (e.g. ``"0.1.0"``). Major version bumps
        signal breaking output-schema changes; minor bumps signal new
        training data or architecture; patch bumps signal calibration-only
        changes (e.g. updated NETA threshold mapping).
    stage:
        One of ``"scaffold"``, ``"candidate"``, ``"shadow"``, ``"prod"``.
        Downstream publishability gates key off this attribute.
    """

    name: str
    semver: str
    stage: str

    def __str__(self) -> str:
        return f"{self.name}-{self.semver}-{self.stage}"


MODEL_VERSION_REGISTRY: dict[str, ModelVersion] = {
    # component bumped to ``-candidate`` 2026-05-22 after the first
    # synthetic-data training run. Trained on procedurally-generated
    # component crops (10 classes, see
    # scripts/generate_substation_component_synthetic_dataset.py). Top-1
    # accuracy 1.000 / macro-F1 1.000 on synthetic val — clean diagonal
    # confusion matrix, but real substation imagery has BCSI/CEII overlay,
    # NUC drift, occlusion, perspective distortion that the synthetic
    # generator does not reproduce. Publishability gate (requires ``-prod``)
    # still blocks customer delivery. The thermal_anomaly, corona, and
    # vegetation heads are rule-based / statistical and do not require
    # neural training; they remain at ``-scaffold`` because their
    # vendor-SDK and geo dependencies are still stubbed.
    "component":       ModelVersion("component_classifier", "0.1.0", "candidate"),
    "thermal_anomaly": ModelVersion("thermal_anomaly_detector", "0.1.0", "scaffold"),
    "corona":          ModelVersion("corona_detector", "0.1.0", "scaffold"),
    "vegetation":      ModelVersion("vegetation_encroachment", "0.1.0", "scaffold"),
}


__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion"]
