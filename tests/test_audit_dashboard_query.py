"""Tests for ``tnv.audit_dashboard.query.run_query``.

Covers the v1 top-level filter set: event_type / domain / severity_min
/ since. Mirrors :func:`tnv.audit_log.read_events`'s per-site behaviour
but applied across the walker's cross-site event stream.

Per the memo, PR γ extends the engine with nested ``details.<path>``
filters; PR α leaves the extension point clean (the function signature
is keyword-only so a future ``details_filters`` parameter is purely
additive).
"""
from __future__ import annotations

from datetime import datetime, timezone

from tnv.audit_dashboard.query import run_query


def _evt(
    *,
    event_type: str = "pipeline.run_completed",
    severity: str = "info",
    domain: str = "solar",
    timestamp_utc: str = "2026-06-07T12:00:00+00:00",
    **details,
) -> dict:
    return {
        "schema_version": 1,
        "timestamp_utc": timestamp_utc,
        "event_type": event_type,
        "severity": severity,
        "tenant_id": "acme",
        "site_id": "x",
        "mission_id": "y",
        "domain": domain,
        "actor": "tnv.detect.run",
        "details": dict(details),
    }


# --------------------------------------------------------------------------- #
# No filters                                                                   #
# --------------------------------------------------------------------------- #


def test_query_no_filters_passes_everything_through():
    events = [_evt(event_type="a"), _evt(event_type="b")]
    assert run_query(events) == events


def test_query_returns_empty_list_for_empty_input():
    assert run_query([]) == []


# --------------------------------------------------------------------------- #
# event_type                                                                   #
# --------------------------------------------------------------------------- #


def test_query_event_type_exact_match():
    events = [
        _evt(event_type="detection.emitted"),
        _evt(event_type="pipeline.run_completed"),
        _evt(event_type="detection.emitted"),
    ]
    result = run_query(events, event_type="detection.emitted")
    assert len(result) == 2
    assert all(e["event_type"] == "detection.emitted" for e in result)


def test_query_event_type_no_match_returns_empty():
    events = [_evt(event_type="a"), _evt(event_type="b")]
    assert run_query(events, event_type="c") == []


# --------------------------------------------------------------------------- #
# domain                                                                       #
# --------------------------------------------------------------------------- #


def test_query_domain_exact_match():
    events = [
        _evt(domain="solar"),
        _evt(domain="substation"),
        _evt(domain="solar"),
    ]
    result = run_query(events, domain="solar")
    assert len(result) == 2


# --------------------------------------------------------------------------- #
# severity_min                                                                 #
# --------------------------------------------------------------------------- #


def test_query_severity_min_warning_drops_info_and_notice():
    events = [
        _evt(severity="info"),
        _evt(severity="notice"),
        _evt(severity="warning"),
        _evt(severity="error"),
        _evt(severity="critical"),
    ]
    result = run_query(events, severity_min="warning")
    assert [e["severity"] for e in result] == ["warning", "error", "critical"]


def test_query_severity_min_info_includes_everything():
    events = [
        _evt(severity="info"), _evt(severity="notice"),
        _evt(severity="warning"), _evt(severity="error"),
        _evt(severity="critical"),
    ]
    assert len(run_query(events, severity_min="info")) == 5


def test_query_unknown_severity_treated_as_info():
    """Drift-guard: if the audit log ever carries an unexpected
    severity string, the filter shouldn't silently drop it. Treat as
    info-rank (== 0)."""
    events = [_evt(severity="weird-new-level")]
    assert len(run_query(events, severity_min="info")) == 1
    # And gets filtered out when severity_min > info:
    assert run_query(events, severity_min="warning") == []


# --------------------------------------------------------------------------- #
# since                                                                        #
# --------------------------------------------------------------------------- #


def test_query_since_includes_at_or_after():
    events = [
        _evt(timestamp_utc="2026-06-01T10:00:00+00:00"),
        _evt(timestamp_utc="2026-06-07T10:00:00+00:00"),
        _evt(timestamp_utc="2026-06-10T10:00:00+00:00"),
    ]
    since = datetime(2026, 6, 7, 0, 0, tzinfo=timezone.utc)
    result = run_query(events, since=since)
    assert len(result) == 2
    assert result[0]["timestamp_utc"] == "2026-06-07T10:00:00+00:00"


def test_query_since_handles_naive_event_timestamp():
    """Event timestamps without tz info are treated as UTC for the
    comparison so the gate doesn't silently include / exclude based on
    the operator's local clock."""
    events = [_evt(timestamp_utc="2026-06-07T10:00:00")]  # naive
    since = datetime(2026, 6, 7, 9, 0, tzinfo=timezone.utc)
    assert len(run_query(events, since=since)) == 1


def test_query_since_includes_unparseable_timestamp():
    """Best-effort: corrupt timestamps are included so a compliance
    query looking for malformed events isn't blind to them. Matches
    :func:`tnv.audit_log.read_events`'s posture."""
    events = [_evt(timestamp_utc="garbage")]
    since = datetime(2026, 6, 7, tzinfo=timezone.utc)
    assert len(run_query(events, since=since)) == 1


# --------------------------------------------------------------------------- #
# Combined filters                                                             #
# --------------------------------------------------------------------------- #


def test_query_combined_filters_apply_AND():
    events = [
        _evt(event_type="a", domain="solar", severity="warning"),
        _evt(event_type="a", domain="substation", severity="warning"),
        _evt(event_type="b", domain="solar", severity="warning"),
        _evt(event_type="a", domain="solar", severity="info"),
    ]
    result = run_query(
        events, event_type="a", domain="solar", severity_min="warning",
    )
    assert len(result) == 1
    assert result[0]["event_type"] == "a"
    assert result[0]["domain"] == "solar"


def test_query_preserves_input_order():
    """Cross-site aggregation feeds the walker's sorted-site order +
    per-site append order; the filter must not reorder."""
    events = [
        _evt(event_type="a", timestamp_utc="2026-06-07T10:00:00+00:00"),
        _evt(event_type="a", timestamp_utc="2026-06-07T11:00:00+00:00"),
        _evt(event_type="a", timestamp_utc="2026-06-07T09:00:00+00:00"),
    ]
    result = run_query(events, event_type="a")
    assert [e["timestamp_utc"] for e in result] == [
        "2026-06-07T10:00:00+00:00",
        "2026-06-07T11:00:00+00:00",
        "2026-06-07T09:00:00+00:00",
    ]
