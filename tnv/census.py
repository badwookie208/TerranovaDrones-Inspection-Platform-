"""Census counts for the screening report — a BRACKETED census, by design.

⛔ **WHY THIS EXISTS, AND WHY IT IS A SEPARATE MODULE.** Until 2026-09-16 the
screening deliverable printed NO count of any kind (`tnv/screening.py::
assert_no_money_or_count`), because the detector's count is dedup-tolerance
dependent and its recall is unmeasured. On 2026-09-16 the owner decided,
against the recommendation recorded in
`docs/scoping/zeitview-shaped-report-2026-09-16.md`, that the report prints
Zeitview-style census counts INCLUDING unconfirmed detector output. That
decision is implemented here and only here: every count that reaches a
customer document is produced by :func:`compute_census`, and every
:class:`Census` carries the sentences that must print beside its numbers.
A template cannot obtain a count without also obtaining its qualifiers.

The per-row money fields remain forbidden (`FORBIDDEN_FIELDS`); this module
counts modules, never dollars or kilowatts.

What is counted, and why it is a range (measurement review 2026-09-16)
----------------------------------------------------------------------
`module_id` is FRAME-LOCAL (`<framehash>:r1m4`), so one physical module seen
in several overlapping frames is several records. Every estimator of
"distinct modules" counts something else, measured on block 087 sortie 1:

    raw records            4,890   module-FRAME observations
    frame tracks 0.5 m     3,337   over-counts: 73% singletons, GPS scatter
                                   (1–3 m) exceeds the 0.5 m link distance
    clusters @ 2.0 m       1,230   under-counts: single linkage percolates
                                   along a 1.13 m module pitch (the largest
                                   cluster spans 119 m)

They disagree 2.7x on the same population, so a single "module count" would
be a choice dressed as a measurement. The report therefore prints, per
class: the OBSERVATION count (exact), the DISTINCT-LOCATION RANGE (2.0 m
clusters to 0.5 m tracks, tolerance named), the ESTIMATED-REAL RANGE (that
range times the holdout precision interval) and the INSPECTOR-CONFIRMED floor.

Two instruments, two keys — and they are NOT mixed in one column
----------------------------------------------------------------
The observation and location columns are keyed by the MODEL's class
(`model_class_slug`, else `class_slug`, which the pipeline leaves untouched
on unreviewed records): inspectors saw ~14% of records and re-classed ~24%
of those, so a census on the inspector-final `class_slug` would classify 14%
of the array with a human and 86% with a model.

The INSPECTOR-CONFIRMED column is keyed by the INSPECTOR's class
(`verdict_class`), because that is what the findings list in the same
document is built from, and a counts page that disagrees with its own list
is worse than either alone. "Confirmed as a defect" is decided by ONE rule,
`tnv.holdout.training_label`: a `confirmed` verdict whose class is the
artifact class (`reflection_artifact`, severity Reject) is an artifact
whatever the verdict field says — measured 2026-09-16, 17 such verdicts on
block 087 would otherwise have printed as confirmed defects. A class that
exists only as an inspector re-label (`bypass_diode`: the model has never
emitted it) prints as found-by-review-only, never as a detector count.

The estimate: confirmed + rate × (locations − confirmed). The holdout's
precision is a rate over the UNREVIEWED remainder — its population excludes
the rows an inspector re-classed, which are almost all confirmed — so it is
applied to the unreviewed locations only and the confirmed ones are counted
whole. (Measured 2026-09-16: applying it to every location gave 35–86 for a
class with 216 confirmed locations.)

Precision: HOLDOUT ONLY. The pooled adjudication file is the union of five
differently drawn queues (top-500 by |ΔT|, the rejector's own picks, ground
samples…) and its pooled rate describes no population. The only unselected
sample of the current detector is the fully-adjudicated PREFIX of the
holdout draw order — `tnv.holdout.adjudicated_prefix`, called here rather
than re-implemented, so an ambiguous member extends the prefix exactly as it
does for the trainer. A class rate is stated only at n ≥ 50; below that the
overall rate is carried and said to be so. No holdout draw on disk → no
precision, no estimated-real column.

The monitor class (`warm_cell_monitor`, ΔT 4–10 K by construction) is
listed on its own line and excluded from every total: it is two constants,
carries no derate, and has no precision measurement at any n.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

from tnv.screening_tiers import ClassCard, load_class_cards

#: The de-duplication tolerances that bound the distinct-location range.
LOCATION_TOL_LOW_M: float = 2.0     # clusters: the shipped tolerance, percolates
LOCATION_TOL_HIGH_M: float = 0.5    # frame tracks: the linker's own distance
#: Minimum reviewed n before a per-class / overall precision is stated.
CLASS_PRECISION_MIN_N: int = 50
OVERALL_PRECISION_MIN_N: int = 100
_MONITOR_FALLBACK = "warm_cell_monitor"
_HOLDOUT_TRIGGER = "evaluation_holdout_draw_order"

KIND_DETECTOR = "detector"
KIND_CONFIRMED_ONLY = "confirmed_only"


@dataclass(frozen=True)
class ClassRow:
    slug: str                       # the MODEL's class for observations/locations
    observations: int
    locations_low: int              # clusters @ LOCATION_TOL_LOW_M
    #: tracks @ LOCATION_TOL_HIGH_M touching a record of this class, or None
    #: when the site has no frame tracks at all (then it is NOT the raw count).
    locations_high: Optional[int]
    #: distinct tracks confirmed AS THIS CLASS by an inspector (verdict_class).
    confirmed: int
    est_low: Optional[int] = None
    est_high: Optional[int] = None
    est_basis: str = ""             # "class rate" | "overall rate" | ""
    is_monitor: bool = False


@dataclass(frozen=True)
class PrecisionRow:
    slug: str                       # "" for the overall row
    confirmed: int                  # confirmed AS A DEFECT (training_label == 0)
    rejected: int                   # rejected, or confirmed as an artifact
    unsure: int
    p: Optional[float]
    lo: Optional[float]
    hi: Optional[float]
    statable: bool

    @property
    def n(self) -> int:
        return self.confirmed + self.rejected


@dataclass(frozen=True)
class ReviewOnlyRow:
    """A class present only as an inspector re-label — never a detector count."""
    slug: str
    confirmed: int


@dataclass(frozen=True)
class Census:
    rows: list[ClassRow]                 # reportable classes
    monitor: Optional[ClassRow]          # the below-threshold line, or None
    review_only: list[ReviewOnlyRow]
    precision: list[PrecisionRow]        # per class
    overall: Optional[PrecisionRow]
    method: str
    qualifiers: list[str]
    version_stamp: str
    kind: str = KIND_DETECTOR
    band: dict = field(default_factory=dict)
    inputs: dict = field(default_factory=dict)
    #: Distinct tracks touching ANY reportable-class record (no double count
    #: of a track straddling two classes); None when no tracks exist.
    total_locations_high: Optional[int] = None
    #: Distinct tracks confirmed as ANY reportable class.
    total_confirmed: Optional[int] = None

    # ---- totals over REPORTABLE rows only (the monitor line is never summed)
    @property
    def observations(self) -> int:
        return sum(r.observations for r in self.rows)

    @property
    def locations_low(self) -> int:
        return sum(r.locations_low for r in self.rows)

    @property
    def locations_high(self) -> Optional[int]:
        if self.total_locations_high is not None:
            return self.total_locations_high
        if any(r.locations_high is None for r in self.rows):
            return None
        return sum(r.locations_high for r in self.rows)  # type: ignore[misc]

    @property
    def confirmed(self) -> int:
        if self.total_confirmed is not None:
            return self.total_confirmed
        return sum(r.confirmed for r in self.rows)

    @property
    def est_low(self) -> Optional[int]:
        if not self.rows or any(r.est_low is None for r in self.rows):
            return None
        return sum(r.est_low for r in self.rows)  # type: ignore[misc]

    @property
    def est_high(self) -> Optional[int]:
        if not self.rows or any(r.est_high is None for r in self.rows):
            return None
        return sum(r.est_high for r in self.rows)  # type: ignore[misc]

    def by_slug(self) -> dict[str, ClassRow]:
        return {r.slug: r for r in self.rows}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _monitor_slug() -> str:
    try:
        from tnv.classify import MONITOR_CLASS_SLUG
        return str(MONITOR_CLASS_SLUG)
    except Exception:  # pragma: no cover - classifier unavailable
        return _MONITOR_FALLBACK


def _reject_classes() -> set[str]:
    """Classes whose severity is Reject in the thresholds — never a defect,
    never counted, whoever assigned them."""
    import tomllib
    p = Path(__file__).resolve().parents[1] / "config" / "iec_thresholds.toml"
    try:
        live = tomllib.loads(p.read_text(encoding="utf-8")).get("anomaly_classes") or {}
    except (OSError, ValueError):
        return set()
    return {s for s, e in live.items()
            if str(e.get("severity") or "").strip().lower() == "reject"}


def model_class(rec: dict) -> str:
    """The detector's own class. `model_class_slug` is set only when an
    inspector re-labelled the record; otherwise `class_slug` IS the model's."""
    return str(rec.get("model_class_slug") or rec.get("class_slug") or "")


def confirmed_as(verdict: Optional[dict]) -> Optional[str]:
    """The class an inspector CONFIRMED A DEFECT AS, or None.

    ONE rule, `tnv.holdout.training_label`: a `confirmed` verdict whose class
    is the artifact class is an artifact, not a confirmation."""
    if not verdict:
        return None
    from tnv.holdout import training_label
    if training_label(verdict) != 0:
        return None
    return str(verdict.get("verdict_class") or "") or None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float, float]:
    """(p, lower, upper) Wilson score interval; (nan, 0, 1) when n == 0."""
    if n <= 0:
        return float("nan"), 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def count_clusters(points: Sequence[tuple[float, float]], tol_m: float) -> int:
    """Single-linkage clusters within `tol_m` (metres), grid-accelerated
    union-find over local-metre coordinates. Reproduces the pipeline's
    `count_stability` figures exactly (2,620 / 1,327 / 663 on block 087)."""
    n = len(points)
    if n == 0:
        return 0
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (x, y) in enumerate(points):
        grid[(int(x // tol_m), int(y // tol_m))].append(i)
    t2 = tol_m * tol_m
    for (gx, gy), idxs in grid.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    for i in idxs:
                        if i < j or (dx, dy) != (0, 0):
                            px, py = points[i]
                            qx, qy = points[j]
                            if (px - qx) ** 2 + (py - qy) ** 2 <= t2:
                                ra, rb = find(i), find(j)
                                if ra != rb:
                                    parent[ra] = rb
    return len({find(i) for i in range(n)})


def _local_xy(recs: Sequence[dict]) -> list[tuple[float, float]]:
    lats = [float(r["lat"]) for r in recs if r.get("lat") is not None]
    if not lats:
        return []
    lat0 = sum(lats) / len(lats)
    m_lat = 111_320.0
    m_lon = 111_320.0 * math.cos(math.radians(lat0))
    return [(float(r["lon"]) * m_lon, float(r["lat"]) * m_lat)
            for r in recs if r.get("lat") is not None and r.get("lon") is not None]


# ---------------------------------------------------------------------------
# the census
# ---------------------------------------------------------------------------

def compute_census(site_dir: "str | Path", *,
                   cards: Optional[dict[str, ClassCard]] = None) -> Census:
    """Count what the detector flagged on this site, bracketed and qualified."""
    site_dir = Path(site_dir)
    analysis = site_dir / "analysis"
    anomalies: list[dict] = _load(analysis / "anomalies.json")
    detections = {r["detection_id"]: r for r in _load(analysis / "solar_detections.json")}
    try:
        adjudications = {k: v for k, v in _load(
            site_dir / "review_queue" / "adjudications.json").get("adjudications", {}).items()
            if isinstance(v, dict)}
    except (OSError, ValueError):
        adjudications = {}
    try:
        summary = _load(analysis / "summary.json")
    except (OSError, ValueError):
        summary = {}
    try:
        detect_summary = _load(analysis / "detect_summary.json")
    except (OSError, ValueError):
        detect_summary = {}
    cards = cards or load_class_cards()
    monitor = _monitor_slug()
    reject_classes = _reject_classes()

    # 🔴 Every solar_detections.json on disk predates `track_id`; without the
    # backfill the "tracks" bound silently degrades to one-per-RECORD. And if
    # the site has NO tracks at all, the bound is NOT the raw record count —
    # it is absent, and the document says so.
    from tnv.screening import backfill_track_ids
    backfill_track_ids(detections, site_dir)
    tracks_available = any(d.get("track_id") for d in detections.values())

    # The verdict join, by module_id, with ambiguous modules DROPPED — the
    # holdout module's rule, so the two cannot disagree about a verdict.
    from tnv.holdout import verdict_index
    by_id, by_mod = verdict_index(adjudications)

    # ---- bucket records by MODEL class -------------------------------------
    recs_by_class: dict[str, list[dict]] = defaultdict(list)
    n_reject_sev = 0
    for a in anomalies:
        if str(a.get("severity") or "").lower() == "reject":
            n_reject_sev += 1
            continue
        mc = model_class(a)
        if mc in reject_classes:
            n_reject_sev += 1
            continue
        recs_by_class[mc].append(a)

    def _track_of(a: dict) -> Optional[str]:
        det = detections.get(a.get("id"), {})
        t = det.get("track_id")
        return str(t) if t else None

    # One location = one track. The per-class upper bound counts every track
    # TOUCHING a record of the class (an upper bound by construction: a 2 m
    # cluster of the class's records always holds at least one such track);
    # the total counts each track once. A confirmation attaches to a track
    # under the INSPECTOR's class.
    tracks_touching: dict[str, set] = defaultdict(set)        # model class -> tracks
    confirmed_tracks: dict[str, set] = defaultdict(set)       # verdict class -> tracks
    n_confirmed_artifact = 0
    for slug, recs in recs_by_class.items():
        for i, a in enumerate(recs):
            key = _track_of(a) or f"rec:{a.get('id')}"
            tracks_touching[slug].add(key)
            v = by_mod.get(str(a.get("module_id") or ""))
            if v is not None and v.get("verdict") == "confirmed":
                cls = confirmed_as(v)
                if cls is None:
                    n_confirmed_artifact += 1
                elif cls not in reject_classes:
                    confirmed_tracks[cls].add(key)

    def _row(slug: str, recs: list[dict], is_monitor: bool) -> ClassRow:
        low = count_clusters(_local_xy(recs), LOCATION_TOL_LOW_M)
        high = len(tracks_touching[slug]) if tracks_available else None
        if high is not None and high < low:
            raise ValueError(
                f"{slug}: {high} tracks below {low} clusters — the location "
                "range would be inverted; the track and cluster inputs disagree")
        return ClassRow(slug=slug, observations=len(recs), locations_low=low,
                        locations_high=high, confirmed=len(confirmed_tracks.get(slug, ())),
                        is_monitor=is_monitor)

    rows: list[ClassRow] = []
    monitor_row: Optional[ClassRow] = None
    for slug, recs in recs_by_class.items():
        if slug == monitor:
            monitor_row = _row(slug, recs, True)
        else:
            rows.append(_row(slug, recs, False))
    reportable_slugs = {r.slug for r in rows}

    # ---- classes that exist only as inspector re-labels ---------------------
    review_only = [ReviewOnlyRow(slug, len(keys))
                   for slug, keys in sorted(confirmed_tracks.items())
                   if slug not in recs_by_class and slug != monitor]

    # ---- totals that must not double count a straddling track --------------
    total_high = (len(set().union(*(tracks_touching[s] for s in reportable_slugs)))
                  if tracks_available and reportable_slugs else (0 if tracks_available else None))
    total_conf = len(set().union(*(confirmed_tracks.get(s, set()) for s in reportable_slugs))) \
        if reportable_slugs else 0

    # ---- precision from the holdout prefix ---------------------------------
    precision, overall, holdout_n = _holdout_precision(
        site_dir, anomalies, adjudications, by_id, by_mod)

    # ---- estimated-real ranges ----------------------------------------------
    prec_by = {p.slug: p for p in precision}
    est_rows: list[ClassRow] = []
    for r in rows:
        p = prec_by.get(r.slug)
        basis, use = "", None
        if p is not None and p.statable:
            basis, use = "class rate", p
        elif overall is not None and overall.statable:
            basis, use = "overall rate", overall
        if use is not None and r.locations_high is not None:
            # ⛔ THE RATE APPLIES ONLY TO WHAT IS NOT ALREADY CONFIRMED.
            #
            # The holdout population EXCLUDES rows an inspector re-classed
            # (`class_source == "inspector"`: 320 on block 087, 314 confirmed
            # and 0 rejected — model detections whose class a human changed,
            # not rows a human created), so its precision is a rate over the
            # UNREVIEWED remainder, not over every flagged location. Multiplying
            # every location by it double-counted the exclusion in the wrong
            # direction: measured 2026-09-16, the 12.3 % rate gave 35–86
            # estimated real for multi-cell against 216 locations an analyst
            # had confirmed, and a "confirmed floor" override had to do the
            # arithmetic's job. The 2026-08-19 sample's 29.6 % and the
            # holdout's 12.3 % were never in conflict: restricted to the same
            # population the older sample reads 12.2 %.
            #
            # So: estimated real = confirmed + rate × (locations − confirmed),
            # at each end of the range. The confirmed count is inside the
            # estimate by construction, never a floor bolted on afterwards.
            unconf_lo = max(0, r.locations_low - r.confirmed)
            unconf_hi = max(0, r.locations_high - r.confirmed)
            lo_est = r.confirmed + int(round(unconf_lo * use.lo))
            hi_est = r.confirmed + int(round(unconf_hi * use.hi))
            r = ClassRow(**{**r.__dict__, "est_low": lo_est, "est_high": hi_est,
                            "est_basis": basis})
        est_rows.append(r)
    rows = est_rows

    def _order(r: ClassRow):
        c = cards.get(r.slug)
        return (c.tier.index if c else 2, -r.observations, r.slug)
    rows.sort(key=_order)

    # ---- the sentences ------------------------------------------------------
    band = dict(summary.get("count_stability") or {})
    fm = dict(detect_summary.get("frame_matching") or {})
    stamp = _version_stamp(detect_summary, anomalies)
    reviewed_any = sum(1 for a in anomalies if by_mod.get(str(a.get("module_id") or "")))
    reclassed = sum(1 for a in anomalies
                    if a.get("model_class_slug") and a.get("class_slug")
                    and a["model_class_slug"] != a["class_slug"])
    lo_loc = sum(r.locations_low for r in rows)

    if tracks_available:
        method = (
            "Counts are of detector-flagged LOCATIONS, by the class the detector "
            "assigned. \"Flagged observations\" is the exact number of module "
            "images the detector flagged. \"Distinct locations\" is a range "
            "because this flight carried no RTK fix: positions are 1–3 m "
            "GPS-grade, and the number of distinct locations depends on the "
            f"de-duplication distance ({lo_loc:,} at {LOCATION_TOL_LOW_M:g} m, "
            f"{total_high:,} at {LOCATION_TOL_HIGH_M:g} m). \"Inspector-"
            "confirmed\" counts locations an analyst personally reviewed and "
            "confirmed as that class; it is a floor, not a total.")
    else:
        method = (
            "Counts are of detector-flagged LOCATIONS, by the class the detector "
            "assigned. \"Flagged observations\" is the exact number of module "
            "images the detector flagged. \"Distinct locations\" is given at the "
            f"{LOCATION_TOL_LOW_M:g} m de-duplication distance only: this "
            "analysis carries no frame tracks, so the finer bound and the "
            "estimated-real range cannot be stated. \"Inspector-confirmed\" "
            "counts locations an analyst personally reviewed and confirmed as "
            "that class; it is a floor, not a total.")

    qualifiers: list[str] = []
    if overall is not None and overall.statable:
        qualifiers.append(
            "These counts are of detector-flagged locations, not confirmed "
            f"defects. On a {holdout_n}-item random sample of this survey's "
            f"flagged locations, {100 * overall.p:.1f} % were confirmed real on "
            f"review (95 % confidence interval {100 * overall.lo:.1f}–"
            f"{100 * overall.hi:.1f} %). \"Estimated real\" counts every "
            "inspector-confirmed location as real and applies that interval "
            "to the locations no analyst has reviewed; it is an estimate with "
            "a wide interval, not a count, and the confirmed count is inside "
            "it, never additional to it.")
    elif overall is not None:
        qualifiers.append(
            "These counts are of detector-flagged locations, not confirmed "
            f"defects. Only {overall.n} flagged locations from a random sample "
            "of this flight have been reviewed, too few to state a precision, "
            "so no estimate of the real number is stated.")
    else:
        qualifiers.append(
            "These counts are of detector-flagged locations, not confirmed "
            "defects. No random-sample review of this flight's detections "
            "exists, so no precision and no estimate of the real number is "
            "stated.")
    qualifiers.append(
        f"Detections come from {stamp.split(';')[0]}, a model that has not "
        "completed validation. No recall measurement exists for this site: "
        "the number of defects this survey missed is not known, and an "
        "absence of findings in an area is not evidence that the area is "
        "healthy.")
    qualifiers.append(
        "No percentage of the array is stated: the number of modules on this "
        "block is not established from the site record.")
    if monitor_row is not None:
        qualifiers.append(
            "The below-threshold line is listed separately and is excluded "
            "from every total. It is defined by a fixed 4–10 K temperature-rise "
            "window; no production loss and no confidence figure is assigned "
            "to it.")
    if review_only:
        qualifiers.append(
            "Classes marked \"found by review only\" were identified by an "
            "analyst while reviewing a sample of detections, not by the "
            "detector. Their count reflects review effort, not array condition.")
    if reviewed_any:
        qualifiers.append(
            f"Class assignments for the {100 * (1 - reviewed_any / max(1, len(anomalies))):.0f} % "
            "of detections that no analyst has reviewed are the model's. Where "
            f"an analyst did review a detection, {100 * reclassed / max(1, reviewed_any):.0f} % "
            "were re-classified, and the \"inspector-confirmed\" column follows "
            "the analyst's class.")
    if not tracks_available:
        qualifiers.append(
            "This analysis carries no frame-to-frame tracks, so only the "
            f"{LOCATION_TOL_LOW_M:g} m de-duplicated count is stated and no "
            "estimated-real figure is given.")
    qualifiers.append(
        f"Analysis version stamp: {stamp}. Counts carrying a different stamp "
        "are not comparable to these; in particular, promoting the artifact "
        "suppressor will lower every count here for instrument reasons.")

    return Census(
        rows=rows, monitor=monitor_row, review_only=review_only,
        precision=precision, overall=overall, method=method,
        qualifiers=qualifiers, version_stamp=stamp, kind=KIND_DETECTOR,
        band=band,
        total_locations_high=total_high, total_confirmed=total_conf,
        inputs={
            "records": len(anomalies),
            "records_reject": n_reject_sev,
            "records_confirmed_as_artifact": n_confirmed_artifact,
            "tracks_available": tracks_available,
            "frame_matching_tracks": fm.get("n_tracks"),
            "frame_matching_params": fm.get("params"),
            "verdicts": len(adjudications),
            "records_with_a_verdict": reviewed_any,
            "holdout_reviewed": holdout_n,
        },
    )


def _holdout_precision(site_dir: Path, anomalies: Sequence[dict],
                       adjudications: dict, by_id: dict, by_mod: dict
                       ) -> tuple[list[PrecisionRow], Optional[PrecisionRow], int]:
    """Per-class and overall precision from the fully-adjudicated PREFIX of the
    holdout draw order, via `tnv.holdout.adjudicated_prefix` (ONE rule: an
    ambiguous member extends the prefix, an absent one ends it). Returns
    ([], None, 0) when the site has no holdout draw."""
    q = site_dir / "review_queue" / "queue.json"
    try:
        doc = _load(q)
    except (OSError, ValueError):
        return [], None, 0
    if str(doc.get("trigger") or "") != _HOLDOUT_TRIGGER:
        return [], None, 0
    from tnv.holdout import adjudicated_prefix, ambiguous_modules, verdict_for
    members = sorted(doc.get("items") or [],
                     key=lambda it: it.get("draw_position", 10 ** 9))
    if not members:
        return [], None, 0
    pref = adjudicated_prefix({"members": members}, by_id, by_mod,
                              ambiguous_modules(adjudications))
    prefix_len = pref.get("prefix_len") or 0
    if not prefix_len:
        return [], None, 0
    usable = pref["members"]
    cur_by_mod: dict[str, dict] = {}
    for a in anomalies:
        cur_by_mod.setdefault(str(a.get("module_id") or ""), a)
    per: dict[str, Counter] = defaultdict(Counter)
    total: Counter = Counter()
    for it in usable:
        v = verdict_for(it, by_id, by_mod) or {}
        a = cur_by_mod.get(str(it.get("module_id") or ""))
        # ⚠️ A member whose module no longer exists in the current run has a
        # verdict but no MODEL class to attribute it to; it still counts in
        # the overall rate (the draw was over the run it was drawn from).
        slug = model_class(a) if a else ""
        hit = "confirmed" if confirmed_as(v) is not None else "rejected"
        per[slug][hit] += 1
        total[hit] += 1
    n_unsure = prefix_len - len(usable) - int(pref.get("n_ambiguous_in_prefix") or 0) \
        - int(pref.get("n_unkeyable_in_prefix") or 0)
    rows: list[PrecisionRow] = []
    for slug, c in sorted(per.items()):
        if not slug:
            continue
        n = c["confirmed"] + c["rejected"]
        p, lo, hi = wilson(c["confirmed"], n)
        rows.append(PrecisionRow(slug, c["confirmed"], c["rejected"], 0,
                                 p if n else None, lo if n else None, hi if n else None,
                                 statable=n >= CLASS_PRECISION_MIN_N))
    n = total["confirmed"] + total["rejected"]
    p, lo, hi = wilson(total["confirmed"], n)
    overall = PrecisionRow("", total["confirmed"], total["rejected"], max(0, n_unsure),
                           p if n else None, lo if n else None, hi if n else None,
                           statable=n >= OVERALL_PRECISION_MIN_N)
    return rows, overall, prefix_len


def _version_stamp(detect_summary: dict, anomalies: Sequence[dict]) -> str:
    models = ", ".join(detect_summary.get("model_versions") or []) or "unrecorded detector"
    extractor = ", ".join(detect_summary.get("extractor_versions") or []) or "unrecorded"
    grid = ""
    for a in anomalies:
        if a.get("crop_grid_version"):
            grid = str(a["crop_grid_version"])
            break
    parts = [models, f"extractor {extractor}"]
    if grid:
        parts.append(f"crop grid {grid}")
    parts.append(f"dedup tolerance {LOCATION_TOL_LOW_M:g} m")
    return "; ".join(parts)


def census_from_entries(entries: Sequence) -> Census:
    """Counts of the confirmed entries alone, for a bundle with no analysis on
    disk. Says so — `kind` is CONFIRMED_ONLY and the document's header and
    headline follow it — and never pretends to be a detector census."""
    by: Counter = Counter(str(getattr(e, "verdict_class", "") or "") for e in entries)
    rows = [ClassRow(slug=s, observations=n, locations_low=n, locations_high=n,
                     confirmed=n) for s, n in sorted(by.items()) if s]
    return Census(
        rows=rows, monitor=None, review_only=[], precision=[], overall=None,
        method=("Counts are of the inspector-confirmed entries in this "
                "report only; no detector output was available to count."),
        qualifiers=[
            "These counts are of inspector-confirmed entries only. No detector "
            "census was available for this bundle, so no total of flagged "
            "locations and no precision is stated.",
            "Recall is not measured. A module absent from these counts is not "
            "known to be healthy."],
        version_stamp="confirmed entries only",
        kind=KIND_CONFIRMED_ONLY,
        inputs={"records": 0, "verdicts": 0, "tracks_available": False},
    )


__all__ = ["ClassRow", "PrecisionRow", "ReviewOnlyRow", "Census",
           "compute_census", "census_from_entries", "count_clusters", "wilson",
           "model_class", "confirmed_as", "KIND_DETECTOR", "KIND_CONFIRMED_ONLY",
           "LOCATION_TOL_LOW_M", "LOCATION_TOL_HIGH_M",
           "CLASS_PRECISION_MIN_N", "OVERALL_PRECISION_MIN_N"]
