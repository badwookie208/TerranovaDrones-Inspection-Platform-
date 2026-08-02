"""Adapt operator-drawn panel-row outlines on block 072 into a segmenter corpus.

Companion to ``adapt_permian_modules_to_npz.py``, which consumes labelme JSON.
This one consumes MAGENTA INK drawn straight onto the ``_T.JPG`` frames, because
that is the only colour with zero natural pixels on a false-colour DJI preview
(measured over 40 frames: green matches 28-51% of a frame, yellow 13-26%, cyan
6-7%, magenta 0). The ink lives only in the JPEG preview -- the radiometric APP
segments survive an editor round-trip, verified identical on 6 frames -- so image
and mask can both come from the marked file.

WHY THIS CORPUS EXISTS
----------------------
``permian_modules_v1`` is 40 labelled frames of which **0 contain a module more
than 8 sigma above its neighbours** (strongest anywhere: 6.1), and **33 of 40 are
JANUARY** while production flies July. Scored against these 33 operator-labelled
July frames the shipped segmenter gets **recall 0.623 / IoU 0.559**, and inside
operator-marked faults recall falls to **0.386 vs 0.671 elsewhere**. It fails
where a fault disrupts the row's texture, because it has never seen one.

SPLIT
-----
Whole frames, stratified by the FAULT CLASSES the frame contains (owner's call).
Whole-frame holdout because tiles from one frame share ground, sun and row
geometry -- a random pixel or patch split would leak. Stratified by class so val
cannot come out all-hotspot and measure nothing.

⚠️ These frames are TRAINING data now. Scoring a retrained model on them is
circular; that is what made the DJI Terra work worthless. The honest bar is to
beat recall 0.623 / IoU 0.559 on the val frames, which the model never sees.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

#: Per-frame p1-p99, identical to adapt_permian_modules_to_npz._PCTL and to
#: module_segmenter.NORM_PCTL. Three copies of one constant is the standing
#: train/serve hazard #413 was about; they must not drift.
_PCTL = (1.0, 99.0)
_VAL_FRAC = 0.25
SEED = 42
_LABEL = "panel_row"

#: The operator's ink. Same rule as the mark parsers.
_MAGENTA = dict(r_min=110, b_min=110, rg_gap=55, bg_gap=55)


def _ink(rgb: np.ndarray) -> np.ndarray:
    R, G, B = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    return ((R > _MAGENTA["r_min"]) & (B > _MAGENTA["b_min"])
            & (R - G > _MAGENTA["rg_gap"]) & (B - G > _MAGENTA["bg_gap"]))


def _fill_outlines(ink: np.ndarray) -> np.ndarray:
    """Hand-drawn outlines -> filled row mask.

    Closing first: a drawn loop is rarely watertight, and an open loop floods the
    whole frame when filled. The ink itself is then removed -- it covers real
    pixels, and training the model to predict "panel" on a pen stroke would teach
    it the wrong feature.
    """
    from scipy.ndimage import binary_closing, binary_fill_holes

    filled = binary_fill_holes(binary_closing(ink, np.ones((5, 5), bool)))
    return (filled & ~ink).astype(np.uint8)


def _normalise(d: np.ndarray) -> np.ndarray:
    lo = float(np.percentile(d, _PCTL[0]))
    hi = float(np.percentile(d, _PCTL[1]))
    if hi - lo < 1e-6:
        return np.zeros_like(d, dtype=np.float32)
    return np.clip((d - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--marked-dir", type=Path,
                    default=Path("D:/DCIM/to_mark_rows_src"))
    ap.add_argument("--faults-csv", type=Path,
                    default=Path("D:/DCIM/to_mark/marked_measurements.csv"))
    ap.add_argument("--out-dir", type=Path,
                    default=REPO / "ml/training/solar/thermal/data/block072_rows_v1")
    a = ap.parse_args()

    from PIL import Image
    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams, extract_frame

    ambient = SolarAmbient(air_temp_c=33.9, rh_percent=25.0,
                           irradiance_w_per_m2=1012.0)
    calib = SolarCalibration(
        emissivity=0.88, reflected_apparent_temp_c=33.9,
        sensor_calibration_id="operator-labelled-block072",
        calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc),
        camera_model="M3T")
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)

    classes_by_frame: dict[str, set[str]] = defaultdict(set)
    if a.faults_csv.exists():
        for r in csv.DictReader(open(a.faults_csv, encoding="utf-8")):
            classes_by_frame[r["frame"]].add(r["class"])

    recs = []
    for p in sorted(a.marked_dir.glob("*.JPG")):
        rgb = np.asarray(Image.open(p).convert("RGB"), dtype=np.int16)
        ink = _ink(rgb)
        if ink.sum() < 120:
            print(f"  {p.name}: no ink, skipped")
            continue
        mask = _fill_outlines(ink)
        if mask.sum() < 500:
            print(f"  {p.name}: outline did not fill ({int(mask.sum())} px) — "
                  f"open shape, skipped rather than guessed")
            continue
        try:
            ex = next(iter(extract_frame(image_paths=[p], ambient=ambient,
                                         calibration=calib, tenant_id="tnv",
                                         site_id="permian", mission_id="block072",
                                         params=params)))
        except Exception as e:
            print(f"  {p.name}: extract failed ({e}), skipped")
            continue
        celsius = np.asarray(ex.data, dtype=np.float32)
        if mask.shape != celsius.shape:
            m = Image.fromarray(mask * 255).resize(
                (celsius.shape[1], celsius.shape[0]), Image.NEAREST)
            mask = (np.asarray(m) > 127).astype(np.uint8)
        stratum = tuple(sorted(classes_by_frame.get(p.name, {"unlabelled"})))
        recs.append({
            "fid": p.stem, "image": _normalise(celsius), "mask": mask,
            "stratum": stratum,
            "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "coverage": float(mask.mean()),
        })
        print(f"  {p.name}: rows cover {100*mask.mean():.1f}% of frame  "
              f"classes {'+'.join(stratum)}")

    if not recs:
        raise SystemExit("no usable labelled frames")

    strata: dict[tuple, list] = defaultdict(list)
    for r in recs:
        strata[r["stratum"]].append(r)
    rng = np.random.default_rng(SEED)
    train, val = [], []
    print("\nstratified whole-frame split:")
    for key, items in sorted(strata.items(), key=lambda kv: str(kv[0])):
        idx = rng.permutation(len(items))
        n_val = max(1, int(round(len(items) * _VAL_FRAC))) if len(items) > 1 else 0
        for j, i in enumerate(idx):
            (val if j < n_val else train).append(items[i])
        print(f"  {'+'.join(key):<34} {len(items):>3} -> val {n_val}")

    for split, items in (("train", train), ("val", val)):
        d = a.out_dir / split
        d.mkdir(parents=True, exist_ok=True)
        for r in items:
            np.savez_compressed(d / f"tile_{r['fid']}.npz",
                                image=r["image"], mask=r["mask"])
        print(f"{split}: {len(items)} tiles -> {d}")

    manifest = {
        "adapter_version": 1,
        "seed": SEED,
        "tile_hw": list(recs[0]["image"].shape),
        "n_train": len(train), "n_val": len(val),
        "label_unit": _LABEL,
        "classes": {"0": "not_panel", "1": "panel_row"},
        "split": {
            "policy": "whole-frame, stratified by fault classes present",
            "why": "tiles from one frame share ground, sun and row geometry, so "
                   "a patch or pixel split leaks; stratified so val cannot come "
                   "out all one fault class",
            "val_frames": sorted(r["fid"] for r in val),
        },
        "normalisation": {
            "method": "per_frame_percentile", "percentiles": list(_PCTL),
            "note": "identical to permian_modules_v1 and to "
                    "module_segmenter.NORM_PCTL; these three must not drift "
                    "(train/serve mismatch, see #413)",
        },
        "labels": {
            "tool": "magenta ink drawn on the _T.JPG preview",
            "why_magenta": "only colour with zero natural pixels on a "
                           "false-colour DJI preview (measured over 40 frames)",
            "radiometry": "unaffected; the ink is in the JPEG preview and the "
                          "thermal APP segments survive an editor round-trip "
                          "(verified identical on 6 frames)",
            "labeller": "platform owner (single labeller; no inter-rater agreement)",
        },
        "baseline_to_beat": {
            "model": "module_segmenter-0.1.0-candidate",
            "measured_on": "these 33 frames, before any of them were training data",
            "iou": 0.559, "recall": 0.623, "precision": 0.846,
            "recall_inside_marked_faults": 0.386,
            "recall_elsewhere": 0.671,
            "warning": "scoring a retrained model on the TRAIN frames is "
                       "circular; compare on val only",
        },
        "source": {
            "name": "2W Permian Solar Project (Orsted), Andrews County TX",
            "block": "072", "flight_date": "2026-07-31",
            "why_these_frames": "they contain operator-confirmed faults and are "
                                "the frames the shipped segmenter gets wrong; "
                                "permian_modules_v1 is 83% January and has no "
                                "module above 6.1 sigma",
            "sha256": {r["fid"]: r["sha256"] for r in recs},
        },
        "confidentiality": "Derived from confidential customer imagery (ADR-0032). "
                           "Tiles are NEVER committed; rebuild from the marked "
                           "frames + this adapter + seed.",
    }
    (a.out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2),
                                             encoding="utf-8")
    print(f"\nwrote MANIFEST.json -> {a.out_dir}")
    print(f"val frames held out: {manifest['split']['val_frames']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
