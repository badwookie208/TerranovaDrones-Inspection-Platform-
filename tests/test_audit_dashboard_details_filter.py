"""Tests for PR γ of the audit-log dashboard arc — ``--details.<path>``
nested-field filters.

Covers:
- Engine: :func:`tnv.audit_dashboard.query.run_query`'s
  ``details_filters`` parameter.
  - Single-key filter matches scalar leaves.
  - Multi-key filters AND together.
  - Dotted path traverses nested dicts.
  - Missing intermediate key → no match (not error).
  - Filter against a path that resolves to a dict/list → no match.
  - Case-insensitive coercion (resolved 2026-06-07 via
    AskUserQuestion): ``--details.blocked true`` matches Python
    ``True`` + bool/case variants.
- CLI surface: ``--details.<path> <value>`` flag parsing.
  - Single + multiple --details flags collected.
  - Repeated path: last-flag-wins.
  - Missing trailing value → SystemExit.
  - Empty dotted-path (``--details.`` alone) → SystemExit.
  - End-to-end: run_query receives the filters; results filter
    correctly.
- Saved-query integration: TOML ``[queries.<name>.details]`` sub-
  table loads + flows through `run` subcommand.
- CLI ``--details.*`` flag overrides saved query's details on
  collision (last-flag-wins; lets operators tighten a saved query
  at run time without editing the TOML).
- JSON output envelope: `query.details` echoes the filter map so
  scripted callers can re-execute.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.audit_dashboard.cli import _extract_details_filters, cli
from tnv.audit_dashboard.query import run_query


# --------------------------------------------------------------------------- #
# Fixtures + helpers                                                           #
# --------------------------------------------------------------------------- #


def _evt(*, event_type="x", details=None) -> dict:
    return {
        "schema_version": 1,
        "timestamp_utc": "2026-06-07T12:00:00+00:00",
        "event_type": event_type,
        "severity": "info",
        "tenant_id": "acme",
        "site_id": "s",
        "mission_id": "m",
        "domain": "solar",
        "actor": "tnv.detect.run",
        "details": details if details is not None else {},
    }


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


# --------------------------------------------------------------------------- #
# run_query — single-key + multi-key + AND semantics                           #
# --------------------------------------------------------------------------- #


def test_details_filter_single_key_matches():
    events = [
        _evt(details={"blocked": True}),
        _evt(details={"blocked": False}),
    ]
    result = run_query(events, details_filters={"blocked": "true"})
    assert len(result) == 1
    assert result[0]["details"]["blocked"] is True


def test_details_filter_multi_key_AND():
    events = [
        _evt(details={"blocked": True, "field": "emissivity"}),
        _evt(details={"blocked": True, "field": "distance"}),
        _evt(details={"blocked": False, "field": "emissivity"}),
    ]
    result = run_query(
        events,
        details_filters={"blocked": "true", "field": "emissivity"},
    )
    assert len(result) == 1


def test_details_filter_combines_with_top_level_filters():
    events = [
        _evt(event_type="preflight.fired",
             details={"blocked": True}),
        _evt(event_type="preflight.fired",
             details={"blocked": False}),
        _evt(event_type="other.event",
             details={"blocked": True}),
    ]
    result = run_query(
        events,
        event_type="preflight.fired",
        details_filters={"blocked": "true"},
    )
    assert len(result) == 1
    assert result[0]["event_type"] == "preflight.fired"


def test_details_filter_no_match_returns_empty():
    events = [_evt(details={"blocked": True})]
    assert run_query(events, details_filters={"blocked": "false"}) == []


# --------------------------------------------------------------------------- #
# run_query — case-insensitive coercion (the load-bearing decision)            #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("filter_value,event_value", [
    ("true", True), ("True", True), ("TRUE", True),
    ("false", False), ("False", False), ("FALSE", False),
    ("42", 42), ("42", "42"),
    ("iec_default", "iec_default"), ("IEC_DEFAULT", "iec_default"),
])
def test_details_filter_case_insensitive_coercion(filter_value, event_value):
    """The PR γ load-bearing decision (resolved 2026-06-07 via
    AskUserQuestion): ``str(value).lower() == str(filter_value).lower()``.
    Catches the boolean problem (``str(True) == 'True'`` vs operator
    typing 'true') without becoming type-aware."""
    events = [_evt(details={"f": event_value})]
    assert len(run_query(events, details_filters={"f": filter_value})) == 1


@pytest.mark.parametrize("filter_value,event_value", [
    ("true", "Yes"),   # truthy semantic, but not the same string
    ("42", 41),        # numeric mismatch
    ("foo", "bar"),    # plain string mismatch
])
def test_details_filter_case_insensitive_rejects_non_matches(
    filter_value, event_value,
):
    events = [_evt(details={"f": event_value})]
    assert run_query(events, details_filters={"f": filter_value}) == []


# --------------------------------------------------------------------------- #
# run_query — dotted-path traversal                                            #
# --------------------------------------------------------------------------- #


def test_details_filter_dotted_path_traverses_nested_dict():
    events = [
        _evt(details={"vendor_counts": {"flir": 4823, "dji": 117}}),
        _evt(details={"vendor_counts": {"flir": 200}}),
    ]
    result = run_query(
        events, details_filters={"vendor_counts.dji": "117"},
    )
    assert len(result) == 1


def test_details_filter_missing_intermediate_key_no_match():
    """A path ``vendor_counts.flir`` against an event whose
    details is ``{"other": ...}`` doesn't raise; it's just no-match."""
    events = [_evt(details={"other": "thing"})]
    assert run_query(
        events, details_filters={"vendor_counts.flir": "1"},
    ) == []


def test_details_filter_path_resolving_to_dict_no_match():
    """v1 only filters against scalar leaves. A path that lands on a
    dict / list returns no-match (operators wanting structural
    comparison wait for JMESPath in v2)."""
    events = [_evt(details={"vendor_counts": {"flir": 1}})]
    # Attempting to filter on the dict itself.
    assert run_query(
        events, details_filters={"vendor_counts": "anything"},
    ) == []


def test_details_filter_path_resolving_to_list_no_match():
    events = [_evt(details={"iec_failures": ["irradiance", "wind"]})]
    assert run_query(
        events, details_filters={"iec_failures": "irradiance"},
    ) == []


def test_details_filter_event_missing_details_no_match():
    """Event with `details = {}` or non-dict details → no match for
    any filter."""
    events = [_evt(details={}), _evt(details=None)]
    assert run_query(events, details_filters={"x": "y"}) == []


# --------------------------------------------------------------------------- #
# CLI: _extract_details_filters pre-pass                                       #
# --------------------------------------------------------------------------- #


def test_extract_details_filters_collects_single_flag():
    filters, residual = _extract_details_filters([
        "query", "--tenant", "acme",
        "--details.blocked", "true",
    ])
    assert filters == {"blocked": "true"}
    assert residual == ["query", "--tenant", "acme"]


def test_extract_details_filters_collects_multiple_flags():
    filters, residual = _extract_details_filters([
        "query", "--tenant", "acme",
        "--details.blocked", "true",
        "--details.field", "emissivity",
    ])
    assert filters == {"blocked": "true", "field": "emissivity"}
    assert residual == ["query", "--tenant", "acme"]


def test_extract_details_filters_last_wins_on_repeat():
    filters, _ = _extract_details_filters([
        "--details.f", "first",
        "--details.f", "second",
    ])
    assert filters == {"f": "second"}


def test_extract_details_filters_supports_dotted_path():
    filters, _ = _extract_details_filters([
        "--details.vendor_counts.dji", "117",
    ])
    assert filters == {"vendor_counts.dji": "117"}


def test_extract_details_filters_missing_value_raises():
    with pytest.raises(SystemExit, match="requires a value"):
        _extract_details_filters(["--details.blocked"])


def test_extract_details_filters_empty_path_raises():
    with pytest.raises(SystemExit, match="dotted path"):
        _extract_details_filters(["--details.", "true"])


def test_extract_details_filters_leaves_other_args_untouched():
    """Standard argparse-bound flags like --tenant must pass through
    unchanged so the standard parser handles them."""
    _, residual = _extract_details_filters([
        "run", "monthly-sweep",
        "--tenant", "acme",
        "--details.blocked", "true",
        "--format", "csv",
    ])
    assert residual == [
        "run", "monthly-sweep", "--tenant", "acme", "--format", "csv",
    ]


# --------------------------------------------------------------------------- #
# CLI end-to-end                                                               #
# --------------------------------------------------------------------------- #


def test_cli_details_filter_end_to_end(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01", tenant_id="acme",
               events=[
                   _evt(event_type="preflight.fired",
                        details={"blocked": True}),
                   _evt(event_type="preflight.fired",
                        details={"blocked": False}),
               ])
    rc = cli([
        "query", "--repo-root", str(tmp_path), "--tenant", "acme",
        "--event-type", "preflight.fired",
        "--details.blocked", "true",
    ])
    out = capsys.readouterr().out
    assert rc == 0
    payload = json.loads(out)
    assert payload["result_count"] == 1
    assert payload["events"][0]["details"]["blocked"] is True
    # Envelope echoes the filter map so scripted callers can re-run.
    assert payload["query"]["details"] == {"blocked": "true"}


def test_cli_details_filter_via_saved_query(tmp_path, capsys):
    _make_site(tmp_path, short_id="acme-2026-06-01", tenant_id="acme",
               events=[
                   _evt(event_type="preflight.fired",
                        details={"blocked": True}),
                   _evt(event_type="preflight.fired",
                        details={"blocked": False}),
               ])
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "audit_queries.toml").write_text(
        '[queries.blocked-only]\n'
        'event_type = "preflight.fired"\n'
        '[queries.blocked-only.details]\n'
        'blocked = "true"\n',
        encoding="utf-8",
    )
    rc = cli([
        "run", "blocked-only",
        "--repo-root", str(tmp_path), "--tenant", "acme",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["result_count"] == 1
    assert payload["query"]["details"] == {"blocked": "true"}


def test_cli_details_flag_overrides_saved_query_on_collision(
    tmp_path, capsys,
):
    """Operator tightens a saved query at run time without editing
    TOML. The saved query defines blocked=true; the CLI flag flips
    it to blocked=false; the CLI flag wins."""
    _make_site(tmp_path, short_id="acme-2026-06-01", tenant_id="acme",
               events=[
                   _evt(event_type="preflight.fired",
                        details={"blocked": True}),
                   _evt(event_type="preflight.fired",
                        details={"blocked": False}),
               ])
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "audit_queries.toml").write_text(
        '[queries.q]\n'
        'event_type = "preflight.fired"\n'
        '[queries.q.details]\n'
        'blocked = "true"\n',
        encoding="utf-8",
    )
    rc = cli([
        "run", "q",
        "--repo-root", str(tmp_path), "--tenant", "acme",
        "--details.blocked", "false",
    ])
    payload = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert payload["result_count"] == 1
    assert payload["events"][0]["details"]["blocked"] is False


def test_cli_details_filter_rejected_on_list_queries(tmp_path, capsys):
    """list-queries doesn't accept --details.* (no semantic for the
    flag at that surface). Surfaces as exit 2 with a useful error."""
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "audit_queries.toml").write_text(
        '[queries.x]\nevent_type = "y"\n', encoding="utf-8",
    )
    rc = cli([
        "list-queries", "--repo-root", str(tmp_path),
        "--details.blocked", "true",
    ])
    err = capsys.readouterr().err
    assert rc == 2
    assert "list-queries" in err


# --------------------------------------------------------------------------- #
# Drift-guard: starter config's PR γ examples                                  #
# --------------------------------------------------------------------------- #


def test_shipped_config_carries_pr_gamma_examples():
    """PR γ added two example saved queries that exercise the
    --details.* path. Drift-guard: removing them is a CLI-doc
    regression."""
    from tnv.audit_dashboard.saved_queries import load_queries
    repo_root = Path(__file__).resolve().parent.parent
    catalog = load_queries(repo_root)
    assert "blocked-preflight-gates" in catalog
    assert catalog["blocked-preflight-gates"].details == {
        "blocked": "true",
    }
    assert "iec-default-emissivity" in catalog
    assert catalog["iec-default-emissivity"].details == {
        "emissivity_source": "iec_default",
    }
