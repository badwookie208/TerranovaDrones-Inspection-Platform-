from __future__ import annotations

"""NL query chat over structured customer-PDF findings (PR F of the
customer_pdf arc; refactored 2026-06-06 by PR α'' of the adaptive-
assistant arc to route through :mod:`tnv.ai`).

The operator types a question; the question + the full findings
JSON go to Claude as a single message exchange; the assistant's
reply comes back as plain text the Streamlit chat panel renders.

Design rules (PR #67 lineage, preserved through the PR α'' refactor):

* **Source-aware.** The system prompt teaches Claude that
  ``source`` is the provenance field — when the operator asks
  "how many panels did THEY flag vs OURS", the model filters on
  source. The brief calls this out as non-negotiable.
* **Never invent findings.** The system prompt explicitly tells
  the model to refuse to fabricate; the chat operates over the
  structured findings, not the raw PDF text.
* **Graceful degradation.** Missing ``anthropic`` SDK, missing
  ``ANTHROPIC_API_KEY``, or any API failure → :func:`ask` returns
  ``""`` and the UI surfaces a "no response" message.
* **Pure-Python.** No Streamlit imports here — Streamlit wiring
  lives in :mod:`frontend.customer_pdf_review`.

PR α'' refactor — what changed under the hood:

* :class:`ChatMessage` is now re-exported from :mod:`tnv.ai`; the
  dataclass shape is identical so existing call sites continue to
  work.
* :func:`ask` internally builds a :class:`tnv.ai.AskRequest`,
  routes through :class:`tnv.ai.ClaudeAPIClient`, and returns
  ``response.text`` (or ``""`` on any unavailable / failed
  outcome). The Anthropic SDK call shape is identical to PR #67's
  — the test suite's mocks against ``anthropic.Anthropic`` still
  work without changes.
* :func:`build_system_prompt` is preserved verbatim from PR #67 so
  the prompt text the model sees is byte-identical to before the
  refactor. New surfaces (PR β''+) will use
  :func:`tnv.ai.build_system_prompt` directly.
* Optional ``site_dir`` / ``tenant_id`` kwargs on :func:`ask`
  enable the new ``ai_assistance.query`` + ``ai_assistance.response``
  audit events (events #32 + #33). Existing call sites that don't
  pass them get the same behaviour as before — no audit emit.

C8 gap-review (2026-07) — DLP hardening of the egress path:

* :func:`ask` now routes through :func:`tnv.ai.get_client_for`
  (NOT a direct :class:`ClaudeAPIClient`), so per-tenant cloud
  opt-in + sensitivity routing apply: a ``BCSI`` / ``CEII`` finding
  (or a tenant that hasn't opted in) goes to an
  :class:`UnavailableClient` and NEVER reaches the cloud.
* :func:`ask` now calls :func:`tnv.ai.redact_for_egress` on the
  findings BEFORE they are serialised into the system prompt, so
  the free-text ``notes`` field (and any other non-allow-listed
  field) is stripped for every class except ``public``. This was
  the hole: the review panel sent the full findings JSON incl.
  ``notes`` raw to the cloud with no redaction + no routing.
* The review panel now threads ``site_dir`` / ``tenant_id`` so the
  #32 + #33 audit events fire for every review-chat call.
"""

import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from tnv.ai import (
    AskRequest,
    ChatMessage,
    ClaudeAPIClient,
    emit_query_event,
    emit_response_event,
    get_client_for,
    redact_for_egress,
)
from tnv.customer_pdf.schema import Finding

#: Surface identifier for redaction + audit. The per-(surface,
#: sensitivity_class) allow-list in :mod:`tnv.ai.redact` strips the
#: free-text ``notes`` field (and any other non-allow-listed key) for
#: every class except ``public`` — see the C8 gap-review.
SURFACE = "customer_pdf_chat"

logger = logging.getLogger(__name__)


DEFAULT_MODEL = "claude-sonnet-4-6"
DEFAULT_MAX_TOKENS = 1024
HISTORY_TURNS_MAX = 8
"""Cap the conversation history sent to Claude so a long-running
session doesn't grow context unboundedly. The full client-side
history is still rendered in the UI; only the API call is bounded."""


_SYSTEM_PROMPT_TEMPLATE = """You answer the Terra Nova operator's
natural-language questions about a set of inspection findings.

The findings are provided as JSON below. Each finding has:
  finding_id        UUID
  source            "customer_pdf" or "own_inspection" — provenance.
                    Treat these as distinct: customer findings are
                    the customer's claim; own findings are Terra
                    Nova's own inspection.
  component_id      vendor-specific structural identifier
  component_type    "panel" / "module" / "string" / etc.
  defect_type       "bypass diode" / "hot spot" / "PID" / ...
  severity          "critical" / "high" / "medium" / "low" / etc.
  confidence_tier   "rtk_cm" / "standard_gps_m" / "flight_log_m" /
                    "db_approx" / "manual" / "unresolved"
  readings          dict of numeric measurements (delta_t_c, etc.)
  coordinates       {{x: lon, y: lat, crs}} or null
  pixel_position    {{col, row}} in the ortho or null
  timestamp         ISO 8601 when known
  notes             free-text context

Rules:
* Always honor the source field. When the operator asks "how many
  panels did THEY flag vs OURS", filter on source.
* When you cite a finding, include its component_id and source.
* If the data doesn't support an answer, say so plainly. Do not
  invent findings that aren't in the JSON.
* Reply in plain text; no markdown headers, no XML — just the
  answer the operator can copy into a report.

Findings ({n} total):
{findings_json}
"""


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def is_available() -> bool:
    """True iff :mod:`anthropic` is importable AND
    ``ANTHROPIC_API_KEY`` is set in the environment. Cached so the
    chat panel can probe once per Streamlit session."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------


def build_system_prompt(findings: list[Finding]) -> str:
    """Render the system prompt with the findings serialised as JSON.

    Preserved verbatim from PR #67 so the prompt the model sees is
    byte-identical before/after the PR α'' refactor. New AI
    assistance surfaces (PR β''+) use the generalised
    :func:`tnv.ai.build_system_prompt` builder directly.

    NOTE (C8 gap-review): this renders the *full* finding dicts
    (incl. ``notes``). It is a pure renderer — it does NOT redact.
    The egress path in :func:`ask` redacts via
    :func:`tnv.ai.redact_for_egress` and renders the redacted dicts
    through :func:`_render_system_prompt`. Do not send the output of
    this function to a cloud LLM without redacting first.
    """
    payload = [f.to_dict() for f in findings]
    return _render_system_prompt(payload)


def _render_system_prompt(payload: list[dict]) -> str:
    """Render the system-prompt template from already-serialised (and,
    on the egress path, already-redacted) finding dicts.

    Split out from :func:`build_system_prompt` so :func:`ask` can
    redact the finding dicts BEFORE they are serialised into the
    prompt, without changing the public ``build_system_prompt``
    signature the test-suite + prompt-parity checks rely on.
    """
    return _SYSTEM_PROMPT_TEMPLATE.format(
        n=len(payload),
        findings_json=json.dumps(payload, indent=2, sort_keys=True),
    )


def _serialize_history(history: list[ChatMessage] | None) -> list[dict]:
    """Trim to the last :data:`HISTORY_TURNS_MAX` entries and project
    to the Anthropic-API message shape. Preserved from PR #67 for
    backward-compat — internal helper, not part of the public surface."""
    if not history:
        return []
    trimmed = history[-HISTORY_TURNS_MAX:]
    return [{"role": msg.role, "content": msg.content} for msg in trimmed]


# ---------------------------------------------------------------------------
# Call surface
# ---------------------------------------------------------------------------


def ask(
    findings: list[Finding],
    user_question: str,
    history: list[ChatMessage] | None = None,
    *,
    model: str = DEFAULT_MODEL,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    site_dir: Path | None = None,
    tenant_id: str = "",
    tenant_dir: Path | None = None,
    sensitivity_class: str = "farmer_confidential",
) -> str:
    """Send the operator's question + the (redacted) findings to Claude.

    Returns the assistant's plain-text reply, or ``""`` on any
    unavailable / failed outcome (backend down, SDK / key missing,
    tenant not opted in, sensitivity class routes to local, empty
    question, API error). Never raises — Q8 silent-degradation.

    C8 gap-review — this is now DLP-safe by construction, matching
    :func:`frontend.customer_assistant.ask_about_findings`:

    1. **Redact before egress.** The findings are serialised then
       passed through :func:`tnv.ai.redact_for_egress` keyed on
       ``(customer_pdf_chat, sensitivity_class)`` BEFORE they enter
       the system prompt. The free-text ``notes`` field is stripped
       for every class except ``public`` — an operator can't leak
       BCSI-relevant context typed into ``notes`` to the cloud.
    2. **Route, don't hard-wire.** The backend comes from
       :func:`tnv.ai.get_client_for`, so ``BCSI`` / ``CEII`` findings
       (and tenants that haven't opted into cloud AI) route to an
       :class:`UnavailableClient` and no cloud call is attempted.
    3. **Audit unconditionally.** When ``site_dir`` is provided the
       #32 + #33 events fire for every outcome (success AND
       unavailable), including the empty-question short-circuit.

    Parameters
    ----------
    findings, user_question, history, model, max_tokens
        As PR #67. ``model`` / ``max_tokens`` are honoured when the
        route lands on the cloud client.
    site_dir
        When provided, the call emits ``ai_assistance.query`` +
        ``ai_assistance.response`` audit events (#32 + #33) against
        that site's audit log. The review panel always passes it.
    tenant_id
        Customer slug; audit-event field.
    tenant_dir
        ``customers/<slug>/`` directory for the per-tenant cloud
        opt-in check (:func:`tnv.ai.get_client_for`). ``None`` falls
        back to the headless ``ANTHROPIC_API_KEY`` gate.
    sensitivity_class
        One of the five DLP classes; drives BOTH the redaction
        allow-list and the backend routing. Defaults to
        ``"farmer_confidential"`` — the platform's canonical default
        for customer-PDF findings.
    """
    if not user_question.strip():
        if site_dir is not None:
            _emit_audit_events(
                site_dir=site_dir,
                tenant_id=tenant_id,
                sensitivity_class=sensitivity_class,
                backend="unavailable",
                prompt_token_count=None,
                history_turn_count=len(history or []),
                response_token_count=None,
                latency_ms=None,
                model_version=None,
                unavailable_reason="empty_question",
            )
        return ""

    # (1) Redact BEFORE anything egresses — allow-list per
    # (surface, sensitivity_class); strips `notes` + any other
    # non-allow-listed field.
    redacted = redact_for_egress(
        [f.to_dict() for f in findings],
        surface=SURFACE,
        sensitivity_class=sensitivity_class,
    )
    request = AskRequest(
        user_question=user_question,
        system_prompt=_render_system_prompt(redacted),
        history=list(history or []),
        sensitivity_class=sensitivity_class,
        role="customer",
        surface=SURFACE,
        tenant_id=tenant_id,
    )
    # (2) Route by sensitivity class + tenant opt-in — BCSI / CEII /
    # not-opted-in never reach the cloud.
    client = get_client_for(sensitivity_class, tenant_dir=tenant_dir)
    if isinstance(client, ClaudeAPIClient):
        client.model = model
        client.max_tokens = max_tokens
    response = client.ask(request)

    # (3) Audit both outcomes when we have a site context.
    if site_dir is not None:
        _emit_audit_events(
            site_dir=site_dir,
            tenant_id=tenant_id,
            sensitivity_class=sensitivity_class,
            backend=response.backend or client.backend,
            prompt_token_count=response.prompt_token_count,
            history_turn_count=min(len(history or []), HISTORY_TURNS_MAX),
            response_token_count=response.response_token_count,
            latency_ms=response.latency_ms,
            model_version=response.model_version,
            unavailable_reason=response.reason,
        )

    if response.unavailable:
        if response.reason == "api_call_failed":
            logger.warning(
                "customer_pdf_chat.ask: Anthropic call failed (unavailable=%s)",
                response.reason,
            )
        return ""
    return response.text


def _emit_audit_events(
    *,
    site_dir: Path,
    tenant_id: str,
    sensitivity_class: str,
    backend: str,
    prompt_token_count: int | None,
    history_turn_count: int,
    response_token_count: int | None,
    latency_ms: float | None,
    model_version: str | None,
    unavailable_reason: str | None,
) -> None:
    """Emit both #32 + #33 events. Best-effort — never raises."""
    emit_query_event(
        site_dir=site_dir,
        tenant_id=tenant_id,
        site_id="",
        mission_id="",
        domain="frontend",
        actor="frontend.customer_pdf_chat.ask",
        surface="customer_pdf_chat",
        role="customer",
        sensitivity_class=sensitivity_class,
        backend=backend,
        prompt_token_count=prompt_token_count,
        history_turn_count=history_turn_count,
    )
    emit_response_event(
        site_dir=site_dir,
        tenant_id=tenant_id,
        site_id="",
        mission_id="",
        domain="frontend",
        actor="frontend.customer_pdf_chat.ask",
        surface="customer_pdf_chat",
        role="customer",
        sensitivity_class=sensitivity_class,
        backend=backend,
        response_token_count=response_token_count,
        latency_ms=latency_ms,
        model_version=model_version,
        unavailable_reason=unavailable_reason,
    )
