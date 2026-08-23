"""Withhold findings the artifact rejector judges to be artifacts.

WHY THIS IS A WITHHOLD AND NOT A DELETE
---------------------------------------
`tnv.analyze` already splits delivered from withheld and NAMES the withheld
classes in the report's coverage section, because a deliverable that silently
omits findings is worse than one that never looked. Suppression uses the same
road: a suppressed finding stays in `analysis/`, stays in the review queue where
adjudication happens, and is counted in the coverage statement under its own
reason. It never simply disappears.

THE OWNER DECISION
------------------
:data:`SUPPRESSION_REAL_DEFECT_COST` is the accepted cost. **Re-decided
2026-08-23: 10% of real defects**, up from the 5% chosen 2026-08-19.

🔴 **The 5% figure was chosen against a score distribution that was wrong.** The
persisted `artifact_score` values were stale — produced by an earlier model,
carrying no version stamp, and reproducing 31% suppression against the model
card's 48%. Re-scoring every record with the shipped model (and correcting 4
labels from the #692 crop re-review) changed what each cost point buys:

===========  =====================  =====================
cost         as it appeared at 5%   on the corrected data
===========  =====================  =====================
5%           84.1% artifacts,       **37.1% artifacts,**
             71.4% precision        **40.0% precision**
10%          rejected unseen        **95.2% artifacts,**
                                    **89.3% precision**
===========  =====================  =====================

The original note rejected 10% because "a solar inspection that misses one real
fault in ten is not a sentence anyone wants to write in a report" — weighed
against a 5% option that appeared to cost almost nothing. It does not: on the
corrected distribution there is a cliff between 8% and 10%, and 5% lands on the
wrong side of it, leaving 285 of 392 findings for the operator to wade through.

⚠️ And the shipped threshold was not honouring 5% anyway — on correct scores
0.906601 lost **8.3%** of real defects, not 5%. The gate has been costing more
than its own docstring claimed.

🔴 THE COST IS A DECISION; THE THRESHOLD IS A MEASUREMENT
---------------------------------------------------------
The score at which 5% of real defects fall above it can only be computed from
labels. It is therefore read from the trained model artifact, never hard-coded
here — a constant typed into this file would be a number that nobody measured,
sitting in a gate that decides what a customer sees. That is the exact shape the
`tnv` fabrication audit exists to catch.

**The shipped checkpoint carries one.** `artifact_rejector-0.3.0-candidate`
stores `suppression_threshold = 0.7343239124519392`, re-derived 2026-08-23 at
the 10% cost on the n=392 uniform random holdout, with fresh scores. A
checkpoint without one still ships the gate INERT — suppressing nothing and
saying so, at load and in the coverage statement — which is the correct
behaviour when nobody has measured a cutoff for that model.

Failing closed matters more than usual here. The failure mode of a wrong
threshold is invisible: suppressed findings are not shown to anyone, so a gate
that is too aggressive looks exactly like a clean site.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

#: The accepted fraction of real defects the gate may withhold. An owner
#: decision (2026-08-19, re-decided 2026-08-23), not a tunable — changing it
#: changes what a customer is told about their site, and needs the same held-out
#: measurement that set it. See THE OWNER DECISION above for why it moved.
SUPPRESSION_REAL_DEFECT_COST: float = 0.10

#: Key the trained model artifact must carry for the gate to operate.
THRESHOLD_KEY: str = "suppression_threshold"

_warned_no_threshold = False


def suppression_threshold() -> Optional[float]:
    """The artifact score at or above which a finding is withheld, or None.

    None means "no measured threshold exists", which this module treats as
    "suppress nothing" rather than as a default value. Never raises: a broken
    model file must not take down analysis of a flight.
    """
    global _warned_no_threshold
    try:
        from ml.inference.solar.thermal.detect import _get_artifact_rejector

        rej = _get_artifact_rejector()
    except Exception:  # noqa: BLE001 - a missing/broken model is not fatal here
        logger.exception("could not load the artifact rejector; suppression is OFF")
        return None

    if rej is None:
        return None

    value = getattr(rej, THRESHOLD_KEY, None)
    if value is None:
        if not _warned_no_threshold:
            _warned_no_threshold = True
            logger.warning(
                "ARTIFACT SUPPRESSION IS INERT - the rejector carries no %r, so "
                "every finding is delivered as before. The cost decision is %.0f%% "
                "of real defects; the threshold that implements it must be "
                "measured on a held-out random sample at training time and saved "
                "with the model.",
                THRESHOLD_KEY,
                SUPPRESSION_REAL_DEFECT_COST * 100,
            )
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        logger.warning("rejector %r is not a number (%r); suppression is OFF",
                       THRESHOLD_KEY, value)
        return None


def scoring_version() -> Optional[str]:
    """Version of the rejector currently loaded, or None."""
    try:
        from ml.inference.solar.thermal.detect import _get_artifact_rejector

        rej = _get_artifact_rejector()
    except Exception:  # noqa: BLE001
        return None
    return None if rej is None else getattr(rej, "model_version", None)


def is_suppressed(artifact_score: Optional[float], threshold: Optional[float]) -> bool:
    """True when this finding should be withheld as a probable artifact.

    Both None cases mean KEEP:

    * no threshold — the gate is inert (see module docstring);
    * no score — the rejector could not score this finding, and an unscored
      finding must never be read as "certainly an artifact". `None` coerced to a
      number is how a missing measurement becomes a verdict.
    """
    if threshold is None or artifact_score is None:
        return False
    return float(artifact_score) >= threshold


def count_suppressible(anomalies: list, scores: dict[str, Any]) -> Optional[int]:
    """How many of ``anomalies`` the gate WOULD withhold, without withholding any.

    🔴 WHY THIS EXISTS. `annotate` runs on the DELIVERED set only, and while the
    detector is `-candidate` that set is a handful of uniform-stack outages —
    the 2026-08-19 end-to-end run delivered 3 findings and stage-withheld 5,834,
    so the gate suppressed nothing and had processed 3 items in its life. On the
    day the detector earns `-prod` those 5,834 become deliverable and meet a gate
    that has never run at scale. That is a bad day to discover the operating
    point does not transfer.

    So the stage-withheld findings are SCORED and counted here, and the count
    goes in the coverage statement. Nothing is withheld twice and nothing is
    hidden: it is a measurement of what promotion would cost, available every
    run instead of once, in production, by surprise.

    Returns None when the gate is inert, which is different from 0 — "not
    measured" must not read as "nothing would be suppressed".
    """
    threshold = suppression_threshold()
    if threshold is None:
        return None
    return sum(
        1 for a in anomalies
        if is_suppressed(scores.get(getattr(a, "id", None)), threshold)
    )


def annotate(anomalies: list, scores: dict[str, Any]) -> tuple[list, list]:
    """Split ``anomalies`` into ``(kept, suppressed)`` by artifact score.

    ``scores`` maps anomaly id to the artifact score from the detection record;
    anomalies absent from it are kept, per :func:`is_suppressed`.
    """
    threshold = suppression_threshold()
    if threshold is None:
        return list(anomalies), []

    kept, suppressed = [], []
    for a in anomalies:
        score = scores.get(getattr(a, "id", None))
        (suppressed if is_suppressed(score, threshold) else kept).append(a)
    return kept, suppressed


def usable_scores(scores: dict[str, Any], versions: dict[str, Any]) -> dict[str, Any]:
    """Drop scores that a DIFFERENT rejector produced.

    🔴 A threshold is only valid for the model whose scores it was measured on.
    That pairing was enforced at training time and was NOT enforced at scoring
    time: `artifact_score` was persisted with no record of which rejector made
    it, so a record backfilled by an older model looked identical to a fresh one.

    Measured 2026-08-20: the same 4,286 monitor-tier detections gave a 42%
    suppression rate freshly scored and 20% from backfilled records. Same site,
    same detections, same threshold — a 22-point swing with nothing on the
    record to reveal it.

    An unattributed score (no version recorded) is also dropped. It predates the
    stamp, so it cannot be shown to match — and "probably fine" is not a basis
    for withholding a finding from a customer.
    """
    current = scoring_version()
    if current is None:
        return {}
    usable, dropped = {}, 0
    for key, score in scores.items():
        if versions.get(key) == current:
            usable[key] = score
        else:
            dropped += 1
    if dropped:
        logger.warning(
            "%d of %d artifact scores were produced by a different rejector than "
            "%s (or carry no version) and are being IGNORED for suppression. "
            "Re-run detect to rescore them.",
            dropped, len(scores), current,
        )
    return usable
