"""How long does a human verdict take? Measured from the adjudication file.

    python -m tnv adjudication-throughput <site_dir> [--session-gap-s 300] [--json]

Until 2026-10-19 this was an ASSUMPTION in every unit-economics discussion
("10–30 s per verdict", "4–12 h per block") and could not be measured: the
operator panel recorded no time per verdict, and the only stamp in the file,
``decided_at_utc``, is written at SAVE time — one session, one instant across
every verdict it touched.

From 2026-10-19 the panel writes ``keyed_at_utc``, the instant the verdict's
key was pressed. This report reads THAT FIELD AND NOTHING ELSE. In particular
it never reads ``decided_at_utc``: on block 087 that field holds 303 stamps
over 3 shared instants AND 11 single-verdict saves whose stamps are unique,
and a first cut of this report that tried to tell save-time stamps from
keypress stamps by their shape printed "0.8 s per verdict, 2,069 per hour"
from those 11. A save-time stamp cannot be told from a decision time after
the fact, so the measurement needs its own field.

What an interval is
-------------------
The gap between two consecutive keypresses is the time spent on the SECOND
item (auto-advance shows it the moment the first is keyed). The first item of
every sitting is therefore untimed and uncounted; the omission is a few per
cent, upward in verdicts per hour, larger for short sittings.

What is excluded, and why
-------------------------
* **Verdicts without ``keyed_at_utc``.** Decided before the panel recorded
  keypresses, or by another writer. Excluded rather than treated as 0 s.
* **Keypress stamps shared by two or more verdicts.** Two keypresses cannot
  share a microsecond, so this should never fire; it is reported so that if a
  future writer copies one instant onto many records, the number is visible
  instead of silently becoming a 0 s verdict.
* **Intervals longer than the session gap.** Counted as breaks and dropped
  from the timing. ⚠️ A gap cannot tell a four-minute consultation of the
  as-built from a four-minute phone call, so the choice of gap moves the
  per-hour figure by 2x or more while the median barely moves. The report
  therefore prints the figures at SEVERAL gaps side by side, the number and
  total duration of dropped intervals, and the longest intervals themselves,
  so the reader judges which were breaks instead of the default deciding.

On-screen time (from 2026-10-20) — a per-item floor, not the costing figure
---------------------------------------------------------------------------
Beside each keypress the panel now writes ``on_screen_s``: the seconds the
item was the current row before its key, summed over every visit since the
panel opened the site (and ``shown_at_utc``, the first look). Per item it is
a floor on that item's labour: rows the operator browsed but never keyed are
in NO item's total, and anything after an item's last keypress is in no
item's total either, while the interval between keypresses contains all of
it. ⚠️ Its MEAN is NOT a floor on the costing mean and is not comparable
with it (measurement review, second pass): the first item of each sitting
runs from panel entry, so warm-up is counted, and the gap rule drops
different things in the two methods — a 250 s look inside a 400 s interval
is dropped as a break by the interval rule and kept by this one, so the
on-screen mean can read 28 s against a 10 s interval mean. The interval MEAN
stays the costing figure; the on-screen figures are per-item context, and
the over-gap list is where a long look shows up. The two agree by
construction for consecutive auto-advanced items (the next item is shown the
instant the previous is keyed) and differ where the panel was navigated —
the first item, a revisit, the C → Up → digit classify step, a jump down
the queue. A span longer than the session gap is an item left on screen
through a break OR a long consultation, dropped by the same rule and listed
so the reader can judge. The panel writes NO value when a visit could not be
timed (a clock stepped back, a malformed instant), and this report excludes
and counts any negative or non-numeric value another writer sends — never
zeroed either way.

Who pressed the keys (from 2026-10-20)
--------------------------------------
``actor`` (``operator:<git user.email or USERNAME>``) is counted per
verdict so a file adjudicated from two seats shows it, and the keypress
timeline is built PER ACTOR before the intervals are pooled: two DISTINCT
actors keying the same file over the same hour would otherwise interleave
into one timeline and halve the mean (measured in review: 20 s true, 9.96 s
pooled). One git e-mail on two machines is ONE actor and still interleaves;
verdicts keyed before the field existed form a timeline of their own. With
more than one timeline, working time is person-time summed over seats. The
actor is the seat, not an authenticated person — it attributes labour and
names whom to ask, and nothing here treats it as an attestation.

Which number to use for cost
----------------------------
Labour cost scales with the MEAN seconds per verdict, not the median: a
heavy tail (the items where the operator opens the frame) is exactly what
costs money, and median × N understates it by about 2x under any plausible
mix. The headline is therefore the mean and "hours per 1,000 verdicts"; the
median is printed as "typical item", not for costing. The infinite-gap row of
the table is verdicts per ELAPSED hour, which is what a day actually costs.

Thin data
---------
Fewer than 10 within-session intervals: no rates are printed (NOT
MEASURABLE, exit 1). Fewer than 30: rates are marked INDICATIVE ONLY and the
p75/p90 tail figures are withheld, because a nearest-rank p90 on fewer than
~20 intervals is just the maximum. ``n_intervals`` is always printed.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

from tnv.review_queue import (
    ACTOR_FIELD,
    ADJUDICATIONS_FILENAME,
    KEYED_AT_FIELD,
    ON_SCREEN_FIELD,
    REVIEW_QUEUE_DIRNAME,
    REVIEW_QUEUE_FILENAME,
    _read_json,
    load_adjudications,
)

#: The longest on-screen spans listed, so a dropped one can be judged.
LONGEST_SPANS_LISTED = 5

#: Intervals longer than this split the decision stream into sessions.
DEFAULT_SESSION_GAP_S = 300.0
#: The gaps the sensitivity table is printed at. ``inf`` = no break detection
#: at all, i.e. verdicts per ELAPSED hour from first to last keypress.
SENSITIVITY_GAPS_S = (60.0, 120.0, 300.0, 600.0, 1800.0, math.inf)
#: Below this many within-session intervals no rate is printed.
MIN_INTERVALS_FOR_RATES = 10
#: Below this many, rates are "indicative only" and p75/p90 are withheld.
MIN_INTERVALS_FOR_TAILS = 30
#: How many of the longest intervals to list, so the reader can see what the
#: gap rule called a break.
LONGEST_LISTED = 10


def _parse_stamp(raw: object) -> Optional[datetime]:
    """An aware ISO instant, or ``None`` (counted as untimed). A naive stamp
    is refused rather than guessed at: mixing one with the aware ones the
    panel writes would raise inside ``sorted``."""
    if not raw:
        return None
    try:
        ts = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    return ts if ts.tzinfo is not None else None


def _percentile(sorted_values: list, q: float) -> float:
    """Nearest-rank percentile (the ceil(q·n)-th smallest) of a sorted,
    non-empty list. No interpolation: every value printed is one that was
    actually observed."""
    n = len(sorted_values)
    if not n:
        raise ValueError("percentile of nothing")
    k = max(1, min(n, math.ceil(q * n)))
    return float(sorted_values[k - 1])


def timed_decisions(adjudications: dict[str, dict]) -> dict:
    """The keypress instants, deduplicated, with the exclusion counts.

    Returns ``{"timed": [(datetime, detection_id), ...] sorted, "untimed": n,
    "excluded_shared_instant": n, "total": n}``.
    """
    stamps: list[tuple[datetime, str]] = []
    untimed = 0
    total = 0
    for did, entry in adjudications.items():
        if not isinstance(entry, dict):
            continue
        total += 1
        ts = _parse_stamp(entry.get(KEYED_AT_FIELD))
        if ts is None:
            untimed += 1
        else:
            stamps.append((ts, str(did)))
    counts = Counter(ts for ts, _ in stamps)
    shared = {ts for ts, n in counts.items() if n > 1}
    excluded = sum(1 for ts, _ in stamps if ts in shared)
    timed = sorted((ts, did) for ts, did in stamps if ts not in shared)
    return {"timed": timed, "untimed": untimed,
            "excluded_shared_instant": excluded, "total": total}


def _intervals(timed: list) -> list[dict]:
    """Consecutive gaps, oldest first, each knowing which item it timed."""
    out = []
    for (a, a_id), (b, b_id) in zip(timed, timed[1:]):
        out.append({"seconds": (b - a).total_seconds(), "from_id": a_id,
                    "to_id": b_id, "from_utc": a.isoformat(), "to_utc": b.isoformat()})
    return out


def _intervals_per_actor(timed: list, adjudications: dict[str, dict]) -> tuple:
    """One timeline per ``actor`` (unrecorded actors form one timeline), the
    intervals pooled and ordered by start. Returns ``(intervals, n_timelines)``.

    Two seats keying the same file over the same hour interleave into one
    timeline otherwise, and every one of their intervals halves."""
    by_actor: dict = {}
    for ts, did in timed:
        rec = adjudications.get(did) or {}
        actor = rec.get(ACTOR_FIELD) if isinstance(rec, dict) else None
        by_actor.setdefault(str(actor) if actor else None, []).append((ts, did))
    pooled: list[dict] = []
    for actor, group in by_actor.items():
        for iv in _intervals(sorted(group)):
            iv["actor"] = actor
            pooled.append(iv)
    pooled.sort(key=lambda iv: datetime.fromisoformat(iv["from_utc"]))   # instants, not strings
    return pooled, len(by_actor)


def rates_at_gap(intervals: list[dict], session_gap_s: float, n_timed: int = 0,
                 n_timelines: int = 1) -> dict:
    """The figures at one session gap. Rates are ``None`` below
    :data:`MIN_INTERVALS_FOR_RATES`; tails ``None`` below
    :data:`MIN_INTERVALS_FOR_TAILS`. Never 0 from no data. ``n_timelines`` is
    the number of actors whose keypresses were timed separately; each starts
    a session of its own."""
    within = [iv["seconds"] for iv in intervals if iv["seconds"] <= session_gap_s]
    dropped = [iv["seconds"] for iv in intervals if iv["seconds"] > session_gap_s]
    n = len(within)
    row = {
        "session_gap_s": session_gap_s,
        "n_intervals": n,
        "sessions": (max(1, n_timelines) + len(dropped)) if intervals else (max(1, n_timelines) if n_timed else 0),
        "dropped_intervals": len(dropped),
        "dropped_seconds": float(sum(dropped)),
        "working_seconds": float(sum(within)),
        "mean_s_per_verdict": None,
        "median_s_per_verdict": None,
        "p75_s_per_verdict": None,
        "p90_s_per_verdict": None,
        "verdicts_per_hour": None,
        "hours_per_1000_verdicts": None,
        "status": "not_measurable",
    }
    if n >= MIN_INTERVALS_FOR_RATES:
        s = sorted(within)
        mean = float(sum(s) / n)
        row["mean_s_per_verdict"] = mean
        row["median_s_per_verdict"] = float(statistics.median(s))
        row["verdicts_per_hour"] = 3600.0 / mean if mean > 0 else None
        row["hours_per_1000_verdicts"] = mean * 1000.0 / 3600.0
        row["status"] = "indicative" if n < MIN_INTERVALS_FOR_TAILS else "measured"
        if n >= MIN_INTERVALS_FOR_TAILS:
            row["p75_s_per_verdict"] = _percentile(s, 0.75)
            row["p90_s_per_verdict"] = _percentile(s, 0.90)
    return row


def on_screen_times(adjudications: dict[str, dict], session_gap_s: float) -> dict:
    """``on_screen_s`` per timed verdict: seconds the item was the current row
    before its key, all visits in the sitting — a LOWER BOUND on its labour.
    Returns ``{"n": within-gap count, "n_over_gap", "over_gap_seconds",
    "n_excluded" (negative, non-numeric, or without a keypress), "mean_s",
    "median_s", "status", "longest": [{"seconds", "id"}, ...]}`` under the
    same thin-data rules as the intervals. Never 0 from no data: a file
    without the field yields ``n == 0``."""
    spans: list[tuple[float, str]] = []
    excluded = 0
    for did, entry in adjudications.items():
        if not isinstance(entry, dict) or ON_SCREEN_FIELD not in entry:
            continue
        value = entry.get(ON_SCREEN_FIELD)
        ok = (isinstance(value, (int, float)) and not isinstance(value, bool)
              and math.isfinite(value) and value >= 0
              and _parse_stamp(entry.get(KEYED_AT_FIELD)) is not None)
        if not ok:
            excluded += 1
            continue
        spans.append((float(value), str(did)))
    within = sorted(s for s, _ in spans if s <= session_gap_s)
    over = [(s, d) for s, d in spans if s > session_gap_s]
    n = len(within)
    out = {"n": n, "n_over_gap": len(over), "over_gap_seconds": float(sum(s for s, _ in over)),
           "n_excluded": excluded, "mean_s": None, "median_s": None,
           "status": "not_measurable",
           "longest": [{"seconds": s, "id": d}
                       for s, d in sorted(spans, reverse=True)[:LONGEST_SPANS_LISTED]]}
    if n >= MIN_INTERVALS_FOR_RATES:
        out["mean_s"] = float(sum(within) / n)
        out["median_s"] = float(statistics.median(within))
        out["status"] = "indicative" if n < MIN_INTERVALS_FOR_TAILS else "measured"
    return out


def verdicts_by_actor(adjudications: dict[str, dict]) -> list[dict]:
    """``[{"actor": str | None, "verdicts": n}, ...]``, most verdicts first;
    ``None`` is "no actor recorded" (every verdict before 2026-10-20)."""
    counts: Counter = Counter()
    for entry in adjudications.values():
        if not isinstance(entry, dict):
            continue
        actor = entry.get(ACTOR_FIELD)
        counts[str(actor) if actor else None] += 1
    return [{"actor": a, "verdicts": n}
            for a, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0] or ""))]


def adjudication_throughput(
    adjudications: dict[str, dict],
    *,
    session_gap_s: float = DEFAULT_SESSION_GAP_S,
    gaps: tuple = SENSITIVITY_GAPS_S,
) -> dict:
    """Pure: the full report as a dict. See the module docstring."""
    td = timed_decisions(adjudications)
    timed = td["timed"]
    intervals, n_timelines = _intervals_per_actor(timed, adjudications)
    head = rates_at_gap(intervals, session_gap_s, len(timed), n_timelines)
    table_gaps = list(gaps)
    if session_gap_s not in table_gaps:
        table_gaps.append(session_gap_s)
    table = [rates_at_gap(intervals, g, len(timed), n_timelines) for g in sorted(table_gaps)]
    longest = sorted(intervals, key=lambda iv: iv["seconds"], reverse=True)[:LONGEST_LISTED]
    return {
        "verdicts_total": td["total"],
        "verdicts_timed": len(timed),
        "verdicts_untimed": td["untimed"],
        "verdicts_excluded_shared_instant": td["excluded_shared_instant"],
        "first_timed_utc": timed[0][0].isoformat() if timed else None,
        "last_timed_utc": timed[-1][0].isoformat() if timed else None,
        "headline": head,
        "gap_sensitivity": table,
        "longest_intervals": longest,
        "on_screen": on_screen_times(adjudications, session_gap_s),
        "by_actor": verdicts_by_actor(adjudications),
        "actor_timelines": n_timelines,
        # Flattened headline figures, for callers that only want the number.
        **{k: head[k] for k in (
            "session_gap_s", "n_intervals", "sessions", "working_seconds",
            "mean_s_per_verdict", "median_s_per_verdict", "p75_s_per_verdict",
            "p90_s_per_verdict", "verdicts_per_hour", "hours_per_1000_verdicts",
            "status")},
    }


def _fmt(value, unit: str = "", digits: int = 1) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.{digits}f}{unit}"


def _gap_label(g: float) -> str:
    return "none (elapsed)" if math.isinf(g) else f"{g:,.0f} s"


def format_report(report: dict, site_label: str = "", queue_size: Optional[int] = None) -> str:
    """Human-readable rendering of :func:`adjudication_throughput`."""
    L = []
    head = "Adjudication throughput"
    if site_label:
        head += f" — {site_label}"
    L.append(head)
    L.append("=" * len(head))
    L.append(f"verdicts in file            {report['verdicts_total']:>8,}")
    L.append(f"  timed (keyed_at_utc)      {report['verdicts_timed']:>8,}")
    L.append(f"  untimed (no keypress)     {report['verdicts_untimed']:>8,}"
             "   (decided before 2026-10-19, or not in the panel)")
    L.append(f"  excluded: shared instant  {report['verdicts_excluded_shared_instant']:>8,}")
    by_actor = report.get("by_actor") or []
    if by_actor:
        L.append("by actor                    " + " · ".join(
            f"{row['actor'] or '(unrecorded)'} {row['verdicts']:,}" for row in by_actor))
    if (report.get("actor_timelines") or 1) > 1:
        L.append(f"  keypress timelines        {report['actor_timelines']:>8,}   (one per actor; intervals pooled)")
    h = report["headline"]
    L.append(f"intervals within gap {_gap_label(h['session_gap_s']):>14}  {h['n_intervals']:>8,}"
             f"   (the first item of each sitting is untimed)")
    if h["status"] == "not_measurable":
        L.append("")
        L.append(f"NOT MEASURABLE: fewer than {MIN_INTERVALS_FOR_RATES} timed intervals. "
                 "Adjudicate in the operator panel (keys C / R / U) and run this again. "
                 "decided_at_utc is a save time and is deliberately not used.")
        return "\n".join(L)
    L.append("")
    tag = "   ⚠️ INDICATIVE ONLY (fewer than %d intervals)" % MIN_INTERVALS_FOR_TAILS \
        if h["status"] == "indicative" else ""
    L.append(f"MEAN seconds per verdict    {_fmt(h['mean_s_per_verdict']):>8}   ← use this for cost{tag}")
    L.append(f"hours per 1,000 verdicts    {_fmt(h['hours_per_1000_verdicts'], digits=2):>8}")
    if queue_size:
        hrs = h["mean_s_per_verdict"] * queue_size / 3600.0
        L.append(f"hours for this queue        {_fmt(hrs, digits=1):>8}   ({queue_size:,} items; first items and breaks NOT included)")
    L.append(f"verdicts per hour (in session) {_fmt(h['verdicts_per_hour']):>5}")
    L.append(f"median seconds (typical item, NOT for costing) {_fmt(h['median_s_per_verdict'])}"
             f"   p75 {_fmt(h['p75_s_per_verdict'])}   p90 {_fmt(h['p90_s_per_verdict'])}")
    seats = report.get("actor_timelines") or 1
    L.append(f"working time                {_fmt(h['working_seconds'] / 60.0, ' min'):>12}"
             f"   {report['first_timed_utc']} → {report['last_timed_utc']}"
             + (f"   (person-time summed over {seats} seats)" if seats > 1 else ""))
    L.append(f"breaks (> gap) dropped      {h['dropped_intervals']:>8,}   totalling {_fmt(h['dropped_seconds'] / 60.0, ' min')}")
    os_ = report.get("on_screen") or {}
    if os_.get("n") or os_.get("n_over_gap") or os_.get("n_excluded"):
        tag = "" if os_["status"] == "measured" else "   (too few to quote)" \
            if os_["status"] == "not_measurable" else "   ⚠️ indicative"
        L.append(f"on-screen before the key    n {os_['n']:,}   mean {_fmt(os_['mean_s'], ' s')}   "
                 f"median {_fmt(os_['median_s'], ' s')}{tag}   ← per-item floor; NOT for costing")
        L.append("  (seconds the item was the current row before its key, all visits; a floor PER ITEM —"
                 " rows browsed but never keyed count for nobody — but its mean is not comparable with"
                 " the interval mean: it counts each sitting's warm-up on row 0 and keeps spans the gap rule drops)")
        L.append(f"  over the gap: {os_['n_over_gap']:,} spans, {_fmt(os_['over_gap_seconds'] / 60.0, ' min')} "
                 f"— left on screen through a break OR a long look; {os_['n_excluded']:,} excluded")
        if os_.get("longest"):
            L.append("  longest: " + "   ".join(f"{x['seconds']:,.1f} s {x['id']}" for x in os_["longest"]))
    else:
        L.append("on-screen before the key    none recorded   (on_screen_s is written with verdicts keyed from 2026-10-20)")
    L.append("")
    L.append("Sensitivity to the session gap (the gap cannot tell a consultation from a break):")
    L.append(f"  {'gap':>16} {'n':>6} {'mean s':>8} {'median s':>9} {'verdicts/h':>11} {'h/1000':>8} {'dropped':>8} {'dropped min':>12}")
    for row in report["gap_sensitivity"]:
        L.append(f"  {_gap_label(row['session_gap_s']):>16} {row['n_intervals']:>6,} "
                 f"{_fmt(row['mean_s_per_verdict']):>8} {_fmt(row['median_s_per_verdict']):>9} "
                 f"{_fmt(row['verdicts_per_hour']):>11} {_fmt(row['hours_per_1000_verdicts'], digits=2):>8} "
                 f"{row['dropped_intervals']:>8,} {_fmt(row['dropped_seconds'] / 60.0):>12}")
    L.append("  (the 'none' row is verdicts per ELAPSED hour, first to last keypress)")
    if report["longest_intervals"]:
        L.append("")
        L.append(f"Longest intervals (were these breaks or slow verdicts? you decide):")
        for iv in report["longest_intervals"]:
            who = f"   [{iv['actor'] or 'unrecorded'}]" if seats > 1 else ""
            L.append(f"  {iv['seconds']:>9,.1f} s   {iv['from_utc']}  →  {iv['to_id']}{who}")
    return "\n".join(L)


def _queue_size(site_dir: Path) -> Optional[int]:
    p = site_dir / REVIEW_QUEUE_DIRNAME / REVIEW_QUEUE_FILENAME
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("items") if isinstance(data, dict) else None
        return len(items) if isinstance(items, list) else None
    except (OSError, ValueError):
        return None


def cli(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m tnv adjudication-throughput",
        description="Seconds per human verdict, from keyed_at_utc in review_queue/adjudications.json.",
    )
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--session-gap-s", type=float, default=DEFAULT_SESSION_GAP_S,
                    help="an interval longer than this is a break, not a verdict "
                         f"(default {DEFAULT_SESSION_GAP_S:.0f}; the table shows the others)")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)

    path = args.site_dir / REVIEW_QUEUE_DIRNAME / ADJUDICATIONS_FILENAME
    if not path.is_file():
        print(f"no adjudications file at {path}", flush=True)
        return 2
    # The tolerant reader: a malformed or oddly shaped file reads as no
    # verdicts, which the report then says out loud, instead of a traceback
    # whose exit code (1) is indistinguishable from "not measurable".
    adjudications = load_adjudications(args.site_dir)
    header = _read_json(path)
    label = (header.get("site_short_id") if isinstance(header, dict) else None) or args.site_dir.name
    report = adjudication_throughput(adjudications, session_gap_s=args.session_gap_s)
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(format_report(report, site_label=str(label),
                            queue_size=_queue_size(args.site_dir)))
    # Exit 1 when there is nothing to measure, so a script cannot read silence
    # as a result.
    return 0 if report["status"] != "not_measurable" else 1


if __name__ == "__main__":
    raise SystemExit(cli())
