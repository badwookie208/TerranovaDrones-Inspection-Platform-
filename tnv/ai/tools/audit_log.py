"""Audit-log read tool — read recent audit events for a site.

PR δ''.2 of the adaptive-assistant arc. The model invokes this
when the operator asks questions like "what calibration warnings
fired on this run", "summarise the last hour of audit events",
"are there any review-state changes since the last pipeline run".

Read-only — available across every sensitivity class. The audit
log itself doesn't carry classified content (the audit-log contract
is metadata-only), so surfacing recent events to the model adds no
new cloud-egress risk beyond what the parent ai_assistance.query
already passed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from ._types import ToolDef

#: Tool name — dotted for stability (the model sees this string as
#: the tool identifier). Used as the key in
#: :data:`tnv.ai.tools.TOOLS_BY_NAME`.
READ_EVENTS_TOOL_NAME = "audit_log.read_events"

#: Cap on events returned per call. Prevents the model from
#: receiving a multi-megabyte audit-log dump and bloating the
#: follow-up prompt. Operator-facing tool surfaces typically
#: render only the most recent 50-100 events anyway.
_MAX_EVENTS_RETURNED = 200


def read_events_tool(
    site_dir: str,
    *,
    event_type: str | None = None,
    severity_min: str | None = None,
    since_minutes: int | None = 60,
    limit: int = 50,
) -> dict:
    """Read recent audit events for a site.

    Wraps :func:`tnv.audit_log.read_events` so the model can
    invoke it via the Anthropic tools=[...] API. Best-effort —
    a missing audit log returns ``{"events": [], "event_count": 0}``
    rather than raising; the model decides how to present "no
    events" to the user.

    Parameters
    ----------
    site_dir
        Absolute path to the inspection site (string per the JSON
        schema; we coerce to :class:`Path` internally).
    event_type
        Optional filter — return only events with this exact
        ``event_type`` (one of :data:`tnv.audit_log.KNOWN_EVENT_TYPES`).
    severity_min
        Optional severity floor (one of ``info`` / ``notice`` /
        ``warning`` / ``error`` / ``critical``).
    since_minutes
        How far back to look. Defaults to 60. Pass ``None`` to read
        the entire audit log (capped at :data:`_MAX_EVENTS_RETURNED`).
    limit
        Cap on events returned (defaults to 50; clamped to
        :data:`_MAX_EVENTS_RETURNED`).

    Returns
    -------
    dict
        ``{"events": [...], "event_count": N, "site_id": "<short_id>"}``.
        Events are most-recent-first.
    """
    try:
        from tnv.audit_log import read_events
    except ImportError:  # pragma: no cover — in-repo
        return {"events": [], "event_count": 0, "site_id": ""}

    path = Path(site_dir)
    since: datetime | None = None
    if since_minutes is not None and since_minutes > 0:
        since = datetime.now(timezone.utc) - timedelta(minutes=since_minutes)

    try:
        events = read_events(
            path,
            event_type=event_type,
            severity_min=severity_min,
            since=since,
        )
    except Exception:
        events = []
    events.reverse()  # most-recent first
    capped = events[: min(max(limit, 1), _MAX_EVENTS_RETURNED)]
    return {
        "events": capped,
        "event_count": len(capped),
        "site_id": path.name,
    }


def _summarise_read_events(outputs: dict) -> dict:
    """Per-tool audit summariser.

    Surfaces the event count + distinct event types touched + the
    site_id so compliance reviewers can see at a glance what the
    model received. Never includes event details (per the
    audit-log metadata-only contract)."""
    events = outputs.get("events", [])
    if not isinstance(events, list):
        events = []
    event_types = sorted({
        e.get("event_type", "")
        for e in events
        if isinstance(e, dict) and e.get("event_type")
    })
    return {
        "event_count": outputs.get("event_count", 0),
        "event_types": event_types,
        "site_id": outputs.get("site_id", ""),
    }


READ_EVENTS_TOOL = ToolDef(
    name=READ_EVENTS_TOOL_NAME,
    description=(
        "Read recent audit-log events for the inspection site. "
        "Use this to answer questions about what calibration "
        "warnings fired, what pipeline runs completed, what "
        "review-state changes were made. Read-only."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "site_dir": {
                "type": "string",
                "description": "Absolute path to the inspection site directory.",
            },
            "event_type": {
                "type": ["string", "null"],
                "description": "Optional exact event_type filter (e.g. 'calibration.iec_validity_warning').",
            },
            "severity_min": {
                "type": ["string", "null"],
                "enum": ["info", "notice", "warning", "error", "critical", None],
                "description": "Optional severity floor.",
            },
            "since_minutes": {
                "type": ["integer", "null"],
                "minimum": 0,
                "description": "How far back to look in minutes. Default 60. Pass null for all events.",
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 200,
                "description": "Cap on events returned.",
            },
        },
        "required": ["site_dir"],
    },
    callable=read_events_tool,
    # Read-only against the audit log; the log itself never carries
    # classified content, so surfacing recent events is safe for
    # every sensitivity class.
    allowed_sensitivity_classes=(
        "public",
        "farmer_confidential",
        "BCSI",
        "CEII",
        "pseudonymised",
    ),
    side_effects=False,
    summarise_output=_summarise_read_events,
)
