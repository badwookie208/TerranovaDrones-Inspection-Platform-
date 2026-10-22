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

The self-check (from 2026-10-20) — the keyed row's share of its interval
-------------------------------------------------------------------------
The costing figure assumes every within-gap interval is time spent on the
item its keypress ended at. From 2026-10-20 the panel also writes, with
each keypress, ``on_item_since_key_s``: the seconds the keyed item was the
current row INSIDE that keypress's own interval (since the previous key).
The report pairs it with the interval per KEYPRESS and prints, time
weighted, the share of the paired interval time that had the keyed row
current; the rest had another row, or none, current — the row keyed
next (the next item before Up on the classify path), the row just keyed,
rows browsed and never keyed, scrolling past keyed rows. It WARNS below
70 % on the keyed row when the browsing share earns it. It is paired
per keypress and not per item, and it does not use ``on_screen_s``: that
is a per-ITEM total over every visit, including visits inside other
items' intervals, so a per-item ratio shifts time between items and reads
above and below 1 for an operator who never browsed (a first cut did
that; its own review caught it, with a panel simulator). And it is time
weighted, not a median: 13 browsed items in 29 read as agreement on a
median. What it cannot see: time away from the screen with the row
unchanged (a call, the as-built in another window) reads as on the row,
so a high share says the row was current, not that the operator was
looking. It alters no figure: labour spent browsing is still labour, and
the mean is labour per verdict either way — but a reader must know when
half of it had another row current. From 2026-10-22 each log line also
carries ``window_rows_s``, every row's seconds in that keypress window, so
the other-row time is split into the row keyed NEXT (a look at a verdict
that landed in this interval — the next item before Up), the row JUST keyed
(a digit does not advance), browsing or scrolling (any other row), and no
row current. "Next keypress", not "any later one": worked in order every
row ahead is keyed eventually, and the review's probe watched 780 s of
browsing become "verdict looks" once a later sitting reached those rows.
The warning then rests on the browsing share; a classify-path sitting with
no browsing is said to be one; keypresses without the map, or whose map
outruns the interval, are counted unsplit and the split stays silent when
they hold more of the other-row time than the split ones. Two known
limits of "the row just keyed": a scroll back starts on it, so a scroll's
first step lands there (a few seconds per scroll, flattering the verdict
side), and it is unbounded — a long pause on the classed row after its
digit counts as labour on that verdict at any length, the same blind spot
as time away with the row unchanged.

Every keypress (from 2026-10-20): the log, and figures PER ITEM
----------------------------------------------------------------
The record file keeps ONE keypress per detection, so three ordinary things
lost labour from it: a re-key overwrote the first pass's instant (that
pass's interval then landed on the NEXT item, doubled); the C → Up → digit
class pick overwrote the C with the digit; Backspace deleted the keypress
with the record. From 2026-10-20 the panel also appends every keypress, as
it happens, to ``review_queue/keypresses.jsonl`` (``tnv.keypress_log``),
with ``prior`` — what the panel held for the item before the key. This
report reads the log beside the records: a keypress present in both counts
once; a record keyed before the log existed is added from its own field.

With both the C and the digit on the timeline, a per-KEYPRESS mean would
read half the labour of a classified item, and the top of the 072 queue is
29–58 % confirm-and-classify. So every figure here is PER ITEM: each
within-gap interval is the time spent on the item it ended at, and an item
keyed more than once has its intervals summed before the mean, median and
tails are taken. The costing mean is working seconds ÷ items whose LAST
keypress is a verdict, which is what it was before the log when no item
was keyed twice (probed: identical on 60 items keyed once; identical on
40 % C → Up → digit; identical with ten scroll-backs). Three rules keep
it meaning that (measurement review 2026-10-20, each probed): an item
cleared and never keyed again is in the working time but NOT in the
denominator (else 4 % of items cleared read the hours per 1,000
verdicts 4 % low); an item whose SUMMED time exceeds the session gap is
dropped like a break (a C, a 200 s wait and a digit read as one 350 s
break before the log and must not become 350 s of labour after it); a
sitting's first item stays untimed when keyed again (its digit alone
would enter it at the class-pick time). The
per-keypress mean is printed beside it for comparison only, and re-keys get
their own line: how many, on how many items, their interval time and its
share of the working time, broken down by what the key did. The C → Up →
digit class pick ("refined") is NOT a second look and is printed apart
from the changed / cleared / after-clear ones; the second-look share is
a LOWER BOUND, since the scroll back down lands on the next new item.

How sure is the mean? (from 2026-10-20) — a bootstrap band over SITTINGS
-------------------------------------------------------------------------
A single mean from one afternoon says nothing about the next one. The
report prints a 95 % percentile-bootstrap band on the costing mean. The
unit resampled is the SITTING (one actor's run between breaks) when there
are at least 5 holding counted items: items inside a sitting are
correlated — same queue region, same fatigue — and the 072 rank-spread
plan deliberately makes sittings differ (29–58 % classify at the top,
2–6 % further down), so a band over items would be too narrow exactly
there. Below 5 sittings the band is resampled over items and printed with
the word OPTIMISTIC and the sitting count, never silently; the owner's
three-rank 072 sample will read that way until more sittings exist. A
sitting ends at a REAL break — twice the gap and never under 15 minutes —
not at every interval over the gap, else the long looks that drive cost
would manufacture the clusters (measurement review 2026-10-20, probed).
Even over sittings the band is ROUGH below 15 of them: a percentile
bootstrap over 5 clusters covered ~80 % in the review's probes, ~88 % at
10, with the misses mostly putting the true cost ABOVE the band; the
report says so on the line. The band is deterministic (fixed seed), is
printed beside "hours per 1,000 verdicts" with the same label, and the
per-sitting means are printed beside it. It is a statement about sampling
noise within the sittings timed, and nothing more: a rank-spread sample's
pooled mean weights each rank by the items timed there, not by that
rank's share of the queue (the top 100 of a 500-item sortie is a fifth of
the queue and a third of a three-rank sample), so the mean is NOT the
queue mean until it is re-weighted by rank.

A second band, from 2026-10-21, sits beside it from 3 sittings: a t(K−1)
interval on the linearised ratio (var(R) ≈ K/(K−1)·Σ(W_k − R·V_k)²/(ΣV)²).
On the review's probes (sitting effects lognormal, sd-log 0.35) it covered
~91 % at 5 sittings and ~92 % at 10 where the percentile bootstrap covered
~81 % and ~88 %; with wider sitting effects (sd-log 0.6) ~87–89 % against
~77–85 %. At 3–4 sittings, where the bootstrap falls back to items and
covers ~49 %, the t band still covers ~91 % at the price of a width near
the mean itself, and the line says to quote it. Its misses fall mostly
ABOVE the band (a symmetric interval on a right-skewed ratio), so a miss
under-states cost; the low edge is clamped at 0 and the line says when.
Below 15 sittings the reader takes the wider of the two, which in practice
is this one. It is as blind as the bootstrap to a queue whose mix differs
from the sittings timed.

The queue mean (from 2026-10-21) — re-weighted by rank band, and the plan
--------------------------------------------------------------------------
The pooled mean is the SAMPLE's mean: it weights each rank by the items
timed there, and the top of a 072 queue is where the 29–58 % confirm-and-
classify items are. When the site has a queue file the report also prints
the QUEUE-weighted mean: the queue split into equal rank bands (five by
default, ``--rank-bands``), each band's mean from the verdicts timed in it,
weighted by the band's share of the queue. ⚠️ That corrects the mix BETWEEN
bands and nothing inside one (measurement review 2026-10-21, probed): a
plan of three ~35-item clusters at ranks 0 / 250 / 450 fills three of five
bands with equal counts, so the figure IS the pooled mean and can never read
measured; and a cluster at the top of a band reads 12–29 % high where the
classify share falls across the band. So the plan is a SYSTEMATIC sample —
every ~5th item, ~100 items — which is unbiased to within +0.5 % in every
probe model and holds every band (owner's choice 2026-10-21); clusters at
band CENTRES are the fallback (−1 to −4 %). With every band held the figure
is the costing figure for this queue, with an item-level band on it
(OPTIMISTIC, like the pooled item band); with some bands untimed or thin it
is printed PARTIAL as the mean over the bands timed, NOT the queue mean,
and says when re-weighting changed nothing. The hours-for-this-queue line
shows the queue-weighted and the sample hours side by side when measured.
Ranks come from the queue file's item order; a timed item not in the queue
is counted and left out, and more unranked than ranked means the queue was
re-captured after the timing.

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
Fewer than 10 within-session items with a verdict: no rates are printed (NOT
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
    ON_ITEM_FIELD,
    ON_SCREEN_FIELD,
    REVIEW_QUEUE_DIRNAME,
    REVIEW_QUEUE_FILENAME,
    _read_json,
    load_adjudications,
)
from tnv.keypress_log import keypress_kind, read_keypress_log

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
    k = max(1, min(n, math.ceil(round(q * n, 9))))   # 0.025 * 2000 is 50.00000000000004 in float
    return float(sorted_values[k - 1])


def timed_keypresses(adjudications: dict[str, dict], keypress_log: Optional[dict] = None) -> dict:
    """Every keypress with a readable instant, oldest first, with the
    exclusion counts.

    The log (``review_queue/keypresses.jsonl``, from 2026-10-20, read by
    :func:`tnv.keypress_log.read_keypress_log`) holds every keypress,
    including those a record no longer does — a re-key's first pass, the C
    before its digit, a cleared verdict. Each record's own ``keyed_at_utc``
    is added when the log does not hold that same keypress (same id, same
    instant), so a file from before the log still measures, and a keypress
    present in both counts ONCE. Instants shared by two keypresses are
    excluded as before (two keys cannot share a microsecond).

    Returns ``{"keypresses": [{"ts", "id", "actor", "verdict", "kind"}, ...],
    "total": n records, "untimed": n records without a keypress,
    "verdicts_timed": n records whose keypress is on the timeline,
    "excluded_shared_instant": n records excluded for a shared instant,
    "keypresses_excluded_shared": n keypresses excluded (both sources),
    "log_keypresses": n log lines used, "log_unparsable": n log lines whose
    instant could not be read, "log_duplicates": n exact duplicate lines
    (same id, same instant — one keypress, a concatenated or restored log)}``.
    ``kind`` is :func:`tnv.keypress_log.keypress_kind` for a logged press and
    ``None`` for one known only from its record; the report judges re-keys
    from the timeline instead (see :func:`rekeys`).
    """
    presses: list[dict] = []
    logged: set = set()
    entries = (keypress_log or {}).get("entries") or []
    unparsable = duplicates = 0
    for e in entries:
        ts = _parse_stamp(e.get(KEYED_AT_FIELD))
        if ts is None:
            unparsable += 1
            continue
        did = str(e.get("detection_id"))
        if (did, ts) in logged:
            duplicates += 1                        # an exact duplicate line is ONE keypress
            continue
        actor = e.get(ACTOR_FIELD)
        presses.append({"ts": ts, "id": did, "actor": str(actor) if actor else None,
                        "verdict": e.get("verdict"), "verdict_class": e.get("verdict_class"),
                        "rejection_reason": e.get("rejection_reason"), "kind": keypress_kind(e)})
        logged.add((did, ts))
    total = untimed = 0
    record_presses: list[tuple] = []
    for did, entry in adjudications.items():
        if not isinstance(entry, dict):
            continue
        total += 1
        ts = _parse_stamp(entry.get(KEYED_AT_FIELD))
        if ts is None:
            untimed += 1
            continue
        record_presses.append((str(did), ts))
        if (str(did), ts) in logged:
            continue                                   # the same keypress, logged
        actor = entry.get(ACTOR_FIELD)
        presses.append({"ts": ts, "id": str(did), "actor": str(actor) if actor else None,
                        "verdict": entry.get("verdict"), "verdict_class": entry.get("verdict_class"),
                        "rejection_reason": entry.get("rejection_reason"), "kind": None})
    counts = Counter(p["ts"] for p in presses)
    shared = {ts for ts, n in counts.items() if n > 1}
    keypresses = sorted((p for p in presses if p["ts"] not in shared),
                        key=lambda p: (p["ts"], p["id"]))
    return {
        "keypresses": keypresses,
        "total": total,
        "untimed": untimed,
        "verdicts_timed": sum(1 for _, ts in record_presses if ts not in shared),
        "excluded_shared_instant": sum(1 for _, ts in record_presses if ts in shared),
        "keypresses_excluded_shared": sum(1 for p in presses if p["ts"] in shared),
        "log_keypresses": len(entries) - unparsable - duplicates,
        "log_unparsable": unparsable,
        "log_duplicates": duplicates,
    }


def _intervals(presses: list[dict]) -> list[dict]:
    """Consecutive gaps, oldest first, each knowing which item it timed."""
    out = []
    for a, b in zip(presses, presses[1:]):
        out.append({"seconds": (b["ts"] - a["ts"]).total_seconds(), "from_id": a["id"],
                    "to_id": b["id"], "from_utc": a["ts"].isoformat(), "to_utc": b["ts"].isoformat()})
    return out


def _intervals_per_actor(presses: list[dict]) -> tuple:
    """One timeline per ``actor`` (unrecorded actors form one timeline), the
    intervals pooled and ordered by start. Returns ``(intervals, n_timelines)``.

    Two seats keying the same file over the same hour interleave into one
    timeline otherwise, and every one of their intervals halves."""
    by_actor: dict = {}
    for p in presses:
        by_actor.setdefault(p["actor"], []).append(p)
    pooled: list[dict] = []
    for actor, group in by_actor.items():
        for iv in _intervals(sorted(group, key=lambda p: (p["ts"], p["id"]))):
            iv["actor"] = actor
            pooled.append(iv)
    pooled.sort(key=lambda iv: datetime.fromisoformat(iv["from_utc"]))   # instants, not strings
    return pooled, len(by_actor)


#: A sitting ends at a break of at least this long, whatever the gap.
SITTING_BREAK_MIN_S = 900.0


def sitting_break_s(session_gap_s: float) -> float:
    """The shortest interval that ends a sitting: twice the session gap,
    never under :data:`SITTING_BREAK_MIN_S`. Infinite when the gap is."""
    return max(2.0 * session_gap_s, SITTING_BREAK_MIN_S)


def item_times(intervals: list[dict], session_gap_s: float,
               resolved: Optional[set] = None) -> dict:
    """The per-item bookkeeping behind :func:`rates_at_gap`, shared with
    :func:`bootstrap_ci`: which items count, with how many seconds, whether
    they ended in a verdict, and which SITTING each belongs to.

    A sitting is one actor's run of keypresses between REAL breaks: an
    interval of at least :func:`sitting_break_s` — twice the gap, and never
    under 15 minutes. Not every interval over the gap: a look of 400 s is
    dropped from the timing like a break, but it does not end the sitting,
    else the heavy looks that drive cost would manufacture the clusters the
    band is resampled over (measurement review 2026-10-20: one such look
    per rank turned the owner's three-rank sample into six "sittings" and
    a band labelled fit to quote from). An item belongs to the sitting of
    its first counted interval. Returns ``{"items": {id: {"seconds",
    "verdict": bool, "sitting": (actor, k)}}, "n_intervals", "n_sittings"
    (sittings holding at least one VERDICT item), "untimed_items": set,
    "untimed_seconds", "over_items": {id: seconds}, "dropped": [seconds
    over the gap]}``.
    """
    break_s = sitting_break_s(session_gap_s)
    dropped = [iv["seconds"] for iv in intervals if iv["seconds"] > session_gap_s]
    # Items whose FIRST keypress was untimed — it started a timeline, or it
    # ended an interval over the gap. Their first look is unknown, so a
    # later key on them (the digit after a C) must not time them.
    first_utc: dict = {}
    for iv in intervals:
        for item, utc in ((iv["from_id"], iv["from_utc"]), (iv["to_id"], iv["to_utc"])):
            if item not in first_utc or datetime.fromisoformat(utc) < datetime.fromisoformat(first_utc[item]):
                first_utc[item] = utc
    timed_first = {iv["to_id"] for iv in intervals
                   if iv["seconds"] <= session_gap_s and iv["to_utc"] == first_utc[iv["to_id"]]}
    starts = {item for item in first_utc if item not in timed_first}
    # Sitting of each interval: per actor, in time order, a new sitting
    # after every REAL break.
    sitting_of: dict = {}
    counter: dict = {}
    for iv in sorted(intervals, key=lambda iv: (str(iv.get("actor")), datetime.fromisoformat(iv["from_utc"]))):
        actor = iv.get("actor")
        k = counter.get(actor, 0)
        sitting_of[(iv["to_id"], iv["to_utc"])] = (actor, k)
        if iv["seconds"] >= break_s:
            counter[actor] = k + 1
    items: dict = {}
    n_per_item: dict = {}
    untimed_items: set = set()
    untimed_seconds = 0.0
    for iv in intervals:
        if iv["seconds"] > session_gap_s:
            continue
        if iv["to_id"] in starts:
            untimed_items.add(iv["to_id"])
            untimed_seconds += iv["seconds"]
            continue
        rec = items.setdefault(iv["to_id"], {"seconds": 0.0, "verdict": True,
                                              "sitting": sitting_of[(iv["to_id"], iv["to_utc"])]})
        rec["seconds"] += iv["seconds"]
        n_per_item[iv["to_id"]] = n_per_item.get(iv["to_id"], 0) + 1
    over_items = {i: r["seconds"] for i, r in items.items() if r["seconds"] > session_gap_s}
    for i in over_items:
        del items[i]
    if resolved is not None:
        for i, r in items.items():
            r["verdict"] = i in resolved
    return {
        "items": items,
        "n_intervals": sum(n_per_item[i] for i in items),
        "n_sittings": len({r["sitting"] for r in items.values() if r["verdict"]}),
        "untimed_items": untimed_items,
        "untimed_seconds": float(untimed_seconds),
        "over_items": over_items,
        "dropped": dropped,
    }


def rates_at_gap(intervals: list[dict], session_gap_s: float, n_timed: int = 0,
                 n_timelines: int = 1, resolved: Optional[set] = None) -> dict:
    """The figures at one session gap, PER ITEM — per VERDICT in the
    denominator.

    Every within-gap interval is the time spent on the item it ended at,
    and an item keyed more than once — the C → Up → digit class pick, a
    changed mind, a clear and a re-key — has its intervals SUMMED before
    the mean, median and tails are taken. So the costing figure does not
    fall as the keyboard path doubles keypresses: with the log holding both
    the C and the digit, a per-keypress mean would read half the labour.
    ``mean_s_per_keypress`` is the per-interval mean, printed for
    comparison and never for cost.

    Three rules keep the figure meaning what it meant before the log
    (measurement review, 2026-10-20, each probed):

    * **An item is a verdict only if its LAST keypress is one.** An item
      cleared and never keyed again cost time (kept in the working seconds)
      but produced no verdict, so it is out of the denominator — else
      "hours per 1,000 verdicts" read 4 % low with 4 % of items cleared.
      ``resolved`` is the set of ids whose last keypress holds a verdict;
      ``None`` means every item does (a file from before the log).
    * **The gap test applies to an item's SUMMED time too.** The record
      alone showed a C, a 200 s wait and a digit as one 350 s interval and
      dropped it as a break; the log shows two pieces, each under the gap,
      and would have kept 350 s whole. Items whose sum exceeds the gap are
      dropped like a break and counted (``dropped_items``).
    * **An item whose FIRST keypress was untimed stays untimed.** That key
      started a timeline, or ended an interval over the gap (no interval,
      or a dropped one), so a later digit on it would enter it with the
      class pick alone. Such items are counted in ``n_items_untimed`` and
      their seconds kept out of the working time — exactly where the
      record-only method left them. An item timed on its first key and
      re-keyed after a break keeps its first look; the re-key's interval
      is the break, dropped as before.

    The thin-data thresholds count ITEMS with a verdict (``n_items``):
    rates are ``None`` below :data:`MIN_INTERVALS_FOR_RATES`, tails
    ``None`` below :data:`MIN_INTERVALS_FOR_TAILS`. Never 0 from no data.
    ``n_timelines`` is the number of actors whose keypresses were timed
    separately; each starts a session of its own."""
    it = item_times(intervals, session_gap_s, resolved)
    dropped = it["dropped"]
    unresolved = {i: r["seconds"] for i, r in it["items"].items() if not r["verdict"]}
    verdict_items = sorted(r["seconds"] for r in it["items"].values() if r["verdict"])
    n = it["n_intervals"]
    n_items = len(verdict_items)
    working = float(sum(r["seconds"] for r in it["items"].values()))   # the unresolved clears' time included
    row = {
        "session_gap_s": session_gap_s,
        "n_intervals": n,
        "n_items": n_items,
        "n_items_untimed": len(it["untimed_items"]),
        "untimed_item_seconds": it["untimed_seconds"],
        "n_unresolved": len(unresolved),
        "unresolved_seconds": float(sum(unresolved.values())),
        "sessions": (max(1, n_timelines) + len(dropped)) if intervals else (max(1, n_timelines) if n_timed else 0),
        "n_sittings": it["n_sittings"],
        "dropped_intervals": len(dropped),
        "dropped_seconds": float(sum(dropped)),
        "dropped_items": len(it["over_items"]),
        "dropped_item_seconds": float(sum(it["over_items"].values())),
        "working_seconds": working,
        "mean_s_per_verdict": None,
        "mean_s_per_keypress": None,
        "median_s_per_verdict": None,
        "p75_s_per_verdict": None,
        "p90_s_per_verdict": None,
        "verdicts_per_hour": None,
        "hours_per_1000_verdicts": None,
        "status": "not_measurable",
    }
    if n_items >= MIN_INTERVALS_FOR_RATES:
        mean = working / n_items
        row["mean_s_per_verdict"] = mean
        row["mean_s_per_keypress"] = working / n
        row["median_s_per_verdict"] = float(statistics.median(verdict_items))
        row["verdicts_per_hour"] = 3600.0 / mean if mean > 0 else None
        row["hours_per_1000_verdicts"] = mean * 1000.0 / 3600.0
        row["status"] = "indicative" if n_items < MIN_INTERVALS_FOR_TAILS else "measured"
        if n_items >= MIN_INTERVALS_FOR_TAILS:
            row["p75_s_per_verdict"] = _percentile(verdict_items, 0.75)
            row["p90_s_per_verdict"] = _percentile(verdict_items, 0.90)
    return row


#: Below this many sittings (holding a verdict item) the band is resampled
#: over ITEMS instead, and labelled optimistic: items inside one sitting are
#: correlated (same queue region, same fatigue), so an item-level band is
#: too narrow whenever the sittings differ. Owner's choice, 2026-10-20.
MIN_SITTINGS_FOR_CI = 5
#: Below this many sittings the sittings band is printed as ROUGH: a
#: percentile bootstrap over 5 clusters covered ~80 % in review probes
#: (lognormal sitting effects, sd-log 0.35; 77 % at sd-log 0.6), ~88 % at
#: 10, ~90 % at 15 —
#: and the misses mostly put the true cost ABOVE the band.
SITTINGS_FOR_FIRM_BAND = 15
#: Resamples and the seed: the band is reproducible run to run.
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20261020
CI_LEVEL = 0.95


def bootstrap_ci(items: dict, *, resamples: int = BOOTSTRAP_RESAMPLES,
                 seed: int = BOOTSTRAP_SEED, level: float = CI_LEVEL,
                 min_sittings: int = MIN_SITTINGS_FOR_CI) -> dict:
    """A percentile-bootstrap band on the costing mean (working seconds ÷
    verdict items) from :func:`item_times`'s ``items``.

    The unit resampled is the SITTING when there are at least
    ``min_sittings`` holding counted items: sittings are drawn with
    replacement, their seconds and verdict counts summed, the mean
    recomputed. Below that, items are resampled instead — a band that
    treats items as independent and is therefore OPTIMISTIC (too narrow)
    whenever the sittings differ, which the 072 rank-spread sample is
    designed to make them do; it is printed with that label and the
    sitting count, never silently. A resample with no verdict item is
    redrawn and counted. Deterministic for a given seed.

    ⚠️ Even over sittings the band is ROUGH below
    :data:`SITTINGS_FOR_FIRM_BAND` (coverage nearer 75–90 % than 95 % in
    review probes) and ``status`` says so. And it is a statement about
    sampling noise within the sittings timed: a rank-spread sample's
    pooled mean weights each rank by the items timed there, not by the
    rank's share of the queue, so it is NOT the queue mean — the
    per-sitting means are returned so the reader can see the spread.

    Returns ``{"basis": "sittings" | "items" | None, "n_sittings" (holding
    a verdict item), "n_items", "low", "high", "level", "resamples",
    "redrawn", "status": "sittings" | "rough" | "optimistic" |
    "not_computable", "sittings": [{"mean_s", "verdicts", "seconds"}, ...]
    in sitting order}``.
    """
    import random

    n_items = sum(1 for r in items.values() if r["verdict"])
    sittings: dict = {}
    for r in items.values():
        agg = sittings.setdefault(r["sitting"], [0.0, 0])
        agg[0] += r["seconds"]
        agg[1] += 1 if r["verdict"] else 0
    per_sitting = [{"mean_s": (w / v if v else None), "verdicts": v, "seconds": w}
                   for _, (w, v) in sorted(sittings.items(), key=lambda kv: (str(kv[0][0]), kv[0][1]))]
    n_sittings = sum(1 for _, v in sittings.values() if v)
    out = {"basis": None, "n_sittings": n_sittings, "n_items": n_items,
           "low": None, "high": None, "level": level, "resamples": resamples,
           "redrawn": 0, "status": "not_computable", "sittings": per_sitting}
    if n_items == 0 or resamples < 1:
        return out
    if n_sittings >= min_sittings:
        units = [tuple(v) for v in sittings.values()]
        out["basis"] = "sittings"
        out["status"] = "sittings" if n_sittings >= SITTINGS_FOR_FIRM_BAND else "rough"
    else:
        units = [(r["seconds"], 1 if r["verdict"] else 0) for r in items.values()]
        out["basis"], out["status"] = "items", "optimistic"
    rng = random.Random(seed)
    means: list[float] = []
    redrawn = 0
    while len(means) < resamples:
        draw = rng.choices(units, k=len(units))
        v = sum(u[1] for u in draw)
        if v == 0:
            redrawn += 1
            if redrawn > resamples:                   # cannot happen with a verdict item present
                break
            continue
        means.append(sum(u[0] for u in draw) / v)
    means.sort()
    alpha = (1.0 - level) / 2.0
    out["low"] = _percentile(means, alpha)
    out["high"] = _percentile(means, 1.0 - alpha)
    out["redrawn"] = redrawn
    return out


#: Two-sided 97.5 % quantiles of Student's t by degrees of freedom. Beyond
#: the table the next LOWER listed df is used (conservative); 1.960 at ∞.
_T_975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
          8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145,
          15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 21: 2.080,
          22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048,
          29: 2.045, 30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980}
#: Fewer sittings than this and the t interval is not printed (df would be 1).
MIN_SITTINGS_FOR_T = 3


def t_975(df: int) -> float:
    if df in _T_975:
        return _T_975[df]
    lower = [k for k in _T_975 if k <= df]
    return _T_975[max(lower)] if lower else _T_975[1]


def t_interval(items: dict, *, level: float = CI_LEVEL) -> dict:
    """A t(K−1) interval on the costing mean, the ratio R = ΣW ÷ ΣV over K
    sittings, from the linearised (delta-method) variance:
    var(R) ≈ K/(K−1) · Σ(W_k − R·V_k)² ÷ (ΣV)², half-width t₀.₉₇₅,K−1 · √var.

    The review of the bootstrap band (2026-10-20, probed) measured its real
    coverage at ~80 % with 5 sittings and ~88 % with 10, misses mostly ABOVE
    the band; this interval covered ~90 % at 5 and ~92 % at 10 on the same
    probes. Printed beside the bootstrap band from
    :data:`MIN_SITTINGS_FOR_T` sittings, with that comparison on the line,
    so the reader can take the wider of the two. Every sitting holding a
    counted item is a cluster, a sitting of clears included (W > 0, V = 0).
    Only ``level`` 0.95 is tabulated.

    Its misses fall mostly ABOVE the band (84–95 % of them in the review's
    probes): a symmetric linearised interval on a right-skewed ratio
    under-states cost when it misses, and the line says so. The low edge is
    clamped at 0 and the line says when it was (common at 3 sittings).

    Returns ``{"low", "high", "clamped", "n_sittings", "n_clear_only"
    (sittings holding clears and no verdict), "df", "t", "mean_s",
    "status": "t" | "not_computable"}``.
    """
    import math

    agg: dict = {}
    for r in items.values():
        a = agg.setdefault(r["sitting"], [0.0, 0])
        a[0] += r["seconds"]
        a[1] += 1 if r["verdict"] else 0
    k = len(agg)
    out = {"low": None, "high": None, "clamped": False, "n_sittings": k,
           "n_clear_only": sum(1 for _, v in agg.values() if v == 0),
           "df": max(k - 1, 0), "t": None, "mean_s": None, "level": level, "status": "not_computable"}
    total_v = sum(v for _, v in agg.values())
    if k < MIN_SITTINGS_FOR_T or total_v <= 0 or abs(level - 0.95) > 1e-9:
        return out
    total_w = sum(w for w, _ in agg.values())
    ratio = total_w / total_v
    ss = sum((w - ratio * v) ** 2 for w, v in agg.values())
    var = (k / (k - 1)) * ss / (total_v ** 2)
    t = t_975(k - 1)
    half = t * math.sqrt(var)
    out.update({"low": max(0.0, ratio - half), "high": ratio + half, "t": t,
                "clamped": ratio - half < 0.0, "mean_s": ratio, "status": "t"})
    return out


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


def rekeys(presses: list[dict], intervals: list[dict], session_gap_s: float) -> dict:
    """Keypresses on an item that already had an earlier keypress on the
    timeline — re-keys as their own labour line. ``seconds`` is the
    within-gap interval time those keypresses ended, already inside the
    per-item figures, and ``seconds_by_kind`` splits it by what the key
    did, judged against the PREVIOUS keypress on the item's timeline (not
    the line's own ``prior``, which only knows what THAT panel held — a
    second seat's first look at an item would otherwise read as "keyed
    again after a clear"; code review 2026-10-20): ``refined`` is the
    C → Up → digit CLASS PICK (same verdict, class or reason differs), not
    a second look; ``changed`` verdict, ``cleared``, ``after_clear`` (the
    previous key cleared it) and ``repeat`` (the same decision again) are
    second looks. ⚠️ A LOWER BOUND on what a second look costs: the
    interval ending at the re-key holds the scroll up and the look, but
    the scroll back down lands on the next new item (measurement review
    2026-10-20: 230 s printed against 310 s true on a probe with ten
    scroll-backs)."""
    prev: dict = {}
    kind_of: dict = {}
    for p in presses:
        q = prev.get(p["id"])
        if q is not None:
            if not p["verdict"]:
                kind = "cleared"
            elif not q["verdict"]:
                kind = "after_clear"
            elif q["verdict"] != p["verdict"]:
                kind = "changed"
            elif (q.get("verdict_class"), q.get("rejection_reason")) != (
                    p.get("verdict_class"), p.get("rejection_reason")):
                kind = "refined"
            else:
                kind = "repeat"
            kind_of[(p["id"], p["ts"].isoformat())] = kind
        prev[p["id"]] = p
    kinds = Counter(kind_of.values())
    by_kind: Counter = Counter()
    for iv in intervals:
        k = kind_of.get((iv["to_id"], iv["to_utc"]))
        if k is not None and iv["seconds"] <= session_gap_s:
            by_kind[k] += iv["seconds"]
    out = {"n": len(kind_of), "items": len({i for i, _ in kind_of}),
           "seconds": float(sum(by_kind.values())), "seconds_by_kind": {}}
    for k in ("changed", "refined", "cleared", "after_clear", "repeat"):
        out[k] = kinds.get(k, 0)
        out["seconds_by_kind"][k] = float(by_kind.get(k, 0.0))
    out["second_look_seconds"] = float(sum(v for k, v in by_kind.items() if k != "refined"))
    return out


#: Below this share of the paired interval time the report warns: most of
#: it had another row, or none, current.
ON_ITEM_BROWSING_BELOW = 0.7
#: At or above this share the keyed row was current for nearly the whole
#: interval — which is all the check can see.
ON_ITEM_ON_ROW_FROM = 0.9
#: The split (from 2026-10-22): at or above this share of the split interval
#: time spent on rows browsed — not keyed at the next keypress, and not the
#: row just keyed — the sitting BROWSED; below the lower one the other-row
#: time was looks at the row keyed next or the row just keyed. Uncalibrated
#: against a real log (none carries the map yet); they control wording only.
BROWSING_SHARE_WARN = 0.3
BROWSING_SHARE_NIL = 0.1


def _valid_seconds(value: object) -> Optional[float]:
    ok = (isinstance(value, (int, float)) and not isinstance(value, bool)
          and math.isfinite(value) and value >= 0)
    return float(value) if ok else None


def on_item_check(intervals: list[dict], adjudications: dict[str, dict],
                  keypress_log: Optional[dict], session_gap_s: float,
                  items: Optional[dict] = None) -> dict:
    """The paired self-check on the costing assumption (measurement review
    of #890, and its own review 2026-10-20): the per-item figure takes every
    within-gap interval as time spent on the item its keypress ended at.
    ``on_item_since_key_s`` is an independent measurement of the same
    window — the seconds the keyed item was the current row since the
    previous keypress — so for each within-gap interval whose keypress
    carries one, the interval minus it is time with ANOTHER row, or none,
    current — a look at the next row before Up on the classify path, a
    row browsed and never keyed, scrolling past keyed rows. From
    2026-10-22 the log line's ``window_rows_s`` (every row's seconds in
    the window) tells those apart: the row keyed at the NEXT keypress on
    this actor's timeline (within the gap) was a look at a verdict that
    landed in this interval; the row JUST keyed at the key that opened the
    window (a digit does not advance) was time after its own key; any
    other row was browsing or scrolling. "Next keypress" and not "any
    later keypress": worked in order, every row ahead is keyed eventually,
    and the review's probe watched 780 s of browsing turn into "verdict
    looks" once a later sitting reached those rows. The warning rests on
    the browsing share (:data:`BROWSING_SHARE_WARN`); keypresses logged
    without the map, or whose map outruns the interval, are counted
    unsplit, and the split stays silent when the unsplit keypresses hold
    more of the other-row time than the split ones.
    Paired per KEYPRESS, never per item: a per-item on-screen total covers every
    visit, including visits inside other items' intervals, so a per-item
    ratio shifts time between items and reads both above and below 1 for
    an operator who never browsed at all.

    Time-weighted: ``on_item_share`` = Σ on-item ÷ Σ interval over the
    pairs; a median would let 13 browsed items in 29 read as agreement.
    ⚠️ What it cannot see: time away from the screen with the row
    unchanged — a phone call, the as-built in another window — reads as
    on the row. A high share says the keyed row was current, not that the
    operator was looking. It DIAGNOSES; it alters no figure, because
    labour spent browsing is labour and the mean is labour per verdict
    either way — but a reader must know when half of it had another row
    current.

    Values are read from the log line of that keypress, else from the
    record when its instant is the interval's end (the record wins where
    both exist). With ``items`` (from :func:`item_times`) the pairs are
    restricted to intervals ending at a COUNTED item, the population the
    costing mean is taken over (a sitting-first item's digit interval and
    an item summed over the gap are out of both). A value above its
    interval (the panel's window starts at the previous key on THIS panel,
    the interval at the previous key on the actor's timeline — they differ
    only for one actor keying from two panels at once; or a foreign
    writer) is counted in ``n_over`` and clipped to the interval. Fewer
    than :data:`MIN_INTERVALS_FOR_RATES` pairs: not computable.
    Returns ``{"n", "n_over", "interval_seconds", "on_item_seconds",
    "other_row_seconds", "on_item_share", "status": "on_row" | "mixed" |
    "browsing" | "not_computable"}``.
    """
    looks: dict = {}
    rows_of: dict = {}                      # (id, instant) → {row: seconds in that window}
    for e in (keypress_log or {}).get("entries") or []:
        ts = _parse_stamp(e.get(KEYED_AT_FIELD))
        if ts is None:
            continue
        did = str(e.get("detection_id"))
        v = _valid_seconds(e.get(ON_ITEM_FIELD))
        if v is not None:
            looks[(did, ts.isoformat())] = v
        rows = e.get("window_rows_s")
        if isinstance(rows, dict):
            clean = {str(r): _valid_seconds(s) for r, s in rows.items()}
            clean = {r: s for r, s in clean.items() if s is not None}
            if clean:                                 # an empty or all-invalid map is no map
                rows_of[(did, ts.isoformat())] = clean
    for did, rec in adjudications.items():
        if isinstance(rec, dict):
            ts = _parse_stamp(rec.get(KEYED_AT_FIELD))
            if ts is None:
                continue
            v = _valid_seconds(rec.get(ON_ITEM_FIELD))
            if v is not None:
                looks[(str(did), ts.isoformat())] = v          # the record wins
    # The keypress that FOLLOWS each keypress on its actor's timeline, and
    # the one that preceded it: a row is a verdict look only when it is
    # keyed at the very next keypress within the gap (K = 1; review probe:
    # any-later-keypress turned 780 s of browsing into "verdict looks" once
    # the queue was worked in order), or when it is the row just keyed at
    # the key that opened this window (the digit path: a digit does not
    # advance, so the classed row stays current into the next window).
    next_of: dict = {}
    prev_of: dict = {}
    for iv in intervals:
        key = (iv["from_id"], iv["from_utc"], iv.get("actor"))
        next_of[key] = (iv["to_id"], iv["seconds"])
        prev_of[(iv["to_id"], iv["to_utc"], iv.get("actor"))] = iv["from_id"]
    pairs = [(looks[(iv["to_id"], iv["to_utc"])], iv["seconds"], iv["to_id"], iv["to_utc"], iv.get("actor"))
             for iv in intervals
             if iv["seconds"] <= session_gap_s and (iv["to_id"], iv["to_utc"]) in looks
             and (items is None or iv["to_id"] in items)]
    total = float(sum(s for _, s, _, _, _ in pairs))
    on_item = float(sum(min(v, s) for v, s, _, _, _ in pairs))
    out = {"n": len(pairs), "n_over": sum(1 for v, s, _, _, _ in pairs if v > s),
           "interval_seconds": total, "on_item_seconds": on_item,
           "other_row_seconds": total - on_item, "on_item_share": None,
           "status": "not_computable",
           # the split of the other-row time, from keypresses whose log line
           # carries every row's seconds in the window (from 2026-10-22):
           # the row keyed NEXT, the row JUST keyed, rows browsed, no row
           "n_split": 0, "split_interval_seconds": 0.0, "split_other_seconds": 0.0,
           "next_keyed_seconds": 0.0, "just_keyed_seconds": 0.0,
           "browsing_seconds": 0.0, "no_row_seconds": 0.0,
           "n_unsplit": 0, "unsplit_other_seconds": 0.0, "n_oversum": 0,
           "browsing_share": None, "status_split": None}
    for v, s, did, utc, actor in pairs:
        rows = rows_of.get((did, utc))
        other = s - min(v, s)
        others = {r: sec for r, sec in (rows or {}).items() if r != did}
        if rows is None or sum(others.values()) > other + 1.0:
            # no map, or a map whose rows outrun the interval (two clocks, a
            # foreign writer): which rows were inside the interval cannot
            # be known, so the keypress is counted unsplit, not clipped
            if rows is not None:
                out["n_oversum"] += 1
            out["n_unsplit"] += 1
            out["unsplit_other_seconds"] += other
            continue
        out["n_split"] += 1
        out["split_interval_seconds"] += s
        out["split_other_seconds"] += other
        nxt = next_of.get((did, utc, actor))
        next_row = nxt[0] if nxt and nxt[1] <= session_gap_s else None
        just_keyed = prev_of.get((did, utc, actor))
        accounted = 0.0
        for r, sec in others.items():
            accounted += sec
            if r == next_row:
                out["next_keyed_seconds"] += sec
            elif r == just_keyed:
                out["just_keyed_seconds"] += sec
            else:
                out["browsing_seconds"] += sec
        out["no_row_seconds"] += max(other - accounted, 0.0)
    if len(pairs) < MIN_INTERVALS_FOR_RATES or total <= 0:
        return out
    share = on_item / total
    out["on_item_share"] = share
    out["status"] = ("on_row" if share >= ON_ITEM_ON_ROW_FROM
                     else "browsing" if share < ON_ITEM_BROWSING_BELOW else "mixed")
    # The split speaks only when it covers the other-row time: enough
    # keypresses carry the map, the split keypresses HAD other-row time,
    # and the unsplit ones do not hold more of it than the split ones
    # (a log mixing old and new lines: review probe printed "verdict
    # looks" over 15 split pairs beside 13 min of unsplit browsing).
    if (out["n_split"] >= MIN_INTERVALS_FOR_RATES and out["split_interval_seconds"] > 0
            and out["split_other_seconds"] > 0
            and out["unsplit_other_seconds"] <= out["split_other_seconds"]):
        b = out["browsing_seconds"] / out["split_interval_seconds"]
        out["browsing_share"] = b
        out["status_split"] = ("browsing" if b >= BROWSING_SHARE_WARN - 1e-9
                               else "verdict_looks" if b < BROWSING_SHARE_NIL - 1e-9 else "mixed")
    return out


#: Equal rank bands the queue is split into for the queue-weighted mean.
DEFAULT_RANK_BANDS = 5


def queue_ranks(site_dir: Path) -> Optional[dict]:
    """``{"n": queue length, "rank_of": {detection_id: 0-based rank}}`` from
    ``review_queue/queue.json`` (items are stored in rank order), or ``None``
    when there is no readable queue."""
    p = site_dir / REVIEW_QUEUE_DIRNAME / REVIEW_QUEUE_FILENAME
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return None
    rank_of = {}
    for i, it in enumerate(items):
        did = it.get("detection_id") if isinstance(it, dict) else None
        if did is not None:
            rank_of.setdefault(str(did), i)
    return {"n": len(items), "rank_of": rank_of}


def rank_weighted(items: dict, ranks: Optional[dict], bands: int = DEFAULT_RANK_BANDS,
                  *, resamples: int = BOOTSTRAP_RESAMPLES, seed: int = BOOTSTRAP_SEED,
                  pooled_mean: Optional[float] = None) -> dict:
    """The costing mean re-weighted by the QUEUE's rank mix — and what that
    can and cannot correct.

    The pooled mean weights each rank by the items timed there. The queue is
    split into ``bands`` equal rank bands (boundaries ``b·n//bands``, the
    same boundaries the rows are labelled with); each band's mean is working
    seconds ÷ verdict items timed in it — the seconds of an item cleared and
    never keyed again go to its band's numerator and not its denominator,
    exactly as in the pooled mean; the queue-weighted mean is Σ band share ×
    band mean over the bands holding at least :data:`MIN_INTERVALS_FOR_RATES`
    timed verdicts, renormalised to the share those bands cover.

    ⚠️ What it corrects is the mix BETWEEN bands, nothing inside a band
    (measurement review 2026-10-21, probed): three clusters of ~35 items at
    ranks 0 / 250 / 450 fill three of five equal bands with equal counts, so
    the "queue-weighted" figure IS the pooled mean to the second decimal and
    can never read ``measured``; and a cluster at the TOP of a band reads
    12–29 % high where the classify share falls steeply across the first
    100 ranks, whatever the weighting. The report says both. The plan that
    makes this figure the queue's is a SYSTEMATIC sample — every ~5th item,
    ~100 items — unbiased to within +0.5 % in every probe model (owner's
    choice 2026-10-21); clusters at band centres are the fallback (−1 to
    −4 %).

    ``status``: ``measured`` when every band is held (the figure is this
    queue's mean, with a band on it: items resampled WITHIN bands, which
    treats items as independent and is therefore OPTIMISTIC, as the pooled
    item band is); ``partial`` when some bands are (the figure is the mean
    over the bands timed, NOT the queue mean, and the report says whether
    re-weighting changed anything); ``not_computable`` when none. Timed
    items not in the queue (ids from an earlier detect run) are counted as
    ``n_unranked`` and left out; more unranked than ranked means the queue
    file was re-captured after the timing.
    """
    import bisect
    import random

    out = {"bands": [], "n_bands": int(bands), "queue_n": None, "weighted_mean_s": None,
           "hours_per_1000_verdicts": None, "covered_share": 0.0, "status": "not_computable",
           "n_unranked": 0, "n_ranked": 0, "same_as_pooled": None,
           "low": None, "high": None, "level": CI_LEVEL, "stale_queue": False}
    if not ranks or not ranks.get("n") or bands < 1:
        return out
    n = int(ranks["n"])
    rank_of = ranks.get("rank_of") or {}
    out["queue_n"] = n
    bounds = [b * n // bands for b in range(bands + 1)]
    per_band: list[list] = [[] for _ in range(bands)]        # (seconds, is_verdict) per item
    for did, r in items.items():
        rank = rank_of.get(str(did))
        if rank is None:
            if r.get("verdict"):
                out["n_unranked"] += 1
            continue
        if r.get("verdict"):
            out["n_ranked"] += 1
        b = min(bands - 1, max(0, bisect.bisect_right(bounds, int(rank)) - 1))
        per_band[b].append((float(r["seconds"]), bool(r.get("verdict"))))
    out["stale_queue"] = out["n_unranked"] > out["n_ranked"] > 0 or (out["n_unranked"] > 0 and out["n_ranked"] == 0)

    def _weighted(samples: list) -> tuple:
        covered = 0.0
        weighted = 0.0
        for b in range(bands):
            share = (bounds[b + 1] - bounds[b]) / n
            seconds = sum(s for s, _ in samples[b])
            verdicts = sum(1 for _, v in samples[b] if v)
            if verdicts >= MIN_INTERVALS_FOR_RATES:
                covered += share
                weighted += share * (seconds / verdicts)
        return (weighted / covered if covered > 0 else None), covered

    for b in range(bands):
        lo, hi = bounds[b], bounds[b + 1]
        seconds = sum(s for s, _ in per_band[b])
        verdicts = sum(1 for _, v in per_band[b] if v)
        mean = seconds / verdicts if verdicts else None
        status = ("measured" if verdicts >= MIN_INTERVALS_FOR_RATES
                  else "thin" if verdicts else "untimed")
        out["bands"].append({"band": b + 1, "rank_from": lo, "rank_to": hi - 1, "share": (hi - lo) / n,
                             "verdicts": verdicts, "seconds": seconds, "mean_s": mean, "status": status})
    mean, covered = _weighted(per_band)
    if mean is None:
        return out
    out["weighted_mean_s"] = mean
    out["hours_per_1000_verdicts"] = mean * 1000.0 / 3600.0
    out["covered_share"] = covered
    out["status"] = "measured" if all(b["status"] == "measured" for b in out["bands"]) else "partial"
    if pooled_mean:
        out["same_as_pooled"] = abs(mean - pooled_mean) <= 0.005 * pooled_mean
    # A band on the weighted figure: items resampled WITHIN each band, the
    # same re-weighting applied — OPTIMISTIC (items as independent units).
    # Verdict items and cleared items are resampled SEPARATELY within a
    # band so every resample keeps the band's verdict count — else a band
    # at the 10-verdict floor drops out of its own resamples and the band
    # mixes two figures (review re-check 2026-10-21).
    rng = random.Random(seed)
    split = [([x for x in pb if x[1]], [x for x in pb if not x[1]]) for pb in per_band]
    means: list[float] = []
    for _ in range(resamples):
        draw = [(rng.choices(v, k=len(v)) if v else []) + (rng.choices(c, k=len(c)) if c else [])
                for v, c in split]
        m, _c = _weighted(draw)
        if m is not None:
            means.append(m)
    if len(means) >= MIN_INTERVALS_FOR_RATES:
        means.sort()
        alpha = (1.0 - CI_LEVEL) / 2.0
        out["low"], out["high"] = _percentile(means, alpha), _percentile(means, 1.0 - alpha)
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
    keypress_log: Optional[dict] = None,
    queue_ranks: Optional[dict] = None,
    rank_bands: int = DEFAULT_RANK_BANDS,
) -> dict:
    """Pure: the full report as a dict. See the module docstring.
    ``keypress_log`` is :func:`tnv.keypress_log.read_keypress_log`'s result
    (or ``None`` for a file measured from its records alone);
    ``queue_ranks`` is :func:`queue_ranks`'s (or ``None`` without a queue)."""
    tk = timed_keypresses(adjudications, keypress_log)
    presses = tk["keypresses"]
    intervals, n_timelines = _intervals_per_actor(presses)
    # An item is a verdict only if its LAST keypress holds one: a clear
    # that is never keyed again cost time and produced nothing.
    last: dict = {}
    for p in presses:
        last[p["id"]] = p["verdict"]
    resolved = {i for i, v in last.items() if v}
    head = rates_at_gap(intervals, session_gap_s, len(presses), n_timelines, resolved)
    items = item_times(intervals, session_gap_s, resolved)["items"]
    ci = bootstrap_ci(items) if head["status"] != "not_measurable" else None
    ci_t = t_interval(items) if head["status"] != "not_measurable" else None
    table_gaps = list(gaps)
    if session_gap_s not in table_gaps:
        table_gaps.append(session_gap_s)
    table = [rates_at_gap(intervals, g, len(presses), n_timelines, resolved)
             for g in sorted(table_gaps)]
    longest = sorted(intervals, key=lambda iv: iv["seconds"], reverse=True)[:LONGEST_LISTED]
    log = keypress_log or {}
    return {
        "verdicts_total": tk["total"],
        "verdicts_timed": tk["verdicts_timed"],
        "verdicts_untimed": tk["untimed"],
        "verdicts_excluded_shared_instant": tk["excluded_shared_instant"],
        "keypresses_timed": len(presses),
        "keypresses_excluded_shared": tk["keypresses_excluded_shared"],
        "keypress_log": {
            "present": bool(log.get("present")),
            "read_error": log.get("read_error"),
            "keypresses": tk["log_keypresses"],
            "malformed": int(log.get("malformed") or 0),
            "unparsable": tk["log_unparsable"],
            "duplicates": tk["log_duplicates"],
        },
        "rekeys": rekeys(presses, intervals, session_gap_s),
        "ci": ci,
        "rank_weighted": (rank_weighted(items, queue_ranks, rank_bands, pooled_mean=head["mean_s_per_verdict"])
                          if head["status"] != "not_measurable" else None),
        "ci_t": ci_t,
        "first_timed_utc": presses[0]["ts"].isoformat() if presses else None,
        "last_timed_utc": presses[-1]["ts"].isoformat() if presses else None,
        "headline": head,
        "gap_sensitivity": table,
        "longest_intervals": longest,
        "on_screen": on_screen_times(adjudications, session_gap_s),
        "on_item_check": on_item_check(intervals, adjudications, keypress_log, session_gap_s, items),
        "by_actor": verdicts_by_actor(adjudications),
        "actor_timelines": n_timelines,
        # Flattened headline figures, for callers that only want the number.
        **{k: head[k] for k in (
            "session_gap_s", "n_intervals", "n_items", "n_items_untimed", "n_unresolved",
            "dropped_items", "sessions", "n_sittings", "working_seconds",
            "mean_s_per_verdict", "mean_s_per_keypress", "median_s_per_verdict",
            "p75_s_per_verdict", "p90_s_per_verdict", "verdicts_per_hour",
            "hours_per_1000_verdicts", "status")},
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
    kl = report.get("keypress_log") or {}
    if kl.get("read_error"):
        L.append(f"keypress log UNREADABLE     ({kl['read_error']}) — review_queue/keypresses.jsonl exists;"
                 " the figures below are from the records alone, re-keys and clears unseen")
    elif kl.get("present"):
        L.append(f"keypresses in log           {kl['keypresses']:>8,}   (review_queue/keypresses.jsonl: every key,"
                 f" re-keys and clears included; {kl['malformed']:,} malformed lines, {kl['unparsable']:,} unreadable"
                 f" instants, {kl.get('duplicates', 0):,} duplicates)")
    rk = report.get("rekeys") or {}
    if rk.get("n"):
        L.append(f"  keyed again               {rk['n']:>8,}   on {rk['items']:,} items: changed {rk['changed']:,}"
                 f" · refined {rk['refined']:,} (class/reason added) · cleared {rk['cleared']:,}"
                 f" · after clear {rk['after_clear']:,} · repeat {rk['repeat']:,}")
    by_actor = report.get("by_actor") or []
    if by_actor:
        L.append("by actor                    " + " · ".join(
            f"{row['actor'] or '(unrecorded)'} {row['verdicts']:,}" for row in by_actor))
    if (report.get("actor_timelines") or 1) > 1:
        L.append(f"  keypress timelines        {report['actor_timelines']:>8,}   (one per actor; intervals pooled)")
    h = report["headline"]
    L.append(f"intervals within gap {_gap_label(h['session_gap_s']):>14}  {h['n_intervals']:>8,}"
             f"   on {h['n_items']:,} items with a verdict (the first item of each sitting is untimed,"
             " re-keyed or not)")
    if h.get("n_items_untimed"):
        L.append(f"  sitting-start items keyed again  {h['n_items_untimed']:>3,}   "
                 f"{_fmt(h['untimed_item_seconds'], ' s')} kept out: their first look is untimed")
    if h.get("n_unresolved"):
        L.append(f"  cleared, never keyed again {h['n_unresolved']:>7,}   "
                 f"{_fmt(h['unresolved_seconds'], ' s')} in the working time, not among the verdicts")
    if h.get("dropped_items"):
        L.append(f"  items over the gap, summed {h['dropped_items']:>7,}   "
                 f"{_fmt(h['dropped_item_seconds'] / 60.0, ' min')} dropped like a break (each key under"
                 " the gap, the item not)")
    if h["status"] == "not_measurable":
        L.append("")
        L.append(f"NOT MEASURABLE: fewer than {MIN_INTERVALS_FOR_RATES} timed items with a verdict. "
                 "Adjudicate in the operator panel (keys C / R / U) and run this again. "
                 "decided_at_utc is a save time and is deliberately not used.")
        return "\n".join(L)
    L.append("")
    tag = "   ⚠️ INDICATIVE ONLY (fewer than %d items)" % MIN_INTERVALS_FOR_TAILS \
        if h["status"] == "indicative" else ""
    L.append(f"MEAN seconds per verdict    {_fmt(h['mean_s_per_verdict']):>8}   ← use this for cost{tag}"
             "   (per ITEM: all of an item's keypresses summed)")
    if rk.get("n"):
        sk = rk["seconds_by_kind"]
        share = 100.0 * rk["second_look_seconds"] / h["working_seconds"] if h["working_seconds"] else 0.0
        L.append(f"  of which second looks     {_fmt(rk['second_look_seconds'] / 60.0, ' min'):>12}   "
                 f"(≥ {share:.0f} % of working time, a lower bound — the scroll back down lands on the next item;"
                 f" changed {_fmt(sk['changed'], ' s')} · cleared {_fmt(sk['cleared'], ' s')}"
                 f" · after clear {_fmt(sk['after_clear'], ' s')} · repeat {_fmt(sk['repeat'], ' s')})")
        L.append(f"  of which class picks      {_fmt(sk['refined'] / 60.0, ' min'):>12}   "
                 "(the Up-and-digit after a C: not a second look, inside the item figures)")
    if h.get("mean_s_per_keypress") is not None and h["n_intervals"] != h["n_items"]:
        L.append(f"mean seconds per KEYPRESS   {_fmt(h['mean_s_per_keypress']):>8}   ({h['n_intervals']:,} keypresses on"
                 f" {h['n_items']:,} items; C → digit is two keys on one item — NOT for costing)")
    ci = report.get("ci") or {}
    band_tag = ""
    if ci.get("low") is not None:
        pct = int(round(ci["level"] * 100))
        if ci["status"] == "sittings":
            how = (f"bootstrap over {ci['n_sittings']:,} sittings, {ci['resamples']:,} resamples;"
                   " the band to quote a range from")
        elif ci["status"] == "rough":
            how = (f"bootstrap over {ci['n_sittings']:,} sittings, {ci['resamples']:,} resamples — ROUGH below"
                   f" {SITTINGS_FOR_FIRM_BAND}: real coverage nearer 75–90 % than {pct} %, misses mostly ABOVE the band")
            band_tag = ", ROUGH"
        else:
            how = (f"bootstrap over {ci['n_items']:,} ITEMS — {ci['n_sittings']:,} sitting"
                   f"{'s' if ci['n_sittings'] != 1 else ''} is too few to resample (needs {MIN_SITTINGS_FOR_CI});"
                   " items inside a sitting are correlated, so this band is OPTIMISTIC")
            band_tag = ", OPTIMISTIC"
        L.append(f"  {pct} % band             {_fmt(ci['low']):>8} – {_fmt(ci['high'])} s   ({how})")
        ct = report.get("ci_t") or {}
        if ct.get("status") == "t":
            if ci["status"] == "optimistic":
                steer = (" — the item band above covers ~50 % at 3–4 sittings in the review's probes;"
                         " THIS is the band to quote, however wide")
            elif ci["n_sittings"] < SITTINGS_FOR_FIRM_BAND:
                steer = (" — below 15 sittings this covers better than the bootstrap (~90 % at 5, ~92 % at 10"
                         " against ~80 % / ~88 % in the review's probes): quote the wider of the two")
            else:
                steer = ""
            span = (f"< {_fmt(ct['high'])} s (low edge clamped at 0)" if ct["clamped"]
                    else f"{_fmt(ct['low']):>8} – {_fmt(ct['high'])} s")
            clears = (f", {ct['n_clear_only']:,} of them clears only" if ct["n_clear_only"] else "")
            L.append(f"  t band ({ct['df']} df)         {span}   "
                     f"(t over {ct['n_sittings']:,} sittings{clears}, linearised ratio; misses mostly ABOVE the"
                     f" band{steer})")
        means = [s for s in ci.get("sittings") or [] if s["mean_s"] is not None]
        if means:
            L.append("  per sitting             " + " · ".join(
                f"{_fmt(s['mean_s'], ' s')} ({s['verdicts']:,})" for s in means)
                + "   (mean s per verdict, verdicts; a sitting ends at a break of"
                f" {sitting_break_s(h['session_gap_s']) / 60.0:,.0f}+ min; a pooled mean weights each"
                " rank by the items timed there, NOT by its share of the queue)")
    L.append(f"hours per 1,000 verdicts    {_fmt(h['hours_per_1000_verdicts'], digits=2):>8}"
             + (f"   (band {_fmt(ci['low'] * 1000.0 / 3600.0)} – {_fmt(ci['high'] * 1000.0 / 3600.0)}{band_tag})"
                if ci.get("low") is not None else ""))
    rw = report.get("rank_weighted") or {}
    if rw.get("status") in ("measured", "partial"):
        same = "" if not rw.get("same_as_pooled") else \
            " — re-weighting changed NOTHING: the bands timed hold equal counts in equal shares"
        band = (f"   band {_fmt(rw['low'])} – {_fmt(rw['high'])} s (items within bands; OPTIMISTIC)"
                if rw.get("low") is not None else "")
        if rw["status"] == "measured":
            tag = "← the costing figure for THIS queue (every band held)"
        else:
            missing = ", ".join(f"{b['band']}" + (" thin" if b["status"] == "thin" else "")
                                for b in rw["bands"] if b["status"] != "measured")
            tag = (f"PARTIAL: the mean over the bands timed ({100.0 * rw['covered_share']:.0f} % of the queue),"
                   f" NOT the queue mean — band(s) {missing} not held{same}")
        L.append(f"queue-weighted mean ({rw['n_bands']} rank bands) {_fmt(rw['weighted_mean_s']):>8} s"
                 f"   hours per 1,000 {_fmt(rw['hours_per_1000_verdicts'], digits=2)}{band}   {tag}")
        L.append("  by band: " + " · ".join(
            f"ranks {b['rank_from']}–{b['rank_to']}: "
            + (f"{_fmt(b['mean_s'])} s ({b['verdicts']:,})" if b["mean_s"] is not None else "untimed")
            + (" thin" if b["status"] == "thin" else "")
            for b in rw["bands"])
            + (f"   ({rw['n_unranked']:,} timed items not in the queue, left out)" if rw["n_unranked"] else ""))
        L.append("  (corrects the mix BETWEEN bands only: a cluster at the top of a band still reads high where the"
                 " classify share falls across the band; a SYSTEMATIC sample — every ~5th item — is the plan that"
                 " makes this the queue's figure)")
        if rw.get("stale_queue"):
            L.append(f"  ⚠️ {rw['n_unranked']:,} timed items are not in the queue file and only {rw['n_ranked']:,} are:"
                     " the queue was re-captured after most of the timing — the bands above rank the few that remain")
    elif rw.get("queue_n"):
        if rw.get("stale_queue"):
            L.append(f"queue-weighted mean ({rw['n_bands']} rank bands)   not computable: {rw['n_unranked']:,} timed"
                     f" items are not in the queue file and {rw['n_ranked']:,} are — the queue was re-captured after"
                     " the timing, so ranks are unknown; the mean above is the SAMPLE's")
        else:
            L.append(f"queue-weighted mean ({rw['n_bands']} rank bands)   not computable: no band holds"
                     f" {MIN_INTERVALS_FOR_RATES} timed verdicts"
                     + (f" ({rw['n_unranked']:,} timed items not in the queue)" if rw["n_unranked"] else "")
                     + " — the mean above is the SAMPLE's, not the queue's")
    if queue_size:
        sample_hrs = h["mean_s_per_verdict"] * queue_size / 3600.0
        if rw.get("status") == "measured":
            q_hrs = rw["weighted_mean_s"] * queue_size / 3600.0
            L.append(f"hours for this queue        {_fmt(q_hrs, digits=1):>8}   ({queue_size:,} items at the queue-weighted"
                     f" mean; {_fmt(sample_hrs, digits=1)} at the sample mean; first items and breaks NOT included)")
        else:
            L.append(f"hours for this queue        {_fmt(sample_hrs, digits=1):>8}   ({queue_size:,} items at the SAMPLE"
                     " mean — not the queue's; first items and breaks NOT included)")
    L.append(f"verdicts per hour (in session) {_fmt(h['verdicts_per_hour']):>5}")
    L.append(f"median seconds (typical item, NOT for costing) {_fmt(h['median_s_per_verdict'])}"
             f"   p75 {_fmt(h['p75_s_per_verdict'])}   p90 {_fmt(h['p90_s_per_verdict'])}")
    seats = report.get("actor_timelines") or 1
    L.append(f"working time                {_fmt(h['working_seconds'] / 60.0, ' min'):>12}"
             f"   {report['first_timed_utc']} → {report['last_timed_utc']}"
             + (f"   (person-time summed over {seats} seats)" if seats > 1 else ""))
    L.append(f"breaks (> gap) dropped      {h['dropped_intervals']:>8,}   totalling {_fmt(h['dropped_seconds'] / 60.0, ' min')}")
    chk = report.get("on_item_check") or {}
    if chk.get("status") == "not_computable" and chk.get("n"):
        L.append(f"self-check: keyed row current   n {chk['n']:,} keypresses   (too few to quote; needs"
                 f" {MIN_INTERVALS_FOR_RATES})")
    elif chk.get("on_item_share") is not None:
        pct = 100.0 * chk["on_item_share"]
        L.append(f"self-check: keyed row current   n {chk['n']:,} keypresses   {pct:.0f} % of their interval time"
                 f"   ({100.0 - pct:.0f} % = {_fmt(chk['other_row_seconds'] / 60.0, ' min')} with another row,"
                 f" or none, current: the row keyed next, the row just keyed, browsing, scrolling"
                 + (f"; {chk['n_over']:,} over the interval, clipped" if chk["n_over"] else "") + ")")
        if chk.get("n_split"):
            L.append(f"  of which: the row keyed next {_fmt(chk['next_keyed_seconds'] / 60.0, ' min')}"
                     f" · the row just keyed {_fmt(chk['just_keyed_seconds'] / 60.0, ' min')}"
                     f" · browsing / scrolling {_fmt(chk['browsing_seconds'] / 60.0, ' min')}"
                     f" · no row current {_fmt(chk['no_row_seconds'] / 60.0, ' min')}"
                     f"   (split known for {chk['n_split']:,} of {chk['n']:,} keypresses"
                     + (f"; {chk['n_unsplit']:,} unsplit holding {_fmt(chk['unsplit_other_seconds'] / 60.0, ' min')}"
                        if chk["n_unsplit"] else "")
                     + (f", {chk['n_oversum']:,} with a map outrunning the interval" if chk["n_oversum"] else "")
                     + ")")
        if chk["status"] == "browsing" and chk.get("status_split") == "verdict_looks":
            L.append("  (that other-row time was the row keyed next or the row just keyed — labour on verdicts,"
                     " not browsing; the mean above is labour per verdict)")
        elif chk["status"] == "browsing" and chk.get("status_split") == "browsing":
            L.append(f"  ⚠️ {100.0 * chk['browsing_share']:.0f} % of the interval time was BROWSING — rows not"
                     " keyed next and not just keyed: the mean above is labour per verdict, well above the time"
                     " on the verdicts themselves")
        elif chk["status"] == "browsing":
            L.append("  ⚠️ most of the interval time had another row current — the row keyed next, rows browsed,"
                     " scrolling: the mean above is labour per verdict, well above the time on the verdict's own row"
                     + ("" if chk.get("n_split") else "; keypresses logged before 2026-10-22 cannot say which"))
        elif chk["status"] == "on_row":
            L.append("  (the keyed row was current for nearly the whole interval — all the check can see: time away"
                     " from the screen with the row unchanged reads as on the row)")
        else:
            L.append("  (some of the interval time had another row current — the row keyed next, the row just keyed, browsing,"
                     " scrolling: the mean is labour per verdict and a little more than time on the row)")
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
    L.append(f"  {'gap':>16} {'n':>6} {'items':>6} {'mean s':>8} {'median s':>9} {'verdicts/h':>11} {'h/1000':>8} {'dropped':>8} {'dropped min':>12}")
    for row in report["gap_sensitivity"]:
        L.append(f"  {_gap_label(row['session_gap_s']):>16} {row['n_intervals']:>6,} {row['n_items']:>6,} "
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
        description="Seconds per human verdict, from keyed_at_utc in review_queue/adjudications.json "
                    "and every keypress in review_queue/keypresses.jsonl.",
    )
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--session-gap-s", type=float, default=DEFAULT_SESSION_GAP_S,
                    help="an interval longer than this is a break, not a verdict "
                         f"(default {DEFAULT_SESSION_GAP_S:.0f}; the table shows the others)")
    ap.add_argument("--rank-bands", type=int, default=DEFAULT_RANK_BANDS,
                    help="equal rank bands the queue is split into for the queue-weighted mean "
                         f"(default {DEFAULT_RANK_BANDS})")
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
    report = adjudication_throughput(adjudications, session_gap_s=args.session_gap_s,
                                     keypress_log=read_keypress_log(args.site_dir),
                                     queue_ranks=queue_ranks(args.site_dir),
                                     rank_bands=max(1, args.rank_bands))
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(format_report(report, site_label=str(label),
                            queue_size=_queue_size(args.site_dir)))
    # Exit 1 when there is nothing to measure, so a script cannot read silence
    # as a result.
    # ...and an unreadable keypress log is not a result either: the figures
    # printed are records-only semantics, which a script must not take as
    # the log's.
    if report["keypress_log"].get("read_error"):
        return 1
    return 0 if report["status"] != "not_measurable" else 1


if __name__ == "__main__":
    raise SystemExit(cli())
