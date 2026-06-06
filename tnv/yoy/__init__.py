"""Year-over-year trend computation (PR β of the YoY trend arc).

Consumes the multi-run indexer from :mod:`tnv.site_history` (PR α) and
produces a :class:`YoYReport` per inspection that downstream report +
customer-portal surfaces (PR δ) consume.

The package boundary is intentionally narrow: pure-Python, no HMI dep,
no Jinja2 dep, no Qt dep. Re-rendered by PR δ in both the PDF report
and the standalone customer portal HTML.

Re-exports the public surface to keep the import path stable as the
package grows.
"""

from .schema import (
    ClassMixShift,
    DeltaMetric,
    NewAnomaly,
    RepeatAnomaly,
    ResolvedAnomaly,
    SparklinePoint,
    YoYReport,
)
from .anomaly_matcher import MatchResult, match_anomalies, normalize_address
from .panel import (
    attach_repeat_from_iso,
    build_sparkline_svg,
    build_yoy_report_for_render,
    emit_panel_rendered,
    panel_audit_details,
    repeat_from_iso,
    yoy_template_payload,
)
from .tagger import TaggingStats, tag_repeat_anomalies
from .yoy import compute_yoy, load_run_anomalies, load_run_summary

__all__ = [
    "ClassMixShift",
    "DeltaMetric",
    "MatchResult",
    "NewAnomaly",
    "RepeatAnomaly",
    "ResolvedAnomaly",
    "SparklinePoint",
    "TaggingStats",
    "YoYReport",
    "attach_repeat_from_iso",
    "build_sparkline_svg",
    "build_yoy_report_for_render",
    "compute_yoy",
    "emit_panel_rendered",
    "load_run_anomalies",
    "load_run_summary",
    "match_anomalies",
    "normalize_address",
    "panel_audit_details",
    "repeat_from_iso",
    "tag_repeat_anomalies",
    "yoy_template_payload",
]
