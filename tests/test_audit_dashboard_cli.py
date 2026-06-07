"""Tests for ``tnv.audit_dashboard.cli``.

Covers:
- ``--tenant`` / ``--cross-tenant`` mutex enforcement.
- ``--cross-tenant`` requires ``--operator <slug>``.
- ``--since`` parse error → exit 2 with a useful message.
- End-to-end: build a fixture repo, run query, parse JSON output.
- ``--out`` writes to disk + creates parent dirs.
- JSON output shape stability (query / result_count / events /
  metadata keys present, with cross_tenant + tenant echoed).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.audit_dashboard.cli import cli


def _make_site(
    repo_root: Path, *, short_id: str, tenant_id: str,
    events: list[dict],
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


# --------------------------------------------------------------------------- #
# Argument validation                                                          #
# --------------------------------------------------------------------------- #


def test_cli_requires_tenant_or_cross_tenant(tmp_path, capsys):
    rc = cli(["query", "--repo-root", str(tmp_path)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--tenant" in err and "--cross-tenant" in err


def test_cli_cross_tenant_requires_operator(tmp_path, capsys):
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--cross-tenant",
    ])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--operator" in err


def test_cli_cross_tenant_with_blank_operator_rejected(tmp_path, capsys):
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--cross-tenant", "--operator", "   ",
    ])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--operator" in err


def test_cli_unparseable_since_returns_2(tmp_path, capsys):
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--tenant", "acme", "--since", "not-a-date",
    ])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--since" in err


# --------------------------------------------------------------------------- #
# End-to-end: stdout                                                           #
# --------------------------------------------------------------------------- #


def _run_capture(argv: list[str], capsys) -> dict:
    rc = cli(argv)
    out = capsys.readouterr().out
    assert rc == 0, f"cli exited {rc}; stdout={out!r}"
    return json.loads(out)


def test_cli_end_to_end_single_tenant(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[_evt(event_type="detection.emitted"),
                       _evt(event_type="pipeline.run_completed")])
    _make_site(tmp_path, short_id="rival-2026-06-02",
               tenant_id="rival",
               events=[_evt(event_type="detection.emitted")])

    payload = _run_capture(
        ["query", "--repo-root", str(tmp_path), "--tenant", "acme"],
        capsys,
    )

    # acme has 2 events; rival's site is filtered out.
    assert payload["result_count"] == 2
    assert payload["metadata"]["tenant_mismatch_skipped"] == 1
    assert payload["metadata"]["sites_walked"] == 2
    assert payload["metadata"]["sites_with_audit_log"] == 1
    assert payload["metadata"]["cross_tenant"] is False
    assert payload["metadata"]["tenant"] == "acme"


def test_cli_end_to_end_cross_tenant_requires_operator_then_passes(
    tmp_path, capsys,
):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    _make_site(tmp_path, short_id="rival-2026-06-02",
               tenant_id="rival", events=[_evt(tenant_id="rival")])

    payload = _run_capture(
        ["query", "--repo-root", str(tmp_path),
         "--cross-tenant", "--operator", "compliance-alice"],
        capsys,
    )
    assert payload["result_count"] == 2
    assert payload["metadata"]["cross_tenant"] is True
    assert payload["metadata"]["tenant"] is None
    assert payload["metadata"]["tenant_mismatch_skipped"] == 0


def test_cli_end_to_end_with_event_type_filter(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[
                   _evt(event_type="detection.emitted"),
                   _evt(event_type="pipeline.run_completed"),
               ])

    payload = _run_capture(
        ["query", "--repo-root", str(tmp_path), "--tenant", "acme",
         "--event-type", "detection.emitted"],
        capsys,
    )
    assert payload["result_count"] == 1
    assert payload["events"][0]["event_type"] == "detection.emitted"
    assert payload["query"]["event_type"] == "detection.emitted"


def test_cli_end_to_end_with_since_filter(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[
                   _evt(timestamp_utc="2026-05-01T10:00:00+00:00"),
                   _evt(timestamp_utc="2026-06-10T10:00:00+00:00"),
               ])

    payload = _run_capture(
        ["query", "--repo-root", str(tmp_path), "--tenant", "acme",
         "--since", "2026-06-01"],
        capsys,
    )
    assert payload["result_count"] == 1
    assert payload["events"][0]["timestamp_utc"] == "2026-06-10T10:00:00+00:00"
    assert payload["query"]["since"] == "2026-06-01"


def test_cli_zero_results_still_writes_metadata(tmp_path, capsys):
    """Empty result set must still produce a parseable payload with
    metadata + query echo so scripted callers don't have to
    conditionally handle the empty case."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])

    payload = _run_capture(
        ["query", "--repo-root", str(tmp_path), "--tenant", "acme",
         "--event-type", "nonexistent.event"],
        capsys,
    )
    assert payload["result_count"] == 0
    assert payload["events"] == []
    assert "metadata" in payload
    assert "query" in payload


# --------------------------------------------------------------------------- #
# --out file output                                                            #
# --------------------------------------------------------------------------- #


def test_cli_out_writes_json_to_disk(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    out = tmp_path / "reports" / "out.json"

    rc = cli(["query", "--repo-root", str(tmp_path),
              "--tenant", "acme", "--out", str(out)])
    assert rc == 0
    assert out.is_file()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["result_count"] == 1
    # When --out is used, stdout is silent.
    assert capsys.readouterr().out == ""


def test_cli_out_creates_parent_dirs(tmp_path):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    out = tmp_path / "deep" / "nested" / "audit.json"

    rc = cli(["query", "--repo-root", str(tmp_path),
              "--tenant", "acme", "--out", str(out)])
    assert rc == 0
    assert out.is_file()


# --------------------------------------------------------------------------- #
# Output shape stability                                                       #
# --------------------------------------------------------------------------- #


def test_cli_output_shape_has_required_top_level_keys(tmp_path, capsys):
    """Drift guard: scripted consumers + the (PR γ.5 of camera-cal)
    drift-guard pattern key on the top-level shape."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    payload = _run_capture(
        ["query", "--repo-root", str(tmp_path), "--tenant", "acme"],
        capsys,
    )
    assert set(payload.keys()) == {"query", "result_count", "events", "metadata"}
    expected_metadata_keys = {
        "sites_walked", "sites_with_audit_log",
        "tenant_mismatch_skipped",
        "site_toml_missing", "site_toml_unreadable",
        "cross_tenant", "tenant",
    }
    assert set(payload["metadata"].keys()) == expected_metadata_keys


def test_cli_unknown_subcommand_errors():
    """argparse rejects an unknown subcommand with exit code 2."""
    with pytest.raises(SystemExit) as excinfo:
        cli(["nope"])
    assert excinfo.value.code == 2


# --------------------------------------------------------------------------- #
# --format csv                                                                 #
# --------------------------------------------------------------------------- #


def test_cli_csv_format_writes_csv_to_stdout(tmp_path, capsys):
    """End-to-end CSV path: walk the fixture, filter, write CSV
    rows. The JSON envelope is intentionally absent in CSV mode."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[
                   _evt(event_type="a", details={"k": "v1"}),
                   _evt(event_type="b", details={"k": "v2"}),
               ])
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--tenant", "acme", "--format", "csv",
    ])
    out = capsys.readouterr().out
    assert rc == 0
    # CSV does not carry the JSON {query, metadata, events} envelope.
    assert "result_count" not in out
    assert "metadata" not in out
    assert "timestamp_utc,event_type" in out.splitlines()[0]


def test_cli_csv_format_with_out_writes_disk(tmp_path):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme", events=[_evt()])
    out = tmp_path / "result.csv"
    rc = cli([
        "query", "--repo-root", str(tmp_path),
        "--tenant", "acme", "--format", "csv",
        "--out", str(out),
    ])
    assert rc == 0
    assert out.is_file()
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2  # header + 1 data row


# --------------------------------------------------------------------------- #
# `run` saved-query subcommand                                                 #
# --------------------------------------------------------------------------- #


def _seed_platform_config(repo_root: Path, body: str) -> None:
    (repo_root / "config").mkdir(parents=True, exist_ok=True)
    (repo_root / "config" / "audit_queries.toml").write_text(
        body, encoding="utf-8",
    )


def test_cli_run_executes_saved_query(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[
                   _evt(event_type="detection.emitted"),
                   _evt(event_type="pipeline.run_completed"),
               ])
    _seed_platform_config(tmp_path, (
        '[queries.detect-sweep]\n'
        'event_type = "detection.emitted"\n'
    ))
    rc = cli([
        "run", "detect-sweep",
        "--repo-root", str(tmp_path), "--tenant", "acme",
    ])
    out = capsys.readouterr().out
    assert rc == 0
    payload = json.loads(out)
    assert payload["result_count"] == 1
    assert payload["query"]["name"] == "detect-sweep"
    assert payload["query"]["event_type"] == "detection.emitted"


def test_cli_run_unknown_query_returns_2(tmp_path, capsys):
    _seed_platform_config(tmp_path, '[queries.x]\nevent_type = "y"\n')
    rc = cli([
        "run", "missing",
        "--repo-root", str(tmp_path), "--tenant", "acme",
    ])
    assert rc == 2
    assert "not found" in capsys.readouterr().err


def test_cli_run_customer_shadow_uses_customer_definition(tmp_path, capsys):
    """Platform + customer both define `sweep`; --customer slug selects
    the customer's stricter filter, then runs it."""
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[
                   _evt(severity="warning"),
                   _evt(severity="error"),
                   _evt(severity="info"),
               ])
    _seed_platform_config(tmp_path, (
        '[queries.sweep]\nseverity_min = "warning"\n'
    ))
    cust = tmp_path / "customers" / "acme"
    cust.mkdir(parents=True, exist_ok=True)
    (cust / "audit_queries.toml").write_text(
        '[queries.sweep]\nseverity_min = "error"\n', encoding="utf-8",
    )
    rc = cli([
        "run", "sweep",
        "--repo-root", str(tmp_path), "--tenant", "acme",
        "--customer", "acme",
    ])
    out = capsys.readouterr().out
    assert rc == 0
    payload = json.loads(out)
    # Customer's stricter severity filter applied → only the error event.
    assert payload["result_count"] == 1
    assert payload["events"][0]["severity"] == "error"


def test_cli_run_with_csv_format(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01",
               tenant_id="acme",
               events=[_evt(event_type="detection.emitted")])
    _seed_platform_config(tmp_path, (
        '[queries.detect-sweep]\n'
        'event_type = "detection.emitted"\n'
    ))
    rc = cli([
        "run", "detect-sweep",
        "--repo-root", str(tmp_path), "--tenant", "acme",
        "--format", "csv",
    ])
    out = capsys.readouterr().out
    assert rc == 0
    assert "timestamp_utc,event_type" in out.splitlines()[0]


def test_cli_run_requires_tenant_or_cross_tenant(tmp_path, capsys):
    _seed_platform_config(tmp_path, '[queries.x]\nevent_type = "y"\n')
    rc = cli([
        "run", "x", "--repo-root", str(tmp_path),
    ])
    assert rc == 2


# --------------------------------------------------------------------------- #
# `list-queries` subcommand                                                    #
# --------------------------------------------------------------------------- #


def test_cli_list_queries_empty_catalog(tmp_path, capsys):
    rc = cli(["list-queries", "--repo-root", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0
    assert "no saved queries found" in out


def test_cli_list_queries_prints_catalog(tmp_path, capsys):
    _seed_platform_config(tmp_path, (
        '[queries.a]\n'
        'description = "first"\n'
        'event_type = "detection.emitted"\n'
        '[queries.b]\n'
        'description = "second"\n'
        'severity_min = "warning"\n'
    ))
    rc = cli(["list-queries", "--repo-root", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0
    # Sorted output: `a` then `b`.
    assert out.index("a  [platform]") < out.index("b  [platform]")
    assert "event_type     detection.emitted" in out
    assert "severity_min   warning" in out


def test_cli_list_queries_shows_customer_shadow_marker(tmp_path, capsys):
    _seed_platform_config(tmp_path, (
        '[queries.shared]\nevent_type = "x"\n'
    ))
    cust = tmp_path / "customers" / "acme"
    cust.mkdir(parents=True, exist_ok=True)
    (cust / "audit_queries.toml").write_text(
        '[queries.shared]\nevent_type = "y"\n', encoding="utf-8",
    )
    rc = cli([
        "list-queries", "--repo-root", str(tmp_path), "--customer", "acme",
    ])
    out = capsys.readouterr().out
    assert rc == 0
    assert "shared  [customer:acme]" in out
