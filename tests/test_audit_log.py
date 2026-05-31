"""
Unit tests for tnv.audit_log.

Coverage:
  - emit() writes one valid JSON line per call with the full schema.
  - emit() is append-only across calls; never overwrites prior lines.
  - emit() creates analysis/ on demand.
  - emit() is best-effort: it NEVER raises, even when the filesystem
    fails or when details cannot be JSON-serialised. This is the
    load-bearing "audit log MUST NOT crash the pipeline" contract.
  - Soft validation: unknown event_type / severity / domain log a
    warning but still write (forward-compat).
  - read_events() honours each filter (event_type / domain / severity_min /
    since) and skips malformed lines without crashing.
  - KNOWN_EVENT_TYPES integrity: every registered type is dotted, lowercase,
    non-empty (drift guard against accidental garbage entries).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tnv import audit_log as al
from tnv.audit_log import (
    KNOWN_EVENT_TYPES,
    _SCHEMA_VERSION,
    _VALID_DOMAINS,
    _VALID_SEVERITIES,
    emit,
    read_events,
)


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #


def _emit_valid(site_dir: Path, **overrides) -> None:
    defaults = dict(
        event_type="pipeline.run_started",
        severity="info",
        tenant_id="tenant-x",
        site_id="site-x",
        mission_id="mis-1",
        domain="solar",
        actor="test",
        details={"k": "v"},
    )
    defaults.update(overrides)
    emit(site_dir, **defaults)


def _read_lines(site_dir: Path) -> list[dict]:
    p = site_dir / "analysis" / "audit_log.jsonl"
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l]


# --------------------------------------------------------------------------- #
# emit() — schema                                                              #
# --------------------------------------------------------------------------- #


def test_emit_writes_jsonl_with_full_schema(tmp_path) -> None:
    _emit_valid(tmp_path)
    events = _read_lines(tmp_path)
    assert len(events) == 1
    ev = events[0]
    # Every required schema field is present.
    for key in (
        "schema_version", "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor", "details",
    ):
        assert key in ev, f"missing key: {key}"
    assert ev["schema_version"] == _SCHEMA_VERSION
    assert ev["event_type"] == "pipeline.run_started"
    assert ev["details"] == {"k": "v"}


def test_emit_timestamp_is_timezone_aware_iso8601(tmp_path) -> None:
    before = datetime.now(timezone.utc) - timedelta(seconds=1)
    _emit_valid(tmp_path)
    after = datetime.now(timezone.utc) + timedelta(seconds=1)
    ev = _read_lines(tmp_path)[0]
    parsed = datetime.fromisoformat(ev["timestamp_utc"])
    assert parsed.tzinfo is not None
    assert before <= parsed <= after


def test_emit_none_details_becomes_empty_dict(tmp_path) -> None:
    _emit_valid(tmp_path, details=None)
    assert _read_lines(tmp_path)[0]["details"] == {}


def test_emit_unicode_round_trips_through_json(tmp_path) -> None:
    """json.dumps escapes non-ASCII (\\uXXXX) for safe transport; the
    contract is that the parsed value matches what was emitted."""
    payload = "Permian-01 — ✓ ñoño"
    _emit_valid(tmp_path, details={"unicode_field": payload})
    assert _read_lines(tmp_path)[0]["details"]["unicode_field"] == payload


def test_emit_jsonifies_non_native_types_via_default_str(tmp_path) -> None:
    """default=str lets us pass dataclasses/UUIDs/datetimes without crashing."""
    _emit_valid(tmp_path, details={"when": datetime(2026, 1, 1, tzinfo=timezone.utc),
                                    "path": Path("/x/y")})
    ev = _read_lines(tmp_path)[0]
    # Both get stringified.
    assert isinstance(ev["details"]["when"], str)
    assert "2026-01-01" in ev["details"]["when"]
    assert isinstance(ev["details"]["path"], str)


# --------------------------------------------------------------------------- #
# emit() — append + isolation                                                  #
# --------------------------------------------------------------------------- #


def test_emit_appends_across_calls(tmp_path) -> None:
    _emit_valid(tmp_path, event_type="pipeline.run_started")
    _emit_valid(tmp_path, event_type="detection.emitted")
    _emit_valid(tmp_path, event_type="pipeline.run_completed")
    events = _read_lines(tmp_path)
    assert [e["event_type"] for e in events] == [
        "pipeline.run_started", "detection.emitted", "pipeline.run_completed"
    ]


def test_emit_creates_analysis_directory_if_missing(tmp_path) -> None:
    """site_dir exists but analysis/ does not — emit creates it."""
    site_dir = tmp_path / "fresh-site"
    site_dir.mkdir()
    assert not (site_dir / "analysis").exists()
    _emit_valid(site_dir)
    assert (site_dir / "analysis" / "audit_log.jsonl").exists()


def test_emit_each_line_is_self_contained_json(tmp_path) -> None:
    """Atomic-per-line contract: each line individually parses as JSON."""
    for i in range(5):
        _emit_valid(tmp_path, actor=f"actor-{i}")
    raw = (tmp_path / "analysis" / "audit_log.jsonl").read_text(encoding="utf-8")
    lines = [l for l in raw.split("\n") if l]
    assert len(lines) == 5
    for line in lines:
        ev = json.loads(line)
        assert ev["actor"].startswith("actor-")


def test_emit_terminates_every_line_with_newline(tmp_path) -> None:
    _emit_valid(tmp_path)
    _emit_valid(tmp_path)
    raw = (tmp_path / "analysis" / "audit_log.jsonl").read_text(encoding="utf-8")
    assert raw.endswith("\n")
    assert raw.count("\n") == 2


# --------------------------------------------------------------------------- #
# emit() — best-effort: NEVER raises                                           #
# --------------------------------------------------------------------------- #


def test_emit_does_not_raise_when_site_dir_is_a_file(tmp_path) -> None:
    """Critical contract: an unwritable site_dir must not crash the pipeline."""
    not_a_dir = tmp_path / "iam-a-file.txt"
    not_a_dir.write_text("not a directory")
    # Returns None silently, logs an error.
    emit(
        not_a_dir,
        event_type="pipeline.run_started",
        severity="info",
        tenant_id="t", site_id="s", mission_id="m",
        domain="solar",
        actor="test",
    )


def test_emit_logs_error_when_directory_cannot_be_created(tmp_path, caplog) -> None:
    not_a_dir = tmp_path / "iam-a-file.txt"
    not_a_dir.write_text("not a directory")
    with caplog.at_level(logging.ERROR, logger="tnv.audit_log"):
        emit(
            not_a_dir,
            event_type="pipeline.run_started",
            severity="info",
            tenant_id="t", site_id="s", mission_id="m",
            domain="solar",
            actor="test",
        )
    assert any("could not create analysis/" in rec.message for rec in caplog.records)


def test_emit_does_not_raise_on_unserialisable_details(tmp_path) -> None:
    """Even a circular reference (which defeats default=str) must not crash."""
    circular: dict = {}
    circular["self"] = circular
    emit(
        tmp_path,
        event_type="pipeline.run_started",
        severity="info",
        tenant_id="t", site_id="s", mission_id="m",
        domain="solar",
        actor="test",
        details=circular,
    )
    # No assertion needed — the test passes if no exception escaped.


# --------------------------------------------------------------------------- #
# emit() — soft validation                                                     #
# --------------------------------------------------------------------------- #


def test_emit_warns_on_unknown_event_type_but_still_writes(tmp_path, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="tnv.audit_log"):
        _emit_valid(tmp_path, event_type="totally.new.event")
    assert any("unknown event_type" in rec.message for rec in caplog.records)
    # Forward-compat: the event was still recorded.
    assert _read_lines(tmp_path)[0]["event_type"] == "totally.new.event"


def test_emit_warns_on_unknown_severity_but_still_writes(tmp_path, caplog) -> None:
    """Previously this validation was missing — the frozenset existed but was unused."""
    with caplog.at_level(logging.WARNING, logger="tnv.audit_log"):
        _emit_valid(tmp_path, severity="catastrophic")
    assert any("unknown severity" in rec.message for rec in caplog.records)
    assert _read_lines(tmp_path)[0]["severity"] == "catastrophic"


def test_emit_warns_on_unknown_domain_but_still_writes(tmp_path, caplog) -> None:
    """Previously this validation was missing — the frozenset existed but was unused."""
    with caplog.at_level(logging.WARNING, logger="tnv.audit_log"):
        _emit_valid(tmp_path, domain="hydro")
    assert any("unknown domain" in rec.message for rec in caplog.records)
    assert _read_lines(tmp_path)[0]["domain"] == "hydro"


def test_emit_no_warning_on_known_values(tmp_path, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="tnv.audit_log"):
        _emit_valid(tmp_path)  # all defaults are valid
    assert not any(
        "unknown" in rec.message for rec in caplog.records
    ), f"unexpected warnings: {[r.message for r in caplog.records]}"


# --------------------------------------------------------------------------- #
# KNOWN_EVENT_TYPES — drift guard                                              #
# --------------------------------------------------------------------------- #


def test_known_event_types_are_dotted_lowercase_non_empty() -> None:
    for et in KNOWN_EVENT_TYPES:
        assert et, "empty event_type in KNOWN_EVENT_TYPES"
        assert et == et.lower(), f"event_type not lowercase: {et!r}"
        assert "." in et, f"event_type not dotted: {et!r}"


def test_valid_domains_match_module_literal() -> None:
    """If someone adds a new domain to the Literal, they must add it here too."""
    assert _VALID_DOMAINS == frozenset({
        "methane", "solar", "substation", "agriculture", "frontend", "platform",
    })


def test_valid_severities_match_module_literal() -> None:
    assert _VALID_SEVERITIES == frozenset({
        "info", "notice", "warning", "error", "critical",
    })


# --------------------------------------------------------------------------- #
# read_events()                                                                #
# --------------------------------------------------------------------------- #


def test_read_events_returns_empty_when_file_missing(tmp_path) -> None:
    assert read_events(tmp_path) == []


def test_read_events_returns_all_when_no_filter(tmp_path) -> None:
    for i in range(3):
        _emit_valid(tmp_path, actor=f"a{i}")
    events = read_events(tmp_path)
    assert len(events) == 3
    assert [e["actor"] for e in events] == ["a0", "a1", "a2"]


def test_read_events_event_type_filter(tmp_path) -> None:
    _emit_valid(tmp_path, event_type="pipeline.run_started")
    _emit_valid(tmp_path, event_type="detection.emitted")
    _emit_valid(tmp_path, event_type="pipeline.run_completed")
    events = read_events(tmp_path, event_type="detection.emitted")
    assert len(events) == 1
    assert events[0]["event_type"] == "detection.emitted"


def test_read_events_domain_filter(tmp_path) -> None:
    _emit_valid(tmp_path, domain="solar")
    _emit_valid(tmp_path, domain="methane")
    _emit_valid(tmp_path, domain="solar")
    events = read_events(tmp_path, domain="solar")
    assert len(events) == 2
    assert all(e["domain"] == "solar" for e in events)


def test_read_events_severity_min_filter(tmp_path) -> None:
    _emit_valid(tmp_path, severity="info")
    _emit_valid(tmp_path, severity="notice")
    _emit_valid(tmp_path, severity="warning")
    _emit_valid(tmp_path, severity="error")
    _emit_valid(tmp_path, severity="critical")
    events = read_events(tmp_path, severity_min="warning")
    assert [e["severity"] for e in events] == ["warning", "error", "critical"]


def test_read_events_since_filter(tmp_path) -> None:
    """Emit one, wait, emit another, filter on the boundary."""
    _emit_valid(tmp_path, actor="early")
    boundary = datetime.now(timezone.utc)
    import time
    time.sleep(0.01)
    _emit_valid(tmp_path, actor="late")
    events = read_events(tmp_path, since=boundary)
    assert [e["actor"] for e in events] == ["late"]


def test_read_events_skips_malformed_lines(tmp_path, caplog) -> None:
    """A corrupt JSONL line should not poison the whole read."""
    _emit_valid(tmp_path, actor="good-1")
    p = tmp_path / "analysis" / "audit_log.jsonl"
    p.write_text(
        p.read_text(encoding="utf-8") + "this is not json\n",
        encoding="utf-8",
    )
    _emit_valid(tmp_path, actor="good-2")
    with caplog.at_level(logging.WARNING, logger="tnv.audit_log"):
        events = read_events(tmp_path)
    assert [e["actor"] for e in events] == ["good-1", "good-2"]
    assert any("malformed line" in rec.message for rec in caplog.records)


def test_read_events_combined_filters(tmp_path) -> None:
    _emit_valid(tmp_path, event_type="data.masked", domain="solar", severity="notice")
    _emit_valid(tmp_path, event_type="data.masked", domain="methane", severity="notice")
    _emit_valid(tmp_path, event_type="deliverable.written", domain="solar", severity="info")
    events = read_events(
        tmp_path, event_type="data.masked", domain="solar", severity_min="notice"
    )
    assert len(events) == 1
    assert events[0]["domain"] == "solar"
    assert events[0]["event_type"] == "data.masked"


def test_read_events_preserves_chronological_order(tmp_path) -> None:
    for i in range(10):
        _emit_valid(tmp_path, actor=f"a{i:02d}")
    events = read_events(tmp_path)
    assert [e["actor"] for e in events] == [f"a{i:02d}" for i in range(10)]
