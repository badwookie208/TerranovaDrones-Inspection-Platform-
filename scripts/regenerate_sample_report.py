"""
Regenerate the sample inspection report PDF.

Reads the existing anomalies.json from the demo site, runs the post-
salvage production-loss pipeline (which populates `priority` +
`annual_loss_usd` per ANOMALY and `p1_recoverable_annual_usd` +
`by_class[i].priority` on the SUMMARY), then calls tnv.report.generate()
to produce the HTML + PDF.

Reusable: re-run any time the report template or loss-calc logic changes
to refresh the canonical sample artifact under
sites/permian-demo-block-a-2026-05-18/deliverable/.

Run:
    python scripts/regenerate_sample_report.py
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

# Resolve repo root + put on path so tnv.* imports work when run as a script.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tnv.classify import ClassifiedAnomaly, severity_to_priority
from tnv.production_loss import LossModel, compute_per_anomaly_loss, summarize
from tnv.report import generate


SAMPLE_SITE = REPO_ROOT / "sites" / "permian-demo-block-a-2026-05-18"


def _load_loss_model(site_cfg: dict) -> LossModel:
    lm = site_cfg["loss_model"]
    return LossModel(
        module_w_dc=lm["module_w_dc"],
        specific_yield_kwh_per_kw=lm["specific_yield_kwh_per_kw"],
        tariff_usd_per_kwh=lm["tariff_usd_per_kwh"],
        performance_ratio=lm.get("performance_ratio", 0.83),
        default_string_size=lm.get("default_string_size", 28),
    )


def _reconstitute(d: dict) -> ClassifiedAnomaly:
    """Reconstitute a ClassifiedAnomaly from a pre-salvage JSON dict.

    Pre-salvage JSON lacks `priority` and `annual_loss_usd`. We derive
    `priority` from `severity` via the new SEVERITY_TO_PRIORITY map;
    `annual_loss_usd` is filled in downstream by compute_per_anomaly_loss.
    """
    return ClassifiedAnomaly(
        id=d["id"],
        lat=d["lat"],
        lon=d["lon"],
        delta_t_c=d["delta_t_c"],
        class_slug=d["class_slug"],
        class_name=d["class_name"],
        severity=d["severity"],
        confidence=d["confidence"],
        recommended_action=d["recommended_action"],
        production_derate=d["production_derate"],
        address=d["address"],
        rgb_thumbnail=d.get("rgb_thumbnail"),
        thermal_thumbnail=d.get("thermal_thumbnail"),
        kw_affected=d.get("kw_affected", 0.0),
        priority=severity_to_priority(d["severity"]),
    )


def main() -> int:
    if not SAMPLE_SITE.is_dir():
        print(f"ERROR: sample site not found at {SAMPLE_SITE}", file=sys.stderr)
        return 1

    site_toml = SAMPLE_SITE / "site.toml"
    anomalies_json = SAMPLE_SITE / "analysis" / "anomalies.json"

    with open(site_toml, "rb") as f:
        site_cfg = tomllib.load(f)
    with open(anomalies_json, encoding="utf-8") as f:
        raw_records = json.load(f)

    model = _load_loss_model(site_cfg)
    anomalies = [_reconstitute(d) for d in raw_records]
    print(f"Loaded {len(anomalies)} anomalies from {anomalies_json}")

    # Populate kw_affected + annual_loss_usd per anomaly (post-salvage).
    compute_per_anomaly_loss(anomalies, model)

    # Build the executive summary (now includes p1_recoverable_annual_usd +
    # priority per by_class row).
    summary = summarize(anomalies, model)
    print(f"P0+P1 recoverable: ${summary['p1_recoverable_annual_usd']:,.0f}")
    print(f"Total annual loss: ${summary['annual_revenue_loss_usd']:,.0f}")

    # Write back to the analysis directory.
    out_anomalies = [a.to_dict() for a in anomalies]
    with open(anomalies_json, "w", encoding="utf-8") as f:
        json.dump(out_anomalies, f, indent=2)
    summary_json = SAMPLE_SITE / "analysis" / "summary.json"
    with open(summary_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"Wrote: {anomalies_json}")
    print(f"Wrote: {summary_json}")

    # Render HTML + PDF.
    pdf_path = generate(SAMPLE_SITE)
    print(f"PDF: {pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
