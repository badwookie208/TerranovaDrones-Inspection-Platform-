from __future__ import annotations

"""NL query chat over structured customer-PDF findings (PR F of the
customer_pdf arc).

The operator types a question; the question + the full findings
JSON go to Claude as a single message exchange; the assistant's
reply comes back as plain text the Streamlit chat panel renders.

Design rules:

* **Source-aware.** The system prompt teaches Claude that
  ``source`` is the provenance field — when the operator asks
  "how many panels did THEY flag vs OURS", the model filters on
  source. The brief calls this out as non-negotiable.
* **Never invent findings.** The system prompt explicitly tells
  the model to refuse to fabricate; the chat operates over the
  structured findings, not the raw PDF text.
* **Graceful degradation.** Missing ``anthropic`` SDK, missing
  ``ANTHROPIC_API_KEY``, or any API failure → :func:`ask` returns
  ``""`` and the UI surfaces a "no response" message. The chat
  panel itself gates rendering on :func:`is_available` so a fresh
  install without a key shows an install-and-set hint instead of
  a broken widget.
* **Pure-Python.** No Streamlit imports here — Streamlit wiring
  lives in :mod:`frontend.customer_pdf_review`. Keeps this module
  unit-testable against a mocked Anthropic client.
"""

import json
import logging
import os
from dataclasses import dataclass
from functools import lru_cache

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


@dataclass
class ChatMessage:
    """One turn in the conversation. ``role`` is ``"user"`` or
    ``"assistant"``; ``content`` is the plain-text message."""

    role: str
    content: str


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
    """Render the system prompt with the findings serialised as JSON."""
    payload = [f.to_dict() for f in findings]
    return _SYSTEM_PROMPT_TEMPLATE.format(
        n=len(findings),
        findings_json=json.dumps(payload, indent=2, sort_keys=True),
    )


def _serialize_history(history: list[ChatMessage] | None) -> list[dict]:
    """Trim to the last :data:`HISTORY_TURNS_MAX` entries and project
    to the Anthropic-API message shape."""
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
) -> str:
    """Send the operator's question + the findings JSON to Claude.

    Returns the assistant's plain-text reply, or ``""`` on any
    failure (SDK missing, API key missing, API call failed, response
    empty). Failures are logged at ``warning`` so the operator can
    inspect the run output.
    """
    if not is_available() or not user_question.strip():
        return ""
    try:
        import anthropic
    except ImportError:  # pragma: no cover — gated by is_available
        return ""

    messages = _serialize_history(history)
    messages.append({"role": "user", "content": user_question})

    try:
        client = anthropic.Anthropic()
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=build_system_prompt(findings),
            messages=messages,
        )
    except Exception as exc:
        logger.warning("customer_pdf_chat.ask: Anthropic call failed: %s", exc)
        return ""

    return "".join(
        block.text
        for block in (response.content or [])
        if getattr(block, "type", "") == "text" and getattr(block, "text", None)
    ).strip()
