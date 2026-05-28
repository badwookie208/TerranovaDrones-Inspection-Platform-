"""Unit tests for the Jinja filters used by the PDF template."""
from datetime import datetime, timezone

from app.reporting.filters import (
    format_currency,
    format_date,
    format_datetime,
    format_pct,
)


def test_format_date_iso_string():
    out = format_date("2026-05-27")
    assert "May" in out and "2026" in out


def test_format_date_datetime_input():
    out = format_date(datetime(2026, 1, 5, tzinfo=timezone.utc))
    assert "January" in out and "5" in out and "2026" in out


def test_format_date_handles_none():
    assert format_date(None) == "—"


def test_format_date_handles_garbage():
    assert format_date("not-a-date") == "—"


def test_format_datetime_includes_time_and_utc():
    out = format_datetime("2026-05-27T14:32:00Z")
    assert "May" in out
    assert "14:32" in out
    assert "UTC" in out


def test_format_currency_rounds_and_groups():
    assert format_currency(14199.55) == "14,200"
    assert format_currency(1234567) == "1,234,567"
    assert format_currency(0) == "0"


def test_format_currency_handles_none():
    assert format_currency(None) == "—"


def test_format_currency_handles_garbage():
    assert format_currency("abc") == "—"


def test_format_pct_positive_adds_plus_sign():
    assert format_pct(8.7) == "+8.7%"


def test_format_pct_negative_keeps_sign():
    assert format_pct(-3.2) == "-3.2%"


def test_format_pct_zero():
    assert format_pct(0) == "0.0%"


def test_format_pct_handles_none():
    assert format_pct(None) == "—"
