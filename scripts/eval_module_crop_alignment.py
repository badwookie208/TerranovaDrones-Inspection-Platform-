"""Score how well module crops land on the modules that are actually faulty.

The scoreboard for `docs/scoping/module-crop-phase-alignment-2026-08-02.md`. It exists
before the fix so the fix has something to beat, and so a later change cannot quietly
claim an improvement it did not make.

WHAT IT MEASURES, and why each one

* **offset_m** — distance from a crop's centre to the operator's mark, for the nearest
  crop, over the 36 confirmed faults in ``marked_measurements.csv``. This is the
  headline: **baseline median 1.66 m**, target **< 0.6 m** (half a module pitch, the
  best any alignment fix can reach by construction).
* **within-crop contrast** — ``max - median`` of the crop the pipeline produced, versus
  the same box geometry re-centred on the mark. **Baseline median 2.7 K against a 12.2 K
  ceiling**, and re-centring helps on **26 of 36**: the head is handed roughly a fifth
  of the signal that is present. The re-centred number is a CEILING, not a target — a
  re-aligned crop cannot beat a perfectly centred one.
* **period** — the pitch ``derive_pitch_px`` infers from the row's measured DEPTH,
  against the period ``estimate_row_period_px`` measures from the row's own intensity
  profile. **Median ratio 0.982**, i.e. ~-0.36 m of accumulated drift over a 20 m row.
  ⚠️ An earlier note claimed ~12% and "period dominates"; that came from approximating
  the pitch as ``MODULE_SHORT_M / gsd`` instead of calling ``derive_pitch_px``, and it
  is wrong. Period matters for its TAIL (p90 = 1.673, some rows 67% off), not for a
  systematic bias.

**6 of 36 offsets exceed 3 m.** Those modules were never segmented at all; no alignment
fix reaches them and they belong to segmenter recall.

⚠️ These 36 marks are the ACCEPTANCE set. If an estimator is ever tuned against them
they stop measuring anything — hold out a split first. Same rule that makes the
segmenter's held-out bar meaningful.

Needs the marked frames and the flight on disk (confidential customer imagery,
ADR-0032, never committed).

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
import statistics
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
    "offset_m_median": 1.66,
    "pipeline_contrast_k_median": 2.7,
    "recentred_contrast_k_median": 12.2,
    "recentring_helps": "26/36",
    "derived_over_measured_period": 0.982,
    "n_offsets_over_3m": 6,
}


def _pose_of(path, read_exif):
    ex = read_exif(path)

    def f(*keys):
        for k in keys:
            v = ex.get(k)
            if v not in (None, ""):
                try:
                    return float(str(v).lstrip("+"))
                except ValueError:
                    pass
        return None

    return (f("drone-dji:GpsLatitude", "drone-dji:Latitude"),
            f("drone-dji:GpsLongitude", "drone-dji:Longitude"),
            f("drone-dji:RelativeAltitude"), f("drone-dji:GimbalYawDegree"))


def _px_to_latlon(pose, u, v, w, h, gsd):
    la, lo, _agl, yaw = pose
    if None in (la, lo, yaw):
        return None
    du, dv = (u - w / 2.0) * gsd, -(v - h / 2.0) * gsd
    r = math.radians(yaw)
    return (la + (-du * math.sin(r) + dv * math.cos(r)) / M_PER_DEG,
            lo + (du * math.cos(r) + dv * math.sin(r))
            / (M_PER_DEG * math.cos(math.radians(la))))


def _latlon_to_px(pose, tlat, tlon, w, h, gsd):
    la, lo, _agl, yaw = pose
    e = (tlon - lo) * M_PER_DEG * math.cos(math.radians(la))
    n = (tlat - la) * M_PER_DEG
    r = math.radians(yaw)
    return (w / 2.0 + (e * math.cos(r) - n * math.sin(r)) / gsd,
            h / 2.0 - (e * math.sin(r) + n * math.cos(r)) / gsd)


def _metres(a, b):
    return math.hypot((a[0] - b[0]) * M_PER_DEG,
                      (a[1] - b[1]) * M_PER_DEG * math.cos(math.radians(a[0])))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames-dir", type=Path,
                    default=Path("D:/DCIM/DJI_202607311333_003_072b"))
    ap.add_argument("--marks-csv", type=Path,
                    default=Path("D:/DCIM/to_mark/marked_measurements.csv"))
    ap.add_argument("--checkpoint", type=Path, default=None,
                    help="segmenter to score; default = the served candidate")
    ap.add_argument("--json-out", type=Path, default=None)
    a = ap.parse_args()

    logging.disable(logging.WARNING)
    import warnings
    warnings.filterwarnings("ignore")

    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import (
        RJPEGExtractionParams, extract_frame, read_exif)
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter
    from ml.inference.solar.thermal.module_crops import (
        ModuleCrop, _row_rects, crop_to_array, derive_pitch_px,
        estimate_row_period_px, module_crops_from_mask, plausible_rows)

    ambient = SolarAmbient(air_temp_c=33.9, rh_percent=25.0, irradiance_w_per_m2=1012.0)
    calib = SolarCalibration(
        emissivity=0.88, reflected_apparent_temp_c=33.9,
        sensor_calibration_id="operator-marked-block072", camera_model="M3T",
        calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc))
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)
    seg = ModuleSegmenter.from_pretrained(
        str(a.checkpoint) if a.checkpoint else None)

    marks = [r for r in csv.DictReader(open(a.marks_csv, encoding="utf-8",
                                            errors="replace"))
             if r["class"] != "reflection"]
    print(f"{len(marks)} operator-confirmed faults (reflections excluded)\n")

    rows, periods = [], []
    print(f"  {'frame':<10}{'class':<16}{'offset m':>9}{'pipeline K':>11}"
          f"{'recentred K':>12}")
    for m in marks:
        p = a.frames_dir / m["frame"]
        if not p.is_file():
            continue
        try:
            ex = next(iter(extract_frame(
                image_paths=[p], ambient=ambient, calibration=calib, tenant_id="tnv",
                site_id="permian", mission_id="block072", params=params)))
        except Exception:
            continue
        arr = np.asarray(ex.data, dtype=np.float32)
        h, w = arr.shape
        gsd = ex.gsd_m_per_px or 0.033
        mask = np.asarray(seg.segment(arr)).astype(bool)
        crops = module_crops_from_mask(mask, gsd_m_per_px=gsd)
        if not crops:
            continue
        pose = _pose_of(p, read_exif)
        mark_ll = (float(m["lat"]), float(m["lon"]))

        def offset(c):
            ll = _px_to_latlon(pose, c.cx, c.cy, w, h, gsd)
            return _metres(ll, mark_ll) if ll else 9e9

        best = min(crops, key=offset)
        off = offset(best)
        tc = crop_to_array(arr, best)
        pipe_k = float(tc.max() - np.median(tc))
        mx, my = _latlon_to_px(pose, *mark_ll, w, h, gsd)
        centred = ModuleCrop(cx=mx, cy=my, w=best.w, h=best.h,
                             angle_deg=best.angle_deg, row_index=best.row_index,
                             index_in_row=best.index_in_row)
        tcm = crop_to_array(arr, centred)
        cen_k = float(tcm.max() - np.median(tcm))
        rows.append({"frame": m["frame"], "class": m["class"],
                     "offset_m": round(off, 2),
                     "pipeline_contrast_k": round(pipe_k, 1),
                     "recentred_contrast_k": round(cen_k, 1)})
        print(f"  {m['frame'][-12:-6]:<10}{m['class']:<16}{off:>9.2f}"
              f"{pipe_k:>11.1f}{cen_k:>12.1f}")

        # period: what the code derives vs what the imagery contains
        rects = plausible_rows(_row_rects(mask), gsd)
        derived = derive_pitch_px(rects)
        if derived and rects:
            import cv2

            (cx, cy), (rw, rh), ang = max(rects, key=lambda r: max(r[1]))
            long_s, short_s = (rw, rh) if rw >= rh else (rh, rw)
            angle = ang if rw >= rh else ang + 90.0
            rot = cv2.warpAffine(arr, cv2.getRotationMatrix2D((cx, cy), angle, 1.0),
                                 (w, h), flags=cv2.INTER_LINEAR)
            x0, x1 = int(max(0, cx - long_s / 2)), int(min(w, cx + long_s / 2))
            y0, y1 = int(max(0, cy - short_s * 0.35)), int(min(h, cy + short_s * 0.35))
            if x1 - x0 > 4 * derived and y1 - y0 >= 3:
                meas, conf = estimate_row_period_px(
                    rot[y0:y1, x0:x1].mean(axis=0), derived)
                if meas:
                    periods.append((derived, meas, conf))

    if not rows:
        raise SystemExit("no marks could be scored — check --frames-dir")

    offs = sorted(r["offset_m"] for r in rows)
    pipe = sorted(r["pipeline_contrast_k"] for r in rows)
    cen = sorted(r["recentred_contrast_k"] for r in rows)
    med = lambda v: v[len(v) // 2]  # noqa: E731
    improved = sum(1 for r in rows
                   if r["recentred_contrast_k"] > r["pipeline_contrast_k"] + 1.0)

    print("\n" + "=" * 66)
    print(f"{len(rows)} confirmed faults scored")
    print("=" * 66)
    print(f"  offset crop->mark      median {med(offs):5.2f} m   "
          f"(baseline {BASELINE['offset_m_median']}, target < 0.60)")
    print(f"  within-crop contrast   median {med(pipe):5.1f} K   "
          f"(baseline {BASELINE['pipeline_contrast_k_median']})")
    print(f"  re-centred contrast    median {med(cen):5.1f} K   "
          f"<- CEILING, not a target")
    print(f"  re-centring helps      {improved}/{len(rows)}")
    if periods:
        ratio = sorted(d / m for d, m, _ in periods)
        print(f"  derived / measured period  median {med(ratio):.3f}   "
              f"(baseline {BASELINE['derived_over_measured_period']}, target ~1.00)")
        print(f"    -> over a 20 m row that is "
              f"{20 * (med(ratio) - 1):+.2f} m of accumulated drift")
    print("\n  offsets over 3 m are NOT an alignment problem — the module was never"
          "\n  segmented. Those belong to segmenter recall, not to this fix.")
    print(f"    {sum(1 for x in offs if x > 3.0)}/{len(offs)} are in that bucket")

    if a.json_out:
        a.json_out.parent.mkdir(parents=True, exist_ok=True)
        a.json_out.write_text(json.dumps({
            "checkpoint": str(a.checkpoint) if a.checkpoint else "served_default",
            "n_marks": len(rows),
            "offset_m_median": med(offs),
            "pipeline_contrast_k_median": med(pipe),
            "recentred_contrast_k_median": med(cen),
            "recentring_helps": improved,
            "derived_over_measured_period_median": (
                med(sorted(d / m for d, m, _ in periods)) if periods else None),
            "n_offsets_over_3m": sum(1 for x in offs if x > 3.0),
            "baseline": BASELINE,
            "per_mark": rows,
        }, indent=2), encoding="utf-8")
        print(f"\nwrote {a.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
