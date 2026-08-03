"""Build the SYSTEMATIC stratum of the block-072 gold set, and render it for labelling.

Scope: ``docs/scoping/gold-set-block072-2026-08-03.md``.

Stratum A is the honest half of that gold set. The 31 already-marked frames (stratum B)
were chosen **because they contain faults**, so on their own they measure recall and make
precision meaningless — there are no verified-clean frames in which a false positive can
occur. This script produces the unbiased half: **every Nth frame of the flight, faults
and cleans alike, chosen by position and nothing else.**

Two properties it is built to guarantee, because both are easy to lose quietly:

**1. The sample is systematic, not selected.** Frames are taken at a fixed stride from
the sorted flight. Nobody — including this script — looks at the imagery, the detections,
or the marked set when deciding what goes in. That is what makes the resulting precision
a real number rather than a description of what was chosen.

**2. The renders carry NO annotation.** No header band, no reference strip, no text. An
earlier marking set had a header drawn in yellow and green, and every parser afterwards
had to exclude that band or it read the tool's own overlay as the operator's marks. A
clean frame is markable edge to edge and needs no parser exceptions.

⛔ **BLINDNESS.** These frames have not been labelled and their detections have not been
looked at, so stratum A can be genuinely blind — and it is the stratum whose numbers
could move ``-prod``. **Label from these renders only. Do not open adjudication cards,
detection overlays, or raw_anomalies.json for these frames first.** If that is broken for
a frame, mark that frame anchored in the notes rather than discarding the stratum.

ADR-0032: the renders are derived from confidential customer imagery and are **never
committed**. Only the frame list — ids, indices, sha256 — lands in the repo, matching the
``permian_r1_2026_07`` precedent that a hash of imagery is not imagery.

Usage
-----
    python scripts/build_block072_gold_stratum_a.py
    python scripts/build_block072_gold_stratum_a.py --stride 50 --render-dir D:/DCIM/stratum_a
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

#: Where the committed frame list lands. Geometry/metadata only — never imagery.
GOLD_DIR = REPO_ROOT / "ml/eval/solar/thermal/gold_sets/permian_block072_2026_07"

#: Percentile stretch for the white-hot render. Matches the segmenter's own
#: NORM_PCTL so what the operator marks is what the model is shown.
RENDER_PCTL = (1.0, 99.0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames-dir", type=Path,
                    default=Path("D:/DCIM/DJI_202607311333_003_072b"))
    ap.add_argument("--marks-dir", type=Path, default=Path("D:/DCIM/to_mark"),
                    help="stratum B, checked for overlap only — never used to select")
    ap.add_argument("--render-dir", type=Path,
                    default=Path("D:/DCIM/block072_stratum_a"))
    ap.add_argument("--stride", type=int, default=50,
                    help="every Nth frame; 50 matches the permian_r1 gold set")
    ap.add_argument("--out", type=Path, default=GOLD_DIR / "stratum_a_frames.json")
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()

    import logging
    logging.disable(logging.WARNING)
    import warnings
    warnings.filterwarnings("ignore")

    from PIL import Image

    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams, extract_frame

    frames = sorted(a.frames_dir.glob("*_T.JPG"))
    if not frames:
        raise SystemExit(f"no *_T.JPG in {a.frames_dir}")
    sample = frames[::a.stride]

    marked = set()
    if a.marks_dir.is_dir():
        for p in a.marks_dir.glob("*_T*.png"):
            m = re.match(r"(DJI_\d+_\d+_T)[a-z]+\.png$", p.name)
            if m:
                marked.add(m.group(1) + ".JPG")

    print(f"flight {a.frames_dir.name}: {len(frames)} frames")
    print(f"stratum A: every {a.stride}th -> {len(sample)} frames")
    print(f"stratum B (marked, for overlap check only): {len(marked)} frames\n")

    ambient = SolarAmbient(air_temp_c=33.9, rh_percent=25.0, irradiance_w_per_m2=1012.0)
    calib = SolarCalibration(
        emissivity=0.88, reflected_apparent_temp_c=33.9,
        sensor_calibration_id="block072-gold-stratum-a", camera_model="M3T",
        calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc))
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)

    if not a.no_render:
        a.render_dir.mkdir(parents=True, exist_ok=True)

    rows, overlaps = [], []
    for idx, p in zip(range(0, len(frames), a.stride), sample):
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        anchored = p.name in marked
        if anchored:
            overlaps.append(p.name)
        row = {"frame_id": p.stem, "flight_index": idx,
               "source_thermal_sha256": sha,
               "already_marked_in_stratum_b": anchored}
        if not a.no_render:
            try:
                ex = next(iter(extract_frame(
                    image_paths=[p], ambient=ambient, calibration=calib,
                    tenant_id="tnv", site_id="permian", mission_id="block072",
                    params=params)))
                arr = np.asarray(ex.data, dtype=np.float32)
                lo, hi = (float(np.percentile(arr, RENDER_PCTL[0])),
                          float(np.percentile(arr, RENDER_PCTL[1])))
                norm = np.clip((arr - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
                # White-hot greyscale, NO overlay of any kind — see module docstring.
                Image.fromarray((norm * 255).astype(np.uint8), "L").convert("RGB") \
                    .save(a.render_dir / f"{p.stem}.png")
                row["render"] = f"{p.stem}.png"
                row["scene_c_p1_p99"] = [round(lo, 1), round(hi, 1)]
            except Exception as exc:
                row["render_error"] = str(exc)[:120]
        rows.append(row)
        print(f"  [{idx:>5}] {p.stem}"
              + ("   << ALSO IN STRATUM B - label anchored" if anchored else ""))

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({
        "gold_set": "permian_block072_2026_07",
        "stratum": "A (systematic)",
        "purpose": ("unbiased precision AND recall; stratum B is recall-only because "
                    "its frames were chosen for containing faults"),
        "flight": a.frames_dir.name,
        "n_flight_frames": len(frames),
        "stride": a.stride,
        "n_frames": len(rows),
        "selection": ("every Nth frame of the sorted flight, by position only. No "
                      "imagery, detection or mark was consulted when choosing."),
        "blindness": ("These frames are unlabelled and their detections have not been "
                      "viewed. Label from the renders ONLY - no adjudication cards, "
                      "overlays or raw_anomalies.json first. If broken for a frame, "
                      "record that frame as anchored rather than discarding stratum A."),
        "overlap_with_stratum_b": overlaps,
        "confidentiality": ("ADR-0032. Renders are never committed; this file carries "
                            "ids and hashes only."),
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "frames": rows,
    }, indent=2), encoding="utf-8")

    print(f"\n{len(rows)} frames -> {a.out}")
    if not a.no_render:
        print(f"renders (uncommitted) -> {a.render_dir}")
    if overlaps:
        print(f"\n!! {len(overlaps)} frame(s) already marked in stratum B — label those "
              f"anchored:\n   " + "\n   ".join(overlaps))
    else:
        print("\nno overlap with stratum B: every stratum-A frame is unseen, so this "
              "stratum can be labelled genuinely blind.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
