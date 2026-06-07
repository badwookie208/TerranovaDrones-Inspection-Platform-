"""Tests for PR δ of the audit-log dashboard arc — the
``audit_dashboard.query_run`` meta-audit event + the stale-tenant
warning.

Covers:
- :func:`tnv.audit_log.emit_platform_event` writes to the new
  fleet-scope path ``<repo_root>/.audit/audit_log.jsonl``.
- :func:`tnv.audit_log.read_platform_events` round-trips events.
- CLI `query` end-to-end emits exactly one
  ``audit_dashboard.query_run`` event with the correct payload
  shape.
- CLI `run <name>` end-to-end emits with ``query_name`` set to the
  saved query's name (not ``"_adhoc"``).
- Cross-tenant runs emit with ``tenant_id="_all"`` +
  ``cross_tenant=true`` + the operator slug.
- CSV format runs still emit (the meta-audit doesn't care about
  the operator-facing output format).
- Stale-tenant warning fires when the latest event is > 90 days
  old.
- Stale-tenant warning is suppressed for cross-tenant queries.
- Stale-tenant warning is suppressed for fresh (today) tenants.
- KNOWN_EVENT_TYPES + ``test_invariants`` drift-guard accept the
  new event.
- No `--no-audit` opt-out: re-running with no opt-out flag still
  emits.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tnv.audit_dashboard.cli import cli
from tnv.audit_log import (
    KNOWN_EVENT_TYPES, emit_platform_event, read_platform_events,
)


def _evt(**kw) -> dict:
    base = {
        "schema_version": 1,
        "timestamp_utc": "2026-06-07T12:00:00+00:00",
        "event_type": "pipeline.run_completed",
        "severity": "info",
        "tenant_id": "acme",
        "site_id": "x",
        "mission_id": "y",
        "domain": "solar",
        "actor": "tnv.detect.run",
        "details": {},
    }
    base.update(kw)
    return base


def _make_site(
    repo_root: Path, *, short_id: str, tenant_id: str, events: list[dict],
) -> None:
    site = repo_root / "sites" / short_id
    (site / "analysis").mkdir(parents=True, exist_ok=True)
    (site / "site.toml").write_text(
        f'[detect]\ntenant_id = "{tenant_id}"\n'
        f'site_id = "{short_id}"\nmission_id = "m"\n'
        'source_type = "rjpeg_frame"\n',
        encoding="utf-8",
    )
    with open(site / "analysis" / "audit_log.jsonl", "w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")


def _read_meta(repo_root: Path) -> list[dict]:
    return read_platform_events(
        repo_root, event_type="audit_dashboard.query_run",
    )


# --------------------------------------------------------------------------- #
# Drift-guards                                                                 #
# --------------------------------------------------------------------------- #


def test_event_type_registered():
    """PR δ adds the 38th audit event type. The frozenset drift-
    guard in test_invariants.py is the canonical guard; this is
    belt-and-braces."""
    assert "audit_dashboard.query_run" in KNOWN_EVENT_TYPES


# --------------------------------------------------------------------------- #
# emit_platform_event + read_platform_events                                   #
# --------------------------------------------------------------------------- #


def test_emit_platform_event_writes_to_fleet_scope_path(tmp_path):
    """Q1 resolution: the new fleet-scope audit log lives at
    `<repo_root>/.audit/audit_log.jsonl`."""
    emit_platform_event(
        tmp_path,
        event_type="audit_dashboard.query_run",
        severity="info",
        actor="tnv.audit_dashboard.cli",
        tenant_id="acme",
        details={"query_name": "_adhoc"},
    )
    expected = tmp_path / ".audit" / "audit_log.jsonl"
    assert expected.is_file()
    lines = expected.read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[0])
    assert event["event_type"] == "audit_dashboard.query_run"
    assert event["tenant_id"] == "acme"
    assert event["site_id"] == ""
    assert event["mission_id"] == ""
    assert event["domain"] == "platform"
    assert event["details"]["query_name"] == "_adhoc"


def test_emit_platform_event_appends_across_calls(tmp_path):
    for i in range(3):
        emit_platform_event(
            tmp_path,
            event_type="audit_dashboard.query_run",
            severity="info",
            actor="x",
            tenant_id="acme",
            details={"i": i},
        )
    events = read_platform_events(tmp_path)
    assert len(events) == 3
    assert [e["details"]["i"] for e in events] == [0, 1, 2]


def test_emit_platform_event_never_raises_on_unwritable_path(tmp_path, caplog):
    """Best-effort posture mirrors emit() / emit_customer_event() —
    callers cannot rely on this to surface IO errors."""
    # Make the .audit/ path a file so mkdir conflicts.
    blocker = tmp_path / ".audit"
    blocker.write_text("blocking", encoding="utf-8")
    # Must not raise.
    emit_platform_event(
        tmp_path,
        event_type="audit_dashboard.query_run",
        severity="info",
        actor="x",
        tenant_id="acme",
    )


def test_read_platform_events_returns_empty_when_log_missing(tmp_path):
    assert read_platform_events(tmp_path) == []


# --------------------------------------------------------------------------- #
# CLI end-to-end: emit fires + payload shape                                   #
# --------------------------------------------------------------------------- #


_EXPECTED_PAYLOAD_KEYS = {
    "query_name", "event_type_filter", "domain_filter",
    "severity_min_filter", "since_filter", "details_filters",
    "cross_tenant", "tenant_filter", "operator", "output_format",
    "result_count", "sites_walked", "sites_with_audit_log",
    "tenant_mismatch_skipped",
}


def test_cli_query_emits_meta_audit_once(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[_evt(event_type="detection.emitted")])
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--tenant", "acme",
        "--event-type", "detection.emitted",
    ])
    capsys.readouterr()  # discard the operator-facing JSON
    assert rc == 0
    meta = _read_meta(tmp_path)
    assert len(meta) == 1
    payload = meta[0]["details"]
    assert set(payload.keys()) == _EXPECTED_PAYLOAD_KEYS
    assert payload["query_name"] == "_adhoc"
    assert payload["event_type_filter"] == "detection.emitted"
    assert payload["cross_tenant"] is False
    assert payload["tenant_filter"] == "acme"
    assert payload["operator"] == ""  # not required on single-tenant
    assert payload["result_count"] == 1
    assert payload["output_format"] == "json"
    assert meta[0]["tenant_id"] == "acme"


def test_cli_run_emits_with_saved_query_name(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "audit_queries.toml").write_text(
        '[queries.sweep]\nevent_type = "pipeline.run_completed"\n',
        encoding="utf-8",
    )
    rc = cli([
        "run", "sweep",
        "--repo-root", str(tmp_path), "--tenant", "acme",
    ])
    capsys.readouterr()
    assert rc == 0
    meta = _read_meta(tmp_path)
    assert len(meta) == 1
    assert meta[0]["details"]["query_name"] == "sweep"


def test_cli_cross_tenant_emit_uses_all_sentinel(tmp_path, capsys):
    """Q1 + Q2: cross-tenant runs land with tenant_id=`_all`; the
    operator slug is captured in the payload."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt(tenant_id="acme")])
    _make_site(tmp_path, short_id="rival-2026-06-02",
               tenant_id="rival", events=[_evt(tenant_id="rival")])
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--cross-tenant", "--operator", "compliance-alice",
    ])
    capsys.readouterr()
    assert rc == 0
    meta = _read_meta(tmp_path)
    assert len(meta) == 1
    assert meta[0]["tenant_id"] == "_all"
    assert meta[0]["details"]["cross_tenant"] is True
    assert meta[0]["details"]["tenant_filter"] == "_all"
    assert meta[0]["details"]["operator"] == "compliance-alice"


def test_cli_csv_format_still_emits_meta_audit(tmp_path, capsys):
    """CSV runs are operator-facing but the meta-audit is
    output-format-agnostic. The compliance loop closes the same
    way regardless of how the operator chose to display the result."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--tenant", "acme",
        "--format", "csv",
    ])
    capsys.readouterr()
    assert rc == 0
    meta = _read_meta(tmp_path)
    assert len(meta) == 1
    assert meta[0]["details"]["output_format"] == "csv"


def test_cli_details_filter_captured_in_meta_audit(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[_evt(details={"blocked": True})])
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--tenant", "acme",
        "--details.blocked", "true",
    ])
    capsys.readouterr()
    assert rc == 0
    meta = _read_meta(tmp_path)
    assert meta[0]["details"]["details_filters"] == {"blocked": "true"}


def test_cli_no_no_audit_opt_out(tmp_path, capsys):
    """Q2 resolution: there is no --no-audit flag. argparse rejects
    it with exit 2 (unknown argument)."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    with pytest.raises(SystemExit) as excinfo:
        cli([
            "query", "--repo-root", str(tmp_path),
            "--tenant", "acme", "--no-audit",
        ])
    assert excinfo.value.code == 2


def test_cli_failed_validation_does_not_emit(tmp_path, capsys):
    """No tenant + no --cross-tenant fails fast before the walker
    runs; nothing to meta-audit."""
    rc = cli(["query", "--repo-root", str(tmp_path)])
    assert rc == 2
    assert _read_meta(tmp_path) == []


# --------------------------------------------------------------------------- #
# Stale-tenant warning                                                         #
# --------------------------------------------------------------------------- #


def test_stale_tenant_warning_fires_when_latest_event_old(tmp_path, capsys):
    """A tenant whose audit log hasn't been touched in > 90 days
    triggers the CLI warning. Operators spot abandoned sites in
    fleet review without having to inspect timestamps by hand."""
    old_ts = (datetime.now(timezone.utc) - timedelta(days=120)).isoformat()
    _make_site(tmp_path, short_id="dormant-tenant-site",
               tenant_id="dormant",
               events=[_evt(tenant_id="dormant", timestamp_utc=old_ts)])
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--tenant", "dormant",
    ])
    err = capsys.readouterr().err
    assert rc == 0
    assert "no audit-log activity in the last" in err
    assert "dormant" in err


def test_stale_tenant_warning_silent_for_fresh_tenant(tmp_path, capsys):
    fresh_ts = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    _make_site(tmp_path, short_id="active-site", tenant_id="active",
               events=[_evt(tenant_id="active", timestamp_utc=fresh_ts)])
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--tenant", "active",
    ])
    err = capsys.readouterr().err
    assert rc == 0
    assert "no audit-log activity" not in err


def test_stale_tenant_warning_silent_for_cross_tenant(tmp_path, capsys):
    """Cross-tenant staleness is per-tenant; the single-tenant
    warning would over-flag against a fleet of mixed-activity
    tenants. Suppress for --cross-tenant runs."""
    old_ts = (datetime.now(timezone.utc) - timedelta(days=200)).isoformat()
    _make_site(tmp_path, short_id="dormant-site", tenant_id="dormant",
               events=[_evt(tenant_id="dormant", timestamp_utc=old_ts)])
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--cross-tenant", "--operator", "alice",
    ])
    err = capsys.readouterr().err
    assert rc == 0
    assert "no audit-log activity" not in err


def test_stale_tenant_warning_silent_when_no_events(tmp_path, capsys):
    """A brand-new tenant with no audit-log events on disk yields
    no walker output; the stale warning has nothing to compare
    against and stays silent (warning about a noop would be
    misleading)."""
    _make_site(tmp_path, short_id="empty-tenant", tenant_id="emptyt",
               events=[])
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--tenant", "emptyt",
    ])
    err = capsys.readouterr().err
    assert rc == 0
    assert "no audit-log activity" not in err
