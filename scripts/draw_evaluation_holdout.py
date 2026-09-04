"""Draw a uniform random evaluation holdout from a site's reportable population.

    python scripts/draw_evaluation_holdout.py <site_dir> <out.json> [--n 600]
                                              [--seed 20260904] [--dry-run]

🔴 WHY A DRAW AND NOT A REPAIR. The 2026-09-04 claim
``holdout_is_random`` refuted ``holdout_uniform400.json``: 90.0% of confirmed
verdicts still joined a live detection against 72.4% of rejected — dropout
correlated with the label, so it was no longer a random sample of anything.

The instinct is to re-key the survivors and top the sample back up. **That is
wrong, and the measurement says why.** Of the 87 members that stopped carrying,
**85 sit on frames still in the corpus, stamped with the CURRENT grid** — the
detector simply no longer fires at that module position. 75 of the 87 were
``rejected``. The new RGB gates ate the negative class. Nothing churned; the
POPULATION CHANGED, and on block 087 it tripled: 1,551 reportable detections
when the old sample was drawn, 4,497 now. A sample of a population that no
longer exists cannot be patched into a sample of the one that does.

## What this draws, and what it does not

A **simple uniform random sample of the reportable population**, matching the
method validated in ``docs/scoping/unbiased-rejector-validation-2026-08-19.md``
— which exists because every earlier figure was measured on a corpus that
selected itself (top-500 by |ΔT|, then top-400 by the model's own score) and
two published numbers were biased as a result.

⛔ **It deliberately does NOT sample the already-adjudicated set.** Doing that
would rebuild exactly the bias that memo corrected: the labelled corpus is
45.5% real against a population the same memo measured at 29.6%. Members that
happen to carry a verdict already are free labels, not a shortcut — their
membership was decided by the draw, not by the label existing.

⛔ **It is NOT stratified and carries no weights.** Oversampling the strata
where real defects live would buy precision per label, but every consumer would
then have to apply weights — and ``derive_suppression_threshold`` takes an
unweighted quantile. A weighting scheme that consumers silently ignore is this
platform's own failure pattern with extra arithmetic.

## ⭐ Any PREFIX of the output is itself a valid holdout

The ids are written **in draw order**, which is random. A prefix of a simple
random sample is a simple random sample, so the owner can adjudicate from the
top and stop anywhere: whatever is labelled at that moment is a valid uniform
sample of the population, and everything unlabelled is simply absent from the
dataset and withholds nothing. The 2026-08-19 sample was built this way already
(seeds 20260818 n=150 then 20260819 n=250, pooled).

⇒ Draw generously; the size is decided by how far adjudication gets, not up
front. ``MIN_HELDOUT_REAL_FOR_THRESHOLD`` (30 real defects) is the floor that
matters — below it ``derive_suppression_threshold`` refuses rather than cutting
on noise.

## ⭐ It records `module_id`, and that is the part that survives

``detection_id`` is uuid4 and survives **0 of 102** re-runs. The old holdout was
a bare list of them, so a re-detect orphaned it with no way to tell WHICH kind
of loss had happened. Writing the module_id beside each one separates the two
failures that look identical in a bare list:

    the id churned but the position still fires   -> re-key, the member survives
    the detector no longer fires at that position -> the member is GONE, and the
                                                     population changed

Only the second invalidates the sample. Without the module_id both read as
"missing", which is how a repairable churn and a real population shift became
the same silent number.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

#: The deliverable's own definition of "an anomaly found", mirrored from
#: :func:`tnv.count_stability.reportable_anomalies` so the sample describes the
#: population the customer-facing count is drawn from rather than everything the
#: detector emitted. On block 087 the monitor tier is 4,634 of 9,131 — sampling
#: over the full population would put half the labels on a class the deliverable
#: never prints.
MONITOR_CLASS_SLUG = "warm_cell_monitor"


def reportable(rows: list) -> list:
    return [r for r in rows
            if r.get("severity") != "Reject"
            and r.get("class_slug") != MONITOR_CLASS_SLUG]


def _usable_verdict(rec) -> bool:
    return bool(rec) and rec.get("verdict") in ("confirmed", "rejected")


def _verdict_index(adjudications: dict) -> tuple:
    """``(by_detection_id, by_module_id)`` — the same two joins the trainer uses.

    ⚠️ Ambiguous module_ids are DROPPED, not guessed. A module carrying more
    than one verdict cannot be attributed, and picking one would put a human's
    judgement on glass they did not look at.
    """
    by_mod: dict = collections.defaultdict(list)
    for rec in adjudications.values():
        if rec.get("module_id"):
            by_mod[rec["module_id"]].append(rec)
    return adjudications, {m: v[0] for m, v in by_mod.items() if len(v) == 1}


def existing_verdict(row: dict, by_id: dict, by_mod: dict):
    rec = by_id.get(row["id"])
    if rec is None:
        rec = by_mod.get(row.get("module_id"))
    return rec if _usable_verdict(rec) else None


def draw(site_dir: Path, n: int, seed: int) -> dict:
    rows = json.loads((site_dir / "analysis" / "anomalies.json")
                      .read_text(encoding="utf-8"))
    dets = json.loads((site_dir / "analysis" / "solar_detections.json")
                      .read_text(encoding="utf-8"))
    det_by_id = {d["detection_id"]: d for d in dets}
    adj_path = site_dir / "review_queue" / "adjudications.json"
    adj = (json.loads(adj_path.read_text(encoding="utf-8"))["adjudications"]
           if adj_path.is_file() else {})
    by_id, by_mod = _verdict_index(adj)

    pop = reportable(rows)
    if not pop:
        raise SystemExit("the reportable population is empty; nothing to sample")
    if n > len(pop):
        raise SystemExit(f"cannot draw {n} from a population of {len(pop)}")

    # 🔴 `random.Random(seed).sample` and NOT a shuffle-then-slice: sample()
    # is order-stable for a given (population order, seed), and the population
    # order here is `anomalies.json`'s, which is the detect run's own order. The
    # draw is therefore reproducible from the seed plus the corpus fingerprint
    # below, and a reader can re-run it to check the sample was not curated.
    members = random.Random(seed).sample(pop, n)

    detect_summary = {}
    p = site_dir / "analysis" / "detect_summary.json"
    if p.is_file():
        detect_summary = json.loads(p.read_text(encoding="utf-8"))

    out_members = []
    for r in members:
        d = det_by_id.get(r["id"], {})
        rec = existing_verdict(r, by_id, by_mod)
        out_members.append({
            "detection_id": r["id"],
            # The re-run-survivable key. See the module docstring.
            "module_id": r.get("module_id"),
            "crop_grid_version": r.get("crop_grid_version"),
            "source_frame_name": d.get("source_frame_name"),
            "class_slug": r.get("class_slug"),
            # Recorded at DRAW time so a later reader can tell a label that
            # existed before the draw from one produced to answer it. They are
            # equally valid; they are not equally informative about adjudicator
            # drift.
            "verdict_at_draw": (rec or {}).get("verdict"),
        })

    already = sum(1 for m in out_members if m["verdict_at_draw"])
    return {
        "_what": "uniform random evaluation holdout; ANY PREFIX is also a valid "
                 "uniform sample -- adjudicate from the top and stop anywhere",
        "_how": "scripts/draw_evaluation_holdout.py",
        "drawn_utc": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "site_dir": str(site_dir),
        "population": {
            "definition": "anomalies.json, severity != Reject and class_slug != "
                          f"{MONITOR_CLASS_SLUG} (mirrors "
                          "tnv.count_stability.reportable_anomalies)",
            "n": len(pop),
            "n_all_detections": len(rows),
            # 🔴 THE FINGERPRINT THAT MAKES DRIFT DETECTABLE. The old
            # holdout was a bare list of uuids, so when the population changed
            # underneath it there was nothing to compare against and the loss
            # was found only by a trainer reporting n=0.
            "detect_completed_at_utc": detect_summary.get("completed_at_utc"),
            "model_version": (dets[0].get("model_version") if dets else None),
            "crop_grid_version": (dets[0].get("crop_grid_version") if dets else None),
        },
        "n": n,
        "n_already_adjudicated_at_draw": already,
        "n_to_adjudicate": n - already,
        # Flat id list FIRST-CLASS, because `tnv.claims` and the trainer both
        # read `raw.get("ids", raw)`. The richer `members` sits beside it rather
        # than replacing it, so this file works with the existing consumers
        # unchanged -- a format change that needed a code change everywhere
        # would be a reason not to adopt it.
        "ids": [m["detection_id"] for m in out_members],
        "members": out_members,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--n", type=int, default=600)
    ap.add_argument("--seed", type=int, default=20260904)
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be drawn; write nothing")
    a = ap.parse_args(argv)

    doc = draw(a.site_dir.resolve(), a.n, a.seed)
    pop = doc["population"]
    print(f"population      {pop['n']} reportable of {pop['n_all_detections']} detections")
    print(f"                {pop['definition']}")
    print(f"drawn           {doc['n']}  (seed {doc['seed']})")
    print(f"  already adjudicated  {doc['n_already_adjudicated_at_draw']}")
    print(f"  TO ADJUDICATE        {doc['n_to_adjudicate']}")
    by_class = collections.Counter(m["class_slug"] for m in doc["members"])
    print("  by class: " + ", ".join(f"{k} {v}" for k, v in by_class.most_common()))
    frames = collections.Counter(m["source_frame_name"] for m in doc["members"])
    # ⚠️ Stated, not controlled. The sample is drawn per DETECTION because a
    # population-precision estimate needs a simple random sample; that means
    # train and holdout share frames, and a model can learn frame-level cues
    # (panel median, sun angle) that inflate held-out AUC. The threshold this
    # feeds is a quantile of REAL-defect scores and is far less sensitive to it,
    # but the AUC should be quoted with this said out loud.
    print(f"  frames touched: {len(frames)}  (max {max(frames.values())} members "
          "in one frame; train and holdout SHARE frames -- see the source)")

    if a.dry_run:
        print("\n--dry-run: nothing written")
        return 0
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.out.exists():
        # ⛔ Never silently. Overwriting a holdout invalidates every number
        # measured on it, and the previous file is the only record of what those
        # numbers meant.
        backup = a.out.with_suffix(a.out.suffix + ".superseded")
        backup.write_bytes(a.out.read_bytes())
        print(f"\nprevious holdout preserved at {backup}")
    a.out.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
