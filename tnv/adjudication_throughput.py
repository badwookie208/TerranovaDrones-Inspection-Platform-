"""How long does a human verdict take? Measured from the adjudication file.

    python -m tnv adjudication-throughput <site_dir> [--session-gap-s 300]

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

What is excluded, and why
-------------------------
* **Verdicts without ``keyed_at_utc``.** Decided before the panel recorded
  keypresses, or by another writer. Excluded rather than treated as 0 s.
* **Keypress stamps shared by two or more verdicts.** Two keypresses cannot
  share a microsecond, so this should never fire; it is reported so that if a
  future writer copies one instant onto many records, the number is visible
  instead of silently becoming a 0 s verdict.
* **Gaps longer than ``session_gap_s``.** A coffee break is not a slow verdict.
  Intervals longer than the gap split the stream into sessions; the per-verdict
  figures are computed within sessions only, and the split is reported so the
  reader can see how much of the stream it removed.

Everything the report prints is either a count or an interval between two
recorded instants. A figure that cannot be computed prints as ``n/a``, never
as 0.
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

from tnv.review_queue import (
    ADJUDICATIONS_FILENAME,
    KEYED_AT_FIELD,
    REVIEW_QUEUE_DIRNAME,
)

#: Intervals longer than this split the decision stream into sessions.
DEFAULT_SESSION_GAP_S = 300.0


def _parse_stamp(raw: object) -> Optional[datetime]:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        return None


def _percentile(sorted_values: list, q: float) -> float:
    """Nearest-rank percentile of an already-sorted non-empty list."""
    if not sorted_values:
        raise ValueError("percentile of nothing")
    k = max(0, min(len(sorted_values) - 1, int(round(q * (len(sorted_values) - 1)))))
    return float(sorted_values[k])


def adjudication_throughput(
    adjudications: dict[str, dict],
    *,
    session_gap_s: float = DEFAULT_SESSION_GAP_S,
) -> dict:
    """Pure: the throughput report as a dict. See the module docstring for the
    exclusions. Per-verdict figures are ``None`` when fewer than two timed
    verdicts fall inside one session — never 0.
    """
    stamps: list[datetime] = []
    untimed = 0
    for entry in adjudications.values():
        if not isinstance(entry, dict):
            continue
        ts = _parse_stamp(entry.get(KEYED_AT_FIELD))
        if ts is None:
            untimed += 1
        else:
            stamps.append(ts)

    shared = {ts for ts, n in Counter(stamps).items() if n > 1}
    excluded_shared = sum(1 for ts in stamps if ts in shared)
    timed = sorted(ts for ts in stamps if ts not in shared)

    intervals = [(b - a).total_seconds() for a, b in zip(timed, timed[1:])]
    within = [g for g in intervals if g <= session_gap_s]
    breaks = len(intervals) - len(within)
    sessions = (1 if timed else 0) + breaks
    working_s = sum(within)

    report = {
        "verdicts_total": sum(1 for e in adjudications.values() if isinstance(e, dict)),
        "verdicts_timed": len(timed),
        "verdicts_untimed": untimed,
        "verdicts_excluded_shared_instant": excluded_shared,
        "session_gap_s": float(session_gap_s),
        "sessions": sessions,
        "session_breaks_dropped": breaks,
        "working_seconds": working_s,
        "first_timed_utc": timed[0].isoformat() if timed else None,
        "last_timed_utc": timed[-1].isoformat() if timed else None,
        "median_s_per_verdict": None,
        "p75_s_per_verdict": None,
        "p90_s_per_verdict": None,
        "verdicts_per_hour": None,
    }
    if within:
        s = sorted(within)
        report["median_s_per_verdict"] = float(statistics.median(s))
        report["p75_s_per_verdict"] = _percentile(s, 0.75)
        report["p90_s_per_verdict"] = _percentile(s, 0.90)
        if working_s > 0:
            report["verdicts_per_hour"] = len(within) * 3600.0 / working_s
    return report


def _fmt(value, unit: str = "") -> str:
    if value is None:
        return "n/a"
    return f"{value:,.1f}{unit}"


def format_report(report: dict, site_label: str = "") -> str:
    """Human-readable rendering of :func:`adjudication_throughput`."""
    lines = []
    head = "Adjudication throughput"
    if site_label:
        head += f" — {site_label}"
    lines.append(head)
    lines.append("=" * len(head))
    lines.append(f"verdicts in file            {report['verdicts_total']:>8,}")
    lines.append(f"  timed (keyed_at_utc)      {report['verdicts_timed']:>8,}")
    lines.append(f"  untimed (no keypress)     {report['verdicts_untimed']:>8,}"
                 "   (decided before 2026-10-19, or not in the panel)")
    lines.append(f"  excluded: shared instant  {report['verdicts_excluded_shared_instant']:>8,}")
    if report["verdicts_timed"] < 2:
        lines.append("")
        lines.append("NOT MEASURABLE: fewer than two verdicts carry a keypress instant. "
                     "Adjudicate in the operator panel (keys C / R / U) and run this "
                     "again. decided_at_utc is a save time and is deliberately not used.")
        return "\n".join(lines)
    lines.append(f"sessions (gap > {report['session_gap_s']:.0f} s)      {report['sessions']:>8,}"
                 f"   ({report['session_breaks_dropped']} break(s) dropped from the timing)")
    lines.append(f"working time                {_fmt(report['working_seconds'] / 60.0, ' min'):>12}"
                 f"   {report['first_timed_utc']} → {report['last_timed_utc']}")
    lines.append(f"seconds per verdict  median {_fmt(report['median_s_per_verdict']):>8}"
                 f"   p75 {_fmt(report['p75_s_per_verdict'])}   p90 {_fmt(report['p90_s_per_verdict'])}")
    lines.append(f"verdicts per hour           {_fmt(report['verdicts_per_hour']):>8}")
    return "\n".join(lines)


def cli(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m tnv adjudication-throughput",
        description="Seconds per human verdict, from review_queue/adjudications.json.",
    )
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--session-gap-s", type=float, default=DEFAULT_SESSION_GAP_S,
                    help="an interval longer than this is a break, not a verdict "
                         f"(default {DEFAULT_SESSION_GAP_S:.0f})")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)

    path = args.site_dir / REVIEW_QUEUE_DIRNAME / ADJUDICATIONS_FILENAME
    if not path.is_file():
        print(f"no adjudications file at {path}", flush=True)
        return 2
    data = json.loads(path.read_text(encoding="utf-8"))
    adjudications = data.get("adjudications", {}) if isinstance(data, dict) else {}
    report = adjudication_throughput(adjudications, session_gap_s=args.session_gap_s)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report, site_label=str(data.get("site_short_id") or args.site_dir.name)))
    # Exit 1 when there is nothing to measure, so a script cannot read silence
    # as a result.
    return 0 if report["verdicts_timed"] >= 2 else 1


if __name__ == "__main__":
    raise SystemExit(cli())
