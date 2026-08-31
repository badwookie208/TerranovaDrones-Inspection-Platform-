"""Separate EVALUATION-SAMPLE labels from INSPECTOR VERDICTS.

They are not the same thing and they were living in the same file.

WHAT WENT WRONG
---------------
`review_queue/queue.ground-150.map.json` describes itself precisely:

    "detection_id -> crop identity for the ground-gate sample;
     these ids are uuid5, not real records"

It was a two-stage uniform sample of module CROPS, built 2026-08-27 to evaluate
the RGB ground gate. It asked an inspector *"is this crop ground?"* -- a
question about the GATE. Its answers were written into
`review_queue/adjudications.json`, which everything downstream reads as
*"is this detection a real defect?"* -- a question about the ARRAY.

Measured on block 087 (2026-08-31):

    150   evaluation-sample ids present in adjudications.json
      0   of them resolve by detection_id (the ids are synthetic)
     17   COLLIDE with a real detection via module_id
              14 rejections  -> withhold a finding the inspector never saw
               3 confirmations -> eligible for the CUSTOMER screening document

The screening report also prints "from 1427 findings examined". At least 133 of
those were not findings.

`grep -rn "ground-150"` across the repo's `*.py` and `*.md` returned NOTHING.
No consumer knew this queue was different in kind, because nothing said so.

WHAT THIS DOES
--------------
Moves the evaluation-sample records out of `adjudications.json` into
`adjudications.evaluation-samples.json`, preserving them in full with the
provenance the original file could not carry.

⭐ It moves them rather than tagging them because a TAG only helps a consumer
that remembers to check it, and the failure here was precisely that no consumer
knew to check. A record that is not in the file cannot be misread.

WHAT IT REFUSES TO DO
---------------------
* It changes no `verdict`, `verdict_class` or `rejection_reason` on either side,
  and verifies that against a PRE-IMAGE taken before any mutation.
* It refuses if any id it is about to move resolves to a real detection by
  `detection_id` -- that would mean the map is wrong about them being synthetic.
* It is idempotent, and a second run moves nothing.
* A backup is written before the file is replaced.

    python scripts/quarantine_evaluation_labels.py <site_dir>
    python scripts/quarantine_evaluation_labels.py <site_dir> --apply
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

#: A map file declares its ids synthetic with this phrase in `purpose`. Matched
#: on the FILE'S OWN words rather than on a filename pattern: a future
#: evaluation queue will have a different name, and hard-coding "ground-150"
#: would quietly stop working the next time.
_SYNTHETIC_MARKER = "not real records"

QUARANTINE_FILENAME = "adjudications.evaluation-samples.json"


def evaluation_sample_ids(site_dir: Path) -> "tuple[set, list]":
    """Ids from every ``queue.*.map.json`` that declares them synthetic.

    Returns ``(ids, sources)``. An empty set means no map file said so -- never
    "there are none to worry about", which is a different claim this function is
    not entitled to make.
    """
    ids, sources = set(), []
    for p in sorted((site_dir / "review_queue").glob("queue.*.map.json")):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        if _SYNTHETIC_MARKER not in str(doc.get("purpose", "")).lower():
            continue
        m = doc.get("map")
        if isinstance(m, dict):
            ids |= {str(k) for k in m}
            sources.append((p.name, len(m)))
    return ids, sources


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    rq = args.site_dir / "review_queue"
    adj_path = rq / "adjudications.json"
    det_path = args.site_dir / "analysis" / "solar_detections.json"
    try:
        doc = json.loads(adj_path.read_text(encoding="utf-8"))
        real_ids = {r["detection_id"] for r in
                    json.loads(det_path.read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot read {args.site_dir}: {exc}", file=sys.stderr)
        return 2

    adjs = doc.get("adjudications", {})
    before = copy.deepcopy(adjs)

    synthetic, sources = evaluation_sample_ids(args.site_dir)
    if not synthetic:
        print("no queue.*.map.json declares its ids synthetic; nothing to "
              "quarantine. NOTE: this is 'no map said so', NOT 'there are no "
              "evaluation labels in this corpus'.", file=sys.stderr)
        return 1

    move = sorted(i for i in adjs if i in synthetic)

    # A synthetic id that resolves to a REAL detection means the map's claim is
    # false and this script's whole premise with it. Refuse rather than move.
    conflict = [i for i in move if i in real_ids]
    if conflict:
        print(f"refusing: {len(conflict)} id(s) marked synthetic DO resolve to "
              f"a real detection, e.g. {conflict[0]}. The map file's claim that "
              f"these are 'not real records' is wrong, and moving them would "
              f"remove genuine verdicts.", file=sys.stderr)
        return 2

    report = {"site": args.site_dir.name, "sources": sources,
              "synthetic_ids_declared": len(synthetic),
              "present_in_adjudications": len(move),
              "remaining_after": len(adjs) - len(move),
              "applied": bool(args.apply)}
    print(json.dumps(report, indent=2))

    if not move:
        print("\nnothing to move (already quarantined?)")
        return 0
    if not args.apply:
        print("\n(report only - pass --apply to write)")
        return 0

    moved = {i: adjs[i] for i in move}
    out = {
        "schema_version": doc.get("schema_version", 1),
        "site_short_id": doc.get("site_short_id"),
        "what_these_are": (
            "EVALUATION-SAMPLE labels, NOT inspector verdicts on findings. "
            "They answer 'is this crop ground?' (a question about the RGB "
            "ground gate), not 'is this detection a real defect?'. The ids are "
            "uuid5 and do not correspond to real detections. Quarantined out of "
            "adjudications.json on 2026-08-31 because 17 of them collided with "
            "real detections by module_id and 3 were eligible for a customer "
            "document."),
        "sources": [s[0] for s in sources],
        "adjudications": moved,
    }
    (rq / QUARANTINE_FILENAME).write_text(json.dumps(out, indent=2),
                                          encoding="utf-8")

    for i in move:
        del adjs[i]
    shutil.copy2(adj_path, adj_path.with_suffix(".json.pre-quarantine.bak"))
    adj_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    # Verify against the PRE-IMAGE, not against the dict we just mutated.
    after = json.loads(adj_path.read_text(encoding="utf-8"))["adjudications"]
    if set(after) != set(before) - set(move):
        print("ABORT: the remaining id set is not what was intended",
              file=sys.stderr)
        return 3
    for did, rec in after.items():
        for k in ("verdict", "verdict_class", "rejection_reason", "module_id"):
            if rec.get(k) != before[did].get(k):
                print(f"ABORT: {k} changed on {did}", file=sys.stderr)
                return 3
    kept = json.loads((rq / QUARANTINE_FILENAME).read_text(
        encoding="utf-8"))["adjudications"]
    for did in move:
        if kept.get(did) != before[did]:
            print(f"ABORT: {did} was not preserved intact", file=sys.stderr)
            return 3

    print(f"\nmoved {len(move)} record(s) to {rq / QUARANTINE_FILENAME}")
    print(f"{adj_path} now holds {len(after)} inspector verdict(s) "
          f"(backup alongside)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
