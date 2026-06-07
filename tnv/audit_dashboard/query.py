"""Pure-function filter engine for cross-site audit events.

PR α implements the top-level filters that mirror
:func:`tnv.audit_log.read_events`'s per-site behaviour but apply
across the walker's cross-site event stream. PR γ extends this with
nested ``details.<path>`` filters; PR α leaves a clear extension point
in :func:`run_query` for that.

The engine never raises: malformed event records skip; unparseable
``since`` arguments are the caller's bug, not the engine's, and are
handled at the CLI layer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable


_SEVERITY_ORDER: dict[str, int] = {
    "info": 0,
    "notice": 1,
    "warning": 2,
    "error": 3,
    "critical": 4,
}


def run_query(
    events: Iterable[dict],
    *,
    event_type: str | None = None,
    domain: str | None = None,
    severity_min: str | None = None,
    since: datetime | None = None,
) -> list[dict]:
    """Apply the v1 filter set to a stream of audit events.

    Parameters mirror :func:`tnv.audit_log.read_events`; the difference
    is the input is an already-merged iterable across sites rather than
    a single site directory.

    Returns
    -------
    list[dict]
        Filtered events in input order (the walker yields per-site,
        the per-site read returns events in append order, so the
        result is per-site-grouped + within-site-chronological).
    """
    min_severity_rank: int = _SEVERITY_ORDER.get(severity_min or "info", 0)

    results: list[dict] = []
    for event in events:
        if event_type is not None and event.get("event_type") != event_type:
            continue
        if domain is not None and event.get("domain") != domain:
            continue
        if severity_min is not None:
            ev_rank = _SEVERITY_ORDER.get(event.get("severity", "info"), 0)
            if ev_rank < min_severity_rank:
                continue
        if since is not None and not _event_at_or_after(event, since):
            continue
        results.append(event)
    return results


def _event_at_or_after(event: dict, since: datetime) -> bool:
    """Return True iff ``event["timestamp_utc"]`` is at or after
    ``since``.

    Unparseable timestamps are treated as included (best-effort posture
    matching :func:`tnv.audit_log.read_events`'s behaviour — a corrupted
    timestamp shouldn't drop the event from a compliance query, since
    the operator may be looking for exactly such corruption).
    """
    ts_raw = event.get("timestamp_utc", "")
    if not ts_raw:
        return True
    try:
        ev_ts = datetime.fromisoformat(str(ts_raw))
    except (ValueError, TypeError):
        return True

    cmp_since = since
    if ev_ts.tzinfo is not None and since.tzinfo is None:
        cmp_since = since.replace(tzinfo=timezone.utc)
    elif ev_ts.tzinfo is None and since.tzinfo is not None:
        ev_ts = ev_ts.replace(tzinfo=timezone.utc)
    return ev_ts >= cmp_since
