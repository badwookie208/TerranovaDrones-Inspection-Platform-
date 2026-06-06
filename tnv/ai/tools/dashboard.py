"""Per-customer fleet rollup tool.

PR δ''.2 of the adaptive-assistant arc. The model invokes this when
the operator asks questions like "how many sites does this customer
have", "what's the total recoverable loss across this customer's
fleet", "which of this customer's sites has the most P0 anomalies".

Read-only — walks ``<repo>/sites/*/site.toml`` filtering by the
customer's slug, aggregates ``analysis/summary.json`` for each
matching site, returns the totals. Doesn't open the audit log or
detection records; mid-cardinality (one read per site;
small-customer-fleet typical).
"""
from __future__ import annotations

import json
import logging
import tomllib
from pathlib import Path

from ._types import ToolDef

logger = logging.getLogger(__name__)

#: Tool name for the registry / Anthropic SDK.
COMPUTE_ROLLUP_TOOL_NAME = "dashboard.compute_rollup"


def compute_rollup_tool(
    repo_root: str,
    *,
    customer_slug: str,
) -> dict:
    """Aggregate per-site rollup metrics for *customer_slug* across
    every inspection under ``<repo_root>/sites/``.

    Returns a dict with ``site_count`` /
    ``total_anomaly_count`` / ``total_high_severity_count`` /
    ``total_affected_kw`` / ``total_p1_recoverable_annual_usd`` /
    ``sites`` (per-site mini-records) / ``customer_slug``.

    Best-effort: every IO failure (missing site.toml, malformed
    summary.json, non-existent repo root) falls through to "no
    sites found" rather than raising.
    """
    root = Path(repo_root)
    sites_dir = root / "sites"
    if not sites_dir.is_dir():
        return _empty(customer_slug)

    matched_sites: list[dict] = []
    total_anomalies = 0
    total_high_sev = 0
    total_affected_kw = 0.0
    total_recoverable = 0.0

    for site_dir in sorted(sites_dir.iterdir()):
        if not site_dir.is_dir():
            continue
        site_toml_path = site_dir / "site.toml"
        if not site_toml_path.is_file():
            continue
        try:
            with open(site_toml_path, "rb") as f:
                site_cfg = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            logger.debug(
                "compute_rollup_tool: skipping unreadable %s: %s",
                site_toml_path, exc,
            )
            continue
        customer_block = site_cfg.get("customer")
        if not isinstance(customer_block, dict):
            continue
        slug = customer_block.get("slug")
        if not isinstance(slug, str) or slug.strip() != customer_slug:
            continue

        summary = _read_summary(site_dir)
        site_block = site_cfg.get("site") if isinstance(site_cfg.get("site"), dict) else {}
        flight_block = site_cfg.get("flight") if isinstance(site_cfg.get("flight"), dict) else {}

        anomaly_count = _int_or_zero(summary.get("anomaly_count"))
        high_sev = _int_or_zero(summary.get("high_severity_count"))
        affected_kw = _float_or_zero(summary.get("affected_kw"))
        recoverable = _float_or_zero(summary.get("p1_recoverable_annual_usd"))

        total_anomalies += anomaly_count
        total_high_sev += high_sev
        total_affected_kw += affected_kw
        total_recoverable += recoverable

        matched_sites.append({
            "short_id": _str_or_empty(site_block.get("short_id")) or site_dir.name,
            "name": _str_or_empty(site_block.get("name")),
            "flight_date": _str_or_empty(flight_block.get("date")),
            "anomaly_count": anomaly_count,
            "high_severity_count": high_sev,
            "p1_recoverable_annual_usd": recoverable,
        })

    return {
        "customer_slug": customer_slug,
        "site_count": len(matched_sites),
        "total_anomaly_count": total_anomalies,
        "total_high_severity_count": total_high_sev,
        "total_affected_kw": round(total_affected_kw, 2),
        "total_p1_recoverable_annual_usd": round(total_recoverable, 2),
        "sites": matched_sites,
    }


def _read_summary(site_dir: Path) -> dict:
    """Best-effort summary.json read. Empty dict on any failure."""
    path = site_dir / "analysis" / "summary.json"
    if not path.is_file():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _empty(customer_slug: str) -> dict:
    return {
        "customer_slug": customer_slug,
        "site_count": 0,
        "total_anomaly_count": 0,
        "total_high_severity_count": 0,
        "total_affected_kw": 0.0,
        "total_p1_recoverable_annual_usd": 0.0,
        "sites": [],
    }


def _int_or_zero(value: object) -> int:
    if value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _float_or_zero(value: object) -> float:
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _str_or_empty(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _summarise_rollup(outputs: dict) -> dict:
    """Surface only the topline numbers + customer slug + site count
    for the audit event. Per-site mini-records stay out of the
    audit-log payload (matches the metadata-only contract)."""
    return {
        "customer_slug": outputs.get("customer_slug", ""),
        "site_count": outputs.get("site_count", 0),
        "total_anomaly_count": outputs.get("total_anomaly_count", 0),
        "total_p1_recoverable_annual_usd": outputs.get(
            "total_p1_recoverable_annual_usd", 0
        ),
    }


COMPUTE_ROLLUP_TOOL = ToolDef(
    name=COMPUTE_ROLLUP_TOOL_NAME,
    description=(
        "Compute a per-customer fleet rollup — anomaly counts, "
        "affected capacity, and P1 recoverable annual loss across "
        "every inspection of every site the customer owns. Read-"
        "only. Useful for ROI rollup queries and 'which of this "
        "customer's sites has the worst anomaly load' questions."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "repo_root": {
                "type": "string",
                "description": "Absolute path to the repo root containing sites/ and customers/.",
            },
            "customer_slug": {
                "type": "string",
                "description": "The customer's slug (the [customer].slug field in site.toml).",
            },
        },
        "required": ["repo_root", "customer_slug"],
    },
    callable=compute_rollup_tool,
    allowed_sensitivity_classes=(
        "public",
        "farmer_confidential",
    ),
    # Cross-site aggregation. Gating to cloud-eligible classes only;
    # BCSI / CEII rollups (substation / methane portfolios) need the
    # local LLM backend that's not yet wired.
    side_effects=False,
    summarise_output=_summarise_rollup,
)
