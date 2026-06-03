from __future__ import annotations

"""Tests for the customer-scope audit log helpers
(:func:`tnv.audit_log.emit_customer_event` + :func:`read_customer_events`).

The site-scope :func:`tnv.audit_log.emit` is covered by ``test_audit_log.py``;
this file owns the parallel customer-scope path, which has a different file
location convention (``<customer_dir>/audit_log.jsonl`` directly — no
``analysis/`` sub-directory) and a fixed ``site_id="" / mission_id="" /
domain="platform"`` shape.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tnv.audit_log import (
    KNOWN_EVENT_TYPES,
    emit_customer_event,
    read_customer_events,
)


@pytest.fixture
def customer_dir(tmp_path: Path) -> Path:
    cd = tmp_path / "customers" / "acme"
    cd.mkdir(parents=True)
    return cd


def test_customer_event_types_registered():
    assert "customer.created" in KNOWN_EVENT_TYPES
    assert "customer.edited" in KNOWN_EVENT_TYPES
    assert "customer.archived" in KNOWN_EVENT_TYPES


def test_emit_writes_jsonl_line_at_customer_dir_root(customer_dir: Path):
    emit_customer_event(
        customer_dir,
        event_type="customer.created",
        severity="notice",
        customer_slug="acme",
        actor="operator:alice@example.com",
        details={"slug": "acme", "legal_name": "Acme Energy"},
    )
    audit_path = customer_dir / "audit_log.jsonl"
    assert audit_path.is_file()
    lines = audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["event_type"] == "customer.created"
    assert event["severity"] == "notice"
    assert event["tenant_id"] == "acme"
    assert event["site_id"] == ""
    assert event["mission_id"] == ""
    assert event["domain"] == "platform"
    assert event["actor"] == "operator:alice@example.com"
    assert event["details"]["legal_name"] == "Acme Energy"
    assert event["schema_version"] == 1


def test_emit_appends_subsequent_events(customer_dir: Path):
    for i in range(3):
        emit_customer_event(
            customer_dir,
            event_type="customer.edited",
            severity="notice",
            customer_slug="acme",
            actor="operator:alice",
            details={"slug": "acme", "fields_changed": [f"contacts.primary.email"]},
        )
    audit_path = customer_dir / "audit_log.jsonl"
    assert len(audit_path.read_text(encoding="utf-8").splitlines()) == 3


def test_emit_creates_dir_if_missing(tmp_path: Path):
    missing = tmp_path / "customers" / "ghost"
    assert not missing.exists()
    emit_customer_event(
        missing,
        event_type="customer.created",
        severity="notice",
        customer_slug="ghost",
        actor="operator:alice",
    )
    assert (missing / "audit_log.jsonl").is_file()


def test_emit_never_raises_on_io_error(tmp_path: Path, monkeypatch):
    """Best-effort contract — emit must not propagate write failures."""
    # Point the customer_dir at a path that exists as a FILE, so mkdir + open
    # both fail.
    bogus = tmp_path / "not-a-dir"
    bogus.write_text("file-not-a-dir", encoding="utf-8")
    # Should NOT raise.
    emit_customer_event(
        bogus,
        event_type="customer.created",
        severity="notice",
        customer_slug="acme",
        actor="operator:alice",
    )


def test_emit_unknown_event_type_still_writes(customer_dir: Path, caplog):
    caplog.set_level("WARNING")
    emit_customer_event(
        customer_dir,
        event_type="customer.unknown_action",
        severity="notice",
        customer_slug="acme",
        actor="operator:alice",
    )
    assert (customer_dir / "audit_log.jsonl").is_file()
    assert any("unknown event_type" in rec.message for rec in caplog.records)


def test_read_returns_empty_when_no_file(tmp_path: Path):
    assert read_customer_events(tmp_path) == []


def test_read_returns_all_events(customer_dir: Path):
    for kind in ("customer.created", "customer.edited", "customer.edited"):
        emit_customer_event(
            customer_dir,
            event_type=kind,
            severity="notice",
            customer_slug="acme",
            actor="operator:alice",
        )
    events = read_customer_events(customer_dir)
    assert [e["event_type"] for e in events] == [
        "customer.created",
        "customer.edited",
        "customer.edited",
    ]


def test_read_filters_by_event_type(customer_dir: Path):
    emit_customer_event(customer_dir, event_type="customer.created", severity="notice",
                       customer_slug="acme", actor="operator:alice")
    emit_customer_event(customer_dir, event_type="customer.edited", severity="notice",
                       customer_slug="acme", actor="operator:alice")
    emit_customer_event(customer_dir, event_type="customer.edited", severity="notice",
                       customer_slug="acme", actor="operator:alice")
    edits = read_customer_events(customer_dir, event_type="customer.edited")
    assert len(edits) == 2
    assert all(e["event_type"] == "customer.edited" for e in edits)


def test_read_filters_by_since(customer_dir: Path):
    emit_customer_event(customer_dir, event_type="customer.created", severity="notice",
                       customer_slug="acme", actor="operator:alice")
    cutoff = datetime.now(timezone.utc) + timedelta(seconds=1)
    # Newer events are after the cutoff: this one should NOT be filtered out
    # if we read with since=epoch, but should be when since=cutoff.
    all_events = read_customer_events(customer_dir)
    assert len(all_events) == 1
    future_only = read_customer_events(customer_dir, since=cutoff)
    assert future_only == []


def test_read_skips_malformed_lines(customer_dir: Path, caplog):
    emit_customer_event(customer_dir, event_type="customer.created", severity="notice",
                       customer_slug="acme", actor="operator:alice")
    audit_path = customer_dir / "audit_log.jsonl"
    audit_path.open("a", encoding="utf-8").write("not-json\n")
    caplog.set_level("WARNING")
    events = read_customer_events(customer_dir)
    assert len(events) == 1  # only the valid line
    assert any("malformed line" in rec.message for rec in caplog.records)
