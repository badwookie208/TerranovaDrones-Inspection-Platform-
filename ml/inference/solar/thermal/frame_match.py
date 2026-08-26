from __future__ import annotations

"""Associate detections of the SAME physical module across nearby frames.

The problem this solves
-----------------------
With ~82% frame overlap a module appears in ~5.5 consecutive frames, so one
defective module produces ~5 detections. Collapsing those back to one physical
module is what makes ``anomaly_count`` mean anything. On block 85 the existing
GPS clustering merged **0 of 4,127** detections (gap-review C5).

Why the existing clustering could not work, and why this can
------------------------------------------------------------
``tnv.cluster.cluster_anomalies`` union-finds by pairwise haversine ≤ a single
global tolerance. On a non-RTK flight that is unfixable *at any tolerance*:

    absolute GPS error   1–3 m
    module pitch         1.13 m

Below the GPS error nothing merges; above it neighbouring modules merge. There
is no correct value — hence C5's documented 15× count swing.

The fix is not a better tolerance, it is a **narrower scope**. GPS bias is
*common-mode* and largely cancels between frames captured moments apart, so the
error that applies to a near-neighbour pair is the **relative** pose error, not
the absolute one. Measured on block 85 (PR-0 of this arc):

    relative error, consecutive frames    p50 0.22 m / p90 0.46 m
    relative error, Δ=3 frames            p50 0.52 m
    absolute error                        1–3 m

So the *same* union-find works, applied only to pairs from frames close in
**time**, with a tolerance sized to the relative error. That is the whole idea.

Deliberately NOT pixel reprojection
-----------------------------------
The arc memo originally proposed reprojecting detections into neighbouring
frames' pixel space via ``geo.transform.wgs84_to_pixel``. That function is
**ortho-only** (it needs a geotransform; every R-JPEG frame has none), and once
the per-frame projection was corrected (#478) it became unnecessary: the WGS84
centroids are already consistent between nearby frames to 0.24 m. This module
therefore needs no new geometry code at all.
"""

import logging
import math
from dataclasses import dataclass, field
from typing import Iterable, Optional

from ml.inference.solar.thermal.record import SolarDetection

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Tuning, with the measurement each value comes from                           #
# --------------------------------------------------------------------------- #

DEFAULT_MAX_DISTANCE_M: float = 0.5
"""Two observations this close (and from nearby frames) are the same module.

Bounded on BOTH sides by measurement, which is why it is not a round guess:

  lower bound — must exceed the relative pose error, or true repeats never link.
                p90 at Δ=1 is 0.46 m.
  upper bound — must stay below the closest a *different* module can appear.
                Module pitch is 1.13 m, and a neighbouring pair can be measured
                as close as 1.13 − 0.46 ≈ 0.67 m in the worst case.

0.5 m sits in the [0.46, 0.67] window. The window is genuinely narrow, which is
a property of the data, not of this code: it is exactly why a *global* tolerance
cannot work and scoping to near-neighbour frames can.
"""

DEFAULT_MAX_TIME_GAP_S: float = 2.0
"""Maximum |Δt| for two detections to be considered the same module.

Frames are ~0.7 s apart, so 2.0 s admits roughly Δ≤3 — where relative error is
still ~0.52 m p50. It cannot be tighter than ~1 s of slack because DJI writes
EXIF time at **1-second resolution** (measured), so a Δ=1 pair can read as either
0 s or 1 s apart.

Being generous here is cheap: the time gate only decides which pairs are
*considered*: the distance gate makes the actual decision, and a Δ=4 pair
(0.83 m p50) simply fails it. Fail-safe by construction.
"""

#: A track spanning more than this many frames is reported as suspicious. The
#: measured visibility window is ~5.5 frames, so ~2x that is a generous ceiling;
#: exceeding it is evidence of over-merging (see `_summarise`), not a reason to
#: silently truncate.
SUSPICIOUS_TRACK_FRAMES: int = 12

#: A track wider than this in metres cannot be one module (module long edge is
#: ~2.28 m; add pose error). Reported, not silently split.
SUSPICIOUS_TRACK_DIAMETER_M: float = 2.5

_METRES_PER_DEG_LAT: float = 111_320.0
"""Matches ``geo.transform._METRES_PER_DEG_LAT`` ON PURPOSE.

These coordinates were *produced* by that module's flat-earth per-frame
projection, so measuring them with the same constant keeps the matcher
consistent with its own input. Geodetic exactness would be false precision on a
flat-earth-projected coordinate.
"""


# --------------------------------------------------------------------------- #
# Results                                                                      #
# --------------------------------------------------------------------------- #


@dataclass
class ModuleTrack:
    """All observations of ONE physical module across nearby frames."""

    track_id: str
    detections: list[SolarDetection]

    @property
    def n_observations(self) -> int:
        return len(self.detections)

    @property
    def n_frames(self) -> int:
        return len({d.frame_id for d in self.detections})

    @property
    def centroid_lat_lon(self) -> tuple[float, float]:
        n = len(self.detections)
        return (
            sum(d.centroid_lat for d in self.detections) / n,
            sum(d.centroid_lon for d in self.detections) / n,
        )

    @property
    def diameter_m(self) -> float:
        """Greatest distance between any two observations in the track.

        The over-merge detector. One module's observations should span well under
        a module; a track whose diameter is metres has swallowed its neighbours.
        """
        pts = [(d.centroid_lat, d.centroid_lon) for d in self.detections]
        worst = 0.0
        for i, a in enumerate(pts):
            for b in pts[i + 1:]:
                worst = max(worst, _distance_m(a[0], a[1], b[0], b[1]))
        return worst

    @property
    def primary(self) -> SolarDetection:
        """The observation that represents this module downstream.

        Worst ΔT wins — a technician dispatches against the most severe reading,
        and averaging ΔT across observations would dilute the very signal that
        drives IEC severity. Ties broken deterministically.

        🔴 ``confidence`` is nullable — a rule-based component reports none — so
        the tie-break must handle a group that mixes scored and unscored
        observations. Comparing the raw field would raise ``TypeError`` on
        ``None < float``, and defaulting None to 0.0 would silently rank an
        unscored observation below a genuinely 0.0-confidence one. The explicit
        (has_confidence, value) pair sorts unscored LAST, which is the same
        absent-is-not-zero rule `artifact_score` and `tnv/screening.py` use.
        """
        return max(
            self.detections,
            key=lambda d: (
                d.delta_t_c,
                (d.confidence is not None, d.confidence or 0.0),
                str(d.detection_id),
            ),
        )

    @property
    def peak_delta_t_c(self) -> float:
        return max(d.delta_t_c for d in self.detections)


@dataclass
class MatchSummary:
    """What the matcher did. Every drop is counted — nothing vanishes quietly."""

    n_input: int = 0
    n_matchable: int = 0
    n_skipped_unmatchable: int = 0
    n_tracks: int = 0
    n_singleton_tracks: int = 0
    n_suspicious_tracks: int = 0
    #: Candidate links refused because they would have put one frame in a track
    #: twice. A non-zero value means nearby modules competed for an observation —
    #: expected in dense defect clusters, and worth seeing.
    n_rejected_merges: int = 0
    max_track_frames: int = 0
    max_track_diameter_m: float = 0.0
    observations_per_track_p50: float = 0.0
    max_distance_m: float = DEFAULT_MAX_DISTANCE_M
    max_time_gap_s: float = DEFAULT_MAX_TIME_GAP_S
    suspicious_track_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "n_input": self.n_input,
            "n_matchable": self.n_matchable,
            "n_skipped_unmatchable": self.n_skipped_unmatchable,
            "n_tracks": self.n_tracks,
            "n_singleton_tracks": self.n_singleton_tracks,
            "n_suspicious_tracks": self.n_suspicious_tracks,
            "n_rejected_merges": self.n_rejected_merges,
            "max_track_frames": self.max_track_frames,
            "max_track_diameter_m": round(self.max_track_diameter_m, 3),
            "observations_per_track_p50": self.observations_per_track_p50,
            "params": {
                "max_distance_m": self.max_distance_m,
                "max_time_gap_s": self.max_time_gap_s,
            },
            "suspicious_track_ids": list(self.suspicious_track_ids),
        }


# --------------------------------------------------------------------------- #
# Internals                                                                    #
# --------------------------------------------------------------------------- #


def _distance_m(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    """Equirectangular distance in metres. See ``_METRES_PER_DEG_LAT``."""
    mean_lat = math.radians((lat_a + lat_b) / 2.0)
    dn = (lat_b - lat_a) * _METRES_PER_DEG_LAT
    de = (lon_b - lon_a) * _METRES_PER_DEG_LAT * math.cos(mean_lat)
    return math.hypot(de, dn)


class _FrameDisjointUnionFind:
    """Union-find that REFUSES a merge putting one frame in a track twice.

    Why the constraint has to live here rather than in the pair filter: "these
    two detections are from different frames" is not preserved by transitive
    closure. Given detections a and b in frame 0 and c in frame 1, both a~c and
    b~c can be legitimate pairs, and plain union-find then merges a, b and c into
    one track — silently collapsing two distinct modules. (Longer paths do it
    too: a~c, c~d, d~b across four frames.)

    One physical module appears at most ONCE per frame, so "a track contains at
    most one detection per frame" is an invariant of the thing being modelled,
    not a heuristic. Enforcing it at merge time makes it hold by construction for
    paths of any length. Rejected merges are counted, because a rejection means
    two nearby candidates competed for one module and the loser stayed separate —
    which is the honest outcome but worth surfacing.
    """

    def __init__(self, frame_ids: list[Optional[str]]) -> None:
        self._parent = list(range(len(frame_ids)))
        self._rank = [0] * len(frame_ids)
        # root -> set of frame ids currently in that component
        self._frames: dict[int, set] = {
            i: {fid} for i, fid in enumerate(frame_ids)
        }
        self.rejected_merges = 0

    def find(self, i: int) -> int:
        while self._parent[i] != i:
            self._parent[i] = self._parent[self._parent[i]]
            i = self._parent[i]
        return i

    def union(self, i: int, j: int) -> bool:
        """Merge unless it would duplicate a frame. Returns whether it merged."""
        ri, rj = self.find(i), self.find(j)
        if ri == rj:
            return False
        if self._frames[ri] & self._frames[rj]:
            self.rejected_merges += 1
            return False
        if self._rank[ri] < self._rank[rj]:
            ri, rj = rj, ri
        self._parent[rj] = ri
        self._frames[ri] |= self._frames.pop(rj)
        if self._rank[ri] == self._rank[rj]:
            self._rank[ri] += 1
        return True


def _track_id(members: list[SolarDetection]) -> str:
    """Deterministic, and stable ACROSS RUNS where possible.

    Prefers the lexicographically smallest ``module_id``, which is
    content-addressed (``<frame sha12>:<row/module>``) and therefore reproduces
    on a re-run. Falls back to ``detection_id``, which is a fresh uuid4 per run —
    deterministic within a run, NOT stable across runs. The distinction matters
    for anything that stores a track id.
    """
    mids = sorted(d.module_id for d in members if d.module_id)
    if mids:
        return f"trk:{mids[0]}"
    return f"trk:uuid:{min(str(d.detection_id) for d in members)}"


# --------------------------------------------------------------------------- #
# Public API                                                                   #
# --------------------------------------------------------------------------- #


def match_across_frames(
    detections: Iterable[SolarDetection],
    *,
    max_distance_m: float = DEFAULT_MAX_DISTANCE_M,
    max_time_gap_s: float = DEFAULT_MAX_TIME_GAP_S,
) -> tuple[list[ModuleTrack], MatchSummary]:
    """Group *detections* into one :class:`ModuleTrack` per physical module.

    Two detections are linked when ALL of:

      1. **different frames** — one detection per defective module per frame is
         emitted by construction, so two detections in the SAME frame are two
         different modules and must never merge. This is the rule that stops the
         matcher collapsing a frame's real defect count. It is enforced at MERGE
         time (see :class:`_FrameDisjointUnionFind`), not just as a pair filter,
         because transitive closure otherwise re-merges what the filter rejected.
      2. same ``head_key`` — a hotspot and a soiling region at one spot are
         distinct findings, mirroring ``tnv.cluster``'s deliberate by-class rule.
      3. |Δt| ≤ *max_time_gap_s* — only near-in-time frames have small relative
         pose error.
      4. centroid distance ≤ *max_distance_m*.

    Links are then closed transitively (union-find), so a module visible in 6
    frames becomes one track through consecutive links without ever needing a
    long-range comparison — which is what keeps the applicable error at the
    per-hop 0.46 m instead of an accumulated value.

    Records that are not :attr:`SolarDetection.is_frame_matchable` are returned
    as **singleton tracks**, never dropped and never merged: without frame
    identity or timing there is no evidence they are a repeat, and inventing one
    would undercount. The count is reported in the summary.

    Returns ``(tracks, summary)``. Never mutates the inputs.
    """
    dets = list(detections)
    summary = MatchSummary(
        n_input=len(dets),
        max_distance_m=max_distance_m,
        max_time_gap_s=max_time_gap_s,
    )

    matchable = [d for d in dets if d.is_frame_matchable]
    unmatchable = [d for d in dets if not d.is_frame_matchable]
    summary.n_matchable = len(matchable)
    summary.n_skipped_unmatchable = len(unmatchable)

    tracks: list[ModuleTrack] = []

    if matchable:
        # Sort by time so a sliding window bounds the comparisons. Without this
        # the pass is O(N^2) — 4,127 detections would be 17M distance
        # computations for a window that only ever contains a handful.
        order = sorted(
            range(len(matchable)),
            key=lambda i: (matchable[i].frame_timestamp_utc, str(matchable[i].detection_id)),
        )

        # Collect candidate links first, then apply them NEAREST-FIRST. The order
        # matters: when two detections in one frame both fall within range of the
        # same detection in a neighbouring frame, only one can be the same
        # physical module, and the closer one is the better claim. Applying links
        # in arbitrary order would let an arbitrary one win.
        candidates: list[tuple[float, str, int, int]] = []
        lo = 0
        for pos, i in enumerate(order):
            di = matchable[i]
            ti = di.frame_timestamp_utc
            # Advance the window's tail past anything now too old.
            while lo < pos:
                dj = matchable[order[lo]]
                if (ti - dj.frame_timestamp_utc).total_seconds() <= max_time_gap_s:
                    break
                lo += 1
            for k in range(lo, pos):
                j = order[k]
                dj = matchable[j]
                if di.frame_id == dj.frame_id:
                    continue                      # same frame => different modules
                if di.head_key != dj.head_key:
                    continue
                dist = _distance_m(
                    di.centroid_lat, di.centroid_lon,
                    dj.centroid_lat, dj.centroid_lon,
                )
                if dist <= max_distance_m:
                    # Tie-break on the detection ids so equal distances resolve
                    # identically regardless of input ordering.
                    key = min(str(di.detection_id), str(dj.detection_id))
                    candidates.append((dist, key, i, j))

        uf = _FrameDisjointUnionFind([d.frame_id for d in matchable])
        for _dist, _key, i, j in sorted(candidates, key=lambda c: (c[0], c[1])):
            uf.union(i, j)
        summary.n_rejected_merges = uf.rejected_merges

        groups: dict[int, list[SolarDetection]] = {}
        for i in range(len(matchable)):
            groups.setdefault(uf.find(i), []).append(matchable[i])
        tracks.extend(ModuleTrack(_track_id(m), m) for m in groups.values())

    tracks.extend(ModuleTrack(_track_id([d]), [d]) for d in unmatchable)

    # Deterministic order regardless of dict/iteration order upstream.
    tracks.sort(key=lambda t: t.track_id)
    _summarise(tracks, summary)
    return tracks, summary


def _summarise(tracks: list[ModuleTrack], summary: MatchSummary) -> None:
    summary.n_tracks = len(tracks)
    summary.n_singleton_tracks = sum(1 for t in tracks if t.n_observations == 1)
    if tracks:
        sizes = sorted(t.n_observations for t in tracks)
        summary.observations_per_track_p50 = float(sizes[len(sizes) // 2])
        summary.max_track_frames = max(t.n_frames for t in tracks)

    # Over-merge detection. Single-link union-find can in principle chain along a
    # row, so this is checked rather than assumed safe. It is REPORTED, not
    # silently corrected: a wrong split would be as bad as a wrong merge, and the
    # operator needs to know the count is questionable.
    for t in tracks:
        if t.n_observations == 1:
            continue
        diameter = t.diameter_m
        summary.max_track_diameter_m = max(summary.max_track_diameter_m, diameter)
        if (
            t.n_frames > SUSPICIOUS_TRACK_FRAMES
            or diameter > SUSPICIOUS_TRACK_DIAMETER_M
        ):
            summary.n_suspicious_tracks += 1
            summary.suspicious_track_ids.append(t.track_id)

    if summary.n_suspicious_tracks:
        logger.warning(
            "frame matching: %d of %d track(s) look OVER-MERGED (spanning >%d "
            "frames or >%.1f m across) — the module count from this run is "
            "questionable. Widest track %.2f m, most frames %d. Suspect ids: %s",
            summary.n_suspicious_tracks,
            summary.n_tracks,
            SUSPICIOUS_TRACK_FRAMES,
            SUSPICIOUS_TRACK_DIAMETER_M,
            summary.max_track_diameter_m,
            summary.max_track_frames,
            ", ".join(summary.suspicious_track_ids[:10]),
        )
    if summary.n_skipped_unmatchable:
        logger.info(
            "frame matching: %d of %d detection(s) carry no frame identity or "
            "timestamp and were kept as singletons rather than merged — the "
            "module count may be over-stated by repeats among them",
            summary.n_skipped_unmatchable,
            summary.n_input,
        )


def stamp_track_ids(tracks: list[ModuleTrack]) -> None:
    """Write each track's id onto its members' ``module_id``.

    This is what turns the association into something downstream can use:
    ``module_id`` already means "which physical module" and already rides through
    ``to_raw_anomaly``, so no locked schema has to change.

    ⚠️ **Not called by** :func:`match_across_frames`. Stamping changes the
    ``module_id`` values that reports and the customer portal display, so it is a
    separate, explicit step for PR-4 to switch on — the matcher itself is
    side-effect-free and safe to run for comparison.
    """
    for track in tracks:
        for det in track.detections:
            det.module_id = track.track_id


__all__ = [
    "ModuleTrack",
    "MatchSummary",
    "match_across_frames",
    "stamp_track_ids",
    "DEFAULT_MAX_DISTANCE_M",
    "DEFAULT_MAX_TIME_GAP_S",
]
