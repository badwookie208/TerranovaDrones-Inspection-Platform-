"""Tests for ``tnv.audit_dashboard.saved_queries``.

Covers:
- Loader returns ``{}`` when neither file exists.
- Loader returns ``{}`` for malformed TOML + logs a warning.
- Platform-level queries load alone.
- Customer-level queries load alone (no platform file present).
- Both layers load; customer entries shadow platform entries on
  name collision (resolved 2026-06-07 via AskUserQuestion — customer
  wins).
- Source attribution (``platform`` vs ``customer:<slug>``) populates
  per entry.
- Type coercion (``severity_min`` written as an int in malformed
  config doesn't crash the loader).
- Details sub-table loads as a flat dict (forward-compat for PR γ).
- Bogus shapes (non-table query entry, missing `[queries]` block)
  degrade silently.
- The shipped ``config/audit_queries.toml`` parses without warnings.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pytest

from tnv.audit_dashboard.saved_queries import (
    SavedQuery, _build_saved_query, load_queries,
)


_PLATFORM_TOML = """\
[queries.iec-validity-sweep]
description = "Surface IEC validity warnings."
event_type = "calibration.iec_validity_warning"
severity_min = "warning"

[queries.shadowed-by-customer]
description = "Platform default."
event_type = "pipeline.run_completed"
severity_min = "info"
"""

_CUSTOMER_TOML = """\
[queries.shadowed-by-customer]
description = "Customer override — tighter severity."
event_type = "pipeline.run_completed"
severity_min = "error"

[queries.customer-only]
description = "Custom to this customer."
domain = "solar"
"""


def _write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


# --------------------------------------------------------------------------- #
# Empty / degrade paths                                                        #
# --------------------------------------------------------------------------- #


def test_load_queries_returns_empty_when_no_files(tmp_path):
    assert load_queries(tmp_path) == {}
    assert load_queries(tmp_path, customer_slug="acme") == {}


def test_load_queries_handles_malformed_platform_toml(tmp_path, caplog):
    _write(tmp_path / "config" / "audit_queries.toml", "[queries\nbroken")
    with caplog.at_level(logging.WARNING):
        catalog = load_queries(tmp_path)
    assert catalog == {}
    assert any(
        "could not read" in r.message for r in caplog.records
    )


def test_load_queries_ignores_file_without_queries_block(tmp_path):
    """A TOML file with no top-level [queries] table loads as empty
    — the platform's existing config conventions don't pollute the
    catalog."""
    _write(
        tmp_path / "config" / "audit_queries.toml",
        '[unrelated]\nfoo = "bar"\n',
    )
    assert load_queries(tmp_path) == {}


def test_load_queries_skips_non_table_query_entries(tmp_path, caplog):
    _write(
        tmp_path / "config" / "audit_queries.toml",
        '[queries]\nbogus = "string-not-table"\n'
        '[queries.real]\nevent_type = "detection.emitted"\n',
    )
    with caplog.at_level(logging.WARNING):
        catalog = load_queries(tmp_path)
    assert "real" in catalog
    assert "bogus" not in catalog


# --------------------------------------------------------------------------- #
# Platform / customer / shadow                                                 #
# --------------------------------------------------------------------------- #


def test_load_queries_platform_only(tmp_path):
    _write(tmp_path / "config" / "audit_queries.toml", _PLATFORM_TOML)
    catalog = load_queries(tmp_path)
    assert set(catalog) == {"iec-validity-sweep", "shadowed-by-customer"}
    q = catalog["iec-validity-sweep"]
    assert q.event_type == "calibration.iec_validity_warning"
    assert q.severity_min == "warning"
    assert q.source == "platform"


def test_load_queries_customer_only(tmp_path):
    _write(
        tmp_path / "customers" / "acme" / "audit_queries.toml",
        _CUSTOMER_TOML,
    )
    catalog = load_queries(tmp_path, customer_slug="acme")
    assert set(catalog) == {"shadowed-by-customer", "customer-only"}
    assert catalog["customer-only"].source == "customer:acme"


def test_load_queries_customer_shadows_platform(tmp_path, caplog):
    """Resolved 2026-06-07 via AskUserQuestion: most-specific wins.
    The shadowed entry logs a warning naming both sources so the
    operator can spot the override."""
    _write(tmp_path / "config" / "audit_queries.toml", _PLATFORM_TOML)
    _write(
        tmp_path / "customers" / "acme" / "audit_queries.toml",
        _CUSTOMER_TOML,
    )

    with caplog.at_level(logging.WARNING):
        catalog = load_queries(tmp_path, customer_slug="acme")

    assert catalog["shadowed-by-customer"].source == "customer:acme"
    assert catalog["shadowed-by-customer"].severity_min == "error"
    assert catalog["iec-validity-sweep"].source == "platform"
    assert catalog["customer-only"].source == "customer:acme"
    # The warning records both sides of the shadow.
    shadow_msgs = [r.message for r in caplog.records if "shadowed by" in r.message]
    assert any("shadowed-by-customer" in m for m in shadow_msgs)
    assert any("customer:acme" in m for m in shadow_msgs)


def test_load_queries_customer_slug_none_skips_customer_layer(tmp_path):
    """Even with a customer-level file on disk, omitting customer_slug
    loads only the platform layer. Lets the same TOML files coexist
    without unintended cross-customer bleed."""
    _write(tmp_path / "config" / "audit_queries.toml", _PLATFORM_TOML)
    _write(
        tmp_path / "customers" / "acme" / "audit_queries.toml",
        _CUSTOMER_TOML,
    )
    catalog = load_queries(tmp_path, customer_slug=None)
    assert "customer-only" not in catalog
    assert catalog["shadowed-by-customer"].source == "platform"


# --------------------------------------------------------------------------- #
# Schema projection                                                            #
# --------------------------------------------------------------------------- #


def test_build_saved_query_projects_all_fields():
    raw = {
        "description": "desc",
        "event_type": "detection.emitted",
        "domain": "solar",
        "severity_min": "info",
        "since": "2026-05-01",
        "details": {"field": "emissivity"},
    }
    q = _build_saved_query("name", raw, source="platform")
    assert q.name == "name"
    assert q.event_type == "detection.emitted"
    assert q.details == {"field": "emissivity"}
    assert q.source == "platform"


def test_build_saved_query_empty_string_becomes_none():
    """Empty / whitespace strings normalise to None so the run engine
    treats them as "no filter" rather than "exact-match the empty
    string" (which would return zero results, surprising the
    operator)."""
    raw = {"event_type": "  ", "domain": "", "severity_min": None}
    q = _build_saved_query("x", raw, source="platform")
    assert q.event_type is None
    assert q.domain is None
    assert q.severity_min is None


def test_build_saved_query_coerces_non_string_values():
    """Hand-edited TOML with a numeric severity_min should load
    without crashing; the run engine's filter will reject the bogus
    value at run time with a clearer error than a loader traceback."""
    raw = {"severity_min": 42, "since": 2026}
    q = _build_saved_query("x", raw, source="platform")
    assert q.severity_min == "42"
    assert q.since == "2026"


def test_build_saved_query_handles_missing_optional_keys():
    q = _build_saved_query("bare", {}, source="platform")
    assert q.name == "bare"
    assert q.event_type is None
    assert q.details == {}


def test_build_saved_query_ignores_non_dict_details():
    """Forward-compat: a TOML quirk where details is mis-typed
    shouldn't crash; default to an empty dict."""
    q = _build_saved_query("x", {"details": "not-a-table"}, source="platform")
    assert q.details == {}


# --------------------------------------------------------------------------- #
# Drift-guard: shipped config parses cleanly                                   #
# --------------------------------------------------------------------------- #


def test_shipped_platform_audit_queries_toml_parses(caplog):
    """The starter ``config/audit_queries.toml`` shipped at PR β must
    load without warnings + must define the three canonical queries
    the memo + handoff prompt call out."""
    repo_root = Path(__file__).resolve().parent.parent
    with caplog.at_level(logging.WARNING):
        catalog = load_queries(repo_root)
    assert "iec-validity-sweep" in catalog
    assert "preflight-gate-fires" in catalog
    assert "recent-warnings" in catalog
    # No warnings from the loader (would indicate a schema regression).
    assert not [
        r for r in caplog.records
        if "audit_dashboard.saved_queries" in r.name
    ]
