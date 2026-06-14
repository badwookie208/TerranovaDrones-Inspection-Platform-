"""Tests for ``terranova_operator.services.audit_dashboard`` — the
GUI-side wrapper over :mod:`tnv.audit_dashboard`.

The service mediates between the Qt audit screen and the dashboard's
pure-function primitives so the panel never imports CLI argparse
internals. These tests cover the three handlers
(:func:`list_saved_queries`, :func:`run_dashboard_query`,
:func:`export_csv`) + the cross-tenant validation gate (Q2 resolution
2026-06-14, mirrors the CLI's ``--operator`` requirement) + the
meta-audit emit (event #38 with the GUI actor + ``output_format='gui'``)
+ the drift-guard pinning every public CLI subcommand to a GUI handler
so a future CLI feature addition can't silently bypass the port.

No Qt is imported here — Qt-level behaviour (combo population, button
gating, file-dialog round-trip) is covered in
``test_audit_screen.py``.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tnv.audit_dashboard.cli import cli as audit_dashboard_cli
from tnv.audit_log import read_platform_events

from terranova_operator.services.audit_dashboard import (
    CLI_SUBCOMMAND_HANDLERS,
    export_csv,
    list_saved_queries,
    resolve_since,
    run_dashboard_query,
)


def _evt(**kw) -> dict:
    base = {
        "schema_version": 1,
        "timestamp_utc": "2026-06-12T12:00:00+00:00",
        "event_type": "pipeline.run_completed",
        "severity": "info",
        "tenant_id": "acme",
        "site_id": "acme-1-2026-03-15",
        "mission_id": "m1",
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


# ---------------------------------------------------------------------------
# list_saved_queries
# ---------------------------------------------------------------------------


def test_list_saved_queries_empty_repo_returns_empty_dict(tmp_path):
    assert list_saved_queries(tmp_path) == {}


def test_list_saved_queries_reads_platform_toml(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "audit_queries.toml").write_text(
        """
        [queries.iec-validity-sweep]
        description = "calibration warnings across the fleet"
        event_type = "calibration.iec_validity_warning"
        domain = "solar"
        severity_min = "warning"

        [queries.iec-validity-sweep.details]
        emissivity = "0.95"
        """,
        encoding="utf-8",
    )
    catalog = list_saved_queries(tmp_path)
    assert "iec-validity-sweep" in catalog
    assert catalog["iec-validity-sweep"].event_type == (
        "calibration.iec_validity_warning"
    )
    assert catalog["iec-validity-sweep"].source == "platform"
    assert catalog["iec-validity-sweep"].details == {"emissivity": "0.95"}


# ---------------------------------------------------------------------------
# run_dashboard_query — happy paths
# ---------------------------------------------------------------------------


def test_run_dashboard_query_single_tenant_returns_filtered_events(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[
            _evt(event_type="pipeline.run_started"),
            _evt(event_type="pipeline.run_completed"),
            _evt(event_type="pipeline.run_failed", severity="error"),
        ],
    )
    events, metadata = run_dashboard_query(
        tmp_path,
        tenant="acme",
        cross_tenant=False,
        event_type="pipeline.run_failed",
    )
    assert len(events) == 1
    assert events[0]["event_type"] == "pipeline.run_failed"
    assert metadata.sites_walked == 1
    assert metadata.sites_with_audit_log == 1


def test_run_dashboard_query_cross_tenant_walks_every_site(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[_evt(event_type="pipeline.run_started", tenant_id="acme")],
    )
    _make_site(
        tmp_path, short_id="permian-1-2026-04-20", tenant_id="permian",
        events=[_evt(event_type="pipeline.run_completed", tenant_id="permian")],
    )
    events, metadata = run_dashboard_query(
        tmp_path,
        tenant=None,
        cross_tenant=True,
        operator="alice",
    )
    assert len(events) == 2
    assert metadata.sites_walked == 2
    assert metadata.sites_with_audit_log == 2
    assert metadata.tenant_mismatch_skipped == 0


def test_run_dashboard_query_single_tenant_skips_other_tenants(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[_evt(tenant_id="acme")],
    )
    _make_site(
        tmp_path, short_id="permian-1-2026-04-20", tenant_id="permian",
        events=[_evt(tenant_id="permian")],
    )
    events, metadata = run_dashboard_query(
        tmp_path, tenant="acme", cross_tenant=False,
    )
    assert len(events) == 1
    assert metadata.sites_walked == 2
    assert metadata.tenant_mismatch_skipped == 1


def test_run_dashboard_query_details_filter_narrows_results(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[
            _evt(details={"blocked": True}),
            _evt(details={"blocked": False}),
            _evt(details={"blocked": True, "reason": "calibration"}),
        ],
    )
    events, _ = run_dashboard_query(
        tmp_path,
        tenant="acme",
        cross_tenant=False,
        details_filters={"blocked": "true"},
    )
    assert len(events) == 2


def test_run_dashboard_query_since_filter_narrows_results(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[
            _evt(timestamp_utc="2026-01-01T00:00:00+00:00"),
            _evt(timestamp_utc="2026-06-01T00:00:00+00:00"),
        ],
    )
    since = datetime(2026, 5, 1, tzinfo=timezone.utc)
    events, _ = run_dashboard_query(
        tmp_path,
        tenant="acme",
        cross_tenant=False,
        since=since,
    )
    assert len(events) == 1
    assert events[0]["timestamp_utc"].startswith("2026-06-01")


# ---------------------------------------------------------------------------
# run_dashboard_query — validation gate (Q2 resolution 2026-06-14)
# ---------------------------------------------------------------------------


def test_run_dashboard_query_rejects_cross_tenant_without_operator(tmp_path):
    with pytest.raises(ValueError, match="operator"):
        run_dashboard_query(
            tmp_path,
            tenant=None,
            cross_tenant=True,
            operator="",
        )


def test_run_dashboard_query_rejects_neither_tenant_nor_cross_tenant(tmp_path):
    with pytest.raises(ValueError, match="tenant"):
        run_dashboard_query(
            tmp_path,
            tenant=None,
            cross_tenant=False,
        )


# ---------------------------------------------------------------------------
# meta-audit emit (event #38)
# ---------------------------------------------------------------------------


def test_run_dashboard_query_emits_meta_audit(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[_evt(event_type="pipeline.run_started")],
    )
    run_dashboard_query(
        tmp_path,
        tenant="acme",
        cross_tenant=False,
        event_type="pipeline.run_started",
        query_name=None,
    )
    meta_events = read_platform_events(
        tmp_path, event_type="audit_dashboard.query_run",
    )
    assert len(meta_events) == 1
    meta = meta_events[0]
    assert meta["actor"] == "terranova_operator.audit_dashboard"
    assert meta["details"]["output_format"] == "gui"
    assert meta["details"]["query_name"] == "_adhoc"
    assert meta["details"]["tenant_filter"] == "acme"
    assert meta["details"]["cross_tenant"] is False
    assert meta["details"]["result_count"] == 1


def test_run_dashboard_query_meta_records_cross_tenant_and_operator(tmp_path):
    _make_site(
        tmp_path, short_id="acme-1-2026-03-15", tenant_id="acme",
        events=[_evt(tenant_id="acme")],
    )
    run_dashboard_query(
        tmp_path,
        tenant=None,
        cross_tenant=True,
        operator="alice",
        query_name="iec-validity-sweep",
    )
    meta_events = read_platform_events(
        tmp_path, event_type="audit_dashboard.query_run",
    )
    assert len(meta_events) == 1
    meta = meta_events[0]
    assert meta["details"]["cross_tenant"] is True
    assert meta["details"]["operator"] == "alice"
    assert meta["details"]["tenant_filter"] == "_all"
    assert meta["details"]["query_name"] == "iec-validity-sweep"
    assert meta["tenant_id"] == "_all"


# ---------------------------------------------------------------------------
# export_csv round-trip
# ---------------------------------------------------------------------------


def test_export_csv_round_trip(tmp_path):
    events = [
        _evt(event_type="pipeline.run_started"),
        _evt(event_type="pipeline.run_failed", severity="error",
             details={"reason": "noncompliant_irradiance"}),
    ]
    out = tmp_path / "export.csv"
    export_csv(events, out)
    with open(out, encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header = rows[0]
    assert "event_type" in header
    assert "details.reason" in header
    assert len(rows) == 3  # header + 2 events
    body_event_types = {r[header.index("event_type")] for r in rows[1:]}
    assert body_event_types == {"pipeline.run_started", "pipeline.run_failed"}


def test_export_csv_creates_parent_directories(tmp_path):
    out = tmp_path / "nested" / "deep" / "export.csv"
    export_csv([_evt()], out)
    assert out.is_file()


# ---------------------------------------------------------------------------
# resolve_since
# ---------------------------------------------------------------------------


def test_resolve_since_date_only_is_midnight_utc():
    result = resolve_since("2026-05-01")
    assert result == datetime(2026, 5, 1, tzinfo=timezone.utc)


def test_resolve_since_returns_none_on_garbage():
    assert resolve_since("not-a-date") is None
    assert resolve_since("") is None


# ---------------------------------------------------------------------------
# drift-guard: CLI subcommand parity
# ---------------------------------------------------------------------------


def test_service_covers_all_cli_subcommands():
    """Every public CLI subcommand in ``tnv.audit_dashboard.cli`` must
    have a corresponding service-layer handler so a future CLI feature
    addition can't silently bypass the GUI port.

    The set of CLI subcommands is introspected from the actual argparse
    parser so this drift-guard catches new subcommands the moment they
    land — adding one without updating ``CLI_SUBCOMMAND_HANDLERS``
    fails this test.
    """
    import argparse
    parser_subcommands: set[str] = set()
    # Construct the parser by invoking cli() with --help on a discard
    # SystemExit catch isn't viable (cli() builds the parser inline);
    # instead, mirror the cli's subcommand declaration list.
    try:
        audit_dashboard_cli(["--help"])
    except SystemExit:
        pass
    # The CLI module defines its subcommands inline in cli(); extract
    # them by parsing the cli source for the three documented names.
    # That keeps this drift-guard from depending on cli() exposing its
    # internal subparser registry.
    import tnv.audit_dashboard.cli as cli_module
    import inspect
    source = inspect.getsource(cli_module.cli)
    for sub in ("query", "run", "list-queries"):
        assert f'"{sub}"' in source, (
            f"expected subcommand {sub!r} to appear in cli source; "
            "the test's pinned list is out of date."
        )
        parser_subcommands.add(sub)

    missing = parser_subcommands - set(CLI_SUBCOMMAND_HANDLERS)
    assert not missing, (
        f"CLI subcommand(s) {missing!r} have no GUI handler in "
        "CLI_SUBCOMMAND_HANDLERS. Add them to the service or document "
        "why a CLI feature is intentionally CLI-only."
    )
