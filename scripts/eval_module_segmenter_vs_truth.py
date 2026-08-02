"""Score a ModuleSegmenter checkpoint against operator-drawn panel rows.

The counterpart to ``scripts/eval_solar_hotspot_module_level.py``: it measures a
checkpoint **through the served path** — ``ModuleSegmenter.segment()``, at its own
default threshold — against the operator's magenta row outlines on the block-072
July frames. That is the only comparison that means anything, because the pinned
baseline in ``block072_rows_v1/MANIFEST.json`` was measured exactly this way.

Two traps this script exists to avoid, both of which have already cost this arc
real time (see ``docs/scoping/train-detectors-arc-2026-07-13.md``):

**1. Scoring a retrain on its own training frames.** The 33 marked frames are
training data now. ``--frames val`` is the default and reads the held-out list
straight out of the corpus MANIFEST, so the honest bar is the only thing you get
unless you deliberately ask for ``train`` or ``all``.

**2. Scoring through a different transform than production runs.** The trainer's
in-loop ``evaluate()`` thresholds raw logits at 0.5 on pre-normalised tiles;
``segment()`` normalises the °C frame itself and thresholds at **0.6**. Those are
different numbers for the same weights. This script always goes through
``segment()``, so a result here is directly comparable to the pinned baseline and
to what the pipeline will actually do.

Usage
-----
    # reproduce the pinned baseline on the held-out frames
    python scripts/eval_module_segmenter_vs_truth.py

    # score a retrain
    python scripts/eval_module_segmenter_vs_truth.py \
        --checkpoint ml/training/solar/thermal/checkpoints/module_segmenter-0.2.0-candidate.pt

Needs the marked frames on disk (``D:/DCIM/to_mark_rows_src``) — confidential
customer imagery per ADR-0032, never committed.
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

DATA_ROOT = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "block072_rows_v1"
CKPT_DIR = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "checkpoints"

#: Metres per degree of latitude — only used to place the fault boxes, which are
#: a diagnostic split of the same recall, never the headline number.
M_PER_DEG = 111_320.0


def _truth_mask(jpg: Path):
    """Operator ink -> filled row mask, via the ADAPTER's own functions.

    Imported rather than reimplemented on purpose: if the ink rule or the
    hole-filling drifts between the corpus builder and the scorer, the model gets
    measured against a different ground truth than it was trained on and the
    difference shows up as a model result.
    """
    from PIL import Image

    import adapt_block072_rows_to_npz as adapter  # noqa: E402

    rgb = np.asarray(Image.open(jpg).convert("RGB"), dtype=np.int16)
    ink = adapter._ink(rgb)
    if ink.sum() < 120:
        return None, None
    mask = adapter._fill_outlines(ink).astype(bool)
    if mask.sum() < 500:
        return None, None
    return mask, ink


def _ground_to_px(pose, tlat, tlon, w, h):
    """Place a lat/lon on the frame through its own pose. Diagnostic only."""
    la, lo, agl, yaw = pose
    if None in (la, lo, agl, yaw):
        return None
    focal = (w / 2.0) / math.tan(math.radians(73.0) / 2.0)
    gsd = agl / focal
    e = (tlon - lo) * M_PER_DEG * math.cos(math.radians(la))
    n = (tlat - la) * M_PER_DEG
    r = math.radians(yaw)
    return (w / 2.0 + (e * math.cos(r) - n * math.sin(r)) / gsd,
            h / 2.0 - (e * math.sin(r) + n * math.cos(r)) / gsd)


def _pose_of(jpg: Path):
    from thermography.extract.solar.rjpeg import read_exif

    ex = read_exif(jpg)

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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", type=Path, default=None,
                    help="checkpoint to score; default = the served candidate")
    ap.add_argument("--marked-dir", type=Path, default=Path("D:/DCIM/to_mark_rows_src"))
    ap.add_argument("--faults-csv", type=Path,
                    default=Path("D:/DCIM/to_mark/marked_measurements.csv"))
    ap.add_argument("--manifest", type=Path, default=DATA_ROOT / "MANIFEST.json")
    ap.add_argument("--frames", choices=("val", "train", "all"), default="val",
                    help="which frames to score. Default val — the ONLY honest "
                         "bar once these frames became training data.")
    ap.add_argument("--threshold", type=float, default=0.6,
                    help="segment() decision threshold; default matches the served default")
    ap.add_argument("--json-out", type=Path, default=None)
    a = ap.parse_args()

    logging.disable(logging.WARNING)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    from datetime import datetime, timezone

    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams, extract_frame
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter

    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    val_frames = set(manifest["split"]["val_frames"])

    frames = sorted(a.marked_dir.glob("*.JPG"))
    if a.frames == "val":
        frames = [p for p in frames if p.stem in val_frames]
    elif a.frames == "train":
        frames = [p for p in frames if p.stem not in val_frames]
    if not frames:
        raise SystemExit(f"no frames selected from {a.marked_dir} for --frames {a.frames}")

    ckpt = a.checkpoint
    seg = ModuleSegmenter.from_pretrained(str(ckpt) if ckpt else None)

    # Ambient/calibration are the flight's own, and identical to the adapter's —
    # the segmenter normalises them away, but extract_frame requires them.
    ambient = SolarAmbient(air_temp_c=33.9, rh_percent=25.0, irradiance_w_per_m2=1012.0)
    calib = SolarCalibration(
        emissivity=0.88, reflected_apparent_temp_c=33.9,
        sensor_calibration_id="operator-labelled-block072",
        calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc),
        camera_model="M3T")
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)

    faults_by_frame: dict[str, list] = {}
    if a.faults_csv.exists():
        for r in csv.DictReader(open(a.faults_csv, encoding="utf-8")):
            if r["class"] != "reflection":
                faults_by_frame.setdefault(r["frame"], []).append(r)

    rows = []
    agg = {"inter": 0, "union": 0, "truth": 0, "pred": 0}
    fault_hit = [0, 0]
    clean_hit = [0, 0]

    print(f"scoring {len(frames)} '{a.frames}' frames "
          f"through segment(threshold={a.threshold})")
    print(f"checkpoint: {ckpt or 'served default (' + ModuleSegmenter.__module__ + ')'}\n")

    for p in frames:
        truth, ink = _truth_mask(p)
        if truth is None:
            print(f"  {p.name}: unusable outline, skipped")
            continue
        ex = next(iter(extract_frame(image_paths=[p], ambient=ambient, calibration=calib,
                                     tenant_id="tnv", site_id="permian",
                                     mission_id="block072", params=params)))
        arr = np.asarray(ex.data, dtype=np.float32)
        h, w = arr.shape
        pred = np.asarray(seg.segment(arr, threshold=a.threshold)).astype(bool)
        if pred.shape != truth.shape:
            from PIL import Image
            truth = np.asarray(
                Image.fromarray(truth.astype(np.uint8) * 255).resize((w, h), Image.NEAREST)
            ) > 127

        inter = int((pred & truth).sum())
        union = int((pred | truth).sum())
        agg["inter"] += inter
        agg["union"] += union
        agg["truth"] += int(truth.sum())
        agg["pred"] += int(pred.sum())

        # Diagnostic split: does it still fail specifically where a fault is?
        fmask = np.zeros_like(truth)
        pose = _pose_of(p)
        for r in faults_by_frame.get(p.name, []):
            uv = _ground_to_px(pose, float(r["lat"]), float(r["lon"]), w, h)
            if uv is None:
                continue
            u, v = uv
            gsd = ex.gsd_m_per_px or 0.033
            half = max(float(r["w_m"]), float(r["h_m"])) / 2.0 / gsd
            x0, y0 = int(max(0, u - half)), int(max(0, v - half))
            x1, y1 = int(min(w, u + half)), int(min(h, v + half))
            if x1 > x0 and y1 > y0:
                fmask[y0:y1, x0:x1] = True
        tf, tc = truth & fmask, truth & ~fmask
        fault_hit[0] += int((pred & tf).sum())
        fault_hit[1] += int(tf.sum())
        clean_hit[0] += int((pred & tc).sum())
        clean_hit[1] += int(tc.sum())

        rows.append({
            "frame": p.name,
            "truth_px": int(truth.sum()), "pred_px": int(pred.sum()),
            "iou": round(inter / max(union, 1), 3),
            "recall": round(inter / max(int(truth.sum()), 1), 3),
            "precision": round(inter / max(int(pred.sum()), 1), 3),
        })
        print(f"  {p.name}: IoU {rows[-1]['iou']:.3f}  recall {rows[-1]['recall']:.3f}  "
              f"precision {rows[-1]['precision']:.3f}", flush=True)

    if not rows:
        raise SystemExit("no frame produced a usable comparison")

    iou = agg["inter"] / max(agg["union"], 1)
    recall = agg["inter"] / max(agg["truth"], 1)
    precision = agg["inter"] / max(agg["pred"], 1)
    per_frame = sorted(r["recall"] for r in rows)

    print("\n" + "=" * 64)
    print(f"{len(rows)} frames ({a.frames})   threshold {a.threshold}")
    print("=" * 64)
    print(f"  IoU        {iou:.3f}")
    print(f"  RECALL     {recall:.3f}   <- fraction of real panel area found")
    print(f"  PRECISION  {precision:.3f}   <- fraction of predicted area that is panel")
    print(f"  per-frame recall  min {per_frame[0]:.2f} / med "
          f"{per_frame[len(per_frame) // 2]:.2f} / max {per_frame[-1]:.2f}")
    if fault_hit[1] and clean_hit[1]:
        rf, rc = fault_hit[0] / fault_hit[1], clean_hit[0] / clean_hit[1]
        print(f"  recall INSIDE marked faults  {rf:.3f}  ({fault_hit[1]} px of truth)")
        print(f"  recall elsewhere             {rc:.3f}  ({clean_hit[1]} px of truth)")
        print(f"  -> at a fault it finds {100 * rf / max(rc, 1e-9):.0f}% as much panel")

    bar = manifest.get("baseline_to_beat", {})
    ref = bar.get("VAL_ONLY_the_actual_bar") if a.frames == "val" else None
    if ref:
        print(f"\n  BAR ({bar.get('model')}, val-only): "
              f"IoU {ref['iou']:.3f} / recall {ref['recall']:.3f} / "
              f"precision {ref['precision']:.3f}")
        d_iou, d_rec = iou - ref["iou"], recall - ref["recall"]
        print(f"  DELTA: IoU {d_iou:+.3f}   recall {d_rec:+.3f}   "
              f"precision {precision - ref['precision']:+.3f}")
        print(f"  VERDICT: {'BEATS the bar' if (d_iou > 0 and d_rec > 0) else 'does NOT beat the bar on both'}")

    result = {
        "checkpoint": str(ckpt) if ckpt else "served_default",
        "frames": a.frames, "n_frames": len(rows), "threshold": a.threshold,
        "iou": round(iou, 4), "recall": round(recall, 4),
        "precision": round(precision, 4),
        "per_frame_recall_min_med_max": [per_frame[0],
                                         per_frame[len(per_frame) // 2],
                                         per_frame[-1]],
        "recall_inside_marked_faults": (round(fault_hit[0] / fault_hit[1], 4)
                                        if fault_hit[1] else None),
        "recall_elsewhere": (round(clean_hit[0] / clean_hit[1], 4)
                             if clean_hit[1] else None),
        "per_frame": rows,
    }
    if a.json_out:
        a.json_out.parent.mkdir(parents=True, exist_ok=True)
        a.json_out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"\nwrote {a.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
