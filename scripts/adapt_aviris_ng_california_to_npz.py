from __future__ import annotations

"""
Adapter — ORNL DAAC AVIRIS-NG California 2016-2017 (DOI 10.3334/ORNLDAAC/1727)
→ per-tile ``tile_*.npz`` substation-style format consumed by the trainer for
``HyperspectralPlumeDetectorCNN`` per ADR-0010 + ADR-0011.

Stage 1 substation/agriculture pattern carryover (after ADR-0009 withdrawal
finding): adapter ships per-tile ``column_density`` + ``mask`` arrays at
64×64 px matching the ADR-0010 architecture (a) input contract.

Input contract (from Phase A inspection, 55th audit-doc follow-up)
==================================================================
For each AVIRIS-NG flight line, ORNL DAAC ships a per-flight CMF retrieval
GeoTIFF at ``data.ornldaac.earthdata.nasa.gov/protected/cms/CH4_Plume_AVIRIS-NG/data/tiff/<flight_id>_cmf_pub_ch4.tif``
where the per-pixel raster value is "quantified CH4 enhancement above
background (plumes), given in units of parts per million meters (ppm × m)"
(per the ORNL DAAC User Guide PDF). The matched-filter retrieval (Thompson
2015) already isolates the plume signal — background pixels have low/zero
ppm·m, plume pixels have elevated ppm·m.

No separate plume-mask file ships. The adapter THRESHOLDS the ppm·m raster
to derive a binary plume mask. This is the **first load-bearing adapter
design parameter** — the threshold value is documented in the output
MANIFEST.json for reproducibility.

Output contract
===============
Per tile:
  - image:    float32[H, W] column density tile (ppm·m). Will be loaded
              as ``(1, H, W)`` by the trainer (single channel).
  - mask:     uint8[H, W]   binary plume mask derived via threshold.

Per corpus:
  - MANIFEST.json carrying provenance (DOI, source URL, retrieval datetime,
    threshold value, license = CC0 by NASA default, citation verbatim) +
    per-split tile counts.

ADR-0011 §Integration Plan Step 5 names this file. ADR-0010 §Architecture
(a) names the 64×64 input contract. Phase A (55th follow-up) confirmed
the per-pixel column-density file format.
"""

import argparse
import json
import logging
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))


SOURCE_DIR = REPO_ROOT / "_external" / "aviris_ng_california_2016_2017"
OUTPUT_ROOT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "oil_gas"
    / "methane"
    / "data"
    / "hyperspectral_aviris_ng_california_v1"
)

# 64×64 tile size matches ADR-0010 architecture (a) input contract +
# matches the existing OgiPlumeDataset / synthetic dataset precedent.
TILE_HW: tuple[int, int] = (64, 64)
# Tile stride for training: non-overlapping (stride == tile_hw) — at the
# AVIRIS-NG scale a single scene produces tens of thousands of tiles
# even at stride=64; half-overlap stride=32 produced 1.1M+ tiles in
# initial run, leading to an unmanageable training corpus. Non-overlap
# gives ~4x fewer tiles with no information loss for the per-pixel CNN
# (the architecture is fully convolutional with receptive field ~13 px).
TILE_STRIDE: int = 64

# Negative-tile sampling ratio. The matched-filter retrieval product has
# <1% of pixels above threshold; most 64×64 tiles have ZERO plume
# pixels. Keeping all of them creates extreme class imbalance + slows
# training. Sample negatives at this ratio relative to positive-tile
# count per scene; e.g., NEG_POS_RATIO=5 means 5 negative tiles for
# every positive tile.
DEFAULT_NEG_POS_RATIO: float = 5.0

# Cap per-scene tile count (safety bound). Some AVIRIS-NG flight lines
# are very long; this prevents one mega-flight from dominating the
# corpus.
DEFAULT_MAX_TILES_PER_SCENE: int = 1000

# Threshold (ppm·m) for deriving binary plume mask from column-density
# enhancement. The dataset's matched-filter retrieval already isolates
# plume signal; pixels below this enhancement are background.
# Default value chosen as a moderately strict threshold capturing plume
# cores while filtering background retrieval noise. Operator can override
# via --threshold-ppm-m flag.
DEFAULT_PLUME_THRESHOLD_PPM_M: float = 200.0

# Sub-sample for first-pass training (10-30 GB → manageable subset).
# Operator can override via --max-flights to use the full corpus.
DEFAULT_MAX_FLIGHTS: Optional[int] = None  # None = all available

# --------------------------------------------------------------------------- #
# CC0 + voluntary citation (CC0 has NO required attribution; citation         #
# included as best practice per Thorpe et al. 2019 + 53rd follow-up).          #
# --------------------------------------------------------------------------- #

CITATION_VERBATIM: str = (
    "Thorpe, A.K., B.D. Bue, D.R. Thompson, and R.M. Duren. 2019. "
    "Methane Plumes Derived from AVIRIS-NG over Point Sources across "
    "California, 2016-2017. ORNL DAAC, Oak Ridge, Tennessee, USA. "
    "https://doi.org/10.3334/ORNLDAAC/1727"
)

LICENSE: str = "CC0 (NASA Earth Science Data and Information Policy default)"
SOURCE_URL: str = "https://daac.ornl.gov/CMS/guides/CH4_Plume_AVIRIS-NG.html"
DOI: str = "10.3334/ORNLDAAC/1727"
CMR_COLLECTION_ID: str = "C2389764676-ORNL_CLOUD"


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _find_ch4_tifs(root: Path) -> list[Path]:
    """Discover ``*_cmf_pub_ch4.tif`` files under root.

    Dedupes case-insensitively (Windows NTFS case-insensitive glob
    duplication caught in the 46th audit-doc follow-up).
    """
    seen: set[Path] = set()
    out: list[Path] = []
    for pat in ("*_cmf_pub_ch4.tif", "*_cmf_pub_ch4.TIF"):
        for p in root.rglob(pat):
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                out.append(p)
    return sorted(out)


def _extract_flight_id(tif_path: Path) -> Optional[str]:
    """Parse the ``ang\\d{8}t\\d{6}`` flight identifier from a CH4 tif filename."""
    m = re.search(r"(ang\d{8}t\d{6})", tif_path.name)
    return m.group(1) if m else None


def _read_ch4_tif(tif_path: Path) -> Optional[np.ndarray]:
    """Read a GeoTIFF as 2-D float32 array. Uses rasterio.

    Returns None on failure (skipped flight + logged warning).
    """
    try:
        import rasterio  # type: ignore[import-untyped]
    except ImportError:
        logging.error(
            "rasterio not installed in the venv; cannot read GeoTIFFs. "
            "Add rasterio to requirements.txt or install it via pip."
        )
        return None

    try:
        with rasterio.open(tif_path) as src:
            if src.count != 1:
                # ch4.tif should be single-band per the User Guide; if
                # multi-band appears unexpectedly, use band 1 (CH4).
                logging.warning(
                    "ch4 tif %s has %d bands (expected 1); using band 1",
                    tif_path.name, src.count,
                )
            arr = src.read(1).astype(np.float32, copy=False)
            # Common nodata sentinel in matched-filter retrieval products
            # is large negative or NaN. Replace with 0 (background-like).
            if src.nodata is not None:
                arr = np.where(arr == src.nodata, 0.0, arr)
            arr = np.where(np.isnan(arr), 0.0, arr)
            return arr
    except Exception as e:
        logging.warning("failed to read %s: %s", tif_path, e)
        return None


def _tile_scene(
    scene: np.ndarray, mask: np.ndarray, tile_hw: tuple[int, int], stride: int,
    *,
    neg_pos_ratio: float = DEFAULT_NEG_POS_RATIO,
    max_tiles: int = DEFAULT_MAX_TILES_PER_SCENE,
    rng: Optional[np.random.Generator] = None,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Tile a full scene at fixed stride + sub-sample.

    Two-pass sampling to keep tile counts manageable:
      1. Enumerate ALL tiles; partition into positives (any plume pixel)
         and negatives (all-zero mask).
      2. Keep all positives + sample ``neg_pos_ratio * len(positives)``
         negatives at random.
      3. Cap final tile count at ``max_tiles`` (truncate positives + neg
         proportionally if exceeded).

    Drops edge tiles that fall outside the scene bounds.
    """
    if rng is None:
        rng = np.random.default_rng(0)
    h, w = scene.shape
    th, tw = tile_hw
    positives: list[tuple[np.ndarray, np.ndarray]] = []
    negatives: list[tuple[np.ndarray, np.ndarray]] = []
    for y0 in range(0, max(h - th + 1, 1), stride):
        for x0 in range(0, max(w - tw + 1, 1), stride):
            y1 = y0 + th
            x1 = x0 + tw
            if y1 > h or x1 > w:
                continue
            tile_mask = mask[y0:y1, x0:x1]
            if tile_mask.shape != tile_hw:
                continue
            if tile_mask.any():
                positives.append((scene[y0:y1, x0:x1].copy(), tile_mask.copy()))
            else:
                negatives.append((scene[y0:y1, x0:x1].copy(), tile_mask.copy()))

    n_neg_keep = int(len(positives) * neg_pos_ratio)
    if n_neg_keep < len(negatives):
        idx = rng.choice(len(negatives), size=n_neg_keep, replace=False)
        negatives = [negatives[i] for i in idx]

    out = positives + negatives
    if len(out) > max_tiles:
        # Truncate proportionally: keep positive fraction the same.
        pos_frac = len(positives) / max(len(out), 1)
        n_pos_final = max(1, int(max_tiles * pos_frac))
        n_neg_final = max_tiles - n_pos_final
        # Sample without replacement.
        if len(positives) > n_pos_final:
            pos_idx = rng.choice(len(positives), size=n_pos_final, replace=False)
            positives = [positives[i] for i in pos_idx]
        if len(negatives) > n_neg_final:
            neg_idx = rng.choice(len(negatives), size=n_neg_final, replace=False)
            negatives = [negatives[i] for i in neg_idx]
        out = positives + negatives
    rng.shuffle(out)
    return out


def main(argv: Optional[list[str]] = None) -> int:
    _setup_logging()
    logger = logging.getLogger("adapt_aviris_ng_california_to_npz")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--threshold-ppm-m",
        type=float,
        default=DEFAULT_PLUME_THRESHOLD_PPM_M,
        help=(
            f"Plume threshold (ppm·m) for deriving binary mask. Default "
            f"{DEFAULT_PLUME_THRESHOLD_PPM_M}. The dataset's matched-filter "
            "retrieval already isolates plume signal; threshold filters "
            "remaining background retrieval noise."
        ),
    )
    parser.add_argument(
        "--max-flights",
        type=int,
        default=DEFAULT_MAX_FLIGHTS,
        help=(
            "Cap flights processed (debug + sub-sample). Default: process "
            "all available ch4.tif files."
        ),
    )
    parser.add_argument(
        "--val-fraction",
        type=float,
        default=0.10,
        help=(
            "Fraction of flights held out for val split. Default 0.10. "
            "Per-flight (NOT per-tile) split to avoid spatial leakage."
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for the per-flight train/val partition.",
    )
    args = parser.parse_args(argv)

    if not SOURCE_DIR.is_dir():
        logger.error(
            "Source dir %s not found. Run the EDL-authenticated download first.",
            SOURCE_DIR,
        )
        return 2

    ch4_paths = _find_ch4_tifs(SOURCE_DIR)
    logger.info("discovered %d ch4.tif files under %s", len(ch4_paths), SOURCE_DIR)
    if not ch4_paths:
        logger.error(
            "no *_cmf_pub_ch4.tif files found under %s. Verify the EDL "
            "download placed files at the expected path.", SOURCE_DIR,
        )
        return 2

    if args.max_flights is not None:
        ch4_paths = ch4_paths[: args.max_flights]
        logger.info("capped to first %d flights per --max-flights", len(ch4_paths))

    # Per-flight train/val partition (NOT per-tile — spatial leakage avoidance).
    rng = np.random.default_rng(args.seed)
    indices = np.arange(len(ch4_paths))
    rng.shuffle(indices)
    n_val = max(1, int(len(ch4_paths) * args.val_fraction))
    val_idx = set(indices[:n_val].tolist())
    train_paths = [p for i, p in enumerate(ch4_paths) if i not in val_idx]
    val_paths = [p for i, p in enumerate(ch4_paths) if i in val_idx]
    logger.info(
        "per-flight partition: %d train flights / %d val flights (seed=%d)",
        len(train_paths), len(val_paths), args.seed,
    )

    threshold = float(args.threshold_ppm_m)
    logger.info("plume threshold (ppm·m): %.1f", threshold)

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    splits_stats: dict = {}

    for split_name, split_paths in [("train", train_paths), ("val", val_paths)]:
        split_dir = OUTPUT_ROOT / split_name
        split_dir.mkdir(parents=True, exist_ok=True)
        tile_count = 0
        flight_count = 0
        skipped_unreadable = 0
        positive_pixel_total = 0
        scene_pixel_total = 0
        per_flight_positive_pixels: list[int] = []

        for tif_path in split_paths:
            scene = _read_ch4_tif(tif_path)
            if scene is None:
                skipped_unreadable += 1
                continue
            flight_id = _extract_flight_id(tif_path) or tif_path.stem
            mask = (scene > threshold).astype(np.uint8)
            positives_in_flight = int(mask.sum())
            per_flight_positive_pixels.append(positives_in_flight)
            positive_pixel_total += positives_in_flight
            scene_pixel_total += int(mask.size)

            tiles = _tile_scene(
                scene, mask, TILE_HW, TILE_STRIDE,
                neg_pos_ratio=DEFAULT_NEG_POS_RATIO,
                max_tiles=DEFAULT_MAX_TILES_PER_SCENE,
                rng=rng,
            )
            for j, (tile, tile_mask) in enumerate(tiles):
                out_path = split_dir / f"tile_{flight_id}_{j:06d}.npz"
                np.savez_compressed(
                    out_path,
                    image=tile.astype(np.float32),
                    mask=tile_mask.astype(np.uint8),
                )
                tile_count += 1
            flight_count += 1

        splits_stats[split_name] = {
            "n_flights": flight_count,
            "n_tiles_written": tile_count,
            "n_flights_skipped_unreadable": skipped_unreadable,
            "positive_pixel_fraction_global": (
                positive_pixel_total / max(scene_pixel_total, 1)
            ),
            "positive_pixels_total": positive_pixel_total,
            "scene_pixels_total": scene_pixel_total,
            "per_flight_positive_pixels_min": (
                min(per_flight_positive_pixels)
                if per_flight_positive_pixels else 0
            ),
            "per_flight_positive_pixels_median": (
                int(np.median(per_flight_positive_pixels))
                if per_flight_positive_pixels else 0
            ),
            "per_flight_positive_pixels_max": (
                max(per_flight_positive_pixels)
                if per_flight_positive_pixels else 0
            ),
        }
        logger.info(
            "split=%s flights=%d tiles=%d positive_frac=%.4f",
            split_name, flight_count, tile_count,
            splits_stats[split_name]["positive_pixel_fraction_global"],
        )

    wall_secs = time.perf_counter() - t0

    manifest: dict = {
        "source_corpus": (
            "ORNL DAAC AVIRIS-NG California 2016-2017 (Thorpe et al. 2019)"
        ),
        "source_url": SOURCE_URL,
        "doi": DOI,
        "cmr_collection_id": CMR_COLLECTION_ID,
        "license": LICENSE,
        "license_verified_on_host_page_utc": "2026-05-25T00:00:00Z",
        "citation_verbatim_voluntary_under_cc0": CITATION_VERBATIM,
        "adopted_per_adr": "ADR-0011",
        "phase_a_inspection_pass_per_audit_follow_up": 55,
        "adapter_script": "scripts/adapt_aviris_ng_california_to_npz.py",
        "tile_hw": list(TILE_HW),
        "tile_stride": TILE_STRIDE,
        "channel_count": 1,
        "plume_threshold_ppm_m": threshold,
        "plume_threshold_note": (
            "First load-bearing adapter parameter. Derived binary mask = "
            "(ch4_tif_ppm_m > threshold). The Thorpe et al. (2019) "
            "matched-filter retrieval already isolates plume signal; "
            "threshold filters residual background retrieval noise. "
            "Operator may override via --threshold-ppm-m. Re-running with "
            "a different threshold regenerates a different supervised "
            "label distribution."
        ),
        "per_flight_split_seed": args.seed,
        "per_flight_split_val_fraction": args.val_fraction,
        "honest_scope_caveats": [
            "Per-flight train/val partition (NOT per-tile) to avoid spatial leakage.",
            "Binary supervised mask is derived from the ch4.tif itself; "
            "ground-truth fidelity inherits any biases in the Thorpe et "
            "al. (2019) retrieval algorithm.",
            "California-only training geographic scope (matches Thorpe "
            "dataset boundary). Generalisation to non-California emission "
            "sources is the EMIT V002 held-out validation's responsibility.",
            "Class imbalance: plume pixels are <<1% of scene pixels — "
            "trainer MUST use class-imbalance-aware loss (focal-Tversky "
            "per ADR-0010, carrying over from OgiPlumeUNet precedent).",
        ],
        "splits": splits_stats,
        "wall_clock_secs": wall_secs,
        "adapter_run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    manifest_path = OUTPUT_ROOT / "MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    logger.info("manifest written: %s", manifest_path)

    logger.info(
        "Adapter complete: train=%d tiles, val=%d tiles, wall_clock=%.1fs",
        splits_stats["train"]["n_tiles_written"],
        splits_stats["val"]["n_tiles_written"],
        wall_secs,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
