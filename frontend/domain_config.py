from __future__ import annotations

"""
Per-domain configuration: which files to load, which fields to show,
and which map-marker colour to use.

Keeping this in one place means app.py never has a hard-coded domain name
and domain_config.py is the single file an engineer touches when a new domain
is added.
"""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class DomainConfig:
    """All per-domain constants consumed by the review UI."""

    # Human-readable label shown in the sidebar and table.
    label: str

    # File names under <site_dir>/analysis/
    summary_file: str
    detections_file: str

    # Folium circle-marker colour (CSS colour string).
    marker_colour: str

    # The table column that carries the domain's primary "class / tier" value.
    # Used for the class filter widget.  Must be a key present in every
    # detection record for this domain (or None when there is none).
    class_field: Optional[str]

    # Human label for the class filter widget.
    class_field_label: str

    # The domain's primary numeric metric shown in the table
    # (delta_t_c for thermal, estimated_leak_rate_kg_hr for methane, etc.).
    primary_metric_field: Optional[str]
    primary_metric_label: str

    # Columns shown in the filterable detection table (in order).
    table_columns: list[str]


# ---------------------------------------------------------------------------
# Domain registry — consumed by app.py and review_data.py
# ---------------------------------------------------------------------------

DOMAIN_CONFIGS: dict[str, DomainConfig] = {
    "methane": DomainConfig(
        label="Oil & Gas — Methane",
        summary_file="methane_summary.json",
        detections_file="methane_detections.json",
        marker_colour="red",
        class_field="regulatory_class",
        class_field_label="Regulatory class",
        primary_metric_field="estimated_leak_rate_kg_hr",
        primary_metric_label="Leak rate (kg/hr)",
        table_columns=[
            "detection_id",
            "domain",
            "sensor_type",
            "regulatory_class",
            "confidence",
            "estimated_leak_rate_kg_hr",
            "model_version",
            "created_at_utc",
        ],
    ),
    "solar": DomainConfig(
        label="Solar PV — Thermal",
        # NOTE: tnv/detect.py writes detect_summary.json (not solar_summary.json).
        summary_file="detect_summary.json",
        detections_file="solar_detections.json",
        marker_colour="orange",
        class_field="head_key",
        class_field_label="Head key",
        primary_metric_field="delta_t_c",
        primary_metric_label="Delta-T (°C)",
        table_columns=[
            "detection_id",
            "domain",
            "head_key",
            "pattern_hint",
            "delta_t_c",
            "confidence",
            "model_version",
            "created_at_utc",
        ],
    ),
    "substation": DomainConfig(
        label="Substation",
        summary_file="substation_summary.json",
        detections_file="substation_detections.json",
        marker_colour="blue",
        class_field="severity_tier",
        class_field_label="Severity tier",
        primary_metric_field="delta_t_phase_c",
        primary_metric_label="Delta-T phase (°C)",
        table_columns=[
            "detection_id",
            "domain",
            "component_class",
            "severity_tier",
            "delta_t_phase_c",
            "confidence",
            "model_version",
            "created_at_utc",
        ],
    ),
    "agriculture": DomainConfig(
        label="Agriculture",
        summary_file="agriculture_summary.json",
        detections_file="agriculture_detections.json",
        marker_colour="green",
        class_field="vigor_class",
        class_field_label="Vigor class",
        primary_metric_field="mean_ndvi",
        primary_metric_label="Mean NDVI",
        table_columns=[
            "detection_id",
            "domain",
            "head_key",
            "vigor_class",
            "mean_ndvi",
            "confidence",
            "model_version",
            "created_at_utc",
        ],
    ),
}

# Ordered list for consistent display across dropdowns and legend.
DOMAIN_ORDER: list[str] = ["methane", "solar", "substation", "agriculture"]

__all__ = ["DomainConfig", "DOMAIN_CONFIGS", "DOMAIN_ORDER"]
