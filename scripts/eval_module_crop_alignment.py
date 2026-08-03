"""Score how well module crops land on the modules that are actually faulty.

The scoreboard for `docs/scoping/module-crop-phase-alignment-2026-08-02.md`.

⛔⛔ **CORRECTED 2026-08-02, same day it was written.** The first version located the
operator's marks through a **lat/lon round-trip** and reported a median crop-to-mark
offset of **1.66 m**, which read as "the crops land on the wrong module" and drove a
whole scoping memo and an (unshipped) phase-alignment fix.

**That number was the PROJECTION, not the pipeline.** Measured in the coordinate system
both the crops and the marks already live in — frame pixels — the offsets collapse:

| | pixel space | via lat/lon |
|---|---|---|
| total | **0.25 m** | 1.66 m |
| along-row | 0.21 m | 0.33 m |
| across-row | **0.06 m** | 1.30 m |

Corroborated independently: scored against the operator's own ROW outlines (also
projection-free), the mask's centreline is off by **+0.01 m**. The crops are on the
modules and are 100% panel.

So this harness now measures in **pixel space only**. The marks come from the magenta
ink on ``D:/DCIM/to_mark/*_T<class>.png`` rather than from ``marked_measurements.csv``
lat/lon, because the ink is where the operator actually pointed.

WHAT IT MEASURES

* **offset** (total / along-row / across-row) from a crop's centre to the mark. Along-
  row is what a phase or period fix could move; across-row is what it cannot. Splitting
  them is what revealed the original error — a scalar distance hid the structure.
* **within-crop contrast** — ``max - median`` of the pipeline's crop versus the same box
  centred on the mark. **4.3 K → 6.6 K**: a real but modest gain, not the 2.7 → 12.2 K
  the lat/lon version claimed (that "ceiling" was a crop placed 1.3 m away).
* **period** — ``derive_pitch_px`` against ``estimate_row_period_px``. Projection-free
  and therefore unaffected by the above; median ratio 0.982.

⚠️ These marks are the ACCEPTANCE set. Tune an estimator against them and they stop
measuring anything.

Needs the marked PNGs and the flight on disk (confidential customer imagery, ADR-0032,
never committed).

Usage
-----
    python scripts/eval_module_crop_alignment.py
    python scripts/eval_module_crop_alignment.py --json-out baseline.json
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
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

M_PER_DEG = 111_320.0

#: Pinned so a regression is visible without re-reading the memo. Measured 2026-08-02
#: on module_segmenter-0.2.0-candidate, flight DJI_202607311333_003_072b, over ALL 36
#: confirmed faults.
#:
#: ⚠️ Earlier notes quote 1.77 m / 2.4 K / 12.5 K — those are the BAD-DIODE SUBSET
#: (n=11), where the effect is largest. These all-36 numbers are the ones this harness
#: reproduces, and a fix must be scored against them, not against the subset.
BASELINE = {
    "offset_m_median": 0.25,
    "offset_along_row_m_median": 0.21,
    "offset_across_row_m_median": 0.06,
    "pipeline_contrast_k_median": 4.3,
    "recentred_contrast_k_median": 6.6,
    "derived_over_measured_period": 0.982,
}

#: ⛔ The lat/lon-derived numbers this file used to pin. Kept so the retraction is
#: legible from the code, not just from the memo: an offset metric that ran through a
#: projection measured 1.66 m where the pixel-space truth is 0.25 m.
SUPERSEDED_LATLON_BASELINE = {
    "offset_m_median": 1.66,
    "pipeline_contrast_k_median": 2.7,
    "recentred_contrast_k_median": 12.2,
    "why_wrong": "located marks via a lat/lon round-trip; measured the projection",
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames-dir", type=Path,
                    default=Path("D:/DCIM/DJI_202607311333_003_072b"))
    ap.add_argument("--marks-dir", type=Path, default=Path("D:/DCIM/to_mark"),
                    help="operator's marked PNGs; the ink IS the ground-truth position")
    ap.add_argument("--checkpoint", type=Path, default=None)
    ap.add_argument("--json-out", type=Path, default=None)
    a = ap.parse_args()

    logging.disable(logging.WARNING)
    import warnings
    warnings.filterwarnings("ignore")

    import cv2
    from PIL import Image

    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams, extract_frame
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter
    from ml.inference.solar.thermal.module_crops import (
        ModuleCrop, _row_rects, crop_to_array, derive_pitch_px,
        estimate_row_period_px, module_crops_from_mask, plausible_rows,
        sample_row_profile)

    ambient = SolarAmbient(air_temp_c=33.9, rh_percent=25.0, irradiance_w_per_m2=1012.0)
    calib = SolarCalibration(
        emissivity=0.88, reflected_apparent_temp_c=33.9,
        sensor_calibration_id="operator-marked-block072", camera_model="M3T",
        calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc))
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)
    seg = ModuleSegmenter.from_pretrained(str(a.checkpoint) if a.checkpoint else None)

    def magenta(rgb):
        """The operator's ink. Same rule as the corpus adapter and the mark parsers."""
        r, g_, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        return (r > 110) & (b > 110) & (r - g_ > 55) & (b - g_ > 55)

    rows, periods = [], []
    hdr = "  {:<10}{:<16}{:>9}{:>8}{:>8}{:>8}{:>10}".format(
        "frame", "class", "offset m", "along", "across", "pipe K", "centred K")
    print(hdr)
    for png in sorted(a.marks_dir.glob("*_T*.png")):
        m = re.match(r"(DJI_\d+_\d+_T)([a-z]+)\.png$", png.name)
        if not m or m.group(2) == "reflection":
            continue
        stem, cls = m.group(1), m.group(2)
        src = a.frames_dir / (stem + ".JPG")
        if not src.is_file():
            continue
        ink = magenta(np.asarray(Image.open(png).convert("RGB"), dtype=np.int16))
        if ink.sum() < 40:
            continue
        try:
            ex = next(iter(extract_frame(
                image_paths=[src], ambient=ambient, calibration=calib, tenant_id="tnv",
                site_id="permian", mission_id="block072", params=params)))
        except Exception:
            continue
        arr = np.asarray(ex.data, dtype=np.float32)
        h, w = arr.shape
        gsd = ex.gsd_m_per_px or 0.033
        if ink.shape != (h, w):
            ink = np.asarray(Image.fromarray(ink.astype(np.uint8) * 255)
                             .resize((w, h), Image.NEAREST)) > 127
        mask = np.asarray(seg.segment(arr)).astype(bool)
        crops = module_crops_from_mask(mask, gsd_m_per_px=gsd)
        if not crops:
            continue
        maskf = mask.astype(np.float32)

        n_lab, lab = cv2.connectedComponents(ink.astype(np.uint8))
        for i in range(1, n_lab):
            ys, xs = np.nonzero(lab == i)
            if xs.size < 40:
                continue
            mx, my = float(xs.mean()), float(ys.mean())
            best = min(crops, key=lambda c: math.hypot(c.cx - mx, c.cy - my))
            th = math.radians(best.angle_deg)
            ux, uy = math.cos(th), math.sin(th)
            ddx, ddy = (mx - best.cx) * gsd, (my - best.cy) * gsd
            along, across = abs(ddx * ux + ddy * uy), abs(-ddx * uy + ddy * ux)
            tot = math.hypot(ddx, ddy)
            tc = crop_to_array(arr, best)
            centred = ModuleCrop(cx=mx, cy=my, w=best.w, h=best.h,
                                 angle_deg=best.angle_deg, row_index=best.row_index,
                                 index_in_row=best.index_in_row)
            tcm = crop_to_array(arr, centred)
            rows.append({
                "frame": stem + ".JPG", "class": cls,
                "offset_m": round(tot, 2), "along_row_m": round(along, 2),
                "across_row_m": round(across, 2),
                "pipeline_contrast_k": round(float(tc.max() - np.median(tc)), 1),
                "centred_contrast_k": round(float(tcm.max() - np.median(tcm)), 1),
                "crop_panel_fraction": round(float(crop_to_array(maskf, best).mean()), 2),
            })
            r = rows[-1]
            print("  {:<10}{:<16}{:>9.2f}{:>8.2f}{:>8.2f}{:>8.1f}{:>10.1f}".format(
                stem[-12:-6], cls, tot, along, across,
                r["pipeline_contrast_k"], r["centred_contrast_k"]))

        rects = plausible_rows(_row_rects(mask), gsd)
        derived = derive_pitch_px(rects)
        if derived and rects:
            (cx, cy), (rw, rh), ang = max(rects, key=lambda q: max(q[1]))
            long_s, short_s = (rw, rh) if rw >= rh else (rh, rw)
            angle = ang if rw >= rh else ang + 90.0
            if long_s > 4 * derived:
                meas, _conf = estimate_row_period_px(
                    sample_row_profile(arr, (cx, cy), long_s, short_s, angle), derived)
                if meas:
                    periods.append(derived / meas)

    if not rows:
        raise SystemExit("no marks could be scored - check --marks-dir / --frames-dir")

    def med(v):
        return sorted(v)[len(v) // 2]

    tot = [r["offset_m"] for r in rows]
    alo = [r["along_row_m"] for r in rows]
    acr = [r["across_row_m"] for r in rows]
    pipe = [r["pipeline_contrast_k"] for r in rows]
    cen = [r["centred_contrast_k"] for r in rows]
    panel = [r["crop_panel_fraction"] for r in rows]

    print("\n" + "=" * 68)
    print("{} operator-confirmed faults, located in PIXEL space".format(len(rows)))
    print("=" * 68)
    print("  offset crop->mark    median {:5.2f} m   (baseline {})".format(
        med(tot), BASELINE["offset_m_median"]))
    print("    along-row          median {:5.2f} m   <- a phase/period fix moves this"
          .format(med(alo)))
    print("    across-row         median {:5.2f} m   <- it cannot".format(med(acr)))
    print("  within-crop contrast median {:5.1f} K -> {:5.1f} K when centred".format(
        med(pipe), med(cen)))
    print("  crop panel fraction  median {:5.0f}%".format(100 * med(panel)))
    if periods:
        print("  derived / measured period  median {:.3f}".format(med(periods)))
    print("\n  The superseded lat/lon metric read {} m for these same crops."
          .format(SUPERSEDED_LATLON_BASELINE["offset_m_median"]))
    print("  It was measuring the projection. Keep this in pixel space.")

    if a.json_out:
        a.json_out.parent.mkdir(parents=True, exist_ok=True)
        a.json_out.write_text(json.dumps({
            "checkpoint": str(a.checkpoint) if a.checkpoint else "served_default",
            "coordinate_space": "frame pixels (no lat/lon round-trip)",
            "n_marks": len(rows),
            "offset_m_median": med(tot),
            "offset_along_row_m_median": med(alo),
            "offset_across_row_m_median": med(acr),
            "pipeline_contrast_k_median": med(pipe),
            "centred_contrast_k_median": med(cen),
            "crop_panel_fraction_median": med(panel),
            "derived_over_measured_period_median": med(periods) if periods else None,
            "baseline": BASELINE,
            "superseded": SUPERSEDED_LATLON_BASELINE,
            "per_mark": rows,
        }, indent=2), encoding="utf-8")
        print("\nwrote {}".format(a.json_out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
