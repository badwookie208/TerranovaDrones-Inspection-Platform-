"""Pure-function filter engine for cross-site audit events.

PR α implemented the top-level filters that mirror
:func:`tnv.audit_log.read_events`'s per-site behaviour but apply
across the walker's cross-site event stream. PR γ extends this with
nested ``details.<path>`` filters: the ``details_filters`` parameter
is a flat ``{"dotted.path": "value"}`` map whose values match against
the corresponding key chain inside ``event["details"]``.

Coercion (resolved 2026-06-07 via AskUserQuestion): **case-
insensitive string comparison** on both sides. `--details.blocked
true` matches Python `True` (via `str(True).lower() == "true"`);
`--details.frame_count 42` matches int 42. Strings match exactly
modulo case. Operators wanting case-sensitive string match or
numeric range queries graduate to JMESPath in v2.

The engine never raises: malformed event records skip; missing
intermediate keys in a dotted path are treated as no-match (not
error); unparseable ``since`` arguments are the caller's bug, not
the engine's, and are handled at the CLI layer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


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
    details_filters: Mapping[str, str] | None = None,
) -> list[dict]:
    """Apply the v1 filter set to a stream of audit events.

    Parameters mirror :func:`tnv.audit_log.read_events`'s top-level
    filters; ``details_filters`` is the PR γ extension covering
    nested-field filters via dotted paths into ``event["details"]``.

    All filters AND together — an event passes only when every
    supplied filter matches.

    Returns
    -------
    list[dict]
        Filtered events in input order (the walker yields per-site,
        the per-site read returns events in append order, so the
        result is per-site-grouped + within-site-chronological).
    """
    min_severity_rank: int = _SEVERITY_ORDER.get(severity_min or "info", 0)
    details_filters = details_filters or {}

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
        if details_filters and not _matches_details(event, details_filters):
            continue
        results.append(event)
    return results


def _matches_details(event: dict, filters: Mapping[str, str]) -> bool:
    """Return True iff every dotted-path filter matches its target.

    A missing intermediate key (e.g. ``vendor_counts.flir`` when
    ``vendor_counts`` isn't present) is treated as no-match (not an
    error). A path that resolves to a dict / list / None does not
    match a non-empty filter value — operators can only filter against
    scalar leaves in v1.
    """
    details = event.get("details")
    if not isinstance(details, dict):
        return False
    for dotted_path, expected in filters.items():
        actual = _walk_path(details, dotted_path)
        if actual is _MISSING:
            return False
        if isinstance(actual, (dict, list, tuple)):
            return False
        if str(actual).lower() != str(expected).lower():
            return False
    return True


_MISSING = object()


def _walk_path(root: Mapping[str, Any], dotted_path: str) -> Any:
    """Walk a dotted path through nested dicts.

    Returns the leaf value or the ``_MISSING`` sentinel when any
    intermediate key is absent. Path segments are split on ``.``;
    operators wanting literal-dot keys in v1 are out of luck (JMESPath
    in v2 covers the edge case).
    """
    cursor: Any = root
    for segment in dotted_path.split("."):
        if not isinstance(cursor, Mapping) or segment not in cursor:
            return _MISSING
        cursor = cursor[segment]
    return cursor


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
