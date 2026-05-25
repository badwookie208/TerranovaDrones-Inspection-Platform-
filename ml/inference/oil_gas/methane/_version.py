from __future__ import annotations

"""
Model version registry for methane-plume detection heads.

Naming convention
-----------------
``<name>-<semver>-<stage>``

where ``stage`` is one of:

- ``scaffold``  — placeholder; no real weights; cannot be surfaced to customers.
- ``candidate`` — trained but not yet shadow-tested.
- ``shadow``    — running in shadow mode against production; not yet promoted.
- ``prod``      — promoted; safe for customer deliverables and regulatory reporting.

Downstream code in ``tnv/methane.py`` (next work package) enforces a contract that
refuses to publish ``-scaffold`` rows into customer-facing deliverables or
regulatory reports. Promotion to ``candidate``/``shadow``/``prod`` requires
sign-off from compliance + cv-ml after the held-out-site test gate passes.

Each registry entry is a :class:`ModelVersion` NamedTuple so that downstream
consumers can read the ``stage`` attribute directly instead of parsing the
suffix off a flat string. ``str(entry)`` yields the canonical
``<name>-<semver>-<stage>`` string, which is what ``MethaneDetection.model_version``
expects.
"""

from typing import NamedTuple


class ModelVersion(NamedTuple):
    """Structured model-version identifier.

    Attributes
    ----------
    name:
        Module-style head name (e.g. ``"ogi_plume_unet"``).
    semver:
        Semantic version string (e.g. ``"0.1.0"``). Major version bumps signal
        breaking output-schema changes; minor bumps signal new training data
        or architecture; patch bumps signal calibration-only changes.
    stage:
        One of ``"scaffold"``, ``"candidate"``, ``"shadow"``, ``"prod"``.
        Downstream publish gates key off this attribute.
    """

    name: str
    semver: str
    stage: str

    def __str__(self) -> str:
        return f"{self.name}-{self.semver}-{self.stage}"


MODEL_VERSION_REGISTRY: dict[str, ModelVersion] = {
    # ogi bumped to ``-candidate`` 2026-05-22 after the first end-to-end
    # training run. Trained on synthetic OGI plume tiles (see
    # scripts/generate_methane_ogi_synthetic_dataset.py); not yet validated
    # against real controlled-release data. Temporal-attention block was
    # exercised at T=1 only, so its attention weights have not been
    # meaningfully trained. The model card carries the data-origin caveat.
    # Publishability gate (which requires ``-prod``) still blocks customer
    # delivery; ``-candidate`` is the appropriate stage for "trained but not
    # production-validated". tdlas + hyperspectral heads are classical
    # (statistical) and do not require neural training; they remain at
    # ``-scaffold`` because their algorithmic bodies are still vendor-SDK-stubbed.
    "ogi":           ModelVersion("ogi_plume_unet", "0.1.0", "candidate"),
    "tdlas":         ModelVersion("tdlas_plume_detector", "0.1.0", "scaffold"),
    "hyperspectral": ModelVersion("hyperspectral_plume_detector", "0.1.0", "scaffold"),
}

__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion"]
