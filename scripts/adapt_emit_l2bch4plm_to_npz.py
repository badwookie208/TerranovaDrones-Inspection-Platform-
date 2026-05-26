from __future__ import annotations

"""
Adapter — NASA EMIT L2B Estimated Methane Plume Complexes 60m V002
(DOI 10.5067/EMIT/EMITL2BCH4PLM.002) → per-tile ``tile_*.npz`` matching
the trainer contract for ``HyperspectralPlumeDetectorCNN`` per ADR-0010 +
ADR-0016.

Stage 2 methane adoption — companion to the AVIRIS-NG Stage 1 adapter
(``scripts/adapt_aviris_ng_california_to_npz.py``). Mirrors that
adapter's architecture (per-pixel CNN input contract, COG → per-tile
``image`` + ``mask`` npz) with EMIT-specific differences below.

Input contract (from 2026-06-12 Phase A inspection)
====================================================
For each plume complex, EMIT V002 ships TWO files at:
  ``https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL2BCH4PLM.002/<granule_id>/<granule_id>.tif``
  ``https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL2BCH4PLM.002/<granule_id>/<granule_id>.json``

Where ``<granule_id>`` is ``EMIT_L2B_CH4PLM_002_<YYYYMMDDTHHMMSS>_<plume_id>``.

- **COG** (.tif): 60-meter raster of per-pixel methane enhancement in ppm·m
  (parts-per-million-meters). Adaptive matched-filter retrieval per the
  EMIT L2B GHG ATBD; manual review applied during plume complex
  extraction. Single-band float32.
- **GeoJSON** (.json): vector outline of the plume complex polygon +
  properties (source_scenes list, max_enhancement coords, emission_rate
  estimate, uncertainty).

Key differences vs AVIRIS-NG California adapter
================================================
1. **Per-plume granule structure** (NOT per-flight). Each plume complex
   is its own granule; multiple plumes may be detected per scene.
2. **GeoJSON sidecar present.** AVIRIS-NG had only the ch4.tif; EMIT
   adds an authoritative polygon outline. This adapter v1 uses the
   COG-threshold approach (same as AVIRIS-NG) for mask synthesis — the
   GeoJSON polygon is captured in MANIFEST.json provenance but is NOT
   used to constrain the mask at v1. **GeoJSON-polygon-constrained mask
   is a v2 enhancement** that requires geopandas + rasterio.features
   integration; flagged as a future improvement.
3. **Per-scene train/val partition** (NOT per-plume). The
   ``<YYYYMMDDTHHMMSS>`` substring in each filename is the source
   scene's acquisition timestamp. Plumes from the same scene MUST be
   in the same partition (otherwise spatial leakage occurs at the
   scene level).
4. **60-meter resolution** vs AVIRIS-NG's ~3-10m. The 64×64 tile size
   is preserved (matches ADR-0010 architecture input contract) but
   covers ~3.84 km × 3.84 km of ground vs AVIRIS-NG's 192-640m × 192-640m.
   Per-tile feature density is therefore lower; the trainer's promotion
   gate (F1 ≥ 0.80, per ADR-0016) reflects this scale-of-task increase.

Output contract
===============
Per tile:
  - image:    float32[H, W] column density tile (ppm·m); identical to AVIRIS-NG.
  - mask:     uint8[H, W]   binary plume mask from ``ppm_m > threshold``.

Per corpus:
  - MANIFEST.json with provenance (DOI, source URL, license = CC0,
    citation verbatim from Phase A inspection, supplier-relationships
    §4.1 onboarding reference) + per-split tile counts + per-scene
    counts + threshold + GeoJSON-property summaries.

ADR-0016 §"Adapter design" names this file. Phase A inspection at
``docs/compliance/phase-a-emit-v002-2026-06-12.md`` documents the
source-authority + structural-fitness evidence.

Bulk-download dependency (NOT EXECUTED in this commit)
======================================================
Running this adapter requires:
1. Operator IT lead onboarding NASA LP DAAC per
   ``compliance/frameworks/supplier_relationships.md`` §4.1.
2. NASA Earthdata Login (EDL) account + bearer-token issuance.
3. Bulk download via the same hop-by-hop redirect Python ``requests``
   pattern documented in memory ``nasa_earthdata_auth_pattern.md`` (53rd
   + 55th + 56th follow-ups; AVIRIS-NG precedent).
4. Download placed at ``_external/emit_v002/<granule_id>/<granule_id>.{tif,json}``.

The adapter ITSELF runs offline against the downloaded files. This
commit ships the adapter code; bulk download + actual adapter execution
remains pending the 4 ADR-0016 operator-side authorizations.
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


SOURCE_DIR = REPO_ROOT / "_external" / "emit_v002"
OUTPUT_ROOT = (
    REPO_ROOT
    / "ml"
    / "training"
    / "oil_gas"
    / "methane"
    / "data"
    / "hyperspectral_emit_v002_v1"
)

# 64×64 tile size matches ADR-0010 architecture (a) input contract +
# matches AVIRIS-NG adapter's tile size for direct comparability.
# At EMIT's 60m resolution this covers 3.84 km × 3.84 km per tile.
TILE_HW: tuple[int, int] = (64, 64)

# Tile stride: non-overlapping by default (same v1→v2 lesson from AVIRIS-NG;
# 56th-follow-up established stride=64 as the working pattern after stride=32
# produced 1.1M+ tiles. EMIT plume complexes are typically smaller in pixel
# area than AVIRIS-NG full flight lines, so stride=64 should yield manageable
# tile counts even at the per-plume granularity.)
TILE_STRIDE: int = 64

# Negative-tile sampling ratio. Same discipline as AVIRIS-NG: matched-filter
# retrieval has <1% pixels above threshold; default 5× negatives per positive
# tile balances class imbalance without dropping all background.
DEFAULT_NEG_POS_RATIO: float = 5.0

# Cap per-plume tile count. EMIT plumes are typically smaller than full
# AVIRIS-NG flight lines, so this cap rarely binds — but kept for safety.
DEFAULT_MAX_TILES_PER_PLUME: int = 1000

# Threshold (ppm·m) for binary plume mask. SAME default as AVIRIS-NG (200)
# for direct cross-instrument comparability per ADR-0016 §"Adapter design".
# EMIT's matched-filter retrieval has different noise floor than AVIRIS-NG;
# operator may revise via --threshold-ppm-m after empirical calibration.
DEFAULT_PLUME_THRESHOLD_PPM_M: float = 200.0

# Sub-sample for first-pass training. EMIT V002 has thousands of plume
# complexes spanning 2022-08 through 2025-09+; the AVIRIS-NG precedent
# adopted 100 flight-lines as the initial benchmark, then expanded.
DEFAULT_MAX_PLUMES: Optional[int] = None  # None = all available

# --------------------------------------------------------------------------- #
# CC0 + voluntary citation (CC0 has NO required attribution; citation         #
# included as best practice per the Phase A inspection's three-source CC0      #
# verification on 2026-06-12).                                                #
# --------------------------------------------------------------------------- #

CITATION_VERBATIM: str = (
    "Thorpe, A., Brodrick, P., Chadwick, D., Lopez, A., Villanueva-Weeks, C., "
    "Fahlen, J., Jensen, D., Bender, H., Vinckier, Q., Xiang, C., "
    "Olson-Duvall, W., Chlus, A., Lundeen, S., Thompson, D., & Green, R. "
    "(2026). EMIT L2B Estimated Methane Plume Complexes 60 m V002 [Data set]. "
    "NASA Land Processes Distributed Active Archive Center. "
    "https://doi.org/10.5067/EMIT/EMITL2BCH4PLM.002"
)

LICENSE: str = (
    "CC0 (NASA Earth Science Data and Information Policy default; "
    "verified verbatim three-source 2026-06-12 per Phase A inspection)"
)
SOURCE_URL: str = (
    "https://www.earthdata.nasa.gov/data/catalog/lpcloud-emitl2bch4plm-002"
)
DOI: str = "10.5067/EMIT/EMITL2BCH4PLM.002"
CMR_COLLECTION_ID: str = "C3242707413-LPCLOUD"


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )


def _find_plume_pairs(root: Path) -> list[tuple[Path, Optional[Path]]]:
    """Discover (cog_tif, geojson) pairs under ``root``.

    Returns a list of (tif_path, json_path or None) tuples. Dedupes
    case-insensitively (NTFS Windows lesson from 46th + 67th follow-ups).
    The GeoJSON sidecar may be absent for some plumes; the adapter
    handles that gracefully (mask synthesis falls back to threshold-only).
    """
    seen: set[Path] = set()
    out: list[tuple[Path, Optional[Path]]] = []
    for pat in ("EMIT_L2B_CH4PLM_002_*.tif", "EMIT_L2B_CH4PLM_002_*.TIF"):
        for tif_path in root.rglob(pat):
            resolved = tif_path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            # Look for paired .json (GeoJSON) sidecar next to the .tif
            candidate_json = tif_path.with_suffix(".json")
            json_path = candidate_json if candidate_json.is_file() else None
            out.append((tif_path, json_path))
    return sorted(out, key=lambda pair: pair[0])


def _parse_granule_id(tif_path: Path) -> Optional[tuple[str, str]]:
    """Parse ``(scene_timestamp, plume_id)`` from a granule filename.

    Expected pattern: ``EMIT_L2B_CH4PLM_002_<YYYYMMDDTHHMMSS>_<plume_id>``.
    Returns (scene_ts, plume_id) or None on parse failure.
    """
    m = re.search(
        r"EMIT_L2B_CH4PLM_002_(\d{8}T\d{6})_([A-Za-z0-9_]+)",
        tif_path.stem,
    )
    if m is None:
        return None
    return m.group(1), m.group(2)


def _read_cog(tif_path: Path) -> Optional[np.ndarray]:
    """Read EMIT COG (.tif) as 2-D float32. Uses rasterio."""
    try:
        import rasterio  # type: ignore[import-untyped]
    except ImportError:
        logging.error(
            "rasterio not installed; cannot read EMIT COG files. "
            "Add rasterio to requirements.txt."
        )
        return None
    try:
        with rasterio.open(tif_path) as src:
            if src.count != 1:
                logging.warning(
                    "EMIT COG %s has %d bands (expected 1 for L2B CH4 PLM); "
                    "using band 1.", tif_path.name, src.count,
                )
            arr = src.read(1).astype(np.float32, copy=False)
            if src.nodata is not None:
                arr = np.where(arr == src.nodata, 0.0, arr)
            arr = np.where(np.isnan(arr), 0.0, arr)
            return arr
    except Exception as e:
        logging.warning("failed to read EMIT COG %s: %s", tif_path, e)
        return None


def _read_geojson_properties(json_path: Path) -> dict:
    """Extract plume-complex properties from the GeoJSON sidecar.

    Returns a dict with whatever properties are present; the spec
    enumerates source_scenes / max_enhancement coords / emission_rate /
    uncertainty per the Phase A inspection notes. Returns empty dict on
    parse failure; the adapter still proceeds (properties are provenance,
    not mask-construction inputs in v1).
    """
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
    except Exception as e:
        logging.warning("failed to parse GeoJSON %s: %s", json_path, e)
        return {}
    # GeoJSON may be FeatureCollection or single Feature; extract the
    # first feature's properties either way.
    if payload.get("type") == "FeatureCollection":
        feats = payload.get("features", [])
        if not feats:
            return {}
        return dict(feats[0].get("properties", {}))
    if payload.get("type") == "Feature":
        return dict(payload.get("properties", {}))
    return {}


def _tile_plume(
    scene: np.ndarray, mask: np.ndarray, tile_hw: tuple[int, int], stride: int,
    *,
    neg_pos_ratio: float = DEFAULT_NEG_POS_RATIO,
    max_tiles: int = DEFAULT_MAX_TILES_PER_PLUME,
    rng: Optional[np.random.Generator] = None,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Tile a single plume's COG raster at fixed stride + sub-sample.

    Identical sampling discipline to the AVIRIS-NG adapter (56th-follow-up
    pattern): enumerate all tiles → partition positives vs negatives →
    keep all positives + sample neg_pos_ratio × len(positives) negatives →
    cap final count at max_tiles. Drops edge tiles.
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
                positives.append(
                    (scene[y0:y1, x0:x1].copy(), tile_mask.copy())
                )
            else:
                negatives.append(
                    (scene[y0:y1, x0:x1].copy(), tile_mask.copy())
                )

    n_neg_keep = int(len(positives) * neg_pos_ratio)
    if n_neg_keep < len(negatives):
        idx = rng.choice(len(negatives), size=n_neg_keep, replace=False)
        negatives = [negatives[i] for i in idx]

    out = positives + negatives
    if len(out) > max_tiles:
        pos_frac = len(positives) / max(len(out), 1)
        n_pos_final = max(1, int(max_tiles * pos_frac))
        n_neg_final = max_tiles - n_pos_final
        if len(positives) > n_pos_final:
            pos_idx = rng.choice(
                len(positives), size=n_pos_final, replace=False,
            )
            positives = [positives[i] for i in pos_idx]
        if len(negatives) > n_neg_final:
            neg_idx = rng.choice(
                len(negatives), size=n_neg_final, replace=False,
            )
            negatives = [negatives[i] for i in neg_idx]
        out = positives + negatives
    rng.shuffle(out)
    return out


def main(argv: Optional[list[str]] = None) -> int:
    _setup_logging()
    logger = logging.getLogger("adapt_emit_l2bch4plm_to_npz")

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--threshold-ppm-m",
        type=float,
        default=DEFAULT_PLUME_THRESHOLD_PPM_M,
        help=(
            f"Plume threshold (ppm·m) for binary mask. Default "
            f"{DEFAULT_PLUME_THRESHOLD_PPM_M} (matches AVIRIS-NG for "
            "direct comparability; EMIT noise floor may warrant a "
            "different value after empirical calibration)."
        ),
    )
    parser.add_argument(
        "--max-plumes",
        type=int,
        default=DEFAULT_MAX_PLUMES,
        help=(
            "Cap plume complexes processed (debug + sub-sample). Default: "
            "process all available plume granules under _external/emit_v002/."
        ),
    )
    parser.add_argument(
        "--val-fraction",
        type=float,
        default=0.10,
        help=(
            "Fraction of SOURCE SCENES held out for val split. Default 0.10. "
            "Per-scene (NOT per-plume) split — plumes from the same scene "
            "MUST be in the same partition to avoid scene-level spatial "
            "leakage."
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for the per-scene train/val partition.",
    )
    args = parser.parse_args(argv)

    if not SOURCE_DIR.is_dir():
        logger.error(
            "Source dir %s not found. Run the EDL-authenticated download "
            "first per ADR-0016's bulk-download dependency.",
            SOURCE_DIR,
        )
        return 2

    pairs = _find_plume_pairs(SOURCE_DIR)
    logger.info("discovered %d EMIT V002 plume granules under %s",
                len(pairs), SOURCE_DIR)
    if not pairs:
        logger.error(
            "no EMIT_L2B_CH4PLM_002_*.tif files found under %s. Verify the "
            "EDL bulk-download placed files at the expected per-plume path.",
            SOURCE_DIR,
        )
        return 2

    if args.max_plumes is not None:
        pairs = pairs[: args.max_plumes]
        logger.info("capped to first %d plumes per --max-plumes",
                    len(pairs))

    # Per-SCENE train/val partition. Group plumes by their scene
    # timestamp before splitting; plumes from the same scene go to the
    # same partition (no scene-level leakage).
    scene_to_pairs: dict[str, list[tuple[Path, Optional[Path]]]] = {}
    skipped_unparseable = 0
    for tif_path, json_path in pairs:
        parsed = _parse_granule_id(tif_path)
        if parsed is None:
            logger.warning(
                "could not parse granule_id from %s; skipping",
                tif_path.name,
            )
            skipped_unparseable += 1
            continue
        scene_ts, _plume_id = parsed
        scene_to_pairs.setdefault(scene_ts, []).append((tif_path, json_path))

    scenes = sorted(scene_to_pairs.keys())
    rng = np.random.default_rng(args.seed)
    shuffled_scenes = scenes[:]
    rng.shuffle(shuffled_scenes)
    n_val_scenes = max(1, int(len(shuffled_scenes) * args.val_fraction))
    val_scene_set = set(shuffled_scenes[:n_val_scenes])
    train_scene_set = set(shuffled_scenes[n_val_scenes:])
    logger.info(
        "per-scene partition: %d train scenes (%d plumes) / "
        "%d val scenes (%d plumes) (seed=%d)",
        len(train_scene_set),
        sum(len(scene_to_pairs[s]) for s in train_scene_set),
        len(val_scene_set),
        sum(len(scene_to_pairs[s]) for s in val_scene_set),
        args.seed,
    )

    threshold = float(args.threshold_ppm_m)
    logger.info("plume threshold (ppm·m): %.1f", threshold)

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    splits_stats: dict = {}

    for split_name, scene_set in [
        ("train", train_scene_set),
        ("val", val_scene_set),
    ]:
        split_dir = OUTPUT_ROOT / split_name
        split_dir.mkdir(parents=True, exist_ok=True)
        tile_count = 0
        plume_count = 0
        skipped_unreadable = 0
        positive_pixel_total = 0
        scene_pixel_total = 0
        per_plume_positive_pixels: list[int] = []
        sample_properties: list[dict] = []

        for scene_ts in sorted(scene_set):
            for tif_path, json_path in scene_to_pairs[scene_ts]:
                parsed = _parse_granule_id(tif_path)
                if parsed is None:
                    skipped_unreadable += 1
                    continue
                scene_ts_, plume_id = parsed
                scene = _read_cog(tif_path)
                if scene is None:
                    skipped_unreadable += 1
                    continue
                mask = (scene > threshold).astype(np.uint8)
                positives_in_plume = int(mask.sum())
                per_plume_positive_pixels.append(positives_in_plume)
                positive_pixel_total += positives_in_plume
                scene_pixel_total += int(mask.size)

                # Capture GeoJSON properties for provenance (first 5 per
                # split as MANIFEST sample; full properties not stored in
                # tile npz — provenance only).
                if json_path is not None and len(sample_properties) < 5:
                    props = _read_geojson_properties(json_path)
                    if props:
                        sample_properties.append({
                            "scene_ts": scene_ts_,
                            "plume_id": plume_id,
                            "geojson_properties": props,
                        })

                tiles = _tile_plume(
                    scene, mask, TILE_HW, TILE_STRIDE,
                    neg_pos_ratio=DEFAULT_NEG_POS_RATIO,
                    max_tiles=DEFAULT_MAX_TILES_PER_PLUME,
                    rng=rng,
                )
                for j, (tile, tile_mask) in enumerate(tiles):
                    out_path = (
                        split_dir
                        / f"tile_{scene_ts_}_{plume_id}_{j:06d}.npz"
                    )
                    np.savez_compressed(
                        out_path,
                        image=tile.astype(np.float32),
                        mask=tile_mask.astype(np.uint8),
                    )
                    tile_count += 1
                plume_count += 1

        splits_stats[split_name] = {
            "n_scenes": len(scene_set),
            "n_plumes": plume_count,
            "n_tiles_written": tile_count,
            "n_plumes_skipped_unreadable": skipped_unreadable,
            "positive_pixel_fraction_global": (
                positive_pixel_total / max(scene_pixel_total, 1)
            ),
            "positive_pixels_total": positive_pixel_total,
            "scene_pixels_total": scene_pixel_total,
            "per_plume_positive_pixels_min": (
                min(per_plume_positive_pixels)
                if per_plume_positive_pixels else 0
            ),
            "per_plume_positive_pixels_median": (
                int(np.median(per_plume_positive_pixels))
                if per_plume_positive_pixels else 0
            ),
            "per_plume_positive_pixels_max": (
                max(per_plume_positive_pixels)
                if per_plume_positive_pixels else 0
            ),
            "sample_geojson_properties": sample_properties,
        }
        logger.info(
            "split=%s scenes=%d plumes=%d tiles=%d positive_frac=%.4f",
            split_name, len(scene_set), plume_count, tile_count,
            splits_stats[split_name]["positive_pixel_fraction_global"],
        )

    wall_secs = time.perf_counter() - t0

    manifest: dict = {
        "source_corpus": (
            "NASA EMIT L2B Estimated Methane Plume Complexes 60m V002 "
            "(Thorpe et al. 2026)"
        ),
        "source_url": SOURCE_URL,
        "doi": DOI,
        "cmr_collection_id": CMR_COLLECTION_ID,
        "license": LICENSE,
        "license_verified_on_host_page_utc": "2026-06-12T00:00:00Z",
        "phase_a_inspection_report": (
            "docs/compliance/phase-a-emit-v002-2026-06-12.md"
        ),
        "citation_verbatim_voluntary_under_cc0": CITATION_VERBATIM,
        "adopted_per_adr": "ADR-0016",
        "framework_adr": "ADR-0015",
        "stage_1_predecessor_adr": "ADR-0011",
        "adapter_script": "scripts/adapt_emit_l2bch4plm_to_npz.py",
        "spatial_resolution_m": 60,
        "tile_hw": list(TILE_HW),
        "tile_stride": TILE_STRIDE,
        "tile_ground_area_km2_approx": round(
            (TILE_HW[0] * 60 / 1000) * (TILE_HW[1] * 60 / 1000), 3
        ),
        "channel_count": 1,
        "plume_threshold_ppm_m": threshold,
        "plume_threshold_note": (
            "First load-bearing adapter parameter. Derived binary mask = "
            "(emit_cog_ppm_m > threshold). The EMIT V002 matched-filter "
            "retrieval + manual review extracts plume complexes per the "
            "EMIT L2B GHG ATBD; threshold filters residual background "
            "retrieval noise within each plume granule. Same default "
            "value (200 ppm·m) as AVIRIS-NG Stage 1 for direct cross-"
            "instrument comparability; EMIT noise floor may warrant a "
            "different value after empirical calibration."
        ),
        "mask_synthesis_method_v1": "threshold-only (COG ppm·m > threshold)",
        "mask_synthesis_method_v2_planned": (
            "GeoJSON-polygon-constrained mask: rasterise the plume "
            "complex polygon over the COG's geotransform; intersect with "
            "threshold mask. Requires geopandas + rasterio.features "
            "integration. Flagged as a future improvement; v1 uses "
            "threshold-only for parity with AVIRIS-NG adapter."
        ),
        "per_scene_split_seed": args.seed,
        "per_scene_split_val_fraction": args.val_fraction,
        "skipped_unparseable_granule_ids": skipped_unparseable,
        "honest_scope_caveats": [
            "Per-scene train/val partition (NOT per-plume) — plumes from "
            "the same source scene go to the same partition to prevent "
            "scene-level spatial leakage.",
            "Binary supervised mask is derived from the COG ppm·m raster "
            "via threshold (v1). The GeoJSON polygon is captured in "
            "provenance but NOT used for mask construction in v1; v2 "
            "enhancement is planned (see 'mask_synthesis_method_v2_planned').",
            "60-meter resolution is lower than AVIRIS-NG's 3-10m. Per-tile "
            "feature density is correspondingly lower. The ADR-0016 "
            "promotion gate (F1 ≥ 0.80 cross-flight held-out) reflects "
            "this scale-of-task increase relative to AVIRIS-NG's "
            "in-distribution F1 = 0.99.",
            "EMIT L2B CH4 PLM uses manual review during plume complex "
            "extraction (per NASA's product description). Training labels "
            "carry the manual-review provenance — higher quality than "
            "purely derived labels but introduces an unmeasured-systematic-"
            "bias axis vs AVIRIS-NG's purely matched-filter retrieval.",
            "Class imbalance: plume pixels are well under 1% of scene "
            "pixels. Trainer MUST use class-imbalance-aware loss "
            "(focal-Tversky per ADR-0010; carryover from AVIRIS-NG + "
            "OgiPlumeUNet precedent).",
        ],
        "splits": splits_stats,
        "wall_clock_secs": wall_secs,
        "adapter_run_at_utc": (
            datetime.now(timezone.utc).isoformat(timespec="seconds")
        ),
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
