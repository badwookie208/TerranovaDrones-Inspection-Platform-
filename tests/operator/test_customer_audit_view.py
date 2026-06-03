from __future__ import annotations

"""Tests for the customer-activity view-layer helpers.

Pure-Python — no Qt needed. The corresponding Qt-level tab population
test lives in ``test_customer_form_dialog.py`` (Activity tab section).
"""

from pathlib import Path

import pytest

from terranova_operator.services.customer_audit_view import (
    ActivityRow,
    _format_timestamp_local,
    _summarize_details,
    build_activity_rows,
)
from tnv.audit_log import emit_customer_event


def test_format_timestamp_parses_iso_utc():
    out = _format_timestamp_local("2026-06-03T18:45:00+00:00")
    # Output is local time, but length / shape is stable.
    assert len(out) == 16  # "YYYY-MM-DD HH:MM"
    assert out[4] == "-" and out[7] == "-" and out[10] == " " and out[13] == ":"


def test_format_timestamp_falls_back_on_garbage():
    assert _format_timestamp_local("not-a-date") == "not-a-date"
    assert _format_timestamp_local("") == ""


def test_format_timestamp_assumes_utc_when_naive():
    # Naive ISO string → treated as UTC, then converted to local.
    out = _format_timestamp_local("2026-06-03T18:45:00")
    assert len(out) == 16


def test_summary_for_customer_created():
    summary = _summarize_details(
        "customer.created", {"legal_name": "Acme Energy", "slug": "acme"}
    )
    assert "Acme Energy" in summary


def test_summary_for_customer_created_falls_back_to_slug():
    summary = _summarize_details("customer.created", {"slug": "acme"})
    assert "acme" in summary


def test_summary_for_customer_edited_lists_fields():
    summary = _summarize_details(
        "customer.edited",
        {"fields_changed": ["identity.legal_name", "portfolio.total_capacity_mw"]},
    )
    assert "identity.legal_name" in summary
    assert "portfolio.total_capacity_mw" in summary


def test_summary_for_customer_edited_truncates_long_lists():
    summary = _summarize_details(
        "customer.edited",
        {"fields_changed": [f"field.{i}" for i in range(10)]},
    )
    # Shows 4 fields + "(+6 more)"
    assert "+6 more" in summary
    assert summary.count("field.") == 4


def test_summary_for_customer_edited_no_changes():
    assert _summarize_details("customer.edited", {"fields_changed": []}) == "No fields changed"


def test_summary_for_customer_archived():
    summary = _summarize_details(
        "customer.archived", {"archived_to": ".archived-acme-20260603-181500"}
    )
    assert ".archived-acme-20260603-181500" in summary
    assert "Archived" in summary


def test_summary_unknown_event_type_returns_empty():
    assert _summarize_details("customer.unknown", {}) == ""


def test_summary_handles_non_dict_details():
    assert _summarize_details("customer.created", None) == ""  # type: ignore[arg-type]


def test_build_activity_rows_empty_when_no_log(tmp_path: Path):
    assert build_activity_rows(tmp_path) == []


def test_build_activity_rows_reverses_to_most_recent_first(tmp_path: Path):
    customer_dir = tmp_path / "customers" / "acme"
    customer_dir.mkdir(parents=True)
    for kind in ("customer.created", "customer.edited", "customer.archived"):
        emit_customer_event(
            customer_dir,
            event_type=kind,
            severity="notice",
            customer_slug="acme",
            actor="operator:alice",
            details={
                "slug": "acme",
                "legal_name": "Acme",
                "fields_changed": ["identity.legal_name"],
                "archived_to": ".archived-acme-x",
            },
        )
    rows = build_activity_rows(customer_dir)
    assert [r.event_type for r in rows] == [
        "customer.archived",
        "customer.edited",
        "customer.created",
    ]
    assert isinstance(rows[0], ActivityRow)
    assert all(r.actor == "operator:alice" for r in rows)


def test_build_activity_rows_uses_summary_helpers(tmp_path: Path):
    customer_dir = tmp_path / "customers" / "acme"
    customer_dir.mkdir(parents=True)
    emit_customer_event(
        customer_dir,
        event_type="customer.edited",
        severity="notice",
        customer_slug="acme",
        actor="operator:alice",
        details={"fields_changed": ["contacts.primary.email"]},
    )
    rows = build_activity_rows(customer_dir)
    assert "contacts.primary.email" in rows[0].summary
