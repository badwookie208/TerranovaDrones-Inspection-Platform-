from __future__ import annotations

"""Render helpers for the CustomerFormDialog "Activity" tab.

Kept out of the Qt layer so the timestamp + event-summary formatting
is unit-testable without spinning a QApplication. The dialog calls
:func:`build_activity_rows` once on open; each row maps 1:1 to a
QTableWidget row.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from tnv.audit_log import read_customer_events


@dataclass
class ActivityRow:
    when: str       # local-time string for display
    event_type: str  # raw event_type, e.g. "customer.edited"
    actor: str
    summary: str    # one-line summary of the event details


def _format_timestamp_local(ts_raw: str) -> str:
    """Convert an ISO-8601 UTC string to ``YYYY-MM-DD HH:MM local`` for
    display. Falls back to the raw string if parsing fails."""
    try:
        dt = datetime.fromisoformat(ts_raw)
    except (TypeError, ValueError):
        return ts_raw or ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    local = dt.astimezone()
    return local.strftime("%Y-%m-%d %H:%M")


_FIELDS_SHOWN_INLINE = 4


def _summarize_details(event_type: str, details: dict) -> str:
    """One-line plain-text summary suitable for a QTableWidget cell.

    Tailored per event type:
    * ``customer.created`` → legal name (the operator-typed identity).
    * ``customer.edited``  → first few changed field paths.
    * ``customer.archived`` → archived-to directory name.
    """
    if not isinstance(details, dict):
        return ""
    if event_type == "customer.created":
        legal = details.get("legal_name") or details.get("slug") or ""
        return f"Created {legal}".strip()
    if event_type == "customer.edited":
        changed = details.get("fields_changed") or []
        if not isinstance(changed, list) or not changed:
            return "No fields changed"
        shown = ", ".join(str(c) for c in changed[:_FIELDS_SHOWN_INLINE])
        if len(changed) > _FIELDS_SHOWN_INLINE:
            shown += f" (+{len(changed) - _FIELDS_SHOWN_INLINE} more)"
        return shown
    if event_type == "customer.archived":
        target = details.get("archived_to") or ""
        return f"Archived → {target}".strip()
    return ""


def build_activity_rows(customer_dir: Path) -> list[ActivityRow]:
    """Read the audit log under ``customer_dir`` and project to display
    rows, most-recent first. Returns an empty list when the file does
    not exist or contains no events.
    """
    events = read_customer_events(customer_dir)
    rows: list[ActivityRow] = []
    for event in events:
        rows.append(
            ActivityRow(
                when=_format_timestamp_local(event.get("timestamp_utc", "")),
                event_type=str(event.get("event_type", "")),
                actor=str(event.get("actor", "")),
                summary=_summarize_details(
                    str(event.get("event_type", "")),
                    event.get("details") or {},
                ),
            )
        )
    rows.reverse()
    return rows
