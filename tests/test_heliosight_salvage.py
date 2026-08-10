from __future__ import annotations

"""
Tests for the HelioSight salvage (A+B+C; per 2026-05-26 salvage decision).

What's covered:

A. CFO-friendly "Estimated Annual Loss Recoverable (P0+P1)" hero card
   - `summary.p1_recoverable_annual_usd` field populated by
     `production_loss.summarize()`
   - Sums only severity ∈ {"High", "Medium-High"} (P0+P1 equivalents)

B. Priority pill UI (P0/P1/P2/P3 vocabulary)
   - `SEVERITY_TO_PRIORITY` mapping
   - `severity_to_priority()` function with unknown-severity fallback
   - `ClassifiedAnomaly.priority` populated by `_classify_one()`
   - `summary.by_class[i].priority` populated by `production_loss.summarize()`

C. Per-anomaly `annual_loss_usd` field
   - `ClassifiedAnomaly.annual_loss_usd` populated by
     `production_loss.compute_per_anomaly_loss()`
   - Computed correctly from kw_affected × specific_yield × tariff
     (no performance-ratio term — the specific yield already carries it)
"""

from tnv.classify import (
    SEVERITY_TO_PRIORITY,
    ClassifiedAnomaly,
    severity_to_priority,
)
from tnv.production_loss import (
    LossModel,
    compute_per_anomaly_loss,
    summarize,
)


# --------------------------------------------------------------------------- #
# B — severity → priority mapping
# --------------------------------------------------------------------------- #


def test_severity_to_priority_mapping_complete() -> None:
    """All four IEC TS 62446-3 severity tiers map to a P0-P3 label."""
    assert SEVERITY_TO_PRIORITY == {
        "High":        "P0",
        "Medium-High": "P1",
        "Medium":      "P2",
        "Low":         "P3",
    }


def test_severity_to_priority_function_canonical() -> None:
    assert severity_to_priority("High") == "P0"
    assert severity_to_priority("Medium-High") == "P1"
    assert severity_to_priority("Medium") == "P2"
    assert severity_to_priority("Low") == "P3"


def test_severity_to_priority_unknown_falls_back_to_p3() -> None:
    """Defensive fallback against future severity vocabulary changes."""
    assert severity_to_priority("Catastrophic") == "P3"
    assert severity_to_priority("") == "P3"
    assert severity_to_priority("None") == "P3"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _make_anomaly(severity: str, class_slug: str = "single_cell_hotspot",
                  delta_t_c: float = 12.0, production_derate: float = 0.05) -> ClassifiedAnomaly:
    return ClassifiedAnomaly(
        id=f"anom-{class_slug}",
        lat=40.0,
        lon=-105.0,
        delta_t_c=delta_t_c,
        class_slug=class_slug,
        class_name=class_slug.replace("_", " ").title(),
        severity=severity,
        confidence=0.9,
        recommended_action="Schedule maintenance",
        production_derate=production_derate,
        address="INV-1 / STR-1 / MOD-1",
        priority=severity_to_priority(severity),
    )


def _make_loss_model() -> LossModel:
    return LossModel(
        module_w_dc=400.0,
        specific_yield_kwh_per_kw=1600.0,
        tariff_usd_per_kwh=0.045,
        performance_ratio=0.85,
        default_string_size=28,
    )


# --------------------------------------------------------------------------- #
# C — per-anomaly annual_loss_usd
# --------------------------------------------------------------------------- #


def test_compute_per_anomaly_loss_populates_annual_loss_usd() -> None:
    a = _make_anomaly("Medium", production_derate=0.10)
    model = _make_loss_model()
    [out] = compute_per_anomaly_loss([a], model)
    # kw_affected = (400 / 1000) * 0.10 * 1 = 0.04 kW
    assert out.kw_affected == 0.04
    # annual_loss_usd = 0.04 * 1600 * 0.045 = 2.88 → rounded to 3.0
    #
    # 🔴 No performance-ratio term: the specific yield already carries it, so the
    # old chain's extra `* 0.85` discounted the same losses twice and read 2.0.
    # See tests/test_production_loss_pr_not_applied.py.
    assert out.annual_loss_usd == 3.0


def test_compute_per_anomaly_loss_zero_derate_zero_loss() -> None:
    """Soiling-style mild anomaly with zero production derate => zero $ loss."""
    a = _make_anomaly("Low", production_derate=0.0)
    model = _make_loss_model()
    [out] = compute_per_anomaly_loss([a], model)
    assert out.kw_affected == 0.0
    assert out.annual_loss_usd == 0.0


def test_compute_per_anomaly_loss_string_outage_scales_by_string_size() -> None:
    """String outages scale per-anomaly $ by the default_string_size."""
    a = _make_anomaly("High", class_slug="string_outage", production_derate=1.0)
    model = _make_loss_model()
    [out] = compute_per_anomaly_loss([a], model)
    # kw_affected = (400 / 1000) * 1.0 * 28 = 11.2 kW
    assert out.kw_affected == 11.2
    # annual_loss_usd = 11.2 * 1600 * 0.045 = 806.4 → rounded to 806.0
    # (was 685.0 while the performance ratio was applied a second time)
    assert out.annual_loss_usd == 806.0


# --------------------------------------------------------------------------- #
# A — p1_recoverable_annual_usd hero-card field
# --------------------------------------------------------------------------- #


def test_summary_p1_recoverable_excludes_p2_p3() -> None:
    """P2 + P3 detections do NOT contribute to the headline figure."""
    anomalies = [
        _make_anomaly("High", "string_outage", production_derate=1.0),       # P0
        _make_anomaly("Medium-High", "module_outage", production_derate=1.0), # P1
        _make_anomaly("Medium", "multi_cell_hotspot", production_derate=0.08), # P2 — NOT counted
        _make_anomaly("Low", "soiling", production_derate=0.02),              # P3 — NOT counted
    ]
    model = _make_loss_model()
    compute_per_anomaly_loss(anomalies, model)
    summary = summarize(anomalies, model)
    # The headline figure should reflect ONLY High + Medium-High contributions.
    # High: kw=11.2 (string outage); Medium-High: kw=0.4 (module outage, 1 module)
    # p1_kw = 11.2 + 0.4 = 11.6; usd = 11.6 * 1600 * 0.045 = 835.2 → 835
    # (was 710.0 while the performance ratio was applied a second time)
    assert summary["p1_recoverable_annual_usd"] == 835.0
    # The total should be HIGHER (includes P2+P3 contributions)
    assert summary["annual_revenue_loss_usd"] > summary["p1_recoverable_annual_usd"]


def test_summary_p1_recoverable_zero_when_only_low_severity() -> None:
    anomalies = [_make_anomaly("Low", production_derate=0.02)]
    model = _make_loss_model()
    compute_per_anomaly_loss(anomalies, model)
    summary = summarize(anomalies, model)
    assert summary["p1_recoverable_annual_usd"] == 0.0


def test_summary_p1_recoverable_field_present_even_with_no_anomalies() -> None:
    """Defensive: the report template always reads the field; it must exist."""
    summary = summarize([], _make_loss_model())
    assert "p1_recoverable_annual_usd" in summary
    assert summary["p1_recoverable_annual_usd"] == 0.0


# --------------------------------------------------------------------------- #
# B — by_class.priority field populated
# --------------------------------------------------------------------------- #


def test_summary_by_class_includes_priority() -> None:
    anomalies = [
        _make_anomaly("High", "string_outage", production_derate=1.0),
        _make_anomaly("Medium", "single_cell_hotspot", production_derate=0.05),
    ]
    model = _make_loss_model()
    compute_per_anomaly_loss(anomalies, model)
    summary = summarize(anomalies, model)
    by_class = {row["class_slug"]: row for row in summary["by_class"]}
    assert by_class["string_outage"]["priority"] == "P0"
    assert by_class["single_cell_hotspot"]["priority"] == "P2"


def test_classified_anomaly_priority_field_default() -> None:
    """The ClassifiedAnomaly dataclass has a `priority` field; default is P3."""
    a = ClassifiedAnomaly(
        id="x", lat=0, lon=0, delta_t_c=5.0,
        class_slug="unclassified", class_name="Unclassified",
        severity="Low", confidence=0.3,
        recommended_action="Manual review",
        production_derate=0.0,
        address="(unaddressed)",
    )
    assert a.priority == "P3"


def test_classified_anomaly_priority_field_explicit() -> None:
    a = _make_anomaly("High", "string_outage")
    assert a.priority == "P0"
