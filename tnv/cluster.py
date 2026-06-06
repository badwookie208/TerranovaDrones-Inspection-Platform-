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

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from tnv.yoy.anomaly_matcher import _haversine_m

if TYPE_CHECKING:
    from tnv.classify import ClassifiedAnomaly


#: Default spatial tolerance in metres. PV modules are ~1m wide;
#: adjacent-frame overlap at 40m AGL with 80% side overlap covers
#: ~0.2m steps. 2.0m catches the same physical defect across ~10
#: adjacent frames without false-merging neighbouring modules.
DEFAULT_SPATIAL_TOLERANCE_M: float = 2.0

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
    "ClusteredAnomaly",
    "cluster_anomalies",
    "is_cluster_primary_dict",
]
