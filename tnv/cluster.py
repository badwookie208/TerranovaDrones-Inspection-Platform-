"""Anomaly clustering / dedup (the highest-ROI unscoped customer-
value move from the 2026-06-05 three-perspective evaluation).

**The problem**: a single physical defect can be observed across
multiple adjacent R-JPEG frames as the drone flies over it. The
existing classify pipeline produces one ``ClassifiedAnomaly`` per
observation; a missed bypass diode hit across 6 adjacent frames
becomes 6 line items in the XLSX punchlist. O&M crews dispatched
against the punchlist see "6 defects" and either spend time
manually de-duplicating or roll a truck 6 times for what's
physically one repair.

**The fix**: cluster anomalies by spatial proximity + class.
Within-class only — a bypass diode hit at the same physical
position as a soiling spot are two distinct defects and stay
distinct. The clustering walk is union-find: pairwise haversine
distance ≤ ``spatial_tolerance_m`` (default 2.0 m, which covers
PV-module-scale neighbour frames at typical 40 m AGL) AND same
``class_slug``.

Each cluster picks a **primary** anomaly (highest severity rank;
ties broken by largest ``kw_affected``). The primary is what the
XLSX punchlist surfaces (de-duplicated for O&M); the constituents
stay in ``anomalies.json`` for full traceability with the same
``cluster_id`` and ``cluster_size`` stamped on every record.

**Backward compat**: pre-clustering JSON files have
``cluster_id=None`` / ``cluster_size=1`` (the dataclass defaults).
The ``is_cluster_primary`` predicate treats these as primaries so
existing exports keep working unchanged. Same three-layer pattern
PR α of YoY established for the ``location_id`` field.

**Audit event**: ``analysis.anomalies_clustered`` (#35) emitted
once per analyze run; payload carries cluster counts +
spatial_tolerance_m + dedup ratio so compliance can spot
clustering coverage drift across runs.

This module is pure-Python; no IO; never raises. The
:func:`cluster_anomalies` entry point mutates the input list in
place by stamping ``cluster_id`` + ``cluster_size`` on each
``ClassifiedAnomaly`` (matching PR γ-of-YoY's ``prior_run_match``
in-place pattern); the return value is the list of
:class:`ClusteredAnomaly` records for the caller's de-dup logic +
audit emit.
"""
from __future__ import annotations

import json
import logging
import math

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from tnv.yoy.anomaly_matcher import _haversine_m

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from tnv.classify import ClassifiedAnomaly


#: Default spatial tolerance in metres. PV modules are ~1m wide;
#: adjacent-frame overlap at 40m AGL with 80% side overlap covers
#: ~0.2m steps. 2.0m catches the same physical defect across ~10
#: adjacent frames without false-merging neighbouring modules.
#:
#: Gap-review C5 (2026-07-25): this value is also the policy default for
#: a **non-RTK** run — see :data:`NO_RTK_SPATIAL_TOLERANCE_M`, which is
#: literally this constant under a name that says what it means for the
#: count. Non-RTK GPS error (~1-3 m) is comparable to this tolerance, so
#: the resulting unique-anomaly count swings hard with small changes to
#: the tolerance (observed ~15x swing on the Permian R1 no-RTK flight,
#: 24,462 raw detections -> 770 @ 2.0m vs 11,285 @ a tighter value). This
#: constant intentionally does NOT change — see
#: :func:`derive_spatial_tolerance_m` for the RTK-accuracy-derived value
#: used when the run's capture poses report an RTK fix.
DEFAULT_SPATIAL_TOLERANCE_M: float = 2.0

#: PV module short-side width in metres — the physical floor below which
#: two detections can't be on genuinely distinct modules (so it's always
#: safe, even under a tight RTK-accuracy-derived tolerance, to merge them).
#: Mirrors ``ml.inference.solar.thermal.module_crops.MODULE_SHORT_M``
#: (1.13 m, measured from the IRSAD hand-labelled row polygons — see that
#: module's docstring). Duplicated here rather than imported: this module
#: is intentionally pure-Python / no-IO / never-raises (see module
#: docstring above), and importing ``ml.inference.solar.thermal`` pulls in
#: numpy/shapely for a single float. Keep in sync if MODULE_SHORT_M moves.
#:
#: ⚠️ THIS IS A PLATFORM GLOBAL DERIVED FROM A DIFFERENT SITE. 1.13 m comes from
#: the IRSAD hand-labelled polygons, not from any customer array, and every site
#: silently inherits it — cluster tolerance, count stability and YoY matching all
#: key on it. A site whose modules are a different size gets this one anyway, and
#: nothing says so. See docs/scoping/multi-site-generalisation.md on
#: site-specific constants that are invisible and fail OPEN.
#: ⏭️ ``[array].module_width_m`` now exists in site.toml (added 2026-08-17 for the
#: tracker-tilt work) and is the right source once a datasheet replaces the
#: inferred value there. Deliberately NOT wired up yet: this constant is
#: load-bearing for count stability and YoY, so it wants its own change with its
#: own evidence, not a drive-by.
MODULE_WIDTH_M: float = 1.13

#: Sanity bounds for a per-site override. A PV module is not 5 cm and not 8 m
#: across; anything outside this is a typo or a unit error, and passing it
#: through would silently wreck clustering rather than fail.
_MIN_PLAUSIBLE_MODULE_WIDTH_M: float = 0.30
_MAX_PLAUSIBLE_MODULE_WIDTH_M: float = 3.00

#: Tolerance (metres) for a run whose GPS geolocation is NOT RTK-derived —
#: a ``[rtk_gate] bypass=true`` flight (``rtk_absent_acknowledged``), a
#: run with a genuinely lost/degraded fix, or a run whose RTK status can't
#: be determined at all (validated_ortho — Terra/Pix4D bake georeferencing
#: in upstream, no per-frame ``capture_pose`` — or a legacy/hand-crafted
#: ``raw_anomalies.json`` with no ``detect_summary.json``). Equal to
#: :data:`DEFAULT_SPATIAL_TOLERANCE_M` by design — gap-review C5 preserves
#: today's internal dedup behaviour for every non-RTK run rather than
#: inventing a new number; a named constant (instead of reusing
#: ``DEFAULT_SPATIAL_TOLERANCE_M`` directly at call sites) is what lets
#: :func:`derive_spatial_tolerance_m`'s callers document *why* this value
#: was chosen: "tolerance-dependent, count not reliable" — see
#: ``tnv.analyze._apply_clustering``.
NO_RTK_SPATIAL_TOLERANCE_M: float = DEFAULT_SPATIAL_TOLERANCE_M

#: Multiplier applied to a run's aggregate 1-sigma horizontal GPS accuracy
#: (``SolarCapturePose.horizontal_accuracy_m``, sourced from the
#: ``drone-dji:RtkStdLon`` EXIF tag) to derive an RTK run's merge-distance
#: tolerance. k=2 covers the ~sqrt(2)*accuracy expected separation between
#: two independent same-accuracy fixes of one physical point (two RTK-
#: fixed observations of the same defect from adjacent frames), plus
#: headroom for boresight/DSM-projection error on top of the raw GPS
#: std-dev, while staying well under the ~1.13 m module pitch so
#: neighbouring modules don't false-merge on a well-behaved RTK receiver.
RTK_TOLERANCE_ACCURACY_MULTIPLIER: float = 2.0

#: Higher rank = worse severity. Mirrors
#: :data:`tnv.yoy.anomaly_matcher._SEVERITY_RANK` so cluster primary
#: selection agrees with YoY severity-direction signal. Lower
#: numeric rank = worse severity = preferred as primary.
_SEVERITY_RANK: dict[str, int] = {
    "High": 0,
    "Medium-High": 1,
    "Medium": 2,
    "Low": 3,
}


@dataclass(frozen=True)
class ClusteredAnomaly:
    """One cluster of co-located same-class anomalies.

    Attributes
    ----------
    primary
        The cluster's representative :class:`ClassifiedAnomaly` —
        highest severity rank with largest ``kw_affected`` as
        tiebreak. The XLSX punchlist surfaces this anomaly as the
        single line item for the cluster; O&M crews dispatch
        against it.
    constituents
        Every anomaly in the cluster including the primary. The
        primary is always ``constituents[0]``. ``len(constituents)``
        equals :attr:`cluster_size`.
    cluster_id
        Stable identifier for the cluster. Equal to ``primary.id``
        so cluster membership is reconstructable from a single
        anomaly dict (which is how the XLSX export's
        :func:`is_cluster_primary_dict` predicate determines de-dup).
    cluster_size
        ``len(constituents)``. Surfaced in the XLSX "Cluster size"
        column so O&M can see at a glance "one inspection-detected
        defect ≈ N adjacent-frame observations."
    centroid_lat, centroid_lon
        Arithmetic mean of constituent coordinates. The XLSX shows
        the primary's lat/lon (since O&M dispatches against the
        primary); the centroid is here for future spatial queries.
    """

    primary: "ClassifiedAnomaly"
    constituents: list["ClassifiedAnomaly"]
    cluster_id: str
    cluster_size: int
    centroid_lat: float
    centroid_lon: float


def _width(module_width_m: float | None) -> float:
    """The site's module width, or the platform default. One place, so a caller
    that forgets to pass it degrades to today's behaviour rather than to 0."""
    return MODULE_WIDTH_M if module_width_m is None else float(module_width_m)


def derive_yoy_tolerance_m(
    current_rtk: dict | None, prior_rtk: dict | None,
    module_width_m: float | None = None,
) -> tuple[float, dict]:
    """Dedup tolerance for matching anomalies ACROSS two inspections.

    :func:`derive_spatial_tolerance_m` answers "how far apart can two detections be
    and still be the same module *within one flight*". Year-over-year matching is a
    different question, because **two independent position errors are involved** —
    this year's and last year's — and the tolerance has to cover the error in their
    *difference*.

    Combined in quadrature (``sqrt(a² + b²)``), the standard treatment for two
    independent uncertainties. Two useful properties fall out for free:

    * ``sqrt(a² + b²) >= max(a, b)`` always, so a **mixed pair can never claim the
      tighter year's accuracy** — an RTK flight matched against a non-RTK one
      degrades, which is the honest direction and exactly what the RTK-tier scope
      required.
    * Floored at :data:`MODULE_WIDTH_M`, so the same module still matches itself
      across years even with two perfect receivers.

    ⚠️ Judgment call, stated as one: a linear sum (``a + b``) would be the strict
    worst case and RSS is the expected case. RSS is chosen because the two flights'
    GPS errors are genuinely independent, but the alternative is defensible and this
    should be revisited if real year-over-year data shows matches being missed.

    ⚠️ Note this is TIGHTER than the historical hardcoded 5.0 m default for a
    non-RTK pair (~2.8 m). That default predates any RTK-awareness here; no location
    has yet had two inspections on different dates, so nothing existing changes.
    """
    cur_t, cur_b = derive_spatial_tolerance_m(current_rtk, module_width_m)
    pri_t, pri_b = derive_spatial_tolerance_m(prior_rtk, module_width_m)
    combined = max(_width(module_width_m), math.sqrt(cur_t ** 2 + pri_t ** 2))
    return combined, {
        "yoy_tolerance_m": combined,
        "yoy_basis": "quadrature_of_both_inspections",
        "current_tolerance_m": cur_t,
        "current_rtk_status": cur_b.get("rtk_status"),
        "prior_tolerance_m": pri_t,
        "prior_rtk_status": pri_b.get("rtk_status"),
    }


def read_rtk_info(site_dir: Path) -> dict | None:
    """Read the ``rtk`` block from ``analysis/detect_summary.json``
    (written by :func:`tnv.detect._summarize_rtk`) if present.

    Returns ``None`` on a missing/malformed/keyless summary — the Terra /
    hand-crafted ``raw_anomalies.json`` path has no in-house detector and
    so no per-frame RTK signal was ever captured;
    :func:`derive_spatial_tolerance_m` treats ``None`` the same as
    ``status="unknown"`` rather than fabricating one.

    Lives here rather than in :mod:`tnv.analyze` because BOTH tolerance
    consumers need it — see :func:`yoy_tolerance_for_pair`.
    """
    summary_path = Path(site_dir) / "analysis" / "detect_summary.json"
    if not summary_path.is_file():
        return None
    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    rtk = data.get("rtk")
    return rtk if isinstance(rtk, dict) else None


def read_module_width_m(site_dir: Path) -> float | None:
    """``[array].module_width_m`` from the site's ``site.toml``, or ``None``.

    Mirrors :func:`read_rtk_info`: fail-soft, never raises, ``None`` on a
    missing/malformed/absent key so callers fall back to :data:`MODULE_WIDTH_M`
    and behave exactly as before.

    🔴 Rejects a non-positive or absurd value rather than passing it through. A
    module width of 0 would collapse the tolerance floor to nothing and merge
    every detection in a frame into one cluster; a width of 100 would merge a
    whole row. Both are more damaging than the default, so a nonsense entry is
    treated as no entry.
    """
    path = Path(site_dir) / "site.toml"
    if not path.is_file():
        return None
    try:
        import tomllib

        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
    except (OSError, ValueError):
        return None
    value = ((cfg.get("array") or {}) if isinstance(cfg, dict) else {}).get("module_width_m")
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    value = float(value)
    if not (_MIN_PLAUSIBLE_MODULE_WIDTH_M <= value <= _MAX_PLAUSIBLE_MODULE_WIDTH_M):
        logger.warning(
            "site.toml [array].module_width_m = %s is outside the plausible "
            "range %.2f-%.2f m; using the platform default %.2f m",
            value, _MIN_PLAUSIBLE_MODULE_WIDTH_M, _MAX_PLAUSIBLE_MODULE_WIDTH_M,
            MODULE_WIDTH_M)
        return None
    return value


def yoy_tolerance_for_pair(
    current_site_dir: Path, prior_site_dir: Path,
) -> tuple[float, dict]:
    """The year-over-year tolerance for a PAIR of inspections, resolved
    from their site directories. Single source of truth.

    ⭐ WHY THIS EXISTS AS ONE FUNCTION. A deliverable computes the
    year-over-year relationship in **two independent places**:

    * :func:`tnv.yoy.tag_repeat_anomalies`, driven by :mod:`tnv.analyze`,
      stamps ``prior_run_match`` onto each anomaly — this is what renders
      as "(Repeat from YYYY-MM-DD)" on a per-anomaly Action line.
    * :func:`tnv.yoy.compute_yoy`, driven by
      :func:`tnv.yoy.build_yoy_report_for_render`, produces the panel's
      repeat / new / resolved counts on the PDF and the customer portal.

    Both answer "is this the same defect as last year?", so both must ask
    it at the **same distance**. They did not: the analyze path derived
    the tolerance while the panel path kept the historical hardcoded
    5.0 m, so one page of one report could state a repeat count computed
    at ~2.8 m beside per-anomaly repeat marks computed at 5.0 m — two
    numbers that disagree with each other by construction. Deriving it in
    two places is what let them drift; this function is the fix, and new
    consumers must call it rather than re-deriving.
    """
    # Both inspections are of the SAME location, so the module width should
    # agree. If they do not, take the LARGER: the width is a tolerance FLOOR, and
    # under-flooring merges two real modules into one finding, which is the
    # damaging direction. A disagreement is a data problem worth seeing, not
    # worth silently averaging.
    widths = [w for w in (read_module_width_m(current_site_dir),
                          read_module_width_m(prior_site_dir)) if w is not None]
    return derive_yoy_tolerance_m(
        read_rtk_info(current_site_dir), read_rtk_info(prior_site_dir),
        max(widths) if widths else None,
    )


def cluster_anomalies(
    anomalies: list["ClassifiedAnomaly"],
    *,
    spatial_tolerance_m: float = DEFAULT_SPATIAL_TOLERANCE_M,
) -> list[ClusteredAnomaly]:
    """Cluster *anomalies* in place + return one
    :class:`ClusteredAnomaly` per cluster.

    Algorithm:

    1. **Group by class_slug.** Cross-class clustering is intentionally
       not done — a bypass diode hit at the same position as a
       soiling spot are distinct defects.
    2. **Union-find within each group** by pairwise haversine ≤
       *spatial_tolerance_m*. O(N²) per group; PV inspections
       typically have <100 anomalies per class so the quadratic
       cost is negligible.
    3. **Pick the cluster primary** as the anomaly with the lowest
       :data:`_SEVERITY_RANK` (worst severity wins); ties broken by
       largest ``kw_affected``; further ties broken by the
       lexicographically smallest ``id`` for determinism.
    4. **Stamp cluster_id + cluster_size on every anomaly** so
       downstream consumers (XLSX export, PDF report, customer
       portal) can filter without re-running the cluster.

    Mutates the input list in place — matches PR γ-of-YoY's
    ``tag_repeat_anomalies`` in-place posture so the analyze
    pipeline's downstream summary + export steps see the same
    objects.

    Returns the list of :class:`ClusteredAnomaly` records in stable
    order (by primary's lexicographic ``id``) so the audit emit +
    XLSX export both get deterministic results.
    """
    by_class: dict[str, list["ClassifiedAnomaly"]] = {}
    for a in anomalies:
        by_class.setdefault(a.class_slug or "", []).append(a)

    clusters: list[ClusteredAnomaly] = []
    for class_slug, members in by_class.items():
        clusters.extend(_cluster_within_class(members, spatial_tolerance_m))

    # Stamp + return.
    for cluster in clusters:
        for a in cluster.constituents:
            a.cluster_id = cluster.cluster_id
            a.cluster_size = cluster.cluster_size

    clusters.sort(key=lambda c: c.primary.id)
    return clusters


def derive_spatial_tolerance_m(
    rtk_info: dict | None, module_width_m: float | None = None,
) -> tuple[float, dict]:
    """Derive the per-run :func:`cluster_anomalies` tolerance from the
    run's RTK status (gap-review C5, owner decision 2026-07-25: gate
    customer deliverables on RTK).

    *rtk_info* is the ``rtk`` block :mod:`tnv.detect` writes into
    ``analysis/detect_summary.json`` (``tnv.detect._summarize_rtk``):
    ``status`` (``"rtk"`` / ``"no_rtk"`` / ``"mixed"`` / ``"unknown"``),
    ``pose_count``, ``rtk_fix_count``, ``no_fix_count``,
    ``accuracy_sample_count``, ``aggregate_horizontal_accuracy_m``.
    ``None`` — no ``detect_summary.json`` at all (the Terra / hand-crafted
    ``raw_anomalies.json`` path, which has no in-house detector and so no
    RTK signal to read) — is handled the same as ``status="unknown"``:
    this function never fabricates an accuracy it wasn't given.

    Formula:
      - **RTK** (``status == "rtk"``) with a numeric
        ``aggregate_horizontal_accuracy_m``::

            tolerance_m = max(_width(module_width_m), RTK_TOLERANCE_ACCURACY_MULTIPLIER * accuracy_m)

        The :data:`MODULE_WIDTH_M` floor keeps two detections on the SAME
        module merging even when the receiver reports sub-centimetre
        accuracy; the multiplier scales the tolerance up for a sloppier
        (but still RTK-fixed) receiver.
      - **RTK** with no accuracy sample (the receiver never populated
        ``drone-dji:RtkStdLon``) — the formula has nothing to multiply, so
        this function does not invent an accuracy: falls back to
        :data:`NO_RTK_SPATIAL_TOLERANCE_M` with
        ``tolerance_basis="rtk_no_accuracy_sample"`` (distinct from
        ``"no_rtk"`` — the run IS RTK-fixed, just under-instrumented).
      - **no_rtk / mixed / unknown / missing** — :data:`NO_RTK_SPATIAL_TOLERANCE_M`.
        ``"mixed"`` (some frames fixed, some not) is treated as no_rtk: a
        run that can't guarantee RTK accuracy on every frame can't claim
        it for the run as a whole.

    Returns ``(tolerance_m, basis)`` where *basis* is a small, purely
    scalar dict — ``tolerance_basis``, ``rtk_status``, ``pose_count``,
    ``aggregate_horizontal_accuracy_m`` — meant to be merged directly into
    the ``analysis.anomalies_clustered`` audit event's ``details`` and
    into ``analysis/summary.json``'s non-RTK count label. Never raises:
    malformed *rtk_info* (missing/wrong-typed keys) degrades to the
    no-RTK default rather than propagating into the analyze pipeline's
    best-effort clustering pass.
    """
    _unknown_basis = {
        "tolerance_basis": "unknown",
        "module_width_m": _width(module_width_m),
        "rtk_status": "unknown",
        "pose_count": 0,
        "aggregate_horizontal_accuracy_m": None,
    }
    if not rtk_info:
        return NO_RTK_SPATIAL_TOLERANCE_M, dict(_unknown_basis)

    try:
        status = str(rtk_info.get("status", "unknown"))
        pose_count = int(rtk_info.get("pose_count", 0) or 0)
        raw_acc = rtk_info.get("aggregate_horizontal_accuracy_m")
        aggregate_h_acc = float(raw_acc) if raw_acc is not None else None
    except (TypeError, ValueError, AttributeError):
        return NO_RTK_SPATIAL_TOLERANCE_M, dict(_unknown_basis)

    if status == "rtk" and aggregate_h_acc is not None:
        tolerance = max(
            _width(module_width_m), RTK_TOLERANCE_ACCURACY_MULTIPLIER * aggregate_h_acc
        )
        return tolerance, {
            "tolerance_basis": "rtk",
            "module_width_m": _width(module_width_m),
            "rtk_status": status,
            "pose_count": pose_count,
            "aggregate_horizontal_accuracy_m": aggregate_h_acc,
        }

    if status == "rtk":
        # RTK-fixed but the receiver never reported a std-dev — no number
        # to multiply, so fall back rather than fabricate one.
        return NO_RTK_SPATIAL_TOLERANCE_M, {
            "tolerance_basis": "rtk_no_accuracy_sample",
            "module_width_m": _width(module_width_m),
            "rtk_status": status,
            "pose_count": pose_count,
            "aggregate_horizontal_accuracy_m": None,
        }

    return NO_RTK_SPATIAL_TOLERANCE_M, {
        "tolerance_basis": "no_rtk" if status in ("no_rtk", "mixed") else "unknown",
        "rtk_status": status,
        "pose_count": pose_count,
        "aggregate_horizontal_accuracy_m": aggregate_h_acc,
    }


def is_cluster_primary_dict(anomaly_dict: dict) -> bool:
    """True when *anomaly_dict* represents the primary of its
    cluster (or a pre-clustering record).

    Used by the XLSX export + the PDF report renderer to filter
    the full per-frame anomaly list down to one row per cluster.
    A pre-cluster anomaly (``cluster_id`` missing or ``None``) is
    treated as its own cluster's primary — preserves backward
    compat with anomalies.json files written before this PR.
    """
    cluster_id = anomaly_dict.get("cluster_id")
    if cluster_id is None:
        return True
    return cluster_id == anomaly_dict.get("id")


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _cluster_within_class(
    members: list["ClassifiedAnomaly"],
    spatial_tolerance_m: float,
) -> list[ClusteredAnomaly]:
    """Union-find cluster the same-class members by spatial
    proximity. Returns one :class:`ClusteredAnomaly` per resulting
    cluster (including singletons)."""
    if not members:
        return []

    n = len(members)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]  # path compression
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    # Pairwise haversine. O(N²) within each class group.
    for i in range(n):
        for j in range(i + 1, n):
            distance = _haversine_m(
                members[i].lat, members[i].lon,
                members[j].lat, members[j].lon,
            )
            if distance <= spatial_tolerance_m:
                union(i, j)

    # Group indices by root.
    by_root: dict[int, list[int]] = {}
    for i in range(n):
        by_root.setdefault(find(i), []).append(i)

    clusters: list[ClusteredAnomaly] = []
    for root, indices in by_root.items():
        constituents = [members[i] for i in indices]
        primary = _select_primary(constituents)
        # Place primary first in the constituents list — downstream
        # consumers iterating constituents see the representative
        # before the per-frame observations.
        constituents = [primary] + [a for a in constituents if a is not primary]
        cluster_size = len(constituents)
        centroid_lat = sum(a.lat for a in constituents) / cluster_size
        centroid_lon = sum(a.lon for a in constituents) / cluster_size
        clusters.append(ClusteredAnomaly(
            primary=primary,
            constituents=constituents,
            cluster_id=primary.id,
            cluster_size=cluster_size,
            centroid_lat=centroid_lat,
            centroid_lon=centroid_lon,
        ))
    return clusters


def _select_primary(constituents: list["ClassifiedAnomaly"]) -> "ClassifiedAnomaly":
    """Pick the cluster's representative anomaly.

    Selection rule (in order):

    1. Lowest :data:`_SEVERITY_RANK` (worst severity wins).
    2. Largest ``kw_affected`` (tie-breaker on severity).
    3. Lexicographically smallest ``id`` (final determinism
       tie-breaker so cluster_ids are stable across re-runs).
    """
    return min(
        constituents,
        key=lambda a: (
            _SEVERITY_RANK.get(a.severity, 999),
            -float(a.kw_affected or 0.0),
            a.id,
        ),
    )


__all__ = [
    "DEFAULT_SPATIAL_TOLERANCE_M",
    "MODULE_WIDTH_M",
    "NO_RTK_SPATIAL_TOLERANCE_M",
    "RTK_TOLERANCE_ACCURACY_MULTIPLIER",
    "ClusteredAnomaly",
    "cluster_anomalies",
    "derive_spatial_tolerance_m",
    "is_cluster_primary_dict",
]
