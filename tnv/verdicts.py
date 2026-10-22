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

## 🔑 The rule: a verdict sets the WORK ORDER, not the MONEY

A human owns **what it is**. The measurement owns **how bad it is**. So a verdict
moves `class_slug`, `class_name` and `recommended_action` — what a technician is
dispatched to do — and leaves `severity`, `priority` and `production_derate` on
the ΔT the camera measured.

An earlier build of this module lifted the whole config row. Two measured
reasons it was rebuilt, either sufficient:

* **It moved a severity THRESHOLD by a dropdown pick.** A 4.72 K anomaly
  reclassified to `single_cell_hotspot` became Medium-High / P1 / *"Schedule
  module replacement"* — against that class's own 20-50 K band and the 10 K IEC
  single-cell floor. 50 of the 50 upgrades on block 087 sit OUTSIDE their new
  class's band.
* **It priced a SAMPLE as a census.** All 42 diode labels came from ONE 200-item
  queue sampling a 4,286-item tier. Pricing those 42 understates by ~21x if the
  labels are right, and — worse — makes the dollar figure a claim about how many
  crops someone looked at. Review 400 next time and the site's "loss" doubles
  with nothing changing on the ground. `tnv.screening`'s D-SP2 gate exists to
  stop exactly that; this must not reintroduce it by another door.

## What this module does, and what it deliberately does not

* `confirmed` + a `verdict_class` that differs from the model's → **reclassify
  the work order only**, taking class, label and action from the same
  `config/iec_thresholds.toml` entry. What the model said is preserved on
  `model_class_slug`, never overwritten in place, and `confidence` is CLEARED —
  the model's probability was computed for the class the model chose.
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

from tnv.verify_on_site import verified_action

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
    #: Adjudications that joined to a classified anomaly, by either key.
    matched: int = 0
    #: Of those, how many needed the `module_id` fallback because their
    #: `detection_id` no longer exists. On any run that re-ran detect this is
    #: essentially all of them; on a bare re-analyse it is zero.
    matched_by_module_id: int = 0
    #: Module ids appearing more than once in one run, and therefore unusable as
    #: a fallback key. Counted so "the fallback found nothing" is
    #: distinguishable from "the fallback had nothing safe to match against".
    ambiguous_module_ids: int = 0
    #: Adjudications whose `module_id` DID find an anomaly, but which were
    #: recorded against a different crop grid and were therefore refused.
    #: A `module_id` is `r{row}m{index_in_row}` — a position in a grid — so
    #: across a re-keying it names DIFFERENT GLASS. Counted, never silent:
    #: a refused join and an absent one must not look the same.
    skipped_stale_grid: int = 0

    #: Verdicts joined across a DECLARED content-only grid transition,
    #: each individually proven unaffected. A subset of
    #: `matched_by_module_id`, reported separately because it rests on a
    #: stamp made earlier rather than on the versions agreeing now.
    carried_across_grid: int = 0
    #: Joins admitted with NO grid check possible, because neither the
    #: adjudication nor the anomaly records a `crop_grid_version`. These joined;
    #: the count exists so that is visible. 🔴 Measured 2026-08-30 on block 087
    #: this is 100% of the corpus — the guard has never once been exercised on
    #: real data, and "no verdicts were refused" was reading as "the grids
    #: agree" when it meant "nobody asked".
    #:
    #: ⚠️ THE 2026-08-30 DIAGNOSIS WAS WRONG, AND THE WRONG DIAGNOSIS KEPT IT
    #: ALIVE. This was blamed on detections predating the 2026-08-28 stamp, with
    #: the remedy "re-running detect will stamp them". Detect re-ran on
    #: 2026-08-31, after the stamp shipped, and `raw_anomalies.json` and
    #: `anomalies.json` were STILL all-`None` on 9,131 records while
    #: `solar_detections.json` carried the stamp on every one. The real loss was
    #: `SolarDetection.to_raw_anomaly()` never passing the field — one layer
    #: above the code that writes the file, and above where anyone was looking.
    #: Fixed 2026-09-01. 🔑 A plausible cause that predicts a remedy is the most
    #: expensive kind of wrong: it stops the search.
    ungated_grid: int = 0
    #: True when EVERY loaded verdict was refused for a grid mismatch. Not a
    #: nicety: `matched = 0` is what a site with no adjudications looks like, so
    #: without this a correct wholesale refusal is indistinguishable from an
    #: empty review queue — a correct refusal reading as "nothing to report" is
    #: the failure path emitting the value that means fine.
    stale_grid_wholesale: bool = False
    #: Matched, verdict == confirmed.
    confirmed: int = 0
    #: Matched, verdict == rejected — withheld from the deliverable.
    rejected: int = 0
    #: `{rejection_reason -> n}`. The coverage statement quotes this to the
    #: customer, so "585 bare ground, 156 solar glint, 26 crop-edge artifact" is
    #: a sentence the report can actually make — the most credibility-building
    #: line available to this deliverable, and it costs nothing.
    #:
    #: ⚠️ `None` is its own key. A rejection with no reason is a suppression
    #: nobody has to justify, and it must be visible as that rather than folded
    #: into the reasoned ones.
    rejected_by_reason: dict = field(default_factory=dict)
    #: Matched and the operator's class DIFFERED from the model's.
    reclassified: int = 0
    #: Confirmed, but into a Reject-severity class ("that IS a reflection").
    #: Withheld, not delivered — see `apply_verdicts`.
    rejected_as_artifact: int = 0
    #: Confirmed into a class the picker offers but the config does not define
    #: (`unclassified`). A no-op, and NOT vocabulary drift.
    no_config_class: int = 0
    #: Matched, verdict == unsure. Neither withheld nor reclassified — but
    #: counted, so `matched` closes.
    unsure: int = 0
    #: A verdict string that is none of confirmed/rejected/unsure. Stamped on the
    #: record but acted on by nothing. 🔑 Without this counter `matched` does not
    #: equal the sum of its parts, and a typo'd verdict is invisible.
    unrecognised: int = 0
    #: Confirmed into a `severity == "Reject"` class — "yes, it IS a reflection".
    #: Withheld, and counted separately because the substance is a rejection
    #: while the button was a confirmation.
    ambiguous_reject_confirmations: int = 0
    #: Reclassified into a class whose OWN dT band excludes this finding.
    #: Measured 50 of 50 on block 087 — that is one finding about the band or
    #: about the vocabulary, not fifty mistakes. Settled by D-BD1.
    reclassified_out_of_band: int = 0
    #: `{model_class -> {verdict_class -> n}}`, so a systematic disagreement is
    #: visible rather than buried in a single total.
    reclassified_by_pair: dict = field(default_factory=dict)
    #: Verdict classes with no entry in iec_thresholds.toml. Counted, never
    #: silently skipped — an operator picking a class the config does not know
    #: is a vocabulary drift, not a no-op.
    unknown_verdict_classes: dict = field(default_factory=dict)
    #: 🔴 LOADED, AND ATTACHED TO NOTHING. Neither `detection_id` nor
    #: `module_id` found an anomaly, so the verdict was dropped. Measured on
    #: block 087 the day this counter was added: **171 of 1,532 (11.2%)** —
    #: 64 confirmed, 99 rejections, 5 unsure, 3 carrying no module_id at all.
    #:
    #: The 5 stale-grid refusals beside it got a nine-line ERROR-grade warning.
    #: These 171 got a bare `continue`. The cause is structural: the
    #: adjudication file accumulates forever while the detection set is
    #: regenerated by every `tnv run`, so a module the detector stops firing on
    #: takes its human verdict out of the world with it.
    unjoined: int = 0
    #: Of `unjoined`, those a human had CONFIRMED. The subset that costs a
    #: customer a finding rather than costing us a rejection.
    unjoined_confirmed: int = 0
    #: Joined, but the record carries no `verdict` key at all. Its own bucket
    #: so `accounted_for` closes rather than being satisfied by silence.
    missing_verdict: int = 0
    #: Not a dict. `loaded` is `len(adjudications)`, so these have to land
    #: somewhere or the closure check below can never balance.
    malformed: int = 0

    @property
    def accounted_for(self) -> bool:
        """Every matched verdict landed in exactly one outcome bucket.

        🔑 An anti-vacuity check on this dataclass's own arithmetic. If a new
        verdict value is added and nothing counts it, `matched` silently exceeds
        the parts and every ratio computed from this overlay is wrong.

        🔴 AND IT USED TO BE VACUOUS AGAINST THE ONLY LEAK THAT EXISTED. This
        checked that `matched` equals the sum of its buckets and never asked
        whether `loaded` closes — so on block 087 it returned **True** while
        171 of 1,532 verdicts (11.2%) were being dropped before they could be
        matched at all. An anti-vacuity check that cannot see the vacuum.

        The second clause is the fix: everything LOADED must land in exactly
        one of matched / stale-grid / unjoined / missing-verdict.
        """
        parts_of_matched = (
            self.confirmed + self.rejected + self.unsure + self.unrecognised
        )
        parts_of_loaded = (
            self.matched + self.skipped_stale_grid + self.unjoined
            + self.missing_verdict + self.malformed
        )
        return (self.matched == parts_of_matched
                and self.loaded == parts_of_loaded)

    @property
    def orphaned(self) -> bool:
        """Loaded verdicts, matched none. Almost certainly a re-run of detect."""
        return self.loaded > 0 and self.matched == 0

    def as_dict(self) -> dict:
        return {
            "loaded": self.loaded,
            "matched": self.matched,
            "matched_by_module_id": self.matched_by_module_id,
            "ambiguous_module_ids": self.ambiguous_module_ids,
            "skipped_stale_grid": self.skipped_stale_grid,
            "ungated_grid": self.ungated_grid,
            "stale_grid_wholesale": self.stale_grid_wholesale,
            "confirmed": self.confirmed,
            "rejected": self.rejected,
            "rejected_by_reason": {str(k): v
                                   for k, v in self.rejected_by_reason.items()},
            "reclassified": self.reclassified,
            "rejected_as_artifact": self.rejected_as_artifact,
            "no_config_class": self.no_config_class,
            "unsure": self.unsure,
            "unrecognised": self.unrecognised,
            "ambiguous_reject_confirmations": self.ambiguous_reject_confirmations,
            "reclassified_out_of_band": self.reclassified_out_of_band,
            "accounted_for": self.accounted_for,
            "reclassified_by_pair": self.reclassified_by_pair,
            "unknown_verdict_classes": self.unknown_verdict_classes,
            "orphaned": self.orphaned,
        }


#: The grid algorithm in force before `crop_grid_version` was stamped. An
#: unstamped record was produced by it, so "absent" resolves HERE rather than
#: matching whatever is running — treating absent as a match is the failure path
#: emitting the value that means "fine", and it would let every pre-existing
#: label survive the exact change this guard exists to catch.
_PRE_VERSIONING_ALGORITHM = "1.0.0"


def _grid_algorithm(version: "str | None") -> "str | None":
    """``"1.0.0"`` from ``"cropgrid-1.0.0+dims:1.130x2.280"``; None if absent."""
    if not version:
        return None
    head = str(version).split("+", 1)[0]
    return head.split("-", 1)[1] if "-" in head else None


#: Grid-version transitions that changed a crop's CONTENT but not which module
#: it names. Keyed ``(from_semver, to_semver)`` -> the reason.
#:
#: 🔴 **THIS TABLE IS THE ONLY WAY A VERDICT CROSSES A GRID VERSION, AND IT
#: FAILS CLOSED.** A transition not listed here refuses, so a future bump is
#: refused until somebody adds it deliberately with evidence. That is the point:
#: the semver alone cannot say whether a bump moved `index_in_row` (identity,
#: never carryable) or only what the crop shows (content, carryable for the
#: subset proven unaffected).
#:
#: ⚠️ A listed transition is NOT a blanket pass. It only makes an adjudication
#: ELIGIBLE; the adjudication must also carry
#: ``content_invariant_through == to_semver``, stamped by
#: ``scripts/stamp_content_invariant_adjudications.py`` while the OLD detections
#: were still on disk. Without that stamp it still refuses.
CONTENT_ONLY_GRID_TRANSITIONS: dict = {
    ("1.1.0", "1.2.0"):
        "MODULE_CROP_DEPTH_INSET_FRAC 0.06 -> 0.09. #728 measured module count "
        "and module_key BIT-IDENTICAL at 0.12 / 0.06 / 0.00, so the inset "
        "cannot re-point a label; it changes only the crop's depth extent.",
}


def _content_only_transition(recorded: "str | None",
                             current: "str | None") -> "str | None":
    """The target semver when this pair is a declared content-only transition."""
    a, b = _grid_algorithm(recorded), _grid_algorithm(current)
    if not a or not b or a == b:
        return None
    return b if (a, b) in CONTENT_ONLY_GRID_TRANSITIONS else None


def _grid_tail(version: "str | None") -> str:
    """Everything after the semver -- dims, gsd, gap. An IDENTITY change."""
    return str(version).split("+", 1)[1] if version and "+" in str(version) else ""


def may_carry_across_grid(recorded: "str | None", current: "str | None",
                          adjudication: dict) -> bool:
    """May this verdict be carried across a grid version change?

    Three conditions, all required:

    1. the semver pair is a **declared** content-only transition;
    2. everything after the semver -- ``dims``, ``gsd``, ``gap`` -- is
       **identical**, because those move which module gets ``index_in_row`` and
       no content argument survives an identity change;
    3. the adjudication carries ``content_invariant_through`` naming exactly
       this target semver, i.e. it was PROVEN unaffected while the evidence
       still existed.

    🔑 Condition 3 is the one that cannot be reconstructed later. The proof is
    the defect's recorded ``defect_bbox_crop_px`` lying wholly inside the new
    crop's retained band, and a detect re-run overwrites the box it was computed
    from. Same window the module_id backfill has, for the same reason.
    """
    target = _content_only_transition(recorded, current)
    if target is None:
        return False
    if _grid_tail(recorded) != _grid_tail(current):
        return False
    return str(adjudication.get("content_invariant_through") or "") == target


def _same_crop_grid(recorded: "str | None", current: "str | None") -> bool:
    """Whether a verdict's grid and an anomaly's grid are the same grid.

    ⚠️ When exactly one side is absent this compares only the ALGORITHM half, so
    a pre-versioning record is assumed to share the running site's dimensions.
    That is an approximation, and the backfill migration
    (`scripts/backfill_adjudication_module_ids.py`) is what removes it: once a
    site's adjudications are stamped, both sides are exact.
    """
    if recorded == current:
        return True
    if recorded is None or current is None:
        known = current if recorded is None else recorded
        return _grid_algorithm(known) == _PRE_VERSIONING_ALGORITHM
    return False


#: The outcomes of asking whether a verdict may join a given run's grid.
#: :data:`GRID_JOIN_UNGATED` is the fourth and least comfortable one: BOTH sides
#: are unstamped, so the question cannot be answered and the join proceeds
#: unchecked. It joins exactly as ``SAME`` does — it is reported separately so
#: that "the grids agree" and "nobody recorded a grid" stop looking identical.
GRID_JOIN_SAME = "same"
GRID_JOIN_CARRY = "carry"
GRID_JOIN_STALE = "stale"
GRID_JOIN_UNGATED = "ungated"


def grid_join_decision(recorded: "str | None", current: "str | None",
                       adjudication: dict) -> str:
    """May this verdict join THIS run's grid? **The one place that decides.**

    Returns one of :data:`GRID_JOIN_SAME`, :data:`GRID_JOIN_CARRY`,
    :data:`GRID_JOIN_STALE`, :data:`GRID_JOIN_UNGATED`. The first three JOIN;
    only ``STALE`` refuses.

    Extracted 2026-08-30 because a second caller (`tnv.screening`) needed the
    same rule and was about to grow its own copy. One quantity derived in two
    places drifts, and here the drift would be silent: a screening export
    admitting a join the analyse path refuses would put a verdict on the wrong
    glass in the one document whose entire claim is that a human stood behind
    every line.

    🔴 **``UNGATED`` is not a curiosity — measured 2026-08-30 it is the WHOLE of
    the only real corpus.** Block 087 was detected on 2026-08-12, before
    ``crop_grid_version`` was stamped, so all 5,837 detections and all 1,427
    adjudications carry ``None``. ``_same_crop_grid(None, None)`` is ``True``,
    so every join is admitted and the guard cannot fail. A check that cannot
    fail is not a check, and it had been reporting success for exactly that
    reason.
    """
    if not recorded and not current:
        return GRID_JOIN_UNGATED
    if _same_crop_grid(recorded, current):
        return GRID_JOIN_SAME
    if may_carry_across_grid(recorded, current, adjudication):
        return GRID_JOIN_CARRY
    return GRID_JOIN_STALE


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
    ``class_name`` and ``recommended_action``, recording the model's original
    class on ``model_class_slug``.

    ⛔ **It does NOT move ``severity``, ``priority`` or ``production_derate``.**
    Those stay on the ΔT the camera measured — the rule this module exists to
    enforce, stated at the call site as *"the work order, not the money"*.

    ⚠️ This paragraph said the opposite until 2026-08-27: it listed ``severity``
    and ``production_derate`` among the fields a verdict mutates, which is the
    behaviour the D-BD3 REBUILD removed. That build let an operator's dropdown
    move a severity threshold — a 4.72 K anomaly reclassified to
    ``single_cell_hotspot`` became Medium-High / P1 / *"Schedule module
    replacement"*, against that class's own 20-50 K band. The code was fixed and
    the docstring was not, so the file has been describing the defect it was
    rebuilt to remove.

    Returns the :class:`VerdictOverlay` describing what happened. Never raises on
    a malformed record: a bad adjudication must not take down an analyse run.
    """
    classes = (thresholds or {}).get("anomaly_classes", {}) or {}
    overlay = VerdictOverlay(loaded=len(adjudications or {}))
    if not adjudications:
        return overlay

    by_id = {a.id: a for a in classified}
    # 🔴 THE FALLBACK THAT MAKES THIS FEATURE WORK AT ALL.
    #
    # `detection_id` is `uuid4`, minted fresh by every detect run — and `tnv
    # run`, the GUI Process worker and `full_pipeline_worker` ALL re-run detect
    # immediately before analyse. Measured on a 60-frame re-run of block 087:
    # **0 of 102** detection ids survived; **101 of 101** `module_id`s did.
    # Without this the overlay is a no-op in every one-click flow and only works
    # from a bare `python -m tnv.analyze`.
    #
    # ⚠️ Built only from anomalies that HAVE a module id, and only when it is
    # unique within the run. A duplicate would let one verdict attach to the
    # wrong observation of the same module, which is worse than not matching:
    # a mis-joined verdict is a wrong class on a real finding, silently.
    seen: dict = {}
    for a in classified:
        mid = getattr(a, "module_id", None)
        if mid:
            seen[mid] = None if mid in seen else a
    by_module = {k: v for k, v in seen.items() if v is not None}
    overlay.ambiguous_module_ids = sum(1 for v in seen.values() if v is None)

    for did, rec in adjudications.items():
        if not isinstance(rec, dict):
            overlay.malformed += 1
            continue
        # ⛔ `skipped_stale_grid` is incremented for a REFUSED join and then
        # falls through to the same `anom is None` as a join that was never
        # attempted. Without this flag the stale entries would be counted
        # twice -- once as refused, once as unjoined -- and `accounted_for`
        # would then fail on correct data, which is the fastest way to get a
        # closure check deleted.
        refused_stale = False
        anom = by_id.get(str(did))
        if anom is None:
            mid = rec.get("module_id")
            if mid:
                cand = by_module.get(str(mid))
                if cand is not None:
                    # 🔴 The fallback keys on a GRID POSITION. Across a grid
                    # re-key the same string names different glass, and a
                    # mis-joined verdict is a wrong class on a real finding,
                    # silently — strictly worse than not matching.
                    _rec_gv = rec.get("crop_grid_version")
                    _cur_gv = getattr(cand, "crop_grid_version", None)
                    _decision = grid_join_decision(_rec_gv, _cur_gv, rec)
                    if _decision in (GRID_JOIN_SAME, GRID_JOIN_UNGATED):
                        anom = cand
                        overlay.matched_by_module_id += 1
                        if _decision == GRID_JOIN_UNGATED:
                            # Neither side records a grid, so this join was
                            # never actually checked. See `grid_join_decision`.
                            overlay.ungated_grid += 1
                    elif _decision == GRID_JOIN_CARRY:
                        # A DECLARED content-only transition, identical dims/gsd/
                        # gap, and this verdict was PROVEN unaffected while the
                        # old crop boxes still existed. Counted separately: a
                        # carried verdict is a weaker claim than a matched one
                        # and must never be invisible inside `matched`.
                        anom = cand
                        overlay.matched_by_module_id += 1
                        overlay.carried_across_grid += 1
                    else:
                        overlay.skipped_stale_grid += 1
                        refused_stale = True
        if anom is None and refused_stale:
            continue
        if anom is None:
            # 🔴 COUNTED, not dropped. `skipped_stale_grid` is incremented
            # above for a REFUSED join; reaching here means there was nothing
            # to refuse — no `detection_id` match and no `module_id` in the
            # current anomaly set. See `VerdictOverlay.unjoined`.
            overlay.unjoined += 1
            if rec.get("verdict") == "confirmed":
                overlay.unjoined_confirmed += 1
            continue
        verdict = rec.get("verdict")
        if verdict is None:
            overlay.missing_verdict += 1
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

        if verdict == "unsure":
            # Hesitation is not refutation. An inspector who could not tell has
            # NOT said the finding is unreal, and rejecting on hesitation would
            # shrink the deliverable exactly when the imagery is hard to read —
            # a self-concealing bias. Stamped so the report can flag it for
            # field verification; not withheld.
            overlay.unsure += 1
            continue
        if verdict not in WITHHOLDING_VERDICTS and verdict not in RECLASSIFYING_VERDICTS:
            overlay.unrecognised += 1
            continue
        if verdict in WITHHOLDING_VERDICTS:
            overlay.rejected += 1
            reason = rec.get("rejection_reason")
            overlay.rejected_by_reason[reason] = (
                overlay.rejected_by_reason.get(reason, 0) + 1
            )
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
                # POSITIVE)" with the action "Discard from punch-list". Measured
                # on block 087: all 18 such records score >= 0.5 on the artifact
                # rejector and 44% score exactly 1.0 — MORE artifact-like than
                # the explicit `rejected/reflection` group. The substance is a
                # rejection; only the button was wrong.
                #
                # ⛔ This is a REFUSAL TO ACT on an input the platform cannot
                # interpret, not a semantic rule. The real fix is to remove
                # `reflection_artifact` from the operator's confirm-class picker
                # and re-adjudicate those 18 as `rejected/reflection`.
                overlay.ambiguous_reject_confirmations += 1
                anom.withheld_from_deliverable = True
                continue

            # 🔑 THE WORK ORDER, NOT THE MONEY.
            #
            # A human owns WHAT IT IS. The measurement owns HOW BAD IT IS. So a
            # verdict moves `class_slug`, `class_name` and `recommended_action`
            # — what a technician is dispatched to do — and leaves `severity`,
            # `priority` and `production_derate` on the ΔT the camera measured.
            #
            # 🔴 Lifting the whole config row instead moves a SEVERITY THRESHOLD
            # by a dropdown pick. Measured: a 4.72 K anomaly reclassified to
            # `single_cell_hotspot` became Medium-High / P1 / "Schedule module
            # replacement" — against that class's own 20-50 K band and the 10 K
            # IEC single-cell floor. 50 of the 50 upgrades on block 087 sit
            # OUTSIDE their new class's band.
            #
            # 🔴 And it kept `production_derate` off the money path for a second
            # reason: all 42 diode labels came from ONE 200-item sample of a
            # 4,286-item tier, so pricing them as a census is a claim about how
            # many crops someone looked at. `tnv.screening`'s D-SP2 gate exists
            # to stop exactly that; this must not reintroduce it by another door.
            if not (cfg["delta_t_c_min"] <= anom.delta_t_c <= cfg["delta_t_c_max"]):
                overlay.reclassified_out_of_band += 1
            pair = overlay.reclassified_by_pair.setdefault(anom.class_slug, {})
            pair[vclass] = pair.get(vclass, 0) + 1
            overlay.reclassified += 1
            # The model's answer is PRESERVED, never overwritten in place: an
            # audit has to be able to ask what the detector said before a human
            # touched it, and the queue must not feed an inspector their own
            # prior answer back as the model's.
            anom.model_class_slug = anom.class_slug
            anom.class_slug = vclass
            anom.class_name = cfg["label"]
            # The inspector's class, its action — as a verification when the
            # ΔT sits below that class's floor (7.8 K against a 15 K diode
            # floor: "Verify on site; if confirmed: …"), the words #896 put
            # on the screening bundle; the report, the portal, the CMMS and
            # SaaS exports and the punch list read this field.
            anom.recommended_action = verified_action(
                cfg["default_action"], vclass, anom.delta_t_c, floor=cfg.get("delta_t_c_min"))
            anom.class_source = "inspector"
            # 🔴 The model's confidence does NOT transfer. 0.95 was
            # `_confidence_for`'s answer about the class the MODEL chose; beside
            # a human's class it is a number computed for a different question,
            # and it reaches the XLSX, the GeoJSON, the KML and the customer web
            # app. The platform has no calibrated confidence for a human
            # judgement, so it states none.
            anom.confidence = None

    # 🔴 LOUD, because a correct refusal and an empty review queue look
    # identical downstream. `matched = 0` is exactly what a site nobody has
    # adjudicated produces, and the count alone lands as an integer inside
    # summary["operator_verdicts"] where no operator will read it.
    if overlay.skipped_stale_grid:
        overlay.stale_grid_wholesale = (
            overlay.matched == 0 and overlay.skipped_stale_grid == overlay.loaded
        )
        how = logger.error if overlay.stale_grid_wholesale else logger.warning
        how(
            "%d of %d operator verdict(s) were REFUSED: their recorded crop "
            "grid is not this run's, and module_id is a position in a grid so "
            "the same key names different modules across a re-key.%s "
            "⚠️ REFUSED IS THE SAFE DIRECTION -- the label is ABSENT from the "
            "deliverable, not attached to the wrong glass. "
            "REMEDY depends on which case this is. A verdict recorded with NO "
            "version is the common one and the backfill will NOT help it "
            "(it only fills a MISSING module_id, so it reports 0 stamped and "
            "changes nothing); recover those by POSITION with "
            "scripts/rekey_adjudications_to_new_grid.py --apply, which re-maps "
            "the frame-space polygon that did not move. Only where both "
            "versions are present and DIFFER must the verdicts be "
            "RE-ADJUDICATED.",
            overlay.skipped_stale_grid, overlay.loaded,
            " EVERY verdict was refused - this deliverable carries NO operator "
            "judgements at all." if overlay.stale_grid_wholesale else "",
        )

    _log(overlay)
    return overlay


def _log(overlay: VerdictOverlay) -> None:
    # ⛔ THESE COME FIRST, BEFORE THE `orphaned` EARLY RETURN. A fully orphaned
    # site is precisely the case where the most verdicts are lost, and routing
    # the leak detail after a `return` would have hidden it exactly there.
    # Caught by the test for this change rather than by reading.
    if overlay.unjoined:
        # 🔴 THE LARGEST LEAK, AND THE ONE WITH NO MESSAGE AT ALL. The five
        # stale-grid refusals immediately below get a nine-line ERROR-grade
        # warning; on block 087 these 171 got a bare `continue`. The asymmetry
        # was not a judgement about severity -- nobody had counted them.
        logger.warning(
            "%d of %d adjudication(s) attached to NOTHING: neither their "
            "detection_id nor their module_id exists in this run's anomaly "
            "set, so the human's decision was dropped. %d of them were "
            "CONFIRMED findings -- work a person stood behind that is now in "
            "no deliverable and no count. The adjudication file accumulates "
            "across runs while the anomaly set is regenerated by every detect, "
            "so this grows silently every time the detector stops firing "
            "somewhere a fault was confirmed. Re-adjudicate, or investigate "
            "why detect no longer sees those modules.",
            overlay.unjoined, overlay.loaded, overlay.unjoined_confirmed,
        )
    if overlay.missing_verdict:
        logger.warning(
            "%d adjudication record(s) carry no `verdict` key and were "
            "skipped. An adjudication with no verdict is a malformed record, "
            "not an abstention.",
            overlay.missing_verdict,
        )
    if overlay.malformed:
        logger.warning(
            "%d adjudication record(s) are not objects and were skipped.",
            overlay.malformed,
        )
    if not overlay.accounted_for:
        # ⛔ THE CLOSURE CHECK, SAID OUT LOUD. This property returned True on
        # block 087 while 11.2% of verdicts leaked, because it only checked
        # that `matched` equalled its own parts and never that `loaded` closed.
        # Nothing consulted it at runtime either -- it was an invariant with no
        # alarm attached.
        logger.warning(
            "verdict accounting does not close: loaded=%d but "
            "matched=%d + stale=%d + unjoined=%d + no-verdict=%d + "
            "malformed=%d. Some verdicts are being dropped by a path with no "
            "counter, which is exactly the defect this check exists to catch.",
            overlay.loaded, overlay.matched, overlay.skipped_stale_grid,
            overlay.unjoined, overlay.missing_verdict, overlay.malformed,
        )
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
    if overlay.ungated_grid:
        # 🔴 NOT a pass. The grid guard exists to stop a verdict landing on
        # different glass after a re-key, and on these joins it was never able
        # to run: neither side records a `crop_grid_version`. Silence here used
        # to be indistinguishable from the guard checking and approving.
        logger.warning(
            "%d of %d verdict join(s) were admitted WITHOUT a crop-grid check: "
            "neither the adjudication nor the anomaly records a "
            "crop_grid_version, so the guard had nothing to compare. This is "
            "not the guard passing - it is the guard being unable to run. "
            "Re-running detect alone does NOT fix this: until 2026-09-01 the "
            "stamp was lost projecting SolarDetection -> RawAnomaly, so "
            "solar_detections.json carried it while raw_anomalies.json and "
            "anomalies.json did not. Detections written before that fix stay "
            "unstamped on the ADJUDICATION side too, and those verdicts will "
            "be REFUSED once both sides carry a grid.",
            overlay.ungated_grid, overlay.loaded,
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
    from pathlib import Path

    try:
        from tnv.review_queue import load_adjudications

        loaded = load_adjudications(site_dir) or {}
    except Exception:  # noqa: BLE001 — a review file must never break analyse
        logger.warning(
            "could not read adjudications for %s; the deliverable is being "
            "built with NO operator input", site_dir, exc_info=True,
        )
        return {}

    # 🔴 THE SILENT PATH. `load_adjudications` reads through `_read_json`, which
    # swallows OSError / JSONDecodeError / ValueError and returns None. So a
    # CORRUPT or unreadable adjudications file yields `{}` with no log at any
    # level — byte-identical to a site nobody has ever reviewed. The `except`
    # above only ever catches an ImportError.
    #
    # A file that EXISTS and parses to nothing is the one case that cannot be
    # innocent, so it is the one case that gets a warning.
    if not loaded:
        path = Path(site_dir) / "review_queue" / "adjudications.json"
        if path.is_file() and path.stat().st_size > 0:
            logger.warning(
                "%s exists (%d bytes) but yielded no adjudications. It is most "
                "likely unreadable or malformed. The deliverable is being built "
                "with NO operator input, which is indistinguishable in every "
                "other output from a site nobody has reviewed.",
                path, path.stat().st_size,
            )
    return loaded


__all__ = [
    "GRID_JOIN_CARRY",
    "GRID_JOIN_SAME",
    "GRID_JOIN_STALE",
    "GRID_JOIN_UNGATED",
    "KNOWN_NON_CONFIG_CLASSES",
    "RECLASSIFYING_VERDICTS",
    "WITHHOLDING_VERDICTS",
    "VerdictOverlay",
    "apply_verdicts",
    "grid_join_decision",
    "load_site_adjudications",
]
