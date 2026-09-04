"""What counts as the holdout, in ONE place, because two answers would drift.

🔴 THE MISTAKE THIS MODULE EXISTS TO STOP, and I made it on
2026-09-04 within an hour of redrawing the holdout to fix a different version
of it.

A uniform random draw of 600 was written to disk. 112 of those members already
carried a verdict, scattered through the draw order (positions 13, 14, 21, 33
… 595). The trainer withheld those 112, scored them, printed
``held-out n=114  AUC 0.855`` and derived a suppression threshold from them.

**That subset is not a random sample of anything the model will meet.** It is
``draw ∩ already-labelled``, and *already-labelled* is a SELECTED property: this
corpus was built from the top-500 by |ΔT|, then the top-400 by the model's own
score, plus a targeted ground sample. Intersecting a uniform draw with a
selected set gives a uniform sample OF THE SELECTED SET — not of the population.

The tell was there and is the one
``docs/scoping/unbiased-rejector-validation-2026-08-19.md`` already named:

    the free part's real rate      50.9%   (57 of 112)
    the population's real rate     29.6%   (measured, n=392, CI 25.1-34.1)

> *"Any time an evaluation subset's base rate does not match its parent
> population, the subset was selected by something — check what."*

⚠️ And `holdout_is_random` said **holds**, because it measures RETENTION
— did the members survive the re-detect — and every member had, having just
been drawn from the current corpus. A guard can be perfectly correct about the
question it asks and silent about the one that matters.

## The rule

**The holdout is the fully-adjudicated PREFIX of the draw order.**

The draw order is random, so any prefix of it is itself a uniform random sample
— that is what makes "adjudicate from the top and stop anywhere" valid. A
member further down that happens to carry a label is TRAINING DATA, not holdout
data: including it would let *whether a label already existed* decide holdout
membership, which is precisely the selection above.

⇒ Today the prefix is length **0** and there is no usable holdout. That is the
honest state, and it is the whole content of "the holdout must be re-drawn":
the draw is the cheap half, the adjudication is the holdout.
"""
from __future__ import annotations

import json
from pathlib import Path

#: Verdicts that carry a usable label. Mirrors
#: ``train_artifact_rejector._label``'s notion of usable so the two cannot
#: disagree about how long the prefix is.
USABLE_VERDICTS = ("confirmed", "rejected")

#: A verdict that means the adjudicator LOOKED and could not decide. It counts
#: as REVIEWED for the purpose of extending the prefix -- it is not a gap in
#: coverage -- while contributing no label. Treating it as unreviewed would let
#: one hard crop truncate the holdout at that position, and the owner would
#: have no way to move past it.
REVIEWED_BUT_UNUSABLE = ("unsure",)


def load(path: "Path | str") -> dict:
    """The holdout document, in either format.

    A pre-2026-09-04 file is a bare JSON list of the detection_ids that were
    current when it was adjudicated. It carries no order and no module_ids, so
    it gets ``members: []`` and callers fall back to the id join.
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return {"ids": list(raw), "members": [], "_legacy_bare_list": True}
    return raw


def training_label(rec: dict):
    """``1`` artifact / ``0`` real defect / ``None`` unusable.

    ⭐ THE ONE DEFINITION. ``train_artifact_rejector._label``
    delegates here rather than keeping its own copy, because this is now
    also what decides whether two verdicts on a module CONTRADICT each
    other -- and two copies of that rule would let a module read as
    attributable to the trainer and ambiguous to the holdout, or the
    reverse, which is the direction that trains on a row the holdout
    believes it is withholding.

    ``reflection_artifact`` is a CONFIRMED verdict whose config entry
    reads "(FALSE POSITIVE)" with ``severity = "Reject"``, so it is an
    artifact for training whatever the verdict field says.
    """
    v = rec.get("verdict")
    if v == "unsure":
        return None
    if v == "confirmed" and rec.get("verdict_class") != "reflection_artifact":
        return 0
    if v in ("confirmed", "rejected"):
        return 1
    return None


def verdict_index(adjudications: dict) -> tuple:
    """``(by_adjudication_key, by_module_id)``.

    ⚠️ Ambiguous module_ids are DROPPED, not picked. Two verdicts on one
    module cannot be attributed to a single crop, and choosing one would put a
    human's judgement on glass they did not look at. Same rule as the trainer's
    loader, and it has to be the same rule or the two disagree about what the
    holdout contains.
    """
    by_mod: dict = {}
    for rec in adjudications.values():
        m = rec.get("module_id")
        if m:
            by_mod.setdefault(m, []).append(rec)
    return adjudications, {m: v[0] for m, v in by_mod.items()
                           if not _label_conflict(v)}


def _label_conflict(recs: list) -> bool:
    """Do these records on one module disagree about the TRAINING LABEL?

    🔴 NOT "is there more than one record". Dropping every
    duplicated module treats agreement as a contradiction, and on block
    087 that is the common case: of 14 modules carrying two usable
    verdicts, **11 agree outright**, and a 12th is
    `confirmed/reflection_artifact` versus `rejected` -- different verdict
    STRINGS that :func:`training_label` maps to the same label. Only **2**
    are genuine disagreements.

    That distinction is not cosmetic. An ambiguous module inside the
    holdout prefix makes the trainer refuse, and re-adjudicating could not
    clear it. Treating 12 concordant modules as contradictions would have
    blocked the holdout on nothing, with no route forward.

    ⚠️ A real disagreement stays ambiguous and stays BLOCKING.
    Two humans -- or the same human twice -- reaching opposite conclusions
    about one piece of glass is a fact about the corpus, and resolving it
    by arithmetic is exactly what this module has no standing to do.
    """
    labels = {training_label(r) for r in recs}
    labels.discard(None)      # `unsure` carries no label and cannot conflict
    return len(labels) > 1


def verdict_for(member: dict, by_id: dict, by_mod: dict):
    """The verdict record for one drawn member, from EITHER key.

    `detection_id` survives 0 of 102 re-runs and `module_id` survives 101 of
    101, so the module_id is tried first and the id is the fallback for a row
    that has none.
    """
    m = member.get("module_id")
    rec = by_mod.get(m) if m else None
    if rec is None:
        rec = by_id.get(member.get("detection_id"))
    return rec


#: Per-member coverage states. The distinction that matters is between a member
#: nobody has LOOKED at and one that was looked at but cannot be attributed:
#: they are both "no usable label", and treating them the same truncates the
#: prefix at a data-integrity fault while printing a number that looks like
#: ordinary partial progress.
ABSENT, USABLE, UNSURE, AMBIGUOUS, UNKEYABLE = (
    "absent", "usable", "unsure", "ambiguous", "unkeyable")


def _member_state(member: dict, by_id: dict, by_mod: dict, ambiguous_mods: set):
    m = member.get("module_id")
    if m and m in ambiguous_mods:
        # 🔴 ADJUDICATED, BUT UNATTRIBUTABLE. Two verdicts on one module.
        # This is coverage -- a human did look -- so it must NOT stop the
        # prefix walk. Measured 2026-09-04: module `33d29017888b:r1m0` sits at
        # draw position 540 of the block-087 holdout carrying `rejected` AND
        # `confirmed`, and treating it as unreviewed truncated the prefix at
        # 540, handing 20 fully adjudicated holdout members to the TRAINING
        # set while printing "fully-adjudicated prefix 540 of 600" -- which is
        # indistinguishable from the owner having stopped at 540.
        return AMBIGUOUS
    rec = verdict_for(member, by_id, by_mod)
    v = (rec or {}).get("verdict")
    if v in USABLE_VERDICTS:
        # 🔴 A MEMBER THE HOLDOUT CANNOT KEY IS NOT A MEMBER. The
        # trainer withholds by module_id; a member with none can only be
        # matched by a draw-time `detection_id`, which is uuid4 and matches
        # nothing after a re-detect. Measured: 100 such members gave
        # `prefix_len=100, module_ids=0`, `partition_by_holdout` held out 0 of
        # 100, and the run printed "100 usable member(s) EXCLUDED from
        # training". False in the catastrophic direction.
        return USABLE if member.get("module_id") else UNKEYABLE
    if v in REVIEWED_BUT_UNUSABLE:
        return UNSURE
    return ABSENT


def adjudicated_prefix(doc: dict, by_id: dict, by_mod: dict,
                       ambiguous_mods: "set | None" = None) -> dict:
    """How far the holdout has actually been worked, and what it contains.

    ``members`` is the usable holdout: the fully-REVIEWED prefix, minus any
    member inside it that carries no usable label. ``n_outside_prefix`` counts
    adjudicated members BEYOND the prefix -- those are training data, and a
    nonzero count is the signal that someone is about to treat a selected
    subset as a random sample.

    🔴 ``n_ambiguous_in_prefix`` and ``n_unkeyable_in_prefix`` are
    the two states a caller MUST refuse on rather than skip. Both mean "this
    member cannot be held out", and both used to be silently indistinguishable
    from "the owner has not got there yet" -- one truncating the prefix and
    handing everything below it to training, the other emptying the holdout
    while the run announced it had been excluded.
    """
    mem = doc.get("members") or []
    if not mem:
        # A legacy bare list was drawn and then adjudicated wholesale, so its
        # coverage is complete by construction and there is no order to take a
        # prefix of. Report it as such rather than as a zero-length prefix,
        # which would read as "nothing has been done".
        return {"prefix_len": None, "members": [], "ids": list(doc.get("ids") or []),
                "module_ids": [], "n_adjudicated_total": None,
                "n_outside_prefix": None, "n_ambiguous_in_prefix": 0,
                "n_unkeyable_in_prefix": 0, "blocked_modules": [],
                "legacy": True}

    if ambiguous_mods is None:
        ambiguous_mods = set()
    states = [_member_state(m, by_id, by_mod, ambiguous_mods) for m in mem]

    k = 0
    while k < len(states) and states[k] != ABSENT:
        k += 1

    head = states[:k]
    usable = [m for m, st in zip(mem[:k], head) if st == USABLE]
    blocked = [m.get("module_id") for m, st in zip(mem[:k], head)
               if st in (AMBIGUOUS, UNKEYABLE)]
    total = sum(1 for st in states if st != ABSENT)
    return {
        "prefix_len": k,
        "members": usable,
        "ids": [m.get("detection_id") for m in usable],
        "module_ids": [m.get("module_id") for m in usable if m.get("module_id")],
        "n_adjudicated_total": total,
        "n_outside_prefix": total - len(head),
        "n_ambiguous_in_prefix": sum(1 for st in head if st == AMBIGUOUS),
        "n_unkeyable_in_prefix": sum(1 for st in head if st == UNKEYABLE),
        "blocked_modules": blocked,
        "legacy": False,
    }


def ambiguous_modules(adjudications: dict) -> set:
    """Modules whose verdicts CONTRADICT each other on the training label.

    Separated from :func:`verdict_index`, which merely drops them, because a
    caller has to be able to tell "dropped" from "never there". Measured on
    block 087: 14 modules carry two usable verdicts, **11 agree outright**,
    a 12th disagrees only on the verdict STRING (the same training label),
    and **2 genuinely contradict**. ⚠️
    ``tnv/review_queue.py`` never overwrites an existing record, so
    re-adjudicating one mints a THIRD record rather than clearing the block.
    """
    seen: dict = {}
    for rec in adjudications.values():
        m = rec.get("module_id")
        if m and rec.get("verdict") in USABLE_VERDICTS:
            seen.setdefault(m, []).append(rec)
    return {m for m, recs in seen.items() if _label_conflict(recs)}
