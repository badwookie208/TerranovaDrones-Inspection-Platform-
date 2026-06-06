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
)
from tnv.customer_pdf.schema import Finding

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
    """
    payload = [f.to_dict() for f in findings]
    return _SYSTEM_PROMPT_TEMPLATE.format(
        n=len(findings),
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
    sensitivity_class: str = "farmer_confidential",
) -> str:
    """Send the operator's question + the findings JSON to Claude.

    Returns the assistant's plain-text reply, or ``""`` on any
    failure (SDK missing, API key missing, API call failed, response
    empty). Failures are logged at ``warning`` so the operator can
    inspect the run output.

    PR α'' refactor: this routes through :class:`tnv.ai.ClaudeAPIClient`
    internally. The Anthropic SDK call shape is identical to PR #67's
    so the existing test mocks against ``anthropic.Anthropic`` still
    work.

    Parameters
    ----------
    findings, user_question, history, model, max_tokens
        Identical to PR #67's signature.
    site_dir
        Optional — when provided, the call emits
        ``ai_assistance.query`` + ``ai_assistance.response`` audit
        events (#32 + #33) against that site's audit log. Leave
        ``None`` (the default) for backward-compat with existing
        Streamlit call sites that don't have a site_dir context;
        PR β''+ call sites will pass it.
    tenant_id, sensitivity_class
        Audit-event metadata; only used when ``site_dir`` is
        provided. ``sensitivity_class`` defaults to
        ``"farmer_confidential"`` per the DLP framework's default
        — customer-PDF findings carry that classification.
    """
    if not is_available() or not user_question.strip():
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
                unavailable_reason=(
                    "empty_question" if not user_question.strip() else "sdk_missing"
                ),
            )
        return ""

    request = AskRequest(
        user_question=user_question,
        system_prompt=build_system_prompt(findings),
        history=list(history or []),
        sensitivity_class=sensitivity_class,
        role="customer",
        surface="customer_pdf_chat",
        tenant_id=tenant_id,
    )
    client = ClaudeAPIClient(model=model, max_tokens=max_tokens)
    response = client.ask(request)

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
