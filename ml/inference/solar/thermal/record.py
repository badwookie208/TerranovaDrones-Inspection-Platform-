from __future__ import annotations

"""
SolarDetection record — downstream-locked schema for solar PV thermal defects.

Two records, one detection
--------------------------
The solar pipeline persists detections in **two** shapes:

  1. ``SolarDetection`` (this module)  — rich, audit-friendly. Carries
     ``tenant_id``, ``mission_id``, ``site_id``, ``model_version``, full
     ``extraction_provenance``, and the originating ``head_key``. Backend
     persists this for audit + working-agreement #4 (model version + CRS
     recorded with every derived artifact).

  2. ``tnv.classify.RawAnomaly`` (legacy) — the lean shape that the existing
     ``tnv/analyze.py`` -> ``tnv/classify.py`` -> ``tnv/production_loss.py``
     -> ``tnv/punchlist.py`` pipeline reads from
     ``<site_dir>/analysis/raw_anomalies.json``. Its schema predates this
     scaffold and is **locked**: changing it would break the IEC TS 62446-3
     severity classifier and the punch-list exporter.

The projection :meth:`SolarDetection.to_raw_anomaly` produces the latter from
the former with no information loss for the downstream pipeline's purposes.

Architectural exception
-----------------------
This module contains the **sole** sanctioned import from ``tnv/`` anywhere
under ``ml/``. The general rule is that ``ml.inference`` is an upstream
producer for ``tnv``; importing the other direction would create a cycle. The
exception exists because:

  - The ``RawAnomaly`` shape is the integration contract with the existing
    PV pipeline, which predates this scaffold.
  - Re-declaring ``RawAnomaly`` here would risk drift (two definitions, two
    sources of truth, eventual mismatch).

Treat this as a one-off; do **not** add further ``tnv`` imports under
``ml/`` without an ADR. RGB defect detection, when it lands, will project
through the same ``to_raw_anomaly`` discipline rather than introducing a
parallel pathway.
"""

import copy
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Optional, Union
from uuid import UUID, uuid4

from shapely.geometry import Point, Polygon, mapping

# ---------------------------------------------------------------------------- #
# SOLE sanctioned import of tnv/ from anywhere under ml/.                       #
# ---------------------------------------------------------------------------- #
from tnv.classify import RawAnomaly


PatternHint = Literal[
    "single_cell",
    #: A single-cell signature whose ΔT is BELOW the IEC single-cell floor
    #: (``SINGLE_CELL_DELTA_T_MIN_C``). A distinct hint, not a flag on
    #: ``single_cell``, because the difference must survive every downstream
    #: lookup: routed as ``single_cell`` it would be tiered as an IEC
    #: single-cell hotspot and claim a severity the measurement does not
    #: support. Measured on block 072's gold set: the operator marked 39
    #: hotspots, the head fired on 34, and every one ran 2.2-8.2 K — real,
    #: visible, and under the line the standard draws.
    "sub_floor_single_cell",
    "sub_string",
    "full_string",
    "full_module",
    "hotspot_cluster",
    "linear",
    "random",
    "unknown",
]

# Mirrors the PatternHint Literal at runtime for validation.
_VALID_PATTERN_HINTS: frozenset[str] = frozenset(
    {
        "single_cell",
        "sub_floor_single_cell",
        "sub_string",
        "full_string",
        "full_module",
        "hotspot_cluster",
        "linear",
        "random",
        "unknown",
    }
)


#: Which component produced a detection. NOTE this is broader than
#: ``_version.HEAD_KEYS``: ``uniform`` and ``submodule`` emit records but are not
#: per-frame heads, so they belong here and not there. Neither has an entry in
#: ``MODEL_VERSION_REGISTRY`` under its own name — ``submodule`` carries
#: ``detect.SUBMODULE_MODEL_VERSION`` — so do NOT use this set to look up a
#: version.
HeadKey = Literal["hotspot", "pattern", "soiling", "uniform", "submodule"]
_VALID_HEAD_KEYS: frozenset[str] = frozenset(
    {"hotspot", "pattern", "soiling", "uniform", "submodule"}
)


# --------------------------------------------------------------------------- #
# Pattern-hint vocabulary translation                                          #
# --------------------------------------------------------------------------- #
#
# Why this exists
# ---------------
# ``SolarDetection.pattern_hint`` is the *learned* cv-ml vocabulary emitted by
# the hotspot / pattern / soiling heads. ``tnv/classify.py::PATTERN_TO_CLASS``
# is the *IEC-aligned* vocabulary keyed by ``tnv/classify.py::_classify_one``.
# The two vocabularies were designed independently and intersect only on
# ``single_cell``. Without translation, every other learned hint is silently
# dropped by the IEC classifier's ``PATTERN_TO_CLASS.get(hint)`` lookup,
# defeating the integration boundary that ``to_raw_anomaly`` exists for.
#
# Why translate here, not in ``tnv/``
# -----------------------------------
# ``RawAnomaly`` (and the JSON it serialises to in
# ``<site_dir>/analysis/raw_anomalies.json``) is the locked contract with the
# existing PV pipeline — punch-list export, production-loss calc, severity
# tiering all key off ``pattern_hints`` strings drawn from the IEC vocabulary.
# Translating here keeps the cv-ml-internal vocabulary free to evolve while
# the projection method remains the single point of synchronisation between
# the two.
#
# Maintenance rule
# ----------------
# If ``tnv/classify.py::PATTERN_TO_CLASS`` ever gains a new key, mirror it
# here. If the cv-ml vocabulary (the ``PatternHint`` Literal above) gains a
# new value, add a row to ``_PATTERN_HINT_TO_TNV`` — either pointing at an
# existing IEC slug, or mapping to ``None`` if the hint is ambiguous and
# should be dropped (fall through to ``tnv/classify.py``'s ΔT-only path).

# Internal cv-ml vocabulary -> tnv/classify.py PATTERN_TO_CLASS key.
# ``None`` means "drop the hint" (empty ``pattern_hints`` list -> IEC
# classifier uses its ΔT-only fallback ordering).
_PATTERN_HINT_TO_TNV: dict[str, Optional[str]] = {
    "single_cell":     "single_cell",
    # Deliberately NOT "single_cell": that slug routes to single_cell_hotspot,
    # whose severity this finding does not have. Its own slug keeps the sub-floor
    # reading visible all the way to the report instead of promoting it.
    "sub_floor_single_cell": "sub_threshold_warm_cell",
    "sub_string":      "substring",
    "full_string":     "string_uniform",
    "full_module":     "module_uniform",
    "hotspot_cluster": "multi_cell",
    "linear":          "irregular_diffuse",   # learned linear pattern -> IEC's irregular bucket (crack/delam family)
    "random":          None,                  # ambiguous; resolved by head_key-aware override below
    "unknown":         None,                  # explicit unknown -> drop entirely
}


def _translate_pattern_hint(hint: str, head_key: str) -> Optional[str]:
    """Translate a cv-ml ``pattern_hint`` to the ``tnv/classify.py`` vocabulary.

    Head-key-aware override: ``"random"`` from the soiling head means a
    diffuse warm region with no organised shape, which is exactly the IEC
    ``soiling`` slug's domain. ``"random"`` from any other head (the
    hotspot/pattern heads should rarely emit it) is treated as an irregular
    diffuse signature so the IEC classifier still has a chance to route it.

    Returns ``None`` when the hint should be dropped from
    ``RawAnomaly.pattern_hints`` so the IEC classifier falls through to its
    ΔT-only fallback ordering.
    """
    if hint == "random":
        if head_key == "soiling":
            return "soiling"
        return "irregular_diffuse"
    return _PATTERN_HINT_TO_TNV.get(hint)


@dataclass
class SolarDetection:
    """
    One solar PV thermal defect detection.

    Geometry is WGS84 (EPSG:4326). ``centroid_lat`` / ``centroid_lon`` are
    pre-computed from ``geometry.centroid`` so that downstream code that only
    needs a point (notably ``RawAnomaly``) does not need shapely.

    ``delta_t_c`` is the **signed** Celsius delta of the hotspot vs a *local*
    panel baseline (median of a dilated ring around the hotspot polygon). This
    is the core IEC field — ``tnv/classify.py`` keys severity tiers off it
    using thresholds from ``config/iec_thresholds.toml``.

    ``pattern_hint`` is the spatial-pattern lever that lets
    ``tnv/classify.py`` distinguish between hotspot / sub-string / full-string
    / full-module / cluster signatures *without* this module attempting
    classification itself. The projection to ``RawAnomaly.pattern_hints``
    emits a single-element list when the hint is not ``"unknown"``, and an
    empty list when it is (so ``tnv/classify.py`` falls through to its
    ΔT-only fallback path).

    Frame-space geometry
    --------------------
    ``frame_id`` / ``pixel_polygon`` / ``frame_hw`` record where in *which
    source frame* the detection was seen, alongside the WGS84 ``geometry``.

    They exist because absolute WGS84 position is **not usable as an
    association key on a non-RTK flight**: GPS error is 1–3 m against a 1.13 m
    module pitch, so no distance tolerance both merges the same module across
    frames and keeps neighbouring modules apart (gap-review C5; measured on
    block 85, where clustering merged 0 of 4,127 detections). *Relative* pose
    between nearby frames is far better — measured p90 **0.46 m** between
    consecutive frames — so matching happens in frame space and needs the
    frame-space coordinates that ``predict()`` previously computed and threw
    away.

    ``pixel_polygon`` is ``[(x, y), ...]`` in **whole-frame** pixels, x
    rightwards and y downwards (image convention), matching ``frame_hw =
    (height, width)``. Both are ``None`` together on any path that cannot
    honestly supply them — notably a head running on a 256×256 *module crop*,
    whose coordinates are crop-relative and would be a silent lie if stored
    here. ``None`` means "unknown", never "matches anything".

    ``frame_timestamp_utc`` is the frame's capture time, and it exists for
    **adjacency**, not ordering. Two detections can only be the same physical
    module if their frames overlap, and the *relative* pose error that makes
    matching possible only stays small for frames close in **time** (GPS drift
    is temporal — measured 0.24 m between consecutive frames vs 1.38 m between
    adjacent passes, which are spatially close but temporally far). It also
    separates battery-swap folders for free, since those are minutes apart.

    ⚠️ Measured on the real block-85 flight: DJI writes EXIF time at **1-second
    resolution**, while frames are ~0.7 s apart, so **up to 2 frames share a
    timestamp**. This field therefore CANNOT totally order frames, and nothing
    should try. It is sufficient for adjacency — a symmetric "within N seconds"
    gate — because the actual association decision is made by distance, and a
    ±1-frame ambiguity in a proximity window is harmless.
    """

    # Required identity / tenancy
    tenant_id: str
    mission_id: str
    site_id: str
    source_type: str  # mirrors extraction.source_type
    geometry: Union[Polygon, Point]
    delta_t_c: float
    confidence: Optional[float]      # None = this component reports none
    pattern_hint: PatternHint
    model_version: str
    head_key: HeadKey
    extraction_provenance: dict

    # Derived / optional fields with defaults
    crs: str = "EPSG:4326"
    centroid_lat: float = field(init=False)
    centroid_lon: float = field(init=False)
    peak_temp_c: Optional[float] = None
    baseline_temp_c: Optional[float] = None
    module_id: Optional[str] = None
    inverter_id: Optional[str] = None
    string_id: Optional[str] = None
    rgb_thumbnail: Optional[str] = None
    thermal_thumbnail: Optional[str] = None

    # ---- frame-space identity + geometry (frame-to-frame matching arc) ---- #
    # See the class docstring. frame_id + frame_timestamp_utc are what the
    # MATCHER needs (identity + adjacency); pixel_polygon + frame_hw are the
    # frame-space geometry, used for verification and the gold set.
    frame_id: Optional[str] = None
    frame_timestamp_utc: Optional[datetime] = None
    pixel_polygon: Optional[list[tuple[float, float]]] = None
    frame_hw: Optional[tuple[int, int]] = None

    #: Fraction of this detection's 256x256 module crop that was INVENTED by
    #: ``crop_to_array``'s ``BORDER_REPLICATE`` edge smear, in ``[0, 1]``.
    #:
    #: 🔴 Deliberately NOT a validation failure. Overhang is legitimate (see
    #: ``__post_init__``) and the crop is still the detector's real input, so
    #: rejecting these would drop true edge modules. The problem is that a
    #: partly-fabricated crop is *indistinguishable* from a whole one by eye —
    #: so the fraction is recorded and the REVIEW QUEUE gates on it, rather
    #: than the record refusing the detection.
    #:
    #: ``None`` means not computed (no ``pixel_polygon``/``frame_hw``), which is
    #: NOT the same as 0.0 and must not be coerced to it — see
    #: ``ml.inference.solar.thermal.module_crops.fabricated_fraction``.
    crop_fabricated_fraction: Optional[float] = None

    #: Where INSIDE the module crop the head actually fired, as
    #: ``(x_min, y_min, x_max, y_max)`` in **256x256 CROP pixels** — the same
    #: coordinate space as ``thermal_thumbnail`` and ``rgb_thumbnail``, so the
    #: review UI can draw it with no projection at all.
    #:
    #: 🔴 **NOT geography, and deliberately not called geometry.** The hotspot
    #: head is run over a crop with an identity geotransform, so the polygon it
    #: returns is crop pixels wearing an "EPSG:4326" label — a module 250 px tall
    #: comes back as "latitude 250", which is not a place. That mislabelling is
    #: why ``ml/.../detect.py::_classify_module`` discarded this for so long
    #: (see ``_CROP_PIXEL_GEOTRANSFORM``). Retaining it under a name that ends in
    #: ``_crop_px``, as four plain ints, is what makes it safe to keep: there is
    #: no CRS on it, nothing downstream can mistake it for a coordinate, and it
    #: can never reach ``geometry``.
    #:
    #: ``None`` means the head reported no per-blob extent (or the record came
    #: from a whole-flight source like the uniform-warm pass, which has no crop).
    defect_bbox_crop_px: Optional[tuple[int, int, int, int]] = None

    #: Filename of the source frame (e.g. ``DJI_..._0001_T.JPG``), so a reviewer
    #: can open the WHOLE frame the crop was cut from. A 256x256 module crop
    #: cannot show the row edge, the array geometry, or the shadow the module
    #: sits in — the context that decides several of the artifact classes.
    #:
    #: 🔑 **A human pointer, not an identity.** ``frame_id`` is content-addressed
    #: precisely because DJI restarts its image counter per card, so filenames
    #: collide across cards. Never join, dedupe or group on this field; use
    #: ``frame_id``. Basename only — an absolute path embeds a drive letter that
    #: stops meaning anything the moment the card is ejected.
    source_frame_name: Optional[str] = None
    #: P(this detection is an ARTIFACT) from `artifact_rejector`, 0-1, or None
    #: when the model is absent. None must not be read as 0.0, which would claim
    #: "certainly a real defect".
    #:
    #: 🔴 **THIS DECIDES WHAT A CUSTOMER IS SHOWN.** `tnv.suppression`
    #: withholds findings scoring at or above the checkpoint's threshold. It is
    #: also what orders the review queue.
    #:
    #: ⚠️ This comment read "SCORE ONLY — nothing is dropped on it while the
    #: model is `-candidate`" until 2026-08-27. That was true when written and
    #: stopped being true at #681, when suppression went live without waiting for
    #: `-prod`. The model card carried the same stale claim under a heading
    #: reading "it does not reject anything"; both are corrected together, since
    #: a reader who believes either will under-weight a change to this field.
    artifact_score: Optional[float] = None
    #: How far this UNIFORM finding stood above the other modules in its own
    #: frames (leave-all-flagged-out). ``None`` = there was no in-frame
    #: reference, which is NOT zero and NOT a failure -- see
    #: `uniform_anomaly.same_frame_excess_k`.
    #:
    #: 🔴 Serialised because without it a uniform finding CANNOT BE
    #: INTERPRETED after the fact. `delta_t_c` carries the excess over the
    #: rolling baseline, which is a cross-frame quantity and therefore moves
    #: with the frame's radiometric state -- the whole failure #763/#765
    #: addressed. This field is the same-frame quantity, and the only thing on
    #: disk that says whether a finding cleared the gate on its own merits or
    #: fell through with no reference. Diagnostic ONLY: nothing branches on it
    #: for severity, price, publishability or delivery.
    same_frame_excess_k: Optional[float] = None
    #: Which detect-layer RGB gate flagged this crop, if any - currently only
    #: ``"ground"``. An ANNOTATION, never a decision. Nothing may branch on it for
    #: severity, price, publishability or delivery.
    #:
    #: ⚠️ Who decides depends on the product, and an earlier version of this
    #: comment named only one: `tnv.analyze` + `tnv.suppression` withhold on
    #: `artifact_score`, but `tnv/screening.py::rank_confirmed` - today's actual
    #: deliverable - never calls suppression, gating on the OPERATOR's verdict and
    #: using the score only to SORT.
    #:
    #: 🔴 Until 2026-08-27 `is_ground_crop` DROPPED these instead, and the losses
    #: were unrecoverable and invisible: a dropped crop never became a
    #: `SolarDetection`, so it got no `artifact_score`, never reached the review
    #: queue, and could never be adjudicated - the signal was deleted from the
    #: active-learning loop that is supposed to fix the detector. It is also why
    #: every label in `adjudications.json` describes a gate SURVIVOR; see
    #: `is_ground_crop` for what that does to any statistic taken on them.
    rgb_gate_hint: Optional[str] = None
    #: Which rejector produced `artifact_score`. Without it a score is an
    #: unattributed float: `model_version` above names the DETECTOR stack, not
    #: the rejector, so a record backfilled by one rejector is indistinguishable
    #: from one scored by another. `tnv.suppression` compares scores to a
    #: threshold that is only valid for the model that produced them.
    artifact_rejector_version: Optional[str] = None
    #: Identity of the THERMAL->VISIBLE mapping that produced this record's RGB
    #: crop -- `crop_thumbnails.visible_mapping_version`.
    #:
    #: 🔴 SEPARATE FROM `crop_grid_version` ON PURPOSE. That one answers "is
    #: this `module_key` still valid?" and the RGB mapping moves no key: #808,
    #: #812 and #815 never touched `module_crops.py`. But they moved the warped
    #: RGB crop ~85 visible px, and that crop decides 13 of the rejector's 54
    #: features, whether `is_specular_reflection` DELETES the record, and what
    #: the operator saw when they adjudicated it. Without this field those are
    #: all invisible: `usable_scores` compares only the rejector version, so a
    #: score computed on a crop the pipeline no longer produces is admitted as
    #: current.
    #:
    #: ⚠️ It carries `skew:xmp` or `skew:none` because the two states occur
    #: WITHIN one run -- `capture_skew_offset_px` returns None on an unreadable
    #: XMP, measured at 4.5% of frames on block 087 -- so a run-level answer
    #: would claim a uniformity that does not exist.
    visible_mapping_version: Optional[str] = None

    #: How many PHYSICAL modules this record covers. ``None`` means "the record
    #: describes one module" — true of every per-frame head, since each detection
    #: comes from exactly one module crop. Only a whole-flight source that groups
    #: modules (the uniform-warm post-pass) sets it, and it must be a DISTINCT
    #: module count, never an observation count: ``tnv/production_loss.py``
    #: multiplies dollars by this number.
    affected_module_count: Optional[int] = None

    #: Which sub-string band the rule estimator measured — "one_third",
    #: "two_thirds" or "half_cut" — on `head_key="submodule"` candidates only.
    #:
    #: 🔴 The emitter's `pattern_hint` is deliberately the coarse `sub_string`
    #: for every band, because that is the token `_translate_pattern_hint`
    #: understands. This field is where the SPECIFIC band survives; without it
    #: the estimator's three outcomes are indistinguishable downstream, and an
    #: adjudicator cannot tell a half-cut variant from a full-length band.
    submodule_band: Optional[str] = None

    #: Upper end of the module-count BRACKET, set only when the fault is bigger
    #: than one frame can resolve. ``None`` means the frame contained the whole
    #: fault, so ``affected_module_count`` is a measurement and not a floor.
    #:
    #: Validated on block 072's two operator-marked dead LBDs: the truth (~990 and
    #: ~632 modules) sits between the floor (62, 67) and this (1,602, 1,079) on
    #: both. Quoting the floor alone understates an LBD 10-16x, and the loss model
    #: multiplies it.
    affected_module_count_max: Optional[int] = None

    #: Which crop grid produced ``module_id``. See
    #: ``module_crops.crop_grid_version``.
    #:
    #: 🔴 ``module_id`` is a POSITION IN A GRID (``r{row}m{index_in_row}``), not
    #: a property of a module, and it is the only re-run-survivable join key the
    #: platform has. Move the grid and the same string points at different
    #: glass. This field is what lets ``tnv.verdicts.apply_verdicts`` REFUSE a
    #: verdict recorded against a different grid instead of mis-joining it.
    crop_grid_version: Optional[str] = None

    #: 🔴 THE MODULE-LEVEL IDENTITY. ``module_id`` above is FRAME-LOCAL —
    #: ``sha256(frame bytes)[:12] + ":r{row}m{index}"`` — so **the same physical
    #: module gets a different ``module_id`` in every frame that sees it**. This
    #: carries ``frame_match``'s track id: one value per physical module across
    #: every frame that observed it.
    #:
    #: ⭐ MEASURED ON BLOCK 087 (2026-09-09): 452 confirmed verdicts resolve to
    #: **308 distinct tracks**, and the 150 findings delivered to Permian are
    #: **~102 physical modules** — four of them listed FOUR times, at scattered
    #: ranks, from four consecutive frames. A screening list is a set of modules
    #: a crew will visit; listing one four times sends them there four times.
    #:
    #: ⛔ ADDITIVE, AND ``module_id`` IS NOT TOUCHED. ``stamp_track_ids``
    #: OVERWRITES ``module_id``, and the 2026-07-29 owner decision
    #: (``docs/scoping/frame-to-frame-matching-arc-2026-07-29.md`` decision 5)
    #: holds that matching is REPORTED not APPLIED — collapsing the census count
    #: gains only 1.26x while the dominant inflation is detector false
    #: positives. That decision stands untouched: the census keeps counting
    #: observations, and consumers whose unit is a MODULE can now say so.
    #:
    #: ⚠️ NOT DURABLE ACROSS FLIGHTS, and nothing here pretends otherwise. The
    #: track id is still derived from a frame hash. A positional cross-flight
    #: join is REFUTED by measurement: track-to-track separation is p50 0.88 m
    #: with 76% having a neighbour within 1 m, so no radius absorbs metre-grade
    #: non-RTK error without being ambiguous almost everywhere.
    track_id: Optional[str] = None

    #: 🔴 HOW MANY HOT REGIONS THE HEAD FOUND ON THIS MODULE, before the one
    #: that became this record was chosen.
    #:
    #: `_classify_module` keeps `max(dets, key=confidence)` and drops the rest —
    #: a deliberate decision ("the module is the unit a technician actually
    #: replaces"), and one that also destroyed the only evidence that could ever
    #: revisit it. With at most one detection per module, "0 of 51,168 modules
    #: carry more than one" is a **forced** zero: a module with two genuinely
    #: separate faults reads identically to one with a single fault, because the
    #: second was never written down.
    #:
    #: ⛔ NOTHING BRANCHES ON THIS. Not the count, not severity, not price, not
    #: any gate. It is recorded so the question "how often does a module show
    #: two well-separated hot regions" stops being unanswerable — see
    #: ``docs/scoping/multiple-faults-per-module-2026-09-10.md``. Acting on it
    #: is a separate decision that must ship a per-module derate cap with it,
    #: because derates are summed and nothing caps them today.
    n_hot_components: Optional[int] = None
    #: Largest centre-to-centre distance between those regions, in METRES.
    #: ``None`` when there was only one.
    #:
    #: ⚠️ METRES, because the judgement "one fault or two" is made against the
    #: module's own size (1.0 x 2.0 m). Two components 0.02 m apart are one
    #: fault; two 0.9 m apart are the case worth investigating. A pixel count
    #: would need the GSD to interpret.
    hot_component_gap_m: Optional[float] = None

    detection_id: UUID = field(default_factory=uuid4)
    created_at_utc: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # ------------------------------------------------------------------ #
    # Validation                                                          #
    # ------------------------------------------------------------------ #

    def __post_init__(self) -> None:
        # Tenant / mission / site / model_version non-empty (working agreement #2 + #4).
        for name in ("tenant_id", "mission_id", "site_id", "model_version"):
            val = getattr(self, name)
            if val is None or not isinstance(val, str) or not val.strip():
                raise ValueError(
                    f"SolarDetection.{name} is mandatory and must be a "
                    f"non-empty string (got {val!r})"
                )

        # Confidence bounds — downstream code treats <0.5 as human-review.
        #
        # 🔴 ``None`` IS PERMITTED, and it is a STATEMENT, not a shrug: this
        # component has no confidence to report. A rule has no posterior, and a
        # fabricated 1.0 would be indistinguishable from a model that was
        # certain — which is the whole reason the field is nullable rather than
        # defaulted. The parameter stays REQUIRED (no default) so a caller has
        # to say None out loud.
        #
        # ⚠️ Absent is "never scored", never "certainly real". Anything ordering
        # on this field must sort None LAST, matching `artifact_score` and
        # `tnv/screening.py`. `frame_match.MatchGroup.primary` does.
        if self.confidence is not None:
            if not isinstance(self.confidence, (int, float)):
                raise ValueError(
                    "SolarDetection.confidence must be a number or None, "
                    f"got {type(self.confidence).__name__}"
                )
            conf = float(self.confidence)
            if not (0.0 <= conf <= 1.0):
                raise ValueError(
                    f"SolarDetection.confidence must be in [0, 1], got {conf!r}"
                )

        # pattern_hint must be in the closed set.
        if self.pattern_hint not in _VALID_PATTERN_HINTS:
            raise ValueError(
                f"SolarDetection.pattern_hint must be one of "
                f"{sorted(_VALID_PATTERN_HINTS)}, got {self.pattern_hint!r}"
            )

        # head_key must be in the closed set.
        if self.head_key not in _VALID_HEAD_KEYS:
            raise ValueError(
                f"SolarDetection.head_key must be one of "
                f"{sorted(_VALID_HEAD_KEYS)}, got {self.head_key!r}"
            )

        # delta_t_c must be a real, finite float (signed).
        if not isinstance(self.delta_t_c, (int, float)):
            raise ValueError(
                "SolarDetection.delta_t_c must be a number, "
                f"got {type(self.delta_t_c).__name__}"
            )
        if not math.isfinite(float(self.delta_t_c)):
            raise ValueError(
                "SolarDetection.delta_t_c must be finite (no NaN/Inf), "
                f"got {self.delta_t_c!r}"
            )

        # Geometry must be a shapely Polygon or Point.
        if not isinstance(self.geometry, (Polygon, Point)):
            raise ValueError(
                "SolarDetection.geometry must be a shapely Polygon or Point, "
                f"got {type(self.geometry).__name__}"
            )

        self._validate_frame_space()

        # Pre-compute centroid lat/lon for downstream consumers (RawAnomaly,
        # PostGIS point columns, review-UI markers).
        centroid = self.geometry.centroid
        # field(init=False) requires direct attribute set rather than going
        # through __init__.
        object.__setattr__(self, "centroid_lat", float(centroid.y))
        object.__setattr__(self, "centroid_lon", float(centroid.x))

    def _validate_frame_space(self) -> None:
        """Normalise and check ``frame_id`` / ``pixel_polygon`` / ``frame_hw``.

        Raises rather than warns: the failure being guarded against is a
        coordinate-space mix-up, which produces geometrically impossible
        associations downstream rather than an obvious crash. Nothing existing
        can trip it — these fields are new and default to ``None``, so only a
        *new* call site can fail here.

        What this can and cannot detect, stated honestly:

        - **WGS84 degrees stored as pixels: caught**, by the degenerate-extent
          check. A module spans ~1e-5° but tens of pixels, so a ring narrower
          than a pixel in both axes is not a pixel ring. A *bounds* check would
          not reliably catch this — longitude −102.3 sits comfortably inside a
          640-px-wide frame's tolerance.
        - **Crop-relative pixels stored as frame pixels: NOT caught, and not
          catchable here.** A 256×256 crop ring is a perfectly plausible ring
          inside a 640×512 frame. That mix-up is prevented by *where* the field
          is assigned — only two call sites, both operating in frame space and
          both commented as such — and by heads on the crop path leaving it
          ``None``. Validation cannot substitute for that.
        - **Bounds are checked only loosely**, because overhang is legitimate:
          ``crop_box_px`` uses ``cv2.boxPoints`` on a rotated rect, so a module
          at the frame edge genuinely has corners outside the frame. Rejecting
          those would drop real edge modules — the opposite of the goal.
        """
        if self.frame_hw is not None:
            hw = tuple(self.frame_hw)
            if len(hw) != 2:
                raise ValueError(
                    "SolarDetection.frame_hw must be (height, width), got "
                    f"{self.frame_hw!r}"
                )
            h, w = hw
            if not all(isinstance(v, int) and v > 0 for v in (h, w)):
                raise ValueError(
                    "SolarDetection.frame_hw must be two positive ints "
                    f"(height, width), got {self.frame_hw!r}"
                )
            object.__setattr__(self, "frame_hw", (int(h), int(w)))

        if self.frame_timestamp_utc is not None:
            ts = self.frame_timestamp_utc
            if not isinstance(ts, datetime):
                raise ValueError(
                    "SolarDetection.frame_timestamp_utc must be a datetime, got "
                    f"{type(ts).__name__}"
                )
            # Naive datetimes are accepted but normalised to UTC rather than
            # rejected: the extractor derives this from EXIF, which carries no
            # zone. What matters for adjacency is that all frames in a flight
            # are on the SAME clock, and mixing naive with aware would make
            # subtraction raise mid-run. Assuming UTC is a no-op for
            # differences within one flight.
            if ts.tzinfo is None:
                object.__setattr__(
                    self, "frame_timestamp_utc", ts.replace(tzinfo=timezone.utc)
                )

        if self.pixel_polygon is None:
            return

        try:
            ring = [(float(x), float(y)) for x, y in self.pixel_polygon]
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "SolarDetection.pixel_polygon must be a sequence of (x, y) "
                f"number pairs in frame pixels, got {self.pixel_polygon!r}"
            ) from exc

        if len(ring) < 3:
            raise ValueError(
                "SolarDetection.pixel_polygon needs at least 3 points to be a "
                f"polygon, got {len(ring)}"
            )
        for x, y in ring:
            if not (math.isfinite(x) and math.isfinite(y)):
                raise ValueError(
                    "SolarDetection.pixel_polygon contains a non-finite "
                    f"coordinate: {(x, y)!r}"
                )

        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        extent_x = max(xs) - min(xs)
        extent_y = max(ys) - min(ys)
        if extent_x < 1.0 and extent_y < 1.0:
            raise ValueError(
                "SolarDetection.pixel_polygon spans less than one pixel in "
                f"both axes ({extent_x:.3g} x {extent_y:.3g}) — these are not "
                "pixel coordinates. WGS84 degrees look exactly like this (a "
                "module is ~1e-5 degrees across). Pass the frame-pixel ring, "
                "or None."
            )

        if self.frame_hw is not None:
            h, w = self.frame_hw
            # Loose on purpose. A rotated module box at the frame edge really
            # does have corners outside the frame, so only gross nonsense is
            # rejected — one full frame dimension of overhang is far more than
            # any real module box and still bounds the value usefully.
            for x, y in ring:
                if not (-w <= x <= 2 * w) or not (-h <= y <= 2 * h):
                    raise ValueError(
                        f"SolarDetection.pixel_polygon point {(x, y)!r} is far "
                        f"outside frame_hw={self.frame_hw} — beyond any "
                        "legitimate edge overhang, so this is not a "
                        "whole-frame pixel coordinate."
                    )

        object.__setattr__(self, "pixel_polygon", ring)

    @property
    def pixel_bbox(self) -> Optional[tuple[float, float, float, float]]:
        """``(min_x, min_y, max_x, max_y)`` in frame pixels, or ``None``.

        A property rather than a stored field so it cannot drift out of sync
        with ``pixel_polygon``.
        """
        if not self.pixel_polygon:
            return None
        xs = [p[0] for p in self.pixel_polygon]
        ys = [p[1] for p in self.pixel_polygon]
        return (min(xs), min(ys), max(xs), max(ys))

    @property
    def pixel_centroid(self) -> Optional[tuple[float, float]]:
        """``(x, y)`` centre of ``pixel_bbox`` in frame pixels, or ``None``.

        Bbox centre, not polygon centroid: the unit being associated is a
        *module*, and a module box's centre is stable under the contour jitter
        that a true centroid would track.
        """
        box = self.pixel_bbox
        if box is None:
            return None
        min_x, min_y, max_x, max_y = box
        return ((min_x + max_x) / 2.0, (min_y + max_y) / 2.0)

    @property
    def has_pixel_geometry(self) -> bool:
        """True when frame-space geometry is present and usable.

        Separate from :attr:`is_frame_matchable` because they answer different
        questions and have different requirements — see that property.
        """
        return bool(self.pixel_polygon) and self.frame_hw is not None

    @property
    def is_frame_matchable(self) -> bool:
        """True when this record carries everything the MATCHER requires.

        One predicate, so no consumer invents its own partial check and quietly
        matches a record that is missing the frame it came from.

        Requires ``frame_id`` (which frame — identity) and
        ``frame_timestamp_utc`` (adjacency: only frames close in time have the
        small *relative* pose error that makes matching work at all).

        Deliberately does **not** require pixel geometry, though PR-1 of this arc
        originally did. The matcher associates WGS84 centroids under a
        relative-error tolerance scoped to near-neighbour frames; it never needs
        to reproject into pixel space, so gating on ``pixel_polygon`` would
        reject records the matcher can in fact handle. Pixel geometry is a
        separate capability — see :attr:`has_pixel_geometry`.
        """
        return bool(self.frame_id) and self.frame_timestamp_utc is not None

    # ------------------------------------------------------------------ #
    # Projection to the legacy RawAnomaly shape                           #
    # ------------------------------------------------------------------ #

    def to_raw_anomaly(self) -> RawAnomaly:
        """
        Project this detection to the locked ``tnv.classify.RawAnomaly`` shape
        that ``tnv/analyze.py`` reads from
        ``<site_dir>/analysis/raw_anomalies.json``.

        Field mapping:

          - ``id``                <- ``str(detection_id)``
          - ``lat`` / ``lon``     <- ``centroid_lat`` / ``centroid_lon``
          - ``delta_t_c``         <- ``delta_t_c``  (signed °C)
          - ``module_id``         <- 1:1
          - ``inverter_id``       <- 1:1
          - ``string_id``         <- 1:1
          - ``pattern_hints``     <- ``[translated]`` when
                                    ``_translate_pattern_hint`` returns a
                                    non-``None`` string, else ``[]`` (so
                                    ``tnv/classify.py`` falls through to its
                                    ΔT-only fallback). See
                                    ``_PATTERN_HINT_TO_TNV`` /
                                    ``_translate_pattern_hint`` above for the
                                    vocabulary mapping — the cv-ml ``pattern_hint``
                                    set and the IEC ``PATTERN_TO_CLASS`` keys
                                    are independent vocabularies and this is
                                    the single point of synchronisation.
          - ``rgb_thumbnail``     <- 1:1
          - ``thermal_thumbnail`` <- 1:1
          - ``affected_module_count`` <- 1:1 (``None`` = one module; the loss
                                    model multiplies by it)
          - ``crop_grid_version`` <- 1:1. REQUIRED whenever ``module_id`` is
                                    set: the id is a position in a grid, and
                                    the pair is what lets ``tnv.verdicts``
                                    refuse a stale join rather than make a
                                    wrong one.

        Note that several rich fields of ``SolarDetection`` are intentionally
        **not** carried over — ``peak_temp_c``, ``baseline_temp_c``,
        ``confidence``, ``model_version``, ``head_key``,
        ``extraction_provenance``, ``geometry`` itself, ``created_at_utc``,
        ``tenant_id``/``mission_id``/``site_id`` — those persist on the
        ``SolarDetection`` side for audit. The legacy pipeline does not
        consume them and we will not bloat its schema.
        """
        translated = _translate_pattern_hint(self.pattern_hint, self.head_key)
        return RawAnomaly(
            id=str(self.detection_id),
            lat=self.centroid_lat,
            lon=self.centroid_lon,
            delta_t_c=float(self.delta_t_c),
            module_id=self.module_id,
            # 🔴 WITHOUT THIS THE GRID GUARD CAN NEVER RUN. `module_id` is a
            # POSITION IN A GRID and means nothing without the grid that
            # produced it; `RawAnomaly.crop_grid_version` exists solely so
            # `tnv.verdicts` can refuse a verdict recorded against a different
            # grid instead of mis-joining it onto different glass.
            #
            # It was omitted here until 2026-09-01, so `solar_detections.json`
            # carried the stamp and `raw_anomalies.json` / `anomalies.json`
            # carried `None` -- and `grid_join_decision` fell to UNGATED, which
            # is not the guard passing, it is the guard being unable to run.
            # Measured on block 087: 622 of 1277 operator verdicts were carried
            # across a grid that had moved 13.5% (module dims -13%, GSD x0.894)
            # with the check disabled, and the summary reported
            # `orphaned: false` -- it looked like the join had worked.
            #
            # ⚠️ `tnv/verdicts.py` blamed this on detections predating the
            # 2026-08-28 stamp and predicted "re-running detect will stamp
            # them". Detect DID re-run, on 2026-08-31, and they were still
            # None -- because the loss was here, one layer above the code that
            # writes the file. A wrong diagnosis of a real symptom kept it
            # alive for four days.
            crop_grid_version=self.crop_grid_version,
            inverter_id=self.inverter_id,
            string_id=self.string_id,
            pattern_hints=[translated] if translated is not None else [],
            rgb_thumbnail=self.rgb_thumbnail,
            thermal_thumbnail=self.thermal_thumbnail,
            affected_module_count=self.affected_module_count,
            affected_module_count_max=self.affected_module_count_max,
            # So the deliverable can be filtered to proven components downstream.
            model_version=self.model_version,
        )

    # ------------------------------------------------------------------ #
    # Serialization                                                       #
    # ------------------------------------------------------------------ #

    def to_dict(self) -> dict[str, Any]:
        """Render as a JSON-serializable dict.

        - ``detection_id`` -> str
        - ``created_at_utc`` -> ISO 8601
        - ``geometry`` -> GeoJSON mapping
        - ``extraction_provenance`` -> deep-copied to prevent caller mutation
        """
        return {
            "detection_id": str(self.detection_id),
            "tenant_id": self.tenant_id,
            "mission_id": self.mission_id,
            "site_id": self.site_id,
            "source_type": self.source_type,
            "geometry": mapping(self.geometry),
            "crs": self.crs,
            "centroid_lat": float(self.centroid_lat),
            "centroid_lon": float(self.centroid_lon),
            "delta_t_c": float(self.delta_t_c),
            "peak_temp_c": (
                float(self.peak_temp_c) if self.peak_temp_c is not None else None
            ),
            "baseline_temp_c": (
                float(self.baseline_temp_c)
                if self.baseline_temp_c is not None
                else None
            ),
            "confidence": (
                float(self.confidence) if self.confidence is not None else None
            ),
            "pattern_hint": self.pattern_hint,
            "crop_fabricated_fraction": (
                float(self.crop_fabricated_fraction)
                if self.crop_fabricated_fraction is not None
                else None
            ),
            "module_id": self.module_id,
            # ⛔ `to_dict` is an EXPLICIT field list, not `asdict`. A field
            # added to the dataclass and not added here exists in memory and
            # never reaches solar_detections.json — present, plausible, and
            # invisible to every consumer.
            "track_id": self.track_id,
            "n_hot_components": self.n_hot_components,
            "hot_component_gap_m": self.hot_component_gap_m,
            "crop_grid_version": self.crop_grid_version,
            "inverter_id": self.inverter_id,
            "string_id": self.string_id,
            "rgb_thumbnail": self.rgb_thumbnail,
            "thermal_thumbnail": self.thermal_thumbnail,
            "frame_id": self.frame_id,
            "frame_timestamp_utc": (
                self.frame_timestamp_utc.isoformat()
                if self.frame_timestamp_utc is not None
                else None
            ),
            # Lists, not tuples: json.dump renders tuples as arrays anyway, but
            # a round-tripped record must compare equal to the original, and
            # json.load yields lists.
            "defect_bbox_crop_px": (
                [int(v) for v in self.defect_bbox_crop_px]
                if self.defect_bbox_crop_px is not None
                else None
            ),
            "source_frame_name": self.source_frame_name,
            "artifact_score": self.artifact_score,
            "same_frame_excess_k": self.same_frame_excess_k,
            "artifact_rejector_version": self.artifact_rejector_version,
            "visible_mapping_version": self.visible_mapping_version,
            "submodule_band": self.submodule_band,
            # 🔴 Omitting this destroyed the annotation at the process boundary.
            # `tnv.detect` writes `solar_detections.json` from this dict, so a
            # field missing here never reaches the review queue, the training
            # corpus, `tnv/screening.py` or the operator GUI — and the stated
            # purpose of the flag (become a FEATURE of the rejector) is
            # unreachable, because the training set never records which crops
            # were flagged. It was the only field of the dataclass missing, and
            # nothing validated the set, so it failed silently.
            "rgb_gate_hint": self.rgb_gate_hint,
            "pixel_polygon": (
                [[float(x), float(y)] for x, y in self.pixel_polygon]
                if self.pixel_polygon is not None
                else None
            ),
            "frame_hw": (
                [int(self.frame_hw[0]), int(self.frame_hw[1])]
                if self.frame_hw is not None
                else None
            ),
            "affected_module_count": (
                int(self.affected_module_count)
                if self.affected_module_count is not None
                else None
            ),
            "affected_module_count_max": (
                int(self.affected_module_count_max)
                if self.affected_module_count_max is not None
                else None
            ),
            "model_version": self.model_version,
            "head_key": self.head_key,
            "extraction_provenance": copy.deepcopy(self.extraction_provenance),
            "created_at_utc": self.created_at_utc.isoformat(),
        }


__all__ = ["SolarDetection", "PatternHint", "HeadKey"]
