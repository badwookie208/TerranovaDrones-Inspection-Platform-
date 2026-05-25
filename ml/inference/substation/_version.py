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
    # component bumped to ``0.2.0-candidate`` 2026-05-25 after the
    # HuggingFace AndrzejDD real-data training run per ADR-0007. Trained
    # on 144,709 RGB crops from the 15-class-Substation-Equipment dataset
    # (Apache-2.0) mapped onto the platform's 10-class taxonomy via
    # scripts/adapt_huggingface_andrzejdd_to_npz.py. Best-epoch val_top1
    # = 0.9768; balanced_acc over the 6 covered classes = 0.9597; per-
    # class recall 0.93-0.99 across ct_pt / breaker / disconnect_switch
    # / transformer_tank / insulator / arrester / unknown. Three platform
    # classes (bushing, transformer_radiator, conductor) have ZERO source
    # coverage and the head is at-or-near-random on those classes (honest
    # scope per ADR-0007). Stays at ``-candidate`` per the cv-ml held-
    # out-customer-SITE rule — the HuggingFace val split is from the same
    # image pool as train; ``-shadow`` advancement requires customer-site
    # validation (e.g. per-tenant Candidate 3 from ADR-0004 or the IEEE
    # PES Substation benchmark per ADR-0004 §155). The prior synthetic-
    # only ``0.1.0-candidate`` (top-1 1.000 on its own degenerate val
    # split) is superseded for operational purposes; the .pt file remains
    # on disk for diagnostic comparison.
    #
    # The thermal_anomaly, corona, and vegetation heads remain at
    # ``-scaffold``. ADR-0007 explicitly defers their advancement:
    # thermal_anomaly is blocked on Candidate 3 per-tenant utility O&M
    # imagery (per-pair ΔT scalars + NETA tier labels are not in any
    # public corpus); corona is blocked on UV (240-280 nm solar-blind)
    # modality data; vegetation is blocked on the geo/ photogrammetry
    # stub independent of dataset adoption.
    "component":       ModelVersion("component_classifier", "0.2.0", "candidate"),
    "thermal_anomaly": ModelVersion("thermal_anomaly_detector", "0.1.0", "scaffold"),
    "corona":          ModelVersion("corona_detector", "0.1.0", "scaffold"),
    "vegetation":      ModelVersion("vegetation_encroachment", "0.1.0", "scaffold"),
}


__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion"]
