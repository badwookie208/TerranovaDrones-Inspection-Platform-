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
    # hotspot 0.4.0 (2026-07-16) — minor bump from 0.2.0: SAME IRSAD corpus,
    # CHANGED input pipeline. The trainer had mean-subtracted while predict()
    # divided by a robust MAD sigma; both now call HotspotUNet.normalise, so the
    # served model was trained on the distribution it is served (see
    # tests/test_hotspot_train_serve_parity.py). 0.4.0 replaces 0.2.0 as the
    # default: MODULE-LEVEL through predict() on IRSAD val it is precision 58.8%
    # / recall 73.8% / F1 65.4%, vs 0.2.0's 58.6% / 49.8% / 53.9% — +24 pts
    # recall at unchanged precision. Candidate = epoch 0, chosen by module-level
    # precision NOT val_loss (val_loss is focal-Tversky, the least-precise
    # selector; it would have picked epoch 6). Frontier + method in the model
    # card. 0.3.0 is the class-aware workstream's minor; 0.2.0 and 0.1.0 remain
    # on disk as lineage. Stage stays -candidate: -shadow needs held-out-SITE
    # eval, and IRSAD val is the same Raptor Maps fleet, not a different site.
    # Permian (a real different site) is unlabelled — its 58% flag rate is
    # unexplained and the gold set is the blocker for -prod. The publishability
    # gate (requires -prod) still blocks customer delivery.
    "hotspot":  ModelVersion("hotspot_unet", "0.4.0", "candidate"),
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
    #
    # 0.2.0 (2026-08-02) retrains on BOTH corpora — permian_modules_v1 (January,
    # fault-free, 17 bare-ground negatives) AND block072_rows_v1 (July, operator-
    # marked faults). On the 9 held-out block-072 frames, through segment(): IoU
    # 0.548 -> 0.806, recall 0.613 -> 0.959, and recall inside marked faults 0.302
    # -> 0.954, i.e. it no longer goes blind exactly where a fault is. Stays
    # -candidate: one site, one aircraft, one labeller.
    # ⬆️ PROMOTED TO -prod 2026-08-06, SCOPE-LIMITED. Owner's decision, taken with
    # the single-site basis on the table. Evidence: on the 9 HELD-OUT block-072
    # frames, through segment() at its served threshold — IoU 0.806, recall 0.959,
    # precision 0.835, and recall INSIDE marked faults 0.302 -> 0.954, i.e. it no
    # longer goes blind exactly where a fault is. Three fake-result checks ran
    # (ink-leak: °C bit-identical marked vs unmarked; zero train/val overlap; the
    # scorer reproduces the pinned 0.548/0.613/0.839 baseline before scoring
    # anything new).
    #
    # ⛔ THE EVIDENCE IS ONE SITE, ONE AIRCRAFT, ONE LABELLER, and that has not
    # changed. This promotion does NOT license the model anywhere else, and the
    # limit is ENFORCED, not remembered: tnv.detect.PROD_VALIDATED_LOCATION_PREFIXES
    # blocks publication at any site outside the validated set, so a new site forces
    # a fresh decision instead of inheriting this one. A recorded limit that nothing
    # checks fails open — see docs/scoping/multi-site-generalisation.
    "segment":  ModelVersion("module_segmenter", "0.2.0", "prod"),
    # NOT A PER-FRAME HEAD, but it DOES emit SolarDetection records — the first
    # key of that shape, which is why HEAD_KEYS/NON_HEAD_KEYS below now say what
    # they actually mean.
    #
    # The uniform-warm detector runs as a POST-PASS over every module observed
    # across the whole flight: its signal is each module against a rolling-TIME
    # baseline of neighbouring frames, and a single frame cannot supply that. So
    # it is never built by `_construct_head` and never reached via `_get_head`.
    #
    # It exists because HotspotUNet segments hot regions WITHIN a module crop, so
    # a uniformly hot open-circuit module yields no component at all and is
    # invisible upstream of any threshold. Measured on block 072 against four
    # operator-marked faults: +5.3 to +8.7 K at module level, intra-module ΔT
    # 2.75-3.19 K against a 2.48 K control, and essentially nothing emitted.
    # ⬆️ PROMOTED TO -prod 2026-08-06, SCOPE-LIMITED. Owner's decision. This is
    # the component that carries the money: on the block-072 demo it accounted for
    # $13,746 of $13,792 of modelled annual loss.
    #
    # Evidence, scored through the real gate against the blind gold set
    # (docs/scoping/uniform-scorer-finding-2026-08-05.md):
    #   recall 79.2% (19/24) on stratum A, 92.0% (138/150) on stratum B
    #   ZERO false positives across 750 modules on 18 verified-clean frames
    #   stable across excess_k 3/4/5 K, and 4.0 was NOT tuned on the gold set
    # The clean-frame rate is the load-bearing number: it says the 21% flag rate on
    # marked frames is concentrated where the faults are, not sprayed.
    # ⚠️ n=750 puts the 95% upper bound on that zero near 0.4%, not at zero.
    #
    # ⛔ SAME SCOPE LIMIT AS `segment`, and for the same reason: one site, one
    # labeller. Enforced by tnv.detect.PROD_VALIDATED_LOCATION_PREFIXES.
    # ⛔ `hotspot` deliberately stays -candidate: it finds 0 of 39 marked hotspots
    # and is floor-limited (docs/scoping/hotspot-class-finding-2026-08-05.md). It
    # must not ride along on this promotion.
    "uniform":  ModelVersion("uniform_anomaly", "0.1.0", "prod"),
    # NOT A HEAD and emits no records. Scores an EXISTING detection with
    # P(artifact) so the review queue can be ordered by it; at -candidate it
    # drops nothing. See ml/cards/solar/thermal/artifact_rejector.md.
    #
    # ⚠️ Corrected 2026-08-23: this said 0.2.0 while `artifact_rejector._DEFAULT_CKPT`
    # had loaded 0.3.0 since the 2026-08-19 retrain. It produced no wrong stamp —
    # `detect._artifact_rejector_version()` reads the version off the LOADED
    # checkpoint, and nothing reads this row — but `artifact_rejector.py` states
    # the two MUST move together, and a registry that is authoritative except for
    # one row is worse than one that is simply wrong. Pinned by
    # tests/test_reject_version_matches_the_checkpoint.py so it cannot drift again.
    "reject":   ModelVersion("artifact_rejector", "0.3.0", "candidate"),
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
#:
#: ⚠️ HEAD_KEYS means specifically "a PER-FRAME head, built by
#: ``_construct_head`` and reached through ``_get_head``" — NOT "anything that
#: emits detections". ``uniform`` emits SolarDetection records but is a
#: whole-flight post-pass, so it is deliberately NOT here: putting it in would
#: make ``_get_head("uniform")`` a lie and would skew the from_pretrained drift
#: guard in tests/test_detect.py, which counts non-rule-based HEAD_KEYS.
HEAD_KEYS: frozenset[str] = frozenset({"hotspot", "pattern", "soiling"})

#: Registry keys that are NOT per-frame heads. Two different reasons live here,
#: and the distinction matters to anyone reading a summary:
#:   ``segment`` — emits no records at all (a mask); its version rides along
#:                 inside other detections' model_version.
#:   ``uniform`` — DOES emit records, but as a post-pass over the whole flight
#:                 rather than per frame.
#:   ``reject``  — emits no records either; it SCORES records another head
#:                 already produced.
#: Explicit so ``HEAD_KEYS | NON_HEAD_KEYS == set(MODEL_VERSION_REGISTRY)`` is a
#: checkable invariant: a new key must be CLASSIFIED, not forgotten.
NON_HEAD_KEYS: frozenset[str] = frozenset({"segment", "uniform", "reject"})

#: Registry keys that emit SolarDetection records, whatever their architecture.
#: Use this — not HEAD_KEYS — when the question is "where can a detection come
#: from?", e.g. summary breakdowns and coverage checks.
DETECTION_SOURCE_KEYS: frozenset[str] = HEAD_KEYS | frozenset({"uniform"})

__all__ = ["MODEL_VERSION_REGISTRY", "ModelVersion", "HEAD_KEYS",
           "NON_HEAD_KEYS", "DETECTION_SOURCE_KEYS"]
