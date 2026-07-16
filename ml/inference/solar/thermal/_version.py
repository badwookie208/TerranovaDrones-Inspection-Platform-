from __future__ import annotations

"""
Model version registry for solar PV thermal-defect detection heads.

Naming convention
-----------------
``<name>-<semver>-<stage>`` — identical to the methane registry
(``ml.inference.oil_gas.methane._version``); ``stage`` is one of:

- ``scaffold``  — placeholder; no real weights; cannot be surfaced to customers.
- ``candidate`` — trained but not yet shadow-tested.
- ``shadow``    — running in shadow mode against production; not yet promoted.
- ``prod``      — promoted; safe for customer deliverables (asset O&M reports,
                  warranty evidence, IEC TS 62446-3 punch-lists).

Downstream code in the next backend pass (``tnv/detect.py``) enforces that
``-scaffold`` rows never land in customer-facing deliverables. The check should
be: refuse to publish any ``SolarDetection.model_version`` whose ``stage``
component (final dash-separated token) equals ``"scaffold"``.

Combined version strings for refinement
---------------------------------------
The ``pattern_classifier`` head runs as a SECOND-STAGE refiner on top of the
``hotspot`` head; when both touch a detection the ``model_version`` field of
the emitted ``SolarDetection`` becomes
``"<hotspot-version>+refine:<pattern-version>"``. This is the only deviation
from the canonical version-string format and is produced by
:func:`ml.inference.solar.thermal.detect._combine_model_versions`. Downstream
parsing for stage gating should split on ``"+"`` and check the originating
head's stage (the left side); a scaffold-stage originator must remain blocked
even if the refiner is at a higher stage.

ModelVersion reuse vs duplication
---------------------------------
We **duplicate** the six-line ``ModelVersion`` NamedTuple from methane rather
than importing from ``ml.inference.oil_gas.methane._version``. Solar and
methane are sibling domains under ``ml.inference`` and we do not want a
silent cross-domain import dependency to creep in — if methane's registry
file ever moves or changes semantics, solar should not break. The cost is
six lines of duplication; the benefit is package-level isolation between
domains.
"""

from typing import NamedTuple


class ModelVersion(NamedTuple):
    """Structured model-version identifier.

    Attributes
    ----------
    name:
        Module-style head name (e.g. ``"hotspot_unet"``).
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
    # hotspot semver bumped 0.1.0 -> 0.2.0 on 2026-05-22 after the first
    # real-data training run on IRSAD (Raptor Maps InfraRed Solar Module
    # Anomaly Dataset, MIT licence; see docs/adr/ADR-0001-...md). Per-pixel
    # masks are weakly-supervised (thresholded from chip pixel-value
    # distribution); F1=0.531, IoU=0.361 on the IRSAD val split.
    # Stage stays ``-candidate``: the model card's ``-shadow`` criteria
    # require held-out-SITE evaluation, and IRSAD val is a held-out subset
    # of the same Raptor Maps fleet, not a different site. Publishability
    # gate (requires ``-prod``) still blocks customer delivery. The 0.1.0
    # synthetic-only checkpoint still exists at
    # ml/training/solar/thermal/checkpoints/hotspot_unet-0.1.0-candidate.pt
    # for reference but is no longer the platform default.
    "hotspot":  ModelVersion("hotspot_unet", "0.2.0", "candidate"),
    "pattern":  ModelVersion("pattern_classifier", "0.1.0", "scaffold"),
    "soiling":  ModelVersion("soiling_detector", "0.1.0", "scaffold"),
    # NOT A HEAD. Upstream panel-row segmenter for the crop-to-module
    # architecture (docs/scoping/crop-to-module-arc-2026-07-15.md, Phase 0(b)).
    # It returns a MASK, not SolarDetection records — a module is not a defect,
    # and making it emit detections to buy gate coverage would turn every module
    # into a "detection" and corrupt every count the platform reports.
    #
    # It lives in this registry anyway, because the registry is how a model
    # version gets pinned — and flight_ops/_version.py already holds non-head
    # AdapterVersions for drivers, so the pattern generalises. Its version is
    # stamped into each detection's model_version as a `segment:` component
    # (see _combine_model_versions), which is the ONLY way the publishability
    # gate can see a component that emits no records of its own.
    "segment":  ModelVersion("module_segmenter", "0.1.0", "candidate"),
}


#: Which registry keys are DETECTION HEADS — i.e. emit SolarDetection records.
#:
#: This exists because "every registry key is a head" was true, assumed, and
#: never written down, right up until it stopped being true. `tnv/agriculture.py`
#: iterates ITS registry as ``{head: ... for head in REGISTRY}``, commented "all
#: heads"; copy that idiom into solar now and the segmenter is silently
#: relabelled a head in ``model_versions_would_have_used``.
#:
#: Anything wanting the heads asks HEAD_KEYS. Anything wanting a version asks
#: MODEL_VERSION_REGISTRY. Adding a model is then a DELIBERATE choice about
#: head-ness rather than one inherited by default. Locked by tests/test_detect.py.
HEAD_KEYS: frozenset[str] = frozenset({"hotspot", "pattern", "soiling"})

#: Registry keys that are NOT heads (upstream / preprocessing components).
#: Explicit so ``HEAD_KEYS | NON_HEAD_KEYS == set(MODEL_VERSION_REGISTRY)`` is a
#: checkable invariant: a new key must be CLASSIFIED, not forgotten.
NON_HEAD_KEYS: frozenset[str] = frozenset({"segment"})

__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion", "HEAD_KEYS", "NON_HEAD_KEYS"]
