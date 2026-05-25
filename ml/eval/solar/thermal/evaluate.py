from __future__ import annotations

"""
Evaluation harness for solar PV thermal-defect detection heads.

Documented benchmark target: the **NREL InfraRed Solar Module Anomaly
Dataset** (IRSAD-like). IRSAD provides per-cell labelled IR module crops
covering single-cell hotspots, multi-cell clusters, bypass-diode signatures,
PID, and soiling. **Do NOT fabricate performance numbers anywhere in this
harness.** All metric tables shipped to customers, asset owners, or model
cards must come from runs of this script against IRSAD-derived (or
equivalent documented) ground truth.

Directory layout consumed
-------------------------
The harness expects ``pairs_dir`` to contain one or more ``<id>.extraction.pkl``
files (pickled ``SolarThermalExtraction`` objects) and matching
``<id>.gt.json`` files. Each ground-truth JSON has the shape::

    {
      "polygons":   [GeoJSON Polygon, ...],     # WGS84
      "delta_t_c":  [float | null, ...],        # signed °C deltas
      "pattern_hints": ["single_cell", ...],    # IEC class slugs (optional)
      "capture_ts": "2026-05-20T12:00:00Z"      # optional, ISO 8601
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

from ml.eval.solar.thermal.metrics import (
    delta_t_mae,
    detection_latency_histogram,
    hotspot_instance_f1,
)
from ml.inference.solar.thermal.config import load_iec_thresholds
from ml.inference.solar.thermal.detect import detect


logger = logging.getLogger(__name__)


def _load_gt(path: pathlib.Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _gt_polygons(gt: dict) -> list:
    return [shape(p) for p in gt.get("polygons", [])]


def run(pairs_dir: pathlib.Path) -> dict:
    """Run the eval harness over a directory of (extraction, gt) pairs.

    The returned dict (also written to ``eval_report.json``) records
    per-pair metrics plus an aggregate summary keyed by ``head_key``
    (``hotspot`` / ``soiling``). The summary deliberately separates the two
    heads because soiling is a recall-leaning rule-based detector and
    hotspots are precision-leaning; a single roll-up would be misleading.
    """
    pairs_dir = pathlib.Path(pairs_dir)
    if not pairs_dir.is_dir():
        raise NotADirectoryError(f"pairs_dir does not exist: {pairs_dir}")

    # Sanity-log the IEC thresholds so the report carries the context used
    # downstream by tnv/classify.py. We do NOT use them for classification.
    try:
        iec_thresholds = load_iec_thresholds()
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("could not load IEC thresholds for report context: %s", exc)
        iec_thresholds = {}

    extractions = sorted(pairs_dir.glob("*.extraction.pkl"))
    per_pair_results: list[dict] = []
    latency_events: list[dict] = []
    per_head: dict[str, dict[str, list]] = {}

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
        gt_deltas = gt.get("delta_t_c", [None] * len(gt_polys))

        emit_ts = datetime.now(timezone.utc)
        detections = detect(extraction)

        # Bucket per head to avoid mixing soiling-recall into hotspot-precision.
        for head_key in ("hotspot", "soiling"):
            head_dets = [d for d in detections if d.head_key == head_key]
            pred_polys = [d.geometry for d in head_dets]
            pred_deltas = [d.delta_t_c for d in head_dets]

            instance_metrics = hotspot_instance_f1(pred_polys, gt_polys)
            delta_metrics = delta_t_mae(pred_deltas, gt_deltas)

            bucket = per_head.setdefault(
                head_key,
                {
                    "instance_precision": [],
                    "instance_recall": [],
                    "instance_f1": [],
                    "delta_t_mae": [],
                    "delta_t_rmse": [],
                },
            )
            bucket["instance_precision"].append(instance_metrics["precision"])
            bucket["instance_recall"].append(instance_metrics["recall"])
            bucket["instance_f1"].append(instance_metrics["f1"])
            if not np.isnan(delta_metrics["mae"]):
                bucket["delta_t_mae"].append(delta_metrics["mae"])
            if not np.isnan(delta_metrics["rmse"]):
                bucket["delta_t_rmse"].append(delta_metrics["rmse"])

            per_pair_results.append(
                {
                    "pair_id": pair_id,
                    "head_key": head_key,
                    "n_pred": len(pred_polys),
                    "n_gt": len(gt_polys),
                    "instance_metrics": instance_metrics,
                    "delta_metrics": delta_metrics,
                }
            )

        if "capture_ts" in gt:
            try:
                cap_ts = datetime.fromisoformat(gt["capture_ts"].replace("Z", "+00:00"))
                latency_events.append({"capture_ts": cap_ts, "emit_ts": emit_ts})
            except Exception:  # pragma: no cover - tolerate bad GT format
                pass

    aggregate: dict[str, Any] = {}
    for head_key, bucket in per_head.items():
        aggregate[head_key] = {
            metric: (float(np.mean(vals)) if vals else None)
            for metric, vals in bucket.items()
        }

    report: dict[str, Any] = {
        "benchmark_target": "NREL InfraRed Solar Module Anomaly Dataset (IRSAD-like)",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "n_pairs_evaluated": len({r["pair_id"] for r in per_pair_results}),
        "per_pair": per_pair_results,
        "per_head_aggregate": aggregate,
        "latency": detection_latency_histogram(latency_events),
        "iec_thresholds_for_context": iec_thresholds,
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
            "usage: python -m ml.eval.solar.thermal.evaluate <pairs_dir>",
            file=sys.stderr,
        )
        return 2
    run(pathlib.Path(argv[1]))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(_main(sys.argv))


__all__ = ["run"]
