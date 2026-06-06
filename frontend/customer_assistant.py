from __future__ import annotations

"""Customer-side AI assistant — PR γ'' of the adaptive-assistant arc.

Broader customer surface than PR #67's :mod:`frontend.customer_pdf_chat`
(which stays as-is for the customer-PDF review view): operates on
the structured solar anomalies the customer portal + delivery
surfaces render, and supports two call shapes:

* :func:`ask_about_findings` — answer questions over the full
  findings list (ROI / annual_loss_usd rollups; "show me only the
  P0 + P1 findings"; "compare to prior inspections of this site").
* :func:`ask_about_finding` — answer questions about one specific
  finding (the per-row "Explain this finding" inline button on
  the customer portal's findings table).

Design rules — PR α'' + PR β'' lineage:

* **Tenant-scoped by structural filter, then redacted before egress.**
  Callers are expected to pass already-tenant-filtered findings
  (working-agreement #2 via
  :func:`frontend.customer_view.filter_detections_for_customer`).
  :func:`tnv.ai.redact_for_egress` applies the per-(surface,
  sensitivity_class) allow-list on top — a bug in either layer
  alone does not produce a leak.
* **Routing via tnv.ai.get_client_for** — per-Q1 hybrid: cloud for
  ``public`` + ``farmer_confidential``;
  :class:`UnavailableClient` for ``BCSI`` + ``CEII`` +
  ``pseudonymised``. Per-tenant cloud opt-in (Q3) honoured via the
  ``cloud_service.enabled`` event keyed on ``use_anthropic_api``.
* **Silent degradation** (Q8) — every backend failure returns
  ``""`` so the Streamlit caller renders a "no response" message
  without ever needing to check the client type. Same posture as
  PR #67's :func:`frontend.customer_pdf_chat.ask`.
* **Audit events #32 + #33** fire on every call attempted with
  ``surface="customer_assistant"`` + ``role="customer"`` —
  metadata only, no prompt / response / structured content.
* **Pure-Python** — no Streamlit imports here; the Streamlit
  wiring lives in :mod:`frontend.customer_pdf_review` or the
  customer-portal generator. Keeps this module testable against a
  mocked Anthropic boundary.
"""

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from tnv.ai import (
    AskRequest,
    ChatMessage,
    build_system_prompt,
    emit_query_event,
    emit_response_event,
    get_client_for,
    redact_for_egress,
)

logger = logging.getLogger(__name__)

#: Re-exported from :mod:`tnv.ai.client` so callers can construct
#: turns without importing the lower-level package directly. Matches
#: the customer_pdf_chat re-export pattern PR α'' established.
__all__ = [
    "ChatMessage",
    "ask_about_finding",
    "ask_about_findings",
    "is_available",
]

DEFAULT_SURFACE = "customer_assistant"
DEFAULT_ROLE = "customer"
DEFAULT_SENSITIVITY_CLASS = "farmer_confidential"
DEFAULT_DOMAIN = "frontend"

HISTORY_TURNS_MAX = 8


@lru_cache(maxsize=1)
def is_available() -> bool:
    """True iff :mod:`anthropic` is importable AND
    ``ANTHROPIC_API_KEY`` is set.

    Mirrors :func:`frontend.customer_pdf_chat.is_available` shape so
    Streamlit panels can probe once per session without growing
    bespoke availability logic per surface. The per-tenant
    cloud-opt-in gate is enforced at call time by
    :func:`tnv.ai.get_client_for` — :func:`is_available` is the
    coarse "any cloud LLM at all" gate.
    """
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def ask_about_findings(
    findings: list[dict],
    user_question: str,
    *,
    history: list[ChatMessage] | None = None,
    site_dir: Path | None = None,
    tenant_id: str = "",
    tenant_dir: Path | None = None,
    sensitivity_class: str = DEFAULT_SENSITIVITY_CLASS,
) -> str:
    """Answer the customer's question over a full findings list.

    Powers the customer-portal chat surface + the customer_pdf
    review's "what should we do?" rollup queries. Returns the
    assistant's plain-text reply, or ``""`` on any unavailable /
    failed outcome.

    Parameters
    ----------
    findings
        Tenant-filtered list of solar anomaly dicts (typically the
        ``to_dict()`` output of
        :class:`tnv.classify.ClassifiedAnomaly`). Caller is
        responsible for the structural tenant filter
        (:func:`frontend.customer_view.filter_detections_for_customer`).
        This module applies redaction on top via
        :func:`tnv.ai.redact_for_egress` keyed on
        ``(customer_assistant, sensitivity_class)``.
    user_question
        Plain-text customer question. Empty / whitespace-only
        questions short-circuit to ``""``.
    history
        Prior conversation turns. Capped at
        :data:`HISTORY_TURNS_MAX` at the client layer.
    site_dir
        Site directory for the audit-event emit. ``None`` skips
        the emit (matches PR #67's call shape from Streamlit
        panels that don't have a site context — though for the
        customer portal this should normally be set).
    tenant_id
        Customer slug. Flows into the audit event +
        :class:`AskRequest`. Required for the per-tenant cloud
        opt-in gate to apply.
    tenant_dir
        ``customers/<slug>/`` directory for the cloud opt-in
        check. ``None`` falls back to the headless
        ``ANTHROPIC_API_KEY`` gate per PR #67 posture.
    sensitivity_class
        One of the five DLP classes. Drives routing + redaction;
        defaults to ``farmer_confidential`` (the platform's
        canonical default).
    """
    if not user_question.strip():
        return ""
    redacted = redact_for_egress(
        findings,
        surface=DEFAULT_SURFACE,
        sensitivity_class=sensitivity_class,
    )
    return _ask(
        structured_context=redacted,
        context_label="Findings",
        user_question=user_question,
        history=history,
        site_dir=site_dir,
        tenant_id=tenant_id,
        tenant_dir=tenant_dir,
        sensitivity_class=sensitivity_class,
    )


def ask_about_finding(
    finding: dict,
    user_question: str,
    *,
    history: list[ChatMessage] | None = None,
    site_dir: Path | None = None,
    tenant_id: str = "",
    tenant_dir: Path | None = None,
    sensitivity_class: str = DEFAULT_SENSITIVITY_CLASS,
) -> str:
    """Per-row "Explain this finding" — powers the inline button
    on the customer portal's findings table.

    Thin wrapper around :func:`ask_about_findings` with a
    single-finding list. Defaults to the canonical "explain this
    finding" question when *user_question* is empty so the inline
    button can fire without prompting the customer first.
    """
    effective_question = (
        user_question.strip()
        or "Explain this finding in plain language, including its impact "
           "on annual revenue, and what action to take."
    )
    return ask_about_findings(
        findings=[finding],
        user_question=effective_question,
        history=history,
        site_dir=site_dir,
        tenant_id=tenant_id,
        tenant_dir=tenant_dir,
        sensitivity_class=sensitivity_class,
    )


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------


def _ask(
    *,
    structured_context: Any,
    context_label: str,
    user_question: str,
    history: list[ChatMessage] | None,
    site_dir: Path | None,
    tenant_id: str,
    tenant_dir: Path | None,
    sensitivity_class: str,
) -> str:
    """Shared body of ask_about_findings + ask_about_finding."""
    system_prompt = build_system_prompt(
        role=DEFAULT_ROLE,
        sensitivity_class=sensitivity_class,
        surface=DEFAULT_SURFACE,
        structured_context=structured_context,
        context_label=context_label,
    )
    request = AskRequest(
        user_question=user_question,
        system_prompt=system_prompt,
        history=list(history or []),
        sensitivity_class=sensitivity_class,
        role=DEFAULT_ROLE,
        surface=DEFAULT_SURFACE,
        tenant_id=tenant_id,
    )
    client = get_client_for(sensitivity_class, tenant_dir=tenant_dir)
    response = client.ask(request)

    if site_dir is not None:
        emit_query_event(
            site_dir=site_dir,
            tenant_id=tenant_id,
            site_id=site_dir.name,
            mission_id="",
            domain=DEFAULT_DOMAIN,
            actor="frontend.customer_assistant",
            surface=DEFAULT_SURFACE,
            role=DEFAULT_ROLE,
            sensitivity_class=sensitivity_class,
            backend=response.backend or client.backend,
            prompt_token_count=response.prompt_token_count,
            history_turn_count=min(len(history or []), HISTORY_TURNS_MAX),
        )
        emit_response_event(
            site_dir=site_dir,
            tenant_id=tenant_id,
            site_id=site_dir.name,
            mission_id="",
            domain=DEFAULT_DOMAIN,
            actor="frontend.customer_assistant",
            surface=DEFAULT_SURFACE,
            role=DEFAULT_ROLE,
            sensitivity_class=sensitivity_class,
            backend=response.backend or client.backend,
            response_token_count=response.response_token_count,
            latency_ms=response.latency_ms,
            model_version=response.model_version,
            unavailable_reason=response.reason,
        )

    if response.unavailable:
        if response.reason == "api_call_failed":
            logger.warning(
                "customer_assistant._ask: backend call failed (reason=%s)",
                response.reason,
            )
        return ""
    return response.text
