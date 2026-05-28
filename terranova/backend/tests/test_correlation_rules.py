"""Unit tests for app.services.correlation_rules.evaluate().

Covers every rule branch — no DB needed.
"""
from __future__ import annotations

import pytest

from app.services.correlation_rules import (
    CorrelationInput,
    Severity,
    evaluate,
    validate_codes_against_taxonomy,
)


CTX = {
    "module_wp": 400,
    "kwh_price_usd": 0.05,
    "sun_hours_per_day": 4.5,
    "module_replacement_cost_usd": 300,
    "truck_roll_cost_usd": 1200,
}


def _signal(**overrides) -> CorrelationInput:
    defaults = dict(
        defect_types=["none_detected"],
        max_severity=Severity.LOW,
        affected_modules=1,
        string_underperformance_pct=0.0,
        string_underperformance_duration_days=0,
        adjacent_strings_normal=True,
        weather_normalized=True,
    )
    defaults.update(overrides)
    return CorrelationInput(**defaults)


def test_rule_1_string_outage():
    out = evaluate(
        _signal(
            defect_types=["string_outage"],
            string_underperformance_pct=95.0,
            affected_modules=28,
            max_severity=Severity.CRITICAL,
        ),
        CTX,
    )
    assert out.priority == 1
    assert out.confidence == "high"
    assert "dispatch field tech immediately" in out.recommended_action.lower()
    assert out.truck_roll_justified is True


def test_rule_2_hotspot_multi_with_long_underperformance():
    out = evaluate(
        _signal(
            defect_types=["hotspot_multi"],
            string_underperformance_pct=8.0,
            string_underperformance_duration_days=21,
            affected_modules=4,
            max_severity=Severity.HIGH,
        ),
        CTX,
    )
    assert out.priority == 2
    assert out.confidence == "high"
    assert "module replacement" in out.recommended_action.lower()
    assert out.payback_months_estimate is not None


def test_rule_2_hotspot_multi_skipped_when_underperformance_too_short():
    """duration < 14 days should fall through to a later branch."""
    out = evaluate(
        _signal(
            defect_types=["hotspot_multi"],
            string_underperformance_pct=8.0,
            string_underperformance_duration_days=7,
        ),
        CTX,
    )
    # falls through to the default
    assert out.priority == 5


def test_rule_3_single_hotspot_no_string_impact():
    out = evaluate(
        _signal(
            defect_types=["hotspot_single"],
            string_underperformance_pct=1.0,
            max_severity=Severity.MEDIUM,
            affected_modules=1,
        ),
        CTX,
    )
    assert out.priority == 4
    assert out.confidence == "medium"
    assert "monitor" in out.recommended_action.lower()
    assert out.truck_roll_justified is False


def test_rule_4_pid():
    out = evaluate(
        _signal(
            defect_types=["pid"],
            affected_modules=10,
        ),
        CTX,
    )
    assert out.priority == 2
    assert out.confidence == "medium"
    assert "pid mitigation" in out.recommended_action.lower()
    assert out.truck_roll_justified is True


def test_rule_5_soiling_with_underperformance():
    out = evaluate(
        _signal(
            defect_types=["soiling"],
            string_underperformance_pct=5.0,
            affected_modules=20,
        ),
        CTX,
    )
    assert out.priority == 3
    assert "module wash" in out.recommended_action.lower()
    assert out.truck_roll_justified is True


def test_rule_5_soiling_below_threshold_truck_roll_unjustified():
    out = evaluate(
        _signal(
            defect_types=["soiling"],
            string_underperformance_pct=4.0,
        ),
        CTX,
    )
    assert out.priority == 3
    assert out.truck_roll_justified is False


def test_rule_6_vegetation():
    out = evaluate(
        _signal(defect_types=["vegetation"]),
        CTX,
    )
    assert out.priority == 3
    assert "vegetation management" in out.recommended_action.lower()


def test_rule_7_underperformance_no_defects():
    """The 'interesting case' — performance gap with no visible defects."""
    out = evaluate(
        _signal(
            defect_types=["none_detected"],
            string_underperformance_pct=8.0,
            string_underperformance_duration_days=45,
        ),
        CTX,
    )
    assert out.priority == 2
    assert out.confidence == "low"
    assert "bos" in out.recommended_action.lower() or "combiner fuses" in out.recommended_action.lower()


def test_default_branch_when_nothing_matches():
    """A low-impact finding that doesn't trigger any rule."""
    out = evaluate(
        _signal(
            defect_types=["bypass_diode"],  # no rule references this code directly
            string_underperformance_pct=0.0,
        ),
        CTX,
    )
    assert out.priority == 5
    assert out.confidence == "low"
    assert "log for trend analysis" in out.recommended_action.lower()
    assert out.truck_roll_justified is False


def test_string_outage_below_threshold_not_priority_1():
    """outage requires >90% underperformance to fire the dispatch rule."""
    out = evaluate(
        _signal(
            defect_types=["string_outage"],
            string_underperformance_pct=50.0,
        ),
        CTX,
    )
    # Falls through to default since string_outage isn't matched by later rules
    assert out.priority == 5


def test_validate_codes_against_taxonomy_passes_for_complete_set():
    """The validator should not raise when all referenced codes are present."""
    all_codes = {
        "hotspot_single", "hotspot_multi", "string_outage", "bypass_diode",
        "pid", "cell_crack", "soiling", "vegetation", "junction_box",
        "disconnected", "none_detected",
    }
    validate_codes_against_taxonomy(all_codes)  # should not raise


def test_validate_codes_against_taxonomy_raises_when_missing():
    incomplete = {"hotspot_single", "soiling"}  # missing several referenced codes
    with pytest.raises(RuntimeError, match="missing from"):
        validate_codes_against_taxonomy(incomplete)
