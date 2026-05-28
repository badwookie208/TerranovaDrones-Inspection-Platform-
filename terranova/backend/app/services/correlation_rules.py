"""
Correlation rules: map (defect pattern + production gap) -> recommended action.

Rule-based for v1. Each rule has explicit conditions and outputs.
Rules are evaluated in order; first match wins. Order matters.

Why rule-based and not ML?
- Enterprise customers (asset managers, O&M directors) need explainable,
  auditable findings. "The model says fix it" is unacceptable.
- Each finding becomes a work order with dollars attached; mistakes cost money.
- Rules can be tuned per customer based on their cost structure.
- This is the founder's domain expertise codified.

When ML eventually augments this, ML should produce features (defect
classification, severity scoring) that feed INTO these rules — not replace them.

Defect codes are strings matching `defect_types.code` rows seeded by Alembic
migration 0002. The taxonomy table is the single source of truth — see
REFERENCED_CODES and validate_codes_against_taxonomy() below. Wire that
validator into FastAPI startup in Prompt 03 so taxonomy drift fails fast.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional


class Severity(int, Enum):
    """Code-side mirror of the Defect.severity integer (1-5). DB stores int."""
    INFO = 1
    LOW = 2
    MEDIUM = 3
    HIGH = 4
    CRITICAL = 5


# Defect codes referenced by the rules in this file. Must be a subset of the
# codes seeded by Alembic migration 0002 into the defect_types table.
#
# Codes seeded but not referenced here (bypass_diode, cell_crack, junction_box,
# disconnected) are valid taxonomy entries that no rule currently matches —
# they're handled by the default "log and re-evaluate" branch.
REFERENCED_CODES: frozenset[str] = frozenset({
    "hotspot_single",
    "hotspot_multi",
    "string_outage",
    "pid",
    "soiling",
    "vegetation",
    "none_detected",
})


def validate_codes_against_taxonomy(known_codes: Iterable[str]) -> None:
    """Fail-fast guard against taxonomy drift.

    To be called by the FastAPI startup lifespan handler (wired up in Prompt 03)
    with the set of `defect_types.code` rows where `vertical='solar'`. Raises if
    any code referenced by rules in this module is missing from the DB.
    """
    missing = REFERENCED_CODES - set(known_codes)
    if missing:
        raise RuntimeError(
            "correlation_rules references defect codes missing from the "
            f"solar defect taxonomy: {sorted(missing)}. Either add them via a "
            "new Alembic migration or remove the references."
        )


@dataclass
class CorrelationInput:
    defect_types: list[str]
    max_severity: Severity
    affected_modules: int
    string_underperformance_pct: float  # 0-100, positive = underperforming
    string_underperformance_duration_days: int
    adjacent_strings_normal: bool
    weather_normalized: bool


@dataclass
class CorrelationOutput:
    priority: int  # 1 = highest
    confidence: str  # "high", "medium", "low"
    finding_summary: str
    recommended_action: str
    estimated_recovery_kw: float
    truck_roll_justified: bool
    payback_months_estimate: Optional[int]
    notes: list[str]


def evaluate(signal: CorrelationInput, ctx: dict) -> CorrelationOutput:
    """
    Evaluate a defect pattern against production data and return a finding.

    ctx contains site-level constants:
      - module_wp (e.g., 400 = 400Wp per module)
      - kwh_price_usd (e.g., 0.05)
      - sun_hours_per_day (e.g., 4.5)
      - module_replacement_cost_usd (e.g., 300 installed)
      - truck_roll_cost_usd (e.g., 1200)
    """
    annual_kwh_per_kw = ctx["sun_hours_per_day"] * 365
    annual_value_per_kw = annual_kwh_per_kw * ctx["kwh_price_usd"]

    # Rule 1: String outage with confirmed zero production
    if (
        "string_outage" in signal.defect_types
        and signal.string_underperformance_pct > 90
    ):
        recovery_kw = (signal.affected_modules * ctx["module_wp"]) / 1000
        return CorrelationOutput(
            priority=1,
            confidence="high",
            finding_summary=(
                f"Complete string outage confirmed: {signal.affected_modules} "
                "modules producing <10% of expected."
            ),
            recommended_action=(
                "Dispatch field tech immediately. Check string fuse at combiner, "
                "then trace to module-level disconnection. Likely fuse, connector, "
                "or junction box failure."
            ),
            estimated_recovery_kw=recovery_kw,
            truck_roll_justified=True,
            payback_months_estimate=1,
            notes=[
                "Adjacent strings normal"
                if signal.adjacent_strings_normal
                else "Check adjacent strings — may indicate combiner issue"
            ],
        )

    # Rule 2: Multi-module hotspots correlated with measurable underperformance
    if (
        "hotspot_multi" in signal.defect_types
        and signal.string_underperformance_pct >= 5
        and signal.string_underperformance_duration_days >= 14
    ):
        # Assume 70% recovery on module replacement
        recovery_kw = (signal.affected_modules * ctx["module_wp"] * 0.7) / 1000
        annual_value = recovery_kw * annual_value_per_kw
        replacement_cost = (
            signal.affected_modules * ctx["module_replacement_cost_usd"]
            + ctx["truck_roll_cost_usd"]
        )
        payback = (
            int((replacement_cost / annual_value) * 12) if annual_value > 0 else None
        )

        return CorrelationOutput(
            priority=2,
            confidence="high",
            finding_summary=(
                f"{signal.affected_modules} modules with multi-cell hotspots; "
                f"string underperforming {signal.string_underperformance_pct:.1f}% "
                f"over {signal.string_underperformance_duration_days} days."
            ),
            recommended_action=(
                f"Schedule module replacement. Bring {signal.affected_modules} "
                "replacement modules + IV curve tracer to confirm failure mode "
                "before swap."
            ),
            estimated_recovery_kw=recovery_kw,
            truck_roll_justified=payback is not None and payback <= 36,
            payback_months_estimate=payback,
            notes=[
                "Bypass diode failure suspected"
                if signal.affected_modules <= 3
                else "Likely manufacturing defect cluster — check warranty"
            ],
        )

    # Rule 3: Single-module hotspot, no measurable string impact
    if (
        "hotspot_single" in signal.defect_types
        and signal.string_underperformance_pct < 3
        and signal.max_severity <= Severity.MEDIUM
    ):
        return CorrelationOutput(
            priority=4,
            confidence="medium",
            finding_summary=(
                "Single-module hotspot detected; no measurable production impact "
                "at string level."
            ),
            recommended_action=(
                "Monitor. Re-inspect in 90 days. Replace only if thermal delta "
                "increases or string production declines."
            ),
            estimated_recovery_kw=0,
            truck_roll_justified=False,
            payback_months_estimate=None,
            notes=["Likely cell-level defect within bypass diode tolerance"],
        )

    # Rule 4: PID detected (potential induced degradation)
    if "pid" in signal.defect_types:
        recovery_kw = (signal.affected_modules * ctx["module_wp"] * 0.5) / 1000
        return CorrelationOutput(
            priority=2,
            confidence="medium",
            finding_summary=(
                f"PID pattern detected on {signal.affected_modules} modules. "
                "Pattern consistent with potential induced degradation, "
                "not isolated defect."
            ),
            recommended_action=(
                "Apply PID mitigation: install PID box on affected inverter(s) "
                "or implement nighttime voltage regulation. Replacement is last "
                "resort."
            ),
            estimated_recovery_kw=recovery_kw,
            truck_roll_justified=True,
            payback_months_estimate=18,
            notes=[
                "Check inverter grounding configuration",
                "Consider site-wide PID survey",
            ],
        )

    # Rule 5: Soiling with seasonal underperformance
    if (
        "soiling" in signal.defect_types
        and signal.string_underperformance_pct >= 3
    ):
        return CorrelationOutput(
            priority=3,
            confidence="high",
            finding_summary=(
                f"Soiling pattern detected; string underperforming "
                f"{signal.string_underperformance_pct:.1f}%."
            ),
            recommended_action=(
                "Schedule module wash. Compare adjacent strings after wash to "
                "confirm soiling vs other causes."
            ),
            estimated_recovery_kw=0,
            truck_roll_justified=signal.string_underperformance_pct >= 5,
            payback_months_estimate=2,
            notes=["Consider wash cycle adjustment if soiling is recurrent"],
        )

    # Rule 6: Vegetation shading
    if "vegetation" in signal.defect_types:
        return CorrelationOutput(
            priority=3,
            confidence="high",
            finding_summary="Vegetation encroachment causing partial shading.",
            recommended_action=(
                "Schedule vegetation management. No module replacement required."
            ),
            estimated_recovery_kw=0,
            truck_roll_justified=True,
            payback_months_estimate=3,
            notes=[
                "Recurring vegetation issue — review O&M scope with grounds contractor"
            ],
        )

    # Rule 7: Underperformance with no defects detected (the interesting case)
    # This is the highest-value finding most vendors miss.
    if (
        (not signal.defect_types or signal.defect_types == ["none_detected"])
        and signal.string_underperformance_pct >= 5
        and signal.string_underperformance_duration_days >= 30
    ):
        return CorrelationOutput(
            priority=2,
            confidence="low",
            finding_summary=(
                f"String underperforming {signal.string_underperformance_pct:.1f}% "
                f"over {signal.string_underperformance_duration_days} days; "
                "no thermal defects detected."
            ),
            recommended_action=(
                "Likely DC-side or BOS issue: check combiner fuses, MC4 connectors, "
                "string voltage with multimeter. Drone inspection did not surface "
                "module-level cause."
            ),
            estimated_recovery_kw=(signal.string_underperformance_pct / 100) * 8,
            truck_roll_justified=True,
            payback_months_estimate=2,
            notes=[
                "Consider IV curve trace",
                "Check inverter MPPT efficiency on this string",
            ],
        )

    # Default: visual finding, no action
    return CorrelationOutput(
        priority=5,
        confidence="low",
        finding_summary="Defect detected but no actionable correlation with production data.",
        recommended_action=(
            "Log for trend analysis. Re-evaluate at next inspection."
        ),
        estimated_recovery_kw=0,
        truck_roll_justified=False,
        payback_months_estimate=None,
        notes=[],
    )
