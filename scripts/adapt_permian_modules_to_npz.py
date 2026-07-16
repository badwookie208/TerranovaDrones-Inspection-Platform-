"""Adapt hand-labelled Permian panel-row masks into npz training tiles.

Phase 1 of the crop-to-module arc. Consumes the **real** labelme export produced by
`scripts/export_gold_set_frames.py` + `LABEL-ME.bat`, and emits the corpus at
``ml/training/solar/thermal/data/permian_modules_v1/{train,val}/`` + MANIFEST.json.

ADR: ``docs/adr/ADR-0032-module-segmentation-permian-corpus.md``.

Written AFTER labelling, against a real export
----------------------------------------------
ADR-0032 forbids the reverse, and this is why: on 2026-07-15 this platform found
that its entire DJI Terra ingest path had been built against a fixture the repo
itself labelled *"Synthetic Terra output fixture … a plausible DJI Terra defect
export"*. DJI Terra has no PV defect export and never did. Every test passed. This
parser was written by reading 61 real files.

What it does
------------
1. Reads the export ``manifest.json`` — it carries each frame's **original `_T.JPG`
   path** and its **SHA-256**. The tiles are built from the ORIGINAL RADIOMETRIC
   FRAME, never from the 8-bit PNG render: the render is a colour-mapped picture and
   has no temperature in it. (That distinction is the whole reason the Terra
   thermal ortho was useless.)
2. Verifies the SHA-256. A changed source frame invalidates the polygons drawn on
   its render, and silently training on a mismatched pair is unfalsifiable later.
3. Rasterises the ``panel_row`` polygons to a binary mask. Polygon coordinates are
   in the render's pixel space, which is the °C array's pixel space 1:1 (640×512,
   no resize) — so no projection, no approximation.
4. **Per-frame p1–p99 normalisation** (ADR-0032). NOT absolute °C: a January panel
   is colder than July ground, so absolute tiles teach "warm = panel", which holds
   in July and inverts in January. The mask must come from structure.
5. Emits ``{image: float32 (H,W), mask: uint8 (H,W)}`` npz, stratified train/val.

Negatives are first-class
-------------------------
A frame with **no** label JSON is a **verified negative** — the labeller looked and
there were no panels (bare desert / access road). Confirmed by the owner
2026-07-15. These get an all-zero mask and are KEPT: "this is ground, not a panel"
is precisely the lesson the current hotspot head never learned, and it is why it
fires on desert. 21 of the 61 frames are negatives.

Usage
-----
    python scripts/adapt_permian_modules_to_npz.py \
        --export-dir "C:/Users/badwo/OneDrive/Desktop/permian data/module-seg-labelling"
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

CORPUS = REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "data" / "permian_modules_v1"

#: Same seed as every other adapter in this repo.
SEED = 42

#: Normalisation percentiles. Per ADR-0032: per-frame, never absolute °C.
_PCTL = (1.0, 99.0)

#: Fraction held out for validation.
_VAL_FRAC = 0.2

_LABEL = "panel_row"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _celsius(frame: Path) -> np.ndarray:
    """Real °C from the ORIGINAL radiometric frame (never the PNG render)."""
    from thermography.extract.substation.thermal import _invert_dji_radiometric
    from thermography.extract.solar.rjpeg import read_exif, _per_frame_distance_m

    exif = read_exif(frame)
    distance_m, _ = _per_frame_distance_m(exif, intake_distance_m=None)
    data, _prov, _t = _invert_dji_radiometric(
        frame, emissivity=0.85, distance_m=distance_m,
        reflected_apparent_temp_c=35.0, rh_percent=30.0,
    )
    return data


def _normalise(d: np.ndarray) -> np.ndarray:
    """Per-frame p1–p99 -> [0,1] (ADR-0032).

    Structure, not absolute temperature. Clipping the extreme 2% is safe here
    BECAUSE we are segmenting rows, not hotspots — a clipped hot module is still
    inside its row's polygon.
    """
    lo = float(np.percentile(d, _PCTL[0]))
    hi = float(np.percentile(d, _PCTL[1]))
    if hi - lo < 1e-6:
        return np.zeros_like(d, dtype=np.float32)
    return np.clip((d - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def _rasterise(shapes: list, h: int, w: int) -> np.ndarray:
    """panel_row polygons -> binary mask. Pixel space is 1:1 with the °C array."""
    from PIL import Image, ImageDraw

    img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(img)
    for s in shapes:
        if s.get("label") != _LABEL or s.get("shape_type") != "polygon":
            continue
        pts = [(float(x), float(y)) for x, y in s["points"]]
        if len(pts) < 3:
            continue  # degenerate; the real export had none, but don't trust that
        draw.polygon(pts, fill=1)
    return np.asarray(img, dtype=np.uint8)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--export-dir", required=True, type=Path)
    ap.add_argument("--out-dir", type=Path, default=CORPUS)
    a = ap.parse_args()

    manifest = json.loads((a.export_dir / "manifest.json").read_text(encoding="utf-8"))
    labels_dir = a.export_dir / "labels"

    recs = []
    n_pos = n_neg = 0
    sha_mismatch = []
    for fr in manifest["frames"]:
        fid = fr["id"]
        src = Path(fr["source_thermal"])
        if not src.is_file():
            raise SystemExit(
                f"source frame missing: {src}\n"
                "The SD card must be mounted — tiles are built from the original "
                "radiometric frames, not from the PNG renders."
            )
        # A changed source invalidates polygons drawn on its render.
        if _sha256(src) != fr["source_thermal_sha256"]:
            sha_mismatch.append(fid)
            continue

        lj = labels_dir / f"{fid}.json"
        if lj.is_file():
            shapes = json.loads(lj.read_text(encoding="utf-8"))["shapes"]
            n_pos += 1
        else:
            shapes = []          # VERIFIED NEGATIVE — see module docstring
            n_neg += 1
        recs.append((fid, src, shapes, fr.get("source_flight", "unknown")))

    if sha_mismatch:
        raise SystemExit(
            f"SHA-256 mismatch on {len(sha_mismatch)} source frame(s): "
            f"{sha_mismatch[:5]}. The imagery changed since export, so the polygons "
            "drawn on the old renders no longer describe it. Re-export and re-label."
        )

    print(f"frames: {len(recs)}  (labelled {n_pos} / verified-negative {n_neg})")

    # Stratify by (flight, has_panels) so val spans BOTH seasons AND both classes.
    # A val split that is accidentally all-July or all-positive measures nothing.
    rng = np.random.default_rng(SEED)
    strata: dict[tuple, list] = {}
    for r in recs:
        strata.setdefault((r[3], bool(r[2])), []).append(r)

    train, val = [], []
    for key, items in sorted(strata.items(), key=lambda kv: str(kv[0])):
        idx = rng.permutation(len(items))
        n_val = max(1, int(round(len(items) * _VAL_FRAC)))
        for j, i in enumerate(idx):
            (val if j < n_val else train).append(items[i])
        print(f"  stratum {key}: {len(items)} -> val {n_val}")

    for split, items in (("train", train), ("val", val)):
        d = a.out_dir / split
        d.mkdir(parents=True, exist_ok=True)
        for fid, src, shapes, _flight in items:
            c = _celsius(src)
            h, w = c.shape
            np.savez_compressed(
                d / f"tile_{fid}.npz",
                image=_normalise(c),
                mask=_rasterise(shapes, h, w),
            )
        print(f"{split}: {len(items)} tiles -> {d}")

    tile_hw = None
    if recs:
        tile_hw = list(np.load(next((a.out_dir / 'train').glob('*.npz')))["image"].shape)

    (a.out_dir / "MANIFEST.json").write_text(json.dumps({
        "adapter_version": 1,
        "seed": SEED,
        "tile_hw": tile_hw,
        "n_train": len(train),
        "n_val": len(val),
        "n_labelled": n_pos,
        "n_verified_negative": n_neg,
        "label_unit": "panel_row",
        "classes": {"0": "not_panel", "1": "panel_row"},
        "normalisation": {
            "method": "per_frame_percentile",
            "percentiles": list(_PCTL),
            "note": (
                "Per-frame, NOT absolute °C. A January panel is colder than July "
                "ground (scene means 22.4 vs 40.3), so absolute tiles teach "
                "'warm = panel' — true in July, inverted in January. Deliberately "
                "deviates from adapt_irsad_to_npz's °C-ish tiles; see ADR-0032."
            ),
        },
        "negatives": (
            "Frames with no label JSON are VERIFIED negatives (labeller looked; "
            "bare desert / access road), confirmed by the owner 2026-07-15. "
            "All-zero mask, kept on purpose: 'ground is not a panel' is the lesson "
            "the hotspot head never learned."
        ),
        "source": {
            "name": "2W Permian Solar Project (Orsted), Andrews County TX",
            "provenance": "self-captured under engagement; see ADR-0032",
            "flights": manifest.get("flights", []),
            "labeller": "platform owner (single labeller; no inter-rater agreement)",
            "tool": "labelme 7.0.4",
        },
        "confidentiality": (
            "Derived from confidential customer imagery. Tiles are NEVER committed "
            "(.gitignore excludes ml/training/**/data/**/*.npz); rebuild from the "
            "SD card + this adapter + seed."
        ),
    }, indent=2), encoding="utf-8")
    print(f"\nMANIFEST.json written to {a.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
