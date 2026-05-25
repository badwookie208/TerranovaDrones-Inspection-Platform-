from __future__ import annotations

"""
Evaluation harness for methane-plume detection heads.

Documented gold-standard benchmark target: the **Stanford METEC** (Methane
Emissions Technology Evaluation Centre) controlled-release dataset. METEC
provides known-rate releases under documented meteorology and is the only
honest way to calibrate confidence and leak-rate estimates. **Do NOT fabricate
performance numbers anywhere in this harness.** All metric tables shipped to
customers, regulators or model cards must come from runs of this script
against METEC-derived ground truth (or other documented controlled-release
data with equivalent metadata).

Directory layout consumed
-------------------------
The harness expects ``pairs_dir`` to contain one or more ``<id>.extraction.pkl``
files (pickled ``MethaneExtraction`` objects) and matching ``<id>.gt.json``
files. Each ground-truth JSON has the shape::

    {
      "polygons":   [GeoJSON Polygon, ...],     # WGS84
      "rates_kg_hr":[float | null, ...],        # same order as polygons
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

from ml.inference.oil_gas.methane.detect import detect
from ml.eval.oil_gas.methane.metrics import (
    detection_latency_histogram,
    plume_instance_f1,
    rate_mae_mape,
)


logger = logging.getLogger(__name__)


def _load_gt(path: pathlib.Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _gt_polygons(gt: dict) -> list:
    return [shape(p) for p in gt.get("polygons", [])]


def run(pairs_dir: pathlib.Path) -> dict:
    """Run the eval harness over a directory of (extraction, gt) pairs.

    The returned dict (also written to ``eval_report.json``) records per-pair
    metrics plus an aggregate summary. The summary deliberately separates
    per-sensor breakdowns because OGI / TDLAS / hyperspectral have very
    different precision-recall characteristics and a single roll-up would be
    misleading.
    """
    pairs_dir = pathlib.Path(pairs_dir)
    if not pairs_dir.is_dir():
        raise NotADirectoryError(f"pairs_dir does not exist: {pairs_dir}")

    extractions = sorted(pairs_dir.glob("*.extraction.pkl"))
    per_pair_results: list[dict] = []
    latency_events: list[dict] = []

    # Aggregates per sensor.
    per_sensor: dict[str, dict[str, list]] = {}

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
        gt_rates = gt.get("rates_kg_hr", [None] * len(gt_polys))

        emit_ts = datetime.now(timezone.utc)
        detections = detect(extraction)
        pred_polys = [d.geometry for d in detections]
        pred_rates = [d.estimated_leak_rate_kg_hr for d in detections]

        instance_metrics = plume_instance_f1(pred_polys, gt_polys)
        rate_metrics = rate_mae_mape(pred_rates, gt_rates)

        if "capture_ts" in gt:
            try:
                cap_ts = datetime.fromisoformat(gt["capture_ts"].replace("Z", "+00:00"))
                latency_events.append(
                    {"capture_ts": cap_ts, "emit_ts": emit_ts}
                )
            except Exception:  # pragma: no cover - tolerate bad GT format
                pass

        sensor = extraction.sensor_type
        bucket = per_sensor.setdefault(
            sensor,
            {
                "instance_precision": [],
                "instance_recall": [],
                "instance_f1": [],
                "rate_mae": [],
                "rate_mape": [],
            },
        )
        bucket["instance_precision"].append(instance_metrics["precision"])
        bucket["instance_recall"].append(instance_metrics["recall"])
        bucket["instance_f1"].append(instance_metrics["f1"])
        if not np.isnan(rate_metrics["mae"]):
            bucket["rate_mae"].append(rate_metrics["mae"])
        if not np.isnan(rate_metrics["mape"]):
            bucket["rate_mape"].append(rate_metrics["mape"])

        per_pair_results.append(
            {
                "pair_id": pair_id,
                "sensor_type": sensor,
                "n_pred": len(pred_polys),
                "n_gt": len(gt_polys),
                "instance_metrics": instance_metrics,
                "rate_metrics": rate_metrics,
            }
        )

    # Aggregate.
    aggregate: dict[str, Any] = {}
    for sensor, bucket in per_sensor.items():
        aggregate[sensor] = {
            metric: (float(np.mean(vals)) if vals else None)
            for metric, vals in bucket.items()
        }

    report: dict[str, Any] = {
        "benchmark_target": "Stanford METEC controlled-release",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "n_pairs_evaluated": len(per_pair_results),
        "per_pair": per_pair_results,
        "per_sensor_aggregate": aggregate,
        "latency": detection_latency_histogram(latency_events),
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
            "usage: python -m ml.eval.oil_gas.methane.evaluate <pairs_dir>",
            file=sys.stderr,
        )
        return 2
    run(pathlib.Path(argv[1]))
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(_main(sys.argv))


__all__ = ["run"]
