"""Contact sheets for a holdout prefix, so the obvious calls go in bulk.

    python scripts/holdout_contact_sheet.py <site_dir> <holdout.json> <out_dir>
                                            [--limit 200] [--per-sheet 40]

⭐ WHAT THIS IS FOR. Adjudicating 171 items one dialog at a time is
slow for a reason that has nothing to do with the hard ones: most crops are
obvious in a second — bare ground, a glint lobe, a clean cell hotspot — and the
per-item panel spends the same click budget on those as on the genuinely
ambiguous. A sheet lets the eye do the obvious ones in a pass, so the panel
time goes where the judgement is.

⛔ IT IS NOT A VERDICT SURFACE. Nothing here writes an adjudication.
The tiles carry the DRAW POSITION so a call made on the sheet is entered in the
panel against the right item, and that indirection is deliberate: a verdict has
to be recorded against the crop the operator actually looked at, and a sheet
is a reproduction at a fraction of the resolution.

## What it deliberately does NOT show

The same blinding as the queue, for the same reasons:

* **`artifact_score`** — 73.2% of the draw scores >= 0.9. The entire value of
  these labels is that they are independent of the model.
* **`class_slug` / `class_name`** — on block 087, 246 reportable multi-cell rows
  carry an INSPECTOR class, i.e. a previous verdict by the same person. Showing
  it re-anchors the adjudicator on their own earlier call.

⚠️ AND IT DOES NOT SORT. Tiles are laid out in DRAW ORDER, left to
right, because the holdout is the fully-adjudicated PREFIX of that order.
Grouping the sheet by anything — temperature, class, similarity — would put the
obvious ones together, which is exactly the convenience that makes an operator
work them as a block and answer out of order. The order IS the sample.

## What it does show

Per tile: the draw position, the thermal crop, the RGB crop beside it, ΔT, and
two markers that save time rather than leak the model's opinion:

* ``done`` — a verdict already exists for that module (29 of the first 200).
  Skip it; the panel has it pre-filled.
* ``fab NN%`` — the crop is above the platform's own adjudicability limit
  (:data:`tnv.review_queue.MAX_ADJUDICABLE_FABRICATED_FRACTION`), so it is
  partly invented by the warp's edge smear. These are the ones to mark
  ``unsure`` without agonising: `tnv.holdout` counts `unsure` as coverage
  precisely so a hard crop cannot truncate the sample.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tnv.holdout import (  # noqa: E402
    USABLE_VERDICTS, ambiguous_modules, load, verdict_for, verdict_index,
)
from tnv.review_queue import MAX_ADJUDICABLE_FABRICATED_FRACTION  # noqa: E402

TILE = 190          # px per crop pane
PAD = 8
LABEL_H = 30
BANNER_H = 34

#: Printed on every sheet, because the RGB pane is the one thing here a
#: reader will over-trust -- or, since 2026-09-05, wrongly DISCOUNT.
#:
#: ⛔ THE OLD BANNER IS RETIRED AND ITS CLAIM NO LONGER HOLDS. It read
#: *"RGB pane is UNREGISTERED (up to ~half a module off) - judge on the
#: thermal, use RGB for context only"*, resting on an offset measured at
#: dy = 28 px hovering and up to ~136 px at 5.5 m/s. That was true and it is
#: not any more: #812 found the cause (the two cameras do not fire together,
#: ~150 ms = ~96 visible px at cruise) and correcting it from XMP alone leaves
#: ~11 visible px = **~3 thermal px**. #772 separately recovered the 4.5% of
#: frames that were being shown the DJI palette RENDER of the thermal instead
#: of a photograph.
#:
#: 🔑 An overstated caveat is not the safe default. "Use RGB for context
#: only" teaches the reader to discount evidence that is now good, and a
#: label recorded that way is as much a product of a wrong banner as of a
#: wrong crop.
#:
#: ⚠️ THE BANNER DESCRIBES THE CROPS, NOT THE CODE. A sheet rendered from
#: thumbnails written before #808/#812/#772 still shows the old geometry
#: whatever this string says -- artifacts are not repaired by code. Re-cut the
#: crops before rendering, or say which vintage they are.
#:
#: It is on the image and not only in this docstring because the sheet is what
#: gets looked at. A caveat that lives in a file nobody opens while working is
#: not a caveat.
BANNER = ("DRAW ORDER - work top-left to bottom-right.  RGB is registered to "
          "~3 thermal px (#812) and is real imagery (#772) - it is usable "
          "evidence, not just context.")


def _tiles(site: Path, doc: dict, limit: int) -> list:
    adj_path = site / "review_queue" / "adjudications.json"
    adj = (json.loads(adj_path.read_text(encoding="utf-8"))["adjudications"]
           if adj_path.is_file() else {})
    by_id, by_mod = verdict_index(adj)
    ambiguous = ambiguous_modules(adj)

    dets = {d["detection_id"]: d for d in json.loads(
        (site / "analysis" / "solar_detections.json").read_text(encoding="utf-8"))}
    d_by_mod: dict = {}
    for d in dets.values():
        if d.get("module_id"):
            d_by_mod.setdefault(d["module_id"], []).append(d)
    d_by_mod = {m: v[0] for m, v in d_by_mod.items() if len(v) == 1}

    out = []
    for pos, mem in enumerate(doc.get("members") or []):
        if pos >= limit:
            break
        det = d_by_mod.get(mem.get("module_id")) or dets.get(mem.get("detection_id"))
        rec = verdict_for(mem, by_id, by_mod)
        v = (rec or {}).get("verdict")
        out.append({
            "pos": pos,
            "module_id": mem.get("module_id"),
            "det": det,
            # `done` means the PANEL will pre-fill it, which is the only thing
            # that saves the operator time. An ambiguous module is NOT done:
            # the panel deliberately leaves it unanswered because two verdicts
            # on one module cannot be attributed.
            "done": bool(v in USABLE_VERDICTS) and mem.get("module_id") not in ambiguous,
            "ambiguous": mem.get("module_id") in ambiguous,
            "fab": (det or {}).get("crop_fabricated_fraction"),
        })
    return out


def _render(site: Path, tiles: list, out_dir: Path, per_sheet: int) -> list:
    import cv2
    import numpy as np

    out_dir.mkdir(parents=True, exist_ok=True)
    cols = 5
    written = []
    for s0 in range(0, len(tiles), per_sheet):
        chunk = tiles[s0:s0 + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        cell_w = TILE * 2 + PAD * 3
        cell_h = TILE + LABEL_H + PAD * 2
        sheet = np.full((rows * cell_h + BANNER_H, cols * cell_w, 3), 24, np.uint8)
        cv2.putText(sheet, BANNER, (PAD, 22), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, (150, 190, 255), 1, cv2.LINE_AA)

        for k, t in enumerate(chunk):
            r, c = divmod(k, cols)
            y0, x0 = r * cell_h + BANNER_H, c * cell_w
            for j, key in enumerate(("thermal_thumbnail", "rgb_thumbnail")):
                rel = (t["det"] or {}).get(key)
                img = None
                if rel:
                    p = site / "analysis" / rel
                    if p.is_file():
                        img = cv2.imread(str(p))
                x = x0 + PAD + j * (TILE + PAD)
                y = y0 + LABEL_H + PAD
                if img is None:
                    # ⚠️ A missing crop is DRAWN, not skipped. Skipping
                    # would shift every tile after it and silently break the
                    # position labels the operator navigates by.
                    cv2.rectangle(sheet, (x, y), (x + TILE, y + TILE), (40, 40, 90), -1)
                    cv2.putText(sheet, "no crop", (x + 40, y + TILE // 2),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
                else:
                    sheet[y:y + TILE, x:x + TILE] = cv2.resize(img, (TILE, TILE))

            dt = (t["det"] or {}).get("delta_t_c")
            label = f"#{t['pos']}"
            if dt is not None:
                label += f"  dT {dt:.1f}K"
            colour = (235, 235, 235)
            if t["done"]:
                label += "   [done]"
                colour = (120, 220, 120)
            elif t["ambiguous"]:
                label += "   [CONFLICT]"
                colour = (120, 160, 255)
            if t["fab"] is not None and t["fab"] > MAX_ADJUDICABLE_FABRICATED_FRACTION:
                label += f"   fab {t['fab']:.0%}"
                colour = (120, 200, 255)
            cv2.putText(sheet, label, (x0 + PAD, y0 + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.52, colour, 1, cv2.LINE_AA)

        n = s0 // per_sheet + 1
        p = out_dir / f"holdout_{s0:03d}-{s0 + len(chunk) - 1:03d}.png"
        cv2.imwrite(str(p), sheet)
        written.append(p)
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("holdout", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--limit", type=int, default=200,
                    help="how far down the draw to sheet (default: the "
                         "200-member prefix)")
    ap.add_argument("--per-sheet", type=int, default=40)
    a = ap.parse_args(argv)

    site = a.site_dir.resolve()
    doc = load(a.holdout)
    if not doc.get("members"):
        print("that holdout has no ordered members; a legacy bare list has no "
              "draw order and there is no prefix to sheet")
        return 1

    tiles = _tiles(site, doc, a.limit)
    if not tiles:
        print("nothing to sheet")
        return 1
    missing = sum(1 for t in tiles if t["det"] is None)
    paths = _render(site, tiles, a.out_dir, a.per_sheet)

    done = sum(1 for t in tiles if t["done"])
    fab = sum(1 for t in tiles
              if t["fab"] is not None and t["fab"] > MAX_ADJUDICABLE_FABRICATED_FRACTION)
    conflict = sum(1 for t in tiles if t["ambiguous"])
    print(f"{len(paths)} sheet(s) covering draw positions 0-{len(tiles) - 1}")
    for p in paths:
        print(f"  {p}")
    print()
    print(f"  already answered (panel pre-fills)   {done}")
    print(f"  above the adjudicability limit       {fab}   -> mark `unsure`")
    if conflict:
        print(f"  CONFLICTING verdicts                 {conflict}   -> these "
              "block the prefix until resolved")
    if missing:
        print(f"  no detection record                  {missing}")
    print(f"  left to judge                        {len(tiles) - done}")
    print()
    print("  Tiles are in DRAW ORDER, left to right. Enter calls in the panel "
          "against the #position on the tile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
