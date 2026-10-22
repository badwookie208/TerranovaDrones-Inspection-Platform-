"""
Anomaly classifier per IEC TS 62446-3 Annex B taxonomy.

Takes a list of raw anomaly observations (each with location, delta_t, and
optional shape/context hints) and returns a list of classified Anomaly objects
with class, severity, confidence, and a recommended action.

This is deterministic CV-grade classification (not ML). Class assignment is
driven by signed delta_t plus optional pattern hints. The thresholds come from
config/iec_thresholds.toml so they can be tuned without code changes.

Pattern hints accepted (all optional, lowercase strings):
    "string_uniform"      - entire string uniformly HOT (open-circuit: exports no
                            power, so absorbed energy becomes heat)
    "module_uniform"      - one module uniformly HOT, neighbours normal (module outage)
    "substring"           - 1/3 or 2/3 of module hot (bypass-diode)
    "single_cell"         - single-cell hotspot
    "multi_cell"          - cluster of hot cells
    "edge_gradient"       - hot toward frame edge (PID signature)
    "junction_box"        - localized at j-box location
    "soiling"             - matches RGB ortho deposit
    "shadow_match"        - matches vegetation shadow
    "irregular_diffuse"   - diffuse warm patch, irregular shape (crack/delam)
    "angle_dependent"     - changes with view angle (reflection - false positive)
"""
from __future__ import annotations

import tomllib
import logging

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

from tnv.verify_on_site import verified_action


# Severity → priority label mapping. Salvaged from HelioSight (May 2026)
# per the 2026-05-26 salvage decision. The IEC TS 62446-3 severity strings
# (High / Medium-High / Medium / Low) remain the canonical vocabulary in
# config/iec_thresholds.toml; the P0-P3 labels are a CFO-friendly display
# overlay used in customer-deliverable reports. P0 mirrors HelioSight's
# "safety / fire risk" tier; P1 = significant production loss; P2 = monitor
# + schedule; P3 = defer to scheduled maintenance.
SEVERITY_TO_PRIORITY: dict[str, str] = {
    "High":        "P0",
    "Medium-High": "P1",
    "Medium":      "P2",
    "Low":         "P3",
}


#: 🔥 FIRE RISK -> WORK-ORDER TIER. 1 is the most dangerous.
#:
#: P0-P3 is the whole vocabulary — `production_loss` records that a fourth tier
#: "is not a tier at all" — so rank 5 shares P3 with rank 4. They are the two
#: least dangerous either way.
DANGER_RANK_TO_PRIORITY: dict = {1: "P0", 2: "P1", 3: "P2", 4: "P3", 5: "P3"}

#: Classes already warned about, so the fallback below says it once per class
#: per process rather than once per finding.
_DANGER_FALLBACK_WARNED: set = set()


def priority_for_class(class_cfg: dict, slug: str = "") -> str:
    """The work-order tier for a class: FIRE RISK first, severity as fallback.

    🔴 P0 HAS ALWAYS BEEN LABELLED "safety / fire risk" — in this module's own
    comment and in the report's CSS — and it was assigned from `severity`,
    which is a PRODUCTION quantity. So `module_outage` was P0: the largest
    energy loss on the site and, per the platform owner, the *least* dangerous
    fault there is. A dead module carries no current; there is nothing to
    overheat. The label claimed a fire risk the assignment never measured.

    ⭐ `danger_rank` (2026-09-10, ranked by the owner) is the fire axis stated
    separately from the money axis:

    | | danger | derate |
    |---|---|---|
    | multi_cell_hotspot | 2 | 0.10 |
    | single_cell_hotspot | 3 | 0.05 |
    | bypass_diode | 4 | 0.333 |
    | module_outage | **5** | **1.0** |

    The two axes run in opposite directions at the bottom, which is exactly why
    one field could not carry both.

    ⛔ A CLASS WITH NO RANK IS NOT GIVEN ONE. Fire risk is domain knowledge, not
    something this function can infer from a derate or a temperature — and
    quietly defaulting would put a fabricated safety judgement on a work order.
    Unranked classes keep the old severity mapping and say so, once each.
    """
    rank = (class_cfg or {}).get("danger_rank")
    if isinstance(rank, int) and rank in DANGER_RANK_TO_PRIORITY:
        return DANGER_RANK_TO_PRIORITY[rank]
    if slug and slug not in _DANGER_FALLBACK_WARNED:
        _DANGER_FALLBACK_WARNED.add(slug)
        logger.warning(
            "%r has no danger_rank, so its priority still comes from "
            "`severity` — a PRODUCTION quantity standing in for fire risk. "
            "Rank it in config/iec_thresholds.toml; nothing here can infer it.",
            slug)
    return severity_to_priority((class_cfg or {}).get("severity", ""))


def severity_to_priority(severity: str) -> str:
    """Map IEC TS 62446-3 severity (config/iec_thresholds.toml) to a P0-P3 label.

    Used by the report template + the production-loss summary's by_class
    table for the CFO-facing priority-pill UI. Unknown severities fall
    through to P3 (defer) rather than raising — defensive against future
    config changes that add new severity tiers.
    """
    return SEVERITY_TO_PRIORITY.get(severity, "P3")


#: The MONITOR tier's class slug, defined once so "is this a reportable anomaly?"
#: has a single answer. It is NOT an IEC anomaly class: it holds warm cells measured
#: BELOW the single-cell floor (block 072: the detector fires on 34 of 39 marked
#: hotspots and every one runs 2.2-8.4 K), reported at Low severity with zero
#: production derate so the operator sees them without them becoming work orders.
#:
#: ⚠️ Counting these as anomalies corrupts more than a sentence: ``anomaly_count``
#: feeds the YEAR-OVER-YEAR delta (``tnv/yoy/yoy.py``), the portfolio dashboard
#: rollup and the CMMS payload. A site's first post-monitor inspection would show a
#: large jump against a prior run from before this tier existed — reading as "the
#: array got much worse" when nothing changed but the reporting.
MONITOR_CLASS_SLUG = "warm_cell_monitor"


# Pattern -> class slug. Most-specific hints first.
logger = logging.getLogger(__name__)


PATTERN_TO_CLASS = {
    "angle_dependent":   "reflection_artifact",
    "string_uniform":    "string_outage",
    "module_uniform":    "module_outage",
    "substring":         "bypass_diode",
    "single_cell":       "single_cell_hotspot",
    # A warm cell measured BELOW the IEC single-cell floor. Its own class so it
    # can never be read as a single-cell hotspot: severity Low, ZERO production
    # derate, and an action that says monitor rather than dispatch.
    "sub_threshold_warm_cell": "warm_cell_monitor",
    "multi_cell":        "multi_cell_hotspot",
    "edge_gradient":     "pid",
    "junction_box":      "junction_box",
    "soiling":           "soiling",
    "shadow_match":      "vegetation_shading",
    "irregular_diffuse": "glass_crack",
}


@dataclass
class RawAnomaly:
    """An anomaly observation prior to classification."""
    id: str
    lat: float
    lon: float
    delta_t_c: float                   # Signed: + hotter, - cooler than baseline
    module_id: Optional[str] = None    # E.g. "INV-03/STR-12/MOD-08" if known
    #: Which crop grid produced ``module_id``. Carried so
    #: ``tnv.verdicts`` can refuse a verdict recorded against a different
    #: grid instead of mis-joining it onto different glass.
    crop_grid_version: Optional[str] = None
    inverter_id: Optional[str] = None
    string_id: Optional[str] = None
    pattern_hints: list[str] = field(default_factory=list)
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None
    #: How many PHYSICAL modules this anomaly covers. ``None`` = one module,
    #: which is every per-frame detection. Set only by a source that groups
    #: modules (the uniform-warm outage post-pass), and consumed by
    #: ``tnv/production_loss.py``. See ``_module_count_for`` there.
    affected_module_count: Optional[int] = None
    #: Upper end of the count BRACKET, set only when the fault is bigger than one
    #: frame can resolve, in which case ``affected_module_count`` is a floor rather
    #: than a measurement and the loss is quoted as a range.
    affected_module_count_max: Optional[int] = None
    #: The composed model_version of the detection this came from. Carried so the
    #: DELIVERABLE can be filtered to proven components: a run may legitimately
    #: contain both -prod and -candidate findings, and only the former may reach a
    #: customer. ``None`` on paths with no in-house model (hand-authored rows).
    model_version: Optional[str] = None


@dataclass
class ClassifiedAnomaly:
    """An anomaly after classification."""
    id: str
    lat: float
    lon: float
    delta_t_c: float
    class_slug: str
    class_name: str
    severity: str
    #: 0.0 to 1.0, or None when `class_source == "inspector"` — an inspector's
    #: judgement is not a probability, and the model's number was computed for
    #: the class it chose, not the one the human did.
    confidence: Optional[float]
    recommended_action: str
    production_derate: float           # 0..1, fraction of module/string output lost
    address: str                       # Human-readable: "INV-03 / STR-12 / MOD-08"
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None
    kw_affected: float = 0.0           # Filled in by production_loss module
    annual_loss_usd: float = 0.0       # Filled in by production_loss module (per-anomaly $ loss)
    #: Upper end of the loss BRACKET, filled in by production_loss only for a fault
    #: bigger than one frame (see affected_module_count_max). 0.0 = no range: the
    #: frame contained the whole fault and annual_loss_usd is the answer.
    kw_affected_max: float = 0.0
    annual_loss_usd_max: float = 0.0
    priority: str = "P3"               # Derived from severity via SEVERITY_TO_PRIORITY
    # PR γ of the YoY trend arc — stamped by tnv.yoy.tag_repeat_anomalies
    # when the analyze pipeline finds a prior inspection at the same
    # location_id. None = either no prior run exists OR no match found.
    # JSON-serialises directly via asdict; backward-compat with
    # anomalies.json files written before this PR (deserialiser treats
    # missing key as None — same posture as PR #79's review_state).
    prior_run_match: Optional[dict] = None
    # --- Operator verdicts (D-BD3, 2026-08-25). Stamped by tnv.verdicts.
    #: The inspector's verdict for this finding: "confirmed" / "rejected" /
    #: "unsure". None = nobody has adjudicated it, which is NOT "the model was
    #: right" — it is "nobody looked".
    verdict: Optional[str] = None
    #: The class the inspector chose, when they chose one. None on a rejection
    #: (a rejection says what a thing is NOT) and on a confirmation that did not
    #: reclassify.
    verdict_class: Optional[str] = None
    #: 🔴 What the MODEL said, kept when a verdict overrode it. None means no
    #: override happened, so `class_slug` is still the model's own answer. The
    #: model's answer is never overwritten in place — the report shows both, and
    #: an audit has to be able to ask what the detector said before a human
    #: touched it.
    model_class_slug: Optional[str] = None
    #: Where `class_slug` came from: "model" (the default, unchanged behaviour)
    #: or "inspector". 🔴 Load-bearing for the customer exports: when it reads
    #: "inspector", `confidence` is None, because the model's probability was
    #: computed for a different class and does not transfer to a human's
    #: judgement.
    class_source: str = "model"
    #: Which physical module this observation is of — `frame_key:module_key`,
    #: carried through from `RawAnomaly`.
    #:
    #: 🔴 It exists here to be a JOIN KEY THAT SURVIVES A DETECT RE-RUN.
    #: `detection_id` is a `uuid4` minted per run; measured on a 60-frame re-run
    #: of block 087, **0 of 102** detection ids survived and **101 of 101**
    #: module ids did (`frame_key` is content-addressed from the frame's sha256).
    #: Every one-click flow re-runs detect before analyse, so without this an
    #: operator's verdicts orphan completely.
    #:
    #: ⚠️ It was already on `RawAnomaly` and was being folded into `address` and
    #: dropped — `_build_address` consumes it and nothing carried the value
    #: itself across. Per-OBSERVATION, not per-module: the same physical module
    #: seen in five frames has five of these.
    module_id: Optional[str] = None
    #: Which crop grid produced ``module_id``. Carried so
    #: ``tnv.verdicts`` can refuse a verdict recorded against a different
    #: grid instead of mis-joining it onto different glass.
    crop_grid_version: Optional[str] = None
    #: When the inspector decided, from `review_queue`'s per-decision stamp.
    #: None on verdicts recorded before that stamping shipped — absent, never
    #: invented.
    verdict_decided_at_utc: Optional[str] = None
    # Anomaly clustering (highest-ROI item from the 2026-06-05
    # three-perspective evaluation) — stamped by tnv.cluster.cluster_anomalies
    # when the analyze pipeline groups co-located same-class anomalies.
    # cluster_id == this anomaly's id when this anomaly IS the primary
    # of its cluster; cluster_id == primary's id when this anomaly is a
    # constituent. cluster_size = 1 for singletons (default). Backward-
    # compat with pre-cluster anomalies.json files: missing key defaults
    # to None / 1 (the dataclass defaults) — same three-layer pattern PR
    # α of YoY established for the location_id field.
    cluster_id: Optional[str] = None
    cluster_size: int = 1
    #: Carried straight through from RawAnomaly. ``None`` = one module. The
    #: report shows it so a reader can see WHY a line item costs what it does.
    affected_module_count: Optional[int] = None
    #: Upper end of the bracket (see RawAnomaly). ``None`` = the frame contained
    #: the whole fault, so there is one number and no range to show.
    affected_module_count_max: Optional[int] = None
    #: Carried through from RawAnomaly so the deliverable can exclude findings from
    #: components that are not -prod. See tnv.analyze's delivered/withheld split.
    model_version: Optional[str] = None
    #: True when this finding is HELD BACK from the customer deliverable because the
    #: component that produced it is not -prod. It stays in analysis/ and the review
    #: queue for adjudication; every customer-facing surface must skip it.
    #:
    #: A FLAG ON THE RECORD, not a filtered copy: the report and the punch-list
    #: exports are built by different code paths, and filtering in one of them is
    #: how a report came to say "does not report single cell hotspot" while listing
    #: single-cell hotspots in its own tables.
    #: Whether ``delta_t_c`` fell inside the assigned class's own ΔT range.
    #:
    #: 🔴 THIS WAS COMPUTED AND THROWN AWAY. The hint path at
    #: :func:`_classify_one` evaluates `in_range`, feeds it to
    #: :func:`_confidence_for`, and discards it. A pattern hint therefore
    #: assigns its class whatever the temperature says, and the only trace was
    #: a slightly lower confidence — a number no downstream reader interprets
    #: as "the ΔT criterion for this class was not met".
    #:
    #: Measured on block 087: **3,169 of 4,125 model-assigned
    #: `single_cell_hotspot` records (77%) sat below that class's own 20 K
    #: floor.** `warm_cell_monitor` was 0 of 4,830, which is the control —
    #: the criterion CAN be satisfied, so the 77% means something.
    #:
    #: ⛔ Recording it is the fix, NOT rejecting the assignment. A pattern hint
    #: beating the temperature is legitimate — it is the same argument a human
    #: thermographer makes when they call a substring-shaped warm band a diode
    #: failure at 7.8 K. What is not legitimate is doing that silently.
    #:
    #: ``None`` means no class with a ΔT range was assigned (``unclassified``).
    delta_t_in_class_range: Optional[bool] = None

    withheld_from_deliverable: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def is_repeat(self) -> bool:
        """Derived: ``True`` when ``prior_run_match`` is set.

        Surfaces as the 🔁 marker column in the punchlist XLSX so field
        crews can sort + prioritize known-bad modules. Renderers prefer
        this property over reading the dict directly so a future schema
        change to ``prior_run_match`` only updates one place."""
        return self.prior_run_match is not None

    @property
    def is_cluster_primary(self) -> bool:
        """Derived: ``True`` when this anomaly is the primary of its
        cluster (or a pre-cluster singleton).

        Surfaces as the de-dup gate in the XLSX export + the PDF
        report punchlist: only primaries are rendered. Pre-cluster
        records (``cluster_id is None``) are treated as their own
        cluster's primary so existing exports keep working unchanged.
        """
        if self.cluster_id is None:
            return True
        return self.cluster_id == self.id


def _load_thresholds(repo_root: Optional[Path] = None) -> dict:
    if repo_root is None:
        here = Path(__file__).resolve()
        for p in [here.parent, *here.parents]:
            if (p / "config" / "iec_thresholds.toml").exists():
                repo_root = p
                break
    if repo_root is None:
        raise RuntimeError("Could not locate config/iec_thresholds.toml")
    with open(repo_root / "config" / "iec_thresholds.toml", "rb") as f:
        return tomllib.load(f)


def anomaly_class_catalog(repo_root: Optional[Path] = None) -> list[tuple[str, str]]:
    """Canonical ``(slug, label)`` list of IEC anomaly classes.

    Sourced from ``config/iec_thresholds.toml`` ``[anomaly_classes]`` (the same
    table the classifier itself uses), plus the ``unclassified`` human-review
    fallback the classifier emits. This is the single source of truth for any UI
    class picker — e.g. the review-queue adjudication panel's class dropdown — so
    the picker tracks the config instead of a drifting hardcoded copy.
    """
    thresholds = _load_thresholds(repo_root)
    classes = thresholds.get("anomaly_classes", {})
    catalog = [
        (slug, cfg.get("label", slug))
        for slug, cfg in classes.items()
        if isinstance(cfg, dict)
    ]
    catalog.append(("unclassified", "Unclassified anomaly (human review)"))
    return catalog


def classes_with_no_producer(class_config: dict,
                             produced: "set") -> "list[str]":
    """Configured fault classes this run produced NO RECORDS for, as LABELS.

    ⚠️ **It cannot tell "the head ran and found none" from "nothing can
    produce this class".** Caught on the first real run: block 087 seg3
    returned `inspection_complete=True` -- the uniform head DID run -- with
    `module_outage` in this list. There is no class->head map in the
    platform (`HEAD_KEYS` is {hotspot, pattern, soiling}; nothing records
    that `module_outage` comes from `uniform`), so the distinction is not
    derivable today. Callers must word their disclosure so it is true
    EITHER way -- which is why the report says "no observations were
    produced" and NOT "was not screened for".

    🔴 THE DISCLOSURE MUST BE BUILT FROM THE TAXONOMY MINUS WHAT WAS PRODUCED,
    never from a Counter over the records that exist. A class with no producer
    at all appears in neither the delivered nor the withheld list, so counting
    records makes the classes the platform CANNOT SEE the ones it never
    mentions — absence rendering as "fine", the platform's signature defect.

    Two kinds of class are excluded, because their absence is a RESULT rather
    than a gap in scope:

    * **Reject-severity** — "we did not look for false positives" is not a scope
      limitation a customer needs told.
    * **The MONITOR tier** — it is populated by the same head that produces the
      reportable hotspot classes, so no records means "nothing fell below the
      threshold", not "nobody looked". Caught by reading the first real render:
      the demo report announced it had not screened for "Warm cell below IEC
      threshold (MONITOR)", which is the opposite of what an empty monitor tier
      means.

    ⚠️ ONE implementation, two callers — `tnv.analyze._coverage_statement` (the
    census report) and `tnv.screening._classes_not_screened` (the triage
    export). They had drifted: screening did this correctly while the census
    path counted records, so the census silently omitted whole fault classes.
    A quantity derived in two places drifts, and this one drifted into a
    customer document.
    """
    out = []
    for slug, cfg in (class_config or {}).items():
        if not isinstance(cfg, dict):
            continue
        if str(cfg.get("severity", "")).lower() == "reject":
            continue
        if slug == MONITOR_CLASS_SLUG:
            continue
        if slug not in produced:
            out.append(str(cfg.get("label") or slug))
    return sorted(out)


def _build_address(raw: RawAnomaly) -> str:
    parts = [p for p in (raw.inverter_id, raw.string_id, raw.module_id) if p]
    return " / ".join(parts) if parts else "(unaddressed)"


def _confidence_for(
    raw: RawAnomaly,
    class_slug: str,
    in_range: bool,
    class_cfg: Optional[dict] = None,
) -> float:
    """
    Heuristic confidence:
      - 0.95 if a specific pattern hint matched and delta_t in range
        (hint corroboration trumps borderline ΔT)
      - 0.80 if only delta_t-based (no pattern hint), comfortably inside range
      - 0.60 if no pattern hint and delta_t is borderline (within 20% of
        threshold edges) — operator should manually review
      - 0.40 if no pattern hint and delta_t weak / out of range
    """
    has_hint = any(PATTERN_TO_CLASS.get(h) == class_slug for h in raw.pattern_hints)
    if has_hint and in_range:
        return 0.95
    if in_range:
        if class_cfg is not None and _is_borderline(raw.delta_t_c, class_cfg):
            return 0.60
        return 0.80
    return 0.40


def _is_borderline(delta_t_c: float, class_cfg: dict) -> bool:
    """True if delta_t sits within 20% of either edge of the class's ΔT range.

    Reflection-artifact's ±100 °C "always-matches" range yields a 40 °C
    borderline shoulder on each side, which is wider than any other class's
    full range. Skip the check for that pseudo-class.
    """
    lo = class_cfg["delta_t_c_min"]
    hi = class_cfg["delta_t_c_max"]
    width = hi - lo
    if width <= 0:
        return False
    shoulder = 0.2 * width
    return (delta_t_c - lo) < shoulder or (hi - delta_t_c) < shoulder


def _classify_one(raw: RawAnomaly, thresholds: dict) -> ClassifiedAnomaly:
    classes = thresholds["anomaly_classes"]
    hint_set = set(raw.pattern_hints)

    # 1. Honor explicit pattern hints in PATTERN_TO_CLASS priority order
    # (reflection_artifact is first, so a reflection hint always wins —
    # protects against caller-supplied hint lists in arbitrary order).
    for hint, slug in PATTERN_TO_CLASS.items():
        if hint not in hint_set:
            continue
        cfg = classes.get(slug)
        if cfg is None:
            continue
        in_range = cfg["delta_t_c_min"] <= raw.delta_t_c <= cfg["delta_t_c_max"]
        return ClassifiedAnomaly(
            id=raw.id,
            lat=raw.lat,
            lon=raw.lon,
            delta_t_c=raw.delta_t_c,
            class_slug=slug,
            class_name=cfg["label"],
            severity=cfg["severity"],
            confidence=_confidence_for(raw, slug, in_range, cfg),
            delta_t_in_class_range=in_range,
            # Below the class floor the action is a verification, not a work
            # order — the same words the screening bundle prints (#896).
            recommended_action=verified_action(cfg["default_action"], slug, raw.delta_t_c,
                                               floor=cfg.get("delta_t_c_min")),
            production_derate=cfg["production_derate"],
            address=_build_address(raw),
            module_id=raw.module_id,
            crop_grid_version=raw.crop_grid_version,
            rgb_thumbnail=raw.rgb_thumbnail,
            thermal_thumbnail=raw.thermal_thumbnail,
            priority=priority_for_class(cfg, slug),
        )

    # 2. No hints? Fall back to delta_t-based assignment, most-specific first.
    # Order matters: bypass_diode beats single_cell when delta_t in both ranges.
    #
    # ⚠️ `string_outage` and `module_outage` sit at the END and are UNREACHABLE
    # from here: both span ΔT 3-25 and every earlier entry covers that band. They
    # are hint-only classes, so a DROPPED hint in the outage range prices a
    # fully-dead module as a minor defect — at ΔT 9 it becomes glass_crack,
    # derate 0.05 against 1.0, i.e. 1/20th of the loss.
    #
    # Harmless today: outages arrive from the uniform-warm post-pass
    # (`ml/inference/solar/thermal/uniform_anomaly.py`), which emits its
    # `full_module` hint unconditionally. It arms when trained pattern-classifier
    # weights ship — see that module's `confidence_floor` docs.
    #
    # 🔑 Do NOT reorder this list to "fix" the unreachability without deciding the
    # pricing consequence: it changes what EVERY hint-less detection in the 3-25
    # band costs. Pinned by tests/test_hintless_outage_underbills.py.
    fallback_order = [
        "bypass_diode",
        "single_cell_hotspot",
        "multi_cell_hotspot",
        "junction_box",
        "pid",
        "glass_crack",
        "soiling",
        "string_outage",
        "module_outage",
    ]
    for slug in fallback_order:
        cfg = classes.get(slug)
        if cfg is None:
            continue
        if cfg["delta_t_c_min"] <= raw.delta_t_c <= cfg["delta_t_c_max"]:
            return ClassifiedAnomaly(
                id=raw.id,
                lat=raw.lat,
                lon=raw.lon,
                delta_t_c=raw.delta_t_c,
                class_slug=slug,
                class_name=cfg["label"],
                severity=cfg["severity"],
                # True by construction: this branch only fires for a class
                # whose range already contains `delta_t_c`.
                confidence=_confidence_for(raw, slug, True, cfg),
                delta_t_in_class_range=True,
                recommended_action=verified_action(cfg["default_action"], slug, raw.delta_t_c,
                                               floor=cfg.get("delta_t_c_min")),
                production_derate=cfg["production_derate"],
                address=_build_address(raw),
            module_id=raw.module_id,
            crop_grid_version=raw.crop_grid_version,
                rgb_thumbnail=raw.rgb_thumbnail,
                thermal_thumbnail=raw.thermal_thumbnail,
                priority=priority_for_class(cfg, slug),
            )

    # 3. Unclassified — low delta_t, no hints. Tag for human review.
    return ClassifiedAnomaly(
        id=raw.id,
        lat=raw.lat,
        lon=raw.lon,
        delta_t_c=raw.delta_t_c,
        class_slug="unclassified",
        class_name="Unclassified anomaly (human review)",
        severity="Low",
        confidence=0.3,
        recommended_action="Manual review of thermal + RGB tile pair",
        production_derate=0.0,
        address=_build_address(raw),
        module_id=raw.module_id,
        crop_grid_version=raw.crop_grid_version,
        rgb_thumbnail=raw.rgb_thumbnail,
        thermal_thumbnail=raw.thermal_thumbnail,
        priority=severity_to_priority("Low"),
    )


def classify(raws: list[RawAnomaly]) -> list[ClassifiedAnomaly]:
    thresholds = _load_thresholds()
    out = []
    for r in raws:
        c = _classify_one(r, thresholds)
        # Stamped HERE, not inside _classify_one: that function has three
        # separate return sites and a fourth classification branch would
        # silently drop the field -- and dropping it under-bills the loss model
        # by however many modules the anomaly covers, without any error.
        # Pass-through fields belong in the one place they cannot be missed.
        c.affected_module_count = r.affected_module_count
        c.affected_module_count_max = r.affected_module_count_max
        c.model_version = r.model_version
        out.append(c)
    return out
