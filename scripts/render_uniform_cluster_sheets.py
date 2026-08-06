"""See a dead LBD as the sequence of frames it actually is.

The problem this solves is geometric, not algorithmic. A dead LBD covers ~100 x 45 m;
a thermal frame at 22.9 m AGL covers **21 x 17 m**. So **no single frame can ever
contain the fault**. Marking frame by frame, the operator sees fragments — a few warm
modules here, a few more thirty seconds later — with nothing on screen to say they are
one outage, and a filename that carries a timestamp rather than a place.

The detector already does the grouping: ``uniform_anomaly`` pools every module
observation across the WHOLE flight, links them within ``DEFAULT_LINK_M`` on the
ground, and reports a group only when it covers ``DEFAULT_MIN_MODULES`` DISTINCT
modules. What has been missing is a way to LOOK at that group.

So this renders, per reported anomaly, the frames that observed it **in capture
order**, each with that anomaly's own modules outlined — the consecutive photos the
operator asked for. The extent, the distinct-module count and the frame span are
printed on the sheet, because they are the quantities that separate "one big outage"
from "several separate strings".

⚠️ TOPOLOGY IS NOT INFERRED. The sheet reports extent in metres and DISTINCT modules,
never "one LBD" or "a full string", unless the site supplies ``modules_per_string`` /
``strings_per_lbd``. Calling a 70-module footprint an LBD without those numbers is the
over-claim #489 removed: no run length justifies a topology claim by itself. With the
two integers present, the header adds the interpretation and shows its arithmetic.

⚠️ ADR-0032: the sheets contain confidential customer imagery. They are written to the
OUTPUT DIRECTORY YOU PASS (default: beside the frames, on the external drive) and must
never be committed.

Usage
-----
    python scripts/render_uniform_cluster_sheets.py \\
        --frames-dir "D:/DCIM/DJI_202607311333_003_072b" \\
        --out-dir    "D:/DCIM/block072_cluster_sheets" \\
        [--site sites/permian-block072-2026-07-31]   # for topology, if configured
"""
from __future__ import annotations

import argparse
import logging
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import numpy as np

logger = logging.getLogger("cluster_sheets")

#: Tiles per sheet. A dead LBD can be observed in dozens of frames; showing every one
#: makes a sheet nothing fits on. When frames are dropped the header SAYS SO and says
#: how many — a silently truncated sheet reads as "this is the whole outage".
MAX_TILES = 12

#: Rendered tile size. 640x512 frames scaled to fit; big enough that a module box is
#: legible, small enough that 12 fit on one sheet.
TILE_W, TILE_H = 480, 384

_HEADER_H = 96
_LABEL_H = 22


#: Display window, in Kelvin RELATIVE TO THE FRAME'S PANEL MEDIAN.
#: The fault classes on this sheet run +4 to +9 K above their neighbours, so the
#: window is set to make that range fill the greyscale.
PANEL_WINDOW_LO_K, PANEL_WINDOW_HI_K = -3.0, 10.0


def _frame_to_grey(temp_c: np.ndarray, panel_median_c: "float | None" = None
                   ) -> np.ndarray:
    """°C -> 8-bit WHITE-HOT, stretched around the PANEL population.

    🔴 Why not a whole-frame p2-p98 stretch (what this did first, and it was wrong):
    the frame is mostly West Texas caliche running 15-25 K hotter than a module, so a
    full-frame stretch spends almost the entire greyscale on ground and compresses
    every panel into a narrow grey band. A +6 K outage then looks **identical to its
    healthy neighbour** — the sheet showed where the detector said the fault was and
    gave the operator no way to see whether it was right. Same failure family as the
    adjudication cards that came back 11/11 "can't tell": no visible reference.

    Anchoring on the panel median and windowing -3..+10 K puts the module-to-module
    comparison — the only comparison that matters for a uniform fault — across the
    full range. Ground clips to white, which is honest: it is off-scale hot, and a
    clipped background makes the rows read as rows.

    Falls back to the old whole-frame stretch when no panel median is available (an
    all-ground frame), rather than dividing by a number that does not exist.
    """
    arr = np.asarray(temp_c, dtype=np.float32)
    if panel_median_c is not None and np.isfinite(panel_median_c):
        lo = float(panel_median_c) + PANEL_WINDOW_LO_K
        hi = float(panel_median_c) + PANEL_WINDOW_HI_K
    else:
        lo, hi = np.percentile(arr, 2), np.percentile(arr, 98)
    if not np.isfinite(lo) or not np.isfinite(hi) or hi - lo < 1e-6:
        lo, hi = float(arr.min()), float(arr.max() or lo + 1.0)
    norm = np.clip((arr - lo) / (hi - lo + 1e-9), 0.0, 1.0)
    return (norm * 255).astype(np.uint8)


def rolling_panel_baseline(observations, n_frames: int) -> list:
    """Per-frame HEALTHY panel level, from a rolling window over neighbouring frames.

    🔴 Why not the frame's OWN panel median (what this did second, and it was also
    wrong): on the frames that matter the outage fills most of the panel area, so it
    drags that frame's median up to meet itself and the fault cancels. That is the
    failure ``uniform_anomaly`` exists to avoid — *any fault larger than your
    normalisation window is invisible to that normalisation* — and a display anchored
    on a single frame reproduces it exactly. A 70-module outage rendered as flat grey
    while the header said +6.4 K.

    So the display uses the SAME reference the detector does: each frame's panel
    median, smoothed over ``rolling_baseline``'s ±window of neighbours in capture
    order. Sun drift is smooth in time and survives the smoothing; a fault is
    localised in space and does not.

    Returns one baseline per ``frame_order``; ``None`` where a frame had no modules.
    """
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_BASELINE_WINDOW, rolling_baseline,
    )

    per_frame: dict[int, list[float]] = {}
    for m in observations:
        per_frame.setdefault(m.frame_order, []).append(float(m.median_temp_c))

    # A frame with no modules inherits the global level rather than a zero, which
    # would drag the rolling median down through its neighbours.
    known = [float(np.median(v)) for v in per_frame.values() if v]
    fallback = float(np.median(known)) if known else 0.0
    medians = [float(np.median(per_frame[i])) if per_frame.get(i) else fallback
               for i in range(n_frames)]
    return rolling_baseline(medians, window=DEFAULT_BASELINE_WINDOW)


def _load_topology(site_dir: "Path | None") -> dict:
    """``modules_per_string`` / ``strings_per_lbd`` from site.toml, if supplied.

    Absent is the normal case and is reported as absent — never guessed.
    """
    if site_dir is None:
        return {}
    p = Path(site_dir) / "site.toml"
    if not p.is_file():
        return {}
    import tomllib

    doc = tomllib.loads(p.read_text(encoding="utf-8"))
    site = doc.get("site", {})
    out = {}
    for k in ("modules_per_string", "strings_per_lbd"):
        v = site.get(k)
        if isinstance(v, int) and v > 0:
            out[k] = v
    return out


def _interpret(n_modules: int, topo: dict) -> str:
    """Turn a module count into electrical units — ONLY with the numbers to do it."""
    mps = topo.get("modules_per_string")
    if not mps:
        return "topology not supplied (site.toml modules_per_string) — no string/LBD claim"
    strings = n_modules / mps
    spl = topo.get("strings_per_lbd")
    txt = f"{strings:.1f} string(s) at {mps} modules/string"
    if spl:
        txt += f"  =  {strings / spl:.2f} LBD(s) at {spl} strings/LBD"
    return txt


def _draw_sheet(cv2, tiles: list[dict], header: list[str], out_path: Path) -> None:
    cols = min(4, max(1, len(tiles)))
    rows = math.ceil(len(tiles) / cols)
    sheet_w = cols * TILE_W
    sheet_h = _HEADER_H + rows * (TILE_H + _LABEL_H)
    sheet = np.full((sheet_h, sheet_w, 3), 18, dtype=np.uint8)

    for i, line in enumerate(header):
        cv2.putText(sheet, line, (12, 26 + i * 22), cv2.FONT_HERSHEY_SIMPLEX,
                    0.55, (235, 235, 235), 1, cv2.LINE_AA)

    for idx, t in enumerate(tiles):
        r, c = divmod(idx, cols)
        y0 = _HEADER_H + r * (TILE_H + _LABEL_H)
        x0 = c * TILE_W
        img = cv2.resize(t["img"], (TILE_W, TILE_H), interpolation=cv2.INTER_AREA)
        sheet[y0:y0 + TILE_H, x0:x0 + TILE_W] = img
        cv2.putText(sheet, t["label"], (x0 + 8, y0 + TILE_H + 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 220, 255), 1, cv2.LINE_AA)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), sheet)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--frames-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--site", type=Path, default=None,
                    help="site dir, for modules_per_string / strings_per_lbd")
    ap.add_argument("--excess-k", type=float, default=None,
                    help="override uniform_anomaly.DEFAULT_EXCESS_K")
    ap.add_argument("--max-tiles", type=int, default=MAX_TILES)
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")

    import cv2

    from ml.eval.solar.thermal.gold_set_pixel_eval import _extract_and_crop
    from ml.eval.solar.thermal.uniform_gold_set_eval import collect_observations
    from ml.inference.solar.thermal.uniform_anomaly import (
        DEFAULT_EXCESS_K, find_uniform_anomalies,
    )

    frames = sorted(a.frames_dir.glob("*_T.JPG"))
    if not frames:
        print(f"no _T.JPG frames under {a.frames_dir}", file=sys.stderr)
        return 2
    topo = _load_topology(a.site)
    excess_k = a.excess_k if a.excess_k is not None else DEFAULT_EXCESS_K

    print(f"reading {len(frames)} frames (the whole flight — a cluster only exists "
          f"across frames)…")
    observations, frame_medians, order_to_frame, _examined = collect_observations(frames)
    anomalies, summary = find_uniform_anomalies(
        observations, frame_medians, excess_k=excess_k)
    # The display anchor, computed the way the DETECTOR computes its own baseline.
    baselines = rolling_panel_baseline(observations, len(frame_medians))
    print(f"\n{len(anomalies)} outage(s) reported from {len(observations)} module "
          f"observations at excess_k={excess_k}\n")

    by_stem = {p.stem: p for p in frames}
    for n, anom in enumerate(anomalies, 1):
        # Members grouped by frame, frames kept in CAPTURE order — the sequence is
        # the whole point: it is what makes one 100 m outage legible as one thing.
        per_frame: dict[int, list] = {}
        for m in anom.modules:
            if m.pixel_box is not None:
                per_frame.setdefault(m.frame_order, []).append(m)
        orders = sorted(per_frame)
        shown, dropped = orders[:a.max_tiles], max(0, len(orders) - a.max_tiles)

        tiles = []
        for order in shown:
            stem = order_to_frame.get(order)
            path = by_stem.get(stem) if stem else None
            if path is None:
                continue
            extraction, _crops = _extract_and_crop(path)
            anchor = baselines[order] if order < len(baselines) else None
            grey = _frame_to_grey(extraction.data, anchor)
            img = cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)
            for m in per_frame[order]:
                pts = np.asarray(m.pixel_box, dtype=np.int32).reshape(-1, 1, 2)
                cv2.polylines(img, [pts], True, (0, 0, 255), 2, cv2.LINE_AA)
            tiles.append({
                "img": img,
                "label": f"{stem}   {len(per_frame[order])} module(s) of this outage",
            })

        lat, lon = anom.centroid_lat_lon
        # A BRACKET, never one number. Validated against the operator's own marks:
        # the two dead LBDs measured ~990 and ~632 modules, and the pair
        # [per-frame floor, area estimate] contained the truth on both — 62..1602
        # and 67..1079. Quoting the floor alone understates an LBD 10-16x, and the
        # floor is what the loss model multiplies today.
        ns, ew = anom.footprint_m
        lo, hi = anom.n_distinct_modules, anom.n_modules_from_area
        counts = (f"{lo}-{hi} modules   "
                  f"({lo} resolved in one frame = FLOOR; {hi} from footprint area "
                  f"= over-estimate, box includes healthy gaps)")
        header = [
            f"OUTAGE {n} of {len(anomalies)}   —   footprint {ns:.0f} x {ew:.0f} m, "
            f"extent {anom.extent_m:.0f} m, mean +{anom.mean_excess_k:.1f} K",
            counts,
            f"{_interpret(anom.n_distinct_modules, topo)}",
            f"seen in {len(orders)} frames"
            + (f"  (showing the first {len(shown)}; {dropped} MORE NOT SHOWN)"
               if dropped else "  (all shown)")
            + f"   centroid {lat:.6f}, {lon:.6f}",
            f"red = modules the detector assigned to THIS outage; frames in capture "
            f"order.  Greyscale = rolling healthy-panel baseline "
            f"{PANEL_WINDOW_LO_K:+.0f}..{PANEL_WINDOW_HI_K:+.0f} K "
            f"(ground clips white)",
        ]
        out = a.out_dir / f"outage_{n:02d}_{anom.n_distinct_modules}modules.png"
        _draw_sheet(cv2, tiles, header, out)
        print(f"  outage {n:>2}: {anom.n_distinct_modules:>3} modules, "
              f"{anom.extent_m:>5.0f} m, {len(orders):>3} frames -> {out.name}")

    print(f"\nwrote {len(anomalies)} sheet(s) to {a.out_dir}")
    print("⚠️ confidential customer imagery (ADR-0032) — do not commit these.")
    if not topo:
        print("ℹ️ no modules_per_string in site.toml, so the sheets report modules and "
              "metres only. Add it (and strings_per_lbd) to get the string/LBD reading.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
