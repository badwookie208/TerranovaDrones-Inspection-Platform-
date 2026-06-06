"""Suggested-action surface for the AI assistant panel (PR δ''.3 of
the adaptive-assistant arc).

Generates canned-prompt suggestions the operator can click to
trigger the assistant without typing a question. The Qt panel
renders each :class:`SuggestedAction` as a button; clicking it
fires :meth:`AIAssistantPanel.ask_assistant` with the action's
``prompt`` text.

The suggestions are derived from the :class:`AssistantContext`
δ''.1 builds: recent calibration warnings → "Explain calibration
warnings"; high-severity findings present → "Draft customer
email for P0 findings"; selected finding → "Explain this
finding"; and so on. Pure-Python; Qt-free.

Adding new suggestion categories is intentionally easy — append
a new ``_suggest_X`` helper and call it from
:func:`build_suggested_actions`. The deliberately-simple shape
keeps suggestions auditable: a future compliance review can
inspect this module to see exactly what canned prompts the
operator can fire.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from terranova_operator.services.assistant_context import AssistantContext

#: Categories the panel uses for grouping / ordering. Adding a new
#: category here + the corresponding generator function below is
#: the contract for new suggestions.
SuggestedActionCategory = Literal[
    "calibration",
    "anomaly_remediation",
    "finding_explainer",
    "fleet_rollup",
]

#: Threshold for the "draft customer email" suggestion. Triggers
#: when at least this many high-severity (P0 + P1) findings exist
#: on the current run. Three matches the typical operator
#: workflow — one or two findings get explained inline; three or
#: more usually need a customer-side communication.
_HIGH_SEVERITY_EMAIL_THRESHOLD = 3


@dataclass(frozen=True)
class SuggestedAction:
    """One canned-prompt button the panel renders.

    Attributes
    ----------
    label
        Short button text the operator sees (≤ 50 chars
        recommended; longer wraps awkwardly in the panel).
    prompt
        The full prompt that gets passed to
        :meth:`AIAssistantPanel.ask_assistant` when the button is
        clicked. Phrased as a natural-language question the model
        will reason over.
    category
        One of :data:`SuggestedActionCategory`. The panel uses this
        for stable ordering + future per-category icons.
    rationale
        Free-text reason this suggestion was generated. Surfaced
        as the button's tooltip; helps the operator understand
        why the panel is suggesting it. Optional but recommended.
    """

    label: str
    prompt: str
    category: SuggestedActionCategory
    rationale: str = ""


def build_suggested_actions(context: AssistantContext) -> list[SuggestedAction]:
    """Return the suggestions the panel should render for *context*.

    The returned list is in display order (most-relevant first).
    Empty when the context doesn't surface anything actionable —
    the panel renders nothing in that case (no empty
    "Suggestions" section).
    """
    suggestions: list[SuggestedAction] = []
    suggestions.extend(_suggest_for_calibration_warnings(context))
    suggestions.extend(_suggest_for_high_severity_findings(context))
    suggestions.extend(_suggest_for_selected_finding(context))
    suggestions.extend(_suggest_for_fleet_rollup(context))
    return suggestions


def _suggest_for_calibration_warnings(
    context: AssistantContext,
) -> list[SuggestedAction]:
    """Surface a "Explain calibration warnings" suggestion when
    recent calibration events warrant it. Matches PR β''s
    canonical use case so the assistant feels like a natural
    upgrade rather than a new tool."""
    iec_warnings = [
        ev for ev in context.recent_audit_events
        if isinstance(ev, dict)
        and ev.get("event_type") == "calibration.iec_validity_warning"
    ]
    if not iec_warnings:
        return []
    return [SuggestedAction(
        label="Explain calibration warnings",
        prompt=(
            "Explain the calibration warnings on this run in plain "
            "language. Use the read_events tool to look at the "
            "calibration.iec_validity_warning + calibration."
            "source_resolved events, then summarise what fell back "
            "to an IEC default and what the operator should enter "
            "in intake to avoid the fallback next flight."
        ),
        category="calibration",
        rationale=(
            f"{len(iec_warnings)} calibration validity warning(s) "
            "in the recent audit log."
        ),
    )]


def _suggest_for_high_severity_findings(
    context: AssistantContext,
) -> list[SuggestedAction]:
    """When the current run carries enough high-severity findings,
    suggest drafting the customer email."""
    if context.site is None:
        return []
    high_count = context.site.high_severity_count or 0
    if high_count < _HIGH_SEVERITY_EMAIL_THRESHOLD:
        return []
    return [SuggestedAction(
        label=f"Draft customer email for {high_count} P0 / P1 findings",
        prompt=(
            f"This site has {high_count} high-severity findings on "
            "the most recent run. Use the compute_rollup tool if "
            "you need cross-site context, then draft a short "
            "customer email summarising the high-severity findings "
            "with the estimated annual revenue loss + the "
            "recommended action. Plain text; the operator will "
            "send it manually after review."
        ),
        category="anomaly_remediation",
        rationale=(
            f"{high_count} high-severity findings — typically "
            "warrants a customer-side communication."
        ),
    )]


def _suggest_for_selected_finding(
    context: AssistantContext,
) -> list[SuggestedAction]:
    """When the operator has a finding selected (e.g. on the
    Punchlist or Anomaly Detail surfaces), suggest the per-finding
    explainer."""
    if context.selected_finding is None:
        return []
    finding_id = context.selected_finding.finding_id
    return [SuggestedAction(
        label="Explain this finding",
        prompt=(
            f"Explain finding {finding_id} in plain language: what "
            "kind of defect this is, what the estimated annual "
            "revenue loss is, and what the operator should do "
            "about it. Use the read_events tool only if you need "
            "audit context to disambiguate. Plain text the "
            "operator can copy into a report."
        ),
        category="finding_explainer",
        rationale=f"Finding {finding_id} is currently selected.",
    )]


def _suggest_for_fleet_rollup(
    context: AssistantContext,
) -> list[SuggestedAction]:
    """When the operator is on a customer-scoped screen, suggest
    the fleet rollup — useful for ROI / portfolio queries."""
    if context.customer is None or not context.customer.slug:
        return []
    # Only surface on screens where the rollup is actionable.
    if context.screen_id not in ("customers", "sites", "dashboard"):
        return []
    customer_label = (
        context.customer.trade_name
        or context.customer.legal_name
        or context.customer.slug
    )
    return [SuggestedAction(
        label=f"Fleet rollup for {customer_label}",
        prompt=(
            f"Use the compute_rollup tool to fetch the fleet "
            f"rollup for customer slug {context.customer.slug!r}. "
            "Then summarise the total anomaly count, total P1 "
            "recoverable annual revenue, and which sites have the "
            "highest high-severity counts."
        ),
        category="fleet_rollup",
        rationale=f"Operator is on the {context.screen_id!r} screen.",
    )]
