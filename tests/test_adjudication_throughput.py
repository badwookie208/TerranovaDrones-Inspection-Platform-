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


# --------------------------------------------------------------------------- #
# On-screen time (a lower bound), verdicts by actor, per-actor timelines (2026-10-20)
# --------------------------------------------------------------------------- #

def _with_on_screen(adj: dict, seconds: float) -> dict:
    return {did: {**rec, "on_screen_s": seconds} for did, rec in adj.items()}


def test_on_screen_time_is_read_as_sent_and_times_the_first_item_too():
    """Twelve verdicts 10 s apart, each 4 s on screen before its key: eleven
    intervals of 10 s (the first item untimed) but TWELVE on-screen spans —
    a different measurement, a lower bound, never the interval's substitute."""
    r = adjudication_throughput(_with_on_screen(_regular(12), 4.0))
    assert r["n_intervals"] == 11 and r["mean_s_per_verdict"] == 10.0
    os_ = r["on_screen"]
    assert os_["n"] == 12 and os_["mean_s"] == 4.0 and os_["median_s"] == 4.0
    assert os_["status"] == "indicative" and os_["n_over_gap"] == 0 and os_["n_excluded"] == 0
    assert os_["longest"][0] == {"seconds": 4.0, "id": "d9"} and len(os_["longest"]) == 5


def test_a_file_without_on_screen_time_reports_none_not_zero():
    os_ = adjudication_throughput(_regular(12))["on_screen"]
    assert os_ == {"n": 0, "n_over_gap": 0, "over_gap_seconds": 0.0, "n_excluded": 0,
                   "mean_s": None, "median_s": None, "status": "not_measurable", "longest": []}


def test_a_negative_non_numeric_or_keyless_on_screen_time_is_excluded_and_counted():
    adj = _with_on_screen(_regular(13), 4.0)
    adj["d0"]["on_screen_s"] = -1.0
    adj["d1"]["on_screen_s"] = "4"
    adj["d2"]["on_screen_s"] = True
    adj["pre"] = {"verdict": "rejected", "on_screen_s": 4.0}      # no keypress
    os_ = adjudication_throughput(adj)["on_screen"]
    assert os_["n"] == 10 and os_["n_excluded"] == 4 and os_["mean_s"] == 4.0


def test_an_on_screen_span_over_the_gap_is_listed_not_hidden_and_not_called_a_break():
    adj = _with_on_screen(_regular(12), 4.0)
    adj["d5"]["on_screen_s"] = 1000.0
    os_ = adjudication_throughput(adj, session_gap_s=300)["on_screen"]
    assert os_["n"] == 11 and os_["n_over_gap"] == 1 and os_["over_gap_seconds"] == 1000.0
    assert os_["mean_s"] == 4.0 and os_["longest"][0] == {"seconds": 1000.0, "id": "d5"}
    text = format_report(adjudication_throughput(adj, session_gap_s=300))
    assert "over the gap: 1 spans, 16.7 min — left on screen through a break OR a long look" in text
    assert "longest: 1,000.0 s d5" in text


def test_on_screen_status_follows_the_same_thresholds_as_the_intervals():
    """Test review: `measured` was never reached and the printed tag never
    asserted, so an inverted threshold survived."""
    r = adjudication_throughput(_with_on_screen(_regular(MIN_INTERVALS_FOR_TAILS + 1), 4.0))
    assert r["on_screen"]["n"] == MIN_INTERVALS_FOR_TAILS + 1 and r["on_screen"]["status"] == "measured"
    line = next(l for l in format_report(r).splitlines() if l.startswith("on-screen before the key"))
    assert "indicative" not in line and "too few" not in line
    r = adjudication_throughput(_with_on_screen(_regular(12), 4.0))
    line = next(l for l in format_report(r).splitlines() if l.startswith("on-screen before the key"))
    assert "⚠️ indicative" in line


def test_below_the_minimum_on_screen_spans_print_no_figure():
    os_ = adjudication_throughput(_with_on_screen(_regular(MIN_INTERVALS_FOR_RATES - 1), 4.0))["on_screen"]
    assert os_["n"] == MIN_INTERVALS_FOR_RATES - 1 and os_["mean_s"] is None
    assert os_["status"] == "not_measurable"


def test_verdicts_are_counted_by_actor_with_unrecorded_named_as_such():
    adj = _regular(5)
    for did in ("d0", "d1", "d2"):
        adj[did]["actor"] = "operator:a"
    adj["d3"]["actor"] = "operator:b"
    adj["pre"] = {"verdict": "rejected"}             # no keypress, no actor
    r = adjudication_throughput(adj)
    assert r["by_actor"] == [{"actor": "operator:a", "verdicts": 3},
                             {"actor": None, "verdicts": 2},
                             {"actor": "operator:b", "verdicts": 1}]
    assert r["actor_timelines"] == 3                 # a, b, and the unrecorded seat


def test_two_seats_keying_at_once_do_not_halve_the_mean():
    """Measurement review: two actors 20 s per verdict each, offset 10 s,
    interleave into one timeline of 10 s intervals. Intervals are built per
    actor and pooled, so the mean stays 20 s and each seat is its own session."""
    a = _stamped(*(20 * i for i in range(11)), prefix="a")
    b = _stamped(*(10 + 20 * i for i in range(11)), prefix="b")
    for rec in a.values():
        rec["actor"] = "operator:a"
    for rec in b.values():
        rec["actor"] = "operator:b"
    r = adjudication_throughput({**a, **b})
    assert r["mean_s_per_verdict"] == 20.0 and r["n_intervals"] == 20
    assert r["sessions"] == 2 and r["actor_timelines"] == 2
    text = format_report(r)
    assert "keypress timelines" in text and "(one per actor; intervals pooled)" in text
    assert "(person-time summed over 2 seats)" in text
    assert all(iv["actor"] in ("operator:a", "operator:b") for iv in r["longest_intervals"])
    assert "[operator:a]" in text or "[operator:b]" in text
    # Two seats with ONE verdict each: no intervals, but two sittings.
    one_each = {"a0": {**a["a0"], "actor": "operator:a"}, "b0": {**b["b0"], "actor": "operator:b"}}
    assert adjudication_throughput(one_each)["sessions"] == 2
    # The same file without actors is one timeline — and reads 10 s. That is
    # the silent understatement the field exists to make visible.
    for rec in list(a.values()) + list(b.values()):
        rec.pop("actor")
    assert adjudication_throughput({**a, **b})["mean_s_per_verdict"] == 10.0


def test_the_text_report_calls_on_screen_time_a_lower_bound_and_names_the_actors():
    adj = _with_on_screen(_regular(12), 4.0)
    for rec in adj.values():
        rec["actor"] = "operator:a"
    text = format_report(adjudication_throughput(adj))
    assert "on-screen before the key    n 12   mean 4.0 s   median 4.0 s" in text
    assert "per-item floor; NOT for costing" in text
    assert "not comparable with the interval mean" in text
    assert "by actor                    operator:a 12" in text
    assert "keypress timelines" not in text
    assert "MEAN seconds per verdict        10.0" in text      # the costing figure is unchanged
    bare = format_report(adjudication_throughput(_regular(12)))
    assert "on-screen before the key    none recorded" in bare


# --------------------------------------------------------------------------- #
# The keypress log: every key on the timeline, figures PER ITEM
# --------------------------------------------------------------------------- #

def _log(*presses, actor="operator:a") -> dict:
    """``(offset_s, detection_id, verdict, prior)`` tuples → the shape
    ``read_keypress_log`` returns."""
    t0 = datetime.fromisoformat(T0)
    entries = [{"schema_version": 1,
                "keyed_at_utc": (t0 + timedelta(seconds=off)).isoformat(),
                "detection_id": did, "verdict": verdict, "verdict_class": None,
                "prior": prior, "actor": actor}
               for off, did, verdict, prior in presses]
    return {"entries": entries, "malformed": 0, "present": True}


def _seated(adj: dict, actor="operator:a") -> dict:
    for rec in adj.values():
        rec["actor"] = actor
    return adj


def test_a_keypress_in_both_the_log_and_the_record_counts_once():
    adj = _seated(_regular(12))                     # 11 intervals of 10 s
    log = _log(*((i * 10.0, f"d{i}", "confirmed", None) for i in range(12)))
    r = adjudication_throughput(adj, keypress_log=log)
    assert r["keypresses_timed"] == 12 and r["verdicts_timed"] == 12
    assert r["n_intervals"] == 11 and r["n_items"] == 11
    assert r["mean_s_per_verdict"] == 10.0 == r["mean_s_per_keypress"]
    assert r["verdicts_excluded_shared_instant"] == 0 and r["keypresses_excluded_shared"] == 0
    assert r["rekeys"]["n"] == 0
    bare = adjudication_throughput(adj)
    assert {k: v for k, v in r.items() if k != "keypress_log"} == \
           {k: v for k, v in bare.items() if k != "keypress_log"}


def test_the_re_keyed_first_pass_is_not_lost_and_the_next_item_is_not_doubled():
    """🔴 The defect the log exists for. d5 is re-keyed at 500 s. The record
    holds 500 s only, so d5's first pass (40 → 50) vanished and 40 → 60
    (20 s) landed on d6, doubled. With the log the 40 → 50 interval is
    d5's, 50 → 60 is d6's, and the re-key's own interval is a break."""
    adj = _seated(_regular(12))                     # d0..d11 at 0..110 s
    t500 = (datetime.fromisoformat(T0) + timedelta(seconds=500)).isoformat()
    adj["d5"]["keyed_at_utc"] = t500
    adj["d5"]["verdict"] = "rejected"
    log = _log(*((i * 10.0, f"d{i}", "confirmed", None) for i in range(12)),
               (500.0, "d5", "rejected", {"verdict": "confirmed", "verdict_class": None}))
    without = adjudication_throughput(adj)
    assert without["n_items"] == 10 and without["mean_s_per_verdict"] == 11.0    # d6 reads 20 s: 110 s / 10
    assert max(iv["seconds"] for iv in without["longest_intervals"] if iv["seconds"] <= 300) == 20.0
    r = adjudication_throughput(adj, keypress_log=log)
    assert r["keypresses_timed"] == 13 and r["n_intervals"] == 11 and r["n_items"] == 11
    assert r["mean_s_per_verdict"] == 10.0 and r["working_seconds"] == 110.0
    assert r["headline"]["dropped_intervals"] == 1 and r["headline"]["dropped_seconds"] == 390.0
    assert r["rekeys"] == {"n": 1, "items": 1, "seconds": 0.0, "changed": 1, "refined": 0,
                           "cleared": 0, "after_clear": 0, "repeat": 0, "unknown": 0}
    text = format_report(r)
    assert "keyed again" in text and "on 1 items: changed 1" in text


def test_the_c_then_digit_class_pick_is_two_keypresses_summed_into_one_item():
    """d0..d11 keyed 10 s apart, each a C then a digit 4 s later: 24
    keypresses, 12 items. Per KEYPRESS the mean reads ~5 s; per ITEM it is
    the labour of a classified item. The thresholds count items."""
    presses = []
    for i in range(12):
        presses.append((i * 10.0, f"d{i}", "confirmed", None))
        presses.append((i * 10.0 + 4.0, f"d{i}", "confirmed",
                        {"verdict": "confirmed", "verdict_class": None}))
    log = _log(*presses)
    for e in log["entries"][1::2]:
        e["verdict_class"] = "hotspot"
    t0 = datetime.fromisoformat(T0)
    adj = {f"d{i}": {"verdict": "confirmed", "verdict_class": "hotspot", "actor": "operator:a",
                     "keyed_at_utc": (t0 + timedelta(seconds=i * 10.0 + 4.0)).isoformat()}
           for i in range(12)}
    r = adjudication_throughput(adj, keypress_log=log)
    assert r["keypresses_timed"] == 24 and r["n_intervals"] == 23 and r["n_items"] == 12
    # d0: digit 4 s after its C (the C is the sitting's first key); d1..d11: 6 + 4 = 10 s each
    assert r["working_seconds"] == 114.0
    assert r["mean_s_per_verdict"] == pytest.approx(114.0 / 12)
    assert r["mean_s_per_keypress"] == pytest.approx(114.0 / 23)
    assert r["median_s_per_verdict"] == 10.0
    assert r["status"] == "indicative"                      # 12 items, not 23 intervals
    assert r["rekeys"] == {"n": 12, "items": 12, "seconds": 48.0, "changed": 0, "refined": 12,
                           "cleared": 0, "after_clear": 0, "repeat": 0, "unknown": 0}
    text = format_report(r)
    assert "per ITEM: all of an item's keypresses summed" in text
    assert "mean seconds per KEYPRESS" in text and "23 keypresses on 12 items" in text
    assert "refined 12 (class/reason added)" in text
    assert "of which second looks" in text and "(42 % of working time" in text


def test_a_cleared_item_is_an_item_keyed_not_a_verdict():
    """Backspace on d3 at 35 s: the look cost 5 s (30 → 35), on the
    timeline as d3's; d4's interval starts at the clear. d3 is not in the
    record at all, and still costs what it cost."""
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    presses.insert(4, (35.0, "d3", None, {"verdict": "confirmed", "verdict_class": None}))
    adj = _seated(_regular(12))
    del adj["d3"]
    r = adjudication_throughput(adj, keypress_log=_log(*presses))
    assert r["verdicts_total"] == 11 and r["keypresses_timed"] == 13 and r["n_items"] == 11
    # d3: 10 + 5; d4: 5; the other nine 10 each
    assert r["working_seconds"] == 110.0 and r["mean_s_per_verdict"] == 10.0
    assert r["rekeys"]["cleared"] == 1 and r["rekeys"]["seconds"] == 5.0
    assert "cleared 1" in format_report(r)


def test_keyed_again_after_a_clear_and_a_record_only_re_key_are_named_as_such():
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    presses += [(120.0, "d2", None, {"verdict": "confirmed", "verdict_class": None}),
                (130.0, "d2", "rejected", None)]                # from nothing: after a clear
    adj = _seated(_regular(12))
    t0 = datetime.fromisoformat(T0)
    adj["d7"]["keyed_at_utc"] = (t0 + timedelta(seconds=140)).isoformat()   # re-keyed, NOT logged
    r = adjudication_throughput(adj, keypress_log=_log(*presses))
    assert r["rekeys"]["after_clear"] == 1 and r["rekeys"]["cleared"] == 1
    assert r["rekeys"]["unknown"] == 1 and r["rekeys"]["n"] == 3


def test_log_bookkeeping_is_printed_and_a_malformed_line_is_counted_not_zeroed():
    log = _log(*((i * 10.0, f"d{i}", "confirmed", None) for i in range(12)))
    log["malformed"] = 2
    log["entries"].append({"keyed_at_utc": "not a time", "detection_id": "x", "verdict": "unsure"})
    r = adjudication_throughput({}, keypress_log=log)
    assert r["keypress_log"] == {"present": True, "keypresses": 12, "malformed": 2, "unparsable": 1}
    assert r["verdicts_total"] == 0 and r["keypresses_timed"] == 12
    assert r["mean_s_per_verdict"] == 10.0
    text = format_report(r)
    assert "keypresses in log                 12" in text
    assert "2 malformed lines, 1 unreadable instants" in text


def test_without_a_log_the_report_is_unchanged_and_says_nothing_about_one():
    r = adjudication_throughput(_regular(12))
    assert r["keypress_log"] == {"present": False, "keypresses": 0, "malformed": 0, "unparsable": 0}
    assert r["rekeys"]["n"] == 0
    text = format_report(r)
    assert "keypresses in log" not in text and "keyed again" not in text
    assert "per KEYPRESS" not in text and "second looks" not in text


def test_a_shared_instant_in_the_log_is_excluded_like_one_in_the_record():
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    presses.append((50.0, "d99", "confirmed", None))          # same instant as d5
    r = adjudication_throughput({}, keypress_log=_log(*presses))
    assert r["keypresses_excluded_shared"] == 2 and r["keypresses_timed"] == 11
    assert r["verdicts_excluded_shared_instant"] == 0              # no records at all


def test_thin_data_thresholds_count_items_not_keypresses():
    """9 items each keyed twice = 18 keypresses, 17 intervals — fewer than
    10 ITEMS, so no rate: a per-keypress count would have printed one."""
    presses = []
    for i in range(9):
        presses += [(i * 10.0, f"d{i}", "confirmed", None),
                    (i * 10.0 + 4.0, f"d{i}", "confirmed", {"verdict": "confirmed", "verdict_class": None})]
    r = adjudication_throughput({}, keypress_log=_log(*presses))
    assert r["n_intervals"] == 17 and r["n_items"] == 9
    assert r["status"] == "not_measurable" and r["mean_s_per_verdict"] is None
    assert "NOT MEASURABLE" in format_report(r)


def test_log_keypresses_from_two_seats_form_two_timelines():
    a = [(i * 20.0, f"a{i}", "confirmed", None) for i in range(12)]
    b = [(i * 20.0 + 10.0, f"b{i}", "confirmed", None) for i in range(12)]
    log = _log(*a, actor="operator:a")
    log["entries"] += _log(*b, actor="operator:b")["entries"]
    r = adjudication_throughput({}, keypress_log=log)
    assert r["actor_timelines"] == 2 and r["mean_s_per_verdict"] == 20.0


def test_cli_reads_the_log_beside_the_records(tmp_path, capsys):
    from tnv.keypress_log import append_keypress

    site = _site_with(tmp_path, _seated(_regular(12)))
    t500 = (datetime.fromisoformat(T0) + timedelta(seconds=500)).isoformat()
    append_keypress(site, {"keyed_at_utc": t500, "detection_id": "d5", "verdict": "rejected",
                           "verdict_class": None, "actor": "operator:a",
                           "prior": {"verdict": "confirmed", "verdict_class": None}})
    (site / "review_queue" / "keypresses.jsonl").open("a", encoding="utf-8").write("torn {\n")
    assert cli([str(site)]) == 0
    out = capsys.readouterr().out
    assert "keypresses in log                  1" in out and "1 malformed lines" in out
    assert "keyed again" in out and "on 1 items: changed 1" in out
    assert cli([str(site), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rekeys"]["changed"] == 1
