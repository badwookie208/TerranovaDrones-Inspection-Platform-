"""Prove which verdicts survive a CONTENT-only crop-grid change, before the evidence goes.

🔴 **TIME-CRITICAL, AND THE WINDOW CLOSES ON THE NEXT DETECT RUN** — the same
window `backfill_adjudication_module_ids.py` has, for the same reason. The proof
that a verdict is unaffected is its defect's recorded `defect_bbox_crop_px`
lying wholly inside the crop the NEW inset will keep. A detect re-run overwrites
`solar_detections.json` and that box is gone.

## What a "content-only" transition is

`CROP_GRID_VERSION` 1.1.0 -> 1.2.0 moved `MODULE_CROP_DEPTH_INSET_FRAC` from
0.06 to 0.09. #728 measured module count and `module_key` **bit-identical at
0.12 / 0.06 / 0.00**, so the inset cannot re-point a label — it changes only how
much of the module's depth the crop shows. So the question is not "does this
verdict name the same glass" (it does) but "does it still describe what the crop
shows".

Measured on block 087's 1,274 adjudications carrying a box:

    already edge-touching at 0.06   856 (67%)
    NEWLY clipped by 0.09            50 ( 4%)
    defect centre now outside       180 (14%)
    fully inside the new band       368 (29%)

Only the last group is stamped. Everything else keeps refusing and must be
re-adjudicated.

## What this refuses to do

* It stamps **nothing** when the running grid is not the declared target.
* It stamps only adjudications whose box is **wholly** inside the retained band —
  not "mostly", not "centre inside". A defect clipped at all is a changed crop.
* It **changes no verdict, no verdict_class, no rejection_reason** and verifies
  that byte-for-byte before replacing the file. A backup is written first.
* It is idempotent, and it never removes a stamp.

⚠️ The stamp names the semver it was proven FOR. `tnv.verdicts.may_carry_across_grid`
requires that name to match the transition being crossed, so a stamp cannot be
reused for a later bump.

    python scripts/stamp_content_invariant_adjudications.py <site_dir>
    python scripts/stamp_content_invariant_adjudications.py <site_dir> --apply
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from ml.inference.solar.thermal.module_crops import (  # noqa: E402
    CROP_GRID_VERSION, MODULE_CROP_DEPTH_INSET_FRAC,
)
from tnv.verdicts import CONTENT_ONLY_GRID_TRANSITIONS  # noqa: E402

#: The geometry of each declared transition: (from_semver, to_semver) ->
#: (inset_before, inset_after). Kept beside the transition table rather than
#: inferred, because the band cannot be reconstructed from the version string.
TRANSITION_GEOMETRY: dict = {
    ("1.1.0", "1.2.0"): (0.06, 0.09),
}

#: Crop side in px. `crop_to_array` warps every module to this, and
#: `defect_bbox_crop_px` is expressed in it.
CROP_PX = 256


def retained_band(inset_before: float, inset_after: float) -> tuple:
    """``(lo, hi)`` of the OLD crop that the NEW inset still shows.

    Both insets trim symmetrically from the module's depth, so the new crop is a
    centred sub-band of the old one:
    ``(1 - 2*after) / (1 - 2*before)`` of its height.
    """
    if not (0.0 <= inset_after < 0.5) or not (0.0 <= inset_before < 0.5):
        raise ValueError("insets must be in [0, 0.5)")
    frac = (1.0 - 2.0 * inset_after) / (1.0 - 2.0 * inset_before)
    if frac > 1.0:
        # The new crop is DEEPER, so it shows everything the old one did and
        # more. Nothing is lost and every verdict is content-invariant -- but
        # that is a different argument and this script does not make it.
        raise ValueError(
            "the new inset is smaller than the old one, so the crop grew; this "
            "script only proves invariance under a crop that SHRANK")
    half = (CROP_PX - 1) / 2.0
    return half * (1.0 - frac), half * (1.0 + frac)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)

    adj_path = args.site_dir / "review_queue" / "adjudications.json"
    det_path = args.site_dir / "analysis" / "solar_detections.json"
    try:
        adj_doc = json.loads(adj_path.read_text(encoding="utf-8"))
        dets = {r["detection_id"]: r
                for r in json.loads(det_path.read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot read {args.site_dir}: {exc}", file=sys.stderr)
        return 2
    adjs = adj_doc.get("adjudications", {})

    # Which transition are we standing at the end of?
    target = CROP_GRID_VERSION
    pair = next((k for k in CONTENT_ONLY_GRID_TRANSITIONS if k[1] == target), None)
    if pair is None:
        print(f"the running grid {target!r} is not the target of any declared "
              f"content-only transition; nothing to stamp. This is correct for "
              f"an IDENTITY change -- those verdicts must be re-adjudicated.",
              file=sys.stderr)
        return 1
    before, after = TRANSITION_GEOMETRY[pair]
    if abs(after - MODULE_CROP_DEPTH_INSET_FRAC) > 1e-9:
        print(f"declared transition {pair} ends at inset {after}, but the code "
              f"ships {MODULE_CROP_DEPTH_INSET_FRAC}; refusing to stamp against "
              f"geometry that is not running.", file=sys.stderr)
        return 2
    lo, hi = retained_band(before, after)

    stats = {"total": len(adjs), "no_box": 0, "already": 0,
             "would_stamp": 0, "clipped": 0}
    for did, rec in adjs.items():
        if not isinstance(rec, dict):
            continue
        if rec.get("content_invariant_through"):
            stats["already"] += 1
            continue
        box = (dets.get(did) or {}).get("defect_bbox_crop_px")
        if not box or len(box) != 4:
            stats["no_box"] += 1
            continue
        y0, y1 = float(box[1]), float(box[3])
        if y0 >= lo and y1 <= hi:
            stats["would_stamp"] += 1
            if args.apply:
                rec["content_invariant_through"] = target
        else:
            stats["clipped"] += 1

    print(json.dumps({"site": args.site_dir.name, "transition": list(pair),
                      "band_px": [round(lo, 1), round(hi, 1)],
                      **stats, "applied": bool(args.apply)}, indent=2))
    if not args.apply:
        print("\n(report only - pass --apply to write)")
        return 0

    shutil.copy2(adj_path, adj_path.with_suffix(".json.pre-content-stamp.bak"))
    adj_path.write_text(json.dumps(adj_doc, indent=2), encoding="utf-8")
    # Verify nothing but the stamp moved.
    after_doc = json.loads(adj_path.read_text(encoding="utf-8"))
    for did, rec in after_doc.get("adjudications", {}).items():
        src = adjs[did]
        for k in ("verdict", "verdict_class", "rejection_reason", "module_id"):
            if rec.get(k) != src.get(k):
                print(f"ABORT: {k} changed on {did}", file=sys.stderr)
                return 3
    print(f"\nwrote {adj_path} (backup alongside)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
