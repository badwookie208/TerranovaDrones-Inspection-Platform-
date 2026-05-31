"""
Pipeline driver: reads a site directory, runs classify -> production_loss ->
punchlist exports, and writes analysis/anomalies.json + analysis/summary.json
so tnv.report can produce the customer PDF.

Inputs expected in <site_dir>/:
    site.toml                            - filled in by tnv-new-site.ps1 + operator
    analysis/raw_anomalies.json          - list of raw anomaly observations
                                           (output of tnv.detect, or hand-crafted
                                           for synthetic tests)

Outputs written:
    analysis/anomalies.json              - list of ClassifiedAnomaly dicts (for report)
    analysis/summary.json                - aggregated summary (for report)
    deliverable/<id>-anomalies.xlsx
    deliverable/<id>-anomalies.geojson
    deliverable/<id>-anomalies.kml

Run as module:
    python -m tnv.analyze <site_dir>
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

from .classify import RawAnomaly, ClassifiedAnomaly, classify
from .production_loss import LossModel, compute_per_anomaly_loss, summarize
from .punchlist import export_all


def _load_raw_anomalies(path: Path) -> list[RawAnomaly]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    out = []
    for d in data:
        out.append(RawAnomaly(
            id=d["id"],
            lat=d["lat"],
            lon=d["lon"],
            delta_t_c=d["delta_t_c"],
            module_id=d.get("module_id"),
            inverter_id=d.get("inverter_id"),
            string_id=d.get("string_id"),
            pattern_hints=d.get("pattern_hints", []),
            rgb_thumbnail=d.get("rgb_thumbnail"),
            thermal_thumbnail=d.get("thermal_thumbnail"),
        ))
    return out


def _load_site_cfg(site_dir: Path) -> dict:
    with open(site_dir / "site.toml", "rb") as f:
        return tomllib.load(f)


def run(site_dir: Path) -> dict:
    site_dir = site_dir.resolve()
    cfg = _load_site_cfg(site_dir)

    raw_path = site_dir / "analysis" / "raw_anomalies.json"
    if not raw_path.exists():
        raise FileNotFoundError(
            f"No raw anomalies at {raw_path}. "
            "Run tnv.detect first (week 2 deliverable), or place a hand-crafted "
            "raw_anomalies.json here for testing."
        )
    raws = _load_raw_anomalies(raw_path)

    # 1. Classify
    classified = classify(raws)

    # 2. Production loss
    lm = LossModel(
        module_w_dc=float(cfg["loss_model"]["module_w_dc"]),
        specific_yield_kwh_per_kw=float(cfg["loss_model"]["specific_yield_kwh_per_kw"]),
        tariff_usd_per_kwh=float(cfg["loss_model"]["tariff_usd_per_kwh"]),
        performance_ratio=float(cfg["loss_model"].get("performance_ratio", 0.83)),
    )
    classified = compute_per_anomaly_loss(classified, lm)
    summary = summarize(classified, lm)

    # 3. Write JSON for report.py
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    anomalies_json = analysis_dir / "anomalies.json"
    summary_json = analysis_dir / "summary.json"
    anomalies_json.write_text(
        json.dumps([a.to_dict() for a in classified], indent=2),
        encoding="utf-8",
    )
    summary_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # 4. Export punchlist formats
    deliverable_dir = site_dir / "deliverable"
    deliverable_dir.mkdir(parents=True, exist_ok=True)
    exports = export_all(
        classified,
        deliverable_dir,
        short_id=cfg["site"]["short_id"],
        site_name=cfg["site"]["name"],
        site_toml=cfg,
        site_dir=site_dir,
    )

    return {
        "anomalies_json": str(anomalies_json),
        "summary_json": str(summary_json),
        "exports": {k: str(v) for k, v in exports.items()},
        "anomaly_count": summary["anomaly_count"],
        "annual_loss_usd": summary["annual_revenue_loss_usd"],
    }


def cli() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if len(sys.argv) != 2:
        print("usage: python -m tnv.analyze <site_dir>", file=sys.stderr)
        return 2
    site_dir = Path(sys.argv[1])
    if not site_dir.is_dir():
        print(f"Not a directory: {site_dir}", file=sys.stderr)
        return 2
    result = run(site_dir)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
