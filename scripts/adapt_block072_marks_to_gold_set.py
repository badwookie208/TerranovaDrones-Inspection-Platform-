"""Convert the operator's magenta-ink marks into a committable gold set.

Input is what the operator hands back: PNG renders with defects circled in magenta,
named ``<frame_id>[<class>].png``. Output is the format
``ml/eval/solar/thermal/gold_set_pixel_eval.py`` already consumes — one
``<frame_id>.gt.json`` of pixel polygons per defective frame, plus a MANIFEST.

ADR-0032: the renders are derived from confidential customer imagery. **Only geometry
and hashes are written.** No pixels leave the labelling folder.

🔴 A MISSING FRAME IS NOT A CLEAN FRAME
---------------------------------------
The harness treats "in the MANIFEST but with no ``.gt.json``" as a **verified-clean
negative** — a frame in which a false positive was possible and did not occur. Those
negatives are the denominator of precision.

So a frame the operator never returned must **never** be written to the MANIFEST. If it
were, "I didn't get to it" would silently become "I checked it and it was clean", and
every un-reviewed frame would inflate precision. This script therefore reconciles the
returned files against the stratum frame list and **excludes** anything missing, loudly.
Stratum A is the one that matters here: it is the only stratum that can carry a
precision number at all.

⛔ THE TWO STRATA ARE NEVER POOLED
----------------------------------
Stratum A is systematic (every 50th frame) and can measure precision AND recall.
Stratum B is *selected* for containing faults, so its fault rate describes the picker,
not the array — it measures recall only. They are written to separate directories and
carry that distinction in their manifests.

Usage
-----
    python scripts/adapt_block072_marks_to_gold_set.py --stratum a
    python scripts/adapt_block072_marks_to_gold_set.py --stratum b --dry-run
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

GOLD_DIR = REPO_ROOT / "ml/eval/solar/thermal/gold_sets/permian_block072_2026_07"

#: block-072's native vocabulary. Deliberately NOT forced into R1's
#: {single_cell, multi_cell, diode} trio: ``deadstring`` and ``reversepolarity`` have
#: no R1 equivalent because that flight had none, and inventing a mapping would lose
#: exactly the classes this block was flown for. The manifest records the vocabulary
#: so a cross-gold-set comparison has to confront the difference rather than assume it.
CLASSES = ("hotspot", "baddiode", "deadstring", "reversepolarity", "reflection")

#: Best-effort bridge to the R1 vocabulary, recorded but NOT applied. ``reflection`` is
#: a NON-defect (sun glint) kept so the false-positive classes can be measured.
R1_EQUIVALENT = {"hotspot": "single_cell", "baddiode": "diode"}
NON_DEFECT_CLASSES = {"reflection"}

#: Which detector is accountable for each class. Scoring a uniformly-hot module against
#: HotspotUNet would understate the platform by construction — the head segments hot
#: regions WITHIN a crop and a uniform fault offers it none.
ACCOUNTABLE_DETECTOR = {
    "hotspot": "hotspot_unet", "baddiode": "hotspot_unet",
    "deadstring": "uniform_anomaly", "reversepolarity": "uniform_anomaly",
    "reflection": "hotspot_unet",
}

#: Ink test. The renders are verified 100% greyscale, so any pixel whose red and blue
#: meaningfully exceed its green is operator ink and nothing else.
_INK_MIN_RB = 90
_INK_MIN_MARGIN = 40

#: Ignore specks: a stray pixel or an anti-aliasing fringe is not a mark.
_MIN_BLOB_AREA_PX = 12


def _ink_mask(rgb: np.ndarray) -> np.ndarray:
    r = rgb[..., 0].astype(np.int16)
    g = rgb[..., 1].astype(np.int16)
    b = rgb[..., 2].astype(np.int16)
    return (r >= _INK_MIN_RB) & (b >= _INK_MIN_RB) & \
           ((r - g) >= _INK_MIN_MARGIN) & ((b - g) >= _INK_MIN_MARGIN)


def _polygons_from_mask(mask: np.ndarray) -> list[list[list[float]]]:
    """One polygon per connected ink blob, as an [[x, y], ...] ring."""
    import cv2

    contours, _ = cv2.findContours(
        mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    polys = []
    for c in contours:
        if cv2.contourArea(c) < _MIN_BLOB_AREA_PX:
            continue
        # Light simplification: the operator's outline does not need to be neat, and a
        # 2000-vertex ring of a hand-drawn circle helps nobody.
        approx = cv2.approxPolyDP(c, 1.5, True).reshape(-1, 2)
        if len(approx) < 3:
            continue
        polys.append([[float(x), float(y)] for x, y in approx])
    return polys


def _parse_name(name: str) -> tuple[str, str | None] | None:
    """``DJI_..._Thotspot.png`` -> ("DJI_..._T", "hotspot"); ``..._T.png`` -> clean."""
    m = re.match(r"^(DJI_\d+_\d+_T)([a-z]*)\.png$", name, re.IGNORECASE)
    if not m:
        return None
    frame_id, suffix = m.group(1), m.group(2).lower()
    if not suffix:
        return frame_id, None
    return (frame_id, suffix) if suffix in CLASSES else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stratum", choices=["a", "b"], required=True)
    ap.add_argument("--labelled-dir", type=Path, default=None,
                    help="default: the folder the stratum's README told the operator "
                         "to save into")
    ap.add_argument("--frame-list", type=Path, default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be written, touch nothing")
    ap.add_argument("--not-returned-note", default=None,
                    help="What the operator says the un-returned frames were. Recorded "
                         "verbatim; it is NEVER read as 'clean' (see below).")
    a = ap.parse_args()

    from PIL import Image

    s = a.stratum
    # Stratum B's OUT folder carries "_enriched" because that is the name its
    # README gave the operator. Guessing the other name made the script fail with
    # "labelled folder not found" on a folder that was sitting right there.
    labelled = a.labelled_dir or Path(
        "D:/DCIM/block072_stratum_a_labelled" if s == "a"
        else "D:/DCIM/block072_stratum_b_enriched_labelled")
    frame_list = a.frame_list or GOLD_DIR / (
        "stratum_a_frames.json" if s == "a" else "stratum_b_enriched_frames.json")
    out_dir = a.out_dir or GOLD_DIR / f"stratum_{s}"

    if not frame_list.is_file():
        raise SystemExit(f"frame list not found: {frame_list}")
    listed = json.loads(frame_list.read_text(encoding="utf-8"))
    expected = {r["frame_id"]: r for r in listed["frames"]}
    print(f"stratum {s.upper()}: {len(expected)} frames expected, from {frame_list.name}")

    if not labelled.is_dir():
        raise SystemExit(
            f"labelled folder not found: {labelled}\n"
            f"That is where the operator saves the marked renders.")

    peeked = set()
    peek_file = labelled / "peeked.txt"
    if peek_file.is_file():
        peeked = {ln.strip().replace(".png", "") for ln in
                  peek_file.read_text(encoding="utf-8").splitlines() if ln.strip()}

    # --- read what came back ------------------------------------------------
    returned: dict[str, dict] = {}
    strays: list[str] = []
    for p in sorted(labelled.glob("*.png")):
        parsed = _parse_name(p.name)
        if parsed is None:
            strays.append(p.name)
            continue
        frame_id, cls = parsed
        if frame_id not in expected:
            strays.append(p.name)
            continue
        rec = returned.setdefault(frame_id, {"polygons": [], "classes": [], "hw": None})
        rgb = np.asarray(Image.open(p).convert("RGB"))
        rec["hw"] = [int(rgb.shape[0]), int(rgb.shape[1])]
        if cls is None:
            continue                      # clean copy: no ink expected
        polys = _polygons_from_mask(_ink_mask(rgb))
        if not polys:
            print(f"  !! {p.name}: named '{cls}' but NO ink found — skipping this file")
            continue
        rec["polygons"] += polys
        rec["classes"] += [cls] * len(polys)

    missing = sorted(set(expected) - set(returned))

    # --- reconcile ----------------------------------------------------------
    print(f"returned: {len(returned)} of {len(expected)} frames")
    if strays:
        print(f"  {len(strays)} unrecognised file(s) ignored: {strays[:4]}"
              + (" ..." if len(strays) > 4 else ""))
    if peeked:
        print(f"  {len(peeked)} frame(s) flagged as anchored in peeked.txt")
    if missing:
        print(f"\n🔴 {len(missing)} frame(s) NOT returned. They are EXCLUDED from the")
        print(f"   manifest, not recorded as clean — 'never got to it' must not become")
        print(f"   'checked and clean', which would inflate precision.")
        for m in missing[:8]:
            print(f"     {m}")
        if len(missing) > 8:
            print(f"     ... and {len(missing) - 8} more")
        if s == "a":
            print(f"   ⚠️  Stratum A is the ONLY stratum that can carry a precision")
            print(f"      number, and every excluded frame shrinks its denominator.")

    labelled_frames = {k: v for k, v in returned.items() if v["polygons"]}
    clean_frames = {k: v for k, v in returned.items() if not v["polygons"]}
    counts = Counter(c for v in labelled_frames.values() for c in v["classes"])
    n_defects = sum(len(v["polygons"]) for v in labelled_frames.values())

    print(f"\n  {len(labelled_frames)} frame(s) with marks, {len(clean_frames)} verified clean")
    print(f"  {n_defects} defect polygon(s):")
    for cls in CLASSES:
        if counts.get(cls):
            tag = " (NON-defect, for FP measurement)" if cls in NON_DEFECT_CLASSES else ""
            print(f"     {cls:<16} {counts[cls]:>3}   -> {ACCOUNTABLE_DETECTOR[cls]}{tag}")

    if s == "a" and not clean_frames:
        print("\n  ⚠️  No verified-clean frames in a SYSTEMATIC stratum. Precision needs a")
        print("      denominator of frames where a false positive was possible; without")
        print("      them this stratum measures recall only, like stratum B.")

    if a.dry_run:
        print("\n--dry-run: nothing written.")
        return 0

    # --- write --------------------------------------------------------------
    out_dir.mkdir(parents=True, exist_ok=True)
    for frame_id, rec in sorted(labelled_frames.items()):
        (out_dir / f"{frame_id}.gt.json").write_text(json.dumps({
            "frame_id": frame_id,
            "image_hw": rec["hw"],
            "coordinate_frame": "pixel",
            "polygons": rec["polygons"],
            "classes": rec["classes"],
            "source_thermal_sha256": expected[frame_id]["source_thermal_sha256"],
        }, indent=2), encoding="utf-8")

    manifest = {
        "schema_version": 1,
        "gold_set": "permian_block072_2026_07",
        "stratum": f"{s.upper()}-{'systematic' if s == 'a' else 'enriched (SELECTED)'}",
        "coordinate_frame": "pixel",
        # Honest about what was actually produced: one polygon per ink blob as the
        # operator drew it. R1 used affected_module. A dead string drawn as one region
        # is ONE polygon here but ~30 modules there, so per-module recall is NOT
        # directly comparable across the two sets until this is split.
        "label_unit": "as_drawn_ink_blob",
        "label_unit_caveat": (
            "R1 uses affected_module. A multi-module fault marked as one region is a "
            "single polygon here, so cross-gold-set per-module recall is not directly "
            "comparable without splitting."
        ),
        "class_vocabulary": list(CLASSES),
        "r1_equivalent_partial": R1_EQUIVALENT,
        "non_defect_classes": sorted(NON_DEFECT_CLASSES),
        "accountable_detector": ACCOUNTABLE_DETECTOR,
        "measures": ("precision AND recall" if s == "a"
                     else "RECALL ONLY — frames were selected for containing faults"),
        "never_pool_with": f"stratum_{'b' if s == 'a' else 'a'}",
        "image_hw": next(iter(returned.values()))["hw"] if returned else None,
        "n_frames": len(returned),
        "n_labelled_frames": len(labelled_frames),
        "n_clean_frames": len(clean_frames),
        "n_defects": n_defects,
        "defects_by_class": dict(counts),
        "n_not_returned_excluded": len(missing),
        "not_returned_excluded": missing,
        # The operator's own account of what those frames were, verbatim. It is
        # recorded and NOT acted on: "some were nothing found and the others I
        # couldn't tell" is two different things, and the harness cannot tell
        # them apart from the outside. A can't-tell frame may hold a real fault,
        # so promoting any of them to verified-clean would inflate precision
        # exactly the way this script exists to prevent.
        "not_returned_operator_note": a.not_returned_note,
        "anchored_frames": sorted(peeked),
        "provenance": (
            "operator magenta-ink marks over clean white-hot renders; converted by "
            "scripts/adapt_block072_marks_to_gold_set.py. Imagery is confidential "
            "customer data and is NEVER committed (ADR-0032) — geometry and hashes only."
        ),
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "frames": [
            {"frame_id": fid,
             "n_defects": len(returned[fid]["polygons"]),
             "source_thermal_sha256": expected[fid]["source_thermal_sha256"]}
            for fid in sorted(returned)
        ],
    }
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2),
                                           encoding="utf-8")
    print(f"\n{len(labelled_frames)} .gt.json + MANIFEST -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
