"""Operator verdicts reach the deliverable — D-BD3, decided 2026-08-25.

Until now an adjudication was a training label and **nothing else**.
`load_adjudications` had three consumers — the operator panel, the queue
summary, and `tnv.screening` — and nothing in `tnv.analyze`,
`tnv.production_loss` or the report path read a verdict.

🔴 **The consequence, measured on block 087:** the platform holds **42 operator
verdicts saying `bypass_diode`** while the deliverable classifies those same
modules as `warm_cell_monitor` / Low / `production_derate` 0.0 / *"not a work
order"*, at confidence 0.95 — and nothing anywhere shows the contradiction. 488
confirmed findings on that block have no effect on its deliverable.

That is not a threshold problem. A bypassed sub-string adds η·G ≈ 128 W/m², which
at h ≈ 20-30 W/m²K is **4.3-6.4 K** against a `SINGLE_CELL_DELTA_T_MIN_C` of
**10.0 K** — so a real fault of this class can *never* clear the single-cell floor
and will always be routed to the monitor tier by its magnitude. The only thing
that knows better is the human who looked at it. See
`docs/scoping/bypass-diode-band-2026-08-25.md`.

## What this module does, and what it deliberately does not

* `confirmed` + a `verdict_class` that differs from the model's → **reclassify**,
  taking class, severity, action and derate from the same
  `config/iec_thresholds.toml` entry the model would have used. What the model
  said is preserved on `model_class_slug`, never overwritten in place.
* `confirmed` with no `verdict_class`, or one that agrees → **stamped, unchanged**.
  The inspector confirmed it is real; they did not reclassify it.
* `rejected` → **withheld from the deliverable**, never deleted. Same posture as
  artifact suppression: a human saying "this is not a defect" is the strongest
  signal available, and it still has to be visible in the coverage statement
  rather than vanishing.
* `unsure` → stamped, unchanged. It is not a verdict.

⛔ **It does not invent a verdict for anything.** An unadjudicated finding is
untouched — absent is "nobody looked", never "the model was right".

## 🔴 The join is fragile BY CONSTRUCTION, so it is measured, not assumed

`SolarDetection.detection_id` is `field(default_factory=uuid4)`, so **re-running
detect mints new ids and orphans every adjudication**. A silent orphaned join
produces zero overrides, which is indistinguishable from "nobody has adjudicated
anything" — the failure path emitting the value that means "fine".

:class:`VerdictOverlay` therefore reports what it *loaded* alongside what it
*matched*, and :func:`apply_verdicts` logs at WARNING when it loaded verdicts and
matched none of them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

logger = logging.getLogger(__name__)

#: Classes the operator's picker offers that have no `[anomaly_classes]` entry,
#: and are therefore a no-op rather than vocabulary DRIFT.
#:
#: ⚠️ `anomaly_class_catalog` appends `unclassified` itself, so an operator
#: choosing it is using a value the platform handed them. Counting that as drift
#: would seed the only drift detector with a guaranteed false positive — and a
#: warning that always fires is a warning nobody reads.
KNOWN_NON_CONFIG_CLASSES: frozenset = frozenset({"unclassified"})

#: Verdicts that withhold a finding from the deliverable.
#:
#: Only ``rejected``. ``unsure`` deliberately does NOT withhold: an inspector who
#: could not tell has not said the finding is unreal, and treating hesitation as
#: rejection would quietly shrink the deliverable every time the imagery was hard
#: to read.
WITHHOLDING_VERDICTS: frozenset = frozenset({"rejected"})

#: Verdicts whose ``verdict_class`` may re-classify a finding. Only a positive
#: identification does — a rejection says what something is NOT.
RECLASSIFYING_VERDICTS: frozenset = frozenset({"confirmed"})


@dataclass
class VerdictOverlay:
    """What the overlay did. Every number here exists to make a silent no-op loud."""

    #: Adjudications present in the file, whatever they matched.
    loaded: int = 0
    #: Adjudications that joined to a classified anomaly by id.
    matched: int = 0
    #: Matched, verdict == confirmed.
    confirmed: int = 0
    #: Matched, verdict == rejected — withheld from the deliverable.
    rejected: int = 0
    #: Matched and the operator's class DIFFERED from the model's.
    reclassified: int = 0
    #: Confirmed, but into a Reject-severity class ("that IS a reflection").
    #: Withheld, not delivered — see `apply_verdicts`.
    rejected_as_artifact: int = 0
    #: Confirmed into a class the picker offers but the config does not define
    #: (`unclassified`). A no-op, and NOT vocabulary drift.
    no_config_class: int = 0
    #: `{model_class -> {verdict_class -> n}}`, so a systematic disagreement is
    #: visible rather than buried in a single total.
    reclassified_by_pair: dict = field(default_factory=dict)
    #: Verdict classes with no entry in iec_thresholds.toml. Counted, never
    #: silently skipped — an operator picking a class the config does not know
    #: is a vocabulary drift, not a no-op.
    unknown_verdict_classes: dict = field(default_factory=dict)

    @property
    def orphaned(self) -> bool:
        """Loaded verdicts, matched none. Almost certainly a re-run of detect."""
        return self.loaded > 0 and self.matched == 0

    def as_dict(self) -> dict:
        return {
            "loaded": self.loaded,
            "matched": self.matched,
            "confirmed": self.confirmed,
            "rejected": self.rejected,
            "reclassified": self.reclassified,
            "rejected_as_artifact": self.rejected_as_artifact,
            "no_config_class": self.no_config_class,
            "reclassified_by_pair": self.reclassified_by_pair,
            "unknown_verdict_classes": self.unknown_verdict_classes,
            "orphaned": self.orphaned,
        }


def apply_verdicts(
    classified: Sequence[Any],
    adjudications: dict,
    thresholds: dict,
) -> VerdictOverlay:
    """Stamp operator verdicts onto ``classified`` **in place**, and report.

    ``adjudications`` is ``{detection_id: {"verdict": ..., "verdict_class": ...}}``
    as written by ``tnv.review_queue.save_adjudications``.

    Mutates each matched anomaly's ``verdict`` / ``verdict_class``, and — for a
    ``confirmed`` verdict naming a different class — its ``class_slug``,
    ``class_name``, ``severity``, ``recommended_action``, ``production_derate``
    and ``priority``, recording the model's original class on
    ``model_class_slug``.

    Returns the :class:`VerdictOverlay` describing what happened. Never raises on
    a malformed record: a bad adjudication must not take down an analyse run.
    """
    from tnv.classify import severity_to_priority

    classes = (thresholds or {}).get("anomaly_classes", {}) or {}
    overlay = VerdictOverlay(loaded=len(adjudications or {}))
    if not adjudications:
        return overlay

    by_id = {a.id: a for a in classified}
    for did, rec in adjudications.items():
        anom = by_id.get(str(did))
        if anom is None or not isinstance(rec, dict):
            continue
        verdict = rec.get("verdict")
        if verdict is None:
            continue
        overlay.matched += 1
        anom.verdict = verdict
        # Already written per-decision by `review_queue.stamp_decision_times`,
        # and read by nothing until now. WHEN a human made the call belongs with
        # the finding their call reclassified, not only in a queue file that
        # nothing in the delivery chain opens. Absent on verdicts recorded
        # before that stamping shipped — absent, never invented.
        anom.verdict_decided_at_utc = rec.get("decided_at_utc")
        vclass = rec.get("verdict_class")
        anom.verdict_class = vclass

        if verdict in WITHHOLDING_VERDICTS:
            overlay.rejected += 1
            # 🔴 Withheld, NOT deleted. It stays in analysis/ and in the review
            # queue, and the coverage statement counts it under its own reason —
            # the same rule artifact suppression follows. A gate nobody can see
            # is a gate nobody can check.
            anom.withheld_from_deliverable = True
            continue

        if verdict in RECLASSIFYING_VERDICTS:
            overlay.confirmed += 1
            if not vclass or vclass == anom.class_slug:
                # Confirmed as real, not reclassified. Nothing to override.
                continue
            cfg = classes.get(vclass)
            if cfg is None and vclass in KNOWN_NON_CONFIG_CLASSES:
                overlay.no_config_class += 1
                continue
            if cfg is None:
                # ⚠️ Counted, never silently skipped. An operator picking a class
                # the config does not know means the two vocabularies have
                # drifted, and a drift that reads as a no-op is invisible.
                overlay.unknown_verdict_classes[vclass] = (
                    overlay.unknown_verdict_classes.get(vclass, 0) + 1
                )
                continue
            if str(cfg.get("severity", "")).lower() == "reject":
                # 🔴 "Confirmed — it IS a reflection" is a natural reading of the
                # picker, and `reflection_artifact` is labelled "(FALSE
                # POSITIVE)" with the action "Discard from punch-list". Treating
                # it as a reclassification would DELIVER a line item telling the
                # customer the finding is a false positive — and at P3, because
                # "Reject" is not in SEVERITY_TO_PRIORITY and the lookup falls
                # through, so it would not even look anomalous.
                #
                # A Reject-severity class is a statement that the thing is not a
                # defect. That is a rejection, whatever button produced it.
                overlay.rejected_as_artifact += 1
                anom.verdict_class = vclass
                anom.withheld_from_deliverable = True
                continue
            pair = overlay.reclassified_by_pair.setdefault(anom.class_slug, {})
            pair[vclass] = pair.get(vclass, 0) + 1
            overlay.reclassified += 1
            # The model's answer is PRESERVED, never overwritten in place: the
            # report shows both, and an audit has to be able to ask what the
            # detector said before a human touched it.
            anom.model_class_slug = anom.class_slug
            # 🔴 THE MODEL'S CONFIDENCE DOES NOT TRANSFER. 0.95 was
            # `_confidence_for`'s answer about the class the model chose; beside
            # the class a human chose it is a number computed for a different
            # question, and it reaches the XLSX, the GeoJSON, the KML and the
            # customer web app. `class_source` says where the class came from
            # instead — an inspector's judgement is not a probability.
            anom.confidence = None
            anom.class_source = "inspector"
            anom.class_slug = vclass
            anom.class_name = cfg["label"]
            anom.severity = cfg["severity"]
            anom.recommended_action = cfg["default_action"]
            anom.production_derate = float(cfg["production_derate"])
            anom.priority = severity_to_priority(cfg["severity"])

    _log(overlay)
    return overlay


def _log(overlay: VerdictOverlay) -> None:
    if overlay.orphaned:
        # 🔴 THE FAILURE THAT LOOKS LIKE SUCCESS. `detection_id` is a uuid4 minted
        # per detect run, so a re-run orphans every adjudication and this
        # function then quietly changes nothing — identical output to a site
        # nobody has ever reviewed.
        logger.warning(
            "%d adjudication(s) were loaded and NONE of them matched a "
            "classified anomaly. detection_id is minted fresh by every detect "
            "run, so this is most likely an orphaned join rather than an "
            "unreviewed site. The deliverable is being built with NO operator "
            "input.",
            overlay.loaded,
        )
        return
    if overlay.matched:
        logger.info(
            "operator verdicts applied: %d/%d matched (%d confirmed, %d rejected "
            "and withheld, %d reclassified)",
            overlay.matched, overlay.loaded, overlay.confirmed,
            overlay.rejected, overlay.reclassified,
        )
    if overlay.unknown_verdict_classes:
        logger.warning(
            "verdict class(es) with no entry in iec_thresholds.toml, so no "
            "reclassification was applied: %s. The operator's vocabulary and "
            "the config have drifted.",
            dict(overlay.unknown_verdict_classes),
        )


def load_site_adjudications(site_dir) -> dict:
    """Adjudications for ``site_dir``, or ``{}`` when the site has none.

    Thin wrapper over ``tnv.review_queue.load_adjudications`` so `tnv.analyze`
    does not have to import the queue module for one call, and so a missing or
    unreadable file is an empty overlay rather than a failed analyse run.
    """
    try:
        from tnv.review_queue import load_adjudications

        return load_adjudications(site_dir) or {}
    except Exception:  # noqa: BLE001 — a review file must never break analyse
        logger.warning(
            "could not read adjudications for %s; the deliverable is being "
            "built with NO operator input", site_dir, exc_info=True,
        )
        return {}


__all__ = [
    "KNOWN_NON_CONFIG_CLASSES",
    "RECLASSIFYING_VERDICTS",
    "WITHHOLDING_VERDICTS",
    "VerdictOverlay",
    "apply_verdicts",
    "load_site_adjudications",
]
