"""The throughput report measures keypress instants (`keyed_at_utc`) and
invents nothing.

Anchored to facts the bug cannot move: a file holding only `decided_at_utc`
(save-time stamps, shared OR unique) must yield NO per-verdict figure, not
0.8 s; a known sequence of keypress instants must yield exactly its mean,
median and percentiles; a break must not become a slow verdict; thin data
must not print a rate.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

import pytest

from tnv.adjudication_throughput import (
    MIN_INTERVALS_FOR_RATES,
    MIN_INTERVALS_FOR_TAILS,
    adjudication_throughput,
    cli,
    format_report,
)

T0 = "2026-10-19T15:00:00+00:00"


def _stamped(*offsets_s: float, base: str = T0, prefix: str = "d") -> dict:
    t0 = datetime.fromisoformat(base)
    return {
        f"{prefix}{i}": {"verdict": "confirmed",
                         "keyed_at_utc": (t0 + timedelta(seconds=o)).isoformat()}
        for i, o in enumerate(offsets_s)
    }


def _regular(n: int, step_s: float = 10.0, **kw) -> dict:
    """n verdicts, step_s apart → n-1 identical intervals."""
    return _stamped(*(i * step_s for i in range(n)), **kw)


# --------------------------------------------------------------------------- #
# The defect the real file exposed: save-time stamps read as decisions
# --------------------------------------------------------------------------- #

def test_decided_at_utc_is_never_read_even_when_its_stamps_look_like_keypresses():
    """🔴 Block 087 holds 303 save-time stamps over 3 shared instants AND 11
    single-verdict saves whose stamps are unique. A first cut that excluded
    only SHARED instants printed "0.8 s per verdict, 2,069 per hour" from the
    11. Save times are not decision times, however they are shaped, so the
    report must not read that field at all."""
    t0 = datetime.fromisoformat("2026-09-08T02:40:16+00:00")
    adj = {f"s{i}": {"verdict": "rejected", "decided_at_utc": t0.isoformat()} for i in range(303)}
    adj.update({f"u{i}": {"verdict": "confirmed",
                          "decided_at_utc": (t0 + timedelta(seconds=0.8 * (i + 1))).isoformat()}
                for i in range(11)})
    r = adjudication_throughput(adj)
    assert r["verdicts_total"] == 314
    assert r["verdicts_timed"] == 0
    assert r["verdicts_untimed"] == 314
    assert r["mean_s_per_verdict"] is None and r["verdicts_per_hour"] is None
    text = format_report(r)
    assert "NOT MEASURABLE" in text
    assert "0.8" not in text and "2,069" not in text


def test_a_shared_keypress_instant_is_excluded_and_reported_not_zeroed():
    adj = _stamped(0, 0, 0, 0, 0)
    r = adjudication_throughput(adj)
    assert r["verdicts_excluded_shared_instant"] == 5
    assert r["verdicts_timed"] == 0
    assert r["mean_s_per_verdict"] is None


def test_untimed_and_malformed_stamps_are_counted_and_excluded_not_zeroed():
    adj = {"a": {"verdict": "confirmed"}, "b": {"verdict": "rejected"},
           "c": {"verdict": "unsure", "keyed_at_utc": "yesterday"},
           "d": {"verdict": "unsure", "keyed_at_utc": "2026-10-19T15:00:00"}}   # naive
    r = adjudication_throughput(adj)
    assert r["verdicts_untimed"] == 4
    assert r["verdicts_timed"] == 0


# --------------------------------------------------------------------------- #
# Thin data prints no rate
# --------------------------------------------------------------------------- #

def test_two_stamps_print_no_rate():
    """🔴 Before the minimum, two stamps 4 s apart printed "900 verdicts per
    hour" and exited 0."""
    r = adjudication_throughput(_stamped(0, 4))
    assert r["n_intervals"] == 1
    assert r["status"] == "not_measurable"
    assert r["verdicts_per_hour"] is None
    text = format_report(r)
    assert "NOT MEASURABLE" in text and "900" not in text


def test_below_the_rate_minimum_is_not_measurable():
    r = adjudication_throughput(_regular(MIN_INTERVALS_FOR_RATES))     # n-1 intervals
    assert r["n_intervals"] == MIN_INTERVALS_FOR_RATES - 1
    assert r["status"] == "not_measurable"
    assert r["mean_s_per_verdict"] is None


def test_at_the_rate_minimum_rates_are_indicative_and_tails_withheld():
    r = adjudication_throughput(_regular(MIN_INTERVALS_FOR_RATES + 1))
    assert r["n_intervals"] == MIN_INTERVALS_FOR_RATES
    assert r["status"] == "indicative"
    assert r["mean_s_per_verdict"] == 10.0
    assert r["p75_s_per_verdict"] is None and r["p90_s_per_verdict"] is None
    assert "INDICATIVE ONLY" in format_report(r)


def test_at_the_tail_minimum_percentiles_appear():
    r = adjudication_throughput(_regular(MIN_INTERVALS_FOR_TAILS + 1))
    assert r["status"] == "measured"
    assert r["p90_s_per_verdict"] == 10.0
    assert "INDICATIVE ONLY" not in format_report(r)


def test_two_timed_verdicts_further_apart_than_the_gap_measure_nothing():
    """Code review: `within` empty with 2+ timed verdicts used to print
    "working time 0.0 min" and exit 0."""
    r = adjudication_throughput(_stamped(0, 3600))
    assert r["n_intervals"] == 0
    assert r["status"] == "not_measurable"


# --------------------------------------------------------------------------- #
# The measurement
# --------------------------------------------------------------------------- #

def test_known_intervals_yield_exactly_their_mean_median_and_percentiles():
    # 40 intervals: thirty of 10 s, ten of 30 s → mean 15, median 10,
    # nearest-rank p75 = 10 (30th of 40), p90 = 30 (36th of 40).
    offsets, t = [0.0], 0.0
    for i in range(40):
        t += 30.0 if i % 4 == 3 else 10.0
        offsets.append(t)
    r = adjudication_throughput(_stamped(*offsets))
    assert r["n_intervals"] == 40
    assert r["mean_s_per_verdict"] == 15.0
    assert r["median_s_per_verdict"] == 10.0
    assert r["p75_s_per_verdict"] == 10.0
    assert r["p90_s_per_verdict"] == 30.0
    assert r["verdicts_per_hour"] == pytest.approx(240.0)
    assert r["hours_per_1000_verdicts"] == pytest.approx(15.0 * 1000 / 3600)
    assert r["working_seconds"] == 600.0


def test_the_mean_not_the_median_is_the_costing_figure_in_the_text():
    offsets, t = [0.0], 0.0
    for i in range(40):
        t += 150.0 if i % 10 == 9 else 12.0       # the "open the frame" tail
        offsets.append(t)
    r = adjudication_throughput(_stamped(*offsets))
    assert r["median_s_per_verdict"] == 12.0
    assert r["mean_s_per_verdict"] == pytest.approx((36 * 12 + 4 * 150) / 40)
    text = format_report(r)
    assert text.index("MEAN seconds per verdict") < text.index("median seconds (typical item, NOT for costing)")


def test_a_break_splits_sessions_and_is_not_a_slow_verdict():
    a = [i * 10.0 for i in range(8)]                       # 7 intervals of 10 s
    b = [a[-1] + 3600 + i * 10.0 for i in range(8)]        # an hour later, 7 more
    r = adjudication_throughput(_stamped(*(a + b)), session_gap_s=300)
    assert r["n_intervals"] == 14
    assert r["sessions"] == 2
    assert r["headline"]["dropped_intervals"] == 1
    assert r["headline"]["dropped_seconds"] == 3600.0
    assert r["mean_s_per_verdict"] == 10.0
    assert r["working_seconds"] == 140.0        # the hour is not working time


def test_the_gap_sensitivity_table_shows_the_elapsed_rate_too():
    """The 'none' row has no break detection: verdicts per ELAPSED hour."""
    a = [i * 10.0 for i in range(8)]
    b = [a[-1] + 3600 + i * 10.0 for i in range(8)]
    r = adjudication_throughput(_stamped(*(a + b)))
    rows = {row["session_gap_s"]: row for row in r["gap_sensitivity"]}
    assert set(rows) >= {60.0, 120.0, 300.0, 600.0, 1800.0, math.inf}
    assert rows[300.0]["dropped_intervals"] == 1
    none = rows[math.inf]
    assert none["dropped_intervals"] == 0
    assert none["n_intervals"] == 15
    assert none["mean_s_per_verdict"] == pytest.approx((70 + 3600 + 70) / 15)   # 7×10 s, the hour, 7×10 s
    assert none["verdicts_per_hour"] < rows[300.0]["verdicts_per_hour"]
    text = format_report(r)
    assert "none (elapsed)" in text and "Sensitivity to the session gap" in text


def test_the_longest_intervals_are_listed_with_the_item_they_timed():
    a = [i * 10.0 for i in range(12)]
    adj = _stamped(*a)
    adj["slow"] = {"verdict": "confirmed",
                   "keyed_at_utc": (datetime.fromisoformat(T0) + timedelta(seconds=a[-1] + 500)).isoformat()}
    r = adjudication_throughput(adj)
    top = r["longest_intervals"][0]
    assert top["seconds"] == 500.0 and top["to_id"] == "slow"
    assert "Longest intervals" in format_report(r)


def test_a_mixed_file_measures_only_the_keypress_stamps():
    adj = {}
    adj.update({f"old{i}": {"verdict": "rejected",
                            "decided_at_utc": "2026-09-08T10:00:00+00:00"} for i in range(3)})
    adj.update({"never": {"verdict": "unsure"}})
    new = _regular(12)
    for rec in new.values():                      # a real save writes both
        rec["decided_at_utc"] = "2026-10-19T15:30:00+00:00"
    adj.update(new)
    r = adjudication_throughput(adj)
    assert r["verdicts_total"] == 16
    assert r["verdicts_untimed"] == 4
    assert r["verdicts_timed"] == 12
    assert r["mean_s_per_verdict"] == 10.0


def test_the_order_of_the_file_does_not_matter():
    a = _regular(12)
    shuffled = dict(reversed(list(a.items())))
    assert adjudication_throughput(shuffled)["mean_s_per_verdict"] == 10.0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _site_with(tmp_path, adjudications: dict, queue_items: int | None = None):
    site = tmp_path / "sites" / "s1"
    (site / "review_queue").mkdir(parents=True)
    (site / "review_queue" / "adjudications.json").write_text(json.dumps({
        "schema_version": 1, "site_short_id": "s1",
        "updated_at_utc": "2026-10-19T16:00:00+00:00",
        "adjudications": adjudications,
    }), encoding="utf-8")
    if queue_items:
        (site / "review_queue" / "queue.json").write_text(json.dumps({
            "schema_version": 1, "items": [{"detection_id": f"q{i}"} for i in range(queue_items)],
        }), encoding="utf-8")
    return site


def test_cli_prints_the_report_and_exits_0_when_measurable(tmp_path, capsys):
    site = _site_with(tmp_path, _regular(12), queue_items=1500)
    assert cli([str(site)]) == 0
    out = capsys.readouterr().out
    assert "s1" in out and "MEAN seconds per verdict" in out and "10.0" in out
    assert "hours for this queue" in out and "1,500 items" in out


def test_cli_exits_1_when_there_is_nothing_to_measure(tmp_path, capsys):
    """🔴 Silence must not read as a result."""
    site = _site_with(tmp_path, _stamped(0, 4))
    assert cli([str(site)]) == 1
    assert "NOT MEASURABLE" in capsys.readouterr().out


def test_cli_exits_2_without_a_file(tmp_path, capsys):
    assert cli([str(tmp_path / "nope")]) == 2
    assert "no adjudications file" in capsys.readouterr().out


def test_cli_session_gap_is_honoured(tmp_path, capsys):
    site = _site_with(tmp_path, _regular(12))
    assert cli([str(site), "--session-gap-s", "5", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["session_gap_s"] == 5.0
    assert data["n_intervals"] == 0 and data["status"] == "not_measurable"


def test_cli_json_is_the_same_report(tmp_path, capsys):
    site = _site_with(tmp_path, _regular(12))
    assert cli([str(site), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["verdicts_timed"] == 12 and data["mean_s_per_verdict"] == 10.0
    assert data["gap_sensitivity"][-1]["session_gap_s"] == float("inf")


def test_cli_tolerates_a_malformed_file(tmp_path, capsys):
    site = tmp_path / "sites" / "s1"
    (site / "review_queue").mkdir(parents=True)
    (site / "review_queue" / "adjudications.json").write_text("{not json", encoding="utf-8")
    assert cli([str(site)]) == 1
    assert "NOT MEASURABLE" in capsys.readouterr().out
