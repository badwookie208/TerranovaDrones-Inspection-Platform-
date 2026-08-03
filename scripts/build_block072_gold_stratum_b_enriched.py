"""Build the ENRICHED stratum of the block-072 gold set — deliberately defect-rich.

Companion to ``build_block072_gold_stratum_a.py``. Scope:
``docs/scoping/gold-set-block072-2026-08-03.md``.

**This stratum is SELECTED, and that is the point.** Frames are chosen because their GPS
falls inside one of the four operator-marked fault regions, so the set is dense in real
defects and can measure **recall** with far more weight than the 36 existing marks.

⛔ **It therefore CANNOT measure precision, and must never be pooled with stratum A.**
Its fault rate is set by the selection, not by the array: reporting precision over frames
picked for containing faults would describe the picker, not the detector. Stratum A —
every 50th frame, chosen by position alone — is the only half that can carry a precision
number. Two strata, scored separately, always.

Why the frames come from ``003_072b`` and not from the region records themselves: the
regions were enumerated on flight ``002_072``, and mixing flights mixes sun angle and
tracker tilt. The regions are lat/lon boxes, so the same ground is re-selected from the
one flight everything else in this gold set uses.

Two exclusions, both load-bearing:

* **Stratum A's 41 frames are excluded.** Labelling one here would let the labeller see
  it before the blind pass, and stratum A's whole value is that it is unseen.
* **Already-marked frames are excluded** — they are labelled already, and re-marking them
  spends effort to learn nothing.

Selection within the candidates is **systematic per region** (a fixed stride through each
region's frame list), not "the ones that look worst". Region 4 is 34 x 8 m against region
2's 107 x 46 m, so proportional sampling would swamp it; an even target per region keeps
every known fault type represented.

ADR-0032: renders are derived from confidential customer imagery and are **never
committed**. Only the frame list — ids, region, sha256 — lands in the repo.

Usage
-----
    python scripts/build_block072_gold_stratum_b_enriched.py
    python scripts/build_block072_gold_stratum_b_enriched.py --target 200
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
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
RENDER_PCTL = (1.0, 99.0)

#: ~13 m, about half a frame footprint — a frame whose CENTRE is this close to a region
#: still images part of it.
REGION_PAD_DEG = 0.00012


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames-dir", type=Path,
                    default=Path("D:/DCIM/DJI_202607311333_003_072b"))
    ap.add_argument("--regions", type=Path,
                    default=REPO_ROOT / "sites/block072_fault_regions.json")
    ap.add_argument("--marks-dir", type=Path, default=Path("D:/DCIM/to_mark"))
    ap.add_argument("--stratum-a", type=Path,
                    default=GOLD_DIR / "stratum_a_frames.json")
    ap.add_argument("--render-dir", type=Path,
                    default=Path("D:/DCIM/block072_stratum_b_enriched"))
    ap.add_argument("--target", type=int, default=200)
    ap.add_argument("--out", type=Path, default=GOLD_DIR / "stratum_b_enriched_frames.json")
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()

    import logging
    logging.disable(logging.WARNING)
    import warnings
    warnings.filterwarnings("ignore")

    from PIL import Image

    from thermography.extract.solar.contract import SolarAmbient, SolarCalibration
    from thermography.extract.solar.rjpeg import (
        RJPEGExtractionParams, extract_frame, read_exif)

    regions = json.loads(a.regions.read_text(encoding="utf-8"))["regions"]
    frames = sorted(a.frames_dir.glob("*_T.JPG"))
    if not frames:
        raise SystemExit(f"no *_T.JPG in {a.frames_dir}")

    exclude = set()
    if a.stratum_a.is_file():
        exclude |= {r["frame_id"] + ".JPG"
                    for r in json.loads(a.stratum_a.read_text(encoding="utf-8"))["frames"]}
    n_excl_a = len(exclude)
    if a.marks_dir.is_dir():
        for p in a.marks_dir.glob("*_T*.png"):
            m = re.match(r"(DJI_\d+_\d+_T)[a-z]+\.png$", p.name)
            if m:
                exclude.add(m.group(1) + ".JPG")

    def gps(p):
        ex = read_exif(p)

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
                f("drone-dji:GpsLongitude", "drone-dji:Longitude"))

    by_region = defaultdict(list)
    for p in frames:
        if p.name in exclude:
            continue
        la, lo = gps(p)
        if la is None:
            continue
        # Assign to the NEAREST matching region, not the first. The regions sit as
        # close as ~7 m apart in longitude, so with the pad their boxes OVERLAP -- and
        # first-match-wins let region 2 absorb every frame near region 3, leaving that
        # region's fault type with no coverage at all in a recall-focused stratum.
        best, best_d = None, None
        for r in regions:
            if (r["lat_min"] - REGION_PAD_DEG <= la <= r["lat_max"] + REGION_PAD_DEG
                    and r["lon_min"] - REGION_PAD_DEG <= lo <= r["lon_max"] + REGION_PAD_DEG):
                d = ((la - (r["lat_min"] + r["lat_max"]) / 2.0) ** 2
                     + (lo - (r["lon_min"] + r["lon_max"]) / 2.0) ** 2)
                if best_d is None or d < best_d:
                    best, best_d = r["region"], d
        if best is not None:
            by_region[best].append(p)

    total = sum(len(v) for v in by_region.values())
    print(f"flight {a.frames_dir.name}: {len(frames)} frames")
    print(f"excluded: {n_excl_a} stratum-A (must stay unseen) + "
          f"{len(exclude) - n_excl_a} already-marked")
    print(f"candidates inside a fault region: {total}\n")

    per = max(1, a.target // max(len(by_region), 1))
    picked = []
    for rid in sorted(by_region):
        pool = by_region[rid]
        stride = max(1, len(pool) // per)
        take = pool[::stride][:per]
        picked += [(rid, p) for p in take]
        print(f"  region {rid}: {len(pool):>4} candidates -> every {stride}th -> "
              f"{len(take)} selected")
    picked = picked[:a.target]
    print(f"\nselected {len(picked)} frames")

    ambient = SolarAmbient(air_temp_c=33.9, rh_percent=25.0, irradiance_w_per_m2=1012.0)
    calib = SolarCalibration(
        emissivity=0.88, reflected_apparent_temp_c=33.9,
        sensor_calibration_id="block072-gold-stratum-b", camera_model="M3T",
        calibration_date_utc=datetime(2026, 7, 31, tzinfo=timezone.utc))
    params = RJPEGExtractionParams(rtk_gate_bypass=True, skip_bad_exif=True)
    if not a.no_render:
        a.render_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    for n, (rid, p) in enumerate(picked, 1):
        row = {"frame_id": p.stem, "fault_region": rid,
               "source_thermal_sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
        if not a.no_render:
            try:
                ex = next(iter(extract_frame(
                    image_paths=[p], ambient=ambient, calibration=calib, tenant_id="tnv",
                    site_id="permian", mission_id="block072", params=params)))
                arr = np.asarray(ex.data, dtype=np.float32)
                lo_, hi_ = (float(np.percentile(arr, RENDER_PCTL[0])),
                            float(np.percentile(arr, RENDER_PCTL[1])))
                norm = np.clip((arr - lo_) / max(hi_ - lo_, 1e-6), 0.0, 1.0)
                # Clean white-hot, NO overlay — a header in colour would be read as the
                # operator's ink by every downstream parser.
                Image.fromarray((norm * 255).astype(np.uint8), "L").convert("RGB") \
                    .save(a.render_dir / f"{p.stem}.png")
                row["render"] = f"{p.stem}.png"
            except Exception as exc:
                row["render_error"] = str(exc)[:120]
        rows.append(row)
        if n % 40 == 0:
            print(f"  rendered {n}/{len(picked)}", flush=True)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({
        "gold_set": "permian_block072_2026_07",
        "stratum": "B-enriched (SELECTED, defect-dense)",
        "purpose": "recall on real faults, with more weight than the 36 existing marks",
        "cannot_measure": ("PRECISION. The fault rate here is set by the selection, not "
                           "by the array. Never pool with stratum A."),
        "flight": a.frames_dir.name,
        "selection": ("frames whose GPS falls within an operator-marked fault region "
                      "(+~13 m), sampled systematically per region so the small regions "
                      "are not swamped by the large ones"),
        "excluded": ("stratum-A frames (they must stay unseen for the blind pass) and "
                     "already-marked frames"),
        "n_frames": len(rows),
        "by_region": {str(r): sum(1 for x in rows if x["fault_region"] == r)
                      for r in sorted({x["fault_region"] for x in rows})},
        "confidentiality": "ADR-0032. Renders never committed; ids and hashes only.",
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "frames": rows,
    }, indent=2), encoding="utf-8")
    print(f"\n{len(rows)} frames -> {a.out}")
    if not a.no_render:
        print(f"renders (uncommitted) -> {a.render_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
