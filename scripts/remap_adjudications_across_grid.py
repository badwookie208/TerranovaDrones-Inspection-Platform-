"""Carry the verdicts that CAN be carried across a grid re-key, and no others.

A grid change re-keys ``module_id``, and ``tnv.verdicts.grid_join_decision``
then refuses every verdict on the site. That is correct and blunt: block 087
carries 1,427 adjudications and refusing all of them to protect the ~5% whose
row actually moved is a bad trade if the other 95% can be established exactly.

``tnv.grid_remap`` establishes them, keyed on ``(frame_id, pixel centroid)`` --
grid-independent, so it survives the re-key. This script applies the result.

WHAT IT CARRIES, AND WHAT IT DELIBERATELY DOES NOT
--------------------------------------------------
Two independent conditions, and a verdict needs BOTH.

1. **Identity** -- the module must be in the remap. Unmapped, ambiguous and
   split-vote modules are refused.

2. **Content** -- only a WITHHOLDING verdict (a rejection) is carried.

   Owner decision, 2026-08-30. Block 087 was adjudicated at crop inset **0.12**
   and the code now runs **0.09**, so the crop GREW 7.9% and 7.3% of what an
   adjudicator now sees is content nobody judged -- all of it at the top and
   bottom edges, which is exactly where ground enters (non-panel fraction top
   0.2983 / bottom 0.3987, against ~0.13 left and right). Mean ground content
   rises 0.0787 -> 0.1004.

   ⇒ More ground can only REINFORCE "reject: ground artifact". It can FLIP a
   confirmation. So rejections carry and confirmations are re-adjudicated.

🔑 **Refusal is the default and requires no action.** This script only ADDS a
``crop_grid_version`` stamp to the records that qualify; everything it does not
touch is refused by ``grid_join_decision`` automatically. There is no code path
here that can accidentally admit a verdict, because admitting one takes a
positive write.

WHAT IT REFUSES TO DO
---------------------
* It changes no ``verdict``, ``verdict_class`` or ``rejection_reason``, and
  verifies that field-by-field before replacing the file. A backup is written.
* It stamps nothing when the old and new detection sets are the same file --
  there is no re-key to carry across and a "successful" run would be a lie.
* It is idempotent, and it never removes a stamp.

    python scripts/remap_adjudications_across_grid.py <site_dir> <old_detections.json>
    python scripts/remap_adjudications_across_grid.py <site_dir> <old_detections.json> --apply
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

from ml.inference.solar.thermal.module_crops import (  # noqa: E402
    CROP_GRID_VERSION,
)
from tnv.grid_remap import DEFAULT_TOLERANCE_PX, build_module_id_remap  # noqa: E402
from tnv.verdicts import WITHHOLDING_VERDICTS  # noqa: E402

#: Fields this script must never alter. Verified after the write.
_IMMUTABLE = ("verdict", "verdict_class", "rejection_reason", "decided_at_utc")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("old_detections", type=Path,
                    help="the PRE-regrid solar_detections.json (a snapshot)")
    ap.add_argument("--tolerance-px", type=float, default=DEFAULT_TOLERANCE_PX)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    adj_path = args.site_dir / "review_queue" / "adjudications.json"
    new_path = args.site_dir / "analysis" / "solar_detections.json"
    try:
        adj_doc = json.loads(adj_path.read_text(encoding="utf-8"))
        old_dets = json.loads(args.old_detections.read_text(encoding="utf-8"))
        new_dets = json.loads(new_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot read {args.site_dir}: {exc}", file=sys.stderr)
        return 2

    if args.old_detections.resolve() == new_path.resolve():
        print("refusing: the old and new detection sets are the SAME FILE, so "
              "there is no re-key to carry across. A run that reported success "
              "here would be reporting on a comparison that never happened.",
              file=sys.stderr)
        return 2

    remap = build_module_id_remap(old_dets, new_dets,
                                  tolerance_px=args.tolerance_px)

    adjs = adj_doc.get("adjudications", {})
    before = copy.deepcopy(adjs)
    stats = {"total": len(adjs), "carried": 0, "already": 0,
             "unmapped": 0, "not_a_rejection": 0, "no_module_id": 0}

    for rec in adjs.values():
        if not isinstance(rec, dict):
            continue
        if rec.get("crop_grid_version") == CROP_GRID_VERSION:
            stats["already"] += 1
            continue
        old_mid = rec.get("module_id")
        if not old_mid:
            stats["no_module_id"] += 1
            continue
        new_mid = remap.by_module.get(str(old_mid))
        if new_mid is None:
            stats["unmapped"] += 1
            continue
        if rec.get("verdict") not in WITHHOLDING_VERDICTS:
            # A confirmation was made on a crop carrying 21.6% less ground than
            # the one that now ships. See the module docstring.
            stats["not_a_rejection"] += 1
            continue
        stats["carried"] += 1
        if args.apply:
            rec["module_id_remapped_from"] = str(old_mid)
            rec["module_id"] = new_mid
            rec["crop_grid_version"] = CROP_GRID_VERSION

    report = {"site": args.site_dir.name, "grid": CROP_GRID_VERSION,
              "remap": remap.as_dict(), **stats, "applied": bool(args.apply)}
    print(json.dumps(report, indent=2))

    if not args.apply:
        print("\n(report only - pass --apply to write)")
        return 0

    shutil.copy2(adj_path, adj_path.with_suffix(".json.pre-remap.bak"))
    adj_path.write_text(json.dumps(adj_doc, indent=2), encoding="utf-8")

    written = json.loads(adj_path.read_text(encoding="utf-8"))
    after = written.get("adjudications", {})
    if set(after) != set(before):
        print("ABORT: the set of adjudications changed", file=sys.stderr)
        return 3
    for did, rec in after.items():
        for k in _IMMUTABLE:
            if rec.get(k) != before[did].get(k):
                print(f"ABORT: {k} changed on {did}", file=sys.stderr)
                return 3
    print(f"\nwrote {adj_path} (backup alongside)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
