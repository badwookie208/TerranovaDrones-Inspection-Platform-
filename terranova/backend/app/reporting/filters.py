"""Jinja filters used by the PDF report template.

`format_date`, `format_datetime`, `format_currency`, `format_pct` mirror the
shapes the template (inspection_report.html) calls them with. They're
forgiving on None / bad input so a partial view-model doesn't crash a render.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _coerce_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            iso = value.replace("Z", "+00:00")
            return datetime.fromisoformat(iso)
        except ValueError:
            return None
    return None


def format_date(value: Any) -> str:
    dt = _coerce_dt(value)
    if dt is None:
        return "—"
    return dt.strftime("%B %d, %Y").replace(" 0", " ")


def format_datetime(value: Any) -> str:
    dt = _coerce_dt(value)
    if dt is None:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%B %d, %Y %H:%M UTC").replace(" 0", " ", 1)


def format_currency(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "—"


def format_pct(value: Any) -> str:
    """Template passes percent values (e.g. 8.7 for 8.7%). Adds a sign prefix."""
    if value is None:
        return "—"
    try:
        f = float(value)
    except (TypeError, ValueError):
        return "—"
    sign = "+" if f > 0 else ""
    return f"{sign}{f:.1f}%"


JINJA_FILTERS: dict[str, Any] = {
    "format_date": format_date,
    "format_datetime": format_datetime,
    "format_currency": format_currency,
    "format_pct": format_pct,
}
