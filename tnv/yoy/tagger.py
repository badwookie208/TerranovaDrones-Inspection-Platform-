"""Repeat-anomaly tagging (PR γ of the YoY trend arc).

Stamps ``prior_run_match`` onto each current-run :class:`ClassifiedAnomaly`
that matches an anomaly in the most-recent prior run. Reads PR β's
:class:`tnv.yoy.MatchResult` and translates it into per-anomaly
provenance that survives the JSON round-trip into ``anomalies.json``.

Downstream consumers (PR δ's report panel + the punchlist exports
extended in this PR) detect repeat anomalies via the
``prior_run_match`` field (or the derived ``is_repeat`` property when
working with :class:`ClassifiedAnomaly` instances).

Backward-compat: anomalies whose prior_run_match isn't set fall
through as ``None`` (the dataclass default), so JSON files written
before this PR remain readable.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .anomaly_matcher import match_anomalies
from .yoy import load_run_anomalies

if TYPE_CHECKING:
    from tnv.classify import ClassifiedAnomaly
    from tnv.site_history import SiteRun

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TaggingStats:
    """Summary counts the audit event payload carries.

    ``prior_short_id`` is ``None`` when no prior run was matched
    against (first-inspection path). ``match_count`` etc. are then 0.
    """

    prior_short_id: str | None
    prior_flight_date_iso: str | None
    match_count: int
    worsening_count: int
    improving_count: int
    same_count: int
    new_count: int
    resolved_count: int


def tag_repeat_anomalies(
    current_anomalies: list["ClassifiedAnomaly"],
    prior_run: "SiteRun | None",
    *,
    spatial_tolerance_m: float = 5.0,
) -> TaggingStats:
    """Stamp ``prior_run_match`` onto every ``current_anomaly`` whose
    address (or position within ``spatial_tolerance_m``) matches an
    anomaly in *prior_run*'s ``analysis/anomalies.json``.

    Mutates the :class:`ClassifiedAnomaly` instances in place — they
    keep their original identity through the call so the analyze
    pipeline's downstream summary + export steps see the same
    objects. Returns :class:`TaggingStats` for the audit emit.

    When ``prior_run`` is ``None`` (first-inspection path) no anomaly
    is tagged and an empty :class:`TaggingStats` is returned. The
    caller can still emit the audit event with `match_count=0` as a
    "ran the matcher; no priors to match against" trail.

    The matcher is the same two-pass primary + spatial fallback PR β
    established. The ``spatial_tolerance_m`` default carries forward
    from PR β's recommendation; override at the call site for fleets
    where re-cabling events span larger distances.
    """
    if prior_run is None:
        return TaggingStats(
            prior_short_id=None,
            prior_flight_date_iso=None,
            match_count=0,
            worsening_count=0,
            improving_count=0,
            same_count=0,
            new_count=len(current_anomalies),
            resolved_count=0,
        )

    prior_anomaly_dicts = load_run_anomalies(prior_run.site_dir)
    current_anomaly_dicts = [a.to_dict() for a in current_anomalies]
    matches = match_anomalies(
        current_anomaly_dicts,
        prior_anomaly_dicts,
        spatial_tolerance_m=spatial_tolerance_m,
    )

    # Map current-anomaly id → ClassifiedAnomaly so we can stamp the
    # prior_run_match field on the matching instance.
    by_id: dict[str, "ClassifiedAnomaly"] = {a.id: a for a in current_anomalies}

    worsening = 0
    improving = 0
    same = 0
    for repeat in matches.repeats:
        target = by_id.get(repeat.current_anomaly_id)
        if target is None:
            # Should not happen — the matcher saw the id come out of
            # current_anomaly_dicts which we built from these same
            # ClassifiedAnomaly instances. Best-effort: log and skip.
            logger.debug(
                "tag_repeat_anomalies: no ClassifiedAnomaly with id=%r",
                repeat.current_anomaly_id,
            )
            continue
        target.prior_run_match = {
            "prior_short_id": prior_run.short_id,
            "prior_anomaly_id": repeat.prior_anomaly_id,
            "prior_severity": repeat.prior_severity,
            "delta_direction": repeat.severity_direction,
            "match_method": repeat.match_method,
        }
        if repeat.severity_direction == "worsening":
            worsening += 1
        elif repeat.severity_direction == "improving":
            improving += 1
        else:
            same += 1

    return TaggingStats(
        prior_short_id=prior_run.short_id,
        prior_flight_date_iso=(
            prior_run.flight_date.isoformat() if prior_run.flight_date else None
        ),
        match_count=len(matches.repeats),
        worsening_count=worsening,
        improving_count=improving,
        same_count=same,
        new_count=len(matches.new),
        resolved_count=len(matches.resolved),
    )
