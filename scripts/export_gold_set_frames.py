"""Export real R-JPEG frames as image pairs for hand-labelling a gold set.

Phase 1 of the gold-set arc (``docs/scoping/gold-set-arc-2026-07-15.md``). Takes a
folder of DJI thermal frames, samples every Nth, and writes a **thermal render +
its RGB pair** per sampled frame, ready to load into a polygon annotator (labelme;
see ADR-0032 for why not CVAT).

Why this exists
---------------
The in-house detector has never been measured against ground truth. The Terra
oracle it was designed to be scored against does not exist. A hand-labelled gold
set is the only remaining way to learn whether its detections are real — and a
human cannot label what they cannot see. Nothing in the repo crops real imagery
today; the only code that writes ``analysis/thumbnails/`` draws *synthetic art*
(see the landmine note in the scoping memo). This reads the real frames.

Design decisions worth knowing
------------------------------
* **No detections are drawn.** The labeller must not see the model's output before
  labelling — anchoring on it turns recall into precision. Label blind, compare after.
* **Two scaling modes, because the two jobs genuinely disagree** (``--scale``):
  * ``shared`` (default) — one fixed °C scale across the whole sample, recorded in
    the manifest. Right for **defect/gold-set labelling**, where identical hardware
    must look identical frame-to-frame or the labeller is silently biased, and where
    a polygon is only interpretable against a known scale.
  * ``per-frame`` — each frame normalised to its own p1–p99. Right for **module
    segmentation labelling**, for two reasons: it maximises structural contrast
    (which is all a row polygon needs), and it matches the per-frame-normalised
    training tiles from ADR-0032. A shared scale across seasons would crush both
    flights: July runs 22.5–53.6 °C and January −2.9–40.5 °C, so one scale spanning
    both leaves each frame using half the range.
* **Systematic sampling (every Nth), never cherry-picked.** At 80/80 overlap frames
  advance ~4.5 m, so frames ≥5 apart are spatially independent; the default of 50
  (~225 m) is comfortably clear of that and spreads the sample over the whole path.
* **Refuses to write inside the repo.** The frames are a customer's array imagery
  (confidential Ørsted data). Owner decision 2026-07-15: crops live in scratch and
  are never committed — only the resulting labels and metrics are.

Usage
-----
    python scripts/export_gold_set_frames.py \
        --frames-dir "G:/tests/7-14-2026/DCIM/DJI_202607141238_005_Create-Area-Route8" \
        --out-dir "C:/gold-set/permian-r1" \
        --every 50
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
# Same convention as the sibling eval/adapt scripts: run from anywhere.
sys.path.insert(0, str(REPO_ROOT))

#: Percentiles used to fix the shared colour scale. Hard min/max would let one
#: 59 °C outlier (we have one) flatten every panel to the same blue.
_SCALE_PCTL = (1.0, 99.0)

#: Default sampling stride. See "systematic sampling" above.
_DEFAULT_EVERY = 50

# NOTE — console output is ASCII-only on purpose. This is a Windows operator
# platform and the default console codepage is cp1252, which has no U+26A0 ("!"
# in a triangle) and no arrows. Printing one raises UnicodeEncodeError, which
# means a decorated warning CRASHES AT THE MOMENT IT FIRES — the one moment it
# had a job to do. (Degree sign U+00B0 is in cp1252 and is fine.) Locked by
# tests/test_export_gold_set_frames.py.


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _refuse_if_inside_repo(out_dir: Path) -> None:
    """Hard-stop if the output would land in the working tree.

    The renders are a customer's array imagery. This is the owner's "scratch only,
    never in the repo" decision expressed as a guard rather than a comment,
    because a comment does not survive somebody being in a hurry.
    """
    try:
        out_dir.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return  # outside the repo — good
    raise SystemExit(
        f"REFUSING to write to {out_dir}: it is inside the repository at "
        f"{REPO_ROOT}.\n"
        "These renders are confidential customer array imagery and must never be "
        "committed. Pass an --out-dir outside the repo (scratch, or an external "
        "drive). Only the resulting .gt.json labels and eval report belong in git."
    )


def _sample_frames(frames_dir: Path, every: int) -> list[Path]:
    """Every Nth thermal frame, in capture order."""
    frames = sorted(frames_dir.glob("*_T.JPG"))
    if not frames:
        raise SystemExit(f"No *_T.JPG frames found in {frames_dir}")
    return frames[::every]


def _rgb_pair_for(thermal: Path) -> Path | None:
    """The `_V` visible frame beside a `_T` thermal frame.

    DJI names the pair by index, but the two files' *timestamps* can differ by a
    second (the pair is captured sequentially), so a literal `_T`→`_V` swap of the
    filename misses. Match on the frame index instead.
    """
    parts = thermal.stem.split("_")
    if len(parts) < 4:
        return None
    index = parts[-2]
    matches = sorted(thermal.parent.glob(f"DJI_*_{index}_V.JPG"))
    return matches[0] if matches else None


def _celsius_for(frame: Path):
    """Real °C for one frame, via the production inversion path."""
    from thermography.extract.substation.thermal import _invert_dji_radiometric
    from thermography.extract.solar.rjpeg import read_exif, _per_frame_distance_m

    exif = read_exif(frame)
    distance_m, _src = _per_frame_distance_m(exif, intake_distance_m=None)
    data, _prov, _t = _invert_dji_radiometric(
        frame,
        emissivity=0.85,
        distance_m=distance_m,
        reflected_apparent_temp_c=35.0,
        rh_percent=30.0,
    )
    return data


def _render_thermal(data, vmin: float, vmax: float, out: Path) -> None:
    """Colour-map a °C array to PNG on the SHARED scale."""
    import matplotlib.cm as cm
    from PIL import Image

    norm = np.clip((data - vmin) / (vmax - vmin), 0.0, 1.0)
    # 'inferno' is perceptually uniform and monotonic in lightness — a hotspot
    # reads as a hotspot. DJI's Iron palette is prettier and not monotonic, which
    # is exactly the wrong property when a human is judging "is that hotter".
    rgba = (cm.inferno(norm) * 255).astype(np.uint8)
    Image.fromarray(rgba[..., :3]).save(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--frames-dir", required=True, type=Path, action="append",
        help="Folder of DJI frames. Repeat to sample ACROSS flights — see below.",
    )
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--every", type=int, default=_DEFAULT_EVERY)
    ap.add_argument(
        "--label-unit", choices=("affected_module", "panel_row"),
        default="affected_module",
        help="What the labeller draws, recorded in the manifest. "
             "affected_module: one polygon per DEFECTIVE module (gold set). "
             "panel_row: one polygon per PANEL ROW (module segmentation, ADR-0032) "
             "- module instances come from subdividing the row.",
    )
    ap.add_argument(
        "--scale", choices=("shared", "per-frame"), default="shared",
        help="shared: one °C scale across the sample (defect/gold-set labelling). "
             "per-frame: normalise each frame to its own p1-p99 (module-segmentation "
             "labelling; matches the ADR-0032 tile encoding).",
    )
    a = ap.parse_args()

    _refuse_if_inside_repo(a.out_dir)

    # Sampling across flights is how the corpus stops being validated at one sun
    # angle. The two Permian flights differ in season, time, tracker tilt, flight
    # heading AND absolute temperature range (a January panel is colder than July
    # ground) — which is exactly the variation a structure-based segmenter must
    # survive, and exactly what one flight cannot teach. See ADR-0032.
    frames: list[Path] = []
    records_src: dict[str, str] = {}
    for d in a.frames_dir:
        got = _sample_frames(d, a.every)
        print(f"  {d}: every {a.every}th -> {len(got)} frames")
        for g in got:
            records_src[g.stem] = str(d)
        frames.extend(got)
    print(f"sampling every {a.every}th frame -> {len(frames)} frames "
          f"across {len(a.frames_dir)} flight(s)")

    thermal_dir = a.out_dir / "thermal"
    rgb_dir = a.out_dir / "rgb"
    for d in (thermal_dir, rgb_dir):
        d.mkdir(parents=True, exist_ok=True)

    # --- pass 1: invert everything, fix ONE scale across the whole sample.
    print("pass 1/2: inverting to °C + fixing the shared colour scale...")
    celsius: dict[str, "np.ndarray"] = {}
    for i, f in enumerate(frames, 1):
        celsius[f.stem] = _celsius_for(f)
        if i % 10 == 0 or i == len(frames):
            print(f"  {i}/{len(frames)}")
    if a.scale == "shared":
        stacked = np.concatenate([v.ravel() for v in celsius.values()])
        vmin = float(np.percentile(stacked, _SCALE_PCTL[0]))
        vmax = float(np.percentile(stacked, _SCALE_PCTL[1]))
        print(f"  shared scale: {vmin:.2f} .. {vmax:.2f} °C "
              f"(p{_SCALE_PCTL[0]:g}..p{_SCALE_PCTL[1]:g} over {len(frames)} frames)")
        if (vmax - vmin) > 35.0:
            print("  WARNING: that is a very wide shared scale - are you mixing seasons? "
                  "For module-segmentation labelling use --scale per-frame; a scale "
                  "spanning two seasons leaves every frame using half the range.")
    else:
        vmin = vmax = None  # resolved per frame below
        print(f"  per-frame scale: each frame normalised to its own "
              f"p{_SCALE_PCTL[0]:g}..p{_SCALE_PCTL[1]:g}")

    # --- pass 2: render + pair + manifest.
    print("pass 2/2: rendering...")
    records = []
    missing_pairs = 0
    for f in frames:
        data = celsius[f.stem]
        if a.scale == "per-frame":
            f_vmin = float(np.percentile(data, _SCALE_PCTL[0]))
            f_vmax = float(np.percentile(data, _SCALE_PCTL[1]))
        else:
            f_vmin, f_vmax = vmin, vmax
        t_out = thermal_dir / f"{f.stem}.png"
        _render_thermal(data, f_vmin, f_vmax, t_out)

        rgb_src = _rgb_pair_for(f)
        rgb_out = None
        if rgb_src is None:
            missing_pairs += 1
        else:
            from PIL import Image
            rgb_out = rgb_dir / f"{f.stem}.rgb.jpg"
            Image.open(rgb_src).save(rgb_out, quality=92)

        records.append({
            "id": f.stem,
            "thermal_png": str(t_out.relative_to(a.out_dir)),
            "rgb_jpg": str(rgb_out.relative_to(a.out_dir)) if rgb_out else None,
            "source_thermal": str(f),
            "source_thermal_sha256": _sha256(f),
            "source_rgb": str(rgb_src) if rgb_src else None,
            "shape": [int(data.shape[0]), int(data.shape[1])],
            "temp_min_c": float(data.min()),
            "temp_max_c": float(data.max()),
            # The scale this frame was RENDERED at. A polygon is only
            # interpretable against the render it was drawn on.
            "render_vmin_c": f_vmin,
            "render_vmax_c": f_vmax,
            "source_flight": Path(records_src[f.stem]).name,
        })

    manifest = {
        "schema_version": 1,
                "every_nth": a.every,
        "n_frames": len(records),
        # The scale is recorded because the labels are only interpretable against
        # it — a polygon drawn on a differently-scaled render means something else.
        "colour_scale": {
            "mode": a.scale,
            "vmin_c": vmin, "vmax_c": vmax,   # null when mode == "per-frame"
            "percentiles": list(_SCALE_PCTL), "colormap": "inferno",
        },
        "flights": [str(d) for d in a.frames_dir],
        "coordinate_frame": "pixel",
        "label_unit": a.label_unit,
        "detections_drawn": False,
        "frames": records,
    }
    (a.out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    print(f"\nwrote {len(records)} frame pairs to {a.out_dir}")
    if missing_pairs:
        print(f"  WARNING: {missing_pairs} frames had no _V pair - thermal only")
    if a.scale == "shared":
        print("  manifest.json records the shared colour scale; the labels are only")
        print("  interpretable against it.")
    else:
        print("  manifest.json records each frame's own render scale; a polygon is")
        print("  only interpretable against the render it was drawn on.")
    print("")
    print("Next: open the thermal/ dir in labelme and label, then export.")
    if a.label_unit == "affected_module":
        print("  Unit: ONE POLYGON PER AFFECTED MODULE (not per blob).")
        print("  Do NOT look at the detector's output first - blind labelling is")
        print("  what makes recall measurable rather than only precision.")
    else:
        print("  Unit: ONE POLYGON PER PANEL ROW (~6/frame), NOT per module.")
        print("  Module instances come from subdividing each row along its long")
        print("  axis using the site plan's pitch - see ADR-0032.")
        print("  Trace the ROW, hot spots included: the mask must come from")
        print("  STRUCTURE, never temperature. The row's own shadow is COLDER than")
        print("  the panels, so 'cold = panel' is not merely risky here - it is wrong.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
