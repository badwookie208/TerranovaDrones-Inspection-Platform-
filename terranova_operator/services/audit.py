from __future__ import annotations

"""Thin wrapper over :func:`tnv.audit_log.read_events`.

The operator audit screen never invokes :func:`tnv.audit_log.emit`
directly — its filter UI translates 1:1 onto the existing
``read_events`` filter parameters so the source of truth for audit
event semantics stays in :mod:`tnv.audit_log`. The frozensets
``KNOWN_EVENT_TYPES``, ``_VALID_DOMAINS``, ``_VALID_SEVERITIES`` are
re-exported here for the screen's filter combo boxes; importing them
through this module rather than reaching into :mod:`tnv.audit_log`
private names keeps the boundary obvious.
"""

from pathlib import Path

from tnv.audit_log import (
    KNOWN_EVENT_TYPES,
    _VALID_DOMAINS as VALID_DOMAINS,
    _VALID_SEVERITIES as VALID_SEVERITIES,
    read_events,
)


def list_events(
    site_dir: Path,
    *,
    event_type: str | None = None,
    domain: str | None = None,
    severity_min: str | None = None,
) -> list[dict]:
    """Read audit events from ``<site_dir>/analysis/audit_log.jsonl``."""
    return read_events(
        site_dir,
        event_type=event_type or None,
        domain=domain or None,
        severity_min=severity_min or None,
    )


KNOWN_EVENT_TYPES = KNOWN_EVENT_TYPES
VALID_DOMAINS = VALID_DOMAINS
VALID_SEVERITIES = VALID_SEVERITIES

__all__ = [
    "KNOWN_EVENT_TYPES",
    "VALID_DOMAINS",
    "VALID_SEVERITIES",
    "list_events",
]
