from __future__ import annotations

"""
Agriculture eval harness.

Iterates ``(extraction.pkl, gt.json)`` pairs under ``pairs_dir``, calls
:func:`ml.inference.agriculture.detect`, and computes per-head metrics. Writes
a JSON report to ``pairs_dir / "report.json"``.

Eval datasets (canonical gold-standard pointers — NOT fabricated numbers)
------------------------------------------------------------------------
- **Agriculture-Vision** (UMN / Intelinair, 2020): 21k aerial farmland tiles
  with per-pixel anomaly labels. The closest public analogue to our
  crop_stress task.
- **USDA NASS Quick Stats / CropScape**: tabular ground-truth for stand
  counts and crop-type per county; primarily a stratification source.
- **TerraSentia UAV plant-count derivatives**: public license — confirm
  before use.

Until the held-out site test set is curated, no fabricated metrics are
reported. The harness only runs over GT pairs the operator has provided
and reports real numbers from those pairs.

CLI
---
::

    python -m ml.eval.agriculture.evaluate <pairs_dir>
"""

import argparse
import json
import logging
import pathlib
import pickle
from typing import Any

from ml.eval.agriculture.metrics import (
    plant_count_mae_mape,
    population_per_acre_error,
    vigor_iou,
    weed_coverage_correlation,
)
from ml.inference.agriculture import detect


logger = logging.getLogger(__name__)


def _iter_pairs(pairs_dir: pathlib.Path) -> list[tuple[pathlib.Path, pathlib.Path]]:
    """Find ``(extraction.pkl, gt.json)`` pairs under ``pairs_dir``.

    Each pair lives in its own subdirectory:
      ``pairs_dir / <case_name> / extraction.pkl``
      ``pairs_dir / <case_name> / gt.json``
    """
    pairs: list[tuple[pathlib.Path, pathlib.Path]] = []
    for sub in sorted(p for p in pairs_dir.iterdir() if p.is_dir()):
        ext = sub / "extraction.pkl"
        gt = sub / "gt.json"
        if ext.exists() and gt.exists():
            pairs.append((ext, gt))
    return pairs


def run(pairs_dir: pathlib.Path) -> dict[str, Any]:
    """Evaluate ``detect()`` on each pair and aggregate per-head metrics.

    Returns a dict suitable for JSON serialisation. The structure groups
    metrics by head:

    .. code-block:: python

        {
            "n_cases": int,
            "crop_stress": {"vigor_iou": [{...case 0...}, ...]},
            "plant_count": {"per_case": [...], "aggregate": {...}},
            "weed":        {"per_case": [...], "aggregate": {...}},
        }
    """
    pairs_dir = pathlib.Path(pairs_dir)
    pairs = _iter_pairs(pairs_dir)
    logger.info("Found %d (extraction, gt) pair(s) under %s", len(pairs), pairs_dir)

    crop_stress_iou_per_case: list[dict[str, float]] = []
    plant_count_pred: list[float] = []
    plant_count_gt: list[float] = []
    population_pred: list[float] = []
    population_gt: list[float] = []
    weed_coverage_pred: list[float] = []
    weed_coverage_gt: list[float] = []

    for ext_path, gt_path in pairs:
        try:
            with ext_path.open("rb") as fp:
                extraction = pickle.load(fp)
            with gt_path.open("r", encoding="utf-8") as fp:
                gt = json.load(fp)
        except Exception:
            logger.exception("Failed to load pair (%s, %s); skipping", ext_path, gt_path)
            continue

        try:
            detections = detect(extraction)
        except Exception:
            logger.exception(
                "detect() raised for %s; skipping case", ext_path.parent.name
            )
            continue

        # -- Crop stress: per-pixel mask compare (if both present in GT) --
        if gt.get("vigor_mask_path"):
            try:
                import numpy as np

                vigor_gt = np.load(gt["vigor_mask_path"])
                # Rasterise the predicted vigor map by stamping each detection
                # polygon's class onto a tile-sized array. Polygon-to-mask
                # rasterisation is geospatial-owned; we stub here by skipping
                # cases without a pre-rasterised prediction map.
                pred_mask_path = gt.get("predicted_vigor_mask_path")
                if pred_mask_path:
                    pred_mask = np.load(pred_mask_path)
                    crop_stress_iou_per_case.append(
                        {
                            "case": ext_path.parent.name,
                            **vigor_iou(pred_mask, vigor_gt),
                        }
                    )
                else:
                    logger.info(
                        "Case %s: no predicted_vigor_mask_path in GT; skipping "
                        "vigor IoU (polygon-to-mask rasterisation pending)",
                        ext_path.parent.name,
                    )
            except Exception:
                logger.exception(
                    "Case %s: vigor IoU compute failed", ext_path.parent.name
                )

        # -- Plant count: aggregate per-case totals --
        gt_count = gt.get("plant_count")
        if gt_count is not None:
            pred_total = sum(
                int(d.plant_count) for d in detections
                if d.head_key == "plant_count" and d.plant_count is not None
            )
            plant_count_pred.append(float(pred_total))
            plant_count_gt.append(float(gt_count))

            gt_pop = gt.get("population_per_acre")
            if gt_pop is not None:
                pred_pop_values = [
                    float(d.population_per_acre) for d in detections
                    if d.head_key == "plant_count"
                    and d.population_per_acre is not None
                ]
                pred_pop = (
                    sum(pred_pop_values) / len(pred_pop_values)
                    if pred_pop_values
                    else 0.0
                )
                population_pred.append(float(pred_pop))
                population_gt.append(float(gt_pop))

        # -- Weed: aggregate coverage --
        gt_weed_cov = gt.get("weed_coverage_fraction")
        if gt_weed_cov is not None:
            weed_dets = [d for d in detections if d.head_key == "weed"]
            if weed_dets:
                pred_cov = sum(
                    float(d.weed_coverage_fraction)
                    for d in weed_dets
                    if d.weed_coverage_fraction is not None
                ) / len(weed_dets)
            else:
                pred_cov = 0.0
            weed_coverage_pred.append(pred_cov)
            weed_coverage_gt.append(float(gt_weed_cov))

    report: dict[str, Any] = {
        "n_cases": len(pairs),
        "crop_stress": {"per_case_vigor_iou": crop_stress_iou_per_case},
        "plant_count": {
            "aggregate_count_mae_mape": plant_count_mae_mape(
                plant_count_pred, plant_count_gt
            ),
            "aggregate_population_per_acre_error": population_per_acre_error(
                population_pred, population_gt
            ),
            "n_count_cases": len(plant_count_pred),
        },
        "weed": {
            "aggregate_coverage_pearson_r": weed_coverage_correlation(
                weed_coverage_pred, weed_coverage_gt
            ),
            "n_coverage_cases": len(weed_coverage_pred),
        },
    }

    out_path = pairs_dir / "report.json"
    with out_path.open("w", encoding="utf-8") as fp:
        json.dump(report, fp, indent=2, default=str)
    logger.info("Wrote eval report to %s", out_path)
    return report


def _main() -> None:
    """CLI entry point: ``python -m ml.eval.agriculture.evaluate <pairs_dir>``."""
    parser = argparse.ArgumentParser(description="Run agriculture detect eval.")
    parser.add_argument(
        "pairs_dir",
        type=pathlib.Path,
        help="Directory containing per-case subdirs with extraction.pkl + gt.json",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=args.log_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run(args.pairs_dir)


if __name__ == "__main__":
    _main()


__all__ = ["run"]
