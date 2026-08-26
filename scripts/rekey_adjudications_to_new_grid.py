"""Re-key adjudications onto a changed module-crop grid, by POSITION.

Run this after any change that moves module boundaries — a segmenter retrain, an
`[array].module_length_m` edit, or a change to how the pitch is derived.

⛔ **NOT NEEDED for `MODULE_CROP_DEPTH_INSET_FRAC`.** That constant changes the
crop's DEPTH only; module count and `module_key` are bit-identical across
0.12 / 0.06 / 0.00 (measured, 1,553 modules each). Choosing a layer that does not
re-key was the point — this script exists for the changes that cannot avoid it.

⚠️ Run the report FIRST and read the numbers; the blast radius depends entirely
on which change moved the grid. Do not carry a figure from a previous run: the
same script reported 57% re-keyed for one candidate change and 22% for another.

## Why the labels are not lost

A verdict is attached to a detection whose `pixel_polygon` is in **frame space**,
and a frame-space polygon does not move when the crop grid changes. So the
migration is a spatial question with a definite answer: which crop of the NEW
grid contains that polygon's centroid?

⚠️ **That check can only ever fail in the DEPTH direction.** Crops tile the row's
long axis exactly (`step = long_side / n`, centres at `start + k*step`,
`w = step`), so any centroid on the row is inside exactly one crop *by
construction*. A clean "one hit" result verifies UNAMBIGUITY, never CORRECTNESS
along the row — which is the direction that actually matters. Treat it as a
safety check on the migration, not as evidence the new grid is right.

⚠️ `module_id` is not cosmetic. It is the review queue's re-key, the training
corpus's join, and — since #727 — the key that lets an operator's verdict survive
a detect re-run. #667 measured a **0.088%** ratio change re-index 1 of 60 frames;
this change is ~140x that.

## What it does, and what it refuses to do

Rewrites `module_id` only. It changes no verdict, no verdict_class, no
rejection_reason and no decision time, and verifies that field-by-field **in
memory, before anything is written**. A backup is written first, and it refuses
to apply a PARTIAL run — one unreadable frame is enough to abort, because a file
holding two different grids with no marker of which is which is worse than a
file that was never touched. Idempotent in the sense that
re-running it against the same grid produces the same keys.

⛔ A label whose centroid lands in **no** crop, or in **more than one**, is LEFT
ALONE and counted. Guessing which module an operator meant is how a corpus
silently starts describing different modules than the ones a human looked at.

    python scripts/rekey_adjudications_to_new_grid.py <site_dir>
    python scripts/rekey_adjudications_to_new_grid.py <site_dir> --apply
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PRESERVED = ("verdict", "verdict_class", "rejection_reason", "decided_at_utc")


def _containing_crop(crops, x: float, y: float):
    """Crops of the new grid whose oriented box contains ``(x, y)``."""
    hits = []
    for c in crops:
        th = np.deg2rad(c.angle_deg)
        ux, uy = np.cos(th), np.sin(th)
        dx, dy = x - c.cx, y - c.cy
        along = dx * ux + dy * uy
        across = -dx * uy + dy * ux
        if abs(along) <= c.w / 2.0 and abs(across) <= c.h / 2.0:
            hits.append(c)
    return hits


def rekey(site_dir: Path, frames_dir: Path, apply: bool) -> dict:
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter
    from ml.inference.solar.thermal.module_crops import module_crops_from_mask
    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import (
        RJPEGExtractionParams, extract_frame)
    from tnv.detect import _module_dims_from_cfg
    from tnv.review_queue import load_adjudications, save_adjudications
    import tomllib

    cfg = tomllib.loads((site_dir / "site.toml").read_text(encoding="utf-8"))
    dims = _module_dims_from_cfg(cfg)
    adj = load_adjudications(site_dir)
    dets = {d["detection_id"]: d for d in json.loads(
        (site_dir / "analysis" / "solar_detections.json").read_text(encoding="utf-8"))}

    # 🔴 PRODUCTION's builders, not hand-rolled ones. `tnv.detect` resolves
    # emissivity through `[acquisition]` -> `[detect]` -> iec_thresholds, and
    # irradiance as the flight MINIMUM. Rolling those by hand here can produce a
    # different °C array, a different mask, and therefore a grid that detect will
    # never build — re-keying labels onto a grid that does not exist.
    from tnv.detect import _build_ambient, _build_calibration

    dcfg = cfg.get("detect", {}) or {}
    ambient = _build_ambient(cfg, dcfg)
    calib = _build_calibration(cfg, dcfg, site_dir)
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)
    seg = ModuleSegmenter.from_pretrained(None)

    by_frame: dict = {}
    for did in adj:
        d = dets.get(did)
        if d and d.get("pixel_polygon") and d.get("source_frame_name"):
            by_frame.setdefault(d["source_frame_name"], []).append(did)

    stat = {"site": site_dir.name, "verdicts": len(adj),
            "with_position": sum(len(v) for v in by_frame.values()),
            "frames": len(by_frame), "rekeyed": 0, "unchanged": 0,
            "ambiguous": 0, "outside": 0, "frame_unreadable": 0,
            "no_frame_id": 0, "applied": False}
    new_keys: dict = {}

    for n, (name, dids) in enumerate(sorted(by_frame.items()), 1):
        path = frames_dir / name
        try:
            ex = next(iter(extract_frame(
                image_paths=[path], ambient=ambient, calibration=calib,
                tenant_id="rekey", site_id="rekey", mission_id="rekey",
                params=params)))
            arr = np.asarray(ex.data, dtype=np.float32)
            mask = np.asarray(seg.segment(arr)).astype(bool)
            crops = module_crops_from_mask(
                mask, gsd_m_per_px=ex.gsd_m_per_px, module_dims=dims)
        except Exception:
            stat["frame_unreadable"] += len(dids)
            continue
        for did in dids:
            poly = np.asarray(dets[did]["pixel_polygon"], dtype=float).mean(axis=0)
            hits = _containing_crop(crops, float(poly[0]), float(poly[1]))
            if len(hits) != 1:
                stat["ambiguous" if len(hits) > 1 else "outside"] += 1
                continue
            frame_id = dets[did].get("frame_id")
            if not frame_id:
                # `detect.py` refuses to build a module_id without a frame
                # namespace, because a frame-local key collides across frames.
                # Writing the literal "None:r3m5" would create exactly that.
                stat["no_frame_id"] += 1
                continue
            key = f"{frame_id}:{hits[0].module_key}"
            if key == adj[did].get("module_id"):
                stat["unchanged"] += 1
            else:
                stat["rekeyed"] += 1
                new_keys[did] = key
        if n % 100 == 0:
            print(f"  [{n}/{len(by_frame)}] rekeyed={stat['rekeyed']} "
                  f"unchanged={stat['unchanged']}", flush=True)

    if not apply or not new_keys:
        return stat
    # 🔴 A partial run is the dangerous outcome, not the safe one. If 30% of
    # frames are unreadable — an unmounted card is enough — this would re-key the
    # other 70% and leave a file mixing OLD and NEW grid keys with nothing
    # recording which is which. It fails safe per VERDICT; it did not fail safe
    # in AGGREGATE.
    if stat["frame_unreadable"] or stat["no_frame_id"]:
        raise RuntimeError(
            f"refusing to apply: {stat['frame_unreadable']} verdict(s) on "
            f"unreadable frames and {stat['no_frame_id']} without a frame id. "
            "Applying now would leave one file holding two different grids with "
            "no marker of which verdict is on which. Fix the inputs (is the "
            "frames directory mounted?) and re-run.")

    backup = site_dir / "review_queue" / "adjudications.json.pre-grid-rekey"
    if not backup.exists():
        shutil.copy2(site_dir / "review_queue" / "adjudications.json", backup)

    snapshot = copy.deepcopy(adj)
    updated = {k: dict(v) for k, v in adj.items()}
    for did, key in new_keys.items():
        updated[did]["module_id"] = key

    # ⛔ VERIFY IN MEMORY, BEFORE ANYTHING IS WRITTEN. An earlier version of this
    # script saved first and checked afterwards, while its own docstring claimed
    # otherwise — so a failed check left the modified file on disk and exited on
    # a traceback. `raise`, not `assert`: a bare assert vanishes under `python -O`
    # and would take the whole guarantee with it.
    if set(updated) != set(snapshot):
        raise RuntimeError("the re-key added or dropped a verdict")
    for did, old in snapshot.items():
        for f in PRESERVED:
            if updated[did].get(f) != old.get(f):
                raise RuntimeError(
                    f"{did}: {f} would change {old.get(f)!r} -> "
                    f"{updated[did].get(f)!r}; refusing to write")
        extra = set(updated[did]) - set(old) - {"module_id"}
        if extra:
            raise RuntimeError(f"{did}: the re-key would add {extra}")

    save_adjudications(site_dir, updated)
    stat["applied"] = True
    stat["backup"] = str(backup)
    return stat


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("--frames-dir", type=Path, default=None)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    site = args.site_dir.resolve()
    frames = args.frames_dir
    if frames is None:
        import tomllib
        cfg = tomllib.loads((site / "site.toml").read_text(encoding="utf-8"))
        frames = Path(((cfg.get("detect", {}) or {})
                       .get("rjpeg_frame", {}) or {}).get("frames_dir", "."))
    print(json.dumps(rekey(site, Path(frames), args.apply), indent=2))
    if not args.apply:
        print("\n(report only — pass --apply to write)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
