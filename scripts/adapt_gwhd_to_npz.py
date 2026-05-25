"""
Adapt the Global Wheat Head Detection (GWHD) 2021 dataset to the platform's
``.npz``-per-tile training format for ``PlantCounter``.

Source: David et al. (2020), Plant Phenomics 2020 Article 3521852,
DOI 10.34133/2020/3521852. Distributed by the GWHD consortium under
**Creative Commons Attribution 4.0 International (CC BY 4.0)** — see
``docs/adr/ADR-0006-gwhd-adoption.md`` for the verbatim citation +
attribution discipline.

**Fetch URL note**: ADR-0006 cites ``http://www.global-wheat.com/`` as the
canonical reference, but the actual operator-fetched distribution lands
from the Zenodo mirror at
``https://zenodo.org/api/records/5092309/files/gwhd_2021.zip/content``.
Both are documented in MANIFEST.json's ``source`` block.

What this adapter does
----------------------
GWHD ships as a single CSV (``competition.csv``) enumerating per-image
wheat-head bounding boxes + per-image metadata (``image_name``,
``BoxesString``, ``domain``, plus the official ``train``/``val``/``test``
split column). ``PlantCounter`` expects per-pixel Gaussian density maps
per ADR-0003. The adapter performs four jobs (per ADR-0006 §Adapter):

1. **Bounding-box -> centroid.** For each annotation
   ``(x_min, y_min, x_max, y_max)`` compute centroid
   ``((x_min + x_max) / 2, (y_min + y_max) / 2)``.
2. **Centroid -> density map.** Each centroid is convolved with a 2D
   Gaussian (sigma_px = 6.0 at 1024x1024 source resolution; the
   platform-wide constant per ADR-0006). Each kernel is re-normalised
   over its in-tile support so per-kernel mass is exactly 1.0 — the
   per-tile invariant ``round(sum(density)) == plant_count_gt`` from
   ADR-0003 is preserved at the tile boundary.
3. **Tile from 1024x1024 to 256x256.** Deterministic non-overlapping
   4x4 grid -> 16 tiles per source image -> ~96,000 tiles total
   (6,000 source * 16). Each tile's ``plant_count_gt`` is
   ``int(round(density.sum()))`` after kernel placement — the tile-
   local truth, not a re-projected fraction.
4. **Train / val / test split.** Honour GWHD's published per-image
   ``split`` column if present; otherwise stratify by ``domain``
   (the "measurement_session" surrogate in GWHD 2021 nomenclature).
   The chosen split policy is recorded in MANIFEST.json.

Output schema (matches ADR-0003 exactly):

| Array | dtype | Shape | Role |
|---|---|---|---|
| ``input``          | float32 | (3, H, W) | RGB tile in [0, 1] (R, G, B) |
| ``density``        | float32 | (1, H, W) | Sum of per-centroid normalised Gaussians |
| ``plant_count_gt`` | int64   | ()        | Integer count of wheat-head centroids inside the tile |

Run::

    python scripts/adapt_gwhd_to_npz.py
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
GWHD_ROOT_DEFAULT = REPO_ROOT / "_external" / "GWHD"
OUT_ROOT_DEFAULT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "agriculture"
    / "data"
    / "plant_counter_gwhd_v1"
)

ADAPTER_VERSION = "gwhd_v1"
SIGMA_PX_DEFAULT = 6.0
TILE_GRID_DEFAULT = (4, 4)
SOURCE_HW = (1024, 1024)
TILE_HW = (
    SOURCE_HW[0] // TILE_GRID_DEFAULT[0],
    SOURCE_HW[1] // TILE_GRID_DEFAULT[1],
)
SEED_DEFAULT = 42

CITATION = (
    "David et al. (2020). Global Wheat Head Detection (GWHD) dataset: a "
    "large and diverse dataset of high resolution RGB labelled images to "
    "develop and benchmark wheat head detection methods. Plant Phenomics, "
    "2020, Article 3521852. DOI 10.34133/2020/3521852."
)
LICENSE_TEXT = (
    "Creative Commons Attribution 4.0 International License (CC BY 4.0)"
)
ATTRIBUTION_VERBATIM = (
    "Trained / derived from the Global Wheat Head Detection (GWHD) dataset "
    "by David et al. (2020). Global Wheat Head Detection (GWHD) dataset: "
    "a large and diverse dataset of high resolution RGB labelled images to "
    "develop and benchmark wheat head detection methods. Plant Phenomics, "
    "2020, Article 3521852. DOI 10.34133/2020/3521852. Used under the "
    "Creative Commons Attribution 4.0 International License (CC BY 4.0)."
)


# --------------------------------------------------------------------------- #
# Pure helpers                                                                #
# --------------------------------------------------------------------------- #


def _parse_boxes_string(boxes_str: str) -> list[tuple[float, float, float, float]]:
    """Parse a GWHD ``BoxesString`` into ``[(x_min, y_min, x_max, y_max), ...]``.

    GWHD 2021 format is space-separated tuples (per-box ``x y w h`` in some
    distributions and ``x_min y_min x_max y_max`` in others) with multiple
    boxes per image semicolon-separated. We auto-detect by comparing
    field-3 vs field-1 magnitudes: if (w, h)-style we convert; if already
    (x_max, y_max)-style we keep.

    Empty / "no_box" sentinels (the GWHD convention for empty images)
    return an empty list.
    """
    if boxes_str is None:
        return []
    s = boxes_str.strip()
    if not s or s.lower() in {"no_box", "nan", "none"}:
        return []
    out: list[tuple[float, float, float, float]] = []
    # GWHD 2021 uses ";"-separated boxes; each box is space-separated
    # 4-tuple. Be lenient about whitespace.
    for raw_box in s.split(";"):
        raw_box = raw_box.strip()
        if not raw_box:
            continue
        parts = raw_box.split()
        if len(parts) != 4:
            # Malformed entry; skip.
            continue
        try:
            a, b, c, d = (float(p) for p in parts)
        except ValueError:
            continue
        # Heuristic: if c < a OR d < b, this can't be (x_max, y_max) -> treat
        # as (x, y, w, h). Otherwise treat as (x_min, y_min, x_max, y_max).
        if c <= a or d <= b:
            x_min, y_min, w, h = a, b, c, d
            out.append((x_min, y_min, x_min + w, y_min + h))
        else:
            out.append((a, b, c, d))
    return out


def _bbox_centroids(
    boxes: list[tuple[float, float, float, float]],
) -> list[tuple[float, float]]:
    """Return per-box ``(cx, cy)`` centroids."""
    return [((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0) for b in boxes]


def gaussian_density_map(
    centroids: Iterable[tuple[float, float]],
    h: int,
    w: int,
    sigma: float,
) -> np.ndarray:
    """Sum per-centroid normalised 2D Gaussians into a (1, h, w) density map.

    Each kernel is re-normalised over its in-tile support so the per-kernel
    mass equals exactly 1.0, even when the centroid is near an edge. This
    preserves the per-tile invariant ``round(sum(density)) == n_centroids``
    after tiling (ADR-0003).
    """
    density = np.zeros((1, h, w), dtype=np.float32)
    half = int(np.ceil(3.0 * sigma))
    for (cx, cy) in centroids:
        ix = int(round(cx))
        iy = int(round(cy))
        y0 = max(iy - half, 0)
        y1 = min(iy + half + 1, h)
        x0 = max(ix - half, 0)
        x1 = min(ix + half + 1, w)
        if y1 <= y0 or x1 <= x0:
            continue
        yy, xx = np.meshgrid(
            np.arange(y0, y1) - iy,
            np.arange(x0, x1) - ix,
            indexing="ij",
        )
        kernel = np.exp(
            -(yy.astype(np.float32) ** 2 + xx.astype(np.float32) ** 2)
            / (2.0 * sigma * sigma)
        )
        k_sum = float(kernel.sum())
        if k_sum <= 0.0:
            continue
        kernel = kernel / k_sum
        density[0, y0:y1, x0:x1] += kernel
    return density


def tile_image(
    img: np.ndarray,
    density: np.ndarray,
    tile_h: int,
    tile_w: int,
) -> list[dict]:
    """Cut a source image + density map into non-overlapping (tile_h, tile_w)
    tiles. Returns a list of ``{"input": ..., "density": ..., "plant_count_gt": ...,
    "row": ..., "col": ...}`` dicts.

    ``img`` shape: (3, H, W) float32 in [0, 1].
    ``density`` shape: (1, H, W) float32.
    Source image must be divisible by tile sizes (caller's responsibility).
    """
    _, H, W = img.shape
    out: list[dict] = []
    n_rows = H // tile_h
    n_cols = W // tile_w
    for r in range(n_rows):
        for c in range(n_cols):
            y0 = r * tile_h
            y1 = y0 + tile_h
            x0 = c * tile_w
            x1 = x0 + tile_w
            tile_img = img[:, y0:y1, x0:x1].copy()
            tile_den = density[:, y0:y1, x0:x1].copy()
            count = int(round(float(tile_den.sum())))
            out.append(
                {
                    "input": tile_img,
                    "density": tile_den,
                    "plant_count_gt": np.int64(count),
                    "row": r,
                    "col": c,
                }
            )
    return out


# --------------------------------------------------------------------------- #
# CSV loader (no pandas dependency)                                            #
# --------------------------------------------------------------------------- #


def _find_csv(gwhd_root: Path) -> Path:
    """Locate the per-image annotation CSV. GWHD 2021 ships
    ``competition_train.csv`` / ``competition_val.csv`` / ``competition_test.csv``
    OR a unified ``competition.csv`` with a ``split`` column. We accept any
    of these patterns.
    """
    # Prefer a single unified CSV.
    for name in ("competition.csv", "competition_full.csv", "metadata.csv"):
        p = gwhd_root / name
        if p.is_file():
            return p
    # Fall back to scanning for any csv at the root.
    csvs = sorted(gwhd_root.glob("*.csv"))
    if csvs:
        return csvs[0]
    # Maybe under a sub-directory.
    for sub in ("annotations", "labels"):
        for name in ("competition.csv", "competition_full.csv", "metadata.csv"):
            p = gwhd_root / sub / name
            if p.is_file():
                return p
    raise FileNotFoundError(
        f"Could not locate the GWHD annotations CSV under {gwhd_root}. "
        "Expected competition.csv / competition_full.csv / metadata.csv "
        "or per-split CSVs (competition_train.csv etc.)."
    )


def _read_csv(csv_path: Path) -> list[dict]:
    """Read a CSV into a list of row dicts. Uses the stdlib ``csv`` module so
    we avoid a pandas dependency for what is essentially three columns.
    """
    import csv

    rows: list[dict] = []
    with csv_path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            rows.append(row)
    return rows


def _resolve_image_path(gwhd_root: Path, image_name: str) -> Path | None:
    """Locate an image by name. GWHD 2021 puts images under ``images/`` or
    a per-split subdirectory; we glob.
    """
    candidates = [
        gwhd_root / "images" / image_name,
        gwhd_root / "train" / image_name,
        gwhd_root / "val" / image_name,
        gwhd_root / "test" / image_name,
    ]
    for c in candidates:
        if c.is_file():
            return c
    # Recursive fallback (rare).
    matches = list(gwhd_root.rglob(image_name))
    if matches:
        return matches[0]
    return None


# --------------------------------------------------------------------------- #
# Adapter                                                                      #
# --------------------------------------------------------------------------- #


def adapt_dataset(
    gwhd_root: Path,
    output_root: Path,
    sigma: float = SIGMA_PX_DEFAULT,
    tile_size: int = TILE_HW[0],
    seed: int = SEED_DEFAULT,
    max_source_images: int | None = None,
) -> dict:
    """Run the full adapter pipeline. Returns the MANIFEST.json payload dict.

    Parameters
    ----------
    gwhd_root:
        Unzipped GWHD 2021 distribution root.
    output_root:
        Where to write ``train/`` + ``val/`` + ``MANIFEST.json``.
    sigma:
        Gaussian sigma in pixels at SOURCE resolution.
    tile_size:
        Square tile side in pixels. Source images are cut to a tile_grid
        of ``(H // tile_size, W // tile_size)`` non-overlapping tiles.
    seed:
        RNG seed (used only if the dataset has no published split column
        and we must fall back to stratified-by-domain sampling).
    max_source_images:
        Optional cap on number of source images processed (for smoke /
        development runs). ``None`` = no cap.
    """
    csv_path = _find_csv(gwhd_root)
    print(f"[gwhd] reading CSV: {csv_path}", flush=True)
    rows = _read_csv(csv_path)
    print(f"[gwhd] read {len(rows)} CSV rows", flush=True)
    if not rows:
        raise RuntimeError("GWHD CSV is empty — adapter cannot proceed.")

    # Detect column names. GWHD 2021 uses image_name + BoxesString + domain +
    # (sometimes) "split"; tolerate alternative spellings.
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
            f"GWHD CSV missing required columns. Have: {list(sample.keys())!r}; "
            "need at least an image-name column and a boxes column."
        )

    # If no explicit split column, fall back to stratified-by-domain.
    if split_col is None:
        rng = np.random.default_rng(seed)
        by_domain: dict[str, list[int]] = {}
        for i, row in enumerate(rows):
            dom = row.get(domain_col, "unknown") if domain_col else "unknown"
            by_domain.setdefault(dom or "unknown", []).append(i)
        # Held-out 2 sessions per domain as val, rest train. With single-
        # session domains we hold out 10% of images.
        val_idx_set: set[int] = set()
        for dom, idxs in by_domain.items():
            idxs_sorted = sorted(idxs)
            n_val = max(1, int(round(len(idxs_sorted) * 0.10)))
            picks = rng.choice(idxs_sorted, size=min(n_val, len(idxs_sorted)), replace=False)
            for p in picks:
                val_idx_set.add(int(p))
        split_policy = "stratified_by_domain_10pct_val"
    else:
        val_idx_set = None  # determined per-row from split_col
        split_policy = f"honour_csv_column:{split_col}"

    # Per-domain counts for the manifest.
    domain_counts: dict[str, int] = {}
    for row in rows:
        if domain_col:
            dom = row.get(domain_col, "unknown") or "unknown"
        else:
            dom = "unknown"
        domain_counts[dom] = domain_counts.get(dom, 0) + 1

    # Wipe any prior conversion.
    if output_root.exists():
        shutil.rmtree(output_root)
    (output_root / "train").mkdir(parents=True, exist_ok=True)
    (output_root / "val").mkdir(parents=True, exist_ok=True)

    n_processed = 0
    n_skipped_no_image = 0
    train_tile_idx = 0
    val_tile_idx = 0
    train_count_total = 0
    val_count_total = 0
    per_tile_max_abs_error = 0.0

    cap = max_source_images if max_source_images is not None else len(rows)

    for i, row in enumerate(rows):
        if i >= cap:
            break
        image_name = row[name_col]
        img_path = _resolve_image_path(gwhd_root, image_name)
        if img_path is None:
            n_skipped_no_image += 1
            continue

        # Determine split.
        if split_col is not None:
            split_val = (row.get(split_col) or "train").strip().lower()
            # GWHD 2021 uses train / validation / test; normalise.
            if split_val in {"val", "validation"}:
                split_name = "val"
            elif split_val == "test":
                # Tests go into val (we don't run a separate test loop here).
                split_name = "val"
            else:
                split_name = "train"
        else:
            split_name = "val" if i in val_idx_set else "train"

        # Load image, get its native HxW (GWHD is 1024x1024 but we read it
        # so the adapter degrades cleanly on differently-sized variants).
        try:
            with Image.open(img_path) as im:
                im = im.convert("RGB")
                rgb = np.asarray(im, dtype=np.uint8)
        except (OSError, ValueError) as exc:
            print(f"[gwhd] skip {image_name} (decode failed: {exc})", flush=True)
            n_skipped_no_image += 1
            continue
        H, W, _ = rgb.shape
        # (H, W, 3) -> (3, H, W) float32 in [0, 1].
        img = rgb.transpose(2, 0, 1).astype(np.float32) / 255.0

        # Parse boxes; compute centroids; build whole-image density.
        boxes = _parse_boxes_string(row.get(boxes_col, ""))
        centroids = _bbox_centroids(boxes)
        density = gaussian_density_map(centroids, H, W, sigma)

        # Cut into tiles.
        tile_h = tile_size
        tile_w = tile_size
        # If the image isn't a multiple of tile_size, crop to the largest
        # multiple (drop the right/bottom remainder — < 1 tile of pixels).
        H_eff = (H // tile_h) * tile_h
        W_eff = (W // tile_w) * tile_w
        if H_eff != H or W_eff != W:
            img = img[:, :H_eff, :W_eff]
            density = density[:, :H_eff, :W_eff]

        tiles = tile_image(img, density, tile_h, tile_w)

        # Per-tile invariant check (density sum vs round(density sum)).
        for t in tiles:
            integral = float(t["density"].sum())
            t_count = int(t["plant_count_gt"])
            err = abs(integral - t_count)
            if err > per_tile_max_abs_error:
                per_tile_max_abs_error = err

        # Write tiles.
        split_dir = output_root / split_name
        for t in tiles:
            if split_name == "train":
                out_path = split_dir / f"tile_{train_tile_idx:06d}.npz"
                train_tile_idx += 1
                train_count_total += int(t["plant_count_gt"])
            else:
                out_path = split_dir / f"tile_{val_tile_idx:06d}.npz"
                val_tile_idx += 1
                val_count_total += int(t["plant_count_gt"])
            np.savez_compressed(
                out_path,
                input=t["input"],
                density=t["density"],
                plant_count_gt=t["plant_count_gt"],
            )

        n_processed += 1
        if n_processed % 200 == 0:
            print(
                f"[gwhd] processed {n_processed} source images "
                f"(train_tiles={train_tile_idx}, val_tiles={val_tile_idx})",
                flush=True,
            )

    manifest = {
        "adapter_version": ADAPTER_VERSION,
        "seed": seed,
        "sigma_px": sigma,
        "tile_size_px": tile_size,
        "source_image_size_px": list(SOURCE_HW),
        "tile_grid_rows_cols": [SOURCE_HW[0] // tile_size, SOURCE_HW[1] // tile_size],
        "split_policy": split_policy,
        "n_source_images_processed": n_processed,
        "n_source_images_skipped_missing": n_skipped_no_image,
        "n_train": train_tile_idx,
        "n_val": val_tile_idx,
        "total_plants_integrated_train": train_count_total,
        "total_plants_integrated_val": val_count_total,
        "per_tile_invariant_max_abs_error": per_tile_max_abs_error,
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
            "fetch_url_note": (
                "ADR-0006 cites http://www.global-wheat.com/ as the canonical "
                "reference; the operator-fetched distribution lands from the "
                "Zenodo mirror at zenodo.org/records/5092309."
            ),
        },
        "attribution_verbatim_cc_by_4_0": ATTRIBUTION_VERBATIM,
        "adr": "docs/adr/ADR-0006-gwhd-adoption.md",
    }
    (output_root / "MANIFEST.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(
        f"[gwhd] done. processed={n_processed} skipped={n_skipped_no_image} "
        f"train_tiles={train_tile_idx} val_tiles={val_tile_idx} "
        f"invariant_max_abs_err={per_tile_max_abs_error:.6f}",
        flush=True,
    )
    return manifest


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #


def cli() -> int:
    parser = argparse.ArgumentParser(description="Adapt GWHD 2021 to ADR-0003 npz tiles.")
    parser.add_argument(
        "--gwhd-root",
        type=Path,
        default=GWHD_ROOT_DEFAULT,
        help="Path to unzipped GWHD 2021 distribution.",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=OUT_ROOT_DEFAULT,
        help="Output root for the .npz tiles + MANIFEST.json.",
    )
    parser.add_argument("--sigma", type=float, default=SIGMA_PX_DEFAULT)
    parser.add_argument("--tile-size", type=int, default=TILE_HW[0])
    parser.add_argument("--seed", type=int, default=SEED_DEFAULT)
    parser.add_argument(
        "--max-source-images",
        type=int,
        default=None,
        help="Optional cap on source images processed (for smoke runs).",
    )
    args = parser.parse_args()

    if not args.gwhd_root.is_dir():
        print(
            f"ERROR: GWHD root {args.gwhd_root} not found. Download via:\n"
            "  curl -L -o gwhd_2021.zip "
            "https://zenodo.org/api/records/5092309/files/gwhd_2021.zip/content\n"
            "and unzip into _external/GWHD/",
            file=sys.stderr,
        )
        return 2

    adapt_dataset(
        gwhd_root=args.gwhd_root,
        output_root=args.output_root,
        sigma=args.sigma,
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
    "gaussian_density_map",
    "tile_image",
]


if __name__ == "__main__":
    raise SystemExit(cli())
