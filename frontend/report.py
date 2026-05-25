from __future__ import annotations

"""
frontend.report
===============
Pure HTML-generation library for the TerranovaDrones detection review report.

Public API
----------
build_site_report(
    site_dir, summaries, detections_by_domain,
    review_states_by_domain=None,
    include_rejected=False,
    include_pending=True,
) -> bytes
    Produce a single-file self-contained HTML report for the given site.
    All images (none currently) are base64-embedded.
    The only external resource is the Folium-map tile fetch (OSM CDN), which
    is expected to resolve at view-time — the same behaviour customers already
    see in the XLSX deliverables that link out to tile layers.

    Rejected detections are SUPPRESSED by default (include_rejected=False).
    A footer line counts the number suppressed so the audit trail is visible.

This module MUST NOT import streamlit.
"""

import datetime
import logging
from pathlib import Path
from typing import Any

import folium
from jinja2 import Environment, BaseLoader

from frontend.domain_config import DOMAIN_CONFIGS, DOMAIN_ORDER
from frontend.review_data import get_review_status
from tnv.masking import MaskingPolicy, apply_to

logger = logging.getLogger(__name__)

__all__ = ["build_site_report"]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_PLATFORM_VERSION = "TerranovaDrones Inspection Platform v0.1.0"

# Hex colours matching the Streamlit UI domain markers.
_DOMAIN_HEX: dict[str, str] = {
    "methane": "#c0392b",
    "solar": "#e67e22",
    "substation": "#2980b9",
    "agriculture": "#27ae60",
}

_DOMAIN_TEXT_HEX: dict[str, str] = {
    "methane": "#ffffff",
    "solar": "#ffffff",
    "substation": "#ffffff",
    "agriculture": "#ffffff",
}

# Detection cards cap per domain (keeps file size bounded).
_CARD_CAP = 24

# Review-status badge colours (CSS).
_STATUS_BG: dict[str, str] = {
    "approved": "#27ae60",
    "rejected": "#c0392b",
    "pending": "#95a5a6",
}
_STATUS_TEXT: dict[str, str] = {
    "approved": "#ffffff",
    "rejected": "#ffffff",
    "pending": "#ffffff",
}

# ---------------------------------------------------------------------------
# Jinja2 environment (inline templates — no filesystem loader needed)
# ---------------------------------------------------------------------------

_JINJA_ENV = Environment(loader=BaseLoader(), autoescape=True)

# ---------------------------------------------------------------------------
# CSS — single <style> block injected into <head>
# ---------------------------------------------------------------------------

_CSS = """
/* Reset & base */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 14px;
  line-height: 1.5;
  color: #1a1a1a;
  background: #f5f5f5;
}
a { color: #2980b9; }

/* Layout shells */
.page-wrapper { max-width: 1100px; margin: 0 auto; padding: 24px 16px 48px; }

/* Header */
header.site-header {
  background: #1a2535;
  color: #f0f4f8;
  padding: 24px 32px;
  border-radius: 8px 8px 0 0;
  margin-bottom: 0;
}
header.site-header h1 { font-size: 1.5rem; font-weight: 700; margin-bottom: 6px; }
header.site-header .meta { font-size: 0.82rem; color: #9ab3cc; line-height: 2; }
header.site-header .meta span { margin-right: 24px; }
header.site-header .meta code {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.80rem;
  background: rgba(255,255,255,0.08);
  padding: 1px 5px;
  border-radius: 3px;
}

/* Publish badge */
.badge {
  display: inline-block;
  padding: 4px 14px;
  border-radius: 20px;
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.badge-publishable { background: #27ae60; color: #fff; }
.badge-unpublishable { background: #c0392b; color: #fff; }

/* Review status badge */
.review-badge {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 10px;
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.review-approved { background: #27ae60; color: #fff; }
.review-rejected { background: #c0392b; color: #fff; }
.review-pending  { background: #95a5a6; color: #fff; }

/* Unpublishable banner */
.unpublishable-banner {
  background: #c0392b;
  color: #fff;
  padding: 16px 24px;
  border-left: 6px solid #922b21;
  margin-bottom: 16px;
  border-radius: 0 4px 4px 0;
}
.unpublishable-banner h2 { font-size: 1rem; font-weight: 800; margin-bottom: 8px; letter-spacing: 0.05em; }
.unpublishable-banner ul { padding-left: 20px; font-size: 0.84rem; }
.unpublishable-banner li { margin-bottom: 4px; }

/* Suppression info banner */
.suppression-banner {
  background: #fdf3dc;
  border: 1px solid #f0c060;
  border-left: 4px solid #e67e22;
  padding: 10px 18px;
  margin-bottom: 16px;
  border-radius: 0 4px 4px 0;
  font-size: 0.84rem;
  color: #7d4e00;
}

/* Summary metrics */
.metrics-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin: 20px 0;
}
.metric-card {
  background: #fff;
  border: 1px solid #dde3ec;
  border-radius: 6px;
  padding: 16px;
  text-align: center;
}
.metric-card .metric-value { font-size: 2rem; font-weight: 700; color: #1a2535; }
.metric-card .metric-label { font-size: 0.75rem; color: #6b7280; text-transform: uppercase; letter-spacing: 0.06em; margin-top: 4px; }

/* Section */
section.domain-section {
  background: #fff;
  border: 1px solid #dde3ec;
  border-radius: 6px;
  margin-top: 28px;
  overflow: hidden;
}
.section-header {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px;
  border-bottom: 1px solid #dde3ec;
}
.domain-badge {
  display: inline-block;
  padding: 3px 12px;
  border-radius: 12px;
  font-size: 0.75rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: #fff;
}
.section-header h2 { font-size: 1.05rem; font-weight: 600; }
.section-body { padding: 16px 20px; }

/* Domain summary stats */
.domain-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 16px;
}
.stat-pill {
  background: #f0f4f8;
  border: 1px solid #dde3ec;
  border-radius: 20px;
  padding: 3px 12px;
  font-size: 0.78rem;
  color: #374151;
}
.stat-pill strong { color: #1a2535; }

/* Map iframe wrapper */
.map-wrapper {
  width: 100%;
  height: 340px;
  border: 1px solid #dde3ec;
  border-radius: 4px;
  overflow: hidden;
  margin-bottom: 16px;
}
.map-wrapper iframe { width: 100%; height: 100%; border: none; }
.map-note { font-size: 0.8rem; color: #6b7280; margin-bottom: 12px; font-style: italic; }

/* Detection table */
table.detection-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.82rem;
  margin-bottom: 16px;
}
table.detection-table th {
  background: #f0f4f8;
  font-weight: 600;
  text-align: left;
  padding: 8px 10px;
  border-bottom: 2px solid #dde3ec;
  white-space: nowrap;
}
table.detection-table td {
  padding: 7px 10px;
  border-bottom: 1px solid #eef1f6;
  vertical-align: top;
}
table.detection-table tr:last-child td { border-bottom: none; }
table.detection-table tr:hover td { background: #f8fafc; }
.id-mono {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.78rem;
  color: #374151;
}
/* Coloured status cells in table */
.status-cell-approved { background: #eafaf1; color: #1e8449; font-weight: 600; }
.status-cell-rejected { background: #fdedec; color: #922b21; font-weight: 600; }
.status-cell-pending  { background: #f4f6f7; color: #616a6b; }

/* Detection card grid */
.card-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  margin-top: 4px;
}
@media (max-width: 640px) { .card-grid { grid-template-columns: 1fr; } }
.det-card {
  border: 1px solid #dde3ec;
  border-radius: 6px;
  padding: 12px 14px;
  background: #fafbfc;
  font-size: 0.80rem;
}
.det-card .card-id {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.75rem;
  color: #6b7280;
  margin-bottom: 6px;
}
.det-card .card-class { font-weight: 700; font-size: 0.90rem; margin-bottom: 4px; color: #1a2535; }
.det-card .card-metric { color: #374151; margin-bottom: 2px; }
.det-card .card-geo { color: #6b7280; font-size: 0.75rem; margin-top: 4px; }
.card-cap-note { font-size: 0.78rem; color: #6b7280; font-style: italic; margin-top: 8px; }

/* Model provenance table */
table.provenance-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.82rem;
  margin-top: 8px;
}
table.provenance-table th {
  background: #f0f4f8;
  font-weight: 600;
  text-align: left;
  padding: 7px 10px;
  border-bottom: 2px solid #dde3ec;
}
table.provenance-table td {
  padding: 6px 10px;
  border-bottom: 1px solid #eef1f6;
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
  font-size: 0.78rem;
}
table.provenance-table tr:last-child td { border-bottom: none; }

/* Footer */
footer.report-footer {
  margin-top: 40px;
  padding-top: 16px;
  border-top: 1px solid #dde3ec;
  font-size: 0.78rem;
  color: #9ca3af;
  text-align: center;
  line-height: 2;
}
"""

# ---------------------------------------------------------------------------
# HTML report template
# ---------------------------------------------------------------------------

_REPORT_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Inspection Report — {{ site_short_id }}</title>
  <style>{{ css }}</style>
</head>
<body>
<div class="page-wrapper">

  <header class="site-header">
    <h1>Inspection Report</h1>
    <div class="meta">
      <span>Site: <code>{{ site_short_id }}</code></span>
      <span>Tenant: <code>{{ tenant_id }}</code></span>
      <span>Mission: <code>{{ mission_id }}</code></span>
      <span>Completed: <code>{{ completed_at_utc }}</code></span>
      <span style="margin-top:8px;display:inline-block;">
        {% if site_is_unpublishable %}
          <span class="badge badge-unpublishable">Unpublishable</span>
        {% else %}
          <span class="badge badge-publishable">Publishable</span>
        {% endif %}
      </span>
    </div>
  </header>

  {% if site_is_unpublishable %}
  <div class="unpublishable-banner">
    <h2>UNPUBLISHABLE — DO NOT DELIVER TO CUSTOMER</h2>
    <ul>
      {% for reason in all_unpublishable_reasons %}
      <li>{{ reason }}</li>
      {% endfor %}
    </ul>
  </div>
  {% endif %}

  {% if masking_banner %}
  <div class="suppression-banner" style="background:#fff3cd;border-left-color:#d4a017;color:#7d4e00;">
    <strong>MASKED EXPORT</strong> — {{ masking_banner }}
  </div>
  {% endif %}

  {% if suppressed_count > 0 %}
  <div class="suppression-banner">
    {{ suppressed_count }} detection{{ "s" if suppressed_count != 1 else "" }} suppressed during operator review (rejected).
    See <code>&lt;domain&gt;_review.json</code> for the audit trail.
  </div>
  {% endif %}

  <!-- Summary metrics -->
  <div class="metrics-row">
    <div class="metric-card">
      <div class="metric-value">{{ total_detections }}</div>
      <div class="metric-label">Total detections</div>
    </div>
    <div class="metric-card">
      <div class="metric-value">{{ total_extractions }}</div>
      <div class="metric-label">Total extractions</div>
    </div>
    <div class="metric-card">
      <div class="metric-value">{{ model_version_count }}</div>
      <div class="metric-label">Model versions</div>
    </div>
    <div class="metric-card">
      <div class="metric-value">{{ domain_count }}</div>
      <div class="metric-label">Domains</div>
    </div>
    {% for d in domain_counts %}
    <div class="metric-card">
      <div class="metric-value" style="font-size:1.4rem;color:{{ d.colour }};">{{ d.count }}</div>
      <div class="metric-label">{{ d.label }}</div>
    </div>
    {% endfor %}
    <!-- Review-state mini-cards -->
    <div class="metric-card">
      <div class="metric-value" style="font-size:1.4rem;color:#27ae60;">{{ review_approved_count }}</div>
      <div class="metric-label">Approved</div>
    </div>
    <div class="metric-card">
      <div class="metric-value" style="font-size:1.4rem;color:#c0392b;">{{ review_rejected_count }}</div>
      <div class="metric-label">Rejected</div>
    </div>
    <div class="metric-card">
      <div class="metric-value" style="font-size:1.4rem;color:#95a5a6;">{{ review_pending_count }}</div>
      <div class="metric-label">Pending</div>
    </div>
  </div>

  <!-- Per-domain sections -->
  {% for section in domain_sections %}
  <section class="domain-section">
    <div class="section-header">
      <span class="domain-badge" style="background:{{ section.colour }};">{{ section.label }}</span>
      <h2>{{ section.label }} — {{ section.detection_count }} detection{{ "s" if section.detection_count != 1 else "" }}</h2>
    </div>
    <div class="section-body">

      <!-- Domain stats pills -->
      {% if section.stat_pills %}
      <div class="domain-stats">
        {% for pill in section.stat_pills %}
        <span class="stat-pill"><strong>{{ pill.key }}:</strong> {{ pill.value }}</span>
        {% endfor %}
      </div>
      {% endif %}

      <!-- Map or note -->
      {% if section.map_html %}
      <p class="map-note">Interactive map — OSM tiles load at view time. Zoom and click markers for details.</p>
      <div class="map-wrapper">{{ section.map_html }}</div>
      {% else %}
      <p class="map-note">Map omitted: no detection centroids available for this domain.</p>
      {% endif %}

      <!-- Detection table -->
      {% if section.table_rows %}
      <table class="detection-table">
        <thead>
          <tr>
            {% for col in section.table_cols %}
            <th>{{ col }}</th>
            {% endfor %}
          </tr>
        </thead>
        <tbody>
          {% for row in section.table_rows %}
          <tr>
            {% for cell in row.cells %}
            <td class="{{ row.status_class if loop.last else '' }}">
              {%- if loop.first -%}<span class="id-mono">{{ cell }}</span>{%- else -%}{{ cell }}{%- endif -%}
            </td>
            {% endfor %}
          </tr>
          {% endfor %}
        </tbody>
      </table>
      {% else %}
      <p style="color:#6b7280;font-style:italic;">No detections recorded for this domain.</p>
      {% endif %}

      <!-- Detection card grid -->
      {% if section.cards %}
      <div class="card-grid">
        {% for card in section.cards %}
        <div class="det-card">
          <div class="card-id">{{ card.id_short }}
            <span class="review-badge review-{{ card.status }}">{{ card.status }}</span>
          </div>
          <div class="card-class">{{ card.class_val }}</div>
          <div class="card-metric">{{ card.metric_label }}: {{ card.metric_val }}</div>
          <div class="card-metric">Confidence: {{ card.confidence }}</div>
          <div class="card-geo">{{ card.latlon }}</div>
          <div class="card-geo">{{ card.created_at }}</div>
        </div>
        {% endfor %}
      </div>
      {% if section.card_cap_note %}
      <p class="card-cap-note">{{ section.card_cap_note }}</p>
      {% endif %}
      {% endif %}

    </div>
  </section>
  {% endfor %}

  {% if not domain_sections %}
  <section class="domain-section">
    <div class="section-body" style="padding:32px;text-align:center;color:#6b7280;">
      No detections recorded for this site.
    </div>
  </section>
  {% endif %}

  <!-- Model version provenance -->
  <section class="domain-section" style="margin-top:28px;">
    <div class="section-header">
      <h2>Model version provenance</h2>
    </div>
    <div class="section-body">
      {% if provenance_rows %}
      <table class="provenance-table">
        <thead>
          <tr><th>Model version</th><th>Domain(s)</th></tr>
        </thead>
        <tbody>
          {% for row in provenance_rows %}
          <tr><td>{{ row.version }}</td><td>{{ row.domains }}</td></tr>
          {% endfor %}
        </tbody>
      </table>
      {% else %}
      <p style="color:#6b7280;font-style:italic;">No model version information available.</p>
      {% endif %}
    </div>
  </section>

  <footer class="report-footer">
    <div>Report generated at {{ generated_at_utc }} UTC</div>
    {% if suppressed_count > 0 %}
    <div>{{ suppressed_count }} detection{{ "s" if suppressed_count != 1 else "" }} suppressed during operator review (rejected). See <code>&lt;domain&gt;_review.json</code> for the audit trail.</div>
    {% endif %}
    <div>{{ platform_version }}</div>
  </footer>

</div>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _fmt_float(val: Any, decimals: int = 2) -> str:
    if val is None:
        return "—"
    try:
        return f"{float(val):.{decimals}f}"
    except (TypeError, ValueError):
        return str(val)


def _truncate_id(uid: str, n: int = 8) -> str:
    return uid[:n] if uid else ""


def _site_short_id(site_dir: Path) -> str:
    """Read short_id from site.toml [site] section; fall back to dir name."""
    toml_path = site_dir / "site.toml"
    if toml_path.exists():
        try:
            # tomllib is stdlib in 3.11+; fall back to tomli for older Pythons.
            try:
                import tomllib  # type: ignore[import]
            except ImportError:
                import tomli as tomllib  # type: ignore[import,no-redef]
            data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            sid = data.get("site", {}).get("short_id")
            if sid:
                return str(sid)
        except Exception as exc:
            logger.debug("Could not read site.toml: %s", exc)
    return site_dir.name


def _build_domain_map_html(domain: str, detections: list[dict]) -> str | None:
    """
    Build a Folium map for a single domain's detections and return the rendered
    HTML string.  Returns None when there are no plottable centroids.
    """
    plottable = [
        d for d in detections
        if d.get("centroid_lat") is not None and d.get("centroid_lon") is not None
    ]
    if not plottable:
        return None

    lats = [d["centroid_lat"] for d in plottable]
    lons = [d["centroid_lon"] for d in plottable]
    centre_lat = (min(lats) + max(lats)) / 2.0
    centre_lon = (min(lons) + max(lons)) / 2.0

    colour = _DOMAIN_HEX.get(domain, "#555555")
    # Folium accepts CSS colour names for CircleMarker; use hex directly.
    m = folium.Map(
        location=[centre_lat, centre_lon],
        zoom_start=15,
        tiles="OpenStreetMap",
    )

    cfg = DOMAIN_CONFIGS.get(domain)

    for det in plottable:
        det_id = det.get("detection_id", "")

        # Build popup lines
        popup_lines = [f"<b>{det_id[:8]}</b>", f"Domain: {domain}"]
        if domain == "methane":
            popup_lines.append(f"Class: {det.get('regulatory_class', '—')}")
            popup_lines.append(f"Leak rate: {_fmt_float(det.get('estimated_leak_rate_kg_hr'))} kg/hr")
        elif domain == "solar":
            popup_lines.append(f"Head: {det.get('head_key', '—')}")
            popup_lines.append(f"ΔT: {_fmt_float(det.get('delta_t_c'))} °C")
        elif domain == "substation":
            popup_lines.append(f"Component: {det.get('component_class', '—')}")
            popup_lines.append(f"Severity: {det.get('severity_tier', '—')}")
        elif domain == "agriculture":
            popup_lines.append(f"Vigor: {det.get('vigor_class', '—')}")
            popup_lines.append(f"NDVI: {_fmt_float(det.get('mean_ndvi'), 3)}")

        popup_lines.append(f"Confidence: {_fmt_float(det.get('confidence'))}")
        # Add review status to map popup.
        popup_lines.append(f"Status: {det.get('_review_status', 'pending')}")

        folium.CircleMarker(
            location=[det["centroid_lat"], det["centroid_lon"]],
            radius=9,
            color=colour,
            fill=True,
            fill_color=colour,
            fill_opacity=0.75,
            tooltip=det_id[:8],
            popup=folium.Popup("<br>".join(popup_lines), max_width=240),
        ).add_to(m)

    return m.get_root().render()


def _domain_stat_pills(domain: str, summary: dict) -> list[dict]:
    """Return a list of {key, value} dicts for the domain summary stats strip."""
    pills: list[dict] = []

    if domain == "methane":
        by_class = summary.get("by_regulatory_class", {})
        for cls, cnt in by_class.items():
            pills.append({"key": cls.replace("_", " ").title(), "value": str(cnt)})
        sensor_types = summary.get("by_sensor_type", {})
        for st, cnt in sensor_types.items():
            pills.append({"key": "Sensor", "value": f"{st} ({cnt})"})

    elif domain == "solar":
        by_head = summary.get("by_head_key", {})
        for hk, cnt in by_head.items():
            pills.append({"key": hk.title(), "value": str(cnt)})
        by_pattern = summary.get("by_pattern_hint", {})
        for ph, cnt in by_pattern.items():
            pills.append({"key": ph.replace("_", " "), "value": str(cnt)})

    elif domain == "substation":
        by_comp = summary.get("by_component_class", {})
        for cc, cnt in by_comp.items():
            pills.append({"key": cc.replace("_", " ").title(), "value": str(cnt)})
        by_sev = summary.get("by_severity_tier", {})
        for st, cnt in by_sev.items():
            pills.append({"key": st.title(), "value": str(cnt)})

    elif domain == "agriculture":
        by_vigor = summary.get("by_vigor_class", {})
        for vc, cnt in by_vigor.items():
            pills.append({"key": f"Vigor {vc.title()}", "value": str(cnt)})
        total_area = summary.get("total_area_acres_scanned")
        if total_area is not None:
            pills.append({"key": "Area scanned", "value": f"{total_area} ac"})
        crop = summary.get("crop_type")
        if crop:
            pills.append({"key": "Crop", "value": str(crop)})

    return pills


def _domain_table_cols_and_rows(
    domain: str, detections: list[dict]
) -> tuple[list[str], list[dict]]:
    """
    Return (column_headers, rows) for the detection table of a domain.

    Each row is a dict: {"cells": [str, ...], "status_class": str}
    The last cell in every row is the "Review status" value.
    The status_class key carries the CSS class for the last (status) cell.
    """
    status_css = {
        "approved": "status-cell-approved",
        "rejected": "status-cell-rejected",
        "pending": "status-cell-pending",
    }

    if domain == "methane":
        cols = ["ID", "Confidence", "Regulatory class", "Leak rate (kg/hr)", "Model version", "Review status"]
        rows = [
            {
                "cells": [
                    _truncate_id(d.get("detection_id", "")),
                    _fmt_float(d.get("confidence")),
                    str(d.get("regulatory_class") or "—"),
                    _fmt_float(d.get("estimated_leak_rate_kg_hr")),
                    str(d.get("model_version") or "—"),
                    str(d.get("_review_status", "pending")),
                ],
                "status_class": status_css.get(str(d.get("_review_status", "pending")), "status-cell-pending"),
            }
            for d in detections
        ]

    elif domain == "solar":
        cols = ["ID", "Confidence", "Head key", "Pattern hint", "ΔT (°C)", "Model version", "Review status"]
        rows = [
            {
                "cells": [
                    _truncate_id(d.get("detection_id", "")),
                    _fmt_float(d.get("confidence")),
                    str(d.get("head_key") or "—"),
                    str(d.get("pattern_hint") or "—"),
                    _fmt_float(d.get("delta_t_c")),
                    str(d.get("model_version") or "—"),
                    str(d.get("_review_status", "pending")),
                ],
                "status_class": status_css.get(str(d.get("_review_status", "pending")), "status-cell-pending"),
            }
            for d in detections
        ]

    elif domain == "substation":
        cols = ["ID", "Confidence", "Component class", "Severity tier", "ΔT phase (°C)", "Model version", "Review status"]
        rows = [
            {
                "cells": [
                    _truncate_id(d.get("detection_id", "")),
                    _fmt_float(d.get("confidence")),
                    str(d.get("component_class") or "—"),
                    str(d.get("severity_tier") or "—"),
                    _fmt_float(d.get("delta_t_phase_c")),
                    str(d.get("model_version") or "—"),
                    str(d.get("_review_status", "pending")),
                ],
                "status_class": status_css.get(str(d.get("_review_status", "pending")), "status-cell-pending"),
            }
            for d in detections
        ]

    elif domain == "agriculture":
        cols = ["ID", "Confidence", "Vigor class", "Mean NDVI", "Weed class", "Model version", "Review status"]
        rows = [
            {
                "cells": [
                    _truncate_id(d.get("detection_id", "")),
                    _fmt_float(d.get("confidence")),
                    str(d.get("vigor_class") or "—"),
                    _fmt_float(d.get("mean_ndvi"), 3),
                    str(d.get("weed_class") or "—"),
                    str(d.get("model_version") or "—"),
                    str(d.get("_review_status", "pending")),
                ],
                "status_class": status_css.get(str(d.get("_review_status", "pending")), "status-cell-pending"),
            }
            for d in detections
        ]

    else:
        cols = ["ID", "Confidence", "Model version", "Review status"]
        rows = [
            {
                "cells": [
                    _truncate_id(d.get("detection_id", "")),
                    _fmt_float(d.get("confidence")),
                    str(d.get("model_version") or "—"),
                    str(d.get("_review_status", "pending")),
                ],
                "status_class": status_css.get(str(d.get("_review_status", "pending")), "status-cell-pending"),
            }
            for d in detections
        ]

    return cols, rows


def _primary_class_val(domain: str, det: dict) -> str:
    if domain == "methane":
        return str(det.get("regulatory_class") or "—")
    if domain == "solar":
        return str(det.get("head_key") or "—")
    if domain == "substation":
        return str(det.get("component_class") or det.get("severity_tier") or "—")
    if domain == "agriculture":
        return str(det.get("vigor_class") or "—")
    return "—"


def _primary_metric_label_val(domain: str, det: dict) -> tuple[str, str]:
    if domain == "methane":
        return "Leak rate (kg/hr)", _fmt_float(det.get("estimated_leak_rate_kg_hr"))
    if domain == "solar":
        return "ΔT (°C)", _fmt_float(det.get("delta_t_c"))
    if domain == "substation":
        return "ΔT phase (°C)", _fmt_float(det.get("delta_t_phase_c"))
    if domain == "agriculture":
        return "Mean NDVI", _fmt_float(det.get("mean_ndvi"), 3)
    return "Metric", "—"


def _build_cards(domain: str, detections: list[dict]) -> tuple[list[dict], str]:
    """
    Build card data dicts (capped at _CARD_CAP).
    Returns (cards, cap_note_or_empty_string).
    """
    cap_note = ""
    total = len(detections)
    subset = detections[:_CARD_CAP]
    if total > _CARD_CAP:
        cap_note = f"Showing {_CARD_CAP} of {total} — see XLSX export for full list."

    cards: list[dict] = []
    for det in subset:
        lat = det.get("centroid_lat")
        lon = det.get("centroid_lon")
        latlon = (
            f"{lat:.5f}, {lon:.5f}" if lat is not None and lon is not None else "no centroid"
        )
        metric_label, metric_val = _primary_metric_label_val(domain, det)
        created = str(det.get("created_at_utc") or "")
        if created and "T" in created:
            created = created.split("T")[0]  # just the date for brevity
        cards.append(
            {
                "id_short": _truncate_id(det.get("detection_id", ""), 8),
                "class_val": _primary_class_val(domain, det),
                "metric_label": metric_label,
                "metric_val": metric_val,
                "confidence": _fmt_float(det.get("confidence")),
                "latlon": latlon,
                "created_at": created,
                "status": str(det.get("_review_status", "pending")),
            }
        )

    return cards, cap_note


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def build_site_report(
    site_dir: Path,
    summaries: dict[str, dict],
    detections_by_domain: dict[str, list[dict]],
    review_states_by_domain: dict[str, dict[str, dict]] | None = None,
    include_rejected: bool = False,
    include_pending: bool = True,
    masking_policy: MaskingPolicy | None = None,
) -> bytes:
    """
    Build a self-contained HTML inspection report for the given site.

    Parameters
    ----------
    site_dir:
        Path to the site directory (e.g. ``sites/demo-review-2026-05-22``).
    summaries:
        Mapping of domain key -> summary dict, as returned by
        ``review_data.load_summary``.  May be empty.
    detections_by_domain:
        Mapping of domain key -> list of detection dicts.  Each detection
        dict should already have ``centroid_lat`` / ``centroid_lon`` fields
        injected by ``review_data.load_all_detections``.
    review_states_by_domain:
        Mapping of domain key -> states dict as returned by
        ``review_data.load_review_states``.  If None or missing a domain,
        all detections for that domain are treated as "pending".
    include_rejected:
        When False (default), rejected detections are suppressed from the
        map, table, and card grid.  They are still counted in the footer
        suppression line.
    include_pending:
        When True (default), pending detections are included in the report.
        Set to False to produce an approved-only report.
    masking_policy:
        When non-None, applies ``apply_to`` to every detection before
        rendering map markers, table rows, and per-detection cards.
        Also adds a masking-banner line to the HTML header.  The ``[masking]``
        block in ``site.toml`` is the operator-facing way to configure this;
        ``frontend/app.py::_do_generate_report`` reads it and passes it here.
        When ``None`` (default), no masking is applied — behaviour is
        unchanged from the pre-masking baseline.

    Returns
    -------
    bytes
        UTF-8 encoded HTML document.
    """
    short_id = _site_short_id(site_dir)

    if review_states_by_domain is None:
        review_states_by_domain = {}

    # ------------------------------------------------------------------
    # Annotate each detection with its review status (_review_status key),
    # apply masking (when masking_policy is set and non-noop), and apply
    # the include_rejected / include_pending filter.
    # ------------------------------------------------------------------
    _apply_masking = masking_policy is not None and not masking_policy.is_noop

    filtered_by_domain: dict[str, list[dict]] = {}
    total_suppressed = 0

    for domain in DOMAIN_ORDER:
        raw_dets = detections_by_domain.get(domain, [])
        states = review_states_by_domain.get(domain, {})
        included: list[dict] = []
        for det in raw_dets:
            det_id = det.get("detection_id", "")
            status = get_review_status(states, det_id)
            # Annotate (shallow-copy so we never touch the original detection dict).
            annotated = dict(det)
            annotated["_review_status"] = status
            # Apply masking (best-effort; failures skip the record).
            if _apply_masking:
                try:
                    masked = apply_to(annotated, masking_policy, domain=domain)  # type: ignore[arg-type]
                    masked["_review_status"] = status
                    annotated = masked
                except Exception as exc:
                    logger.error(
                        "report masking failed for detection %s (domain=%s): %s — "
                        "record omitted from report",
                        det_id,
                        domain,
                        exc,
                    )
                    continue
            # Apply filter.
            if status == "rejected" and not include_rejected:
                total_suppressed += 1
                continue
            if status == "pending" and not include_pending:
                total_suppressed += 1
                continue
            included.append(annotated)
        filtered_by_domain[domain] = included

    # ------------------------------------------------------------------
    # Compute overall review state counts across ALL detections (including
    # suppressed) so the report is honest about totals.
    # ------------------------------------------------------------------
    review_approved_count = 0
    review_rejected_count = 0
    review_pending_count = 0
    for domain in DOMAIN_ORDER:
        raw_dets = detections_by_domain.get(domain, [])
        states = review_states_by_domain.get(domain, {})
        for det in raw_dets:
            det_id = det.get("detection_id", "")
            status = get_review_status(states, det_id)
            if status == "approved":
                review_approved_count += 1
            elif status == "rejected":
                review_rejected_count += 1
            else:
                review_pending_count += 1

    # ------------------------------------------------------------------
    # Aggregate site-level metadata from summaries
    # ------------------------------------------------------------------
    tenant_id = "—"
    mission_id = "—"
    completed_ats: list[str] = []
    total_detections = 0
    total_extractions = 0
    all_model_versions: dict[str, list[str]] = {}  # version -> [domain, ...]

    unpublishable_entries: list[tuple[str, list[str]]] = []

    for domain in DOMAIN_ORDER:
        s = summaries.get(domain)
        if s is None:
            continue
        if tenant_id == "—" and s.get("tenant_id"):
            tenant_id = str(s["tenant_id"])
        if mission_id == "—" and s.get("mission_id"):
            mission_id = str(s["mission_id"])
        if s.get("completed_at_utc"):
            completed_ats.append(str(s["completed_at_utc"]))
        total_detections += s.get("detection_count", 0)
        total_extractions += s.get("total_extractions", 0)
        for mv in s.get("model_versions") or []:
            all_model_versions.setdefault(mv, []).append(domain)
        if s.get("unpublishable"):
            reasons = s.get("unpublishable_reasons") or []
            unpublishable_entries.append((domain, reasons))

    completed_at_display = max(completed_ats)[:16] if completed_ats else "—"
    site_is_unpublishable = bool(unpublishable_entries)

    # Flatten all unpublishable reasons (deduplicated by text).
    seen_reasons: set[str] = set()
    all_unpublishable_reasons: list[str] = []
    for domain, reasons in unpublishable_entries:
        cfg = DOMAIN_CONFIGS.get(domain)
        domain_label = cfg.label if cfg else domain
        for r in reasons:
            key = f"{domain_label}: {r}"
            if key not in seen_reasons:
                seen_reasons.add(key)
                all_unpublishable_reasons.append(key)

    # ------------------------------------------------------------------
    # Per-domain metric cards row (uses raw counts from summaries)
    # ------------------------------------------------------------------
    domain_counts: list[dict] = []
    for domain in DOMAIN_ORDER:
        s = summaries.get(domain)
        if s is None:
            continue
        cfg = DOMAIN_CONFIGS[domain]
        domain_counts.append(
            {
                "label": cfg.label,
                "count": s.get("detection_count", 0),
                "colour": _DOMAIN_HEX.get(domain, "#555"),
            }
        )

    # ------------------------------------------------------------------
    # Per-domain sections (uses FILTERED detections)
    # ------------------------------------------------------------------
    domain_sections: list[dict] = []

    for domain in DOMAIN_ORDER:
        s = summaries.get(domain)
        domain_dets = filtered_by_domain.get(domain, [])
        # Skip domain entirely if neither summary nor detections are present.
        if s is None and not domain_dets:
            continue

        cfg = DOMAIN_CONFIGS[domain]
        colour = _DOMAIN_HEX.get(domain, "#555")

        detection_count = len(domain_dets)
        stat_pills = _domain_stat_pills(domain, s or {})
        map_html = _build_domain_map_html(domain, domain_dets)
        table_cols, table_rows = _domain_table_cols_and_rows(domain, domain_dets)
        cards, card_cap_note = _build_cards(domain, domain_dets)

        # Embed the Folium map HTML inside an <iframe srcdoc="..."> so it is
        # isolated from the parent document's CSS/JS.  srcdoc is well-supported
        # in all modern browsers.
        iframe_html: str | None = None
        if map_html:
            # Escape the map HTML for safe embedding inside an HTML attribute.
            escaped_map = map_html.replace("&", "&amp;").replace('"', "&quot;")
            iframe_html = f'<iframe srcdoc="{escaped_map}" style="width:100%;height:340px;border:none;"></iframe>'

        domain_sections.append(
            {
                "domain": domain,
                "label": cfg.label,
                "colour": colour,
                "detection_count": detection_count,
                "stat_pills": stat_pills,
                "map_html": iframe_html,
                "table_cols": table_cols,
                "table_rows": table_rows,
                "cards": cards,
                "card_cap_note": card_cap_note,
            }
        )

    # ------------------------------------------------------------------
    # Model version provenance
    # ------------------------------------------------------------------
    provenance_rows: list[dict] = []
    for mv, domains in sorted(all_model_versions.items()):
        domain_labels = ", ".join(
            DOMAIN_CONFIGS[d].label if d in DOMAIN_CONFIGS else d for d in domains
        )
        provenance_rows.append({"version": mv, "domains": domain_labels})

    # ------------------------------------------------------------------
    # Build masking banner text (empty string = no banner rendered)
    # ------------------------------------------------------------------
    masking_banner: str = ""
    if _apply_masking and masking_policy is not None:
        banner_parts: list[str] = []
        if masking_policy.coordinate_precision_m is not None:
            banner_parts.append(
                f"coordinate precision {masking_policy.coordinate_precision_m:.0f} m"
            )
        if masking_policy.pseudonymise_tenant_id:
            banner_parts.append("tenant ID pseudonymised")
        if masking_policy.redact_metadata_keys:
            keys_str = ", ".join(masking_policy.redact_metadata_keys)
            banner_parts.append(f"fields redacted: {keys_str}")
        masking_banner = "; ".join(banner_parts) if banner_parts else "masking active"

    # ------------------------------------------------------------------
    # Render via Jinja2
    # ------------------------------------------------------------------
    generated_at_utc = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    template = _JINJA_ENV.from_string(_REPORT_TEMPLATE)
    html_str = template.render(
        css=_CSS,
        site_short_id=short_id,
        tenant_id=tenant_id,
        mission_id=mission_id,
        completed_at_utc=completed_at_display,
        site_is_unpublishable=site_is_unpublishable,
        all_unpublishable_reasons=all_unpublishable_reasons,
        total_detections=total_detections,
        total_extractions=total_extractions,
        model_version_count=len(all_model_versions),
        domain_count=len(domain_sections),
        domain_counts=domain_counts,
        domain_sections=domain_sections,
        provenance_rows=provenance_rows,
        generated_at_utc=generated_at_utc,
        platform_version=_PLATFORM_VERSION,
        suppressed_count=total_suppressed,
        review_approved_count=review_approved_count,
        review_rejected_count=review_rejected_count,
        review_pending_count=review_pending_count,
        masking_banner=masking_banner,
    )

    return html_str.encode("utf-8")
