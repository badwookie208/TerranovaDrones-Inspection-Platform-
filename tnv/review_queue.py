from __future__ import annotations

"""Review-queue capture (automation arc, Workstream B / B1).

Scoping: ``docs/scoping/automation-and-active-learning-arc-2026-07-20.md``.

When a run is **unpublishable** — the in-house detector is not yet promoted to
``-prod`` so the publishability gate fires (``tnv.detect`` records the decision in
``analysis/detect_summary.json``; ``tnv.analyze`` enforces it) — the pipeline's
detections are NOT shipped to the customer. Before this module they were flagged
``needs_review`` on the in-memory result and then dropped. Here they are captured
into a per-site review queue for human adjudication (Workstream B2, the Qt review
panel). Each adjudicated verdict grows the field-defect corpus the train-detectors
arc proved we lack — one flight at a time. That is the active-learning flywheel:
the same pipeline that would *deliver* a ``-prod`` detector instead *feeds the
loop* until the detector clears the gate.

Scope (B1) — CAPTURE ONLY. This writes an *unadjudicated* queue of the detections
as they already exist (WGS84 centroid + ΔT + IEC class + thumbnails), ranked by
|ΔT| (the crude trigger — the model's confidence is uninformative today, so a
smart novelty trigger is a later research sub-problem, not a gate). It does NOT:

* add verdicts — that is B2 (the ``verdict`` / ``verdict_class`` fields stay None);
* produce gold-set pixel polygons — the gold set is deliberately pixel-space with a
  different (``single_cell/multi_cell/diode``) class vocabulary and needs
  frame-level geometry the detection records don't carry (they are WGS84 only). The
  queue→gold-set append is a separate, harder step tackled later in Workstream B.

On-laptop by owner decision (2026-07-21): the queue is a plain JSON file under the
site dir; adjudication happens in the Qt operator GUI, never the web app — the
confidential thermal imagery never leaves the laptop (only geometry is ever
committed, ADR-0032).
"""

import dataclasses
import json
import logging
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

#: Bumped when the on-disk queue schema changes; ``load_review_queue`` tolerates
#: older/newer files by ignoring unknown item keys (forward/backward compatible).
REVIEW_QUEUE_SCHEMA_VERSION = 1

#: The queue lives at ``<site_dir>/review_queue/queue.json`` — a sibling of the
#: ``deliverable_unpublishable/`` reroute ``tnv.analyze`` already writes, so the
#: "not for the customer, captured for review" outputs sit side by side.
REVIEW_QUEUE_DIRNAME = "review_queue"
REVIEW_QUEUE_FILENAME = "queue.json"

#: Human adjudications (B2) live in a SEPARATE file so a pipeline re-run (which
#: overwrites the regenerable queue.json) can never clobber the operator's labels.
#: Keyed by detection_id. Fields actually written, with their counts on block
#: 087's 1,532 records (2026-09-08):
#:
#:   verdict            1532   verdict_class      1532
#:   module_id          1529   crop_grid_version  1507
#:   rejection_reason    991   decided_at_utc      314
#:   superseded_verdict_class 10   superseded_verdict    1
#:   notes                 1
#:
#: ⭐ `superseded_verdict_class` records what a class was BEFORE a contested
#: module was settled (`tnv.screening.resolve_contested_module`).
#:
#: ⭐ FROM 2026-09-09 a save also stamps the FINDING LOCATOR — `track_id`,
#: `lat`, `lon` and `asset_address` (see `LOCATOR_FIELDS` and
#: `stamp_finding_locator`). They are deliberately absent from the counted
#: table above, which reports what block 087's file holds TODAY: that file
#: predates the change and re-counting it would document a capability the data
#: does not yet have — the exact error the note below is about.
#:
#: ⛔ EVERY FIELD IN THE TABLE IS RUN-RELATIVE. `module_id` is FRAME-LOCAL
#: (`sha256(frame)[:12]:r{row}m{index}`) and `crop_grid_version` only names the
#: grid that gave it meaning, so a verdict that fails to join carries nothing
#: to search WITH. Measured: 64 confirmed verdicts on block 087 are
#: unrecoverable even in principle. `track_id` additionally changes what a
#: verdict MEANS — from a judgement about one OBSERVATION to one about a
#: MODULE (452 confirmed verdicts resolve to 308 distinct tracks).
#:
#: 🔴 THIS LINE PREVIOUSLY READ `{verdict, verdict_class, adjudicated_at_utc,
#: actor}`. TWO OF THOSE FOUR FIELDS ARE NEVER WRITTEN — `adjudicated_at_utc`
#: does not exist under that name (the real field is `decided_at_utc`) and
#: `actor` does not exist at all: **0 of 1,532 records carry an adjudicator
#: identity.**
#:
#: ⚠️ That is not a cosmetic error. A 2026-09-08 design review proposed gating
#: cloud publication on "a human confirmed this finding", and read the
#: attestation fields it needed off this comment. They are not there. Of the
#: 150 findings delivered to a customer, 0 name who confirmed them and 11 carry
#: a timestamp — and the 304 stamps cover only 3 distinct instants, because
#: `save_adjudications` stamps at SAVE time for every changed verdict, so one
#: session writes one identical microsecond across everything it touched.
#:
#: ⛔ Adding the fields is EDGE work in the Qt adjudication panel, and until it
#: is done nothing may claim per-finding human attestation as a control.
#:
#: ✅ FROM 2026-10-19 the Qt panel also writes `keyed_at_utc` — the instant the
#: verdict's KEY WAS PRESSED (`ReviewAdjudicationPanel.set_verdict`). It is a
#: field of its own, deliberately NOT a re-reading of `decided_at_utc`: that
#: one stays a save-time stamp, and save-time stamps cannot be told from
#: decision times after the fact (block 087 holds 11 single-verdict saves
#: whose stamps are unique and would read as 0.8 s per verdict). Like the
#: locator fields it is absent from the counted table above, which reports
#: block 087's file as it is; it appears there the day 087 is re-visited.
#: `python -m tnv adjudication-throughput <site_dir>` reads ONLY this field
#: (`tnv.adjudication_throughput`).
#:
#: ✅ FROM 2026-10-20 the panel also writes, beside each keypress:
#: `shown_at_utc` — the instant the item FIRST became the current row since
#: the panel opened this site; `on_screen_s` — the seconds it was the current
#: row before the key, summed over every visit (measurement review
#: 2026-10-20: the keyboard path is C → auto-advance → Up → digit, so "time
#: since last shown" collapsed to the class pick; a section click must not
#: reset it either); and `actor`, the seat the key was pressed from
#: (`operator:<git user.email or USERNAME>`, see
#: `terranova_operator.services.operator_actor`). ⚠️ `on_screen_s` is a
#: PER-ITEM floor on that item's labour (rows browsed but never keyed are in
#: nobody's total). Its MEAN is not a floor on the costing mean and is not
#: comparable with it — it counts each sitting's warm-up on row 0 and keeps
#: spans the interval gap rule drops; `tnv adjudication-throughput` says so.
#: `on_item_since_key_s` (later on 2026-10-20) is the seconds the keyed item
#: was current INSIDE its own keypress interval — the field the report's
#: self-check pairs with the interval; `on_screen_s` cannot serve, since a
#: per-item total and a per-item interval cover different windows.
#: ⚠️ `actor`
#: is SELF-REPORTED machine identity, not authentication: it attributes labour
#: and names whom to ask; it is NOT the per-finding human-attestation control
#: the 2026-09-08 review asked for, and nothing may cite it as one.
#:
#: ✅ FROM 2026-10-20 (later the same day) every keypress is ALSO appended,
#: as it happens, to `review_queue/keypresses.jsonl` (`tnv.keypress_log`).
#: This file keeps ONE keypress per detection, so a re-key overwrote the
#: first pass's instant (its interval landed on the next item, doubled),
#: the C → Up → digit path overwrote the C with the digit, and Backspace
#: deleted the keypress with the record. The log keeps them all, each with
#: `prior` (what the panel held before the key); `tnv adjudication-
#: throughput` reads both, counts a keypress present in both once, sums an
#: item's keypresses into that item, and prints re-keys on their own line.
ADJUDICATIONS_FILENAME = "adjudications.json"

#: Allowed verdicts an operator assigns in the B2 adjudication panel.
VERDICTS: tuple[str, ...] = ("confirmed", "rejected", "unsure")

#: WHY a detection was rejected, in the DETECTOR'S OWN reason vocabulary.
#:
#: ⭐ The alignment is the point: the counts are in the same words the gates use,
#: with no translation layer to drift.
#:
#: 🔴 **BUT `ground` IS NO LONGER A CLEAN MISS RATE (2026-08-27).** This used to
#: read *"every queued item was returned `kept`, so an operator rejection of
#: `ground` is precisely `is_ground_crop` missed this one"*. That stopped being
#: true when the ground gate was changed to ANNOTATE rather than drop: a
#: ground-flagged crop now reaches this queue by design, so a `ground` rejection
#: conflates *"the gate missed it"* with *"the gate caught it and we queued it
#: anyway"*.
#:
#: ⚠️ The distinction is recoverable, but only from the record: read
#: ``rgb_gate_hint`` on the detection. ``None`` ⇒ a genuine miss; ``"ground"`` ⇒
#: the gate saw it. Any future per-gate miss-rate figure MUST condition on that
#: field, or it will silently blend the two populations — and it is exactly the
#: instrument the 1,167-crop measurement behind that change was taken with.
#:
#: ⚠️ `reflection` JOINED IT ON 2026-09-05 (see `_gated_module_verdict`): that
#: gate now annotates too, so an operator `reflection` rejection is no longer a
#: gate MISS either. Condition on `rgb_gate_hint` for both — `None` means the
#: gate stayed silent and the operator caught something it did not.
#:
#: `shadow` is the last one the original reading still holds for: it drops.
#:
#: ``edge`` has no gate behind it: the 2026-08-12 markers showed the top
#: detections are bands spanning a whole crop edge, a shape nothing currently
#: models. Recording it separately is what would tell us whether it deserves one.
#:
#: 🔴 Deliberately NOT folded into ``verdict_class``. That field carries the IEC
#: ``[anomaly_classes]`` vocabulary (owner decision 2026-07-21) and feeds
#: ``tnv.label_mapping.map_iec_to_gold_set``; ground is not a defect, and adding
#: it there would mean asserting the desert floor is an anomaly class and then
#: special-casing it as untrainable forever.
REJECTION_REASONS: tuple[str, ...] = (
    "ground",       # bare desert / inter-row dirt in the crop  -> is_ground_crop
    "reflection",   # specular sun glint                        -> is_specular_reflection
    "shadow",       # inter-row or torque-tube shadow           -> the shadow gate
    "edge",         # a band spanning the crop edge             -> no gate models this
    "other",        # real artifact, none of the above
)

#: The B1 trigger: capture everything the run flagged, hotspot-defects first then
#: |ΔT| descending. A smarter novelty trigger is deferred (crude-trigger-first).
def queue_sort_key(item: "ReviewItem") -> tuple:
    """Ordering for the review queue. PUBLIC so tests exercise the shipped key
    rather than a copy of it that can drift."""
    return (
        # 🔴 DELIVERED FIRST, ahead of every other term.
        #
        # Measured 2026-08-30: the three findings carrying 100% of block 087's
        # delivered value were absent from a 150-item queue drawn from 5,837
        # detections, so no operator was ever asked about them. They came from
        # the `uniform` head, which the artifact rejector is expressly forbidden
        # to score -- so `artifact_score is None` was True, and True sorts LAST.
        #
        # 🔑 The ordering buried the delivered population BECAUSE it is the one
        # the ranker cannot score. That is the same shape as the monitor-tier
        # bug documented in DEPRIORITIZED_CLASSES below, which hid for as long
        # as the ordering happened to correlate with the missing filter. Here
        # "unscoreable" correlated with "the only findings a customer sees".
        not item.delivered,
        item.class_slug in DEPRIORITIZED_CLASSES,
        item.artifact_score is None,
        item.artifact_score if item.artifact_score is not None else 0.0,
        -abs(item.delta_t_c),
    )


from tnv.classify import MONITOR_CLASS_SLUG as _MONITOR_CLASS_SLUG

logger = logging.getLogger(__name__)

TRIGGER_ALL_DELTA_T_RANKED = "hotspots_first_delta_t_ranked"

#: Classes ranked BELOW the hotspot defects in the queue. Still captured
#: (total_flagged counts them), just not crowding the top where the
#: visually-adjudicatable, IEC-REPORTABLE hotspots live.
#:
#: - ``soiling`` — broad, imageless, a known over-firing source.
#: - the MONITOR class — sub-threshold warm cells the standard does not call
#:   reportable. Same population split ``count_stability.reportable_anomalies``
#:   makes, on the owner's D-CS2 decision (2026-08-12): the deliverable does not
#:   count them, so operator adjudication time spent on them cannot become a
#:   finding.
#:
#: 🔴 The monitor entry was ADDED 2026-08-16, and its absence had been INVISIBLE
#: because the queue was |ΔT|-ordered: monitor detections are sub-floor by
#: definition, so they never reached the top-N and the missing filter never
#: showed. Ranking by anything else exposes it — re-selecting by artifact score
#: filled 359 of 500 slots with monitor items (75% of the queue below the IEC
#: 10 K floor) before this was put back. An ordering can conceal a missing
#: population filter for as long as the two happen to correlate.
DEPRIORITIZED_CLASSES: frozenset[str] = frozenset({"soiling", _MONITOR_CLASS_SLUG})

#: Cap on how many detections the review queue keeps for adjudication. The
#: sub-prod detector over-flags massively (a full real flight produced 52k
#: detections — not hand-adjudicatable), so the queue keeps the top-N by |ΔT| and
#: RECORDS the full flagged count (``ReviewQueue.total_flagged``) so the cap is
#: visible, never a silent truncation. Pass ``max_items=None`` to keep everything.
DEFAULT_MAX_REVIEW_ITEMS = 500

#: Share of the cap held for `-scaffold` findings so an established class cannot
#: crowd out a new one.
#:
#: 🔴 WITHOUT THIS, A NEW CLASS REACHES NOBODY. `queue_sort_key` places unscored
#: items after every scored one, and sub-string candidates are deliberately
#: unscored (the artifact rejector is trained only on `hotspot` detections, so
#: its opinion of them would be confident nonsense). Block 087 sortie 1 has 5,834
#: scored detections against a cap of 500 — so the number of candidates that
#: could reach an operator was not "few", it was ZERO. Emitting them without this
#: would have shipped a feature that provably does nothing.
SCAFFOLD_RESERVATION_FRACTION = 0.2


@dataclass
class ReviewItem:
    """One flagged detection awaiting adjudication.

    Fields are the human-facing ``ClassifiedAnomaly`` (``analysis/anomalies.json``)
    plus enrichment joined by id from ``SolarDetection``
    (``analysis/solar_detections.json``) when that rich record exists (it does not
    on the Terra / hand-crafted path). B2 fills ``verdict`` / ``verdict_class``;
    B1 leaves them None (= not yet adjudicated).
    """

    detection_id: str
    delta_t_c: float                       # signed °C; the ranking key is abs(this)
    lat: Optional[float] = None
    lon: Optional[float] = None
    # From ClassifiedAnomaly (analysis/anomalies.json) — what the operator sees.
    class_slug: Optional[str] = None
    class_name: Optional[str] = None
    severity: Optional[str] = None
    priority: Optional[str] = None
    confidence: Optional[float] = None
    address: Optional[str] = None
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None
    # Enrichment from SolarDetection (analysis/solar_detections.json), by id.
    peak_temp_c: Optional[float] = None
    baseline_temp_c: Optional[float] = None
    pattern_hint: Optional[str] = None
    model_version: Optional[str] = None
    #: True when this finding REACHED THE CUSTOMER (not withheld). It sorts to
    #: the top of the queue: a delivered finding is the only one whose
    #: correctness anyone outside this building is exposed to, so it is the most
    #: valuable thing an operator can spend a verdict on, not the least.
    delivered: bool = False

    head_key: Optional[str] = None
    #: Which sub-string band the geometry rule measured — "one_third",
    #: "two_thirds" or "half_cut" — on `head_key="submodule"` items only.
    #:
    #: 🔴 The adjudicator needs this, and it is the entire reason emission was
    #: turned on. `pattern_hint` is the coarse `sub_string` for all three bands,
    #: so without this field a verdict cannot say WHICH variant was confirmed —
    #: and `two_thirds` and `half_cut` have never had a verdict at all. Carrying
    #: the band as far as `solar_detections.json` and stopping there would have
    #: shipped the feature while withholding its only product.
    submodule_band: Optional[str] = None
    #: ``[x_min, y_min, x_max, y_max]`` in the thumbnail's own 256x256 CROP
    #: pixels — where the head actually fired inside the module. The panel draws
    #: it over the thermal crop so the adjudicator judges the feature the MODEL
    #: meant, not whichever hot spot catches their eye first. ``None`` for
    #: records written before this shipped, and for whole-flight sources (the
    #: uniform-warm pass has no crop). Never a coordinate — see
    #: ``SolarDetection.defect_bbox_crop_px``.
    defect_bbox_crop_px: Optional[list[int]] = None
    #: Filename of the source frame, so the panel can offer "open the whole
    #: frame" — the context a 256x256 crop cannot show (row edge, array
    #: geometry, the shadow the module sits in). A pointer, never an identity:
    #: see ``SolarDetection.source_frame_name``.
    source_frame_name: Optional[str] = None
    #: P(artifact) from the `-candidate` artifact_rejector, or None when the
    #: model was absent at detect time. Drives the queue ORDER only — nothing is
    #: dropped on it. None is "not scored", NOT "certainly real".
    artifact_score: Optional[float] = None
    #: Fraction of this item's 256x256 thermal crop INVENTED by the warp's
    #: ``BORDER_REPLICATE`` edge smear (see
    #: ``ml.inference.solar.thermal.module_crops.fabricated_fraction``).
    #: ``None`` = not measured (Terra / hand-crafted path, or a record written
    #: before this shipped) — NOT 0.0.
    crop_fabricated_fraction: Optional[float] = None
    #: ``{frame_key}:r{row}m{index}`` — the position in the crop grid, and the
    #: ONLY key that survives a re-detect (`detection_id` is uuid4 and survives
    #: 0 of 102; this survives 101 of 101).
    #:
    #: 🔴 The panel needs it to find a verdict that already exists. It
    #: looks a verdict up by `detection_id`, and after a re-detect the saved
    #: record is keyed by the OLD one -- so an already-judged item renders as
    #: UNANSWERED. Measured 2026-09-04 on the block-087 holdout queue: **30 of
    #: the first 200 already carried a verdict and the panel showed 0 of them**.
    #: The operator would have re-judged all 30, each save minting a SECOND
    #: record on the same module, and the trainer refuses on exactly that.
    module_id: Optional[str] = None
    #: 🔴 WHICH PHYSICAL MODULE, across every frame that saw it. `module_id`
    #: above is FRAME-LOCAL — `sha256(frame)[:12]:r{row}m{index}` — so one
    #: module produced one queue item PER FRAME, and a reviewer judged the same
    #: glass several times, at scattered points in the queue, from different
    #: angles, with no way to know. Measured on block 087: **11 modules were
    #: confirmed as two different classes that way**, 7 of them the confusable
    #: `bypass_diode` / `multi_cell_hotspot` pair.
    track_id: Optional[str] = None
    #: The OTHER observations of this same module, hottest first — so a
    #: reviewer decides once, seeing every view, which is what the queue never
    #: allowed. Each entry carries `detection_id`, `module_id`, `delta_t_c`,
    #: `source_frame_name` and both crop paths.
    #:
    #: ⚠️ A VERDICT ON ANY OF THESE IS A VERDICT ON THIS ITEM. Consumers must
    #: resolve saved verdicts across them, or a re-run shows an already-judged
    #: module as unanswered and invites a second, conflicting call — which is
    #: the defect that produced the 11.
    observations: list = field(default_factory=list)
    #: Position in the evaluation holdout's DRAW ORDER, 0-based. Set only on a
    #: holdout queue. It is the ordering key there, and the reason the queue
    #: exists: the holdout is the fully-adjudicated PREFIX of the draw, so a
    #: queue that presents the members in any other order cannot advance it.
    #:
    #: ⛔ AND IT IS WHY THE HOLDOUT QUEUE IS **NOT** GROUPED BY MODULE. Grouping
    #: changes membership and renumbers positions, and `capture_holdout_order_
    #: queue` says in its own words that renumbering "would make the queue
    #: disagree with the draw about what position 40 means". The holdout has the
    #: same duplication (567 clusters across 600 members, ρ 0.72) and fixing it
    #: is a decision about the HOLDOUT, not about this queue.
    draw_position: Optional[int] = None
    # Adjudication verdict — B2 fills these; None = not yet adjudicated.
    verdict: Optional[str] = None          # e.g. "confirmed" / "rejected" / "unsure"
    verdict_class: Optional[str] = None    # adjudicated defect class (B2 vocabulary)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ReviewQueue:
    """A per-site capture of one unpublishable run's flagged detections."""

    schema_version: int
    site_short_id: str
    captured_at_utc: str
    trigger: str
    unpublishable_reasons: list[str]
    items: list[ReviewItem] = field(default_factory=list)
    #: Total detections flagged before the top-N cap. Equals ``len(items)`` when
    #: uncapped; larger when the queue was capped (so "top N of total_flagged" is
    #: always recoverable — the cap is never silent).
    total_flagged: int = 0
    #: The cap applied (None = uncapped / kept everything).
    max_items: Optional[int] = None
    #: How many `-scaffold` findings the run produced, and how many survived the
    #: cap. Reported separately because a new class crowded out by an established
    #: one is invisible otherwise — the totals alone would look healthy.
    scaffold_total: int = 0
    scaffold_shown: int = 0
    #: Items withheld from adjudication because too much of their module crop was
    #: fabricated by the warp's edge smear, and how many carried no measurement
    #: at all. The second is reported because the gate FAILS OPEN on ``None``:
    #: without it, "excluded 0" cannot be told apart from "measured nothing".
    fabricated_excluded: int = 0
    fabricated_unknown: int = 0
    #: ``"active_learning"`` (the default queue) or ``"holdout"``.
    #:
    #: 🔴 They are DIFFERENT ARTIFACTS wearing the same filename, and
    #: confusing them destroys the more expensive one. The active-learning queue
    #: is re-captured by every `tnv run` and is meant to be; a holdout queue is
    #: a fixed sample whose membership and ORDER are the measurement. Capturing
    #: over it silently discards an evaluation sample and replaces it with a
    #: model-score-ordered list -- which is the exact selection the holdout
    #: exists to escape.
    queue_kind: str = "active_learning"
    #: Path of the draw this queue presents, on a holdout queue.
    holdout_source: Optional[str] = None
    #: How far down the draw the owner intends to work. Advisory: the holdout is
    #: whatever PREFIX ends up fully adjudicated, and stopping early or going
    #: further are both valid. Recorded so the panel can show progress against
    #: an intention rather than against the whole draw.
    holdout_prefix_target: Optional[int] = None

    def to_dict(self) -> dict:
        return asdict(self)  # recurses into items

    @property
    def capped(self) -> bool:
        return self.total_flagged > len(self.items)


@dataclass
class AdjudicationSummary:
    """A real-world readout of a run's adjudication progress + the detector's
    precision *as judged by the operator* — the de-risk half of Workstream B.

    ``precision`` is confirmed / (confirmed + rejected) among *decided* verdicts
    (None until at least one is decided) — a live measure of how often the detector
    is right on this run, from human ground truth rather than the model's own
    (uninformative) confidence. ``trainable`` / ``unmappable`` split the confirmed
    detections by whether their IEC class has a gold-set training target
    (``tnv.label_mapping``) — i.e. how much of what the operator confirmed could
    actually become a training label today.
    """

    total: int
    adjudicated: int
    confirmed: int
    rejected: int
    unsure: int
    unadjudicated: int
    precision: Optional[float]
    trainable: int
    unmappable: int
    #: Rejections by reason, e.g. ``{"ground": 7, "shadow": 2}``. Since every
    #: queued item was ``"kept"`` by the gates, this is a per-gate MISS count.
    #: Reasons are omitted when zero, so the dict names only what was seen.
    rejected_by_reason: dict[str, int] = field(default_factory=dict)
    #: Rejections carrying no reason. Reported explicitly because "no ground
    #: rejections recorded" and "nobody said why" are different facts and would
    #: otherwise render identically — the same absent-vs-zero distinction
    #: count_stability makes by returning None.
    rejected_without_reason: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def summarize_verdicts(verdicts: dict[str, dict], total: int) -> AdjudicationSummary:
    """Pure readout over a ``detection_id -> {verdict, verdict_class}`` map and the
    queue size. No I/O — the GUI can call it live off its in-memory pending edits,
    and :func:`summarize_adjudications` calls it off disk, for one consistent count.
    """
    from tnv.label_mapping import map_iec_to_gold_set

    confirmed = rejected = unsure = 0
    trainable = unmappable = 0
    by_reason: dict[str, int] = {}
    no_reason = 0
    for rec in verdicts.values():
        if not isinstance(rec, dict):
            continue
        verdict = rec.get("verdict")
        if verdict == "confirmed":
            confirmed += 1
            if map_iec_to_gold_set(rec.get("verdict_class")) is not None:
                trainable += 1
            else:
                unmappable += 1
        elif verdict == "rejected":
            rejected += 1
            # Only a KNOWN reason is counted. An unrecognised string is treated
            # as no reason rather than added as a new bucket: the vocabulary is
            # what makes these comparable to the gates, and a typo silently
            # becoming a category would break that quietly.
            reason = rec.get("rejection_reason")
            if reason in REJECTION_REASONS:
                by_reason[reason] = by_reason.get(reason, 0) + 1
            else:
                no_reason += 1
        elif verdict == "unsure":
            unsure += 1
    adjudicated = confirmed + rejected + unsure
    decided = confirmed + rejected
    precision = (confirmed / decided) if decided else None
    return AdjudicationSummary(
        total=total,
        adjudicated=adjudicated,
        confirmed=confirmed,
        rejected=rejected,
        unsure=unsure,
        unadjudicated=max(0, total - adjudicated),
        precision=precision,
        trainable=trainable,
        unmappable=unmappable,
        rejected_by_reason=by_reason,
        rejected_without_reason=no_reason,
    )


def summarize_adjudications(site_dir: str | Path) -> Optional[AdjudicationSummary]:
    """Readout for a site from disk (queue + saved adjudications). ``None`` when no
    review queue exists (nothing to summarize)."""
    queue = load_review_queue(site_dir)
    if queue is None:
        return None
    return summarize_verdicts(load_adjudications(site_dir), len(queue.items))


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def _read_publishability(analysis_dir: Path) -> tuple[bool, list[str]]:
    """``(unpublishable, reasons)`` from ``detect_summary.json``.

    Mirrors ``tnv.analyze._read_publishability`` (kept local to avoid importing the
    heavy analyze module just for a JSON read). Missing/malformed summary means
    **publishable** — the Terra / hand-crafted path has no in-house model to gate.
    """
    data = _read_json(analysis_dir / "detect_summary.json")
    if not isinstance(data, dict):
        return False, []
    reasons = data.get("unpublishable_reasons", [])
    return bool(data.get("unpublishable", False)), list(reasons or [])


#: Stands in for ``unpublishable_reasons`` when the RUN is publishable but some of
#: its findings are withheld. The queue's reason list is shown to the operator, so
#: it must say why these items are here when the run itself passed the gate.
WITHHELD_CAPTURE_REASON = (
    "This run is publishable, but these findings were WITHHELD from the "
    "deliverable because they come from a non-production model stage. They are "
    "captured here for adjudication — the customer never saw them."
)


def _is_withheld_from_deliverable(item: "ReviewItem") -> bool:
    """True when ``item`` would be withheld from the deliverable by the stage gate.

    Delegates to ``tnv.detect._is_publishable_model_version`` rather than
    reimplementing the ``"+"``-splitting rule, so the two can never drift — the
    backend already carries one ported copy and that is one too many. Imported
    lazily: this module is otherwise stdlib-only (~0.03 s) and is imported by the
    operator GUI at startup, while ``tnv.detect`` costs ~0.4 s.

    A record with no ``model_version`` is hand-authored or Terra-era, which the
    gate has never covered; ``tnv.analyze`` treats it as DELIVERED, so it is not
    withheld here either.
    """
    from .detect import _is_publishable_model_version

    mv = item.model_version
    if not mv:
        return False
    return not _is_publishable_model_version(mv)


def _read_short_id(site_dir: Path) -> str:
    import tomllib

    site_toml = site_dir / "site.toml"
    if not site_toml.is_file():
        return ""
    try:
        with open(site_toml, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return ""
    return str(((data.get("site") or {}).get("short_id") or "")).strip()


def _index_solar_detections(analysis_dir: Path) -> dict[str, dict]:
    """``detection_id -> SolarDetection dict`` for enrichment. Empty when the rich
    record file is absent (the Terra / hand-crafted path never writes it)."""
    data = _read_json(analysis_dir / "solar_detections.json")
    if not isinstance(data, list):
        return {}
    out: dict[str, dict] = {}
    for rec in data:
        if isinstance(rec, dict):
            did = str(rec.get("detection_id", "") or "")
            if did:
                out[did] = rec
    return out


def _to_float(value: object) -> Optional[float]:
    """Coerce to float, or None. Non-finite (NaN/inf — `json.loads` accepts the bare
    ``NaN`` token) becomes None so it can't poison the |ΔT| ranking sort."""
    try:
        f = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    if f is not None and not math.isfinite(f):
        return None
    return f


def _item_from_anomaly(anom: dict, enrich: dict[str, dict]) -> ReviewItem:
    did = str(anom.get("id", "") or "")
    sd = enrich.get(did, {})
    return ReviewItem(
        detection_id=did,
        module_id=anom.get("module_id"),
        delivered=not bool(anom.get("withheld_from_deliverable")),
        delta_t_c=_to_float(anom.get("delta_t_c")) or 0.0,
        lat=_to_float(anom.get("lat")),
        lon=_to_float(anom.get("lon")),
        class_slug=anom.get("class_slug"),
        class_name=anom.get("class_name"),
        severity=anom.get("severity"),
        priority=anom.get("priority"),
        confidence=_to_float(anom.get("confidence")),
        address=anom.get("address"),
        rgb_thumbnail=anom.get("rgb_thumbnail"),
        thermal_thumbnail=anom.get("thermal_thumbnail"),
        peak_temp_c=_to_float(sd.get("peak_temp_c")),
        baseline_temp_c=_to_float(sd.get("baseline_temp_c")),
        pattern_hint=sd.get("pattern_hint"),
        model_version=sd.get("model_version"),
        head_key=sd.get("head_key"),
        submodule_band=sd.get("submodule_band"),
        defect_bbox_crop_px=_bbox_crop_px(sd.get("defect_bbox_crop_px")),
        source_frame_name=_frame_name(sd.get("source_frame_name")),
        artifact_score=_to_float(sd.get("artifact_score")),
        crop_fabricated_fraction=_to_float(sd.get("crop_fabricated_fraction")),
    )


def _frame_name(value: object) -> Optional[str]:
    """A bare filename, or ``None``.

    Rejects anything carrying a path separator or a drive letter: the stored
    value is a basename by construction, and a record that somehow holds a path
    must not be handed to a file-opening affordance in the GUI.
    """
    if not isinstance(value, str):
        return None
    name = value.strip()
    if not name or "/" in name or "\\" in name or ":" in name:
        return None
    return name


def _bbox_crop_px(value: object) -> Optional[list[int]]:
    """Coerce a stored bbox to ``[x0, y0, x1, y1]`` ints, or ``None``.

    Returns ``None`` for anything malformed rather than a partial box: the panel
    draws whatever it is handed, and a marker in the wrong place is worse than no
    marker — it would point an adjudicator at a feature the model never flagged,
    and the resulting label would be confidently wrong.
    """
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    out: list[int] = []
    for v in value:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        if not math.isfinite(float(v)):
            return None
        out.append(int(v))
    x0, y0, x1, y1 = out
    if x1 <= x0 or y1 <= y0:
        return None
    return out


#: A module crop more than this fraction fabricated is not adjudicable.
#:
#: ``crop_to_array`` warps with ``BORDER_REPLICATE``, so a module box hanging off
#: the frame comes back as a clean-looking 256x256 crop whose missing part is the
#: last visible row/column SMEARED across it. Nothing in the image says so. On
#: block087 sortie 1, 1051/5837 boxes (18.0%) overhang and 50 are more than half
#: invented, worst 90%.
#:
#: 5% is the owner's call (2026-08-21). Below it the fabrication is a sliver on
#: one edge that cannot plausibly flip a judgment; above it the smear is a
#: visible band — and a uniform hot or cold strip is precisely the signature of
#: the one-third / two-thirds sub-string fault the arc is trying to label. It
#: excludes 755/5837 (12.9%) of that run.
MAX_ADJUDICABLE_FABRICATED_FRACTION = 0.05


def _is_adjudicable(item: "ReviewItem") -> bool:
    """False when too much of the item's crop was invented by the edge smear.

    🔴 ``None`` FAILS OPEN — an unmeasured crop stays adjudicable. That is not a
    judgment that it is clean; it is that the Terra / hand-crafted path never
    writes ``solar_detections.json`` at all, so excluding unmeasured records
    would empty those queues entirely, which is a worse failure than showing a
    crop that might have a smeared edge.

    Because it fails open, ``ReviewQueue.fabricated_unknown`` reports the
    unmeasured count. Without it, a wiring break that left the field unpopulated
    would exclude nothing and report ``fabricated_excluded=0`` — identical to a
    genuinely clean run, which is the shape of failure this gate exists to stop.
    """
    frac = item.crop_fabricated_fraction
    return frac is None or frac <= MAX_ADJUDICABLE_FABRICATED_FRACTION


def _is_scaffold(item: "ReviewItem") -> bool:
    """True for a finding from a `-scaffold` component — a class that has never
    been validated, and by construction cannot reach a customer."""
    mv = item.model_version or ""
    return any(part.split(":")[-1].endswith("-scaffold") for part in mv.split("+"))


def _cap_with_scaffold_reservation(items: list, max_items: int) -> tuple[list, int]:
    """Apply the cap while holding a share of it for `-scaffold` findings.

    Returns ``(capped_items, scaffold_shown)``. Both groups keep their sorted
    order; the reservation only decides HOW MANY of each survive the cap, never
    which ones within a group.

    The reservation is a CEILING, not a floor: if there are fewer scaffold items
    than the share, the remainder goes back to everything else rather than being
    held empty.
    """
    scaffold = [i for i in items if _is_scaffold(i)]
    rest = [i for i in items if not _is_scaffold(i)]
    reserved = min(len(scaffold), int(max_items * SCAFFOLD_RESERVATION_FRACTION))
    kept = scaffold[:reserved] + rest[: max_items - reserved]
    kept.sort(key=queue_sort_key)
    return kept, reserved


def _group_items_by_module(items: list, enrich: dict,
                           site_dir: "str | Path") -> list:
    """Collapse queue items that are the same physical module.

    Keeps the FIRST item of each module in the incoming order — the caller has
    already sorted by the ranking that decides what a reviewer sees first, so
    the representative is the best view of that module, not an arbitrary one.
    Every other view rides along in ``observations``.

    ⚠️ FALLS OPEN. An item whose detection carries no ``track_id`` keys on
    itself and is never collapsed. Grouping is a convenience for the reviewer;
    dropping a module because its track is unknown would cost a label.

    ⛔ AND IT NEVER MERGES ACROSS CLASSES. Two items grouped here are the same
    glass, so one verdict answers both — but the item shown must still be the
    one the ranking chose, and the siblings are DATA, not a vote.
    """
    from pathlib import Path as _Path

    # `solar_detections.json` written before 2026-09-09 has no `track_id`; the
    # tracks themselves are on disk either way. Same read-time repair as
    # `backfill_loss_estimates`, and it recomputes nothing.
    try:
        from tnv.screening import backfill_track_ids

        backfill_track_ids(enrich, _Path(site_dir))
    except Exception:  # noqa: BLE001 - grouping is best-effort, labels are not
        logger.debug("could not backfill track ids for queue grouping",
                     exc_info=True)

    def _track_of(item) -> "str | None":
        rec = enrich.get(str(item.detection_id or ""))
        return (rec or {}).get("track_id")

    def _obs(item) -> dict:
        rec = enrich.get(str(item.detection_id or "")) or {}
        return {
            "detection_id": item.detection_id,
            "module_id": item.module_id,
            "delta_t_c": item.delta_t_c,
            "source_frame_name": rec.get("source_frame_name"),
            "thermal_thumbnail": item.thermal_thumbnail,
            "rgb_thumbnail": item.rgb_thumbnail,
        }

    first: dict = {}
    out: list = []
    collapsed = 0
    for item in items:
        track = _track_of(item)
        item.track_id = track
        if not track:
            out.append(item)
            continue
        keeper = first.get(track)
        if keeper is None:
            first[track] = item
            out.append(item)
            continue
        keeper.observations.append(_obs(item))
        collapsed += 1

    for item in out:
        if item.observations:
            item.observations.sort(
                key=lambda o: -(o.get("delta_t_c") or 0.0))

    if collapsed:
        logger.info(
            "review queue: %d item(s) collapsed into %d module(s) — a module "
            "seen in several frames is now ONE decision, with its other views "
            "attached. Before this, a reviewer met the same glass repeatedly "
            "and could not tell; on block 087 that produced 11 modules "
            "confirmed as two different classes.",
            collapsed, sum(1 for i in out if i.observations))
    return out


def capture_review_queue(
    site_dir: str | Path,
    *,
    captured_at_utc: Optional[str] = None,
    max_items: Optional[int] = DEFAULT_MAX_REVIEW_ITEMS,
    force: bool = False,
) -> Optional[Path]:
    """Capture an unpublishable run's detections into ``review_queue/queue.json``.

    Returns the path written, or ``None`` when there is nothing to capture:

    * the run is **publishable** AND every finding in it was delivered — there is
      nothing withheld, so there is nothing to learn from. A publishable run that
      still WITHHELD some findings (mixed stages, since 2026-08-06) DOES capture,
      holding exactly those withheld records;
    * there is no in-house ``detect_summary.json`` (the Terra path) — no model to
      learn from;
    * there are no anomalies to review.

    Idempotent per run: re-running overwrites the queue (the analysis it reflects is
    itself overwritten by a re-run of detect/analyze). ``captured_at_utc`` is
    injectable so tests are deterministic; it defaults to the current UTC time.
    """
    site_dir = Path(site_dir)
    analysis_dir = site_dir / "analysis"

    # ⛔ NEVER CLOBBER A HOLDOUT QUEUE. This function is called by every
    # `tnv run`, and overwriting is correct for the active-learning queue --
    # the analysis it reflects is itself overwritten. A holdout queue is the
    # opposite: a fixed sample whose membership and order ARE the measurement,
    # representing hours of irreplaceable human judgement in progress. Silently
    # replacing it with a model-score-ordered list would destroy the sample and
    # reinstate the exact selection it exists to escape, and the operator would
    # see a queue that looked normal.
    existing = _read_json(site_dir / "review_queue" / "queue.json")
    if (isinstance(existing, dict)
            and existing.get("queue_kind") == "holdout"
            and not force):
        logger.warning(
            "review_queue/queue.json holds a HOLDOUT queue (%s); refusing to "
            "overwrite it with an active-learning capture. Re-run with "
            "force=True only if you mean to discard the evaluation sample.",
            existing.get("holdout_source"))
        return None

    unpublishable, reasons = _read_publishability(analysis_dir)

    anomalies = _read_json(analysis_dir / "anomalies.json")
    if not isinstance(anomalies, list) or not anomalies:
        return None

    enrich = _index_solar_detections(analysis_dir)
    items = [_item_from_anomaly(a, enrich) for a in anomalies if isinstance(a, dict)]
    if not items:
        # anomalies.json was a non-empty list but held no usable dict records.
        return None

    if not unpublishable:
        # 🔴 A PUBLISHABLE run can still carry WITHHELD findings, and they need
        # adjudication just as much — arguably more, since being withheld is the
        # only reason the customer never sees them.
        #
        # This function used to return None here, on the reasoning quoted in the
        # docstring: "the -prod path ships to the customer, so there is no
        # active-learning capture". That was true while publishability was
        # ALL-OR-NOTHING. It stopped being true on 2026-08-06, when a run began
        # to legitimately MIX stages (`tnv.detect`: uniform -prod alongside
        # hotspot_unet -candidate) and `tnv.analyze` started splitting delivered
        # from withheld PER RECORD. The premise expired; the early return did not.
        #
        # Left alone, the day the extractor earns -prod is the day the
        # active-learning loop silently STOPS: every candidate-stage finding
        # would be withheld from the deliverable AND never queued for review,
        # and the None would read as "nothing to review" — indistinguishable
        # from "no problems found". The labels that promote a model would stop
        # arriving exactly when the platform looks healthiest.
        #
        # Strictly ADDITIVE: an unpublishable run still captures every item, as
        # before. Only the previously-empty publishable case gains a queue, and
        # it holds just the withheld records — the delivered ones went to the
        # customer and are not what the detector needs labels for.
        items = [i for i in items if _is_withheld_from_deliverable(i)]
        if not items:
            return None
        reasons = [WITHHELD_CAPTURE_REASON]
    # Rank: hotspot defects before deprioritized classes (soiling — broad, imageless,
    # over-firing). WITHIN each class group, most-likely-REAL first by the artifact
    # rejector's score, falling back to hottest |ΔT|.
    #
    # 🔴 |ΔT| is not merely a weaker key, it is an ACTIVELY BAD one: measured over
    # the 500 block-087 adjudications it is ANTI-predictive of a real defect
    # (AUC 0.337), because bare August desert outruns the modules, so the hottest
    # detections are disproportionately ground. Ordering by it puts the worst
    # candidates first. By rejector score the top 50 of that queue are 50/50 real,
    # and half the real defects arrive in 50 items instead of 348.
    #
    # Unscored items sort AFTER scored ones rather than mixing: a partly-ordered
    # queue is harder to reason about than a clearly segmented one, and `None`
    # must never be coerced to 0.0, which would claim "certainly a real defect".
    # (delta_t_c is finite by construction — see _to_float — so the key can't be NaN.)
    # Drop crops too fabricated to judge, BEFORE the cap — so the cap spends its
    # budget on adjudicable items instead of filling with ones about to be hidden.
    fabricated_unknown = sum(1 for i in items if i.crop_fabricated_fraction is None)
    adjudicable = [i for i in items if _is_adjudicable(i)]
    fabricated_excluded = len(items) - len(adjudicable)
    if not adjudicable:
        return None
    items = adjudicable

    items.sort(key=queue_sort_key)

    # 🔴 ONE ITEM PER PHYSICAL MODULE — AND THIS RUNS BEFORE THE CAP.
    #
    # `module_id` is FRAME-LOCAL, so until 2026-09-10 a module seen in five
    # frames produced FIVE queue items. A reviewer met the same glass five
    # times, at scattered points in the queue, from different angles, and had
    # no way to know. Measured on block 087: 11 modules were confirmed as two
    # DIFFERENT classes that way — 7 of them `bypass_diode` vs
    # `multi_cell_hotspot`, which is what one physical fault looks like from
    # two viewpoints. Those 11 are withheld from the customer document and
    # cannot be settled by any rule; they need a human to look again.
    #
    # ⛔ THIS IS THE ROOT CAUSE, not the withholding. The screening export
    # deduping by module (#833) stops duplicates reaching a customer; this
    # stops the contradictory verdicts being created.
    #
    # ⭐ BEFORE THE CAP, so the freed slots refill with modules that were being
    # pushed off the end by repeat views of ones already in the queue — the
    # same ordering lesson as the screening dedupe.
    items = _group_items_by_module(items, _index_solar_detections(analysis_dir),
                                   site_dir)

    # Cap to the top-N by |ΔT| so the queue stays hand-adjudicatable, but record the
    # full flagged count first so the cap is visible, not a silent truncation.
    total_flagged = len(items)
    scaffold_total = sum(1 for i in items if _is_scaffold(i))
    scaffold_shown = scaffold_total
    if max_items is not None and total_flagged > max_items:
        items, scaffold_shown = _cap_with_scaffold_reservation(items, max_items)

    if captured_at_utc is None:
        from datetime import datetime, timezone

        captured_at_utc = datetime.now(timezone.utc).isoformat()

    short_id = _read_short_id(site_dir)
    queue = ReviewQueue(
        schema_version=REVIEW_QUEUE_SCHEMA_VERSION,
        site_short_id=short_id,
        captured_at_utc=captured_at_utc,
        trigger=TRIGGER_ALL_DELTA_T_RANKED,
        unpublishable_reasons=reasons,
        items=items,
        total_flagged=total_flagged,
        max_items=max_items,
        scaffold_total=scaffold_total,
        scaffold_shown=scaffold_shown,
        fabricated_excluded=fabricated_excluded,
        fabricated_unknown=fabricated_unknown,
    )

    out_dir = site_dir / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / REVIEW_QUEUE_FILENAME
    out_path.write_text(json.dumps(queue.to_dict(), indent=2), encoding="utf-8")

    _emit_captured(site_dir, len(items), total_flagged, reasons)
    return out_path


#: Fields blinded on a holdout queue, and why each one.
#:
#: 🔴 THE ORDERING LEAKS THE SCORE EVEN WHEN THE NUMBER IS HIDDEN, which
#: is why draw order is the primary defence and this is the second. 73.2% of
#: the first draw scored >= 0.9; presenting members in score order would hand
#: the operator the model's opinion as a prior on every single item, and the
#: entire value of these labels is that they are INDEPENDENT of the model.
#:
#: ``class_slug`` / ``class_name`` go too, and that one is less obvious: on
#: block 087, 246 of the reportable multi-cell rows carry an *inspector*
#: class_slug -- a previous verdict by the same person. Showing it re-anchors
#: the operator on their own earlier call, which is not independent evidence,
#: it is the same evidence twice.
_HOLDOUT_BLINDED_FIELDS = (
    "artifact_score", "class_slug", "class_name", "severity", "priority",
)

TRIGGER_HOLDOUT_DRAW_ORDER = "evaluation_holdout_draw_order"


def capture_holdout_queue(
    site_dir: str | Path,
    holdout_path: str | Path,
    *,
    prefix_target: Optional[int] = None,
    captured_at_utc: Optional[str] = None,
) -> Optional[Path]:
    """Present an evaluation holdout for adjudication, IN DRAW ORDER.

    🔴 WHY THIS EXISTS AND THE NORMAL QUEUE WILL NOT DO.
    `queue_sort_key` orders by ``artifact_score`` -- the model's own opinion --
    and caps at :data:`DEFAULT_MAX_REVIEW_ITEMS`. Both are right for the
    active-learning queue and both destroy a holdout:

    * **The order.** ``tnv.holdout`` defines the holdout as the fully
      adjudicated PREFIX of the draw, because a prefix of a randomly ordered
      sample is itself a random sample. Labels that land in score order are
      scattered through the draw, so ``prefix_len`` stays 0 no matter how many
      evenings are spent -- and the trainer keeps reporting no holdout. Measured
      2026-09-04: 112 labels already existed, scattered from position 13 to 595,
      and the prefix was 0.
    * **The score.** Selecting or ordering by the model's score is the exact
      bias ``docs/scoping/unbiased-rejector-validation-2026-08-19.md`` was
      written to correct.
    * **The cap.** 500 < the draw, so the tail would simply never be shown.

    ⚠️ NO ADJUDICABILITY FILTER, deliberately, and it is the one place
    this function departs from `capture_review_queue`. That one drops crops
    whose fabricated fraction exceeds
    :data:`MAX_ADJUDICABLE_FABRICATED_FRACTION` -- correct there, fatal here:
    69 of the first 600 exceed it, and a member the queue never shows can never
    be adjudicated, so the prefix would stop dead at the first one with no way
    for the owner past it. They are SHOWN, with the fabricated fraction on the
    record, and the operator marks them ``unsure`` -- which
    ``tnv.holdout.REVIEWED_BUT_UNUSABLE`` counts as coverage precisely so a hard
    crop cannot truncate the sample.

    Returns the path written, or ``None`` if the draw resolves to nothing.
    """
    from tnv.holdout import load as _load_holdout

    site_dir = Path(site_dir)
    analysis_dir = site_dir / "analysis"
    doc = _load_holdout(holdout_path)
    members = doc.get("members") or []
    if not members:
        logger.warning(
            "holdout %s carries no ordered members (a legacy bare list has no "
            "draw order, so there is no prefix to present)", holdout_path)
        return None

    anomalies = _read_json(analysis_dir / "anomalies.json")
    if not isinstance(anomalies, list):
        return None
    by_id = {a["id"]: a for a in anomalies
             if isinstance(a, dict) and a.get("id")}
    # The re-run-survivable join, same as everywhere else: `detection_id` is
    # uuid4 and survives 0 of 102 re-runs, `module_id` survives 101 of 101.
    by_mod: dict = {}
    for a in anomalies:
        if isinstance(a, dict) and a.get("module_id"):
            by_mod.setdefault(a["module_id"], []).append(a)
    by_mod = {m: v[0] for m, v in by_mod.items() if len(v) == 1}

    enrich = _index_solar_detections(analysis_dir)
    items: list[ReviewItem] = []
    unresolved = 0
    for pos, mem in enumerate(members):
        anom = by_mod.get(mem.get("module_id")) or by_id.get(mem.get("detection_id"))
        if anom is None:
            # 🔴 A GAP, NOT A SKIP. A member that cannot be resolved is a
            # member the owner can never adjudicate, so the prefix stops here
            # forever. Counted and reported rather than quietly compacted --
            # compacting would renumber every position after it and make the
            # queue disagree with the draw about what "position 40" means.
            unresolved += 1
            continue
        item = _item_from_anomaly(anom, enrich)
        item.draw_position = pos
        for field_name in _HOLDOUT_BLINDED_FIELDS:
            setattr(item, field_name, None)
        items.append(item)

    if not items:
        return None
    if unresolved:
        logger.warning(
            "%d of %d holdout members do not resolve against this site's "
            "anomalies and cannot be adjudicated; the prefix will stop at the "
            "first one", unresolved, len(members))

    if captured_at_utc is None:
        from datetime import datetime, timezone

        captured_at_utc = datetime.now(timezone.utc).isoformat()

    queue = ReviewQueue(
        schema_version=REVIEW_QUEUE_SCHEMA_VERSION,
        site_short_id=_read_short_id(site_dir),
        captured_at_utc=captured_at_utc,
        trigger=TRIGGER_HOLDOUT_DRAW_ORDER,
        unpublishable_reasons=[],
        items=items,
        total_flagged=len(members),
        # ⚠️ Uncapped, and the field says so rather than carrying the
        # module default. `ReviewQueue.capped` compares total_flagged to the
        # item count, so an unresolved member correctly reads as "capped" --
        # which is true: those members are not being shown.
        max_items=None,
        queue_kind="holdout",
        holdout_source=str(holdout_path),
        holdout_prefix_target=prefix_target,
    )

    out_dir = site_dir / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / REVIEW_QUEUE_FILENAME
    out_path.write_text(json.dumps(queue.to_dict(), indent=2), encoding="utf-8")
    return out_path


_ITEM_FIELDS = {f.name for f in dataclasses.fields(ReviewItem)}


def load_review_queue(site_dir: str | Path) -> Optional[ReviewQueue]:
    """Read back the queue B1 wrote (the surface B2's Qt panel will consume).

    Tolerant of unknown item keys so a queue written by a newer/older schema still
    loads (matches the forward-compat posture of the analyze anomaly records).
    Returns ``None`` when no queue exists or it is malformed.
    """
    path = Path(site_dir) / REVIEW_QUEUE_DIRNAME / REVIEW_QUEUE_FILENAME
    data = _read_json(path)
    if not isinstance(data, dict):
        return None
    items: list[ReviewItem] = []
    for it in (data.get("items") or []):
        if not isinstance(it, dict):
            continue
        try:
            items.append(ReviewItem(**{k: v for k, v in it.items() if k in _ITEM_FIELDS}))
        except TypeError:
            # Missing a required field (detection_id / delta_t_c) — a half-written or
            # schema-drifted item. Skip it rather than crash the whole read (the
            # documented malformed -> tolerate contract B2 relies on).
            continue
    # Backward-compat: a pre-cap queue file has no total_flagged -> it kept
    # everything, so the full count is just the number of items.
    total_flagged = data.get("total_flagged")
    if not isinstance(total_flagged, int) or total_flagged < len(items):
        total_flagged = len(items)
    max_items = data.get("max_items")
    if not isinstance(max_items, int):
        max_items = None
    return ReviewQueue(
        schema_version=int(data.get("schema_version", 0) or 0),
        site_short_id=str(data.get("site_short_id", "") or ""),
        captured_at_utc=str(data.get("captured_at_utc", "") or ""),
        trigger=str(data.get("trigger", "") or ""),
        unpublishable_reasons=list(data.get("unpublishable_reasons") or []),
        items=items,
        total_flagged=total_flagged,
        max_items=max_items,
        scaffold_total=int(data.get("scaffold_total", 0) or 0),
        scaffold_shown=int(data.get("scaffold_shown", 0) or 0),
        fabricated_excluded=int(data.get("fabricated_excluded", 0) or 0),
        fabricated_unknown=int(data.get("fabricated_unknown", 0) or 0),
        # 🔴 Reconstructed, not defaulted. `capture_review_queue`'s
        # refusal to clobber a holdout queue reads this back off disk, and a
        # loader that quietly returned "active_learning" would hand every
        # caller the wrong artifact kind while looking like it had read the
        # file.
        queue_kind=str(data.get("queue_kind") or "active_learning"),
        holdout_source=(str(data["holdout_source"])
                        if data.get("holdout_source") else None),
        holdout_prefix_target=(int(data["holdout_prefix_target"])
                               if isinstance(data.get("holdout_prefix_target"), int)
                               else None),
    )


def load_adjudications(site_dir: str | Path) -> dict[str, dict]:
    """Read the durable human verdicts (B2), keyed by ``detection_id``.

    Returns ``{}`` when no adjudications file exists or it is malformed. Kept
    separate from ``queue.json`` on purpose — the queue is regenerable machine
    output; these are the precious human labels and must survive a re-run.
    """
    path = Path(site_dir) / REVIEW_QUEUE_DIRNAME / ADJUDICATIONS_FILENAME
    data = _read_json(path)
    if not isinstance(data, dict):
        return {}
    adj = data.get("adjudications")
    if not isinstance(adj, dict):
        return {}
    return {str(k): v for k, v in adj.items() if isinstance(v, dict)}



#: Fields whose change constitutes a NEW decision rather than a re-save. A
#: verdict whose class or reason moved was decided again, and its timestamp
#: should move with it.
_DECISION_FIELDS = ("verdict", "verdict_class", "rejection_reason", "notes")

#: The instant a verdict's key was pressed in the operator panel. Written by
#: the panel only, carried across saves by :func:`stamp_decision_times`, and
#: the sole input to ``tnv adjudication-throughput``.
KEYED_AT_FIELD = "keyed_at_utc"

#: The instant the item FIRST became the panel's current row in the sitting
#: that keyed it — when the operator first looked at it. Written beside
#: ``keyed_at_utc`` and meaningless without it. ⚠️ NOT a duration: the operator
#: may have left and come back; the time on the item is ``on_screen_s``.
SHOWN_AT_FIELD = "shown_at_utc"

#: Seconds the item was the current row before its key was pressed, summed
#: over every visit since the panel opened the site. A PER-ITEM floor on the
#: labour the item cost (time on rows looked at but never keyed belongs to
#: no item); absent, never 0, when a visit could not be timed.
ON_SCREEN_FIELD = "on_screen_s"

#: Seconds the keyed item was the current row INSIDE this keypress's own
#: interval — since the previous keypress on this panel (or the panel opening
#: the site). At most the interval, by construction; the interval minus it is
#: time with another row, or none, current (browsing, scrolling). Written
#: beside ``keyed_at_utc``; absent, never 0, when it could not be timed. The
#: paired self-check in ``tnv adjudication-throughput`` rests on THIS field:
#: a per-item ``on_screen_s`` total and a per-item interval cover different
#: windows and shift time between items (measurement review 2026-10-20).
ON_ITEM_FIELD = "on_item_since_key_s"

#: Who pressed the key: ``operator:<git user.email or USERNAME>``. Attribution
#: for labour and for finding the person to ask — NOT an authenticated
#: identity and NOT an attestation control (see the module comment above).
ACTOR_FIELD = "actor"

#: Everything a keypress says about itself. Carried and dropped TOGETHER by
#: :func:`stamp_decision_times`: an unchanged decision keeps all of them, a
#: decision re-made without a fresh keypress loses all of them, because each
#: describes the keypress that decided the OLD verdict.
KEYPRESS_FIELDS: tuple[str, ...] = (
    KEYED_AT_FIELD, SHOWN_AT_FIELD, ON_SCREEN_FIELD, ON_ITEM_FIELD, ACTOR_FIELD)


def _same_decision(old: dict, new: dict) -> bool:
    return all(old.get(f) == new.get(f) for f in _DECISION_FIELDS)


def stamp_decision_times(
    prior: dict[str, dict],
    adjudications: dict[str, dict],
    now_utc: str,
) -> dict[str, dict]:
    """Carry ``decided_at_utc`` forward, stamping only genuinely new decisions.

    Pure, so the policy below is testable without touching a disk.

    🔴 **A verdict that already existed WITHOUT a timestamp stays without one.**
    The 1,275 verdicts adjudicated before this shipped were decided on days
    nobody recorded; stamping them on the next save would put a confident, wrong
    time on irreplaceable human judgement — and it would land in exactly the
    field someone will later use to measure how long adjudication takes. An
    absent time is a fact; an invented one silently corrupts the measurement it
    exists to enable.

    A verdict whose decision FIELDS changed is a new decision and is re-stamped.
    A caller-supplied ``decided_at_utc`` is always respected.

    ``keyed_at_utc`` (the panel's keypress instant) rides along by the same
    rule: an unchanged decision keeps the one on disk when the caller sent
    none; a changed decision without a FRESH one loses the stale one, since
    the old keypress no longer describes this verdict. "Fresh" means not
    the value already on disk — a writer that edits a full record in place
    (`tnv.screening.resolve_contested_module`) passes the old stamp back,
    and that is not a keypress. Never invented.

    ``shown_at_utc``, ``on_screen_s``, ``on_item_since_key_s`` and ``actor``
    (:data:`KEYPRESS_FIELDS`) are carried by the same rule, as a set: the
    screen-time fields only mean anything
    beside the keypress they were measured for, so they go wherever
    ``keyed_at_utc`` goes; a passed-through keypress drags the passed-through
    ``actor`` with it (the record came back whole from a writer that is not
    that person). An ``actor`` sent WITHOUT any keypress on a new or changed
    decision is kept as sent — a command-line writer may name who decided
    without timing it.
    """
    out: dict[str, dict] = {}
    for did, entry in adjudications.items():
        item = dict(entry)
        old = prior.get(did)
        unchanged = old is not None and _same_decision(old, item)
        if item.get("decided_at_utc"):
            pass                                    # caller knows better
        elif unchanged:
            # Unchanged. Carry the old stamp — including its ABSENCE.
            if old.get("decided_at_utc"):
                item["decided_at_utc"] = old["decided_at_utc"]
        else:
            item["decided_at_utc"] = now_utc        # new, or decided again
        old_keyed = (old or {}).get(KEYED_AT_FIELD)
        new_keyed = item.get(KEYED_AT_FIELD)
        if unchanged:
            # Carry each keypress fact the caller did not send — including,
            # for each, its ABSENCE — UNLESS the caller sent a keypress of
            # its own: then what it did not send was measured around the OLD
            # keypress and must not sit beside the new one (code review
            # 2026-10-20: a verdict set off-screen sends keyed + actor and
            # no shown/on-screen, and would have inherited a stale pair).
            same_key = not new_keyed or new_keyed == old_keyed
            for field in KEYPRESS_FIELDS:
                if same_key and not item.get(field) and old.get(field):
                    item[field] = old[field]
        else:
            passed_through = bool(old_keyed) and new_keyed == old_keyed
            fresh = bool(new_keyed) and not passed_through
            if not fresh:
                # No keypress decided THIS verdict: a stale instant, and what
                # was measured around it, describe nothing here.
                item.pop(KEYED_AT_FIELD, None)
                item.pop(SHOWN_AT_FIELD, None)
                item.pop(ON_SCREEN_FIELD, None)
                item.pop(ON_ITEM_FIELD, None)
            if passed_through:
                item.pop(ACTOR_FIELD, None)     # came back whole, not pressed
        out[did] = item
    return out


def decision_intervals_s(adjudications: dict[str, dict]) -> list:
    """Seconds between consecutive timestamped decisions, oldest first.

    The raw material for "how long does adjudication actually take", which is
    currently an assumption in every unit-economics discussion. Un-timestamped
    verdicts are EXCLUDED rather than treated as zero-duration, so a run that
    predates stamping yields an empty list rather than a fabricated 0 s median.

    Gaps across sessions are left in — a caller wanting per-item working time
    should discard outliers deliberately rather than have this hide them.
    """
    from datetime import datetime

    stamps = []
    for entry in adjudications.values():
        raw = entry.get("decided_at_utc")
        if not raw:
            continue
        try:
            stamps.append(datetime.fromisoformat(str(raw)))
        except ValueError:
            continue
    stamps.sort()
    return [(b - a).total_seconds() for a, b in zip(stamps, stamps[1:])]


def module_ids_by_detection(site_dir: str | Path) -> dict[str, tuple]:
    """`{detection_id -> (module_id, crop_grid_version)}` from
    ``analysis/solar_detections.json``.

    Empty when the file is absent or holds no module ids — the Terra and
    hand-crafted paths never write one.

    ⚠️ Returns a PAIR, not a bare id. ``module_id`` is ``r{row}m{index_in_row}``
    — an index into a crop grid — so it is meaningless without the grid that
    produced it. Carrying one without the other is what lets a re-keyed grid
    re-point a label silently.
    """
    data = _read_json(Path(site_dir) / "analysis" / "solar_detections.json")
    if not isinstance(data, list):
        return {}
    out = {}
    for rec in data:
        if not isinstance(rec, dict):
            continue
        did, mid = rec.get("detection_id"), rec.get("module_id")
        if did and mid:
            gv = rec.get("crop_grid_version")
            out[str(did)] = (str(mid), str(gv) if gv else None)
    return out


#: Fields `stamp_finding_locator` writes — what a verdict knows about WHERE it
#: was, independently of any particular detect run.
LOCATOR_FIELDS: tuple = ("track_id", "lat", "lon", "asset_address")


def finding_locators_by_detection(site_dir: str | Path) -> dict[str, dict]:
    """`{detection_id -> {track_id, lat, lon, asset_address}}`.

    🔴 WHY THIS EXISTS. An adjudication recorded `verdict`, `verdict_class`,
    `module_id` and `crop_grid_version` — **and nothing about where the finding
    is.** Each of those is meaningful only relative to one detect run:
    `module_id` is `sha256(frame)[:12]:r{row}m{index}`, so it is FRAME-LOCAL,
    and `crop_grid_version` merely names the grid that gave it meaning.

    ⛔ THE CONSEQUENCE, MEASURED ON BLOCK 087: 64 confirmed verdicts did not
    join the current detection set, and because the record holds no position
    they are **unrecoverable even in principle** — there is nothing to search
    with. A human looked at those modules and judged them, and the platform
    retains no way to say which glass they were looking at.

    This is the cheap, purely additive fix: carry the locator at the moment the
    verdict is saved, while it is still known.

    ⚠️ IT DOES NOT MAKE VERDICTS TRANSFER BETWEEN FLIGHTS and must not be read
    as doing so. A positional cross-flight join is REFUTED by measurement —
    track-to-track separation on block 087 is p50 0.88 m with 76% of tracks
    having a neighbour within 1 m, against metre-grade non-RTK positioning, so
    any radius wide enough to absorb the error is ambiguous nearly everywhere.
    What this buys is that the information needed to attempt a re-join later —
    with RTK, or an as-built module map — is no longer discarded at save time.
    """
    data = _read_json(Path(site_dir) / "analysis" / "solar_detections.json")
    if not isinstance(data, list):
        return {}
    out: dict = {}
    for rec in data:
        if not isinstance(rec, dict):
            continue
        did = rec.get("detection_id")
        if not did:
            continue
        loc = {
            "track_id": rec.get("track_id"),
            "lat": rec.get("centroid_lat"),
            "lon": rec.get("centroid_lon"),
            "asset_address": rec.get("asset_address"),
        }
        # ⛔ Only record what is actually known. A key present with None reads
        # as "we looked and there is none", which is a different claim from
        # "this run did not carry that field".
        loc = {k: v for k, v in loc.items() if v is not None}
        if loc:
            out[str(did)] = loc
    return out


def stamp_finding_locator(adjudications: dict, index: dict) -> dict:
    """Carry `track_id` / `lat` / `lon` / `asset_address` onto each verdict.

    ⚠️ NEVER OVERWRITES, for the reason `stamp_module_ids` gives: the stamp
    records where the operator was LOOKING, and a later run that moves the crop
    grid or re-tracks must not rewrite that history.

    ⭐ `track_id` is the one that changes what a verdict MEANS. `module_id` is
    frame-local, so a verdict keyed on it judges one OBSERVATION; `track_id`
    groups every frame that saw the same physical module, so a verdict keyed on
    it judges a MODULE. Measured on block 087: 452 confirmed verdicts resolve
    to 308 distinct tracks — 144 are repeat judgements of glass already judged.
    """
    out = {}
    for did, rec in (adjudications or {}).items():
        rec = dict(rec) if isinstance(rec, dict) else rec
        if isinstance(rec, dict):
            loc = index.get(str(did))
            if isinstance(loc, dict):
                for name in LOCATOR_FIELDS:
                    if rec.get(name) is None and loc.get(name) is not None:
                        rec[name] = loc[name]
        out[did] = rec
    return out


def stamp_module_ids(adjudications: dict, index: dict) -> dict:
    """Carry a re-run-survivable join key onto each verdict.

    🔴 **`detection_id` is `uuid4`, minted fresh by every detect run.** Measured
    on a 60-frame re-run of block 087: **0 of 102** detection ids survived, while
    **101 of 101** `module_id`s did — it is `frame_key:module_key`, and
    `frame_key` is content-addressed from the frame's own sha256. Since `tnv
    run`, the GUI Process worker and `full_pipeline_worker` all re-run detect
    immediately before analyse, a `detection_id`-only join orphans 100% of
    verdicts in every one-click flow.

    Stamped HERE rather than at each call site, for the reason
    `_combine_model_versions` gives about its own mandatory argument: a
    convention you must remember is a convention that gets forgotten.

    ⚠️ An existing `module_id` is never overwritten. The stamp records which
    module the operator was LOOKING AT; a later detect run that re-keys the crop
    grid (the pending registration fix does exactly that) must not silently
    rewrite that history.

    `crop_grid_version` rides alongside and is protected the same way: it is the
    grid that gave `module_id` its meaning, and `tnv.verdicts` compares it before
    trusting the fallback. Stamped together, because a module id whose grid is
    unknown is exactly the state this pair exists to prevent.
    """
    out = {}
    for did, rec in (adjudications or {}).items():
        rec = dict(rec) if isinstance(rec, dict) else rec
        if isinstance(rec, dict) and not rec.get("module_id"):
            entry = index.get(str(did))
            if entry:
                # ⚠️ Refuse anything that is not the documented pair. A bare
                # 2-character string would unpack into two characters SILENTLY,
                # writing a one-letter module_id that still joins to nothing and
                # reads as "stamped".
                if not (isinstance(entry, tuple) and len(entry) == 2):
                    raise TypeError(
                        "module id index must map detection_id -> "
                        "(module_id, crop_grid_version); got "
                        f"{entry!r} for {did!r}")
                mid, gv = entry
                rec["module_id"] = mid
                if gv and not rec.get("crop_grid_version"):
                    rec["crop_grid_version"] = gv
        out[did] = rec
    return out


def _merge_onto_existing_module_records(
    prior: dict[str, dict], adjudications: dict[str, dict],
) -> dict[str, dict]:
    """Never mint a SECOND verdict record on a module that already has one.

    🔴 THE FAILURE THIS PREVENTS, measured 2026-09-04. A verdict is
    keyed by the `detection_id` current when it was recorded. `detection_id` is
    uuid4 and survives 0 of 102 re-detects, so after a re-run the same physical
    module is addressed by a NEW id -- and saving a verdict under it leaves the
    old record in place. The module then carries two verdicts, cannot be
    attributed to either, and `tnv.holdout` blocks it: the trainer refuses, and
    the holdout prefix it sits in cannot be completed.

    30 of the first 200 members of the block-087 holdout queue were in exactly
    this state, and one module already carried TWO. Re-adjudicating does not
    clear it -- without this, every attempt deepened it.

    ⚠️ MERGES ONTO THE EXISTING KEY rather than replacing it. The old
    key is what the 1,275 pre-existing verdicts are keyed by and what any
    already-written analysis refers to; re-keying them here would be a bulk
    rewrite of human judgement as a side effect of one save. The VERDICT is
    updated in place, so the operator's newest look wins, and
    ``superseded_verdict`` records what it replaced -- a changed verdict is a
    fact about the corpus and must not vanish silently.

    Existing duplicates are left ALONE. They are a real data problem that
    `holdout_is_random` reports and the trainer names; quietly collapsing them
    here would resolve a contradiction between two human judgements by
    arithmetic, which nothing in this module has standing to do.
    """
    by_mod: dict = {}
    for key, rec in prior.items():
        mod = rec.get("module_id")
        if mod:
            by_mod.setdefault(mod, []).append(key)

    out: dict = {}
    for key, rec in adjudications.items():
        mod = rec.get("module_id")
        existing = by_mod.get(mod) if mod else None
        # Only when the module has exactly ONE prior record under a DIFFERENT
        # key. Zero means nothing to merge; more than one is the pre-existing
        # ambiguity above, and picking a target there would be a guess.
        if existing and len(existing) == 1 and existing[0] != key:
            target = existing[0]
            merged = dict(prior[target])
            was = merged.get("verdict")
            # A verdict re-keyed onto the module's existing record without a
            # keypress of its own must not inherit the OLD record's keypress
            # — its instant, when it was shown, how long, or who pressed it —
            # when the decision changed: all of them describe a different
            # verdict. And a record WITH a keypress of its own replaces the
            # old keypress wholesale: whatever it does not carry (the panel
            # sends no `shown_at_utc` for a verdict set off-screen) must not
            # be back-filled from the OLD keypress either (measurement
            # review 2026-10-20: a stale shown_at next to a fresh keyed_at
            # read as an hours-long span).
            if KEYED_AT_FIELD in rec:
                for field in KEYPRESS_FIELDS:
                    if field not in rec:
                        merged.pop(field, None)
            elif not _same_decision(merged, rec):
                for field in KEYPRESS_FIELDS:
                    merged.pop(field, None)
            merged.update(rec)
            if was and was != rec.get("verdict"):
                merged["superseded_verdict"] = was
            out[target] = merged
        else:
            out[key] = rec

    # ⛔ NO CARRY-FORWARD. `save_adjudications` has REPLACE semantics --
    # it writes exactly what it is given -- and the panel CLEARS a verdict by
    # omitting it. Restoring unmentioned prior records here would make deleting
    # a verdict impossible, which two operator tests caught immediately. The
    # caller owns completeness; this function owns not creating duplicates.
    return out


def save_adjudications(
    site_dir: str | Path,
    adjudications: dict[str, dict],
    *,
    site_short_id: str = "",
    updated_at_utc: Optional[str] = None,
) -> Path:
    """Write the durable human verdicts to ``review_queue/adjudications.json``.

    ``adjudications`` maps ``detection_id -> {verdict, verdict_class, ...}``.
    ``updated_at_utc`` is injectable for deterministic tests.

    **Atomic** — written to a temp file in the same directory and then
    :func:`os.replace`d over the target. This file is the whole reason
    verdicts live apart from ``queue.json``: it is the durable record of
    irreplaceable human judgement, and a plain ``write_text`` truncates the
    target before writing, so a failure mid-write (disk full, process killed
    between adjudication sessions) would destroy every PREVIOUSLY saved
    verdict, not merely fail to add the new ones. Same temp-file + replace
    discipline as :func:`tnv.last_aircraft_cache.save_last_aircraft`.

    Raises on failure — unlike the read path, a save that did not happen must
    never look like one that did. The caller is responsible for telling the
    operator, whose labels are otherwise silently gone.
    """
    site_dir = Path(site_dir)
    out_dir = site_dir / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)

    if updated_at_utc is None:
        from datetime import datetime, timezone

        updated_at_utc = datetime.now(timezone.utc).isoformat()

    # Per-verdict decision times. Read the prior file FIRST so an unchanged
    # verdict keeps its original stamp instead of being re-dated on every save —
    # otherwise every timestamp would collapse to the last save and the field
    # would measure nothing.
    adjudications = stamp_decision_times(
        load_adjudications(site_dir), adjudications, updated_at_utc,
    )
    # ...and the join key that survives a detect re-run. Best-effort: a missing
    # or unreadable solar_detections.json must never cost a save of irreplaceable
    # human judgement.
    try:
        adjudications = stamp_module_ids(
            adjudications, module_ids_by_detection(site_dir))
    except Exception:  # noqa: BLE001
        logger.warning("could not stamp module ids onto adjudications for %s",
                       site_dir, exc_info=True)
    # ...and WHERE the finding is, which the record carried nothing about. See
    # `finding_locators_by_detection`: 64 confirmed verdicts on block 087 are
    # unrecoverable even in principle because there is no position to search
    # with. Best-effort for the same reason as above — never cost a save of
    # irreplaceable human judgement.
    try:
        adjudications = stamp_finding_locator(
            adjudications, finding_locators_by_detection(site_dir))
    except Exception:  # noqa: BLE001
        logger.warning("could not stamp finding locators onto adjudications "
                       "for %s", site_dir, exc_info=True)
    adjudications = _merge_onto_existing_module_records(
        load_adjudications(site_dir), adjudications)

    payload = {
        "schema_version": REVIEW_QUEUE_SCHEMA_VERSION,
        "site_short_id": site_short_id or _read_short_id(site_dir),
        "updated_at_utc": updated_at_utc,
        "adjudications": adjudications,
    }
    out_path = out_dir / ADJUDICATIONS_FILENAME

    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(
        prefix=".adjudications.", suffix=".json.tmp", dir=str(out_dir),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:  # pragma: no cover - best-effort
                pass
        os.replace(tmp_path, out_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover - best-effort
            pass
        raise
    return out_path


def _emit_captured(
    site_dir: Path, n_items: int, total_flagged: int, reasons: list[str]
) -> None:
    """Best-effort audit event mirroring ``tnv.analyze``'s gate-fired emit."""
    try:
        from tnv.audit_log import emit as _audit_emit

        _audit_emit(
            site_dir=site_dir,
            tenant_id="",
            site_id="",
            mission_id="",
            domain="solar",
            actor="tnv.review_queue.capture",
            event_type="review_queue.captured",
            severity="info",
            details={
                "n_items": n_items,
                "total_flagged": total_flagged,
                "capped": total_flagged > n_items,
                "trigger": TRIGGER_ALL_DELTA_T_RANKED,
                "unpublishable_reasons": reasons,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        pass


__all__ = [
    "REVIEW_QUEUE_SCHEMA_VERSION",
    "REVIEW_QUEUE_DIRNAME",
    "REVIEW_QUEUE_FILENAME",
    "ADJUDICATIONS_FILENAME",
    "VERDICTS",
    "TRIGGER_ALL_DELTA_T_RANKED",
    "DEPRIORITIZED_CLASSES",
    "DEFAULT_MAX_REVIEW_ITEMS",
    "ReviewItem",
    "ReviewQueue",
    "AdjudicationSummary",
    "capture_review_queue",
    "load_review_queue",
    "load_adjudications",
    "module_ids_by_detection",
    "capture_holdout_queue",
    "stamp_module_ids",
    "save_adjudications",
    "summarize_verdicts",
    "summarize_adjudications",
]


def main(argv=None) -> int:
    """``python -m tnv.review_queue <site_dir> --holdout <draw.json>``

    Presents an evaluation holdout for adjudication IN DRAW ORDER, replacing
    whatever queue.json holds. The operator app then opens it with no changes:
    it reads `review_queue/queue.json` and the panel already knows what a
    holdout queue is.

    ⚠️ It REPLACES the active-learning queue, and that is the intended
    trade rather than an oversight. Two queues would need a picker in the GUI,
    a second file, and a way to be sure which one a verdict belonged to -- and
    verdicts are keyed by detection_id in ONE adjudications file either way, so
    a verdict recorded here is not lost when the active-learning queue comes
    back. `capture_review_queue` now refuses to overwrite a holdout queue, so
    the reverse direction cannot happen by accident.
    """
    import argparse

    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--holdout", type=Path, required=True,
                    help="a draw written by scripts/draw_evaluation_holdout.py")
    ap.add_argument("--prefix-target", type=int, default=None,
                    help="how far down the draw you intend to work; advisory, "
                         "shown as progress in the operator panel")
    ap.add_argument("--restore-active-learning", action="store_true",
                    help="put the ordinary active-learning queue back, "
                         "discarding the holdout PRESENTATION (verdicts already "
                         "recorded are in adjudications.json and are untouched)")
    a = ap.parse_args(argv)

    if a.restore_active_learning:
        path = capture_review_queue(a.site_dir, force=True)
        print(f"active-learning queue restored: {path}")
        return 0 if path else 1

    path = capture_holdout_queue(a.site_dir, a.holdout,
                                 prefix_target=a.prefix_target)
    if path is None:
        print("nothing written -- the draw resolved to no adjudicable members")
        return 1

    q = load_review_queue(a.site_dir)
    adj = load_adjudications(a.site_dir)
    # The prefix, computed by the SAME code the trainer and the claim use, so
    # the number the operator is told matches the number that decides whether
    # a holdout exists.
    from tnv.holdout import (adjudicated_prefix, ambiguous_modules, load,
                             verdict_index)
    pre = adjudicated_prefix(load(a.holdout), *verdict_index(adj),
                             ambiguous_mods=ambiguous_modules(adj))

    print(f"wrote {path}")
    print(f"  members shown      {len(q.items)} of {q.total_flagged} drawn")
    if q.total_flagged > len(q.items):
        print(f"  UNRESOLVED         {q.total_flagged - len(q.items)} -- the "
              "prefix stops at the first one")
    print(f"  adjudicated prefix {pre['prefix_len']}"
          + (f" of a {a.prefix_target} target" if a.prefix_target else ""))
    print(f"  answered elsewhere {pre['n_outside_prefix']} (below the prefix; "
          "training data, not holdout)")
    print("  ordering           DRAW ORDER -- work it from the top")
    print("  blinded            artifact_score, class_slug, class_name, "
          "severity, priority")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
