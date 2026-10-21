"""The screening deliverable — a ranked, human-verified triage list.

Sells PRECISION, not completeness. The platform cannot claim to have found every
defect on a site (measured: of 115 modules with sub-module fault geometry, 103
produced no detection at all), so this deliverable never implies it did. What it
can stand behind is that everything in the list is real, because a human
confirmed each entry, and that the ordering is informative — measured on a random
holdout at 100% precision through the top 50 and 94.0% through the top 100.

See `docs/scoping/screening-product-2026-08-22.md`. D-SP2 (2026-08-23) routes this
through `deliverable_unpublishable/screening/` rather than the customer portal:
the publishability gate is a security boundary implemented three times and
double-gated server-side, and a screening pilot does not need that door opened.

⛔ **What this must never claim**, each enforced rather than assumed:

* **a count** — the list has a length the OWNER chose, not a total the detector
  produced. The count swings 42-64% with dedup tolerance;
* **a dollar figure** — 🔴 the pipeline EMITS one by default
  (`annual_revenue_loss_usd`), so absence here is a gate, not a property.
  :func:`assert_no_money_or_count` raises on any such field reaching an outbound
  row;
* **completeness** — `not_looked_for` is a required argument with no default, so
  a caller cannot omit the disclosure by forgetting it;
* **"the worst" faults** — these are the highest-RANKED entries in a list the
  model was able to produce. "Worst" is a completeness claim wearing a
  superlative, so the renderer never uses it;
* **that a human verdict promotes a component** — 🔴 added 2026-08-25. Until
  then `verdict == "confirmed"` was the ONLY eligibility test, so a confirmed
  `-scaffold` candidate was eligible for this document; the only thing holding
  it back was that `artifact_score=None` sorts unscored last, which is a sort
  order and not a gate. The operator answers *"is this thermal feature real?"*,
  which is not *"was this produced by a component whose constants were chosen to
  ship?"*. :data:`DELIVERABLE_STAGES` answers the second, at both entry points.
"""

from __future__ import annotations

import functools

import hashlib
import json
import logging
import re
import shutil
import sys
from datetime import datetime, timezone
from tnv.screening_pdf import StalePdfError, write_screening_pdf
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

logger = logging.getLogger(__name__)

#: Subdirectory of `deliverable_unpublishable/`. Kept separate because that
#: directory's own README says "NOT FOR CUSTOMER DELIVERY" of the punch-list
#: exports — true of those, and NOT true of this document, which is deliberately
#: deliverable under narrower claims. Two artefacts, two statements.
SCREENING_SUBDIR = "screening"

#: The structured record of what an export sealed, written from the same rows
#: the claim gates ran on. A BUILD INPUT read back by `--package` to re-assert
#: those gates (ADR-0035 Rule 1); never delivered. Named to match substation's
#: equivalent, which had one from the start — solar did not, which is why
#: Rule 1 was unimplementable on this path until 2026-09-09.
ENTRIES_FILENAME: str = "entries.json"

#: Model stages a screening entry may carry. An ALLOW-LIST, checked per
#: "+"-joined component, and anything unrecognised is REFUSED.
#:
#: 🔴 This is deliberately NOT `tnv.detect._is_publishable_model_version`. That
#: requires every component to be `-prod`, and the whole premise of this
#: deliverable (D-SP2) is that it ships `-candidate` detections under a narrower
#: claim: a human confirmed each one. Gating on publishability would empty the
#: list — measured: block 087's 5,834 findings are all
#: `hotspot_unet-0.4.0-candidate` — and it would empty it SILENTLY, rendering as
#: "No findings were confirmed in this review".
#:
#: What is excluded is `-scaffold`: constants "chosen to MAKE A MEASUREMENT, not
#: to ship", in the words of the one component that carries it. A human verdict
#: on a scaffold candidate does not mean what a verdict on a trained detector's
#: output means — measured 2026-08-25, the sub-string rule's own candidates sit
#: on crops that are frequently two adjacent modules, so the operator may be
#: confirming a feature that belongs to a module they were not shown.
#:
#: ⛔ Do NOT "tighten" this into an allow-list of role prefixes (`refine:`,
#: `segment:`) — an unrecognised role would then be skipped, and a skipped
#: component is an ungated one. Same lesson, same words, as
#: `_is_publishable_model_version`.
DELIVERABLE_STAGES: frozenset = frozenset({"candidate", "shadow", "prod"})

#: Fields that would turn a triage list into a loss estimate or a census. Checked
#: by NAME across every outbound row: the pipeline populates these by default, so
#: the safe state has to be actively enforced.
#:
#: ⚠️ 2026-09-16: the PDF now prints census COUNTS (owner decision; see
#: docs/scoping/zeitview-shaped-report-2026-09-16.md). That does not loosen
#: this gate: a count is still forbidden ON A ROW, where it would ride out
#: without its qualifiers. Aggregate counts come only from tnv/census.py,
#: which cannot hand a template a number without the sentences that go with
#: it. The money fields stay forbidden everywhere.
FORBIDDEN_FIELDS: tuple = (
    "annual_loss_usd",
    "annual_revenue_loss_usd",
    "annual_revenue_loss_usd_max",
    "p1_recoverable_annual_usd",
    "affected_kw",
    "estimated_power_loss_kw",
    "estimated_annual_loss_usd",
    "production_derate",
    "anomaly_count",
    "total_findings",
)


def is_deliverable_stage(model_version: Optional[str]) -> bool:
    """True iff every component of ``model_version`` is staged for delivery.

    Fails CLOSED. ``None``, an empty string, or a component whose stage is not
    in :data:`DELIVERABLE_STAGES` all return False: "I cannot tell what produced
    this" must never read as "send it to the customer".
    """
    if not model_version or not model_version.strip():
        return False
    for component in model_version.split("+"):
        # Strip any "<role>:" prefix; rpartition yields ("", "", component) when
        # there is no ":", so an unprefixed component falls through unchanged.
        _role, _, stage_carrier = component.rpartition(":")
        stage = stage_carrier.rpartition("-")[2]
        if stage not in DELIVERABLE_STAGES:
            return False
    return True


class ScreeningClaimError(RuntimeError):
    """A row carried a field the screening deliverable must never claim.

    A hard gate, not a warning. A dollar figure that leaks into a triage
    document changes what the customer believes they bought, and the failure is
    invisible once the file is sent.
    """


@dataclass(frozen=True)
class ScreeningEntry:
    """One human-confirmed finding, in rank order."""

    rank: int
    detection_id: str
    #: What produced the finding, so the write path can re-check the stage
    #: itself. REQUIRED, with no default: a row that cannot say what produced it
    #: is exactly the row that must not be exported, and a default would let a
    #: caller build one by forgetting.
    model_version: Optional[str]
    verdict_class: Optional[str]
    delta_t_c: Optional[float]
    lat: Optional[float]
    lon: Optional[float]
    address: Optional[str]
    recommended_action: Optional[str]
    thermal_thumbnail: Optional[str]
    #: The RGB crop of the same module. A thermal image alone cannot show a
    #: crew that the warm patch is glass rather than dirt; the pair can.
    rgb_thumbnail: Optional[str] = None
    #: The grid position this finding sits at. Carried so the renderer can tell
    #: a REAL plant address from a bare `module_id` by exact comparison rather
    #: than by pattern-matching a format that may change.
    module_id: Optional[str] = None
    class_source: Optional[str] = None
    #: The crop-grid and thermal→visible mapping the images were built with.
    #:
    #: 🔴 The bundle used to carry NO provenance for the mapping. The
    #: thermal↔visible alignment is the entire basis for "this is a real fault
    #: and not hot ground" — it is what an inspector judged the pair on — and
    #: the document recorded nothing about which mapping produced it. A
    #: customer asking "how do you know these two crops show the same glass?"
    #: could only be answered from reasoning about merge dates.
    crop_grid_version: Optional[str] = None
    visible_mapping_version: Optional[str] = None
    #: The AS-BUILT circuit this finding sits in, already formatted
    #: (`tnv.lbd_zones.AssetAddress.format`), or None when the site has no
    #: as-built topology.
    #:
    #: 🔴 THIS IS WHAT MAKES THE DOCUMENT ACTIONABLE. Everything else on a
    #: finding tells the customer WHAT is wrong; this tells them WHERE to send
    #: someone. A lat/lon does not: these flights carry no RTK, so the
    #: coordinate is metre-grade against a 4.77 m tracker pitch, and the
    #: market-leader deliverable this was benchmarked against carries **no GPS
    #: at all** -- a crew navigates by asset address.
    #:
    #: ⚠️ `None` means the platform HAS no address for this finding, and the
    #: renderer must then print nothing rather than a placeholder. A site with
    #: no as-built DC schedule gets None on every row, and that is the honest
    #: output -- "unknown circuit" would be inventing a circuit.
    asset_address: Optional[str] = None


def assert_no_money_or_count(rows: Sequence[dict]) -> None:
    """Raise :class:`ScreeningClaimError` if any row carries a forbidden field.

    Checks for PRESENCE with a non-null value, not truthiness: a `0.0` loss is
    still a loss claim, and `0` findings is still a count.
    """
    for i, row in enumerate(rows):
        for field in FORBIDDEN_FIELDS:
            if row.get(field) is not None:
                raise ScreeningClaimError(
                    f"row {i} carries {field!r}={row[field]!r}. A screening "
                    "deliverable states no count and no loss estimate — it has "
                    "neither the recall to support completeness nor a stable "
                    "count (42-64% band). Remove the field; do not zero it."
                )


def assert_deliverable_stage(entries: Sequence["ScreeningEntry"]) -> None:
    """Raise :class:`ScreeningClaimError` if any entry is not staged for delivery.

    🔴 The SECOND layer, deliberately. :func:`rank_confirmed` filters, but a
    caller can build ``ScreeningEntry`` objects by hand and hand them straight to
    :func:`write_screening_export` — and a filter that only one of two entry
    points applies is not a gate. This one RAISES rather than filtering, matching
    :func:`assert_no_money_or_count`: at the write boundary, a bad row is a bug
    in the caller, not something to quietly drop.
    """
    for i, e in enumerate(entries):
        mv = getattr(e, "model_version", None)
        if not is_deliverable_stage(mv):
            raise ScreeningClaimError(
                f"entry {i} ({getattr(e, 'detection_id', '?')}) carries "
                f"model_version={mv!r}, whose stage is not in "
                f"{sorted(DELIVERABLE_STAGES)}. A human verdict does not promote "
                "a component: a scaffold's constants were chosen to make a "
                "measurement, not to ship."
            )


def _load_class_config() -> dict:
    """``[anomaly_classes]`` from ``config/iec_thresholds.toml``, or ``{}``.

    Walks up from this file exactly as ``tnv.detect._load_iec_thresholds`` does.
    Returns ``{}`` on any failure — and :func:`rank_confirmed` treats an empty
    config as "cannot classify", which means it cannot apply the Reject guard
    and says so, rather than silently letting everything through.
    """
    import tomllib
    here = Path(__file__).resolve()
    for parent in here.parents:
        cfg_path = parent / "config" / "iec_thresholds.toml"
        if cfg_path.is_file():
            try:
                with open(cfg_path, "rb") as f:
                    return (tomllib.load(f) or {}).get("anomaly_classes", {}) or {}
            except (OSError, tomllib.TOMLDecodeError):
                return {}
    return {}




def _action_for(verdict_class, classes: dict, fallback):
    """The suggested action for the class a HUMAN assigned.

    🔴 THE ACTION MUST FOLLOW THE HEADING. `recommended_action` came off the
    anomaly record, which carries the class the CLASSIFIER assigned. Those
    agree on 150 of 150 findings today — right up until an inspector re-classes
    something, and then the document prints one class as its heading and the
    other class's instruction underneath it.

    ⚠️ Observed on the module re-adjudicated 2026-09-07: heading
    `multi_cell_hotspot`, action "Replace module; check for shorted diode and
    substring damage". A technician reads the action, not the slug — so the
    finding would have sent them to check a diode on a module the inspector had
    just decided was not a diode fault.

    Falls back to the anomaly's action when the class is not in config: an
    unknown class is a reason to keep what is there, not to print nothing.
    """
    cfg = classes.get(str(verdict_class or "")) or {}
    return cfg.get("default_action") or fallback


def _det_module(item) -> str:
    """The module a ranked-eligible tuple resolves to, for an operator message."""
    return str(item[4].get("module_id") or item[3].get("module_id") or "unknown")


def rank_confirmed(
    adjudications: dict,
    detections: dict,
    anomalies: dict,
    *,
    top_n: int,
    max_fabricated_fraction: Optional[float] = None,
    class_config: Optional[dict] = None,
    zones: "Optional[Sequence]" = None,
    collect: Optional[dict] = None,
) -> list:
    """The top ``top_n`` CONFIRMED findings, most-likely-real first.

    ``collect``, when given, is filled with diagnostics the return value has no
    room for — currently ``contested_groups``. ⛔ IT IS AN OUT-PARAMETER RATHER
    THAN A SECOND FUNCTION on purpose: recomputing "which modules are
    contested" elsewhere would duplicate every gate above it (stage,
    reject-class, stale-grid, fabrication) and those two definitions would
    drift. One traversal, one answer.

    Ordering is the artifact rejector's score ascending (low = least like an
    artifact). Entries the rejector never scored sort last rather than being
    treated as certain — the same absent-is-not-zero rule the queue uses.

    🔴 Only ``verdict == "confirmed"`` is eligible. An unadjudicated detection
    has not been verified by anyone, and the entire claim of this deliverable is
    that a human stood behind every line.

    ``max_fabricated_fraction`` drops entries whose module crop was substantially
    invented by the warp's edge smear (#692) — a judgement made partly on pixels
    that were never measured is not one to hand a customer. ``None`` on a record
    means unmeasured, and unmeasured entries are KEPT: the field postdates most
    existing adjudications, and dropping them all would empty the list.
    """
    from tnv.verdicts import (
        GRID_JOIN_CARRY, GRID_JOIN_SAME, GRID_JOIN_STALE, GRID_JOIN_UNGATED,
        grid_join_decision,
    )

    classes = _load_class_config() if class_config is None else class_config
    eligible = []
    stage_withheld = 0
    reject_class_withheld = 0
    stale_grid_withheld = 0
    matched_by_module_id = 0
    ungated_grid = 0
    unjoined_withheld = 0
    unjoined_classes: dict = {}
    #: Every verdict a human marked `confirmed`, before any withholding. The
    #: denominator the refusal below is measured against — without it "nothing
    #: joined" is indistinguishable from "nothing was confirmed".
    confirmed_seen = 0
    fabricated_withheld = 0

    # 🔴 THE JOIN THAT DECIDED WHETHER THIS DOCUMENT HAD ANY CONTENT.
    #
    # Until 2026-08-30 this function looked up `detections[detection_id]` and
    # gave up when that missed. `detection_id` is a uuid4 minted fresh by every
    # detect run — measured on a 60-frame re-run of block 087, **0 of 102**
    # survived while **101 of 101** `module_id`s did — and `tnv run`, the GUI
    # Process worker and `full_pipeline_worker` all re-run detect immediately
    # before analyse. So in every one-click flow this document would have
    # rendered "No findings were confirmed in this review": false, and false in
    # the direction that reads as a clean site.
    #
    # ⚠️ Built only from detections with a UNIQUE `module_id`. A duplicate would
    # let one verdict attach to the wrong observation of the same module, and a
    # mis-joined verdict is a wrong finding in a document whose entire claim is
    # that a human stood behind every line — strictly worse than no match.
    _seen: dict = {}
    for _r in detections.values():
        _m = _r.get("module_id")
        if _m:
            _seen[_m] = None if _m in _seen else _r
    by_module = {k: v for k, v in _seen.items() if v is not None}

    for did, verdict in adjudications.items():
        if not isinstance(verdict, dict):
            continue
        if verdict.get("verdict") != "confirmed":
            continue
        confirmed_seen += 1
        det = detections.get(did)
        if det is None:
            # `module_id` is a POSITION IN A GRID, so it only means the same
            # glass while the grid is the same. `tnv.verdicts.grid_join_decision`
            # is the single place that rule lives; this module must not grow a
            # second copy of it.
            cand = by_module.get(str(verdict.get("module_id") or ""))
            if cand is None:
                # 🔴 THE BRANCH THAT DROPPED THE MOST AND SAID THE LEAST.
                #
                # Every other withhold in this function carries a comment
                # saying "LOUD, and never a silent shrink". This one was a bare
                # `continue`. Measured on block 087 the day it was fixed:
                #
                #   | path                        |  n  | announced |
                #   |-----------------------------|-----|-----------|
                #   | module_id not in detections  | 64  | **no**    |
                #   | reject-severity class        | 17  | yes       |
                #   | stale crop grid              |  1  | yes       |
                #   | duplicate collapsed          |  4  | yes       |
                #
                # 516 confirmed -> 430 eligible. 86 withheld, and **74% of the
                # loss was invisible** -- 63 of the 64 being genuine defect
                # classes (35 multi-cell, 12 single-cell, 11 diode).
                #
                # ⚠️ WHAT IT MEANS: the adjudication file accumulates forever
                # while the detection set is regenerated, so these are modules
                # the detector stopped firing on between the run that built the
                # review queue and the run that wrote the analysis. In the
                # operator console that was indistinguishable from a site where
                # those modules were never confirmed at all.
                unjoined_withheld += 1
                _uc = str(verdict.get("verdict_class") or "unknown")
                unjoined_classes[_uc] = unjoined_classes.get(_uc, 0) + 1
                continue
            decision = grid_join_decision(
                verdict.get("crop_grid_version"),
                cand.get("crop_grid_version"),
                verdict,
            )
            # ⚠️ ONE decision point, stated as an ALLOW-LIST. This was two
            # guards until mutation testing on 2026-08-30: a redundant
            # `decision == STALE` check in front of a fail-closed `not in
            # (SAME, CARRY)` check. Deleting either left the other catching the
            # case, so BOTH mutants survived and neither guard was actually
            # under test. A guard masked by another guard is untested.
            if decision not in (GRID_JOIN_SAME, GRID_JOIN_CARRY,
                                GRID_JOIN_UNGATED):
                stale_grid_withheld += 1
                continue
            if decision == GRID_JOIN_UNGATED:
                ungated_grid += 1
            det = cand
            matched_by_module_id += 1
        # 🔴 A HUMAN VERDICT IS NOT A STAGE. `confirmed` was the ONLY test here
        # until 2026-08-25, so a confirmed `-scaffold` candidate was eligible for
        # a customer document; the only thing holding it back was that
        # `artifact_score=None` sorts unscored last, which is a sort order and
        # not a gate.
        if not is_deliverable_stage(det.get("model_version")):
            stage_withheld += 1
            continue
        # 🔴 A CONFIRMED REJECT-SEVERITY CLASS IS NOT A FINDING.
        #
        # `reflection_artifact` is labelled "Reflection artifact (FALSE
        # POSITIVE)" with the action "Discard from punch-list", and the operator
        # picker offers it as a confirm class -- so "confirmed: it IS a
        # reflection" is a natural reading of the button. `tnv.verdicts` already
        # refuses these (`ambiguous_reject_confirmations`); this module did not,
        # and it is the one that writes a document whose whole claim is that a
        # human stood behind every line.
        #
        # Measured 2026-08-30 on block 087: 18 of 488 entries, at ranks 465-488.
        # Latent only because unscored/high-score entries sort last -- a sort
        # order and not a gate, the same distinction the stage check above was
        # added to fix.
        vcfg = classes.get(str(verdict.get("verdict_class") or ""))
        if vcfg and str(vcfg.get("severity", "")).lower() == "reject":
            reject_class_withheld += 1
            continue
        if max_fabricated_fraction is not None:
            frac = det.get("crop_fabricated_fraction")
            if frac is not None and frac > max_fabricated_fraction:
                # Latent today (the CLI leaves the threshold at None), and the
                # same shape as the unjoined branch above: it would have been
                # invisible the first time anyone passed the flag.
                fabricated_withheld += 1
                continue
        score = det.get("artifact_score")
        eligible.append((
            score is None,                     # unscored sorts last
            score if score is not None else 0.0,
            did, verdict, det,
        ))
    eligible.sort(key=lambda t: (t[0], t[1]))

    # 🔴 ONE MODULE, ONE FINDING — AND THE DEDUPE RUNS BEFORE `top_n`.
    #
    # The detections side was already deduped (`by_module` drops any module
    # carrying more than one detection). The ADJUDICATIONS side was not, and
    # this loop emits one entry per confirmed verdict — so two verdicts landing
    # on the same module produced two findings that then resolved to the SAME
    # detection through the module fallback.
    #
    # ⚠️ Measured in the bundle delivered to a customer on 2026-09-07: 516
    # confirmed adjudications, 4 module_ids confirmed twice, and the report
    # duplicated exactly 4 findings — 29/30, 95/96 and two more.
    #
    # ⛔⛔ AND THAT WAS THE SMALL HALF. Keying on `detection_id` dedupes
    # OBSERVATIONS, and `module_id` is FRAME-LOCAL — the same physical module
    # carries a different one in every frame that sees it, so a module observed
    # in four frames produced four entries no observation-level check could
    # see. Measured on that same delivered bundle against `frame_tracks.json`:
    #
    #     150 entries  ->  ~102 distinct physical modules
    #     33 modules listed more than once, covering 81 of the 150 entries
    #     4 modules listed FOUR times — e.g. ranks 22/37/55/87, four
    #       consecutive frames, same class, centroids within 0.43 m
    #
    # A screening list is a set of modules a crew will VISIT. Listing one four
    # times sends them there four times.
    #
    # 🔑 `track_id` groups every frame that saw one module, so it is the unit
    # this document is actually about. `detection_id` stays the fallback for a
    # detection written before tracks were stamped: that degrades to the old
    # observation-level behaviour rather than failing.
    #
    # ⭐ THE DOCUMENT DOES NOT SHRINK. Because this runs BEFORE the `top_n`
    # slice, freed slots refill from the eligible pool — 308 distinct confirmed
    # tracks exist and 102 were shown, so the duplicates were consuming slots
    # real findings would otherwise have taken.
    _seen_obs: dict = {}
    for _item in eligible:
        _det = _item[4]
        _oid = _dedupe_key(_det)
        if not _oid:
            # ⛔ FAIL OPEN, DELIBERATELY. With no observation id there is
            # nothing to prove two entries are the same, and dropping a
            # genuine finding is worse than printing a duplicate. An
            # unidentifiable entry keys on itself and so is never collapsed.
            continue
        _seen_obs.setdefault(_oid, []).append(_item)

    contested = []
    _contested_ids = set()
    for _oid, _items in _seen_obs.items():
        if len(_items) < 2:
            continue
        _classes = {str(i[3].get("verdict_class") or "") for i in _items}
        if len(_classes) > 1:
            # ⛔ WITHHOLD BOTH. Two confirmed verdicts that disagree mean the
            # module has NOT been settled, and this document's entire claim is
            # that a human stood behind every line. Printing either asserts a
            # confidence nobody has; printing the better-ranked one hides that
            # the call was contested. Same treatment as a stale-grid join:
            # withheld, named, sent back for re-adjudication.
            _contested_ids.add(_oid)
            contested.append((_det_module(_items[0]), sorted(_classes)))
            # 🔴 THE FULL GROUP, for the operator who has to settle it.
            # Naming the module and its two classes says WHAT is unsettled;
            # re-adjudicating needs every observation, its crops and its ΔT,
            # because the whole reason these disagree is that the reviewer saw
            # them one at a time and never side by side. See
            # `write_contested_worksheet`.
            if collect is not None:
                collect.setdefault("contested_groups", []).append({
                    "key": _oid,
                    "module_id": _det_module(_items[0]),
                    "classes": sorted(_classes),
                    "observations": [
                        {
                            "adjudication_id": _i[2],
                            "verdict_class": _i[3].get("verdict_class"),
                            "decided_at_utc": _i[3].get("decided_at_utc"),
                            "module_id": _i[4].get("module_id"),
                            "delta_t_c": _i[4].get("delta_t_c"),
                            "artifact_score": _i[4].get("artifact_score"),
                            "source_frame_name": _i[4].get("source_frame_name"),
                            "thermal_thumbnail": _i[4].get("thermal_thumbnail"),
                            "rgb_thumbnail": _i[4].get("rgb_thumbnail"),
                            "lat": _i[4].get("centroid_lat"),
                            "lon": _i[4].get("centroid_lon"),
                            # ⭐ THE SHAPE TEST, per view. A diode takes out one
                            # SUBSTRING (~0.67 m here); a hotspot is a spot. The
                            # reviewer could not apply that criterion without
                            # the number, and the number was already on the
                            # record with nothing reading it.
                            "defect_extent_m": defect_extent_m(_i[4]),
                            "n_hot_components": _i[4].get("n_hot_components"),
                        }
                        for _i in sorted(
                            _items,
                            key=lambda x: -(x[4].get("delta_t_c") or 0.0))
                    ],
                })

    _kept: set = set()
    _collapsed = 0
    _deduped = []
    for _item in eligible:
        _oid = _dedupe_key(_item[4])
        if _oid and _oid in _contested_ids:
            continue
        if _oid:
            if _oid in _kept:
                _collapsed += 1
                continue
            _kept.add(_oid)
        _deduped.append(_item)
    eligible = _deduped

    if _collapsed:
        logger.info(
            "%d duplicate confirmed finding(s) collapsed: more than one verdict "
            "resolved to the same PHYSICAL MODULE and they agreed on the class, "
            "so the highest-ranked entry was kept. The freed slots refill from "
            "the eligible pool, so the document keeps its length and gains "
            "distinct findings.", _collapsed)
    if contested:
        # 🔴 LOUD, and never a silent shrink — the same rule the stage and
        # stale-grid withholds follow. A finding that vanishes without a
        # sentence explaining why is indistinguishable from one that was never
        # found.
        logger.warning(
            "%d physical module(s) withheld from the screening export: the "
            "same module carries CONFLICTING confirmed classes across its "
            "observations, so it is not settled. Re-adjudicate; these are NOT "
            "in this document. %s",
            len(contested),
            "; ".join("%s (%s)" % (m, ", ".join(c)) for m, c in contested))


    if stage_withheld:
        # 🔴 LOUD, and never a silent shrink. If the stage gate removed
        # everything, the document would otherwise render "No findings were
        # confirmed in this review" — which is FALSE: findings were confirmed
        # and then withheld, and those are different statements. The count stays
        # out of the customer document (it is a count) and goes to the operator.
        logger.warning(
            "%d confirmed finding(s) withheld from the screening export: their "
            "model stage is not in %s. This is not an error — a scaffold "
            "component's constants were chosen to make a measurement, not to "
            "ship. %d remain eligible.",
            stage_withheld, sorted(DELIVERABLE_STAGES), len(eligible),
        )

    if reject_class_withheld:
        # Loud for the same reason `stage_withheld` is: findings WERE confirmed
        # and then withheld, which is a different statement from "nothing was
        # confirmed". The count stays out of the customer document.
        logger.warning(
            "%d confirmed finding(s) withheld from the screening export: their "
            "verdict class carries severity 'Reject' in config/iec_thresholds."
            "toml, i.e. the class the operator confirmed is defined as a FALSE "
            "POSITIVE. The substance is a rejection; only the button was wrong. "
            "The durable fix is to remove those classes from the confirm-class "
            "picker and re-adjudicate them.",
            reject_class_withheld,
        )
    if stale_grid_withheld:
        # Loud for the same reason the others are: these findings WERE
        # confirmed and were then withheld, which is a different statement from
        # "nothing was confirmed".
        logger.warning(
            "%d confirmed finding(s) withheld from the screening export: their "
            "verdict was recorded against a different crop grid, so the "
            "module_id names different glass and the join was refused. Those "
            "entries must be re-adjudicated; they are NOT in this document.",
            stale_grid_withheld,
        )
    if unjoined_withheld:
        # 🔴 THE LOUDEST OF THE LOT, because it is the largest and because it
        # is the only one whose cause is outside this file: the detector no
        # longer fires where a human confirmed a fault.
        logger.warning(
            "%d confirmed finding(s) withheld from the screening export: their "
            "module_id is not present in the current detection set, so there "
            "is nothing to attach the verdict to. This means detect no longer "
            "fires on glass a human confirmed -- the adjudication file "
            "accumulates while the detection set is regenerated. These are NOT "
            "in this document and are NOT counted anywhere else. By confirmed "
            "class: %s. %d remain eligible.",
            unjoined_withheld,
            "; ".join("%s %d" % (k, v)
                      for k, v in sorted(unjoined_classes.items(),
                                         key=lambda kv: -kv[1])),
            len(eligible),
        )
    if fabricated_withheld:
        logger.warning(
            "%d confirmed finding(s) withheld from the screening export: more "
            "than %.0f%% of the crop was fabricated by padding.",
            fabricated_withheld, (max_fabricated_fraction or 0) * 100,
        )
    if matched_by_module_id:
        logger.info(
            "%d confirmed finding(s) joined via the module_id fallback (their "
            "detection_id no longer exists, i.e. detect has been re-run).",
            matched_by_module_id,
        )
    if ungated_grid:
        # 🔴 See `tnv.verdicts.grid_join_decision`: this is the guard being
        # UNABLE to run, not the guard approving.
        logger.warning(
            "%d module_id join(s) in this screening export were admitted with "
            "NO crop-grid check possible - neither side records a "
            "crop_grid_version. Detections predating grid stamping are all in "
            "this state.",
            ungated_grid,
        )
    if not classes:
        logger.warning(
            "no [anomaly_classes] config was found, so confirmed findings could "
            "not be checked against their class severity; a Reject-severity "
            "class would pass through unnoticed",
        )

    # 🔴 REFUSE, RATHER THAN RENDER A SHORT DOCUMENT.
    #
    # `apply_verdicts` has an `orphaned` check for exactly this; this function
    # had none, so a wholesale join failure produced a plausible-looking
    # document that was simply missing most of its content — the failure path
    # emitting something that reads as a completed inspection.
    #
    # ⚠️ IT IS NOT A TUNED THRESHOLD. The rule is "more verdicts failed to
    # ATTACH than attached", which needs no calibration.
    #
    # ⛔⛔ AND IT KEYS ON THE JOIN, NOT ON THE OUTPUT SIZE. A first version
    # compared `confirmed` against `eligible` and fired on four existing tests
    # that construct a single verdict which is CORRECTLY withheld — by the
    # stage gate, by the reject-class gate, by a re-keyed grid. Those gates
    # working perfectly is not a failure, and a rule that cannot tell "nothing
    # joined" from "everything was properly refused" is one somebody silences
    # the first time they hit it on a legitimate site.
    #
    # ⛔ THE CASE THIS EXISTS FOR IS A RE-FLIGHT. `module_id` is derived from
    # the frame's sha256, so a second flight of the same block joins 0% — and
    # `crop_grid_version` is unchanged, so no stale-grid guard fires either.
    # Without this the platform renders a near-empty screening report for a
    # site it has fully adjudicated, and nothing says why.
    if confirmed_seen and unjoined_withheld * 2 > confirmed_seen:
        raise ScreeningClaimError(
            "refusing to build a screening export: %d of %d confirmed findings "
            "could not be attached to this run's detections at all — their "
            "module_id is not present in it. More of the human review is "
            "unattachable than attachable, so this document would describe a "
            "minority of what was actually judged.\n"
            "The usual cause is a RE-FLIGHT: module_id is derived from the "
            "frame's own sha256, so a new flight of the same block matches "
            "none of the previous flight's verdicts, and crop_grid_version is "
            "unchanged so no stale-grid guard fires. Adjudications do not "
            "transfer between flights — see "
            "docs/scoping/finding-identity-2026-09-09.md."
            % (unjoined_withheld, confirmed_seen))

    out = []
    for rank, (_unscored, _score, did, verdict, det) in enumerate(eligible[:top_n], 1):
        # 🔴 JOIN ON THE RESOLVED DETECTION, NOT ON THE VERDICT KEY.
        # `did` is an ADJUDICATION KEY -- the `detection_id` frozen when a human
        # judged -- while `anomalies` is keyed by the CURRENT id. `detection_id`
        # is uuid4 and survives 0 of 102 re-runs, so after any re-detect this
        # matched nothing: measured 2026-09-04, 0 of 488 confirmed keys.
        #
        # Every entry therefore got `{}`, and the CUSTOMER-FACING report
        # rendered "Location: not located" on 100% of findings, dropped the
        # plant address, and fell back to "Suggested action: inspect" in place
        # of the class's real recommended_action -- a plausible default
        # substituted for a real value, in the one artifact that reaches a
        # paying customer. The thumbnails come off `det`, so the document
        # rendered complete and confident with the geometry silently stripped.
        #
        # `rank_confirmed` was already fixed end-to-end for the module_id
        # fallback; this line at the bottom of the same function was not, which
        # is why it survived. The line below it already reads from `det`.
        anom = anomalies.get(det.get("detection_id") or did, {})
        out.append(ScreeningEntry(
            rank=rank,
            detection_id=did,
            model_version=det.get("model_version"),
            verdict_class=verdict.get("verdict_class"),
            delta_t_c=det.get("delta_t_c"),
            lat=anom.get("lat"),
            lon=anom.get("lon"),
            address=anom.get("address"),
            recommended_action=_action_for(
                verdict.get("verdict_class"), classes,
                anom.get("recommended_action")),
            thermal_thumbnail=det.get("thermal_thumbnail"),
            rgb_thumbnail=det.get("rgb_thumbnail"),
            module_id=det.get("module_id"),
            class_source=anom.get("class_source"),
            crop_grid_version=(det.get("crop_grid_version")
                               or anom.get("crop_grid_version")),
            visible_mapping_version=det.get("visible_mapping_version"),
            asset_address=_asset_address_for(anom.get("lat"), anom.get("lon"),
                                             zones),
        ))
    return out


def _asset_address_for(lat, lon, zones) -> "Optional[str]":
    """The as-built circuit line for a finding, or None.

    ⛔ Every failure returns None, and None renders as NOTHING rather than as
    a placeholder. The three ways this can have no answer -- the site has no
    as-built DC schedule, the finding has no coordinate, or the coordinate
    falls outside every known circuit -- are all "the platform does not know
    where this is", and printing "unknown circuit" for any of them would be
    inventing a circuit the customer would then send a crew to.
    """
    if not zones or lat is None or lon is None:
        return None
    try:
        from tnv.lbd_zones import asset_address
        a = asset_address(float(lat), float(lon), zones)
    except Exception:
        # A malformed zone file must not take down the one document that
        # reaches a customer. No address is a correct answer; a crash is not.
        logger.exception("as-built address lookup failed; the finding will "
                         "carry no circuit rather than a wrong one")
        return None
    return a.format() if a is not None else None


#: Subdirectory of the screening export holding the crops, so the folder a
#: customer receives is SELF-CONTAINED. A report that references
#: `../../analysis/thumbnails/` renders as broken images the moment it is
#: emailed, which is worse than having no images: it looks like the pictures
#: were lost rather than never sent.
IMAGE_SUBDIR = "images"


#: Class ΔT floors, read from the platform's own IEC-derived config so the
#: report and the classifier cannot drift onto different numbers.
@functools.lru_cache(maxsize=None)
def _class_delta_t_floor(class_slug: "str | None") -> "float | None":
    """The ΔT at which `class_slug` is defined to begin, or None. Cached:
    the config is static for the life of the process and this is read three
    times per finding per export."""
    if not class_slug:
        return None
    try:
        import tomllib
        from pathlib import Path

        cfg = tomllib.loads(
            (Path(__file__).resolve().parents[1] / "config"
             / "iec_thresholds.toml").read_text(encoding="utf-8")
        )
        entry = (cfg.get("anomaly_classes") or {}).get(str(class_slug)) or {}
        floor = entry.get("delta_t_c_min")
        return float(floor) if floor is not None else None
    except Exception:  # pragma: no cover - config unreadable
        return None


def delta_t_basis_note(entry) -> "str | None":
    """One line explaining a ΔT that sits below its class floor.

    🔴 WHY THIS EXISTS. On block 087, 29 of 31 `bypass_diode` findings carried
    a ΔT below the 15 K floor that class is defined to begin at, and the
    report printed "Replace module; check for shorted diode and substring
    damage" beside 7.8 K with nothing to explain the gap.

    That is not a classifier bug. Those records were called
    `warm_cell_monitor` by the model and re-classified by a HUMAN INSPECTOR,
    who can legitimately identify a diode failure from the substring-shaped
    warm band regardless of how modest the ΔT is. The verdict may well be
    right.

    ⛔ But a utility engineer checking 7.8 K against IEC guidance finds a
    contradiction the document does not acknowledge, and a document that
    invites that question without answering it spends its credibility on the
    first finding. Saying which criterion produced the class costs one line
    and turns the objection into evidence of rigour.

    Returns None when the ΔT clears its floor -- the common case must stay
    uncluttered, or the note stops being read.
    """
    dt = getattr(entry, "delta_t_c", None)
    floor = _class_delta_t_floor(getattr(entry, "verdict_class", None))
    if dt is None or floor is None or float(dt) >= floor:
        return None
    by_inspector = str(getattr(entry, "class_source", "") or "") == "inspector"
    who = ("identified by an inspector from the thermal pattern"
           if by_inspector else "assigned by the detector")
    return (
        f"* Basis: {float(dt):.1f} K is below the {floor:.0f} K this class is "
        f"defined to begin at — {who}, not from the temperature threshold. "
        "Verify on site before acting."
    )


VERIFY_ON_SITE = "Verify on site"


def suggested_action(entry) -> str:
    """The action a finding prints — and, on a BELOW-FLOOR finding, the
    verification it needs first.

    🔴 WHY. Issue 1 printed "Replace module; check for shorted diode and
    substring damage" on 74 of its 150 findings whose ΔT sat below the floor
    their class is defined from; Issue 2 on 145 of 291 (platform review
    2026-10-19, item 5: "remove the overclaims before anything else
    ships"). The basis line explains the gap; the ACTION still read as a
    work order. A technician reads the action, not the basis.

    Below the floor the imperative is verification, and the class's own
    action follows as the conditional so the crew knows what they are
    verifying for: ``Verify on site; if confirmed: replace module; …``
    (owner's wording, 2026-10-21). At or above the floor the action is the
    class's own, unchanged; a finding with no action at all says ``inspect``
    as before. Every class, not only the ones that say replace — EXCEPT a
    monitor action: "Monitor; re-inspect next cycle … not a work order"
    asks nothing of a crew, and sending one to verify it would be the
    overclaim in the other direction (code review 2026-10-21). The first
    letter is lower-cased only when the second is lower too, so
    "PID-mitigation device" does not become "pID-…".
    """
    action = str(getattr(entry, "recommended_action", None) or "inspect")
    if delta_t_basis_note(entry) is None or action.lower().startswith("monitor"):
        return action
    head = action[:1].lower() if action[1:2].islower() else action[:1]
    return f"{VERIFY_ON_SITE}; if confirmed: {head}{action[1:]}"


def plant_address(entry: "ScreeningEntry") -> "Optional[str]":
    """A CUSTOMER-FACING address, or ``None`` when the platform has none.

    🔴 `tnv.classify._build_address` joins `inverter_id / string_id /
    module_id`, and this platform has NO plant topology -- `inverter_id` and
    `string_id` are null on all 5,837 block-087 anomalies. So the join
    degenerates to the bare `module_id`, and the customer document printed

        Address: 392171f24c88:r1m13

    on 5,834 of 5,837 findings. That is a frame content-hash and a grid index.
    It is not an address, a crew cannot navigate to it, and labelling it
    "Address" is a claim the value does not support.

    ⚠️ Detected by EXACT COMPARISON against the entry's own `module_id`, not by
    pattern-matching the id format -- a regex would silently stop working the
    day the format changes, and would then start printing grid keys again.
    """
    a = (entry.address or "").strip()
    if not a or a == "(unaddressed)":
        return None
    if entry.module_id and a == str(entry.module_id).strip():
        return None            # a bare grid position wearing an address label
    return a


def image_provenance_lines(entries) -> "list[str]":
    """How the crop pairs in this document were built.

    ⛔ Every finding here is a THERMAL crop beside a VISIBLE crop, and the
    inspector confirmed it by judging the two together. If they do not show the
    same glass, every verdict in the document rests on a comparison that was
    never actually made — and until now the bundle recorded nothing about which
    mapping produced the pair.

    The versions are stated, not summarised, because the reader who needs them
    is checking a specific claim. Where a bundle mixes versions that is said
    outright: crops built by different mappings are not comparable to each
    other, and a document that averaged over that difference would hide the one
    thing worth knowing.
    """
    grids = sorted({e.crop_grid_version for e in entries if e.crop_grid_version})
    maps = sorted({e.visible_mapping_version for e in entries
                   if e.visible_mapping_version})
    if not grids and not maps:
        return []

    out = ["", "## How the images in this document were produced", ""]
    if maps:
        out.append(
            "Each finding shows a thermal crop and a visible crop of the same "
            "module. The mapping that pairs them is recorded here so the "
            "alignment can be checked rather than assumed:"
        )
        out.append("")
        out += [f"* Thermal→visible mapping: `{m}`" for m in maps]
        if len(maps) > 1:
            out += [
                "",
                "⚠️ **This bundle mixes more than one mapping.** Crops built by "
                "different mappings are not comparable to each other, and "
                "findings from the older one should be re-reviewed before "
                "they are acted on.",
            ]
    if grids:
        out.append("")
        out += [f"* Crop grid: `{g}`" for g in grids]
        if len(grids) > 1:
            out += [
                "",
                "⚠️ **This bundle mixes more than one crop grid.** A module "
                "identifier means different glass under a different grid.",
            ]
    return out


def render_screening_report(
    entries: Sequence[ScreeningEntry],
    *,
    site_name: str,
    flight_date: str,
    not_looked_for: Sequence[str],
    present_but_not_screened: Sequence[str],
    reviewed_count: int,
) -> str:
    """The deliverable's text. The disclosures have NO DEFAULT on purpose.

    The disclosure is the load-bearing half of this document: without it a
    ranked list of real defects reads as a complete list of defects. Making it a
    required argument means a caller cannot drop it by forgetting it.
    """
    if not not_looked_for:
        raise ScreeningClaimError(
            "not_looked_for is empty. A screening deliverable must state what it "
            "did not look for — without it, a list of real findings reads as a "
            "complete list of findings."
        )

    lines = [
        f"# Thermal screening — {site_name}",
        "",
        f"Flight date: {flight_date}",
        "",
        # ⛔ THE COVER STANDFIRST, and it is authored HERE on purpose.
        # It is a customer-facing CLAIM about what this document is, so it
        # belongs beside `assert_no_money_or_count` and the rest of the
        # gates - not in the PDF renderer, which is a presentation layer
        # and must never author a claim. `> ` is the only marker the
        # renderer treats as a standfirst.
        "> A prioritised triage list of thermal anomalies confirmed by an "
        "inspector. It is not a complete list of the defects on this site, "
        "and it states no total and no energy or revenue loss.",
        "",
        "## What this is",
        "",
        "A **prioritised triage list**. Every entry below was reviewed and",
        "confirmed by an inspector — these are not model predictions.",
        "",
        # 🔴 SAY WHAT THE ORDERING IS. This read "ordered so the entries most
        # likely to need attention come first", which a utility engineer reads
        # as severity — and it is not. `rank_confirmed` sorts on the artifact
        # rejector's score: least artifact-like first, i.e. most likely to be a
        # REAL thermal feature. Measured on the delivered block 087 bundle,
        # Pearson r between rank and ΔT is +0.199 — very slightly POSITIVE, so
        # later entries run marginally hotter. Rank 1 was 7.8 K; rank 8 was
        # 17.8 K. The sentence was the one false statement in the document, and
        # it was falsifiable by a reader in thirty seconds on page one.
        "Entries are ordered by **how confident we are that the thermal feature",
        "is real**, most confident first — not by severity and not by",
        "temperature. Rank 1 is the entry least likely to be a reflection or",
        "other artifact; it is not the hottest, and it is not necessarily the",
        "most urgent. The temperature rise is stated on every entry so the list",
        "can be re-ordered on severity by whoever plans the work.",
        "",
        "## What this is NOT",
        "",
        "This is **not a complete list of the defects on this site**. It reports",
        "what was found and verified, not everything that exists. It carries no",
        "estimate of energy or revenue loss.",
        "",
        # 🔴 CHANGED 2026-09-16 (owner decision, docs/scoping/zeitview-shaped-
        # report-2026-09-16.md). This paragraph used to say "no total is stated
        # anywhere in this document". The PDF now prints census counts of
        # detector output, produced ONLY by tnv/census.py and printed only with
        # that module's qualifiers. This markdown is a build artefact, and it
        # must not contradict the PDF beside it.
        "Any total printed in the PDF is a count of modules the detector",
        "flagged plus the modules an inspector confirmed, and is qualified as",
        "such where it appears; it is not a defect census, because the",
        "detector's recall is not measured.",
        "",
        f"Entries below: {len(entries)} (a review depth chosen for this",
        f"inspection, from {reviewed_count} findings examined).",
        "",
        "## What was not looked for",
        "",
    ]
    lines += [f"* {item}" for item in not_looked_for]
    if present_but_not_screened:
        # 🔴 Both halves, or the document misleads either way. See
        # `_classes_present_but_not_screened`.
        lines += [
            "",
            "## Present in this list, but not systematically screened for",
            "",
            "The detector has no producer for the classes below. Entries",
            "carrying them were surfaced by a different detector and then",
            "identified by the inspector reviewing them. Their presence here is",
            "**not** evidence that the site was screened for them, and the",
            "absence of such an entry on any given row is not evidence that row",
            "is free of them.",
            "",
        ]
        lines += [f"* {item}" for item in present_but_not_screened]
    lines += image_provenance_lines(entries)
    lines += ["", "## Findings, in review order", ""]
    if not entries:
        lines.append("_No findings were confirmed in this review._")
    for e in entries:
        loc = f"{e.lat:.6f}, {e.lon:.6f}" if e.lat is not None and e.lon is not None else "not located"
        dt = f"{e.delta_t_c:.1f} K" if e.delta_t_c is not None else "not recorded"
        lines += [
            f"### {e.rank}. {e.verdict_class or 'thermal anomaly'}",
            "",
        ]
        # 🔴 THE AS-BUILT CIRCUIT FIRST, when there is one. It is the only
        # field on this finding a crew can navigate by: the coordinate is
        # metre-grade (no RTK on these flights) against a 4.77 m tracker pitch,
        # so it locates the general area and not the module. The circuit is
        # exact because it comes from the customer's own DC schedule.
        if e.asset_address:
            lines.append(f"* Circuit: {e.asset_address}")
        # The coordinate still goes in -- it is what a pilot re-flies to, and
        # dropping it would remove the only field that ties the finding to the
        # earth -- but it is no longer the primary locator when a circuit
        # exists.
        lines.append(f"* Location: {loc}")
        # 🔴 Only print a plant address when there IS one. See `plant_address`:
        # the bare `module_id` this used to print is a frame hash and a grid
        # index.
        addr = plant_address(e)
        if addr:
            lines.append(f"* Plant address: {addr}")
        lines += [
            f"* Temperature rise: {dt}",
        ]
        basis = delta_t_basis_note(e)
        if basis:
            lines.append(basis)
        lines += [
            f"* Suggested action: {suggested_action(e)}",
        ]
        # The images, side by side. A thermal crop alone cannot show a crew
        # that the warm patch is glass rather than dirt; the pair can, and the
        # RGB is what makes a finding checkable without a site visit.
        imgs = []
        for label, src in (("thermal", e.thermal_thumbnail), ("visible", e.rgb_thumbnail)):
            if src:
                imgs.append(f"![{label} crop, finding {e.rank}]"
                            f"({IMAGE_SUBDIR}/{Path(str(src)).name})")
        if imgs:
            lines += ["", " ".join(imgs)]
        elif e.thermal_thumbnail is None and e.rgb_thumbnail is None:
            # ⚠️ Stated, never silent. A finding with no image cannot be checked
            # by the reader, and its absence must not look like an oversight.
            lines += ["", "_No crop image was produced for this finding._"]
        lines.append("")
    return "\n".join(lines)


def write_screening_export(
    site_dir: Path | str,
    entries: Sequence[ScreeningEntry],
    *,
    site_name: str,
    flight_date: str,
    not_looked_for: Sequence[str],
    present_but_not_screened: Sequence[str],
    reviewed_count: int,
    site_cfg: Optional[dict] = None,
    detections: Optional[dict] = None,
    census=None,
    list_entries: Optional[Sequence[ScreeningEntry]] = None,
) -> Path:
    """Write the screening report under ``deliverable_unpublishable/screening/``.

    Returns the directory written. Raises :class:`ScreeningClaimError` rather
    than writing anything if a forbidden field reaches an outbound row.

    ``site_cfg``, ``detections`` and ``census`` feed the PDF (the document a
    customer opens, rendered by :mod:`tnv.screening_document`). When
    ``census`` is None it is computed from the site's analysis; when the
    site has no analysis on disk (unit tests, a hand-built bundle) the counts
    fall back to the confirmed entries alone and the document says so.
    """
    from dataclasses import asdict

    rows = [asdict(e) for e in entries]
    assert_no_money_or_count(rows)          # before any file exists
    assert_deliverable_stage(entries)       # ...and so is this

    out = Path(site_dir) / "deliverable_unpublishable" / SCREENING_SUBDIR
    out.mkdir(parents=True, exist_ok=True)

    # 🔴 COPY the crops in, so the folder that goes to a customer is
    # self-contained. Referencing `../../analysis/thumbnails/` renders as broken
    # images the moment the folder is emailed or zipped -- which reads as "the
    # pictures were lost", worse than never having sent any.
    #
    # 488 of 488 confirmed findings on block 087 have BOTH a thermal and an RGB
    # crop, and 32,710 crops sit in analysis/thumbnails/. The report embedded
    # none of them until 2026-08-31: the images existed and the document did
    # not show them.
    import shutil

    img_dir = out / IMAGE_SUBDIR
    img_dir.mkdir(exist_ok=True)
    copied = missing = 0
    for e in entries:
        for src in (e.thermal_thumbnail, e.rgb_thumbnail):
            if not src:
                continue
            p = Path(site_dir) / "analysis" / str(src)
            if p.is_file():
                shutil.copy2(p, img_dir / p.name)
                copied += 1
            else:
                # Counted, never silent. A finding whose crop did not copy
                # renders a broken image, and the count is how anyone finds out.
                missing += 1
    if missing:
        logger.warning(
            "%d crop image(s) referenced by the screening export could not be "
            "found under %s/analysis/ and were NOT copied; those findings will "
            "render a broken image in the report.", missing, site_dir)
    logger.info("screening export: copied %d crop image(s) into %s",
                copied, img_dir)

    # 🔴 AND REMOVE WHAT THIS EXPORT DID NOT WRITE. The copy above is
    # additive, so re-exporting after a re-detect left every previous run's
    # crops behind. Measured on block 087 on 2026-09-06: 596 PNGs in a folder
    # whose report references 296 -- half the images a customer would receive
    # belonged to a superseded export, showing findings that are not in the
    # document they arrived with.
    #
    # ⚠️ This is a CUSTOMER-FACING folder that gets zipped and sent, so the
    # stale files are not merely clutter: they are imagery of findings the
    # report does not stand behind, delivered alongside findings it does. A
    # reader cannot tell which is which, and neither can the sender.
    #
    # ⛔ SCOPED, so this can never be a general delete. It removes only files
    # DIRECTLY IN the export's own image subdirectory, only those this run did
    # not just write, and it never recurses. Anything a human put there
    # deliberately is at risk, so it is logged by name-count rather than
    # removed in silence.
    stale = 0
    try:
        keep = {(img_dir / Path(str(src)).name)
                for e in entries
                for src in (e.thermal_thumbnail, e.rgb_thumbnail) if src}
        for existing in img_dir.iterdir():
            if existing.is_file() and existing not in keep:
                existing.unlink()
                stale += 1
    except OSError as exc:
        # A folder that cannot be tidied is still a correct deliverable -- the
        # report and its own images are already written. Say so and continue.
        logger.warning("could not remove superseded crops from %s: %s",
                       img_dir, exc)
    if stale:
        logger.info(
            "screening export: removed %d superseded crop image(s) left by an "
            "earlier export, so the folder holds only this report's imagery.",
            stale)
    (out / "screening-report.md").write_text(
        render_screening_report(
            entries, site_name=site_name, flight_date=flight_date,
            not_looked_for=not_looked_for,
            present_but_not_screened=present_but_not_screened,
            reviewed_count=reviewed_count,
        ),
        encoding="utf-8",
    )
    # 🔴 A markdown file plus a 296-image folder is not something you email a
    # utility: most recipients see raw `![...](images/...)` syntax and the
    # crops -- the entire evidentiary basis of every finding -- do not render.
    # The first bundle sent to a customer went out in exactly that form.
    #
    # ⭐ 2026-09-16: the PDF is now the structured document the customer asked
    # for (cover, terms, contents, summary with counts, definitions, class
    # cards, list), rendered by tnv.screening_document from the SAME gated
    # entries plus a Census. The markdown above stays as a build artefact and
    # as the freshness reference `--package` checks the PDF against.
    # ⛔ The INPUTS to the document are resolved OUTSIDE the try below. A
    # census that cannot be computed, a class with no customer copy, an
    # unreadable site.toml are not "no browser" — they are refusals, and the
    # first cut of this block caught them all as "markdown bundle intact".
    from tnv.screening_document import (render_screening_document,
                                        provenance_for)

    cfg = site_cfg if site_cfg is not None else _site_cfg_or_minimal(
        Path(site_dir), site_name=site_name, flight_date=flight_date)
    if census is None:
        census = _census_or_confirmed_only(Path(site_dir), entries)
    provenance = provenance_for(Path(site_dir), entries)
    try:
        if render_screening_document(
                out, entries=entries, census=census, site_cfg=cfg,
                site_dir=Path(site_dir), not_looked_for=not_looked_for,
                present_but_not_screened=present_but_not_screened,
                reviewed_count=reviewed_count,
                provenance=provenance,
                detections=detections, list_entries=list_entries) is None:
            logger.warning(
                "screening export: no PDF was produced. The markdown bundle is "
                "complete, but DO NOT SEND IT AS-IS — the crops will not "
                "render for the recipient."
            )
    except StalePdfError:
        # ⛔ PROPAGATE. The broad catch below exists so a missing browser
        # cannot cost the operator a complete markdown bundle - a fair trade,
        # because that bundle is merely incomplete. This exception means the
        # bundle is SELF-CONTRADICTORY: a regenerated markdown beside a
        # previous PDF. Swallowing it is what let a stale PDF sit on disk
        # looking finished, and the CLI then printed "wrote ..." and exited 0.
        raise
    except (FileNotFoundError, RuntimeError, OSError):
        # A missing or failing BROWSER must not cost the operator a complete
        # markdown bundle. Anything else — a refused render, a template
        # error, a missing class card — propagates: those are defects in the
        # document, not in the machine, and a bundle that quietly lacks its
        # PDF over one of them reads as "no Edge here" to the next reader.
        from tnv.screening_document import RenderRefused
        exc = sys.exc_info()[1]
        if isinstance(exc, RenderRefused):
            raise
        logger.warning("screening PDF render failed; markdown bundle intact",
                       exc_info=True)

    (out / "README.txt").write_text(
        "SCREENING DELIVERABLE — this IS for the customer.\n\n"
        "It sits inside deliverable_unpublishable/ because the detector is not\n"
        "yet promoted to -prod, and that directory's own README correctly says\n"
        "its punch-list exports must not be delivered. This subdirectory is a\n"
        "different artefact making narrower claims, and it is deliverable.\n\n"
        "What it claims:\n"
        "  - every listed finding was confirmed by a human inspector;\n"
        "  - the ordering is informative (measured on a random hold-out);\n"
        "  - the counts pages are the detector's output plus the confirmed\n"
        "    modules, by class and tier, printed WITH the sentences\n"
        "    tnv/census.py attaches (unreviewed model output; recall\n"
        "    unmeasured; the tolerance band the count moves across).\n\n"
        "What it does NOT claim:\n"
        "  - completeness. It is not a defect census; recall is not measured;\n"
        "  - any energy or revenue loss figure;\n"
        "  - that the listed items are the site's worst faults. They are the\n"
        "    highest-ranked entries in a list the detector was able to produce.\n\n"
        "screening-list.xlsx beside this file carries the full confirmed list\n"
        "(the same rows as the PDF's landscape appendix) for hand-over on\n"
        "request; --package still stages the PDF only (ADR-0035 D1).\n\n"
        "See docs/scoping/screening-product-2026-08-22.md (D-SP1, D-SP2) and\n"
        "docs/scoping/zeitview-shaped-report-2026-09-16.md (the counts decision).\n",
        encoding="utf-8",
    )

    # 🔴 THE RECORD OF WHAT WAS SEALED. ADR-0035 Rule 1 says `--package` must
    # "read `entries.json` back and re-run the gates on what it is about to
    # seal" — but `entries.json` was SUBSTATION-ONLY. Solar wrote a markdown, a
    # PDF, a README and crops, and nothing structured, so Rule 1 was
    # unimplementable here as written and `--package` sealed whatever the
    # directory happened to contain: precisely the thing the rule forbids by
    # name.
    #
    # ⚠️ A BUILD INPUT, NOT A DELIVERABLE. D1 is unchanged — the PDF is the
    # only file that leaves. This sits beside the markdown and the crops as
    # something the packager reads, never something a recipient receives.
    #
    # ⛔ Written from the SAME `rows` the gates ran on above, so it cannot
    # describe a different set of findings than the one that passed.
    # ⚠️ The ISSUE the document was rendered with, recorded beside the rows.
    # `--package` names and manifests the issue from the LIVE site.toml; the
    # cover carries the issue baked at render time. Without this record a
    # config edit between the two produces an "-issue2" file whose cover says
    # otherwise, and nothing in the pipeline can notice. The packager compares.
    issue, supersedes = report_issue_of(cfg)
    (out / ENTRIES_FILENAME).write_text(
        json.dumps({"entries": rows, "issue": issue, "supersedes": supersedes or None},
                   indent=2), encoding="utf-8")
    return out


def _site_cfg_or_minimal(site_dir: Path, *, site_name: str,
                         flight_date: str) -> dict:
    """`site.toml` when the bundle sits in a real site, else the two facts
    the caller already supplied. Never a placeholder customer name."""
    p = site_dir / "site.toml"
    if p.is_file():
        try:
            import tomllib
            with open(p, "rb") as f:
                return tomllib.load(f)
        except (OSError, ValueError):
            logger.warning("could not read %s; rendering with minimal site "
                           "facts", p, exc_info=True)
    return {"site": {"name": site_name, "short_id": site_dir.name},
            "flight": {"date": flight_date}, "customer": {}}


def _census_or_confirmed_only(site_dir: Path, entries: Sequence[ScreeningEntry]):
    """The site's census, or — when there is no analysis on disk — counts of
    the confirmed entries alone, saying so. Never silently empty."""
    from tnv.census import compute_census, census_from_entries

    if (site_dir / "analysis" / "anomalies.json").is_file():
        return compute_census(site_dir)
    return census_from_entries(entries)


__all__ = [
    "DELIVERABLE_STAGES",
    "FORBIDDEN_FIELDS",
    "assert_deliverable_stage",
    "is_deliverable_stage",
    "SCREENING_SUBDIR",
    "ScreeningClaimError",
    "ScreeningEntry",
    "assert_no_money_or_count",
    "rank_confirmed",
    "report_issue_of",
    "slugify_name",
    "render_screening_report",
    "write_screening_export",
]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

#: How many confirmed findings a screening export carries by default. The
#: deliverable is a TRIAGE list, not a census — the whole point is that it is
#: short enough for a crew to work through. Overridable per run.
DEFAULT_TOP_N = 150


def _classes_present_but_not_screened(class_config: dict, anomalies: dict,
                                     entries: "Sequence[ScreeningEntry]") -> list[str]:
    """Classes carried by entries in THIS list that the detector cannot produce.

    🔴 The other half of a disclosure that was briefly a self-contradiction, and
    then briefly a worse thing than that.

    `bypass_diode` has no producer: the detector emits it never, and measured
    recall on sub-module geometry is ~10%. But 42 block-087 entries carry it as
    an OPERATOR verdict class — found because they tripped some other head, then
    relabelled by an inspector who could see what it was. So:

    * listing it under "what was not looked for" contradicted the 42 entries
      printed on the same page, and :func:`_classes_not_screened` was correctly
      changed to exclude operator-assigned classes;
    * but simply dropping it made the document **more** misleading, not less. A
      reader who sees 42 bypass-diode findings and no caveat concludes the site
      was screened for bypass diodes. It was not.

    Both statements are true and the customer needs both. This function supplies
    the second: *these classes appear here, and their appearing here is not
    coverage.* Absence of a class from a row is not evidence the row is clean.
    """
    model_produced = {str(a.get("class_slug")) for a in anomalies.values()
                      if isinstance(a, dict) and a.get("class_slug")}
    present = {str(e.verdict_class) for e in entries if e.verdict_class}
    out = []
    for slug in sorted(present - model_produced):
        cfg = (class_config or {}).get(slug)
        label = str((cfg or {}).get("label") or slug)
        out.append(label)
    return out


def _classes_not_screened(class_config: dict, anomalies: dict,
                          entries: "Sequence[ScreeningEntry]" = ()) -> list[str]:
    """Configured classes this run produced NOTHING for.

    🔑 The report's scope statement must be built from the TAXONOMY minus what
    was produced, never from a Counter over the records that exist. A class with
    no producer at all appears in neither the delivered nor the withheld list,
    so counting records makes the classes the platform cannot see the ones it
    never mentions — the absence rendering as "fine" again.

    Reject-severity classes are left out: "we did not look for false positives"
    is not a scope limitation a customer needs told.

    ⚠️ A class an operator ASSIGNED is also excluded, even where the model has no
    producer for it. Caught by reading the first real export: the detector never
    emits `bypass_diode`, so the taxonomy check correctly listed it as not
    screened — while 42 entries below carried it as an operator verdict class,
    and the document contradicted itself on the same page. The scope line has to
    mean "not screened for AND not in this list", which is what a reader takes
    it to mean.
    """
    from tnv.classify import classes_with_no_producer

    produced = {str(a.get("class_slug")) for a in anomalies.values()
                if isinstance(a, dict) and a.get("class_slug")}
    produced |= {str(e.verdict_class) for e in entries if e.verdict_class}
    # Delegated so the census report and this export cannot drift apart again.
    return classes_with_no_producer(class_config, produced)



#: Where a packaged deliverable is staged for hand-off. ADR-0035 D3: a new
#: top-level sibling, NOT a subdirectory of `deliverable/` or
#: `deliverable_unpublishable/`.
#:
#: Those two name CLAIM STRENGTH — "cleared by model stage" / "not cleared" —
#: and the screening bundle's whole premise is a third claim strength that
#: neither name describes. `outbox/` names STATE: staged for egress. It
#: composes with either.
#: Where the contested-module worksheet is written. `review_queue/` because it
#: is an OPERATOR artefact: it names unsettled judgements and must never be
#: mistaken for something a customer receives.
CONTESTED_WORKSHEET = "contested-modules.md"


#: Which alternatives a class-review page offers. The decision is always
#: between a class and the ones its own signature names, so offering the whole
#: taxonomy would bury the two that matter.
_REVIEW_ALTERNATIVES: dict = {
    "bypass_diode": ("multi_cell_hotspot", "single_cell_hotspot"),
    "multi_cell_hotspot": ("bypass_diode", "single_cell_hotspot"),
    "single_cell_hotspot": ("multi_cell_hotspot", "bypass_diode"),
}


def class_review_groups(adjudications: dict, detections: dict,
                        class_slug: str) -> list:
    """Every confirmed finding of ``class_slug``, grouped by physical module.

    🔴 WHY A CLASS GETS RE-REVIEWED. `bypass_diode` carries derate 0.333
    against multi-cell's 0.1 and single-cell's 0.05, and the difference between
    them is a SHAPE the class did not state until 2026-09-10: a conducting
    diode takes out one substring, so it reads as a band across ~1/3 of the
    module. Measured on block 087 the day the criterion was written down, 16 of
    23 diode findings do not span a substring and 21 of 23 sit below the
    class's own 15 K floor.

    ⛔ THIS SELECTS, IT DOES NOT JUDGE. Findings that clear the bar are
    included too — the reviewer needs the contrast, and clearing an extent
    threshold is not by itself a diode. Nothing here changes a class.

    ⚠️ Findings whose verdict does not join a current detection are OMITTED,
    because there is no crop to look at. They are counted by the caller so the
    omission is a stated number rather than a quiet shrink.
    """
    by_module: dict = {}
    for r in detections.values():
        m = r.get("module_id")
        if m:
            by_module[m] = None if m in by_module else r

    alts = _REVIEW_ALTERNATIVES.get(class_slug, ())
    groups: dict = {}
    unjoined = 0
    for did, v in (adjudications or {}).items():
        if not isinstance(v, dict) or v.get("verdict") != "confirmed":
            continue
        if str(v.get("verdict_class") or "") != class_slug:
            continue
        det = detections.get(did) or by_module.get(str(v.get("module_id") or ""))
        if det is None:
            unjoined += 1
            continue
        key = _dedupe_key(det)
        g = groups.setdefault(key, {
            "key": key,
            "module_id": det.get("module_id"),
            "classes": [class_slug, *alts],
            "observations": [],
        })
        g["observations"].append({
            "adjudication_id": did,
            "verdict_class": class_slug,
            "decided_at_utc": v.get("decided_at_utc"),
            "module_id": det.get("module_id"),
            "delta_t_c": det.get("delta_t_c"),
            "artifact_score": det.get("artifact_score"),
            "source_frame_name": det.get("source_frame_name"),
            "thermal_thumbnail": det.get("thermal_thumbnail"),
            "rgb_thumbnail": det.get("rgb_thumbnail"),
            "lat": det.get("centroid_lat"),
            "lon": det.get("centroid_lon"),
            "defect_extent_m": defect_extent_m(det),
            "n_hot_components": det.get("n_hot_components"),
        })
    for g in groups.values():
        g["observations"].sort(key=lambda o: -(o.get("delta_t_c") or 0.0))
    out = sorted(groups.values(),
                 key=lambda g: (g["observations"][0].get("defect_extent_m")
                                if g["observations"][0].get("defect_extent_m")
                                is not None else 9e9))
    if unjoined:
        logger.warning(
            "%d confirmed %s verdict(s) do not join a detection in this run "
            "and are NOT on the review page — there is no crop to show. They "
            "keep their class until the detector fires on that glass again.",
            unjoined, class_slug)
    return out


def write_contested_worksheet(site_dir: "Path | str", groups: list) -> Path:
    """Write the re-adjudication worksheet for contested modules.

    🔴 THE CONFLICT IS A QUEUE DEFECT, NOT INSPECTOR ERROR, and the worksheet
    exists because of that. The review queue keys on `module_id`, which is
    FRAME-LOCAL — so one physical module appears as several independent queue
    items, at different points in the queue, showing crops taken from different
    angles. The reviewer judged each on its merits and **was never shown that
    they were the same glass.**

    Measured on block 087: 11 modules carry conflicting confirmed classes, and
    the disagreements are not random — 7 are `bypass_diode` vs
    `multi_cell_hotspot` (a diode activation warms a whole substring, which is
    what a multi-cell hotspot looks like) and 4 are `multi_cell` vs
    `single_cell` (an extent call). Both are confusable pairs, seen from
    different angles, one at a time.

    ⛔ NOTHING MECHANICAL CAN SETTLE THEM, and this function does not try.
    Measured on the same 11: a later-verdict-wins rule is inapplicable (0 of 11
    have differing timestamps on every verdict — `save_adjudications` stamps at
    SAVE time, so one session writes one instant across everything it touched),
    and majority vote leaves 6 of 11 tied. Picking by ΔT would be this
    codebase's own fabrication pattern wearing a heuristic.

    So the worksheet puts every observation of one module on one page, with its
    crops, and a human settles it.
    """
    site_dir = Path(site_dir)
    # ⛔ The queue's own constant, not a literal. Two modules naming one
    # directory differently is how `substation_review_queue/` was reported as
    # `review_queue/` in a platform review.
    from tnv.review_queue import REVIEW_QUEUE_DIRNAME

    out_dir = site_dir / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / CONTESTED_WORKSHEET

    lines = [
        "# Contested modules — re-adjudication worksheet",
        "",
        "⛔ **OPERATOR ARTEFACT. NOT FOR A CUSTOMER.** Every module below is "
        "withheld from the screening export until it is settled.",
        "",
        "Each of these is ONE physical module that was confirmed as two "
        "different classes on different passes. That is not an inspector "
        "mistake: the review queue shows one crop at a time, keyed by a "
        "frame-local id, so the same module came up several times as separate "
        "items and there was no way to see they were the same glass.",
        "",
        "Open the crops for a module side by side, decide one class, then:",
        "",
        "```",
        "python -m tnv screening <site_dir> --resolve <module-key>=<class>",
        "```",
        "",
        "%d module(s) to settle." % len(groups),
        "",
    ]
    for n, g in enumerate(groups, 1):
        lines += [
            "---",
            "",
            "## %d. %s" % (n, " vs ".join(g["classes"])),
            "",
            "* Module key: `%s`" % g["key"],
            "* Observations: %d" % len(g["observations"]),
            "",
        ]
        for obs in g["observations"]:
            dt = obs.get("delta_t_c")
            lines.append(
                "* **%s** — %s, frame `%s`%s"
                % (obs.get("verdict_class") or "?",
                   ("%.1f K" % dt) if dt is not None else "no ΔT",
                   obs.get("source_frame_name") or "?",
                   (", decided %s" % obs["decided_at_utc"])
                   if obs.get("decided_at_utc") else ""))
            for kind in ("thermal_thumbnail", "rgb_thumbnail"):
                rel = obs.get(kind)
                if rel:
                    lines.append("    * %s: `analysis/%s`"
                                 % (kind.split("_")[0], rel))
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info("wrote %s (%d contested module(s))", path, len(groups))
    return path


def resolve_contested_module(site_dir: "Path | str", module_key: str,
                             verdict_class: str) -> int:
    """Settle one contested module: one class across all its observations.

    ⭐ THIS IS THE OPERATION THE DATA MODEL SHOULD ALWAYS HAVE HAD. A human
    judges a MODULE, and the platform stored that judgement per OBSERVATION —
    so settling a module means writing the same class onto every confirmed
    verdict that lands on it.

    ⚠️ `superseded_verdict_class` records what each one said before. A changed
    human judgement is a fact about the corpus and must not vanish silently —
    the same rule `_merge_onto_existing_module_records` follows for verdicts.

    ⛔ IT ONLY EVER REWRITES `verdict_class`, never `verdict`. Nothing here has
    standing to turn a rejection into a confirmation.

    Returns the number of verdicts updated. Raises `ScreeningClaimError` if the
    key matches nothing or the class is not one the config defines — a typo
    that silently updated zero records would read exactly like success.
    """
    site_dir = Path(site_dir)
    classes = _load_class_config()
    if classes and verdict_class not in classes:
        raise ScreeningClaimError(
            "%r is not a class in config/iec_thresholds.toml. Known: %s"
            % (verdict_class, ", ".join(sorted(classes))))

    from tnv.review_queue import load_adjudications, save_adjudications

    analysis = site_dir / "analysis"
    detections = {r["detection_id"]: r for r in json.loads(
        (analysis / "solar_detections.json").read_text(encoding="utf-8"))}
    backfill_track_ids(detections, site_dir)
    by_module = {}
    for r in detections.values():
        m = r.get("module_id")
        if m:
            by_module[m] = None if m in by_module else r

    adjudications = dict(load_adjudications(site_dir) or {})
    changed = 0
    for did, rec in adjudications.items():
        if not isinstance(rec, dict) or rec.get("verdict") != "confirmed":
            continue
        det = detections.get(did) or by_module.get(str(rec.get("module_id") or ""))
        if det is None or _dedupe_key(det) != module_key:
            continue
        was = rec.get("verdict_class")
        if was == verdict_class:
            continue
        rec = dict(rec)
        rec["verdict_class"] = verdict_class
        if was:
            rec["superseded_verdict_class"] = was
        adjudications[did] = rec
        changed += 1

    if changed == 0:
        raise ScreeningClaimError(
            "no confirmed verdict on this site resolves to module key %r, so "
            "nothing was changed. Re-run `--contested` for the current keys."
            % module_key)

    save_adjudications(site_dir, adjudications)
    logger.info("settled %s as %r across %d observation(s)",
                module_key, verdict_class, changed)
    return changed


def defect_extent_m(det: dict) -> "float | None":
    """How long the localised defect is, in METRES. ``None`` when unmeasured.

    🔴 THE NUMBER THAT DECIDES `bypass_diode` vs `multi_cell_hotspot`, and it
    was on the record all along with nothing reading it. A conducting bypass
    diode takes out one SUBSTRING, so its signature is a band of about a third
    of the module — 0.67 m on this geometry — while a hotspot is a spot.

    ⭐ MEASURED 2026-09-10 across every site: the 31 findings labelled
    `bypass_diode` have a median extent of 0.33 m, only 29% reach one
    substring, and `multi_cell_hotspot` reaches it 77% of the time. On extent
    alone the two labels look close to inverted.

    ⚠️ IT MEASURES THE WINNING COMPONENT, not the whole warm region. If a diode
    warms a substring and the head localises only the hottest cell inside it,
    this reads small for a real diode fault. So it INFORMS the call and must
    never make it — which is why nothing here gates on it.
    """
    bb = det.get("defect_bbox_crop_px")
    if not bb or len(bb) != 4:
        return None
    try:
        from ml.inference.solar.thermal.module_crops import crop_gsd_m_per_px

        x0, y0, x1, y1 = (float(v) for v in bb)
        # A crop is square and the head works in its pixels; 256 is the
        # training geometry every one of them is cut to.
        gsd = crop_gsd_m_per_px((256, 256))
        return round(max(x1 - x0, y1 - y0) * float(gsd), 3)
    except Exception:  # noqa: BLE001 - a review aid, never load-bearing
        return None


def _dedupe_key(det: dict) -> "str | None":
    """What "the same finding" means here: a MODULE, not an observation.

    🔴 `module_id` is `sha256(frame bytes)[:12] + ":r{row}m{index}"` — it names
    one observation in one frame, so the same physical module carries a
    different one in every frame that sees it. `track_id` groups every frame
    that saw that module, and that is the unit a screening list is about: a set
    of modules a crew will visit.

    ⚠️ FALLS BACK, NEVER FAILS. A detection written before tracks were stamped
    has no `track_id`, and keying on `detection_id` there reproduces exactly
    the old observation-level behaviour rather than dropping a finding. Callers
    reading from disk should run `backfill_track_ids` first.
    """
    return det.get("track_id") or det.get("detection_id")


def backfill_track_ids(detections: dict, site_dir: "Path | str") -> int:
    """Fill `track_id` on detections written before the field existed.

    ⛔ SAME SHAPE AS `backfill_loss_estimates`. `solar_detections.json` is
    written once at detect time and read on every later run, so a field added
    later is absent from every file already on disk — fixing the writer repairs
    the NEXT flight and none of the existing ones.

    ⭐ The grouping is not recomputed: `analysis/frame_tracks.json` is the same
    artefact detect wrote the stamp from, so a backfilled record and a freshly
    stamped one are identical. That is the property worth having — the repair
    cannot drift from the thing it repairs.

    Returns the number filled. Never raises: a missing or unreadable tracks
    file leaves `_dedupe_key` on its observation-level fallback, which is where
    it was before.
    """
    filled = 0
    try:
        doc = json.loads((Path(site_dir) / "analysis" / "frame_tracks.json")
                         .read_text(encoding="utf-8"))
        for track in doc.get("tracks") or []:
            tid = track.get("track_id")
            if not tid:
                continue
            for did in track.get("detection_ids") or []:
                det = detections.get(str(did))
                if det is not None and not det.get("track_id"):
                    det["track_id"] = tid
                    filled += 1
    except Exception:  # noqa: BLE001 - see docstring
        logger.debug("no frame_tracks.json to backfill track ids from",
                     exc_info=True)
        return 0
    if filled:
        logger.info(
            "backfilled track_id onto %d detection(s) from frame_tracks.json "
            "(written before the field existed)", filled)
    return filled


def report_issue_of(site_cfg: dict) -> "tuple[Optional[int], str]":
    """``(issue, supersedes)`` from ``[report]`` in site.toml, validated ONCE.

    The cover line, the outbox filename, the manifest and the audit record all
    print this pair; two readers coercing it differently printed "Issue 2.5"
    on a cover whose file was named "-issue2" in review. An issue is a positive
    integer (a numeric string is accepted; a bool, a float, a date or a word
    is refused with :class:`ScreeningClaimError`); ``supersedes`` is printed
    as text, so a TOML date is fine.
    """
    report = (site_cfg or {}).get("report", {}) or {}
    raw = report.get("issue")
    issue: Optional[int] = None
    if raw is not None and raw != "":
        if isinstance(raw, bool) or not isinstance(raw, (int, str)):
            raise ScreeningClaimError(
                "[report].issue must be a positive integer, got %r" % (raw,))
        try:
            issue = int(str(raw).strip())
        except ValueError:
            raise ScreeningClaimError(
                "[report].issue must be a positive integer, got %r" % (raw,)) from None
        if issue < 1:
            raise ScreeningClaimError(
                "[report].issue must be a positive integer, got %r" % (raw,))
    supersedes = str(report.get("supersedes") or "").strip()
    return issue, supersedes


def _egress_recorded(site_dir: Path, sha256: str) -> bool:
    """True iff the LAST line of the site's audit log is a
    `deliverable.egressed` record naming ``sha256``."""
    try:
        lines = (Path(site_dir) / "analysis" / "audit_log.jsonl").read_text(
            encoding="utf-8").strip().splitlines()
        if not lines:
            return False
        last = json.loads(lines[-1])
    except (OSError, ValueError):
        return False
    return (last.get("event_type") == "deliverable.egressed"
            and (last.get("details") or {}).get("sha256") == sha256)


def _resolve_tenant_id(site_cfg: dict, site_dir: Path) -> str:
    """The customer slug, through the same fallbacks `ship()` uses.

    ⛔ `[customer].slug` IS OFTEN ABSENT. Block 087 carries `name` and
    `logo_path` and no slug, so a bare `.get("slug") or ""` recorded an empty
    tenant on the only deliverable the platform has ever sent. An audit record
    that cannot say who received something is not an audit record.

    Falls back to a slugified `[customer].name`, then to the site directory's
    leading token — and returns `"unknown"` rather than `""`, because the empty
    string reads as a field nobody filled in while `unknown` reads as a fact.
    """
    cust = site_cfg.get("customer", {}) or {}
    slug = str(cust.get("slug") or "").strip()
    if slug:
        return slug
    name = str(cust.get("name") or "").strip()
    if name:
        derived = slugify_name(name)
        if derived is None:
            # 🔴 MEASURED 2026-10-04: "Ørsted" with no `[customer].slug`
            # slugged to "rsted" and that went into the egress audit record
            # of the only deliverable the platform has ever packaged. A slug
            # that lost letters is not a tenant; "unknown" reads as a fact
            # and the log says what to set.
            logger.error("customer name %r yields no tenant slug (letters would "
                         "be lost, or it has none); set [customer].slug in "
                         "site.toml (the audit record will say 'unknown')", name)
            return "unknown"
        logger.warning("[customer].slug is not set; the audit record uses %r "
                       "derived from the customer name — set the slug in "
                       "site.toml to match customers/<slug>/", derived)
        return derived
    token = site_dir.name.split("-")[0].strip()
    return token or "unknown"


#: Letters that NFKD does not decompose to an ASCII base but have a settled
#: Latin transliteration. Anything else non-ASCII that survives NFKD is a
#: letter the slug would silently drop, which is the defect this guards.
_SLUG_TRANSLIT = str.maketrans({
    "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE",
    "ß": "ss", "ð": "d", "Ð": "D", "þ": "th", "Þ": "TH", "ł": "l", "Ł": "L",
    "đ": "d", "Đ": "D", "ı": "i",
})


def slugify_name(name: str) -> "Optional[str]":
    """A path-safe tenant slug from a customer name, or None when a letter
    would be LOST in the process (then the caller must refuse, not guess)."""
    import unicodedata
    folded = unicodedata.normalize("NFKD", name.translate(_SLUG_TRANSLIT))
    ascii_only = "".join(ch for ch in folded if not unicodedata.combining(ch))
    # Any remaining non-ASCII letter OR digit would vanish in the regex below
    # (Arabic-Indic and Devanagari digits are not `isalpha`, measured).
    if any(ch.isalnum() and ord(ch) > 127 for ch in ascii_only):
        return None
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")
    return slug or None


def _intended_channel(tenant_id: str) -> str:
    """The channel the customer's stored delivery preference implies.

    ⛔ NEVER A GUESS. `resolve_channel` fails closed for `ship()` because
    picking a channel decides how a customer's data leaves the building. Here
    nothing is being sent, so the honest answer for an unknown preference is
    `"undetermined"` rather than a default — and `usb`, which `ship()` refuses
    because it cannot perform it, is precisely the case where `physical_media`
    is the TRUE label.
    """
    try:
        import tomllib

        from tnv.delivery.ship import _METHOD_TO_CHANNEL, _METHODS_NOT_SHIPPABLE
        from tnv.report import find_repo_root

        path = (find_repo_root() / "customers" / tenant_id / "customer.toml")
        if not path.is_file():
            return "undetermined"
        with open(path, "rb") as fh:
            method = str((tomllib.load(fh).get("delivery", {}) or {})
                         .get("method") or "").strip()
        if method in _METHODS_NOT_SHIPPABLE:
            return "physical_media"
        return _METHOD_TO_CHANNEL.get(method, "undetermined")
    except Exception:  # noqa: BLE001 - a record with "undetermined" beats none
        logger.debug("could not resolve the intended channel", exc_info=True)
        return "undetermined"


def _digest_of(path: Path) -> str:
    """sha256 of the staged file, so the audit record names the exact bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _assert_bundle_still_passes_its_gates(bundle: Path) -> None:
    """Re-run the claim gates on the bundle about to be sealed.

    ⛔ ADR-0035 RULE 1, VERBATIM: `--package` "must never be 'seal whatever is
    in this directory'. A directory can be hand-built or left over from a
    superseded run." The first version of `package_screening_pdf` was exactly
    that — it verified a PDF existed and was newer than its markdown, and
    sealed it. Neither check looks at CONTENT.

    ⭐ WHY THE GATES ARE RE-RUN RATHER THAN TRUSTED. This is the same argument
    `assert_deliverable_stage` already makes one layer down: "a filter that
    only one of two entry points applies is not a gate". `write_screening_export`
    runs both gates before any file exists; everything that happens to the
    directory AFTERWARDS — a hand edit, a partial re-run, a restored backup —
    is invisible to them. Packaging is the last moment anything can be checked.

    🔴 AND THE SAME OBJECTS, NOT A PARALLEL CHECK. `assert_deliverable_stage`
    reads `model_version` off an object, so the rows are wrapped in
    `SimpleNamespace` rather than reimplemented against dicts. A second
    implementation of a gate is how the two drift, and the drift is silent.
    """
    from types import SimpleNamespace

    entries_path = bundle / ENTRIES_FILENAME
    if not entries_path.is_file():
        # ⛔ A bundle with no record of what it sealed cannot be re-checked, and
        # "cannot check" must not read as "checked and fine". Exports written
        # before this file existed land here and need one re-run.
        raise StalePackageError(
            "refusing to package: %s has no %s, so there is no record of what "
            "this bundle claims and the delivery gates cannot be re-checked "
            "against it. Bundles exported before 2026-09-09 predate this file "
            "— re-run `tnv screening <site>`."
            % (bundle, ENTRIES_FILENAME))

    try:
        rows = json.loads(entries_path.read_text(encoding="utf-8"))["entries"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise StalePackageError(
            "refusing to package: %s is unreadable (%s). It is the record of "
            "what this bundle claims; without it nothing can be verified."
            % (entries_path, exc)) from exc

    if not isinstance(rows, list) or not rows:
        # ⛔ AN EMPTY LIST SATISFIES EVERY `for row in rows` GATE. Zero rows
        # would sail through both assertions below and package a PDF whose
        # claims were checked against nothing at all.
        raise StalePackageError(
            "refusing to package: %s lists no entries, so both delivery gates "
            "would pass by having nothing to check." % entries_path)

    assert_no_money_or_count(rows)
    assert_deliverable_stage([SimpleNamespace(**r) for r in rows])
    logger.info("package: re-asserted the claim gates on %d entry/entries",
                len(rows))


OUTBOX_DIRNAME = "outbox"


class StalePackageError(ScreeningClaimError):
    """The PDF being packaged does not match the markdown beside it."""


def package_screening_pdf(site_dir: "str | Path", *,
                          flight_date: str = "",
                          site_slug: str = "",
                          issue: "Optional[int]" = None,
                          supersedes: str = "") -> Path:
    """Stage the screening PDF for hand-off, and record that it left.

    ⭐ ADR-0035 D1: **THE UNIT OF EGRESS IS THE PDF. THERE IS NO ZIP.**
    `README.txt`, `screening-report.md` and `images/` stay where they are as
    BUILD INPUTS and are not sent. The PDF already embeds every crop, so it is
    self-contained; a zip would ship the build directory and invite a recipient
    to open the markdown instead.

    🔴 THIS EXISTS TO REMOVE A NEAR-MISS AT ITS ROOT. Until now the
    bundle was sent by right-clicking a folder in Windows Explorer, and that
    folder sits inside `deliverable_unpublishable/` next to a README saying its
    contents must not be delivered. The unit of transfer becomes a single named
    file in a directory containing nothing barred, so there is no parent folder
    to right-click.

    ⛔ REFUSES a stale PDF. If `screening-report.md` is newer than the PDF,
    the two disagree and the PDF is the one a customer opens — the exact defect
    #813 guards at render time, re-checked here because this is the moment the
    file is committed to.

    ⛔⛔ AND IT RE-ASSERTS THE CLAIM GATES (ADR-0035 Rule 1). The rule says
    packaging "must never be 'seal whatever is in this directory'" — and the
    first version of this function was exactly that: it checked the PDF existed
    and was not stale, and sealed it. A directory can be hand-built, left over
    from a superseded run, or edited between the export and the hand-off, and
    none of those states was detectable here. `entries.json` is read back and
    both gates re-run on what is about to leave.
    """
    site_dir = Path(site_dir)
    bundle = site_dir / "deliverable_unpublishable" / "screening"
    pdf = bundle / "screening-report.pdf"
    md = bundle / "screening-report.md"

    if not pdf.is_file():
        raise ScreeningClaimError(
            "no screening PDF to package at %s. Run `tnv screening <site>` "
            "first; if it rendered no PDF the bundle is markdown-only and must "
            "not be sent — the crops will not render for the recipient." % pdf)

    # ⛔ ABSENCE IS NOT PROOF OF FRESHNESS. The staleness check below was
    # written as `if md.is_file() and md.stat().st_mtime > ...`, so **deleting
    # the markdown made the guard pass**. Every export writes it, so a bundle
    # without one is a bundle somebody has been editing by hand — the state
    # this function exists to refuse, arriving through the check meant to catch
    # it. The failure path produced the value that means "fine".
    if not md.is_file():
        raise StalePackageError(
            "refusing to package: %s is missing, so the PDF cannot be checked "
            "against the report it was rendered from. Every screening export "
            "writes both; a bundle with only one has been altered. Re-run "
            "`tnv screening <site>`." % md.name)

    _assert_bundle_still_passes_its_gates(bundle)

    # ⛔ THE ISSUE THE DOCUMENT CARRIES IS THE ISSUE THE FILE IS NAMED FOR.
    # `entries.json` records what the export rendered; a `[report]` edit after
    # the render (or a bundle rendered before `[report]` existed) is refused
    # rather than sealed under a name the cover contradicts.
    try:
        sealed = json.loads((bundle / ENTRIES_FILENAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sealed = {}
    if "issue" in sealed:
        rendered = (sealed.get("issue"), str(sealed.get("supersedes") or ""))
        asked = ((int(issue) if issue else None), str(supersedes or ""))
        if rendered != asked:
            raise StalePackageError(
                "refusing to package: the document was rendered as issue %r "
                "(supersedes %r) but [report] now says issue %r (supersedes "
                "%r). Re-run `tnv screening <site>` so the cover and the "
                "filename agree." % (rendered[0], rendered[1] or None,
                                     asked[0], asked[1] or None))

    # ⛔ A PDF OLDER THAN ITS SOURCE IS A DIFFERENT DOCUMENT. `mtime` is a
    # weak signal in general, but here the two files are written seconds apart
    # by one function, so a markdown NEWER than the PDF means a regeneration
    # that did not reach the renderer.
    if md.is_file() and md.stat().st_mtime > pdf.stat().st_mtime + 1:
        raise StalePackageError(
            "refusing to package: %s is newer than %s, so the PDF does not "
            "match the report beside it. Re-run `tnv screening <site>`."
            % (md.name, pdf.name))

    outbox = site_dir / OUTBOX_DIRNAME
    outbox.mkdir(parents=True, exist_ok=True)

    slug = site_slug or site_dir.name
    date = flight_date or "undated"
    # ⚠️ The ISSUE is in the name. Measured 2026-10-04: Issue 2 of block 087
    # staged under the same name as Issue 1 and silently replaced it; a
    # recipient holding both files could not tell them apart by name, and
    # nor could the sender. The outbox still holds ONE current file (the
    # sweep below is unchanged); the name and the manifest now say which.
    suffix = ("-issue%d" % int(issue)) if issue else ""
    target = outbox / ("%s-thermal-screening-%s%s.pdf" % (slug, date, suffix))

    # 🔴 SWEEP FIRST. An outbox nobody clears accumulates supersedeed
    # deliverables that all look current — the same stale-artefact class the
    # export already guards one level up, and worse here because every file in
    # this directory is one somebody may send.
    swept = 0
    for old in outbox.iterdir():
        if old.is_file() and old.name not in (target.name, "manifest.json"):
            old.unlink()
            swept += 1
    if swept:
        logger.info("outbox: removed %d superseded file(s) before packaging",
                    swept)

    shutil.copy2(pdf, target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()

    manifest = {
        "packaged_at_utc": datetime.now(timezone.utc).isoformat(),
        "file": target.name,
        "sha256": digest,
        "size_bytes": target.stat().st_size,
        "source": str(pdf.relative_to(site_dir)).replace("\\", "/"),
        "issue": (int(issue) if issue else None),
        "supersedes": (str(supersedes) if supersedes else None),
        # ⚠️ Named so a reader knows what this file is NOT. The bundle it
        # came from is not cleared for delivery; this one artefact is.
        "claim": ("human-confirmed screening list with census counts of "
                  "detector output, qualified as unreviewed model output with "
                  "unmeasured recall; no loss estimate. Not a complete list "
                  "of site defects."),
    }
    (outbox / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8")
    logger.info("packaged %s (%.1f MB, sha256 %s...)",
                target.name, target.stat().st_size / 1e6, digest[:12])
    return target

def cli(argv: "Optional[Sequence[str]]" = None) -> int:
    """``tnv screening <site_dir>`` — write the human-confirmed triage export.

    🔴 This module shipped fully tested with NO caller: absent from the launcher
    table, from `bin/`, and from every GUI panel, so no screening export had
    ever been produced. It is also the one artefact the platform can honestly
    sell today, because it makes a narrower claim than the census report — every
    line human-confirmed, no count, no dollar figure.
    """
    import argparse
    import json

    ap = argparse.ArgumentParser(
        prog="python -m tnv screening",
        description=("Write the human-confirmed screening (triage) export for a "
                     "site. Ranked most-likely-real first; states what was not "
                     "screened; carries no count and no dollar figure."))
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--top-n", type=int, default=DEFAULT_TOP_N,
                    help=f"how many confirmed findings to carry (default {DEFAULT_TOP_N})")
    ap.add_argument(
        "--package", action="store_true",
        help=("Stage the already-built PDF for hand-off in outbox/ with a "
              "sha256 manifest, and record the egress. Does not re-run the "
              "export. ADR-0035 D1: the unit of egress is the PDF, not the "
              "folder."))
    ap.add_argument("--max-fabricated-fraction", type=float, default=None,
                    help=("drop entries whose module crop was more than this "
                          "fraction invented by the warp's edge smear"))
    ap.add_argument(
        "--contested", action="store_true",
        help=("write review_queue/contested-modules.md: the modules confirmed "
              "as two different classes on different passes, each with all of "
              "its observations and crops so one call can be made. They are "
              "withheld from the export until settled."))
    ap.add_argument(
        "--review-class", metavar="SLUG", default=None,
        help=("write a review page for every confirmed finding of SLUG, with "
              "its measured extent against the class's own signature. For "
              "re-checking a class whose criterion was written down after the "
              "findings were labelled."))
    ap.add_argument(
        "--resolve", action="append", metavar="KEY=CLASS", default=None,
        help=("settle one contested module: write CLASS onto every confirmed "
              "verdict on it, recording what each replaced. Repeatable. Take "
              "KEY from --contested."))
    args = ap.parse_args(list(argv) if argv is not None else None)

    site_dir = args.site_dir

    if args.resolve:
        # ⛔ SETTLES VERDICTS AND STOPS. It writes human judgement; rebuilding a
        # deliverable in the same breath would hide which of the two happened
        # if either went wrong.
        total = 0
        for pair in args.resolve:
            key, _, klass = str(pair).partition("=")
            if not key.strip() or not klass.strip():
                print("tnv screening --resolve: expected KEY=CLASS, got %r"
                      % pair, file=sys.stderr)
                return 2
            try:
                n = resolve_contested_module(site_dir, key.strip(),
                                             klass.strip())
            except ScreeningClaimError as exc:
                print("tnv screening --resolve: %s" % exc, file=sys.stderr)
                return 3
            print("settled %s as %s across %d observation(s)"
                  % (key.strip(), klass.strip(), n))
            total += n
        print("tnv screening: %d verdict(s) updated. Re-run the export to "
              "rebuild the document." % total)
        return 0

    if args.package:
        # ⛔ PACKAGING IS NOT BUILDING. `--package` stages what is already
        # on disk; it must never quietly regenerate, because the operator is
        # packaging the artefact they reviewed, not a fresh one that may differ.
        import tomllib as _tomllib

        try:
            with open(site_dir / "site.toml", "rb") as _f:
                _cfg = _tomllib.load(_f)
        except (OSError, ValueError) as exc:
            # ⛔ REFUSE. With `_cfg = {}` this path staged a file named
            # "...-undated.pdf" with the tenant taken from the directory name,
            # the sensitivity defaulted and no issue — and printed "staged".
            print("tnv screening --package: cannot read %s: %s"
                  % (site_dir / "site.toml", exc), file=sys.stderr)
            return 2
        _site = _cfg.get("site", {}) or {}
        try:
            _issue, _supersedes = report_issue_of(_cfg)
            out = package_screening_pdf(
                site_dir,
                flight_date=str((_cfg.get("flight", {}) or {}).get("date") or ""),
                site_slug=str(_site.get("short_id") or site_dir.name),
                issue=_issue,
                supersedes=_supersedes,
            )
        except ScreeningClaimError as exc:
            print("tnv screening --package: %s" % exc, file=sys.stderr)
            return 3

        # ADR-0035 D2: hand-carried egress is an inventoried DLP channel with
        # no tooling. This is that tooling — the record is emitted where the
        # operator commits to sending, not hopefully later.
        try:
            from tnv.audit_log import emit as _emit
            from tnv.delivery.sensitivity import (
                resolve_domain_for_site,
                resolve_sensitivity_class_for_site,
            )

            # 🔴 `domain="solar"` WAS HARDCODED HERE — two lines above a
            # sensitivity class resolved from the site. That is #810's defect
            # (an egress record labelled `domain: solar` on a substation
            # deliverable) sitting inside the fix for #810, on the one field
            # the fix did not cover. Resolved structurally, same as `ship()`.
            # ⛔ THE SHARED RESOLVER, not a second inference. The first cut
            # here reimplemented ship()'s chain and dropped its `or "solar"`
            # tail, so a solar site stamped `domain: "platform"` — LESS
            # accurate than the hardcoded "solar" it replaced. Caught by
            # reading the audit record the corrected Permian bundle emitted.
            _domain = resolve_domain_for_site(_cfg)

            # ⛔ AN EMPTY tenant_id IS NOT A TENANT. Block 087's `[customer]`
            # carries `name` and `logo_path` and NO `slug`, so this recorded
            # `tenant_id: ''` on the only deliverable the platform has ever
            # sent. `ship()` resolves through three fallbacks; this path
            # resolved through none, and an audit record that cannot say WHO
            # received something is not an audit record.
            _tenant = _resolve_tenant_id(_cfg, site_dir)

            _emit(
                site_dir,
                event_type="deliverable.egressed",
                severity="notice",
                tenant_id=_tenant,
                site_id=str(_site.get("short_id") or site_dir.name),
                mission_id=str((_cfg.get("flight", {}) or {}).get("date") or ""),
                domain=_domain,
                actor="operator",
                details={
                    "deliverable_path": str(out),
                    # 🔴 PACKAGING IS NOT TRANSMISSION, AND THIS SAID IT WAS.
                    # `physical_media` was asserted unconditionally, at the
                    # moment a file is staged and BEFORE the operator has
                    # chosen how to send it. That word names a specific set of
                    # DLP controls — FIPS-validated hardware encryption, chain
                    # of custody, NIST 800-88 sanitisation — none of which
                    # staging a file performs. Email the PDF afterwards and the
                    # record affirmatively misdescribes the channel it went by.
                    #
                    # So the record now says what actually happened (a file was
                    # staged) and, separately, the channel the customer's
                    # stored preference IMPLIES — `undetermined` when there is
                    # no preference on file, never a guess.
                    "egress_stage": "packaged_for_handoff",
                    "channel": _intended_channel(_tenant),
                    # 🔴 RESOLVED FROM THE SITE, never defaulted. #810 fixed
                    # exactly this on `ship()`; a second egress path must not
                    # reintroduce the argparse-default failure.
                    "sensitivity_class":
                        resolve_sensitivity_class_for_site(_cfg),
                    # ⚠️ Deliberately absent rather than "". Packaging stages a
                    # file; it does not name a person. The recipient is
                    # recorded by whatever performs the actual hand-off.
                    "recipient_id": None,
                    "sha256": _digest_of(out),
                    "issue": _issue,
                    "supersedes": _supersedes or None,
                },
            )
        except Exception:  # noqa: BLE001 - the file is staged either way
            logger.warning("packaged %s but could not record the egress event",
                           out, exc_info=True)

        # ⛔ STAGING AND RECORDING ARE ONE ACT (ADR-0035 D2). `emit` never
        # raises — a write failure is logged and swallowed — so the record is
        # READ BACK: the last audit line must name these exact bytes, or the
        # operator is told and the exit code says so. A staged file with no
        # record used to end in "staged" and 0.
        if not _egress_recorded(site_dir, _digest_of(out)):
            print("tnv screening --package: %s was staged but NO egress record "
                  "was written to analysis/audit_log.jsonl — do not hand it "
                  "over until the record exists (see the log above)." % out,
                  file=sys.stderr)
            return 4

        print("tnv screening: staged %s" % out)
        return 0

    analysis = site_dir / "analysis"
    try:
        import tomllib
        with open(site_dir / "site.toml", "rb") as f:
            site_cfg = tomllib.load(f)
        adjudications = json.loads(
            (site_dir / "review_queue" / "adjudications.json").read_text(
                encoding="utf-8")).get("adjudications", {})
        detections = {r["detection_id"]: r for r in json.loads(
            (analysis / "solar_detections.json").read_text(encoding="utf-8"))}
        anomalies = {a["id"]: a for a in json.loads(
            (analysis / "anomalies.json").read_text(encoding="utf-8"))}
        # 🔴 Every solar_detections.json on disk predates `track_id`, and the
        # dedupe below is only module-level when that field is present. Without
        # this the correction degrades silently to the old observation-level
        # behaviour on exactly the sites that need it most — the ones already
        # delivered. See `backfill_track_ids`.
        backfill_track_ids(detections, site_dir)
    except (OSError, KeyError, ValueError) as exc:
        print(f"tnv screening: cannot read {site_dir}: {exc}", file=sys.stderr)
        return 2

    classes = _load_class_config()
    # 🔴 The as-built circuit map, when the site has one. This is what turns a
    # coordinate into a work order: these flights carry no RTK, so a finding's
    # lat/lon is metre-grade against a 4.77 m tracker pitch and locates an area,
    # not a module. The circuit comes from the customer's own DC schedule and is
    # exact.
    #
    # ⚠️ A site with no `lbd_zones.json` gets an empty list, every finding gets
    # `asset_address=None`, and the report simply omits the line. That is the
    # honest output for a site whose topology nobody has supplied -- most of
    # them -- and it must never degrade into a placeholder.
    try:
        from tnv.lbd_zones import load_zones
        zones = load_zones(site_dir)
    except Exception:
        logger.exception("as-built zones unavailable; findings will carry no "
                         "circuit rather than a wrong one")
        zones = []
    if zones:
        logger.info("as-built topology loaded: %d circuit(s); findings will "
                    "carry a navigable circuit address", len(zones))
    _collected: dict = {}
    entries = rank_confirmed(
        adjudications, detections, anomalies,
        top_n=args.top_n,
        max_fabricated_fraction=args.max_fabricated_fraction,
        class_config=classes,
        zones=zones,
        collect=_collected,
    )

    if args.review_class:
        # ⛔ WRITES A PAGE AND STOPS, like `--contested`. It is a question about
        # existing labels, not a request to rebuild a deliverable.
        from tnv.contested_review_page import write_contested_review_page

        classes = _load_class_config()
        if classes and args.review_class not in classes:
            print("tnv screening --review-class: %r is not a class in "
                  "config/iec_thresholds.toml. Known: %s"
                  % (args.review_class, ", ".join(sorted(classes))),
                  file=sys.stderr)
            return 2
        backfill_track_ids(detections, site_dir)
        groups = class_review_groups(adjudications, detections,
                                     args.review_class)
        if not groups:
            print("tnv screening: no confirmed %s findings join this run."
                  % args.review_class)
            return 0
        page = write_contested_review_page(site_dir, groups,
                                           heading=args.review_class)
        n_obs = sum(len(g["observations"]) for g in groups)
        print("tnv screening: %d %s finding(s) on %d module(s)"
              % (n_obs, args.review_class, len(groups)))
        print("               open %s" % page)
        return 0

    if args.contested:
        # ⛔ WRITES THE WORKSHEET AND STOPS. `--contested` is a question about
        # what is unsettled, not a request to rebuild a deliverable — and
        # rebuilding one while the operator is still deciding would put a bundle
        # on disk that the next command silently packages.
        groups = _collected.get("contested_groups") or []
        if not groups:
            print("tnv screening: no contested modules — every confirmed "
                  "module carries one class.")
            return 0
        path = write_contested_worksheet(site_dir, groups)
        # ⭐ AND THE PAGE THE OPERATOR ACTUALLY WORKS FROM. The markdown can
        # only name crop paths; this decision needs the crops side by side.
        from tnv.contested_review_page import write_contested_review_page

        page = write_contested_review_page(site_dir, groups)
        print("tnv screening: wrote %s (%d contested module(s))"
              % (path, len(groups)))
        print("               open %s to settle them" % page)
        return 0

    if not entries:
        # ⚠️ NOT an error, and NOT rendered as a clean bill. Nothing was
        # confirmed that is eligible; that is a statement about how much review
        # has happened, not about the array.
        print("tnv screening: no eligible confirmed findings — nothing written. "
              "This says the review queue has not produced confirmations at a "
              "deliverable model stage; it does not say the array is healthy.",
              file=sys.stderr)
        return 1

    # ⭐ THE FULL LIST. The findings section shows the top-N with crops; the
    # landscape appendix and the spreadsheet list EVERY eligible confirmed
    # location, so the document says how many there are rather than letting
    # 150 read as the whole confirmed set.
    entries_all = entries
    if len(entries) >= args.top_n:
        entries_all = rank_confirmed(
            adjudications, detections, anomalies,
            top_n=max(args.top_n, len(adjudications)),
            max_fabricated_fraction=args.max_fabricated_fraction,
            class_config=classes, zones=zones)
    try:
        out = _write_export(site_dir, entries, site_cfg, classes, anomalies,
                            adjudications, detections=detections,
                            list_entries=entries_all)
    except StalePdfError as exc:
        # Exit non-zero with the operator's next action, not a traceback. The
        # old behaviour printed "wrote ..." and exited 0 over a bundle whose
        # PDF contradicted its markdown.
        print("tnv screening: %s" % exc, file=sys.stderr)
        return 3
    print(f"tnv screening: wrote {out} ({len(entries)} confirmed finding(s))")
    return 0


def _write_export(site_dir, entries, site_cfg, classes, anomalies,
                  adjudications, detections=None, list_entries=None):
    return write_screening_export(
        site_dir, entries,
        site_name=str(site_cfg.get("site", {}).get("name")
                      or site_cfg.get("site", {}).get("short_id") or site_dir.name),
        flight_date=str(site_cfg.get("flight", {}).get("date") or "unrecorded"),
        not_looked_for=_classes_not_screened(classes, anomalies, entries),
        present_but_not_screened=_classes_present_but_not_screened(
            classes, anomalies, entries),
        # 🔑 How much review HAPPENED, not how much was found. A count from an
        # adjudicated subset measures the former and is routinely misread as the
        # latter.
        reviewed_count=len(adjudications),
        site_cfg=site_cfg,
        detections=detections,
        list_entries=list_entries,
    )


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(cli())
