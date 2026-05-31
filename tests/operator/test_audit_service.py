from __future__ import annotations

"""Tests for terranova_operator.services.audit — verify it sits on
top of tnv.audit_log without re-implementing the read path."""

from datetime import datetime, timezone
from pathlib import Path

from tnv.audit_log import emit

from terranova_operator.services.audit import (
    KNOWN_EVENT_TYPES,
    VALID_DOMAINS,
    VALID_SEVERITIES,
    list_events,
)


def _emit(
    site: Path,
    *,
    event_type: str,
    severity: str,
    domain: str,
    actor: str = "test",
    details: dict | None = None,
):
    emit(
        site,
        event_type=event_type,
        severity=severity,
        tenant_id="t1",
        site_id=site.name,
        mission_id="m1",
        domain=domain,
        actor=actor,
        details=details or {},
    )


def test_constants_match_tnv_audit_log():
    # Sanity: the screen builds filter combos from these — make sure
    # the re-export points at the canonical sources.
    from tnv.audit_log import (
        KNOWN_EVENT_TYPES as src_known,
        _VALID_DOMAINS as src_domains,
        _VALID_SEVERITIES as src_severities,
    )
    assert KNOWN_EVENT_TYPES is src_known
    assert VALID_DOMAINS is src_domains
    assert VALID_SEVERITIES is src_severities


def test_list_events_empty_for_fresh_site(tmp_path):
    assert list_events(tmp_path) == []


def test_list_events_returns_emitted_event(tmp_path):
    _emit(
        tmp_path,
        event_type="pipeline.run_started",
        severity="info",
        domain="solar",
    )
    events = list_events(tmp_path)
    assert len(events) == 1
    assert events[0]["event_type"] == "pipeline.run_started"


def test_event_type_filter(tmp_path):
    _emit(tmp_path, event_type="pipeline.run_started", severity="info", domain="solar")
    _emit(tmp_path, event_type="pipeline.run_completed", severity="info", domain="solar")
    out = list_events(tmp_path, event_type="pipeline.run_completed")
    assert len(out) == 1
    assert out[0]["event_type"] == "pipeline.run_completed"


def test_domain_filter(tmp_path):
    _emit(tmp_path, event_type="pipeline.run_started", severity="info", domain="solar")
    _emit(tmp_path, event_type="pipeline.run_started", severity="info", domain="methane")
    out = list_events(tmp_path, domain="methane")
    assert [e["domain"] for e in out] == ["methane"]


def test_severity_min_filter(tmp_path):
    _emit(tmp_path, event_type="pipeline.run_started", severity="info", domain="solar")
    _emit(tmp_path, event_type="pipeline.run_failed", severity="warning", domain="solar")
    _emit(tmp_path, event_type="pipeline.run_failed", severity="error", domain="solar")
    out = list_events(tmp_path, severity_min="warning")
    severities = {e["severity"] for e in out}
    assert severities == {"warning", "error"}


def test_empty_string_filters_treated_as_unset(tmp_path):
    _emit(tmp_path, event_type="pipeline.run_started", severity="info", domain="solar")
    # Passing "" should not filter (the screen sends "" when the (any) combo entry is selected).
    out = list_events(tmp_path, event_type="", domain="", severity_min="")
    assert len(out) == 1
