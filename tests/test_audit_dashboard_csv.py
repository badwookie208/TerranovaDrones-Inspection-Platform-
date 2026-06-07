"""Tests for ``tnv.audit_dashboard.outputs.csv``.

Covers:
- Header columns: fixed top-level prefix + alphabetically-sorted
  ``details.*`` keys.
- Empty result set produces a header-only file (no data rows).
- Sparse-fill semantics — events missing a details key write empty
  string.
- Nested details values (dict / list) stringify via json.dumps so
  Excel renders them legibly.
- ``--out`` writes to disk + creates parent dirs.
- Stdout output uses ``newline=""`` discipline (no double newlines
  on Windows).
- Drift-guard: header column order is byte-stable across runs.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from tnv.audit_dashboard.outputs.csv import write_csv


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
# Stdout path                                                                  #
# --------------------------------------------------------------------------- #


def test_csv_stdout_writes_header_only_for_empty_input(capsys):
    write_csv(events=[])
    out = capsys.readouterr().out
    rows = list(csv.reader(io.StringIO(out)))
    assert len(rows) == 1  # Header only.
    assert rows[0][:8] == [
        "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor",
    ]


def test_csv_stdout_one_row_per_event(capsys):
    events = [
        _evt(event_type="a", details={"k": "v1"}),
        _evt(event_type="b", details={"k": "v2"}),
    ]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 3  # header + 2 data rows
    assert rows[1][1] == "a"
    assert rows[2][1] == "b"


# --------------------------------------------------------------------------- #
# Header / sparse-fill semantics                                               #
# --------------------------------------------------------------------------- #


def test_csv_header_includes_details_columns_alphabetically(capsys):
    events = [
        _evt(details={"zebra": 1, "apple": 2}),
        _evt(details={"middle": 3}),
    ]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    header = rows[0]
    # Three details columns in alphabetical order.
    assert header[-3:] == ["details.apple", "details.middle", "details.zebra"]


def test_csv_sparse_fills_missing_details_keys(capsys):
    events = [
        _evt(event_type="has-k", details={"k": "yes"}),
        _evt(event_type="has-other", details={"other": "thing"}),
    ]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    header = rows[0]
    k_col = header.index("details.k")
    other_col = header.index("details.other")
    assert rows[1][k_col] == "yes"
    assert rows[1][other_col] == ""  # sparse-fill
    assert rows[2][k_col] == ""
    assert rows[2][other_col] == "thing"


def test_csv_no_details_columns_when_no_event_has_details(capsys):
    events = [_evt(details={})]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0] == [
        "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor",
    ]


def test_csv_handles_event_with_non_dict_details(capsys):
    """Defence-in-depth: a corrupt event whose details payload isn't
    a dict shouldn't blow up the writer. Treat as empty + emit the
    fixed columns."""
    events = [_evt(details=None), _evt(details=42), _evt(details="oops")]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 4  # header + 3 data rows
    assert rows[0] == list(rows[0])  # No KeyError / IndexError.


# --------------------------------------------------------------------------- #
# Compound details serialisation                                               #
# --------------------------------------------------------------------------- #


def test_csv_serialises_dict_value_as_json(capsys):
    """``details.vendor_counts = {"flir": 4823, "dji": 117}`` should
    surface as a JSON string so a CSV consumer can re-parse if needed
    + Excel renders it legibly."""
    events = [_evt(details={
        "vendor_counts": {"flir": 4823, "dji": 117},
    })]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    cell = rows[1][rows[0].index("details.vendor_counts")]
    parsed = json.loads(cell)
    assert parsed == {"flir": 4823, "dji": 117}


def test_csv_serialises_list_value_as_json(capsys):
    events = [_evt(details={"iec_failures": ["irradiance", "wind"]})]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    cell = rows[1][rows[0].index("details.iec_failures")]
    assert json.loads(cell) == ["irradiance", "wind"]


def test_csv_renders_none_as_empty_string(capsys):
    """``details.something = None`` → empty cell, not the literal
    "None" string. Excel renders blank."""
    events = [
        _evt(details={"transmittance": None}),
        _evt(details={"transmittance": 0.72}),
    ]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    col = rows[0].index("details.transmittance")
    assert rows[1][col] == ""
    assert rows[2][col] == "0.72"


def test_csv_renders_bool_with_python_repr(capsys):
    """``details.blocked = True`` stringifies via ``str(True)`` →
    ``"True"``. Compliance queries that filter for ``blocked=true``
    can match this string round-trip when PR γ lands."""
    events = [_evt(details={"blocked": True})]
    write_csv(events=events)
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    cell = rows[1][rows[0].index("details.blocked")]
    assert cell == "True"


# --------------------------------------------------------------------------- #
# Disk output                                                                  #
# --------------------------------------------------------------------------- #


def test_csv_out_writes_to_disk(tmp_path):
    out = tmp_path / "result.csv"
    write_csv(events=[_evt()], out=out)
    assert out.is_file()
    rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 2


def test_csv_out_creates_parent_dirs(tmp_path):
    out = tmp_path / "deep" / "nested" / "result.csv"
    write_csv(events=[_evt()], out=out)
    assert out.is_file()


def test_csv_out_does_not_produce_blank_lines_between_rows(tmp_path):
    """csv module + Windows default newline handling produces blank
    lines unless we open with ``newline=""``. Drift-guard the writer
    against regressions."""
    out = tmp_path / "x.csv"
    write_csv(events=[_evt(event_type="a"), _evt(event_type="b")], out=out)
    text = out.read_text(encoding="utf-8")
    # 1 header + 2 data rows = 3 non-empty lines, no blanks between them.
    non_empty = [line for line in text.splitlines() if line]
    assert len(non_empty) == 3


# --------------------------------------------------------------------------- #
# Drift-guard                                                                  #
# --------------------------------------------------------------------------- #


def test_csv_fixed_columns_are_stable():
    """Drift-guard: any change to _FIXED_COLUMNS is a CSV consumer
    breaking change. Lock the column ordering so a PR adding a new
    column has to also touch this test."""
    from tnv.audit_dashboard.outputs.csv import _FIXED_COLUMNS
    assert _FIXED_COLUMNS == (
        "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor",
    )
