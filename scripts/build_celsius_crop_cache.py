"""Regenerate the real-°C module crops the artifact-rejector trainer needs.

    python scripts/build_celsius_crop_cache.py <site_dir> <out_dir>
    python scripts/build_celsius_crop_cache.py <site_dir> <out_dir> --limit 50

Writes ``<out_dir>/<detection_id>.npy`` (float32 °C) plus
``<out_dir>/frame_panel_median.json`` — the two inputs
``ml/training/solar/thermal/train_artifact_rejector.py`` takes.

🔴 THE REPO HAD NO GENERATOR FOR THIS. The existing 1,425-crop cache was built
ad-hoc in a workbench outside the repo, which meant the rejector's training
input could not be reproduced from the repo alone — and when a detect re-run
minted fresh `detection_id`s on 2026-09-01, the cache joined **0 of 9,131** live
detections while still joining 1,275 of the old ones. A corpus you cannot
regenerate is a corpus with an expiry date nobody wrote down.

⚠️ RESOLVES THE FRAME BY ``source_frame_name``, NEVER BY
``extraction_provenance.raw_paths``. The workbench generator used raw_paths, and
that field was a RUN-LEVEL CONSTANT until #767 — every uniform detection in a
run carried the first frame's path, so a crop cut that way came from an image
the detection had nothing to do with. `source_frame_name` is per-detection and
was always correct. (The rejector's corpus is hotspot-head, whose raw_paths
happened to be right, so the existing cache is not known-bad — but it was right
by luck.)

⛔ Thumbnails are NOT a substitute and this must not be "optimised" into reading
them: their per-crop p2–p98 stretch makes p99/p100 constant across crops and
turns every percentile feature into a within-crop position rather than a
temperature.

⚠️ Output is confidential customer imagery (ADR-0032). Write it OUTSIDE the
repo; the script refuses a destination inside it.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[1]
# Running `python scripts/x.py` puts scripts/ on sys.path, not the repo root.
sys.path.insert(0, str(REPO))


def _frames_dir(site_dir: Path) -> Path:
    import tomllib
    cfg = tomllib.load(open(site_dir / "site.toml", "rb"))
    d = ((cfg.get("detect") or {}).get("rjpeg_frame") or {}).get("frames_dir")
    if not d:
        raise SystemExit("no [detect.rjpeg_frame].frames_dir in site.toml")
    p = Path(d)
    if not p.is_absolute():
        p = site_dir / p
    if not p.is_dir():
        raise SystemExit(
            f"frames_dir does not exist: {p}\n"
            "Usually a stale drive letter -- an SD card mounts as D: in the "
            "field and the archive lives elsewhere. Same failure as #766.")
    return p


def build(site_dir: Path, out_dir: Path, limit: int | None = None) -> dict:
    import numpy as np
    from thermography.extract.solar.rjpeg import extract_frame
    from tnv.detect import (_build_ambient, _build_calibration,
                            _gsd_calibration_from_cfg)
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams
    import tomllib

    cfg = tomllib.load(open(site_dir / "site.toml", "rb"))
    dcfg = cfg.get("detect", {}) or {}
    ambient = _build_ambient(cfg, dcfg)
    calib = _build_calibration(cfg, dcfg, site_dir)
    params = RJPEGExtractionParams(
        rtk_gate_bypass=True, skip_bad_exif=True,
        gsd_calibration=_gsd_calibration_from_cfg(cfg))
    frames = _frames_dir(site_dir)

    dets = json.loads((site_dir / "analysis" / "solar_detections.json")
                      .read_text(encoding="utf-8"))
    # 🔑 Group by the detection's OWN frame. One extraction per frame, not per
    # detection -- 9,131 detections over ~1,300 frames.
    by_frame: dict = {}
    skipped_no_frame = 0
    for d in dets:
        name = d.get("source_frame_name")
        if not name:
            skipped_no_frame += 1
            continue
        by_frame.setdefault(name, []).append(d)

    out_dir.mkdir(parents=True, exist_ok=True)
    stat = {"detections": len(dets), "frames": len(by_frame),
            "written": 0, "frame_unreadable": 0, "no_geometry": 0,
            "empty_crop": 0, "skipped_no_frame_name": skipped_no_frame}
    panel_median: dict = {}

    names = sorted(by_frame)
    if limit:
        names = names[:limit]
    for i, name in enumerate(names, 1):
        path = frames / name
        try:
            ex = next(iter(extract_frame(
                image_paths=[path], ambient=ambient, calibration=calib,
                tenant_id="cropcache", site_id="cropcache",
                mission_id="cropcache", params=params)))
            arr = np.asarray(ex.data, dtype=np.float32)
        except Exception:
            stat["frame_unreadable"] += len(by_frame[name])
            continue

        # ⚠️ THE PANEL MEDIAN, NOT THE MEDIAN OF MODULE BASELINES. The trainer's
        # docstring is explicit: the obvious substitute differs by mean -0.29 K
        # with sd 0.94 K against a feature whose entire signal is a 1.4 K gap.
        # Segment here, the same way detect does.
        try:
            from ml.inference.solar.thermal.models.module_segmenter import (
                ModuleSegmenter)
            seg = _SEG[0] or ModuleSegmenter.from_pretrained(None)
            _SEG[0] = seg
            mask = np.asarray(seg.segment(arr)).astype(bool)
            panel_median[name] = (float(np.median(arr[mask]))
                                  if mask.any() else None)
        except Exception:
            panel_median[name] = None

        for d in by_frame[name]:
            box = d.get("defect_bbox_crop_px")
            if not box or len(box) != 4:
                stat["no_geometry"] += 1
                continue
            x0, y0, x1, y1 = (int(round(v)) for v in box)
            x0, y0 = max(0, x0), max(0, y0)
            x1 = min(arr.shape[1], x1)
            y1 = min(arr.shape[0], y1)
            if x1 <= x0 or y1 <= y0:
                stat["empty_crop"] += 1
                continue
            np.save(out_dir / f"{d['detection_id']}.npy", arr[y0:y1, x0:x1])
            stat["written"] += 1
        if i % 100 == 0:
            print(f"  [{i}/{len(names)}] written={stat['written']}", flush=True)

    (out_dir / "frame_panel_median.json").write_text(
        json.dumps(panel_median, indent=2), encoding="utf-8")
    stat["panel_medians"] = sum(1 for v in panel_median.values() if v is not None)
    stat["panel_medians_null"] = sum(1 for v in panel_median.values() if v is None)
    return stat


_SEG = [None]


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("site_dir", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--limit", type=int, default=None,
                    help="only the first N frames -- for a smoke test")
    a = ap.parse_args()
    out = a.out_dir.resolve()
    if REPO in out.parents or out == REPO:
        raise SystemExit(
            f"refusing to write inside the repo: {out}\n"
            "These arrays are confidential customer imagery (ADR-0032).")
    print(json.dumps(build(a.site_dir.resolve(), out, a.limit), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
