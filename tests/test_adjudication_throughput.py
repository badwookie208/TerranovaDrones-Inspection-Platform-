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
    assert {k: v for k, v in r["rekeys"].items() if k not in ("seconds_by_kind", "second_look_seconds")} == {
        "n": 1, "items": 1, "seconds": 0.0, "changed": 1, "refined": 0,
        "cleared": 0, "after_clear": 0, "repeat": 0}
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
    # d0's C starts the sitting, so d0 stays UNTIMED even though its digit
    # 4 s later has an interval — else d0 would enter at the class-pick
    # time alone (measurement review). d1..d11: 6 + 4 = 10 s each.
    assert r["keypresses_timed"] == 24 and r["n_intervals"] == 22 and r["n_items"] == 11
    assert r["n_items_untimed"] == 1 and r["headline"]["untimed_item_seconds"] == 4.0
    assert r["working_seconds"] == 110.0
    assert r["mean_s_per_verdict"] == 10.0
    assert r["mean_s_per_keypress"] == pytest.approx(110.0 / 22)
    assert r["median_s_per_verdict"] == 10.0
    assert r["status"] == "indicative"                      # 11 items, not 22 intervals
    assert "sitting-start items keyed again    1   4.0 s kept out" in format_report(r)
    assert r["rekeys"]["n"] == 12 and r["rekeys"]["refined"] == 12 and r["rekeys"]["seconds"] == 48.0
    # A class pick is NOT a second look (measurement review: 40 % C → digit
    # read as "20.6 % second looks" on a probe with no second look at all).
    assert r["rekeys"]["seconds_by_kind"]["refined"] == 48.0 and r["rekeys"]["second_look_seconds"] == 0.0
    text = format_report(r)
    assert "per ITEM: all of an item's keypresses summed" in text
    assert "mean seconds per KEYPRESS" in text and "22 keypresses on 11 items" in text
    assert "refined 12 (class/reason added)" in text
    assert "of which second looks" in text and "0.0 min   (≥ 0 % of working time, a lower bound" in text
    assert "of which class picks" in text and "0.8 min   (the Up-and-digit after a C" in text


def test_a_cleared_item_never_keyed_again_costs_time_but_is_not_a_verdict():
    """Backspace on d3 at 35 s: the look cost 15 s (20 → 30 → 35), on the
    timeline as d3's; d4's interval starts at the clear. d3 is not in the
    record and produced no verdict: its time stays in the working seconds
    and it leaves the denominator — else "hours per 1,000 verdicts" read
    low by the share of items cleared (measurement review: 4 % cleared,
    4 % low)."""
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    presses.insert(4, (35.0, "d3", None, {"verdict": "confirmed", "verdict_class": None}))
    adj = _seated(_regular(12))
    del adj["d3"]
    r = adjudication_throughput(adj, keypress_log=_log(*presses))
    assert r["verdicts_total"] == 11 and r["keypresses_timed"] == 13
    assert r["n_items"] == 10 and r["n_unresolved"] == 1
    assert r["headline"]["unresolved_seconds"] == 15.0
    # d3: 10 + 5; d4: 5; the other nine 10 each = 110 s over TEN verdicts
    assert r["working_seconds"] == 110.0 and r["mean_s_per_verdict"] == 11.0
    assert r["rekeys"]["cleared"] == 1 and r["rekeys"]["seconds"] == 5.0
    assert r["rekeys"]["second_look_seconds"] == 5.0
    text = format_report(r)
    assert "cleared 1" in text and "cleared, never keyed again       1   15.0 s in the working time" in text


def test_a_cleared_item_keyed_again_is_one_verdict_with_all_its_time():
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    presses += [(120.0, "d3", None, {"verdict": "confirmed", "verdict_class": None}),
                (130.0, "d3", "rejected", None)]
    adj = _seated(_regular(12))
    adj["d3"]["verdict"] = "rejected"
    adj["d3"]["keyed_at_utc"] = (datetime.fromisoformat(T0) + timedelta(seconds=130)).isoformat()
    r = adjudication_throughput(adj, keypress_log=_log(*presses))
    assert r["n_items"] == 11 and r["n_unresolved"] == 0
    # d3: 10 + 10 (the clear) + 10 (the re-key) = 30; ten others 10 each
    assert r["working_seconds"] == 130.0 and r["mean_s_per_verdict"] == pytest.approx(130.0 / 11)


def test_an_item_whose_summed_time_exceeds_the_gap_is_dropped_like_a_break():
    """Before the log a C, a 300 s wait and the digit were ONE interval of
    310 s on the record and dropped as a break. The log shows two pieces,
    10 s and 300 s, each within the gap; keeping them would turn a break
    into 310 s of labour on one item (measurement review: 10.0 → 18.7)."""
    t0 = datetime.fromisoformat(T0)
    presses = [(0.0, "d0", "confirmed", None), (10.0, "d1", "confirmed", None),
               (20.0, "d2", "confirmed", None),
               (320.0, "d2", "confirmed", {"verdict": "confirmed", "verdict_class": None}),
               (330.0, "d3", "confirmed", None)]
    presses += [(330.0 + (i - 3) * 10.0, f"d{i}", "confirmed", None) for i in range(4, 16)]
    log = _log(*presses)
    log["entries"][3]["verdict_class"] = "hotspot"
    adj = {f"d{i}": {"verdict": "confirmed", "actor": "operator:a",
                     "keyed_at_utc": (t0 + timedelta(seconds=s)).isoformat()}
           for i, s in [(0, 0.0), (1, 10.0), (2, 320.0), (3, 330.0)]
           + [(i, 330.0 + (i - 3) * 10.0) for i in range(4, 16)]}
    without = adjudication_throughput(adj)
    assert without["headline"]["dropped_intervals"] == 1 and without["mean_s_per_verdict"] == 10.0
    r = adjudication_throughput(adj, keypress_log=log)
    assert r["headline"]["dropped_intervals"] == 0                 # every key within 300 s
    assert r["dropped_items"] == 1 and r["headline"]["dropped_item_seconds"] == 310.0
    assert r["mean_s_per_verdict"] == 10.0 and r["n_items"] == 14  # d2 out, like the break it was
    text = format_report(r)
    assert "items over the gap, summed       1   5.2 min dropped like a break" in text


def test_re_key_kinds_are_judged_against_the_previous_keypress_on_the_timeline():
    """Not against the line's own `prior`: that only knows what THAT panel
    held. A second seat's first look at an item (prior null) is a changed
    or repeated verdict, never "after a clear" (code review 2026-10-20);
    a re-key known only from its record is classified the same way."""
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    presses += [(120.0, "d2", None, {"verdict": "confirmed", "verdict_class": None}),
                (130.0, "d2", "rejected", None),                 # after the clear
                (140.0, "d4", "rejected", None),                 # prior unknown to this panel: changed
                (150.0, "d5", "confirmed", None)]                # prior unknown: the same again
    log = _log(*presses)
    adj = _seated(_regular(12))
    t0 = datetime.fromisoformat(T0)
    adj["d7"]["keyed_at_utc"] = (t0 + timedelta(seconds=160)).isoformat()   # re-keyed, NOT logged
    adj["d7"]["verdict_class"] = "hotspot"                                    # ...a class pick
    r = adjudication_throughput(adj, keypress_log=log)
    rk = r["rekeys"]
    assert (rk["cleared"], rk["after_clear"], rk["changed"], rk["repeat"], rk["refined"]) == (1, 1, 1, 1, 1)
    assert rk["n"] == 5 and "unknown" not in rk
    assert rk["second_look_seconds"] == 10.0 + 10.0 + 10.0 + 10.0 and rk["seconds_by_kind"]["refined"] == 10.0


def test_an_exact_duplicate_log_line_is_one_keypress_not_a_shared_instant():
    """A concatenated or restored log can hold a line twice. Two keys
    cannot share a microsecond, but one key written twice did not."""
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(12)]
    log = _log(*presses)
    log["entries"].append(dict(log["entries"][5]))
    adj = _seated(_regular(12))
    r = adjudication_throughput(adj, keypress_log=log)
    assert r["keypress_log"]["duplicates"] == 1 and r["keypress_log"]["keypresses"] == 12
    assert r["keypresses_timed"] == 12 and r["verdicts_timed"] == 12
    assert r["keypresses_excluded_shared"] == 0 and r["mean_s_per_verdict"] == 10.0


def test_a_record_and_a_log_line_at_the_same_instant_with_different_ids_are_a_shared_instant():
    """Dedup is on (id, instant) — on the instant alone the record would be
    dropped silently and the log line kept as timed."""
    t0 = datetime.fromisoformat(T0)
    adj = {"dA": {"verdict": "confirmed", "keyed_at_utc": (t0 + timedelta(seconds=50)).isoformat()}}
    r = adjudication_throughput(adj, keypress_log=_log((50.0, "dB", "confirmed", None), actor=None))
    assert r["keypresses_excluded_shared"] == 2 and r["verdicts_excluded_shared_instant"] == 1
    assert r["keypresses_timed"] == 0 and r["verdicts_timed"] == 0


def test_an_interval_belongs_to_the_item_its_keypress_ended_at():
    """The stated basis of the per-item figures, pinned directly: ten
    intervals all ending at one item are one item (no rate), not ten."""
    from tnv.adjudication_throughput import rates_at_gap

    t0 = datetime.fromisoformat(T0)
    ivs = [{"seconds": 10.0, "from_id": f"f{i}", "to_id": "t",
            "from_utc": (t0 + timedelta(seconds=20 * i)).isoformat(),
            "to_utc": (t0 + timedelta(seconds=20 * i + 10)).isoformat(), "actor": None}
           for i in range(10)]
    row = rates_at_gap(ivs, 300.0, n_timed=20)
    assert row["n_items"] == 1 and row["status"] == "not_measurable"
    assert row["working_seconds"] == 100.0


def test_the_tails_threshold_counts_items_too():
    """20 items keyed C then digit = 40 presses, 39 intervals, 19 timed
    items (the first stays untimed): indicative, tails withheld — an
    interval count would print them as measured."""
    presses = []
    for i in range(20):
        presses += [(i * 10.0, f"d{i}", "confirmed", None),
                    (i * 10.0 + 4.0, f"d{i}", "confirmed", {"verdict": "confirmed", "verdict_class": None})]
    log = _log(*presses)
    for e in log["entries"][1::2]:
        e["verdict_class"] = "hotspot"
    r = adjudication_throughput({}, keypress_log=log)
    assert r["n_intervals"] == 38 and r["n_items"] == 19
    assert r["status"] == "indicative" and r["p75_s_per_verdict"] is None


def test_cli_says_an_unreadable_log_out_loud_and_does_not_exit_0(tmp_path, capsys):
    site = _site_with(tmp_path, _seated(_regular(12)))
    (site / "review_queue" / "keypresses.jsonl").mkdir()
    assert cli([str(site)]) == 1
    out = capsys.readouterr().out
    assert "keypress log UNREADABLE" in out and "from the records alone" in out
    assert "MEAN seconds per verdict" in out                     # the records still print
    assert cli([str(site), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["keypress_log"]["read_error"]


def test_log_bookkeeping_is_printed_and_a_malformed_line_is_counted_not_zeroed():
    log = _log(*((i * 10.0, f"d{i}", "confirmed", None) for i in range(12)))
    log["malformed"] = 2
    log["entries"].append({"keyed_at_utc": "not a time", "detection_id": "x", "verdict": "unsure"})
    r = adjudication_throughput({}, keypress_log=log)
    assert r["keypress_log"] == {"present": True, "read_error": None, "keypresses": 12,
                                 "malformed": 2, "unparsable": 1, "duplicates": 0}
    assert r["verdicts_total"] == 0 and r["keypresses_timed"] == 12
    assert r["mean_s_per_verdict"] == 10.0
    text = format_report(r)
    assert "keypresses in log                 12" in text
    assert "2 malformed lines, 1 unreadable instants" in text


def test_without_a_log_the_report_is_unchanged_and_says_nothing_about_one():
    r = adjudication_throughput(_regular(12))
    assert r["keypress_log"] == {"present": False, "read_error": None, "keypresses": 0,
                                 "malformed": 0, "unparsable": 0, "duplicates": 0}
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
    assert r["n_intervals"] == 16 and r["n_items"] == 8 and r["n_items_untimed"] == 1
    assert r["status"] == "not_measurable" and r["mean_s_per_verdict"] is None
    assert "NOT MEASURABLE: fewer than 10 timed items with a verdict" in format_report(r)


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


# --------------------------------------------------------------------------- #
# How sure is the mean? A bootstrap band over SITTINGS (else items, optimistic)
# --------------------------------------------------------------------------- #

def _sittings(*per_sitting: tuple, break_s: float = 1000.0, actor="operator:a") -> dict:
    """``(n_items, step_s)`` per sitting → one record per item, sittings
    separated by a real break (default 1,000 s > the 15-minute floor). The
    first item of each sitting is untimed."""
    t0 = datetime.fromisoformat(T0)
    adj: dict = {}
    t = 0.0
    for s, (n, step) in enumerate(per_sitting):
        for i in range(n):
            adj[f"s{s}i{i}"] = {"verdict": "confirmed", "actor": actor,
                                "keyed_at_utc": (t0 + timedelta(seconds=t)).isoformat()}
            t += step
        t += break_s
    return adj


def test_the_band_is_resampled_over_sittings_when_there_are_five_and_brackets_the_mean():
    from tnv.adjudication_throughput import MIN_SITTINGS_FOR_CI

    # five sittings of 11 items: 5, 25, 5, 25, 5 s per verdict
    adj = _sittings(*[(11, s) for s in (5.0, 25.0, 5.0, 25.0, 5.0)])
    r = adjudication_throughput(adj)
    assert r["n_sittings"] == 5 == MIN_SITTINGS_FOR_CI and r["n_items"] == 50
    assert r["mean_s_per_verdict"] == 13.0
    ci = r["ci"]
    assert ci["basis"] == "sittings" and ci["status"] == "rough" and ci["n_sittings"] == 5
    assert ci["low"] < 13.0 < ci["high"]
    # Sittings this different give a wide band: the all-5 s and all-25 s
    # resamples are each (1/5)^5-rare, but mixes of 1:4 are common.
    assert ci["low"] <= 9.0 and ci["high"] >= 17.0
    assert [s["mean_s"] for s in ci["sittings"]] == [5.0, 25.0, 5.0, 25.0, 5.0]
    text = format_report(r)
    assert "95 % band                  5.0 – 21.0 s   (bootstrap over 5 sittings, 2,000 resamples — ROUGH below 15" in text
    assert "misses mostly ABOVE the band" in text and "OPTIMISTIC" not in text
    assert "per sitting             5.0 s (10) · 25.0 s (10) · 5.0 s (10) · 25.0 s (10) · 5.0 s (10)" in text
    assert "NOT by its share of the queue" in text
    assert "hours per 1,000 verdicts        3.61   (band 1.4 – 5.8, ROUGH)" in text


def test_fifteen_sittings_make_a_firm_band():
    adj = _sittings(*[(11, 5.0 + (s % 3) * 5.0) for s in range(15)])
    r = adjudication_throughput(adj)
    assert r["ci"]["status"] == "sittings" and r["ci"]["n_sittings"] == 15
    text = format_report(r)
    assert "the band to quote a range from" in text and "ROUGH" not in text


def test_a_long_look_over_the_gap_does_not_end_a_sitting():
    """🔴 Measurement review: every interval over the gap used to start a
    new sitting, so one 400 s look per rank turned the owner's three-rank
    sample into six "sittings" and a band labelled fit to quote from. A
    sitting ends at a REAL break — twice the gap, never under 15 min."""
    from tnv.adjudication_throughput import sitting_break_s

    assert sitting_break_s(300.0) == 900.0 and sitting_break_s(600.0) == 1200.0
    assert sitting_break_s(math.inf) == math.inf
    t0 = datetime.fromisoformat(T0)
    adj: dict = {}
    t = 0.0
    for rank in range(3):
        for i in range(12):
            adj[f"r{rank}i{i}"] = {"verdict": "confirmed", "actor": "operator:a",
                                   "keyed_at_utc": (t0 + timedelta(seconds=t)).isoformat()}
            t += 10.0 if i != 5 else 400.0            # one long look per rank
        t += 1000.0                                   # a real break between ranks
    r = adjudication_throughput(adj)
    assert r["headline"]["dropped_intervals"] == 5    # 3 looks + 2 breaks
    assert r["n_sittings"] == 3
    assert r["ci"]["basis"] == "items" and r["ci"]["status"] == "optimistic"
    # ...and the looks are still dropped from the timing, as before
    assert r["mean_s_per_verdict"] == 10.0


def test_below_five_sittings_the_band_is_over_items_and_says_optimistic():
    adj = _sittings((11, 5.0), (11, 25.0), (11, 5.0))        # the owner's three-rank sample
    r = adjudication_throughput(adj)
    assert r["n_sittings"] == 3 and r["mean_s_per_verdict"] == pytest.approx(35.0 / 3)
    ci = r["ci"]
    assert ci["basis"] == "items" and ci["status"] == "optimistic" and ci["n_items"] == 30
    assert ci["low"] < r["mean_s_per_verdict"] < ci["high"]
    text = format_report(r)
    assert "95 % band                  8.3 – 15.0 s   (bootstrap over 30 ITEMS — 3 sittings is too few to resample (needs 5)" in text
    assert "this band is OPTIMISTIC" in text
    # The label rides on the hours line too — the line people copy.
    hours = [line for line in text.splitlines() if line.startswith("hours per 1,000 verdicts")][0]
    assert hours.endswith("(band 2.3 – 4.2, OPTIMISTIC)")
    assert "per sitting             5.0 s (10) · 25.0 s (10) · 5.0 s (10)" in text


def test_the_sittings_band_is_wider_than_the_item_band_when_sittings_differ():
    """The reason the unit matters: items inside a sitting are alike, so
    resampling items hides the between-sitting spread."""
    from tnv.adjudication_throughput import bootstrap_ci, item_times, _intervals_per_actor, timed_keypresses

    adj = _sittings(*[(11, s) for s in (5.0, 25.0, 5.0, 25.0, 5.0)])
    presses = timed_keypresses(adj)["keypresses"]
    intervals, _ = _intervals_per_actor(presses)
    items = item_times(intervals, 300.0)["items"]
    over_sittings = bootstrap_ci(items)
    over_items = bootstrap_ci(items, min_sittings=99)
    assert over_items["basis"] == "items" and over_sittings["basis"] == "sittings"
    assert (over_sittings["high"] - over_sittings["low"]) > 1.5 * (over_items["high"] - over_items["low"])


def test_the_band_is_deterministic_run_to_run_and_moves_with_the_seed():
    from tnv.adjudication_throughput import bootstrap_ci, item_times, _intervals_per_actor, timed_keypresses

    # Seven sittings with distinct means, so the resample means are not a
    # handful of discrete values and a different seed lands elsewhere.
    adj = _sittings(*[(11, s) for s in (4.0, 7.0, 10.0, 13.0, 16.0, 19.0, 22.0)])
    intervals, _ = _intervals_per_actor(timed_keypresses(adj)["keypresses"])
    items = item_times(intervals, 300.0)["items"]
    a, b = bootstrap_ci(items), bootstrap_ci(items)
    assert (a["low"], a["high"]) == (b["low"], b["high"])
    # The seed is used: with three resamples the band is the min and max of
    # three draws, and five seeds cannot all agree on them.
    bands = {(bootstrap_ci(items, seed=s, resamples=3)["low"],
              bootstrap_ci(items, seed=s, resamples=3)["high"]) for s in range(5)}
    assert len(bands) > 1
    assert adjudication_throughput(adj)["ci"] == a


def test_no_band_when_the_mean_is_not_measurable():
    r = adjudication_throughput(_regular(5))
    assert r["status"] == "not_measurable" and r["ci"] is None
    assert "band" not in format_report(r)


def test_a_sitting_holding_only_a_cleared_item_adds_seconds_but_no_verdict():
    from tnv.adjudication_throughput import bootstrap_ci

    items = {f"v{i}": {"seconds": 10.0, "verdict": True, "sitting": ("a", i // 3)} for i in range(15)}
    items["c"] = {"seconds": 40.0, "verdict": False, "sitting": ("a", 9)}
    ci = bootstrap_ci(items)
    # Six sittings hold items, but only five hold a VERDICT: the sixth
    # does not count toward the floor (it still contributes its seconds).
    assert ci["basis"] == "sittings" and ci["n_sittings"] == 5 and ci["n_items"] == 15
    assert ci["sittings"][-1] == {"mean_s": None, "verdicts": 0, "seconds": 40.0}
    assert bootstrap_ci(items, min_sittings=6)["basis"] == "items"
    assert bootstrap_ci(items, resamples=0)["status"] == "not_computable"
    # every resample mean is ≥ 10 (each verdict item is exactly 10 s and
    # the cleared item only adds seconds), and above 10 whenever sitting 9 is drawn
    assert ci["low"] >= 10.0 and ci["high"] > 10.0
    assert bootstrap_ci({"c": {"seconds": 40.0, "verdict": False, "sitting": ("a", 0)}})["status"] == "not_computable"


def test_item_times_assigns_an_item_to_the_sitting_of_its_first_counted_interval():
    from tnv.adjudication_throughput import item_times, _intervals_per_actor, timed_keypresses

    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(6)]
    presses += [(1000.0, "d2", "rejected", {"verdict": "confirmed", "verdict_class": None}),
                (1010.0, "d9", "confirmed", None)]
    intervals, _ = _intervals_per_actor(timed_keypresses({}, _log(*presses))["keypresses"])
    it = item_times(intervals, 300.0)
    assert it["items"]["d2"]["sitting"] == ("operator:a", 0)    # re-keyed in sitting 1, timed in 0
    assert it["items"]["d9"]["sitting"] == ("operator:a", 1)
    assert it["n_sittings"] == 2 and it["items"]["d2"]["seconds"] == 10.0   # the re-key's interval was the break


def test_the_zero_verdict_redraw_is_exercised_and_counted():
    """Two units, one of them a cleared item: a resample drawing the cleared
    unit twice has no verdict and is redrawn, not divided by zero and not
    dropped from the count."""
    from tnv.adjudication_throughput import bootstrap_ci

    ci = bootstrap_ci({"v": {"seconds": 10.0, "verdict": True, "sitting": ("a", 0)},
                       "c": {"seconds": 30.0, "verdict": False, "sitting": ("a", 1)}})
    assert ci["basis"] == "items" and ci["redrawn"] > 0 and ci["resamples"] == 2000
    assert (ci["low"], ci["high"]) == (10.0, 40.0)         # v+v → 10; v+c → 40


def test_the_ratio_of_sums_not_the_mean_of_sitting_means():
    """Three sittings, unequal verdict counts: A = 3 verdicts at 10 s,
    B = C = 6 at 20 s. The resample {A, B, B} is 270 s / 15 verdicts =
    18 s; a mean of sitting means would say 16.67 s. Level 0.2 reads the
    40th and 60th percentiles, both inside that resample's 26–70 % span."""
    from tnv.adjudication_throughput import bootstrap_ci

    items = {}
    for i in range(3):
        items[f"a{i}"] = {"seconds": 10.0, "verdict": True, "sitting": ("a", 0)}
    for s in (1, 2):
        for i in range(6):
            items[f"s{s}i{i}"] = {"seconds": 20.0, "verdict": True, "sitting": ("a", s)}
    ci = bootstrap_ci(items, level=0.2, min_sittings=3)
    assert ci["basis"] == "sittings" and (ci["low"], ci["high"]) == (18.0, 18.0)


def test_sittings_are_counted_per_actor():
    from tnv.adjudication_throughput import item_times, _intervals_per_actor, timed_keypresses

    adj = _sittings((11, 5.0), (11, 25.0), actor="operator:a")
    for did, rec in _sittings((11, 5.0), (11, 25.0), actor="operator:b").items():
        rec["keyed_at_utc"] = (datetime.fromisoformat(rec["keyed_at_utc"]) + timedelta(seconds=1)).isoformat()
        adj["b" + did] = rec
    intervals, n_timelines = _intervals_per_actor(timed_keypresses(adj)["keypresses"])
    it = item_times(intervals, 300.0)
    assert n_timelines == 2 and it["n_sittings"] == 4
    assert {r["sitting"] for r in it["items"].values()} == {
        ("operator:a", 0), ("operator:a", 1), ("operator:b", 0), ("operator:b", 1)}
    assert adjudication_throughput(adj)["n_sittings"] == 4


def test_an_item_counted_in_two_sittings_belongs_to_the_first():
    from tnv.adjudication_throughput import item_times, _intervals_per_actor, timed_keypresses

    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(6)]
    presses += [(1000.0, "d9", "confirmed", None),                 # ends the 950 s break: untimed
                (1010.0, "d2", "rejected", {"verdict": "confirmed", "verdict_class": None})]
    intervals, _ = _intervals_per_actor(timed_keypresses({}, _log(*presses))["keypresses"])
    it = item_times(intervals, 300.0)
    assert it["items"]["d2"] == {"seconds": 20.0, "verdict": True, "sitting": ("operator:a", 0)}
    assert "d9" not in it["items"] and it["n_sittings"] == 1      # d9 ended the break: not timed


def test_four_sittings_are_still_too_few():
    r = adjudication_throughput(_sittings(*[(11, s) for s in (5.0, 25.0, 5.0, 25.0)]))
    assert r["n_sittings"] == 4 and r["ci"]["basis"] == "items" and r["ci"]["status"] == "optimistic"
    assert "4 sittings is too few to resample (needs 5)" in format_report(r)


# --------------------------------------------------------------------------- #
# The self-check: the keyed row's share of its own interval, per KEYPRESS
# --------------------------------------------------------------------------- #

def _paired(n: int = 13, step_s: float = 10.0, on_item: float | None = 10.0) -> dict:
    """n verdicts step_s apart, each keypress carrying on_item_since_key_s
    (None = absent). The first keypress starts the timeline; the other
    n − 1 pair with a step_s interval."""
    adj = _seated(_regular(n, step_s))
    if on_item is not None:
        for rec in adj.values():
            rec["on_item_since_key_s"] = on_item
    return adj


def test_consecutive_auto_advanced_keypresses_have_the_row_current_for_the_whole_interval():
    r = adjudication_throughput(_paired())
    chk = r["on_item_check"]
    assert chk["n"] == 12 and chk["on_item_share"] == 1.0 and chk["status"] == "on_row"
    assert chk["other_row_seconds"] == 0.0 and chk["n_over"] == 0
    text = format_report(r)
    assert "self-check: keyed row current   n 12 keypresses   100 % of their interval time   (0 % = 0.0 min with another row, or none, current: the row keyed next, the row just keyed, browsing, scrolling)" in text
    assert "all the check can see" in text and "⚠️ most of the interval time" not in text


def test_browsing_is_warned_about_and_alters_no_figure():
    """Half of every interval had another row current (rows browsed and not
    keyed): the costing mean stays 10 s — labour per verdict — but the report
    says half of it was browsing."""
    r = adjudication_throughput(_paired(on_item=5.0))
    assert r["mean_s_per_verdict"] == 10.0                 # unchanged by the check
    chk = r["on_item_check"]
    assert chk["on_item_share"] == 0.5 and chk["status"] == "browsing"
    assert chk["other_row_seconds"] == 60.0 and chk["interval_seconds"] == 120.0
    text = format_report(r)
    assert "50 % of their interval time   (50 % = 1.0 min with another row" in text
    assert "⚠️ most of the interval time had another row current" in text
    assert "not time on the verdict" not in text and "cannot say which" in text
    assert "MEAN seconds per verdict        10.0" in text


def test_the_share_is_time_weighted_not_a_median():
    """13 of 29 keypresses with 60 s of browsing before a 4 s look, 16 clean
    10 s ones: a median of the per-keypress ratios reads 1.0 ("agree");
    the time-weighted share is the truth, 73 % browsing."""
    t0 = datetime.fromisoformat(T0)
    adj: dict = {}
    t = 0.0
    adj["d0"] = {"verdict": "confirmed", "actor": "operator:a", "keyed_at_utc": t0.isoformat()}
    for i in range(1, 30):
        browse = 60.0 if i <= 13 else 0.0
        t += browse + (4.0 if browse else 10.0)
        adj[f"d{i}"] = {"verdict": "confirmed", "actor": "operator:a",
                        "keyed_at_utc": (t0 + timedelta(seconds=t)).isoformat(),
                        "on_item_since_key_s": 4.0 if browse else 10.0}
    chk = adjudication_throughput(adj)["on_item_check"]
    assert chk["n"] == 29 and chk["status"] == "browsing"
    assert chk["on_item_share"] == pytest.approx((13 * 4.0 + 16 * 10.0) / (13 * 64.0 + 16 * 10.0))


def test_a_mixed_sitting_is_named_as_such_and_the_boundaries_hold():
    from tnv.adjudication_throughput import ON_ITEM_BROWSING_BELOW, ON_ITEM_ON_ROW_FROM

    assert (ON_ITEM_ON_ROW_FROM, ON_ITEM_BROWSING_BELOW) == (0.9, 0.7)
    r = adjudication_throughput(_paired(on_item=8.0))
    assert r["on_item_check"]["status"] == "mixed" and "a little more than time on the row" in format_report(r)
    assert adjudication_throughput(_paired(on_item=9.0))["on_item_check"]["status"] == "on_row"
    assert adjudication_throughput(_paired(on_item=7.0))["on_item_check"]["status"] == "mixed"
    assert adjudication_throughput(_paired(on_item=6.99))["on_item_check"]["status"] == "browsing"


def test_pairs_are_per_keypress_so_a_re_keyed_item_has_two_and_the_c_then_digit_path_is_honest():
    """C at 10 s (row current the whole 10 s), the next row current 6 s,
    Up, digit 2 s later: the digit's window is 8 s with the item current
    for 2 — the 6 s were on the next row, which is exactly what the field
    says, with no per-item shifting."""
    t0 = datetime.fromisoformat(T0)
    presses = [(0.0, "d0", "confirmed", None)]
    t = 0.0
    for i in range(1, 13):
        t += 10.0
        presses.append((t, f"d{i}", "confirmed", None))                 # C
        t += 8.0
        presses.append((t, f"d{i}", "confirmed", {"verdict": "confirmed", "verdict_class": None}))  # digit
    log = _log(*presses)
    for k, e in enumerate(log["entries"]):
        if k == 0:
            continue
        e["on_item_since_key_s"] = 10.0 if k % 2 == 1 else 2.0
        if k % 2 == 0:
            e["verdict_class"] = "hotspot"
    adj = {f"d{i}": {"verdict": "confirmed", "verdict_class": "hotspot", "actor": "operator:a",
                     "keyed_at_utc": (t0 + timedelta(seconds=18.0 * i)).isoformat()}
           for i in range(1, 13)}
    adj["d0"] = {"verdict": "confirmed", "actor": "operator:a", "keyed_at_utc": t0.isoformat()}
    chk = adjudication_throughput(adj, keypress_log=log)["on_item_check"]
    assert chk["n"] == 24                                     # two keypresses per item
    assert chk["interval_seconds"] == 12 * 18.0 and chk["on_item_seconds"] == 12 * 12.0
    assert chk["other_row_seconds"] == 12 * 6.0
    assert chk["on_item_share"] == pytest.approx(144.0 / 216.0) and chk["status"] == "browsing"


def test_the_record_wins_over_the_log_line_of_the_same_keypress_and_the_log_fills_the_rest():
    adj = _paired(on_item=None)
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(13)]
    log = _log(*presses)
    for e in log["entries"]:
        e["on_item_since_key_s"] = 4.0
    adj["d5"]["on_item_since_key_s"] = 10.0
    chk = adjudication_throughput(adj, keypress_log=log)["on_item_check"]
    assert chk["n"] == 12 and chk["on_item_seconds"] == 11 * 4.0 + 10.0


def test_a_value_over_its_interval_is_counted_and_clipped():
    adj = _paired()
    adj["d7"]["on_item_since_key_s"] = 30.0
    chk = adjudication_throughput(adj)["on_item_check"]
    assert chk["n_over"] == 1 and chk["on_item_seconds"] == 120.0 and chk["on_item_share"] == 1.0
    assert "1 over the interval, clipped" in format_report(adjudication_throughput(adj))


def test_too_few_pairs_print_no_share_and_an_untimed_or_dropped_keypress_does_not_pair():
    adj = _paired(n=12, on_item=None)                       # measurable: 11 items...
    for i in range(1, 8):
        adj[f"d{i}"]["on_item_since_key_s"] = 10.0           # ...but only 7 keypresses carry the field
    r = adjudication_throughput(adj)
    assert r["status"] == "indicative" and r["on_item_check"] == {
        "n": 7, "n_over": 0, "interval_seconds": 70.0, "on_item_seconds": 70.0,
        "other_row_seconds": 0.0, "on_item_share": None, "status": "not_computable",
        "n_split": 0, "split_interval_seconds": 0.0, "split_other_seconds": 0.0,
        "next_keyed_seconds": 0.0, "just_keyed_seconds": 0.0, "browsing_seconds": 0.0,
        "no_row_seconds": 0.0, "n_unsplit": 7, "unsplit_other_seconds": 0.0, "n_oversum": 0,
        "browsing_share": None, "status_split": None}
    assert "self-check: keyed row current   n 7 keypresses   (too few to quote; needs 10)" in format_report(r)
    bare = adjudication_throughput(_paired(on_item=None))
    assert bare["on_item_check"]["n"] == 0 and "self-check" not in format_report(bare)
    # the timeline's first keypress has no interval; a keypress over the gap has none within it
    adj = _paired()
    t0 = datetime.fromisoformat(T0)
    adj["x"] = {"verdict": "confirmed", "actor": "operator:a", "on_item_since_key_s": 400.0,
                "keyed_at_utc": (t0 + timedelta(seconds=520)).isoformat()}
    assert adjudication_throughput(adj)["on_item_check"]["n"] == 12
    # the pairs are the costing mean's population: a sitting-first item's
    # digit interval is untimed for the mean, so it is out of the check too
    presses = [(0.0, "d0", "confirmed", None),
               (4.0, "d0", "confirmed", {"verdict": "confirmed", "verdict_class": None})]
    presses += [(10.0 * i, f"d{i}", "confirmed", None) for i in range(1, 13)]
    log = _log(*presses)
    for e in log["entries"]:
        e["on_item_since_key_s"] = 4.0 if e["detection_id"] == "d0" else 10.0
    log["entries"][1]["verdict_class"] = "hotspot"
    r = adjudication_throughput({}, keypress_log=log)
    assert r["n_items_untimed"] == 1 and r["on_item_check"]["n"] == 12
    assert r["on_item_check"]["on_item_share"] == 1.0


def test_a_bad_value_is_not_paired():
    adj = _paired()
    adj["d3"]["on_item_since_key_s"] = -1.0
    adj["d4"]["on_item_since_key_s"] = "7"
    adj["d6"]["on_item_since_key_s"] = True
    chk = adjudication_throughput(adj)["on_item_check"]
    assert chk["n"] == 9 and chk["status"] == "not_computable"


def test_the_self_check_is_json_serialisable_from_the_cli(tmp_path, capsys):
    site = _site_with(tmp_path, _paired())
    assert cli([str(site), "--json"]) == 0
    chk = json.loads(capsys.readouterr().out)["on_item_check"]
    assert chk["status"] == "on_row" and chk["n"] == 12


# --------------------------------------------------------------------------- #
# The queue-weighted mean: rank bands weighted by their share of the queue
# --------------------------------------------------------------------------- #

def _ranked(*sittings: tuple, queue_n: int = 500) -> tuple:
    """``(first_rank, n_items, step_s)`` per sitting → (adjudications, queue_ranks).
    Items are named by rank; sittings are separated by a real break."""
    t0 = datetime.fromisoformat(T0)
    adj: dict = {}
    t = 0.0
    for first, n, step in sittings:
        for i in range(n):
            adj[f"r{first + i}"] = {"verdict": "confirmed", "actor": "operator:a",
                                    "keyed_at_utc": (t0 + timedelta(seconds=t)).isoformat()}
            t += step
        t += 1000.0
    ranks = {"n": queue_n, "rank_of": {f"r{i}": i for i in range(queue_n)}}
    return adj, ranks


def _systematic(step_rank: int = 5, queue_n: int = 500, seconds=lambda rank: 25.0 if rank < 100 else 9.0) -> tuple:
    """Every ``step_rank``-th item of the queue, keyed in one sitting with
    the per-rank seconds given."""
    t0 = datetime.fromisoformat(T0)
    adj: dict = {}
    t = 0.0
    for k, rank in enumerate(range(0, queue_n, step_rank)):
        if k:
            t += seconds(rank)                        # the time spent on THIS item, before its key
        adj[f"r{rank}"] = {"verdict": "confirmed", "actor": "operator:a",
                           "keyed_at_utc": (t0 + timedelta(seconds=t)).isoformat()}
    return adj, {"n": queue_n, "rank_of": {f"r{i}": i for i in range(queue_n)}}


def test_three_clusters_re_weight_to_exactly_the_pooled_mean_and_the_report_says_so():
    """🔴 The measurement review's finding: 35 items at ranks 0, 250 and 450
    fill three of five equal bands with equal counts, so the "queue-weighted"
    figure IS the pooled mean, never reads measured, and the report must say
    re-weighting changed nothing rather than suggest a correction was made."""
    adj, ranks = _ranked((0, 35, 25.0), (250, 35, 10.0), (450, 35, 9.0))
    r = adjudication_throughput(adj, queue_ranks=ranks)
    rw = r["rank_weighted"]
    assert rw["status"] == "partial" and rw["covered_share"] == pytest.approx(0.6)
    assert rw["weighted_mean_s"] == pytest.approx(r["mean_s_per_verdict"])
    assert rw["same_as_pooled"] is True
    assert [b["status"] for b in rw["bands"]] == ["measured", "untimed", "measured", "untimed", "measured"]
    text = format_report(r, queue_size=500)
    assert "PARTIAL: the mean over the bands timed (60 % of the queue), NOT the queue mean — band(s) 2, 4 not held — re-weighting changed NOTHING" in text
    assert "by band: ranks 0–99: 25.0 s (34) · ranks 100–199: untimed · ranks 200–299: 10.0 s (34)" in text
    assert "a SYSTEMATIC sample" in text
    assert "(500 items at the SAMPLE mean — not the queue's;" in text


def test_a_systematic_sample_holds_every_band_and_the_queue_hours_use_the_weighted_mean():
    adj, ranks = _systematic()                       # 100 items; 20 per band; band 1 = 25 s, the rest 9 s
    r = adjudication_throughput(adj, queue_ranks=ranks)
    rw = r["rank_weighted"]
    assert rw["status"] == "measured" and rw["covered_share"] == pytest.approx(1.0)
    assert [b["verdicts"] for b in rw["bands"]] == [19, 20, 20, 20, 20]      # the first item is untimed
    assert rw["weighted_mean_s"] == pytest.approx(0.2 * 25.0 + 0.8 * 9.0)   # 12.2: the queue's mix
    assert r["mean_s_per_verdict"] == pytest.approx((19 * 25.0 + 80 * 9.0) / 99)   # the sample's: 12.07
    assert rw["same_as_pooled"] is False
    assert rw["low"] is not None and rw["low"] <= rw["weighted_mean_s"] <= rw["high"]
    text = format_report(r, queue_size=500)
    assert "← the costing figure for THIS queue (every band held)" in text
    assert "band 12.2 – 12.2 s (items within bands; OPTIMISTIC)" in text or "(items within bands; OPTIMISTIC)" in text
    assert "hours for this queue             1.7   (500 items at the queue-weighted mean; 1.7 at the sample mean;" in text


def test_unequal_bands_are_weighted_by_share_and_an_item_lands_in_the_band_it_is_labelled_with():
    """🔴 Test review: the band an item was COUNTED in (rank·bands//n) and the
    band it was LABELLED with (b·n//bands) disagreed whenever n % bands != 0.
    A 23-item queue in two bands: ranks 0–10 (11 of 23) and 11–22 (12 of 23);
    rank 11 belongs to band 2."""
    adj, ranks = _ranked((0, 11, 20.0), (11, 12, 10.0), queue_n=23)
    r = adjudication_throughput(adj, queue_ranks=ranks, rank_bands=2)
    rw = r["rank_weighted"]
    assert [(b["rank_from"], b["rank_to"]) for b in rw["bands"]] == [(0, 10), (11, 22)]
    assert [b["verdicts"] for b in rw["bands"]] == [10, 11]                  # r0 and r11 start sittings: untimed
    assert rw["status"] == "measured"
    assert rw["weighted_mean_s"] == pytest.approx((11 * 20.0 + 12 * 10.0) / 23)
    # the boundary at a divisible queue too: rank 99 in band 1, rank 100 in band 2
    adj, ranks = _ranked((90, 10, 10.0), (100, 11, 30.0))
    rw = adjudication_throughput(adj, queue_ranks=ranks)["rank_weighted"]
    assert rw["bands"][0]["verdicts"] == 9 and rw["bands"][1]["verdicts"] == 10   # r90, r100 start sittings
    assert rw["bands"][0]["mean_s"] == 10.0 and rw["bands"][1]["mean_s"] == 30.0


def test_a_cleared_item_s_seconds_go_to_its_band_numerator_not_its_denominator():
    """Consistent with the pooled mean (its 2026-10-20 fix): the look cost
    time, the item produced no verdict. x (rank 7) is cleared at 24 s, so
    its 24 s are band 1's and r10's interval shrinks to 1 s."""
    adj, ranks = _systematic()
    presses = []
    t = 0.0
    for k, rank in enumerate(range(0, 500, 5)):
        if k:
            t += 25.0 if rank < 100 else 9.0
        presses.append((t, f"r{rank}", "confirmed", None))
    presses.append((24.0, "x", None, {"verdict": "confirmed", "verdict_class": None}))
    ranks["rank_of"]["x"] = 7
    r = adjudication_throughput(adj, keypress_log=_log(*presses), queue_ranks=ranks)
    rw = r["rank_weighted"]
    assert r["n_unresolved"] == 1
    band1 = rw["bands"][0]
    assert band1["verdicts"] == 19 and band1["seconds"] == pytest.approx(24.0 + 1.0 + 18 * 25.0)
    assert band1["mean_s"] == pytest.approx(475.0 / 19)
    assert rw["weighted_mean_s"] == pytest.approx(0.2 * 475.0 / 19 + 0.8 * 9.0)


def test_a_timed_item_not_in_the_queue_is_counted_and_a_re_captured_queue_is_named():
    adj, ranks = _systematic()
    t0 = datetime.fromisoformat(T0)
    adj["old-run-7"] = {"verdict": "confirmed", "actor": "operator:a",
                        "keyed_at_utc": (t0 + timedelta(seconds=30.0)).isoformat()}   # inside the sitting
    r = adjudication_throughput(adj, queue_ranks=ranks)
    rw = r["rank_weighted"]
    assert rw["n_unranked"] == 1 and rw["n_ranked"] == 99 and rw["stale_queue"] is False
    assert "(1 timed items not in the queue, left out)" in format_report(r)
    # every timed id absent from the queue: the queue was re-captured
    stale = {"n": 500, "rank_of": {f"q{i}": i for i in range(500)}}
    r = adjudication_throughput(adj, queue_ranks=stale)
    assert r["rank_weighted"]["status"] == "not_computable" and r["rank_weighted"]["stale_queue"] is True
    assert "the queue was re-captured after the timing, so ranks are unknown" in format_report(r)


def test_the_band_keeps_each_bands_verdict_count_and_a_stale_queue_is_said_even_when_bands_are_held():
    """Re-check: a band at the 10-verdict floor with clears used to drop out
    of its own resamples (the upper edge equalled the point estimate); and a
    mostly re-captured queue was named only when nothing was computable."""
    from tnv.adjudication_throughput import rank_weighted

    items = {f"v{i}": {"seconds": 20.0 + i, "verdict": True, "sitting": ("a", 0)} for i in range(10)}
    items.update({f"c{i}": {"seconds": 30.0, "verdict": False, "sitting": ("a", 0)} for i in range(5)})
    ranks = {"n": 15, "rank_of": {k: i for i, k in enumerate(items)}}
    rw = rank_weighted(items, ranks, 1)
    assert rw["status"] == "measured" and rw["low"] < rw["weighted_mean_s"] < rw["high"]
    assert rw["high"] > rw["weighted_mean_s"] + 0.5           # the point estimate is inside, not the edge
    adj, ranks = _systematic()
    t0 = datetime.fromisoformat(T0)
    stale = {"n": 500, "rank_of": {f"r{i}": i for i in range(0, 100, 5)}}   # only 20 of the 100 ids remain
    r = adjudication_throughput(adj, queue_ranks=stale)
    rw = r["rank_weighted"]
    assert rw["stale_queue"] is True and rw["n_unranked"] == 80 and rw["status"] == "partial"
    assert "the queue was re-captured after most of the timing" in format_report(r)


def test_a_thin_band_is_named_and_left_out():
    adj, ranks = _ranked((0, 35, 25.0), (250, 5, 10.0), (450, 35, 9.0))       # band 3 holds 4 timed verdicts
    rw = adjudication_throughput(adj, queue_ranks=ranks)["rank_weighted"]
    assert [b["status"] for b in rw["bands"]] == ["measured", "untimed", "thin", "untimed", "measured"]
    assert rw["covered_share"] == pytest.approx(0.4) and rw["weighted_mean_s"] == pytest.approx(17.0)
    text = format_report(adjudication_throughput(adj, queue_ranks=ranks))
    assert "band(s) 2, 3 thin, 4 not held" in text and "ranks 200–299: 10.0 s (4) thin" in text


def test_no_queue_file_prints_no_queue_mean_and_too_few_per_band_is_not_computable():
    adj, ranks = _ranked((0, 12, 10.0))
    r = adjudication_throughput(adj)
    assert r["rank_weighted"]["status"] == "not_computable" and r["rank_weighted"]["queue_n"] is None
    assert "queue-weighted" not in format_report(r)
    adj, ranks = _ranked((0, 5, 10.0), (100, 5, 10.0), (200, 5, 10.0))      # 12 verdicts, no band with 10
    r = adjudication_throughput(adj, queue_ranks=ranks)
    assert r["rank_weighted"]["status"] == "not_computable" and r["status"] == "indicative"
    assert "not computable: no band holds 10 timed verdicts" in format_report(r)


def test_queue_ranks_reads_file_order_first_occurrence_and_skips_junk(tmp_path):
    from tnv.adjudication_throughput import queue_ranks

    site = tmp_path / "s"
    (site / "review_queue").mkdir(parents=True)
    q = site / "review_queue" / "queue.json"
    q.write_text(json.dumps({"items": [{"detection_id": "a"}, 7, {}, {"detection_id": "a"}, {"detection_id": "b"}]}),
                 encoding="utf-8")
    assert queue_ranks(site) == {"n": 5, "rank_of": {"a": 0, "b": 4}}
    q.write_text("{not json", encoding="utf-8")
    assert queue_ranks(site) is None
    q.write_text(json.dumps({"items": []}), encoding="utf-8")
    assert queue_ranks(site) is None
    assert queue_ranks(tmp_path / "nowhere") is None


def test_cli_reads_the_queue_file_for_ranks(tmp_path, capsys):
    adj, _ = _systematic()
    site = _site_with(tmp_path, adj)
    (site / "review_queue" / "queue.json").write_text(json.dumps(
        {"schema_version": 1, "items": [{"detection_id": f"r{i}"} for i in range(500)]}), encoding="utf-8")
    assert cli([str(site), "--rank-bands", "5"]) == 0
    out = capsys.readouterr().out
    assert "queue-weighted mean (5 rank bands)" in out and "every band held" in out
    assert cli([str(site), "--json", "--rank-bands", "2"]) == 0
    rw = json.loads(capsys.readouterr().out)["rank_weighted"]
    assert rw["n_bands"] == 2 and rw["status"] == "measured"
    assert rw["bands"][0]["mean_s"] == pytest.approx((19 * 25.0 + 30 * 9.0) / 49)   # ranks 0–249: file order, not id
# The t(K−1) band on the linearised ratio
# --------------------------------------------------------------------------- #

def test_the_t_band_is_the_textbook_linearised_ratio_interval():
    """Five sittings, (W, V) = (100, 10), (250, 10), (100, 10), (250, 10),
    (100, 10): R = 16; residuals ∓60/+90; Σe² = 27,000; var = 5/4 · 27,000 /
    2,500 = 13.5; t(4) = 2.776 → 16 ± 10.20."""
    from tnv.adjudication_throughput import t_interval

    items = {}
    for s, w in enumerate((10.0, 25.0, 10.0, 25.0, 10.0)):
        for i in range(10):
            items[f"s{s}i{i}"] = {"seconds": w, "verdict": True, "sitting": ("a", s)}
    ct = t_interval(items)
    assert ct["status"] == "t" and ct["n_sittings"] == 5 and ct["df"] == 4 and ct["t"] == 2.776
    assert ct["mean_s"] == 16.0
    assert ct["low"] == pytest.approx(16.0 - 2.776 * 13.5 ** 0.5, abs=1e-6)
    assert ct["high"] == pytest.approx(16.0 + 2.776 * 13.5 ** 0.5, abs=1e-6)


def test_a_sitting_of_clears_is_a_cluster_and_fewer_than_three_sittings_print_nothing():
    from tnv.adjudication_throughput import t_interval

    items = {f"v{i}": {"seconds": 10.0, "verdict": True, "sitting": ("a", i % 3)} for i in range(30)}
    base = t_interval(items)
    assert base["status"] == "t" and base["low"] == pytest.approx(10.0) and base["high"] == pytest.approx(10.0)
    items["c"] = {"seconds": 40.0, "verdict": False, "sitting": ("a", 9)}     # a fourth cluster, W > 0, V = 0
    ct = t_interval(items)
    assert ct["n_sittings"] == 4 and ct["n_clear_only"] == 1 and ct["t"] == 3.182
    ratio = 340.0 / 30
    assert ct["mean_s"] == pytest.approx(ratio)
    # its residual is W − R·0 = 40: the clears-only sitting raises the cost and adds no verdict
    var = (4 / 3) * (3 * (100.0 - ratio * 10) ** 2 + 40.0 ** 2) / 900.0
    assert ct["high"] == pytest.approx(ratio + 3.182 * var ** 0.5) and ct["clamped"] is False
    two = {f"v{i}": {"seconds": 10.0, "verdict": True, "sitting": ("a", i % 2)} for i in range(20)}
    assert t_interval(two)["status"] == "not_computable"
    assert t_interval({})["status"] == "not_computable"


def test_the_t_quantile_table_is_conservative_beyond_its_rows():
    from tnv.adjudication_throughput import t_975

    assert t_975(1) == 12.706 and t_975(4) == 2.776 and t_975(30) == 2.042
    assert t_975(35) == 2.042 and t_975(45) == 2.021 and t_975(1000) == 1.980
    assert all(t_975(d) >= t_975(d + 1) for d in range(1, 130))
    scipy_t = pytest.importorskip("scipy.stats").t
    assert all(abs(t_975(d) - scipy_t.ppf(0.975, d)) < 5e-4 for d in list(range(1, 31)) + [40, 60, 120])


def test_the_t_band_prints_beside_the_bootstrap_band_and_says_which_covers_better():
    adj = _sittings(*[(11, s) for s in (5.0, 25.0, 5.0, 25.0, 5.0)])
    r = adjudication_throughput(adj)
    ct = r["ci_t"]
    assert ct["status"] == "t" and ct["n_sittings"] == 5 and ct["mean_s"] == 13.0
    # 13 ± 2.776·√24 = −0.6 … 26.6: the low edge is clamped and the line says so
    assert ct["low"] == 0.0 and ct["clamped"] is True
    assert ct["high"] == pytest.approx(13.0 + 2.776 * 24 ** 0.5)
    text = format_report(r)
    assert "t band (4 df)         < 26.6 s (low edge clamped at 0)   (t over 5 sittings, linearised ratio; misses mostly ABOVE the band — below 15 sittings this covers better" in text
    assert "quote the wider of the two" in text and "-0." not in text
    adj = _sittings(*[(11, 5.0 + (s % 3) * 5.0) for s in range(14)])
    text = format_report(adjudication_throughput(adj))
    assert "t band (13 df)" in text and "covers better" in text                 # ROUGH still, at 14
    adj = _sittings(*[(11, 5.0 + (s % 3) * 5.0) for s in range(15)])
    text = format_report(adjudication_throughput(adj))
    assert "t band (14 df)" in text and "covers better" not in text and "misses mostly ABOVE" in text
    # three sittings: the bootstrap falls back to ITEMS (optimistic, ~50 % coverage) and the t band is the one to quote
    r = adjudication_throughput(_sittings((11, 5.0), (11, 25.0), (11, 5.0)))
    assert r["ci"]["status"] == "optimistic" and r["ci_t"]["status"] == "t" and r["ci_t"]["df"] == 2
    text = format_report(r)
    assert "OPTIMISTIC" in text and "t band (2 df)" in text
    assert "THIS is the band to quote, however wide" in text
    r = adjudication_throughput(_sittings((11, 5.0), (11, 25.0)))        # two sittings: bootstrap over items, no t band
    assert r["ci_t"]["status"] == "not_computable" and "t band" not in format_report(r)
    assert adjudication_throughput(_regular(5))["ci_t"] is None


def test_a_clears_only_sitting_is_named_on_the_line():
    """A sitting whose only counted item was keyed and then cleared: W > 0,
    V = 0 — a cluster for the t band, counted and named; the bootstrap, which
    counts sittings holding a verdict, does not count it."""
    adj = _sittings(*[(11, s) for s in (5.0, 25.0, 5.0, 25.0, 5.0)])
    last = max(datetime.fromisoformat(v["keyed_at_utc"]) for v in adj.values())
    t0 = last + timedelta(seconds=2000)                   # a new sitting after a real break
    presses = [(0.0, "y", "confirmed", None),             # starts the sitting: untimed
               (10.0, "w", "confirmed", None),            # timed, 10 s
               (30.0, "w", None, {"verdict": "confirmed", "verdict_class": None})]   # cleared: 20 s more
    log = _log(*presses)
    for e in log["entries"]:
        e["keyed_at_utc"] = (t0 + (datetime.fromisoformat(e["keyed_at_utc"]) - datetime.fromisoformat(T0))).isoformat()
    r = adjudication_throughput(adj, keypress_log=log)
    assert r["ci_t"]["n_sittings"] == 6 and r["ci_t"]["n_clear_only"] == 1
    assert r["ci"]["n_sittings"] == 5
    assert "t over 6 sittings, 1 of them clears only" in format_report(r)


# --------------------------------------------------------------------------- #
# The split of the other-row time: the row keyed next, the row just keyed,
# browsing — from every row's seconds in the keypress window
# --------------------------------------------------------------------------- #

def _windowed(n: int = 13) -> dict:
    """n keypresses 10 s apart, each window wholly on its row."""
    presses = [(i * 10.0, f"d{i}", "confirmed", None) for i in range(n)]
    log = _log(*presses)
    for e in log["entries"]:
        e["on_item_since_key_s"] = 10.0
        e["window_rows_s"] = {e["detection_id"]: 10.0}
    return log


def _browsing(b: float, nxt: float = 0.0, n: int = 13) -> dict:
    """Every window: the keyed row for 10 − b − nxt s, a row never keyed
    for b s, the row keyed next for nxt s."""
    log = _windowed(n)
    for e in log["entries"]:
        i = int(e["detection_id"][1:])
        rows = {e["detection_id"]: 10.0 - b - nxt}
        if b:
            rows["never"] = b
        if nxt:
            rows[f"d{i + 1}"] = nxt
        e["on_item_since_key_s"] = 10.0 - b - nxt
        e["window_rows_s"] = rows
    return log


def test_other_row_time_is_split_by_what_the_next_keypress_was():
    """d2's window held d3 for 6 s and d3 is keyed NEXT: a look at a verdict.
    d5's held x, never keyed: browsing. d8's held d1, keyed long before:
    scrolled past, browsing. d9's held d8 — the row just keyed at the key
    that opened the window: after its own key, not browsing. d10's line has
    no map: unsplit. d11's window had 2 s with no row current."""
    log = _windowed()
    e = {x["detection_id"]: x for x in log["entries"]}
    e["d2"]["on_item_since_key_s"] = 4.0;  e["d2"]["window_rows_s"] = {"d2": 4.0, "d3": 6.0}
    e["d5"]["on_item_since_key_s"] = 5.0;  e["d5"]["window_rows_s"] = {"d5": 5.0, "x": 5.0}
    e["d8"]["on_item_since_key_s"] = 6.0;  e["d8"]["window_rows_s"] = {"d8": 6.0, "d1": 4.0}
    e["d9"]["on_item_since_key_s"] = 7.0;  e["d9"]["window_rows_s"] = {"d8": 3.0, "d9": 7.0}
    e["d10"]["on_item_since_key_s"] = 7.0; del e["d10"]["window_rows_s"]
    e["d11"]["on_item_since_key_s"] = 8.0; e["d11"]["window_rows_s"] = {"d11": 8.0}
    chk = adjudication_throughput({}, keypress_log=log)["on_item_check"]
    assert chk["n"] == 12 and chk["n_split"] == 11 and chk["n_unsplit"] == 1
    assert chk["next_keyed_seconds"] == 6.0 and chk["just_keyed_seconds"] == 3.0
    assert chk["browsing_seconds"] == 9.0 and chk["no_row_seconds"] == 2.0
    assert chk["unsplit_other_seconds"] == 3.0 and chk["split_other_seconds"] == 20.0
    assert chk["other_row_seconds"] == pytest.approx(23.0)
    assert chk["browsing_share"] == pytest.approx(9.0 / 110.0) and chk["status_split"] == "verdict_looks"
    text = format_report(adjudication_throughput({}, keypress_log=log))
    assert ("of which: the row keyed next 0.1 min · the row just keyed 0.1 min · browsing / scrolling 0.1 min"
            " · no row current 0.0 min   (split known for 11 of 12 keypresses; 1 unsplit holding 0.1 min)") in text


def test_a_row_keyed_later_but_not_next_is_browsing_whatever_sitting_keys_it():
    """🔴 Review probe: judged against ANY later keypress, 780 s of browsing
    became "verdict looks" once a later sitting worked those rows. Only the
    row keyed at the next keypress is a verdict look."""
    log = _windowed()
    e = {x["detection_id"]: x for x in log["entries"]}
    e["d3"]["on_item_since_key_s"] = 4.0
    e["d3"]["window_rows_s"] = {"d3": 4.0, "d6": 6.0}            # d6 is keyed, 3 keypresses later
    chk = adjudication_throughput({}, keypress_log=log)["on_item_check"]
    assert chk["browsing_seconds"] == 6.0 and chk["next_keyed_seconds"] == 0.0
    t0 = datetime.fromisoformat(T0)
    adj = {"rec_only": {"verdict": "confirmed", "actor": "operator:a",
                        "keyed_at_utc": (t0 + timedelta(seconds=200)).isoformat()}}
    e["d3"]["window_rows_s"] = {"d3": 4.0, "rec_only": 6.0}      # keyed much later, from a record
    chk = adjudication_throughput(adj, keypress_log=log)["on_item_check"]
    assert chk["browsing_seconds"] == 6.0
    # ...and the next keypress across a break is not "next"
    adj = {"rec_only": {"verdict": "confirmed", "actor": "operator:a",
                        "keyed_at_utc": (t0 + timedelta(seconds=1000)).isoformat()}}
    log2 = _windowed()
    e2 = {x["detection_id"]: x for x in log2["entries"]}
    e2["d12"]["on_item_since_key_s"] = 4.0
    e2["d12"]["window_rows_s"] = {"d12": 4.0, "rec_only": 6.0}
    chk = adjudication_throughput(adj, keypress_log=log2)["on_item_check"]
    assert chk["browsing_seconds"] == 6.0 and chk["next_keyed_seconds"] == 0.0


def test_a_classify_sitting_with_no_browsing_is_said_to_be_one_even_with_time_after_the_digit():
    """C, next row 6 s, Up, digit, then 3 s still on the classed row before
    the next C: the 6 s are the row keyed next, the 3 s the row just keyed
    — neither is browsing (review probe: 3 s after the digit read as 15 %
    browsing and printed the generic warning)."""
    presses = [(0.0, "d0", "confirmed", None)]
    t = 0.0
    for i in range(1, 13):
        t += 10.0
        presses.append((t, f"d{i}", "confirmed", None))                 # C
        t += 8.0
        presses.append((t, f"d{i}", "confirmed", {"verdict": "confirmed", "verdict_class": None}))  # digit
    log = _log(*presses)
    for k, e in enumerate(log["entries"]):
        if k == 0:
            continue
        i = int(e["detection_id"][1:])
        if k % 2 == 1:                                                   # C: 7 s on this row, 3 s on the row just classed
            e["on_item_since_key_s"] = 7.0
            e["window_rows_s"] = {e["detection_id"]: 7.0, f"d{i - 1}": 3.0} if i > 1 else {e["detection_id"]: 10.0}
            if i == 1:
                e["on_item_since_key_s"] = 10.0
        else:                                                            # digit: 6 s on the next row, 2 s back here
            e["on_item_since_key_s"] = 2.0
            e["window_rows_s"] = {e["detection_id"]: 2.0, f"d{i + 1}": 6.0}
            e["verdict_class"] = "hotspot"
    r = adjudication_throughput({}, keypress_log=log)
    chk = r["on_item_check"]
    assert chk["status"] == "browsing" and chk["status_split"] == "verdict_looks"
    assert chk["next_keyed_seconds"] == 11 * 6.0 and chk["just_keyed_seconds"] == 11 * 3.0
    assert chk["browsing_seconds"] == 6.0                               # d13 is never keyed
    text = format_report(r)
    assert "labour on verdicts, not browsing" in text
    assert "⚠️" not in text.split("self-check")[1].split("Sensitivity")[0]
    for k, e in enumerate(log["entries"]):                              # the same shape on rows never keyed
        if k and k % 2 == 0:
            e["window_rows_s"] = {e["detection_id"]: 2.0, f"never{k}": 6.0}
    r = adjudication_throughput({}, keypress_log=log)
    assert r["on_item_check"]["status_split"] == "browsing"
    assert "% of the interval time was BROWSING" in format_report(r)


def test_the_browsing_thresholds_hold_at_their_boundaries():
    """🔴 Test review: 30 % compared against 1 − 0.7 = 0.30000000000000004,
    so exactly 30 % read "mixed"; and no test produced "mixed" at all."""
    from tnv.adjudication_throughput import BROWSING_SHARE_NIL, BROWSING_SHARE_WARN

    assert (BROWSING_SHARE_WARN, BROWSING_SHARE_NIL) == (0.3, 0.1)
    for b, expected in ((3.0, "browsing"), (2.99, "mixed"), (1.0, "mixed"), (0.99, "verdict_looks")):
        chk = adjudication_throughput({}, keypress_log=_browsing(b))["on_item_check"]
        assert chk["browsing_share"] == pytest.approx(b / 10.0) and chk["status_split"] == expected, b


def test_a_map_outrunning_the_interval_is_unsplit_and_an_empty_map_is_no_map():
    log = _windowed()
    e = {x["detection_id"]: x for x in log["entries"]}
    e["d2"]["on_item_since_key_s"] = 4.0
    e["d2"]["window_rows_s"] = {"zz": 5.0, "d2": 4.0, "d3": 4.0, "d4": 6.0}    # others sum 15 on 6 s: unknowable
    e["d7"]["window_rows_s"] = {}
    e["d8"]["window_rows_s"] = {"d8": "ten", "q": -1}
    chk = adjudication_throughput({}, keypress_log=log)["on_item_check"]
    assert chk["n_oversum"] == 1 and chk["n_unsplit"] == 3 and chk["n_split"] == 9
    assert chk["unsplit_other_seconds"] == 6.0 and chk["browsing_seconds"] == 0.0
    assert "9 of 12 keypresses; 3 unsplit holding 0.1 min, 1 with a map outrunning the interval" in \
        format_report(adjudication_throughput({}, keypress_log=log))


def test_the_warning_prints_the_browsing_share_not_the_other_row_share():
    log = _browsing(5.0, nxt=2.0)                     # on-row 30 %, other 70 %; browsing 5 s per window
    r = adjudication_throughput({}, keypress_log=log)  # plus the last window's "next" row, never keyed
    chk = r["on_item_check"]
    assert chk["on_item_share"] == pytest.approx(0.3)
    assert chk["browsing_share"] == pytest.approx((12 * 5.0 + 2.0) / 120.0)
    assert "⚠️ 52 % of the interval time was BROWSING" in format_report(r)


def test_the_split_stays_silent_when_the_unsplit_keypresses_hold_more_of_the_other_row_time():
    """Review probe: a log mixing old and new lines printed "verdict looks"
    over 15 split pairs beside 13 min of unsplit browsing."""
    log = _windowed()
    for k, e in enumerate(log["entries"]):
        e["on_item_since_key_s"] = 5.0
        if k >= 3:
            del e["window_rows_s"]                      # 9 unsplit keypresses with 5 s of other time each
        else:
            e["window_rows_s"] = {e["detection_id"]: 5.0, f"d{k + 1}": 5.0}   # 2 split, all the row keyed next
    r = adjudication_throughput({}, keypress_log=log)
    chk = r["on_item_check"]
    assert chk["status"] == "browsing" and chk["n_split"] == 2 and chk["status_split"] is None
    text = format_report(r)
    assert "(split known for 2 of 12 keypresses; 10 unsplit holding 0.8 min)" in text
    assert "⚠️ most of the interval time had another row current" in text and "cannot say which" not in text
    assert "labour on verdicts" not in text
    r = adjudication_throughput({}, keypress_log=_browsing(2.0, nxt=3.0))     # browsing 20 %: mixed
    assert r["on_item_check"]["status_split"] == "mixed"
    assert "⚠️ most of the interval time had another row current" in format_report(r)


def test_keypresses_without_the_map_keep_the_old_wording():
    log = _windowed()
    for e in log["entries"]:
        e["on_item_since_key_s"] = 5.0
        del e["window_rows_s"]
    r = adjudication_throughput({}, keypress_log=log)
    chk = r["on_item_check"]
    assert chk["status"] == "browsing" and chk["n_split"] == 0 and chk["status_split"] is None
    text = format_report(r)
    assert "keypresses logged before 2026-10-22 cannot say which" in text and "of which:" not in text


def test_no_other_row_time_means_nothing_to_split():
    chk = adjudication_throughput({}, keypress_log=_windowed())["on_item_check"]
    assert chk["status"] == "on_row" and chk["split_other_seconds"] == 0.0 and chk["status_split"] is None
