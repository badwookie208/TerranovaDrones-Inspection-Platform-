"""Anomaly matching across YoY runs (PR β of the YoY trend arc).

Primary match: exact normalized-address match (the human-readable
``INV-03 / STR-12 / MOD-08`` slug that lives on ``ClassifiedAnomaly
.address``). Secondary spatial fallback: when an anomaly's address
doesn't exact-match any prior, fall back to haversine distance vs
the prior list within ``spatial_tolerance_m`` (default 5.0 m).

The spatial fallback handles the case the memo flagged in Q2: a
module physically at the same position can be re-addressed during an
inverter or string recabling event (``INV-03/STR-12/MOD-08`` becomes
``INV-03/STR-15/MOD-08`` after the cabling rework). The exact-address
match misses these; the spatial fallback catches them.

The matcher is pure-Python; no IO. Inputs are lists of dicts loaded
from the per-run ``analysis/anomalies.json`` files. PR γ's tagger
consumes the :class:`MatchResult` to write the ``prior_run_match``
field; PR δ's renderer consumes it to produce the panel.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .schema import (
    MatchMethod,
    NewAnomaly,
    RepeatAnomaly,
    ResolvedAnomaly,
    SeverityDirection,
)


# Higher rank = worse severity. Mirrors `tnv.punchlist._sort_for_om`'s
# SEVERITY_RANK so the two surfaces agree on direction.
_SEVERITY_RANK = {
    "High": 0,
    "Medium-High": 1,
    "Medium": 2,
    "Low": 3,
}


# Address normalisation: collapse all whitespace around the `/`
# separator, uppercase, strip outer whitespace. Idempotent so calling
# it twice yields the same result.
_ADDRESS_SEPARATOR_RE = re.compile(r"\s*/\s*")


def normalize_address(address: str | None) -> str:
    """Normalize an address string for cross-run matching.

    Returns an empty string when ``address`` is falsy — used by the
    matcher as a "no usable address" sentinel; spatial fallback is the
    only path that can match anomalies with empty addresses.
    """
    if not address:
        return ""
    return _ADDRESS_SEPARATOR_RE.sub(" / ", address.strip()).upper()


@dataclass(frozen=True)
class MatchResult:
    """Output of :func:`match_anomalies`.

    ``repeats`` are anomalies that appeared in both runs (exact or
    spatial match). ``new`` are current-only. ``resolved`` are
    prior-only.

    Together the three lists partition the union of current and
    prior anomaly addresses exactly — every current anomaly is
    either in ``repeats`` or ``new``; every prior anomaly is either
    in ``repeats`` or ``resolved``.
    """

    repeats: list[RepeatAnomaly]
    new: list[NewAnomaly]
    resolved: list[ResolvedAnomaly]


def match_anomalies(
    current: list[dict],
    prior: list[dict],
    *,
    spatial_tolerance_m: float = 5.0,
) -> MatchResult:
    """Match current-run anomalies against prior-run anomalies.

    Two-pass:

    1. Exact-address primary match. For every current anomaly whose
       normalized address matches some prior anomaly's normalized
       address, emit a :class:`RepeatAnomaly` with
       ``match_method="address"`` and consume both from the active
       pool.
    2. Spatial fallback. For every remaining current anomaly, find the
       closest unconsumed prior anomaly within ``spatial_tolerance_m``
       (haversine). If found, emit a :class:`RepeatAnomaly` with
       ``match_method="spatial"`` and consume both.

    Whatever remains in ``current`` after both passes becomes
    :class:`NewAnomaly`. Whatever remains in ``prior`` becomes
    :class:`ResolvedAnomaly`.

    Pure function; no IO; deterministic given equal inputs (current's
    list order determines the spatial match priority when multiple
    candidates are within tolerance).
    """
    prior_remaining: list[dict] = list(prior)
    repeats: list[RepeatAnomaly] = []
    unmatched_current: list[dict] = []

    # Pass 1 — exact normalized-address match.
    prior_by_address: dict[str, list[int]] = {}
    for idx, p in enumerate(prior_remaining):
        addr = normalize_address(p.get("address"))
        if addr:
            prior_by_address.setdefault(addr, []).append(idx)

    consumed_prior_indices: set[int] = set()
    for c in current:
        c_addr = normalize_address(c.get("address"))
        matched = False
        if c_addr:
            for idx in prior_by_address.get(c_addr, []):
                if idx not in consumed_prior_indices:
                    consumed_prior_indices.add(idx)
                    repeats.append(_build_repeat(c, prior_remaining[idx], "address"))
                    matched = True
                    break
        if not matched:
            unmatched_current.append(c)

    # Pass 2 — spatial fallback.
    for c in unmatched_current:
        nearest_idx = _find_nearest_within_tolerance(
            c,
            prior_remaining,
            consumed_prior_indices,
            spatial_tolerance_m,
        )
        if nearest_idx is not None:
            consumed_prior_indices.add(nearest_idx)
            repeats.append(
                _build_repeat(c, prior_remaining[nearest_idx], "spatial")
            )

    # New / resolved residuals.
    matched_current_ids = {r.current_anomaly_id for r in repeats}
    new = [
        NewAnomaly(
            address=str(c.get("address", "")),
            anomaly_id=str(c.get("id", "")),
            class_slug=str(c.get("class_slug", "")),
            severity=str(c.get("severity", "")),
        )
        for c in current
        if str(c.get("id", "")) not in matched_current_ids
    ]
    resolved = [
        ResolvedAnomaly(
            address=str(p.get("address", "")),
            prior_anomaly_id=str(p.get("id", "")),
            class_slug=str(p.get("class_slug", "")),
            severity=str(p.get("severity", "")),
        )
        for idx, p in enumerate(prior_remaining)
        if idx not in consumed_prior_indices
    ]

    return MatchResult(repeats=repeats, new=new, resolved=resolved)


def _build_repeat(
    current: dict, prior: dict, method: MatchMethod
) -> RepeatAnomaly:
    """Construct a :class:`RepeatAnomaly` with the severity direction
    derived from the SEVERITY_RANK lookup. Same rank = "same"; lower
    rank in current (closer to 0 = "High") than prior = "worsening";
    higher rank in current = "improving"."""
    cur_sev = str(current.get("severity", ""))
    pri_sev = str(prior.get("severity", ""))
    cur_rank = _SEVERITY_RANK.get(cur_sev, 99)
    pri_rank = _SEVERITY_RANK.get(pri_sev, 99)
    direction: SeverityDirection
    if cur_rank < pri_rank:
        direction = "worsening"
    elif cur_rank > pri_rank:
        direction = "improving"
    else:
        direction = "same"
    return RepeatAnomaly(
        address=normalize_address(current.get("address")),
        current_anomaly_id=str(current.get("id", "")),
        prior_anomaly_id=str(prior.get("id", "")),
        current_severity=cur_sev,
        prior_severity=pri_sev,
        severity_direction=direction,
        class_slug=str(current.get("class_slug", "")),
        match_method=method,
    )


def _find_nearest_within_tolerance(
    current: dict,
    prior_list: list[dict],
    consumed: set[int],
    tolerance_m: float,
) -> int | None:
    """Return the index of the nearest unconsumed prior anomaly within
    ``tolerance_m`` of *current*'s lat/lon, or ``None``. Haversine.

    Returns ``None`` immediately when *current* has no usable
    coordinates — spatial fallback can't help anchor-free anomalies."""
    cur_lat = current.get("lat")
    cur_lon = current.get("lon")
    if not isinstance(cur_lat, (int, float)) or not isinstance(cur_lon, (int, float)):
        return None

    best_idx: int | None = None
    best_dist = float("inf")
    for idx, p in enumerate(prior_list):
        if idx in consumed:
            continue
        p_lat = p.get("lat")
        p_lon = p.get("lon")
        if not isinstance(p_lat, (int, float)) or not isinstance(p_lon, (int, float)):
            continue
        d = _haversine_m(float(cur_lat), float(cur_lon), float(p_lat), float(p_lon))
        if d <= tolerance_m and d < best_dist:
            best_dist = d
            best_idx = idx
    return best_idx


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 points.

    Earth radius 6_371_008.8 m (mean radius per WGS84). Adequate
    accuracy for the ~5 m tolerance band this matcher uses; the
    ~0.5% radius variation at PV-site latitudes is well under the
    tolerance noise floor."""
    earth_m = 6_371_008.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_m * c
