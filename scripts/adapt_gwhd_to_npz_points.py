from __future__ import annotations

"""
Adapt the Global Wheat Head Detection (GWHD) 2021 dataset to a
**point-detection** ``.npz``-per-tile training format for the new
``PointPlantCounter`` sibling head.

Source + license are identical to ``scripts/adapt_gwhd_to_npz.py`` — see
``docs/adr/ADR-0006-gwhd-adoption.md`` for the verbatim attribution.

What this adapter does
----------------------
This sibling adapter is the per-instance counterpart to the density-map
adapter. The density-map adapter converts bboxes -> centroids -> a
Gaussian-kernel density map, then tiles the source image (the bbox
information is LOST in that conversion). This adapter keeps the per-tile
**point set** intact instead:

1. **Bounding-box -> centroid.** Same as the density adapter.
2. **4x4 tiling of 1024x1024 -> 256x256.** Same grid.
3. **Per-tile point sets.** Each centroid is mapped to its tile + the
   tile-local coordinate ``(x_local, y_local)``. Edge-straddling tiles
   are not relevant here because a centroid is a single point and either
   falls inside one tile or the other.

Output: ``.npz`` files at
``ml/training/agriculture/data/plant_counter_points_v1/{train,val}/<tile_id>.npz``
each carrying:

| Array | dtype | Shape | Role |
|---|---|---|---|
| ``input``    | float32 | (3, H, W) | RGB tile in [0, 1] (channel order red, green, blue). |
| ``points``   | float32 | (N, 2)    | Per-tile centroids in tile-local pixel space, columns ``(x, y)``. Variable N per tile (0 allowed). |
| ``n_points`` | int64   | ()        | Number of points in the tile (QC field; ``points.shape[0] == n_points``). |

Train/val split: SAME split as the density-map adapter — we honour the
adapter's ``stratified_by_domain_10pct_val`` policy with seed = 42 so
the two corpora are directly comparable epoch-for-epoch.

Run::

    python scripts/adapt_gwhd_to_npz_points.py
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

# Reuse the density adapter's helpers + attribution constants so the two
# adapters stay in lockstep on parsing, image resolution, and CC-BY 4.0
# verbatim text.
from scripts.adapt_gwhd_to_npz import (  # noqa: E402
    ATTRIBUTION_VERBATIM,
    CITATION,
    LICENSE_TEXT,
    SOURCE_HW,
    _bbox_centroids,
    _find_csv,
    _parse_boxes_string,
    _read_csv,
    _resolve_image_path,
)


GWHD_ROOT_DEFAULT = REPO_ROOT / "_external" / "GWHD" / "gwhd_2021"
OUT_ROOT_DEFAULT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "agriculture"
    / "data"
    / "plant_counter_points_v1"
)

ADAPTER_VERSION = "gwhd_points_v1"
TILE_SIZE_DEFAULT = 256
SEED_DEFAULT = 42


def points_for_tile(
    centroids: list[tuple[float, float]],
    y0: int,
    x0: int,
    tile_h: int,
    tile_w: int,
) -> np.ndarray:
    """Return tile-local ``(x, y)`` centroids that fall inside the tile.

    A centroid ``(cx, cy)`` at source coordinates is included if
    ``x0 <= cx < x0 + tile_w`` and ``y0 <= cy < y0 + tile_h``. Tile-local
    coords are ``(cx - x0, cy - y0)``.
    """
    pts: list[tuple[float, float]] = []
    x1 = x0 + tile_w
    y1 = y0 + tile_h
    for cx, cy in centroids:
        if x0 <= cx < x1 and y0 <= cy < y1:
            pts.append((float(cx - x0), float(cy - y0)))
    if not pts:
        return np.zeros((0, 2), dtype=np.float32)
    return np.asarray(pts, dtype=np.float32)


def adapt_dataset(
    gwhd_root: Path,
    output_root: Path,
    tile_size: int = TILE_SIZE_DEFAULT,
    seed: int = SEED_DEFAULT,
    max_source_images: int | None = None,
) -> dict:
    """Run the full point-detection adapter pipeline.

    Returns the MANIFEST.json payload dict.
    """
    csv_path = _find_csv(gwhd_root)
    print(f"[gwhd-points] reading CSV: {csv_path}", flush=True)
    rows = _read_csv(csv_path)
    print(f"[gwhd-points] read {len(rows)} CSV rows", flush=True)
    if not rows:
        raise RuntimeError("GWHD CSV is empty — adapter cannot proceed.")

    sample = rows[0]
    cols = {c.lower(): c for c in sample.keys()}
    name_col = cols.get("image_name") or cols.get("image") or cols.get("filename")
    boxes_col = cols.get("boxesstring") or cols.get("boxes") or cols.get("bbox")
    domain_col = (
        cols.get("domain")
        or cols.get("measurement_session")
        or cols.get("session")
    )
    split_col = cols.get("split") or cols.get("subset")
    if name_col is None or boxes_col is None:
        raise RuntimeError(
            f"GWHD CSV missing required columns. Have: {list(sample.keys())!r}"
        )

    # Mirror the density adapter's seeded stratified-by-domain split logic
    # so the train/val partition is IDENTICAL across the two corpora.
    if split_col is None:
        rng = np.random.default_rng(seed)
        by_domain: dict[str, list[int]] = {}
        for i, row in enumerate(rows):
            dom = row.get(domain_col, "unknown") if domain_col else "unknown"
            by_domain.setdefault(dom or "unknown", []).append(i)
        val_idx_set: set[int] = set()
        for dom, idxs in by_domain.items():
            idxs_sorted = sorted(idxs)
            n_val = max(1, int(round(len(idxs_sorted) * 0.10)))
            picks = rng.choice(
                idxs_sorted, size=min(n_val, len(idxs_sorted)), replace=False
            )
            for p in picks:
                val_idx_set.add(int(p))
        split_policy = "stratified_by_domain_10pct_val"
    else:
        val_idx_set = None
        split_policy = f"honour_csv_column:{split_col}"

    domain_counts: dict[str, int] = {}
    for row in rows:
        dom = (row.get(domain_col, "unknown") or "unknown") if domain_col else "unknown"
        domain_counts[dom] = domain_counts.get(dom, 0) + 1

    if output_root.exists():
        shutil.rmtree(output_root)
    (output_root / "train").mkdir(parents=True, exist_ok=True)
    (output_root / "val").mkdir(parents=True, exist_ok=True)

    n_processed = 0
    n_skipped_no_image = 0
    train_tile_idx = 0
    val_tile_idx = 0
    train_pt_total = 0
    val_pt_total = 0
    per_tile_counts: list[int] = []

    cap = max_source_images if max_source_images is not None else len(rows)

    for i, row in enumerate(rows):
        if i >= cap:
            break
        image_name = row[name_col]
        img_path = _resolve_image_path(gwhd_root, image_name)
        if img_path is None:
            n_skipped_no_image += 1
            continue

        if split_col is not None:
            split_val = (row.get(split_col) or "train").strip().lower()
            if split_val in {"val", "validation", "test"}:
                split_name = "val"
            else:
                split_name = "train"
        else:
            split_name = "val" if i in val_idx_set else "train"

        try:
            with Image.open(img_path) as im:
                im = im.convert("RGB")
                rgb = np.asarray(im, dtype=np.uint8)
        except (OSError, ValueError) as exc:
            print(f"[gwhd-points] skip {image_name} (decode: {exc})", flush=True)
            n_skipped_no_image += 1
            continue
        H, W, _ = rgb.shape
        img = rgb.transpose(2, 0, 1).astype(np.float32) / 255.0

        boxes = _parse_boxes_string(row.get(boxes_col, ""))
        centroids = _bbox_centroids(boxes)

        tile_h = tile_size
        tile_w = tile_size
        H_eff = (H // tile_h) * tile_h
        W_eff = (W // tile_w) * tile_w
        if H_eff != H or W_eff != W:
            img = img[:, :H_eff, :W_eff]
        n_rows_grid = H_eff // tile_h
        n_cols_grid = W_eff // tile_w

        split_dir = output_root / split_name
        for r_idx in range(n_rows_grid):
            for c_idx in range(n_cols_grid):
                y0 = r_idx * tile_h
                x0 = c_idx * tile_w
                tile_img = img[:, y0 : y0 + tile_h, x0 : x0 + tile_w].copy()
                pts = points_for_tile(centroids, y0, x0, tile_h, tile_w)
                n_pts = int(pts.shape[0])
                per_tile_counts.append(n_pts)
                if split_name == "train":
                    out_path = split_dir / f"tile_{train_tile_idx:06d}.npz"
                    train_tile_idx += 1
                    train_pt_total += n_pts
                else:
                    out_path = split_dir / f"tile_{val_tile_idx:06d}.npz"
                    val_tile_idx += 1
                    val_pt_total += n_pts
                np.savez_compressed(
                    out_path,
                    input=tile_img,
                    points=pts,
                    n_points=np.int64(n_pts),
                )

        n_processed += 1
        if n_processed % 200 == 0:
            print(
                f"[gwhd-points] processed {n_processed} source images "
                f"(train_tiles={train_tile_idx}, val_tiles={val_tile_idx})",
                flush=True,
            )

    arr_counts = np.asarray(per_tile_counts, dtype=np.int64)
    points_distribution = {
        "min_points_per_tile": int(arr_counts.min()) if arr_counts.size else 0,
        "median_points_per_tile": float(np.median(arr_counts)) if arr_counts.size else 0.0,
        "max_points_per_tile": int(arr_counts.max()) if arr_counts.size else 0,
        "mean_points_per_tile": float(arr_counts.mean()) if arr_counts.size else 0.0,
    }

    manifest = {
        "adapter_version": ADAPTER_VERSION,
        "seed": seed,
        "tile_size_px": tile_size,
        "source_image_size_px": list(SOURCE_HW),
        "tile_grid_rows_cols": [SOURCE_HW[0] // tile_size, SOURCE_HW[1] // tile_size],
        "split_policy": split_policy,
        "split_seed_parity_note": (
            "Same seed (42) + same stratified_by_domain_10pct_val policy "
            "as scripts/adapt_gwhd_to_npz.py — train/val partition is "
            "deliberately identical so the density-map vs point-detection "
            "comparison is fair."
        ),
        "n_source_images_processed": n_processed,
        "n_source_images_skipped_missing": n_skipped_no_image,
        "n_train": train_tile_idx,
        "n_val": val_tile_idx,
        "total_points_train": train_pt_total,
        "total_points_val": val_pt_total,
        "points_distribution": points_distribution,
        "domain_counts": domain_counts,
        "source": {
            "name": "Global Wheat Head Detection (GWHD) 2021",
            "canonical_url": "http://www.global-wheat.com/",
            "fetch_url": (
                "https://zenodo.org/api/records/5092309/files/"
                "gwhd_2021.zip/content"
            ),
            "license": LICENSE_TEXT,
            "citation": CITATION,
            "doi": "10.34133/2020/3521852",
        },
        "attribution_verbatim_cc_by_4_0": ATTRIBUTION_VERBATIM,
        "adr": "docs/adr/ADR-0006-gwhd-adoption.md",
        "sibling_to_density_adapter": "scripts/adapt_gwhd_to_npz.py",
    }
    (output_root / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(
        f"[gwhd-points] done. processed={n_processed} "
        f"skipped={n_skipped_no_image} train_tiles={train_tile_idx} "
        f"val_tiles={val_tile_idx} pts/tile (min/med/max)="
        f"{points_distribution['min_points_per_tile']}/"
        f"{points_distribution['median_points_per_tile']}/"
        f"{points_distribution['max_points_per_tile']}",
        flush=True,
    )
    return manifest


def cli() -> int:
    parser = argparse.ArgumentParser(
        description="Adapt GWHD 2021 to point-detection per-tile .npz tiles."
    )
    parser.add_argument(
        "--gwhd-root",
        type=Path,
        default=GWHD_ROOT_DEFAULT,
        help="Path to unzipped GWHD 2021 distribution (must contain CSV+images/).",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=OUT_ROOT_DEFAULT,
        help="Output root for the .npz tiles + MANIFEST.json.",
    )
    parser.add_argument("--tile-size", type=int, default=TILE_SIZE_DEFAULT)
    parser.add_argument("--seed", type=int, default=SEED_DEFAULT)
    parser.add_argument("--max-source-images", type=int, default=None)
    args = parser.parse_args()

    if not args.gwhd_root.is_dir():
        print(
            f"ERROR: GWHD root {args.gwhd_root} not found.",
            file=sys.stderr,
        )
        return 2

    adapt_dataset(
        gwhd_root=args.gwhd_root,
        output_root=args.output_root,
        tile_size=args.tile_size,
        seed=args.seed,
        max_source_images=args.max_source_images,
    )
    return 0


__all__ = [
    "ADAPTER_VERSION",
    "ATTRIBUTION_VERBATIM",
    "CITATION",
    "LICENSE_TEXT",
    "adapt_dataset",
    "cli",
    "points_for_tile",
]


if __name__ == "__main__":
    raise SystemExit(cli())
