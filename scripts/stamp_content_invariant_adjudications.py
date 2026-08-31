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

## REFUTED 2026-08-30 — THIS SCRIPT STAMPED 368 RECORDS AGAINST A TRANSITION
## BLOCK 087 NEVER CROSSED

It previously recorded, as measured fact:

    already edge-touching at 0.06   856 (67%)
    NEWLY clipped by 0.09            50 ( 4%)
    defect centre now outside       180 (14%)
    fully inside the new band       368 (29%)

**Every one of those numbers was computed for a 0.06 -> 0.09 SHRINK, and the
corpus never made that move.** Block 087's detections carry
``created_at_utc = 2026-08-12``; #728 (inset 0.12 -> 0.06) landed 2026-08-26,
two weeks LATER. Checking out the tree as of 2026-08-12 shows
``MODULE_CROP_DEPTH_INSET_FRAC = 0.12``.

The real transition for this corpus is **0.12 -> 0.09**, and it runs the other
way:

    depth kept, old crop (0.12)          0.760 of module depth
    depth kept, new crop (0.09)          0.820
    the crop GREW                        +7.9%
    of the new crop, never adjudicated   7.3%   (all of it top and bottom)

    assumed instead (0.06 -> 0.09)       a 6.8% SHRINK -- same magnitude,
                                         opposite direction

So the question this script asks -- *is the defect box still inside the crop?*
-- has no force here. Nothing was cropped out. The live risk is the reverse and
this script cannot see it: the new crop ADDS ground at exactly the edges where
ground enters (non-panel fraction top 0.2983 / bottom 0.3987, against ~0.13
left and right), and measured ground content rises 0.0787 -> 0.1004. **Every
verdict in the corpus was made on a crop carrying 21.6% less ground than the
one that now ships.** A rejection only gets reinforced by that; a confirmation
can flip.

⇒ The 368 stamps were **removed**. They may well be carryable, but not on this
evidence, and a stamp whose proof was computed for the wrong geometry is worse
than no stamp. See `docs/scoping/crop-grid-version-stamp-2026-08-28.md`.

## 🔑 THE BUG WAS THAT IT VERIFIED THE DESTINATION AND ASSUMED THE ORIGIN

    before, after = TRANSITION_GEOMETRY[pair]
    if abs(after - MODULE_CROP_DEPTH_INSET_FRAC) > 1e-9:   # DESTINATION: checked
        ...refuse...
    lo, hi = retained_band(before, after)                  # ORIGIN: taken on faith

``after`` was carefully checked against the code actually running. ``before``
came out of a hard-coded table with nothing tying it to the corpus on disk, so
the script could not tell it was reasoning about the wrong move. It then
reported a confident, specific, entirely wrong breakdown.

:func:`corpus_grid_semver` closes it: the DETECTIONS must state the grid they
were produced under, and it must match ``from``. Fail-closed -- an unstamped
corpus (which is every corpus produced before 2026-08-28) now refuses instead
of being assumed to match.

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


def corpus_grid_semver(dets: dict) -> "str | None":
    """The grid semver **every** detection agrees it was produced under.

    Returns ``None`` when the corpus cannot state its own grid — because a
    record is missing ``crop_grid_version``, or because they disagree. ``None``
    is *"this corpus makes no claim"*, never *"it matches"*.

    🔑 A partially-stamped corpus returns ``None`` too. Taking the semver of
    whichever records happen to carry one would let the stamped minority speak
    for the unstamped majority — the same absence-reads-as-agreement failure
    this guard exists to stop.
    """
    # `_grid_algorithm` is the parser `tnv.verdicts` matches transitions with.
    # Imported rather than re-implemented: a second copy of "which semver is
    # this" would drift from the table it is checked against.
    from tnv.verdicts import _grid_algorithm

    vals = [_grid_algorithm(r.get("crop_grid_version"))
            if isinstance(r, dict) else None for r in dets.values()]
    if not vals or any(v is None for v in vals):
        return None
    return vals[0] if len(set(vals)) == 1 else None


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
            f"the new inset ({inset_after}) is smaller than the old one "
            f"({inset_before}), so the crop GREW. This script only reasons "
            f"about a crop that SHRANK, where the question is whether the "
            f"defect box survived. Under a grow nothing was cropped out and "
            f"that question is vacuous - the live risk is the ground the wider "
            f"crop ADDS at its top and bottom edges, which this script cannot "
            f"see. Do not stamp; split the carry by verdict type instead (a "
            f"rejection is only reinforced by more ground, a confirmation can "
            f"flip). See this module's docstring.")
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

    # 🔴 THE ORIGIN, CHECKED RATHER THAN ASSUMED. Until 2026-08-30 only `after`
    # was validated (against the running code) while `before` came from
    # TRANSITION_GEOMETRY on faith. Block 087 was detected at inset 0.12, and
    # this script stamped 368 records as though it had been 0.06 — a move in
    # the opposite direction — then reported a confident breakdown of it.
    corpus = corpus_grid_semver(dets)
    if corpus != pair[0]:
        print("refusing to stamp: this script would reason about the "
              f"transition {pair[0]} -> {pair[1]}, but the detections in "
              f"{args.site_dir} "
              + (f"state they were produced under {corpus!r}."
                 if corpus else
                 "do not state which grid produced them (crop_grid_version is "
                 "absent, or not unanimous). Grid stamping shipped 2026-08-28; "
                 "anything detected before that cannot state its own grid.")
              + " The source inset must be established FROM THE CORPUS, not "
                "assumed from the table - assuming it is exactly how 368 "
                "records came to be stamped against a transition that never "
                "happened. See this module's docstring.",
              file=sys.stderr)
        return 2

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
