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
    # production-validated". tdlas remains at ``-scaffold`` because its
    # algorithmic body is still vendor-SDK-stubbed. (Pre-67th-follow-up this
    # comment also claimed hyperspectral was classical-statistical and
    # ``-scaffold``; that contradicted the row two lines below it, which
    # promoted hyperspectral to a 130K-param per-pixel CNN at
    # ``0.2.0-candidate`` on 2026-05-25. M3 fix.)
    "ogi":           ModelVersion("ogi_plume_unet", "0.1.0", "candidate"),
    "tdlas":         ModelVersion("tdlas_plume_detector", "0.1.0", "scaffold"),
    # hyperspectral bumped ``0.1.0-scaffold`` → ``0.2.0-candidate`` on
    # 2026-05-25 after the AVIRIS-NG California adoption workstream per
    # ADR-0011 + the 56th audit-doc follow-up. Per-pixel CNN architecture
    # per ADR-0010 (a) — ~130K params; trained on 87,068 tiles from 90
    # AVIRIS-NG California 2016-2017 flight lines (Thorpe et al. 2019;
    # CC0 via NASA Earth Science Data Policy default). Best-epoch
    # (8/10) val F1 = 0.9943; precision 0.9920; recall 0.9966;
    # reachable_buckets = 3/3 (all emission scales). Learned-threshold
    # baseline (ADR-0010 (c)) saved in parallel at 0.2.0a-baseline.pt;
    # the SAVED weights are epoch-4 (val F1 = 0.5545) not the best-epoch
    # weights (epoch 3, val F1 = 0.5744) per 67th-follow-up M1 finding
    # — the historical filename `_baseline_learned_threshold_epoch_best.pt`
    # was misleading; promotion-gate eval against best_f1 was correct;
    # only the saved artifact was misnamed. Code fix landed in 67th but
    # the historical file is not retrained. CNN beat best-baseline-F1
    # by 0.42 F1 — well past the 0.10 promotion margin per ADR-0010.
    # Stays at ``-candidate`` per cv-ml hard rule: val split is per-
    # flight from the SAME corpus (not customer site). ``-shadow``
    # advancement gated on per-tenant Candidate 6 OR a published
    # held-out-customer-site benchmark.
    "hyperspectral": ModelVersion("hyperspectral_plume_detector", "0.2.0", "candidate"),
}

__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion"]
