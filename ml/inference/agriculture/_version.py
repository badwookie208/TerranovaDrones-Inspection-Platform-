from __future__ import annotations

"""
Model version registry for agriculture inspection heads.

Naming convention
-----------------
``<name>-<semver>-<stage>`` — identical to the solar / methane / substation
registries. ``stage`` is one of:

- ``scaffold``  — placeholder; no real weights; never customer-surfaced.
- ``candidate`` — trained but not yet shadow-tested.
- ``shadow``    — running in shadow against production; not yet promoted.
- ``prod``      — promoted; safe for customer deliverables.

Downstream code in the next backend pass (``tnv/agriculture.py``) enforces
that ``-scaffold`` rows never land in farmer-facing deliverables. The check
should split on ``"-"`` and reject any ``AgricultureDetection.model_version``
whose stage component equals ``"scaffold"``.

ModelVersion reuse vs duplication
---------------------------------
We **duplicate** the ``ModelVersion`` NamedTuple rather than importing from
``ml.inference.solar.thermal._version`` or ``ml.inference.oil_gas.methane._version``.
Agriculture is a sibling domain under ``ml.inference``; cross-domain imports
would couple unrelated lifecycles and let one domain's registry rename break
another. The cost is six lines of duplication; the benefit is package-level
isolation between domains.
"""

from typing import NamedTuple


class ModelVersion(NamedTuple):
    """Structured model-version identifier.

    Attributes
    ----------
    name:
        Module-style head name (e.g. ``"crop_stress_segmenter"``).
    semver:
        Semantic version string (e.g. ``"0.1.0"``).
    stage:
        One of ``"scaffold"``, ``"candidate"``, ``"shadow"``, ``"prod"``.
    """

    name: str
    semver: str
    stage: str

    def __str__(self) -> str:
        return f"{self.name}-{self.semver}-{self.stage}"


MODEL_VERSION_REGISTRY: dict[str, ModelVersion] = {
    # crop_stress bumped to ``-candidate`` 2026-05-22 after the first
    # synthetic-data training run. Trained on procedurally-generated
    # 5-channel VI tiles (NDVI, NDRE, GNDVI, SAVI, NIR) with 4-class
    # per-pixel vigor labels (see
    # scripts/generate_agriculture_crop_stress_synthetic_dataset.py).
    # Class balance reflects realistic field distributions (~84% high,
    # ~14% medium, ~1% low, ~1% none). Publishability gate (which
    # requires ``-prod``) still blocks customer delivery; ``-candidate``
    # is the appropriate stage for "trained but not real-data-validated".
    # plant_counter bumped 0.1.0-scaffold -> 0.2.0-candidate on 2026-05-24.
    # Current canonical checkpoint: GWHD 2021 full-corpus run with
    # count-aware loss + lambda_count=0.05 (40th audit-doc follow-up):
    # 19,888 train / 2,224 val tiles, 10 epochs, ~150 min CPU, best
    # epoch 9 with count_mae=1.130 (gt_mean=3.06, pred_mean=2.70).
    # ~37% under-count relative to ground-truth mean — materially better
    # than the prior subset500 run (count_mae=1.606) and the prior
    # full-corpus lambda=0.01 run (count_mae=1.830 degenerate after ep1).
    # Publishability gate still requires -prod; -shadow requires
    # held-out-customer-SITE evaluation. See ADR-0006 + 37th-40th
    # audit-doc follow-ups for the full arc.
    # plant_count_points (2026-05-24): per-instance point-detection sibling
    # of plant_count, with Hungarian-matching loss. Lands at -scaffold
    # until/unless a training run beats the density-map baseline
    # (count_mae=1.130) — see scripts/train_agriculture_plant_counter_points_gwhd.py.
    # Density-map plant_counter-0.2.0-candidate remains canonical.
    # weed_detector remains -scaffold: statistical (ExGreen) head with no
    # neural weights.
    "crop_stress":         ModelVersion("crop_stress_segmenter", "0.1.0", "candidate"),
    "plant_count":         ModelVersion("plant_counter", "0.2.0", "candidate"),
    "plant_count_points":  ModelVersion("plant_counter_points", "0.1.0", "scaffold"),
    "weed":                ModelVersion("weed_detector", "0.1.0", "scaffold"),
}


__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion"]
