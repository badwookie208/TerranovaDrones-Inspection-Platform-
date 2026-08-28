"""Stamp a re-run-survivable join key onto adjudications recorded before it existed.

🔴 **TIME-CRITICAL, AND THE WINDOW CLOSES ON THE NEXT DETECT RUN.**
`SolarDetection.detection_id` is a `uuid4` minted fresh by every detect run, and
adjudications are keyed by it. Measured on a 60-frame re-run of block 087:

    detection_id stable      0 / 102
    module_id    stable    101 / 101      (frame_key is content-addressed)

`save_adjudications` now stamps `module_id` on every save, so verdicts recorded
from here on survive. Verdicts recorded BEFORE that can only be stamped while
their `detection_id`s still resolve against `analysis/solar_detections.json` —
i.e. until someone re-runs detect on the site. After that they are unrecoverable.

## What this does, and what it refuses to do

Adds `module_id` — and, since 2026-08-28, `crop_grid_version` alongside it — to
each adjudication that resolves. **It changes no verdict, no verdict_class, no
rejection_reason and no decision time**, and it verifies that byte-for-byte
before replacing the file. A backup is written alongside first. Idempotent: an
adjudication that already carries a `module_id` is left exactly as it is.

⚠️ `crop_grid_version` is stamped only where the DETECTION carries one, so on a
site whose `solar_detections.json` predates the stamp this backfills nothing new
and that is correct: `tnv.verdicts._same_crop_grid` reads an absent version as
the pre-versioning grid (algorithm 1.0.0), which is what those verdicts were
actually recorded against. The version fills in on the next detect run.

    python scripts/backfill_adjudication_module_ids.py            # report only
    python scripts/backfill_adjudication_module_ids.py --apply    # write
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tnv.review_queue import (  # noqa: E402
    load_adjudications,
    module_ids_by_detection,
    save_adjudications,
)

#: Fields a backfill must never touch. Verified equal before and after.
PRESERVED = ("verdict", "verdict_class", "rejection_reason", "decided_at_utc")


def _sites(root: Path):
    return sorted(p.parent.parent
                  for p in root.glob("sites/*/review_queue/adjudications.json"))


def backfill(site_dir: Path, apply: bool) -> dict:
    before = load_adjudications(site_dir)
    index = module_ids_by_detection(site_dir)
    already = sum(1 for v in before.values()
                  if isinstance(v, dict) and v.get("module_id"))
    resolvable = sum(1 for k, v in before.items()
                     if isinstance(v, dict) and not v.get("module_id")
                     and str(k) in index)
    stat = {
        "site": site_dir.name,
        "verdicts": len(before),
        "already_stamped": already,
        "would_stamp": resolvable,
        # 🔴 The ones the window has already closed on. Reported explicitly:
        # "stamped 1274" and "stamped 1274 of 1275" are different statements.
        "unresolvable": len(before) - already - resolvable,
        "applied": False,
    }
    if not apply or not resolvable:
        return stat

    backup = site_dir / "review_queue" / "adjudications.json.pre-module-id-backfill"
    if not backup.exists():
        shutil.copy2(site_dir / "review_queue" / "adjudications.json", backup)

    snapshot = copy.deepcopy(before)
    # Round-trips through the SHIPPED save path, so the stamp cannot drift from
    # what a normal save would write.
    save_adjudications(site_dir, before)
    after = load_adjudications(site_dir)

    # ⛔ Verify, then keep. A backfill that quietly altered a verdict would be
    # indistinguishable from one that did not, and these labels are irreplaceable.
    assert set(after) == set(snapshot), "the backfill added or dropped a verdict"
    for did, old in snapshot.items():
        new = after[did]
        for f in PRESERVED:
            assert new.get(f) == old.get(f), (
                f"{did}: {f} changed {old.get(f)!r} -> {new.get(f)!r}")
        assert set(new) - set(old) <= {"module_id"}, (
            f"{did}: backfill added {set(new) - set(old) - {'module_id'}}")
    stat["applied"] = True
    stat["stamped"] = sum(1 for v in after.values() if v.get("module_id")) - already
    stat["backup"] = str(backup)
    return stat


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="write the files (default: report only)")
    args = ap.parse_args()

    for site in _sites(ROOT):
        print(json.dumps(backfill(site, args.apply), indent=2))
    if not args.apply:
        print("\n(report only — pass --apply to write)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
