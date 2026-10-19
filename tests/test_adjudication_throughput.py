"""The throughput report measures keypress instants (`keyed_at_utc`) and
invents nothing.

Anchored to facts the bug cannot move: a file holding only `decided_at_utc`
(save-time stamps, shared OR unique) must yield NO per-verdict figure, not
0.8 s; a known sequence of keypress instants must yield exactly its
intervals; a break must not become a slow verdict.
"""
from __future__ import annotations

import json

import pytest

from tnv.adjudication_throughput import (
    adjudication_throughput,
    cli,
    format_report,
)


def _stamped(*offsets_s: float, base: str = "2026-10-19T15:00:00+00:00") -> dict:
    from datetime import datetime, timedelta

    t0 = datetime.fromisoformat(base)
    return {
        f"d{i}": {"verdict": "confirmed",
                  "keyed_at_utc": (t0 + timedelta(seconds=o)).isoformat()}
        for i, o in enumerate(offsets_s)
    }


# --------------------------------------------------------------------------- #
# The defect: save-time stamps read as instantaneous adjudication
# --------------------------------------------------------------------------- #

def test_decided_at_utc_is_never_read_even_when_its_stamps_look_like_keypresses():
    """🔴 THE DEFECT THE REAL FILE EXPOSED. Block 087 holds 303 save-time
    stamps over 3 shared instants AND 11 single-verdict saves whose stamps are
    unique. A first cut that excluded only SHARED instants printed "0.8 s per
    verdict, 2,069 per hour" from the 11. Save times are not decision times,
    however they are shaped, so the report must not read that field at all."""
    from datetime import datetime, timedelta

    t0 = datetime.fromisoformat("2026-09-08T02:40:16+00:00")
    adj = {f"s{i}": {"verdict": "rejected", "decided_at_utc": t0.isoformat()} for i in range(303)}
    adj.update({f"u{i}": {"verdict": "confirmed",
                          "decided_at_utc": (t0 + timedelta(seconds=0.8 * (i + 1))).isoformat()}
                for i in range(11)})
    r = adjudication_throughput(adj)
    assert r["verdicts_total"] == 314
    assert r["verdicts_timed"] == 0
    assert r["verdicts_untimed"] == 314
    assert r["median_s_per_verdict"] is None
    assert r["verdicts_per_hour"] is None
    text = format_report(r)
    assert "NOT MEASURABLE" in text
    assert "0.8" not in text and "2,069" not in text


def test_a_shared_keypress_instant_is_excluded_and_reported_not_zeroed():
    """Two keypresses cannot share a microsecond; a writer that copies one
    instant onto many records must show up as a count, not as 0 s verdicts."""
    adj = _stamped(0, 0, 0, 0, 0)
    r = adjudication_throughput(adj)
    assert r["verdicts_excluded_shared_instant"] == 5
    assert r["verdicts_timed"] == 0
    assert r["median_s_per_verdict"] is None
    assert "0.0" not in format_report(r).split("NOT MEASURABLE")[1]


def test_untimed_verdicts_are_counted_and_excluded_not_zeroed():
    adj = {"a": {"verdict": "confirmed"}, "b": {"verdict": "rejected"}}
    r = adjudication_throughput(adj)
    assert r["verdicts_untimed"] == 2
    assert r["verdicts_timed"] == 0
    assert r["median_s_per_verdict"] is None


def test_one_timed_verdict_is_not_enough_for_an_interval():
    r = adjudication_throughput(_stamped(0))
    assert r["verdicts_timed"] == 1
    assert r["median_s_per_verdict"] is None
    assert "NOT MEASURABLE" in format_report(r)


# --------------------------------------------------------------------------- #
# The measurement
# --------------------------------------------------------------------------- #

def test_keypress_stamps_yield_exactly_their_intervals():
    adj = _stamped(0, 10, 30, 40)            # gaps 10, 20, 10
    r = adjudication_throughput(adj)
    assert r["verdicts_timed"] == 4
    assert r["sessions"] == 1
    assert r["median_s_per_verdict"] == 10.0
    assert r["working_seconds"] == 40.0
    assert r["verdicts_per_hour"] == pytest.approx(3 * 3600 / 40.0)


def test_a_break_splits_sessions_and_is_not_a_slow_verdict():
    adj = _stamped(0, 10, 20, 20 + 3600, 20 + 3610)   # an hour away, then back
    r = adjudication_throughput(adj, session_gap_s=300)
    assert r["sessions"] == 2
    assert r["session_breaks_dropped"] == 1
    assert r["median_s_per_verdict"] == 10.0
    assert r["working_seconds"] == 30.0        # the hour is not working time


def test_a_mixed_file_measures_only_the_keypress_stamps():
    """Old save-time stamps, new keypress stamps and untimed verdicts in one
    file — the shape block 087 will have once it is re-visited."""
    adj = {}
    adj.update({f"old{i}": {"verdict": "rejected",
                            "decided_at_utc": "2026-09-08T10:00:00+00:00"} for i in range(3)})
    adj.update({"never": {"verdict": "unsure"}})
    new = _stamped(0, 15, 45)
    for rec in new.values():                      # a real save writes both
        rec["decided_at_utc"] = "2026-10-19T15:30:00+00:00"
    adj.update(new)
    r = adjudication_throughput(adj)
    assert r["verdicts_total"] == 7
    assert r["verdicts_untimed"] == 4
    assert r["verdicts_excluded_shared_instant"] == 0
    assert r["verdicts_timed"] == 3
    assert r["median_s_per_verdict"] == 22.5


def test_the_order_of_the_file_does_not_matter():
    adj = _stamped(40, 0, 30, 10)
    assert adjudication_throughput(adj)["median_s_per_verdict"] == 10.0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _site_with(tmp_path, adjudications: dict):
    site = tmp_path / "sites" / "s1"
    (site / "review_queue").mkdir(parents=True)
    (site / "review_queue" / "adjudications.json").write_text(json.dumps({
        "schema_version": 1, "site_short_id": "s1",
        "updated_at_utc": "2026-10-19T16:00:00+00:00",
        "adjudications": adjudications,
    }), encoding="utf-8")
    return site


def test_cli_prints_the_report_and_exits_0_when_measurable(tmp_path, capsys):
    site = _site_with(tmp_path, _stamped(0, 10, 20))
    assert cli([str(site)]) == 0
    out = capsys.readouterr().out
    assert "s1" in out and "median" in out and "10.0" in out


def test_cli_exits_1_when_there_is_nothing_to_measure(tmp_path, capsys):
    """🔴 Silence must not read as a result."""
    site = _site_with(tmp_path, _stamped(0, 0, 0))
    assert cli([str(site)]) == 1
    assert "NOT MEASURABLE" in capsys.readouterr().out


def test_cli_exits_2_without_a_file(tmp_path, capsys):
    assert cli([str(tmp_path / "nope")]) == 2
    assert "no adjudications file" in capsys.readouterr().out


def test_cli_json_is_the_same_report(tmp_path, capsys):
    site = _site_with(tmp_path, _stamped(0, 10, 20))
    assert cli([str(site), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdicts_timed"] == 3 and data["median_s_per_verdict"] == 10.0
