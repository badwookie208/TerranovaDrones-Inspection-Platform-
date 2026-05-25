from __future__ import annotations

"""
Evaluation harness for electrical-substation inspection heads.

Documented benchmark target: the **IEEE PES Substation Inspection
benchmarks** (Power & Energy Society benchmark suite for substation
inspection imagery; encompasses thermal-IR component classification,
NETA-tagged defect candidates, UV/corona-confirmed discharge sites, and
vegetation-encroachment annotations). **Do NOT fabricate performance
numbers anywhere in this harness.** All metric tables shipped to
customers, asset owners, or model cards must come from runs of this
script against IEEE PES (or equivalent documented) ground truth.

Directory layout consumed
-------------------------
The harness expects ``pairs_dir`` to contain one or more
``<id>.extraction.pkl`` files (pickled ``SubstationExtraction`` objects)
and matching ``<id>.gt.json`` files. Each ground-truth JSON has the
shape::

    {
      "polygons":             [GeoJSON Polygon, ...],     # WGS84
      "component_classes":    ["bushing", ...],           # per polygon
      "delta_t_phase_c":      [float | null, ...],
      "severity_tiers":       ["minor", null, ...],       # NETA slugs / None
      "discharge_intensities":[float | null, ...],        # photons/min, corona only
      "head_keys":            ["component", "thermal_anomaly", ...]
    }

The harness emits ``<pairs_dir>/eval_report.json``.
"""

import json
import logging
import pathlib
import pickle
import sys
from datetime import datetime, timezone
from typing import Any

import numpy as np
from shapely.geometry import shape

from ml.eval.substation.metrics import (
    anomaly_f1,
    component_classification_accuracy,
    corona_severity_mae,
    neta_tier_confusion_matrix,
)
from ml.inference.substation.detect import detect


logger = logging.getLogger(__name__)


def _load_gt(path: pathlib.Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _gt_polygons(gt: dict) -> list:
    return [shape(p) for p in gt.get("polygons", [])]


def run(pairs_dir: pathlib.Path) -> dict:
    """Run the eval harness over a directory of (extraction, gt) pairs.

    Returns and persists a JSON report keyed by ``head_key`` so the
    component / thermal-anomaly / corona / vegetation slices are not
    mixed (a single rollup would be misleading — corona-recall and
    component-precision optimise in different directions).
    """
    pairs_dir = pathlib.Path(pairs_dir)
    if not pairs_dir.is_dir():
        raise NotADirectoryError(f"pairs_dir does not exist: {pairs_dir}")

    extractions = sorted(pairs_dir.glob("*.extraction.pkl"))
    per_pair_results: list[dict] = []
    aggregate: dict[str, Any] = {}

    # Collect across pairs for the global metrics.
    global_component_pred: list[str] = []
    global_component_gt: list[str] = []
    global_tier_pred: list[Any] = []
    global_tier_gt: list[Any] = []
    global_corona_pred: list[Any] = []
    global_corona_gt: list[Any] = []

    for ext_path in extractions:
        pair_id = ext_path.name.replace(".extraction.pkl", "")
        gt_path = pairs_dir / f"{pair_id}.gt.json"
        if not gt_path.exists():
            logger.warning("missing GT for %s; skipping", pair_id)
            continue

        try:
            with ext_path.open("rb") as f:
                extraction = pickle.load(f)
        except Exception as exc:
            logger.error("failed to load extraction %s: %s", ext_path, exc)
            continue

        gt = _load_gt(gt_path)
        gt_polys = _gt_polygons(gt)
        gt_component_classes = list(gt.get("component_classes", []))
        gt_severity_tiers = list(gt.get("severity_tiers", []))
        gt_discharge = list(gt.get("discharge_intensities", []))

        detections = detect(extraction)

        # Bucket per head to avoid mixing different head priors.
        for head_key in ("component", "thermal_anomaly", "corona", "vegetation"):
            head_dets = [d for d in detections if d.head_key == head_key]
            pred_polys = [d.geometry for d in head_dets]

            instance_metrics = anomaly_f1(pred_polys, gt_polys)

            entry: dict[str, Any] = {
                "pair_id": pair_id,
                "head_key": head_key,
                "n_pred": len(pred_polys),
                "n_gt": len(gt_polys),
                "instance_metrics": instance_metrics,
            }

            # Per-head extra metrics computed where applicable.
            if head_key == "component":
                pred_classes = [d.component_class for d in head_dets]
                # Align lengths by trimming/padding the shorter side with
                # ``"unknown"`` so per-class P/R is computable even when
                # the matched counts differ. A more sophisticated harness
                # would Hungarian-match polygon-to-class first; the
                # scaffold uses index alignment.
                n = max(len(pred_classes), len(gt_component_classes))
                pp = list(pred_classes) + ["unknown"] * (n - len(pred_classes))
                gg = list(gt_component_classes) + ["unknown"] * (
                    n - len(gt_component_classes)
                )
                cls_metrics = component_classification_accuracy(pp, gg)
                entry["classification_metrics"] = cls_metrics
                global_component_pred.extend(pp)
                global_component_gt.extend(gg)

            if head_key == "thermal_anomaly":
                pred_tiers = [d.severity_tier for d in head_dets]
                n = max(len(pred_tiers), len(gt_severity_tiers))
                pt = list(pred_tiers) + [None] * (n - len(pred_tiers))
                gt_t = list(gt_severity_tiers) + [None] * (
                    n - len(gt_severity_tiers)
                )
                cm = neta_tier_confusion_matrix(pt, gt_t)
                entry["neta_confusion_matrix"] = cm
                global_tier_pred.extend(pt)
                global_tier_gt.extend(gt_t)

            if head_key == "corona":
                pred_intensities = [d.discharge_intensity for d in head_dets]
                n = max(len(pred_intensities), len(gt_discharge))
                pi = list(pred_intensities) + [None] * (n - len(pred_intensities))
                gi = list(gt_discharge) + [None] * (n - len(gt_discharge))
                mae = corona_severity_mae(pi, gi)
                entry["corona_intensity_mae"] = (
                    float(mae) if not np.isnan(mae) else None
                )
                global_corona_pred.extend(pi)
                global_corona_gt.extend(gi)

            per_pair_results.append(entry)

    # Global rollups across all pairs.
    aggregate["component_classification"] = component_classification_accuracy(
        global_component_pred, global_component_gt
    )
    aggregate["neta_tier_confusion_matrix"] = neta_tier_confusion_matrix(
        global_tier_pred, global_tier_gt
    )
    aggregate_corona_mae = corona_severity_mae(global_corona_pred, global_corona_gt)
    aggregate["corona_intensity_mae"] = (
        float(aggregate_corona_mae)
        if not np.isnan(aggregate_corona_mae)
        else None
    )

    report: dict[str, Any] = {
        "benchmark_target": "IEEE PES Substation Inspection benchmarks",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "n_pairs_evaluated": len({r["pair_id"] for r in per_pair_results}),
        "per_pair": per_pair_results,
        "aggregate": aggregate,
    }

    out_path = pairs_dir / "eval_report.json"
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    logger.info("wrote %s", out_path)
    return report


def _main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO)
    if len(argv) != 2:
        print(
            "usage: python -m ml.eval.substation.evaluate <pairs_dir>",
            file=sys.stderr,
        )
        return 2
    run(pathlib.Path(argv[1]))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(_main(sys.argv))


__all__ = ["run"]
