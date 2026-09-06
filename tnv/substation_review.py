"""Turn substation detections into a queue a human can adjudicate.

Second bite of the substation screening path, after
:mod:`tnv.substation_identity`. Solar's review queue is solar-shaped all the
way down — it ranks on ``abs(delta_t_c)``, keys on ``module_id``, and enriches
from ``analysis/anomalies.json`` — so this is a sibling rather than a
generalisation of it.

🔴 DIFFERENT ARTEFACTS, DIFFERENT FILENAMES
-------------------------------------------
This writes ``review_queue/substation_queue.json`` and reads
``review_queue/substation_adjudications.json``, deliberately NOT the
``queue.json`` / ``adjudications.json`` that solar uses. The review_queue
directory is per-site, and a site could in principle carry both. Solar already
has one 🔴 note in :mod:`tnv.review_queue` about two different artefacts
wearing the same filename (holdout vs active-learning); this does not add a
third.

What a verdict attaches to
--------------------------
Every item is keyed by :func:`tnv.substation_identity.asset_key`, never by
``detection_id`` — that is a fresh ``uuid4`` per run, and solar measured 0 of
102 surviving a re-run. Detections that cannot produce a stable key are
COUNTED and reported, never silently dropped: a queue that quietly shrinks
looks exactly like a site with fewer problems.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from tnv.substation_identity import asset_key

SUBSTATION_QUEUE_SCHEMA_VERSION = 1
REVIEW_QUEUE_DIRNAME = "substation_review_queue"
SUBSTATION_QUEUE_FILENAME = "substation_queue.json"
SUBSTATION_ADJUDICATIONS_FILENAME = "substation_adjudications.json"

#: Ranking order for severity when one was assigned. Unknown/absent tiers do
#: NOT map to 0 — see :func:`queue_sort_key`.
_TIER_RANK = {"critical": 4, "major": 3, "minor": 2, "monitor": 1}


@dataclass
class SubstationReviewItem:
    """One substation detection awaiting a human verdict."""

    #: Stable across re-runs. The key a verdict is filed under.
    asset_key: str
    #: Carried for traceability only. NEVER used to join a verdict — it is a
    #: fresh uuid4 each run.
    detection_id: Optional[str] = None
    bay_id: Optional[str] = None
    bay_name: Optional[str] = None
    component_class: Optional[str] = None
    component_material: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    peak_temp_c: Optional[float] = None
    delta_t_phase_c: Optional[float] = None
    delta_t_ambient_c: Optional[float] = None
    severity_tier: Optional[str] = None
    confidence: Optional[float] = None
    model_version: Optional[str] = None
    head_key: Optional[str] = None
    #: 🔴 CARRIED ON THE RECORD, never re-derived from site.toml at export
    #: time. Substation imagery is BCSI / CEII-sensitive under NERC CIP-011-3,
    #: and only ``"public"`` may reach a customer. The classification that
    #: applied when the detection was MADE is the one that governs it; reading
    #: the config again later would let an edit to site.toml retroactively
    #: declassify records captured under a stricter setting.
    #:
    #: ⛔ ``None`` here means UNKNOWN, which is not permission. The screening
    #: gate refuses anything that is not exactly ``"public"``.
    nerc_cip_classification: Optional[str] = None
    #: The thermal frame this detection came from, so a reviewer can OPEN the
    #: image rather than adjudicate a row of numbers.
    #:
    #: ⚠️ I recorded this twice as a structural gap needing a contract change.
    #: It was not. `thermography.extract.substation.thermal` already writes
    #: `provenance["raw_paths"] = [str(image_file), str(telemetry_path)]`, and
    #: `ml.inference.substation.detect` deep-copies the whole provenance onto
    #: every detection, where `record.to_dict()` serialises it. The path was on
    #: disk in `substation_detections.json` the entire time; nothing surfaced
    #: it. Checking cost one grep.
    #:
    #: ⛔ None means the run genuinely recorded no source path — NOT that the
    #: frame is unavailable. Callers must show the difference; a reviewer who
    #: cannot see the image is reviewing the numbers only.
    source_frame: Optional[str] = None
    #: Filled by adjudication; None means not yet reviewed.
    verdict: Optional[str] = None

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items()}


@dataclass
class SubstationReviewQueue:
    """One run's worth of substation detections, ordered for review."""

    schema_version: int
    site_short_id: str
    captured_at_utc: str
    unpublishable_reasons: list
    items: list = field(default_factory=list)
    #: Detections flagged before any cap. Equals ``len(items)`` when uncapped;
    #: larger when capped, so "top N of total" is always recoverable and the
    #: cap is never silent.
    total_flagged: int = 0
    max_items: Optional[int] = None
    #: ⚠️ Detections that could not produce a stable key and are therefore NOT
    #: in this queue. Reported because a queue that quietly shrinks is
    #: indistinguishable from a site with fewer problems.
    unkeyable_excluded: int = 0
    #: Of those, how many collided on an identical key. A duplicate key would
    #: let one verdict attach to the wrong observation of the same component,
    #: which is strictly worse than no match — so both copies are dropped.
    duplicate_key_excluded: int = 0

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["items"] = [i.to_dict() for i in self.items]
        return d


def queue_sort_key(item: SubstationReviewItem) -> tuple:
    """Order for review: most likely to matter first.

    Severity tier first (a graded finding outranks an ungraded one), then the
    larger of the two ΔT readings.

    ⛔ ABSENT IS NOT ZERO, AND NOT LAST-BECAUSE-SMALL. A detection with no
    severity tier and no ΔT is not a cool component — it is an unmeasured one,
    and NETA severity is unavailable whenever there is no same-class peer in
    frame, which is common and says nothing about the fault. Sorting it as 0.0
    would bury exactly the findings nobody has looked at underneath every
    measured-and-mild one. They sort after the measured items but are ordered
    among themselves by confidence, so they stay reviewable rather than
    disappearing off the end of a capped queue.
    """
    tier = _TIER_RANK.get((item.severity_tier or "").strip().lower(), 0)
    dts = [abs(v) for v in (item.delta_t_phase_c, item.delta_t_ambient_c)
           if isinstance(v, (int, float)) and not isinstance(v, bool)]
    measured = bool(dts) or tier > 0
    # Sorted descending, so `measured` first puts measured items ahead of
    # unmeasured ones regardless of magnitude.
    return (
        1 if measured else 0,
        tier,
        max(dts) if dts else 0.0,
        item.confidence if isinstance(item.confidence, (int, float)) else 0.0,
    )


def _item_from_detection(det: dict) -> Optional[SubstationReviewItem]:
    """Build one item, or ``None`` when no stable key can be formed."""
    key = asset_key(_AttrView(det))
    if key is None:
        return None
    return SubstationReviewItem(
        asset_key=key,
        detection_id=det.get("detection_id"),
        bay_id=det.get("bay_id"),
        bay_name=det.get("bay_name"),
        component_class=_plain(det.get("component_class")),
        component_material=det.get("component_material"),
        lat=_num(det.get("centroid_lat")),
        lon=_num(det.get("centroid_lon")),
        peak_temp_c=_num(det.get("peak_temp_c")),
        delta_t_phase_c=_num(det.get("delta_t_phase_c")),
        delta_t_ambient_c=_num(det.get("delta_t_ambient_c")),
        severity_tier=_plain(det.get("severity_tier")),
        confidence=_num(det.get("confidence")),
        model_version=det.get("model_version"),
        head_key=_plain(det.get("head_key")),
        nerc_cip_classification=_plain(det.get("nerc_cip_classification")),
        source_frame=_source_frame(det),
    )


def build_queue(
    detections: list,
    *,
    site_short_id: str,
    unpublishable_reasons: Optional[list] = None,
    max_items: Optional[int] = None,
) -> SubstationReviewQueue:
    """Pure function: detections -> an ordered, de-duplicated queue.

    ⛔ A key seen twice removes BOTH copies rather than keeping the first.
    Two detections claiming the same physical component mean the run cannot
    say which one a reviewer is looking at, and a verdict filed against the
    wrong observation is a wrong finding in a document whose whole claim is
    that a human stood behind every line. Solar reached the same conclusion in
    ``tnv.screening`` and it is the same reasoning here.
    """
    items: list = []
    unkeyable = 0
    for det in detections:
        if not isinstance(det, dict):
            unkeyable += 1
            continue
        item = _item_from_detection(det)
        if item is None:
            unkeyable += 1
            continue
        items.append(item)

    seen: dict = {}
    for it in items:
        seen[it.asset_key] = None if it.asset_key in seen else it
    kept = [v for v in seen.values() if v is not None]
    duplicate_excluded = len(items) - len(kept)

    kept.sort(key=queue_sort_key, reverse=True)
    total = len(kept)
    if max_items is not None and max_items >= 0:
        kept = kept[:max_items]

    return SubstationReviewQueue(
        schema_version=SUBSTATION_QUEUE_SCHEMA_VERSION,
        site_short_id=site_short_id,
        captured_at_utc=datetime.now(timezone.utc).isoformat(),
        unpublishable_reasons=list(unpublishable_reasons or []),
        items=kept,
        total_flagged=total,
        max_items=max_items,
        unkeyable_excluded=unkeyable,
        duplicate_key_excluded=duplicate_excluded,
    )


def capture_substation_review_queue(
    site_dir: str | Path,
    *,
    max_items: Optional[int] = None,
) -> SubstationReviewQueue:
    """Read a run's detections and write an adjudicable queue beside them."""
    site = Path(site_dir)
    analysis = site / "analysis"
    detections = _read_json(analysis / "substation_detections.json") or []
    if not isinstance(detections, list):
        detections = []
    summary = _read_json(analysis / "substation_summary.json") or {}
    reasons = summary.get("unpublishable_reasons") if isinstance(summary, dict) else []

    queue = build_queue(
        detections,
        site_short_id=str((summary or {}).get("site_id") or site.name),
        unpublishable_reasons=reasons if isinstance(reasons, list) else [],
        max_items=max_items,
    )

    out_dir = site / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / SUBSTATION_QUEUE_FILENAME).write_text(
        json.dumps(queue.to_dict(), indent=2), encoding="utf-8")
    return queue


def load_substation_adjudications(site_dir: str | Path) -> dict:
    """Verdicts keyed by ``asset_key``. ``{}`` when none have been made.

    ⚠️ An empty dict means "nobody has reviewed this yet", which is NOT the
    same as "nothing was wrong". Callers must not render the two the same way.
    """
    p = (Path(site_dir) / REVIEW_QUEUE_DIRNAME
         / SUBSTATION_ADJUDICATIONS_FILENAME)
    doc = _read_json(p)
    if not isinstance(doc, dict):
        return {}
    adj = doc.get("adjudications", doc)
    return adj if isinstance(adj, dict) else {}


VALID_VERDICTS = ("confirmed", "rejected", "unsure")


def save_substation_adjudications(
    site_dir: "str | Path",
    adjudications: dict,
    *,
    site_short_id: str = "",
    updated_at_utc: "Optional[str]" = None,
) -> Path:
    """Write the durable human verdicts, keyed by ``asset_key``.

    🔴 ATOMIC — temp file in the same directory, then :func:`os.replace`. This
    file is the whole reason verdicts live apart from the queue: it is the
    record of irreplaceable human judgement, and a plain ``write_text``
    truncates the target before writing, so a failure mid-write would destroy
    every PREVIOUSLY saved verdict rather than merely failing to add the new
    one. Same discipline as :func:`tnv.review_queue.save_adjudications`.

    ⛔ RAISES on failure. Unlike the read path, a save that did not happen must
    never look like one that did — the operator's labels are otherwise silently
    gone and nothing downstream can tell.

    Verdicts already on disk are preserved unless this call supersedes them,
    and each keeps its original ``decided_at_utc`` so the field measures when a
    decision was MADE rather than when the file was last written.
    """
    import json as _json
    import os
    import tempfile
    from datetime import datetime, timezone

    site = Path(site_dir)
    out_dir = site / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)

    if updated_at_utc is None:
        updated_at_utc = datetime.now(timezone.utc).isoformat()

    prior = load_substation_adjudications(site)
    merged: dict = {}
    for key, verdict in {**prior, **(adjudications or {})}.items():
        if not isinstance(verdict, dict):
            continue
        row = dict(verdict)
        was = prior.get(key)
        # Keep the original stamp when the decision itself has not changed;
        # otherwise every timestamp collapses to the last save and the field
        # measures nothing.
        if (isinstance(was, dict)
                and was.get("verdict") == row.get("verdict")
                and was.get("decided_at_utc")):
            row["decided_at_utc"] = was["decided_at_utc"]
        else:
            row.setdefault("decided_at_utc", updated_at_utc)
        merged[key] = row

    doc = {
        "schema_version": SUBSTATION_QUEUE_SCHEMA_VERSION,
        "site_short_id": site_short_id or site.name,
        "updated_at_utc": updated_at_utc,
        "adjudications": merged,
    }
    target = out_dir / SUBSTATION_ADJUDICATIONS_FILENAME
    fd, tmp = tempfile.mkstemp(dir=str(out_dir), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            _json.dump(doc, fh, indent=2)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return target


def record_verdict(
    site_dir: "str | Path",
    asset_key: str,
    verdict: str,
    *,
    reviewer: "Optional[str]" = None,
    note: "Optional[str]" = None,
) -> Path:
    """Record ONE human verdict against a queued substation finding.

    ⛔ Refuses an ``asset_key`` that is not in the current queue. A verdict
    filed against a key nobody is reviewing is invisible: it never reaches a
    deliverable, and it looks exactly like a verdict that was never made.
    """
    site = Path(site_dir)
    if verdict not in VALID_VERDICTS:
        raise ValueError(
            "verdict must be one of %s, got %r" % (", ".join(VALID_VERDICTS),
                                                   verdict))
    queue = load_substation_queue(site)
    keys = {i.get("asset_key") for i in (queue or {}).get("items", [])}
    if not keys:
        raise ValueError(
            "no substation review queue at %s. Run `tnv substation-screening "
            "<site>` once to capture one, or `tnv substation <site>` first if "
            "there are no detections yet." % (site / REVIEW_QUEUE_DIRNAME))
    if asset_key not in keys:
        raise ValueError(
            "%r is not in the current review queue, so a verdict on it would "
            "never reach a deliverable. Run with --list to see the keys."
            % asset_key)

    row: dict = {"verdict": verdict}
    if reviewer:
        row["reviewer"] = reviewer
    if note:
        row["note"] = note
    return save_substation_adjudications(
        site, {asset_key: row},
        site_short_id=str((queue or {}).get("site_short_id") or ""))


def load_substation_queue(site_dir: "str | Path") -> dict:
    """The captured queue as a plain dict, or ``{}`` when none exists."""
    doc = _read_json(Path(site_dir) / REVIEW_QUEUE_DIRNAME
                     / SUBSTATION_QUEUE_FILENAME)
    return doc if isinstance(doc, dict) else {}


def cli(argv: "Optional[Sequence[str]]" = None) -> int:
    """``python -m tnv substation-adjudicate <site_dir>``.

    The missing half of the substation review loop. Before this existed the
    queue had a reader and no writer: `tnv substation-screening` captured items
    and then reported "no eligible confirmed findings" forever, because nothing
    on the platform could record a verdict against them. The operator GUI's
    adjudication panel reads solar's `review_queue/queue.json` and constructs
    `ReviewItem`, which requires a `delta_t_c` these items do not have — so it
    would have skipped every substation item silently.

    ``--list`` prints the queue with its keys; ``--key ... --verdict ...``
    records one decision.
    """
    import argparse

    ap = argparse.ArgumentParser(
        prog="python -m tnv substation-adjudicate",
        description="List a substation review queue and record human verdicts.")
    ap.add_argument("site_dir")
    ap.add_argument("--list", action="store_true",
                    help="Print the queue, most-likely-to-matter first.")
    ap.add_argument("--key", help="asset_key of the finding being decided.")
    ap.add_argument("--verdict", choices=list(VALID_VERDICTS))
    ap.add_argument("--reviewer", default=None)
    ap.add_argument("--note", default=None)
    args = ap.parse_args(argv)

    site = Path(args.site_dir)
    queue = load_substation_queue(site)
    items = queue.get("items", []) if queue else []

    if args.list or not (args.key or args.verdict):
        if not queue:
            print("no substation review queue at %s. Run `tnv "
                  "substation-screening <site>` once to capture one."
                  % (site / REVIEW_QUEUE_DIRNAME), file=sys.stderr)
            return 1
        if not items:
            # 🔴 A CAPTURED-BUT-EMPTY QUEUE IS NOT AN ABSENT ONE. If every
            # detection was excluded, saying "no review queue" sends the
            # operator to re-run a capture that will exclude them again. The
            # counts are the only record of what happened to them.
            print("the review queue for %s is EMPTY: %d detection(s) were "
                  "captured and none reached it."
                  % (queue.get("site_short_id") or site.name,
                     int(queue.get("unkeyable_excluded", 0))
                     + int(queue.get("duplicate_key_excluded", 0))),
                  file=sys.stderr)
            for label, n in (
                    ("could not form a stable key",
                     queue.get("unkeyable_excluded", 0)),
                    ("shared an asset_key with another detection, so BOTH "
                     "were dropped", queue.get("duplicate_key_excluded", 0))):
                if n:
                    print("  %d detection(s) %s" % (n, label), file=sys.stderr)
            print("This says nothing about whether the equipment is healthy.",
                  file=sys.stderr)
            return 1
        decided = load_substation_adjudications(site)
        print("%d queued finding(s) for %s"
              % (len(items), queue.get("site_short_id") or site.name))
        # ⚠️ Surfaced because the queue's own counts are the only place these
        # appear; the screening CLI prints neither, so detections dropped for
        # want of a stable key would otherwise be invisible.
        for label, n in (("unkeyable, NOT queued", queue.get("unkeyable_excluded", 0)),
                         ("duplicate key, BOTH dropped",
                          queue.get("duplicate_key_excluded", 0))):
            if n:
                print("  ⚠️  %d detection(s) %s" % (n, label))
        for i, it in enumerate(items, start=1):
            key = it.get("asset_key", "")
            v = (decided.get(key) or {}).get("verdict")
            dt = it.get("delta_t_phase_c")
            if dt is None:
                dt = it.get("delta_t_ambient_c")
            frame = it.get("source_frame")
            print("  %2d. [%-9s] %-14s %s  %s\n      key:   %s\n      frame: %s"
                  % (i, v or "undecided",
                     it.get("component_class") or "unclassified",
                     ("%+.1f K" % dt) if isinstance(dt, (int, float))
                     and not isinstance(dt, bool) else "not measured",
                     it.get("severity_tier") or "no tier",
                     key,
                     frame or "NOT RECORDED - this finding cannot be reviewed "
                              "against an image"))
        return 0

    if not (args.key and args.verdict):
        print("both --key and --verdict are required to record a decision; "
              "use --list to see the keys.", file=sys.stderr)
        return 2
    try:
        out = record_verdict(site, args.key, args.verdict,
                             reviewer=args.reviewer, note=args.note)
    except ValueError as exc:
        print("tnv substation-adjudicate: %s" % exc, file=sys.stderr)
        return 2
    print(out)
    return 0


class _AttrView:
    """Adapt a detection dict to the attribute access ``asset_key`` expects."""

    def __init__(self, d: dict) -> None:
        self._d = d

    def __getattr__(self, name: str) -> Any:
        return self._d.get(name)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # A missing or unreadable file is "nothing captured yet". The caller
        # distinguishes that from "nothing found" by the counts on the queue,
        # never by this returning empty.
        return None


def _source_frame(det: dict) -> Optional[str]:
    """The thermal frame path from the detection's extraction provenance.

    ``raw_paths`` is ``[image_file, telemetry_path]`` — the FIRST entry only.
    Returning the telemetry CSV as though it were an image would be worse than
    returning nothing, because it looks like a working reference.
    """
    prov = det.get("extraction_provenance")
    if not isinstance(prov, dict):
        return None
    raw = prov.get("raw_paths")
    if isinstance(raw, str):
        return raw or None
    if isinstance(raw, (list, tuple)) and raw:
        first = raw[0]
        return str(first) if first else None
    return None


def _num(v: Any) -> Optional[float]:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return None


def _plain(v: Any) -> Optional[str]:
    if v is None:
        return None
    return str(getattr(v, "value", v))


__all__ = [
    "REVIEW_QUEUE_DIRNAME",
    "cli",
    "VALID_VERDICTS",
    "SUBSTATION_ADJUDICATIONS_FILENAME",
    "SUBSTATION_QUEUE_FILENAME",
    "SUBSTATION_QUEUE_SCHEMA_VERSION",
    "SubstationReviewItem",
    "SubstationReviewQueue",
    "build_queue",
    "capture_substation_review_queue",
    "load_substation_adjudications",
    "load_substation_queue",
    "queue_sort_key",
    "record_verdict",
    "save_substation_adjudications",
]
