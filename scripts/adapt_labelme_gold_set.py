"""Adapt hand-labelled labelme JSONs into committable per-frame pixel GT.

Phase 1 of the gold-set arc (``docs/scoping/gold-set-arc-2026-07-15.md``). The
operator labelled the R1 Permian gold set in labelme (one polygon per AFFECTED
MODULE, class in ``{single_cell, multi_cell, diode}``) on renders exported by
``scripts/export_gold_set_frames.py``. This turns those labelme files into the
frozen ground-truth the eval harness consumes.

What is and is NOT committable (ADR-0032)
-----------------------------------------
The imagery is **confidential Ørsted array data** and NEVER enters the repo — no
frame, crop, render, or ``.npz``. Only the *geometry* is committable: pixel
polygon coordinates, the defect class, and the source frame's sha256 (a hash of
imagery is not imagery). That is the exact precedent ADR-0032 set for the module
-segmentation corpus (masks + geometry committed, imagery never), and this script
is deliberately incapable of copying a pixel of imagery: it reads only the
labelme JSON (whose ``imageData`` we ignore) and the frame *hashes* from the
export manifest.

Output
------
Per labelled frame, ``<id>.gt.json``::

    {
      "frame_id": "DJI_20260714124742_0051_T",
      "image_hw": [512, 640],
      "coordinate_frame": "pixel",
      "polygons": [[[x, y], ...], ...],     # one ring per affected module
      "classes": ["diode", ...],            # parallel to polygons
      "source_thermal_sha256": "..."        # from the export manifest
    }

Plus one ``MANIFEST.json`` recording **all** frames in the export manifest with
their ``n_defects`` — so the verified-clean frames (zero defects) are recorded as
negatives rather than merely absent. A clean frame carries information (the
detector must NOT fire on it) and the eval accounts for it explicitly.

Usage
-----
    python scripts/adapt_labelme_gold_set.py
    python scripts/adapt_labelme_gold_set.py \
        --labels-dir "C:/.../gold-set-permian-r1/labels" \
        --manifest   "C:/.../gold-set-permian-r1/manifest.json" \
        --out-dir    ml/eval/solar/thermal/gold_sets/permian_r1_2026_07
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

#: The labelme classes we accept. A polygon with any other label is a labelling
#: error we refuse to silently pass through — the gold set is the arbiter, and an
#: arbiter that quietly drops an unrecognised class is not one.
_VALID_CLASSES = ("single_cell", "multi_cell", "diode")

#: The default confidential label pack (owner's machine). Overridable so the
#: script is not wedded to one path, but convenient to run bare.
_DEFAULT_PACK = Path(
    r"C:\Users\badwo\OneDrive\Desktop\permian data\gold-set-permian-r1"
)
_DEFAULT_OUT = (
    REPO_ROOT / "ml" / "eval" / "solar" / "thermal"
    / "gold_sets" / "permian_r1_2026_07"
)


def _load_labelme_shapes(path: Path) -> list[tuple[list[list[float]], str]]:
    """Read one labelme file -> ``[(polygon_points, class), ...]``.

    ``imageData`` is deliberately never read: it is base64 imagery, and imagery
    is not committable. A polygon needs >= 3 points to have an area; anything
    less is a stray click and is rejected loudly rather than emitted as a
    degenerate GT box.
    """
    doc = json.loads(path.read_text(encoding="utf-8"))
    out: list[tuple[list[list[float]], str]] = []
    for shape in doc.get("shapes", []):
        label = shape.get("label")
        if label not in _VALID_CLASSES:
            raise ValueError(
                f"{path.name}: unrecognised label {label!r}; expected one of "
                f"{_VALID_CLASSES}. Refusing to drop it silently."
            )
        pts = [[float(x), float(y)] for x, y in shape.get("points", [])]
        if len(pts) < 3:
            raise ValueError(
                f"{path.name}: polygon for {label!r} has {len(pts)} point(s); "
                "need >= 3 for an affected-module box."
            )
        out.append((pts, label))
    return out


def _sha_by_id(manifest: dict) -> dict[str, str]:
    """frame_id -> source_thermal_sha256 from the export manifest."""
    return {
        f["id"]: f["source_thermal_sha256"]
        for f in manifest["frames"]
        if f.get("source_thermal_sha256")
    }


def adapt(labels_dir: Path, manifest_path: Path, out_dir: Path) -> dict:
    """Convert every labelme file into a committable ``<id>.gt.json`` and write
    the roll-up ``MANIFEST.json`` covering all frames in the export manifest.

    Returns a summary dict (also printed) for the caller / tests to assert on.
    """
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sha_by_id = _sha_by_id(manifest)
    frame_ids = [f["id"] for f in manifest["frames"]]
    shape_by_id = {tuple(f["shape"]): None for f in manifest["frames"]}
    # Every frame in this export is 512x640; assert it rather than assume it, so
    # a mixed-shape manifest does not silently stamp the wrong image_hw.
    if len(shape_by_id) != 1:
        raise ValueError(
            f"expected a single frame shape across the export, got "
            f"{list(shape_by_id)}"
        )
    image_hw = list(next(iter(shape_by_id)))

    out_dir.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict] = []
    class_totals = {c: 0 for c in _VALID_CLASSES}
    n_labelled_frames = 0
    n_defects = 0

    for frame_id in frame_ids:
        label_path = labels_dir / f"{frame_id}.json"
        shapes = (
            _load_labelme_shapes(label_path) if label_path.exists() else []
        )
        if frame_id not in sha_by_id:
            raise ValueError(
                f"{frame_id}: no source_thermal_sha256 in the export manifest; "
                "cannot bind the GT to a frame without its hash."
            )

        if shapes:
            n_labelled_frames += 1
            polygons = [pts for pts, _cls in shapes]
            classes = [cls for _pts, cls in shapes]
            for cls in classes:
                class_totals[cls] += 1
            n_defects += len(shapes)

            gt = {
                "frame_id": frame_id,
                "image_hw": image_hw,
                "coordinate_frame": "pixel",
                "polygons": polygons,
                "classes": classes,
                "source_thermal_sha256": sha_by_id[frame_id],
            }
            (out_dir / f"{frame_id}.gt.json").write_text(
                json.dumps(gt, indent=2), encoding="utf-8"
            )

        manifest_rows.append({
            "frame_id": frame_id,
            "n_defects": len(shapes),
            "source_thermal_sha256": sha_by_id[frame_id],
        })

    roll_up = {
        "schema_version": 1,
        "gold_set": "permian_r1_2026_07",
        "coordinate_frame": "pixel",
        "label_unit": "affected_module",
        "image_hw": image_hw,
        "n_frames": len(frame_ids),
        "n_labelled_frames": n_labelled_frames,
        "n_clean_frames": len(frame_ids) - n_labelled_frames,
        "n_defects": n_defects,
        "defects_by_class": class_totals,
        "provenance": (
            "labelme hand-labels over export_gold_set_frames.py renders; "
            "imagery is confidential Orsted array data and is NEVER committed "
            "(ADR-0032) — only pixel geometry, class, and frame sha256."
        ),
        "frames": manifest_rows,
    }
    (out_dir / "MANIFEST.json").write_text(
        json.dumps(roll_up, indent=2), encoding="utf-8"
    )

    return {
        "n_frames": len(frame_ids),
        "n_labelled_frames": n_labelled_frames,
        "n_clean_frames": len(frame_ids) - n_labelled_frames,
        "n_defects": n_defects,
        "defects_by_class": class_totals,
        "out_dir": str(out_dir),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--labels-dir", type=Path, default=_DEFAULT_PACK / "labels")
    ap.add_argument("--manifest", type=Path, default=_DEFAULT_PACK / "manifest.json")
    ap.add_argument("--out-dir", type=Path, default=_DEFAULT_OUT)
    a = ap.parse_args()

    if not a.labels_dir.is_dir():
        print(f"labels dir not found: {a.labels_dir}", file=sys.stderr)
        return 2
    if not a.manifest.exists():
        print(f"export manifest not found: {a.manifest}", file=sys.stderr)
        return 2

    summary = adapt(a.labels_dir, a.manifest, a.out_dir)

    print(f"wrote GT to {summary['out_dir']}")
    print(f"  frames total:     {summary['n_frames']}")
    print(f"  labelled frames:  {summary['n_labelled_frames']}")
    print(f"  clean frames:     {summary['n_clean_frames']} (verified-negative)")
    print(f"  total defects:    {summary['n_defects']}")
    by = summary["defects_by_class"]
    print(f"  by class:         "
          f"{by['diode']} diode / {by['single_cell']} single_cell / "
          f"{by['multi_cell']} multi_cell")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
