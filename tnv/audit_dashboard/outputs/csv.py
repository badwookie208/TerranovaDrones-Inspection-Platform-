"""CSV output writer (PR β of the audit-log dashboard arc).

One row per result event. Columns are stable for diff-clean
exports: a fixed prefix of the top-level event fields, then one
column per ``details.*`` key seen across the result set, sorted
alphabetically. Events missing a key sparse-fill with empty string.

Compound ``details`` values (nested dicts, lists) are stringified
via ``json.dumps`` so Excel renders them legibly + a CSV reader can
re-parse if needed. Operators wanting structured access should use
the JSON writer.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any, TextIO


_FIXED_COLUMNS: tuple[str, ...] = (
    "timestamp_utc",
    "event_type",
    "severity",
    "tenant_id",
    "site_id",
    "mission_id",
    "domain",
    "actor",
)


def write_csv(
    *,
    events: list[dict],
    out: Path | None = None,
) -> None:
    """Serialise the query result as CSV.

    Parameters
    ----------
    events:
        Filtered events from :func:`tnv.audit_dashboard.query.run_query`.
    out:
        File path; ``None`` writes to ``sys.stdout``.

    The output is a single CSV table; the JSON writer's
    ``query`` / ``metadata`` envelope is intentionally not surfaced
    in CSV — compliance reviewers paste the rows into Excel + need
    the data to start at row 1. Operators who want the metadata
    should pair this with a JSON query.
    """
    detail_cols = _collect_detail_columns(events)
    header = list(_FIXED_COLUMNS) + [f"details.{k}" for k in detail_cols]

    if out is None:
        _write_rows(sys.stdout, header, detail_cols, events)
        return

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # ``newline=""`` per the csv module's contract on Windows so
    # ``writer.writerow`` doesn't double-newline.
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        _write_rows(f, header, detail_cols, events)


def _write_rows(
    stream: TextIO,
    header: list[str],
    detail_cols: list[str],
    events: list[dict],
) -> None:
    writer = csv.writer(stream)
    writer.writerow(header)
    for event in events:
        row: list[str] = [str(event.get(col, "")) for col in _FIXED_COLUMNS]
        details = event.get("details") or {}
        if not isinstance(details, dict):
            details = {}
        for col in detail_cols:
            row.append(_serialise_detail(details.get(col)))
        writer.writerow(row)


def _collect_detail_columns(events: list[dict]) -> list[str]:
    """Return the sorted union of ``details`` keys across the events.

    Sorted so a deterministic export diff cleanly across runs — two
    queries with the same result set produce byte-identical CSV.
    """
    seen: set[str] = set()
    for event in events:
        details = event.get("details")
        if isinstance(details, dict):
            seen.update(str(k) for k in details.keys())
    return sorted(seen)


def _serialise_detail(value: Any) -> str:
    """Stringify a details value for CSV.

    Scalars stringify directly; dicts / lists / tuples serialise via
    ``json.dumps`` so the cell stays parseable. ``None`` becomes the
    empty string so Excel renders blank rather than the literal
    ``"None"``.
    """
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        try:
            return json.dumps(value, default=str, separators=(",", ":"))
        except (TypeError, ValueError):
            return str(value)
    return str(value)
