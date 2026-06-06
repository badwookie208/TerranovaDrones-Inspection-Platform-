"""Tests for terranova_operator.services.suggested_actions —
PR δ''.3 of the adaptive-assistant arc.

Coverage:
- Empty context returns no suggestions.
- IEC validity warnings in recent events → calibration suggestion.
- high_severity_count >= threshold → "Draft customer email" suggestion.
- Selected finding present → per-finding explainer suggestion.
- Customer + relevant screen → fleet rollup suggestion.
- Combination contexts surface all relevant suggestions.
- Each suggestion carries a non-empty rationale (tooltip discipline).
- Pure function: no mutation of the input context.
"""
from __future__ import annotations

from pathlib import Path

from terranova_operator.services.assistant_context import (
    AssistantContext,
    CustomerContext,
    FindingContext,
    SiteContext,
)
from terranova_operator.services.suggested_actions import (
    SuggestedAction,
    build_suggested_actions,
)


def _ctx(
    *,
    screen_id: str = "",
    site: SiteContext | None = None,
    customer: CustomerContext | None = None,
    selected_finding: FindingContext | None = None,
    recent_events: tuple[dict, ...] = (),
) -> AssistantContext:
    return AssistantContext(
        screen_id=screen_id,
        site=site,
        customer=customer,
        selected_finding=selected_finding,
        recent_audit_events=recent_events,
        sensitivity_class="farmer_confidential",
    )


def _iec_warning() -> dict:
    return {
        "event_type": "calibration.iec_validity_warning",
        "severity": "warning",
        "details": {"field": "emissivity"},
    }


def _site_with_severity(count: int) -> SiteContext:
    return SiteContext(
        short_id="acme-x",
        name="Test Site",
        vertical="solar",
        high_severity_count=count,
    )


# --------------------------------------------------------------------------- #
# Empty                                                                        #
# --------------------------------------------------------------------------- #


def test_empty_context_returns_no_suggestions():
    assert build_suggested_actions(_ctx()) == []


# --------------------------------------------------------------------------- #
# Per-trigger surfaces                                                         #
# --------------------------------------------------------------------------- #


def test_iec_warnings_surface_calibration_suggestion():
    suggestions = build_suggested_actions(_ctx(recent_events=(_iec_warning(),)))
    assert len(suggestions) == 1
    assert suggestions[0].category == "calibration"
    assert "calibration warnings" in suggestions[0].label.lower()


def test_multiple_iec_warnings_still_one_suggestion():
    """Per-event surfaces would clutter the panel — one canned
    prompt covers all warnings on the run."""
    suggestions = build_suggested_actions(_ctx(
        recent_events=(_iec_warning(), _iec_warning(), _iec_warning()),
    ))
    cal_suggestions = [s for s in suggestions if s.category == "calibration"]
    assert len(cal_suggestions) == 1
    # Rationale carries the count for transparency.
    assert "3" in cal_suggestions[0].rationale


def test_high_severity_count_above_threshold_surfaces_email_suggestion():
    suggestions = build_suggested_actions(_ctx(site=_site_with_severity(5)))
    email = [s for s in suggestions if s.category == "anomaly_remediation"]
    assert len(email) == 1
    assert "5" in email[0].label
    assert "draft" in email[0].prompt.lower()


def test_high_severity_count_below_threshold_no_email_suggestion():
    suggestions = build_suggested_actions(_ctx(site=_site_with_severity(2)))
    email = [s for s in suggestions if s.category == "anomaly_remediation"]
    assert email == []


def test_no_site_no_email_suggestion():
    suggestions = build_suggested_actions(_ctx(site=None))
    email = [s for s in suggestions if s.category == "anomaly_remediation"]
    assert email == []


def test_selected_finding_surfaces_explainer_suggestion():
    finding = FindingContext(
        finding_id="A-001",
        payload={"id": "A-001", "class_slug": "string_outage"},
    )
    suggestions = build_suggested_actions(_ctx(selected_finding=finding))
    expl = [s for s in suggestions if s.category == "finding_explainer"]
    assert len(expl) == 1
    assert "A-001" in expl[0].prompt
    assert "A-001" in expl[0].rationale


def test_customer_on_relevant_screen_surfaces_rollup_suggestion():
    customer = CustomerContext(slug="acme", legal_name="Acme Energy",
                               trade_name="Acme")
    suggestions = build_suggested_actions(_ctx(
        screen_id="dashboard", customer=customer,
    ))
    rollup = [s for s in suggestions if s.category == "fleet_rollup"]
    assert len(rollup) == 1
    assert "Acme" in rollup[0].label
    assert "acme" in rollup[0].prompt  # slug appears in the prompt


def test_customer_on_irrelevant_screen_skips_rollup_suggestion():
    """The rollup tool is fleet-level; surfacing it on the audit
    screen would be noise."""
    customer = CustomerContext(slug="acme")
    suggestions = build_suggested_actions(_ctx(
        screen_id="audit", customer=customer,
    ))
    rollup = [s for s in suggestions if s.category == "fleet_rollup"]
    assert rollup == []


# --------------------------------------------------------------------------- #
# Combination + ordering                                                       #
# --------------------------------------------------------------------------- #


def test_full_context_surfaces_all_relevant_suggestions():
    finding = FindingContext(
        finding_id="A-007",
        payload={"id": "A-007"},
    )
    customer = CustomerContext(slug="acme")
    site = _site_with_severity(7)
    ctx = _ctx(
        screen_id="sites",
        site=site,
        customer=customer,
        selected_finding=finding,
        recent_events=(_iec_warning(),),
    )
    suggestions = build_suggested_actions(ctx)
    categories = {s.category for s in suggestions}
    assert categories == {
        "calibration",
        "anomaly_remediation",
        "finding_explainer",
        "fleet_rollup",
    }


def test_suggestion_ordering_is_deterministic():
    """Order is part of the contract — Qt buttons render in the
    list order; future visual treatment may depend on it."""
    finding = FindingContext(finding_id="A-001", payload={"id": "A-001"})
    customer = CustomerContext(slug="acme")
    site = _site_with_severity(5)
    ctx = _ctx(
        screen_id="sites",
        site=site,
        customer=customer,
        selected_finding=finding,
        recent_events=(_iec_warning(),),
    )
    suggestions = build_suggested_actions(ctx)
    # Calibration comes first (highest-leverage); finding/email
    # next; rollup last.
    assert [s.category for s in suggestions] == [
        "calibration",
        "anomaly_remediation",
        "finding_explainer",
        "fleet_rollup",
    ]


def test_each_suggestion_has_rationale():
    """Tooltip discipline — every suggestion explains why it
    surfaced so the operator can understand the panel's logic."""
    finding = FindingContext(finding_id="A-001", payload={"id": "A-001"})
    suggestions = build_suggested_actions(_ctx(selected_finding=finding))
    for s in suggestions:
        assert s.rationale, f"suggestion {s.label!r} has no rationale"


def test_pure_function_no_input_mutation():
    site = _site_with_severity(5)
    ctx = _ctx(site=site, recent_events=(_iec_warning(),))
    # Frozen dataclass means mutation would raise; tests just
    # verify the function doesn't try.
    build_suggested_actions(ctx)
    assert ctx.site.high_severity_count == 5
