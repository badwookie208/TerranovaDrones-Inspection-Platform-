"""Backend-swappable LLM client (PR α'' of the adaptive-assistant arc).

The abstract :class:`LLMClient` defines the single ``ask`` API every
backend implements; concrete clients land below
(:class:`ClaudeAPIClient` for cloud, :class:`UnavailableClient` for
the failure modes the user-facing surface still needs to render
gracefully).

The :func:`get_client_for` factory is the load-bearing routing
function — given a sensitivity_class + tenant directory, it returns
the right client per the memo's Q1 decision (hybrid: cloud for
``public`` + ``farmer_confidential``; local for ``BCSI`` + ``CEII``
+ ``pseudonymised``). PR α'' ships the cloud client + the
"unavailable" placeholder; the local-LLM client lands in a later PR
without forcing any callers to change.

Q3 + Q8: every call returns an :class:`AskResponse` describing the
outcome. ``unavailable=True`` + ``reason`` covers SDK missing, env-
var missing, tenant not opted in, backend not yet wired, API call
failed. **No method ever raises** — the surface degrades silently
to a render-time "AI assistance unavailable" message per the memo's
posture.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)


#: Memo Q1 cloud-allowed classes. Cloud backends accept these
#: sensitivity classes when the tenant has additionally opted into
#: cloud AI use via the ``cloud_service.enabled`` event. The other
#: three classes (``BCSI`` / ``CEII`` / ``pseudonymised``) route to
#: a local backend per the hybrid decision; until that lands they
#: route to :class:`UnavailableClient` with the
#: ``backend_not_yet_wired`` reason.
_CLOUD_ALLOWED_CLASSES = frozenset({"public", "farmer_confidential"})

#: PR #67's defaults — preserved through the refactor so the
#: customer-PDF chat surface keeps its exact behaviour.
DEFAULT_MODEL = "claude-sonnet-4-6"
DEFAULT_MAX_TOKENS = 1024
HISTORY_TURNS_MAX = 8

#: Seconds before an API call is abandoned.
#:
#: 🔴 NOTHING PASSED A TIMEOUT, so every call inherited the SDK default of
#: **600 s**. The operator GUI called this straight from a Qt slot, and the
#: assistant loop makes up to ``DEFAULT_MAX_ROUNDS`` calls in sequence — so one
#: stalled connection could freeze the whole application for ten minutes, and a
#: stalled tool loop for considerably longer, with no cancel and nothing on
#: screen to say anything was wrong.
#:
#: 90 s clears a slow-but-real answer by a wide margin (observed latencies are
#: single-digit seconds; a long tool-use turn is tens) while bounding the damage
#: of a dead connection. The failure path already exists and is graceful: the SDK
#: raises, the ``except`` below catches, and the caller gets
#: ``unavailable=True, reason="api_call_failed"``.
DEFAULT_REQUEST_TIMEOUT_S = 90.0

UnavailableReason = Literal[
    "sdk_missing",
    "api_key_missing",
    "tenant_not_opted_in",
    "backend_not_yet_wired",
    "empty_question",
    "api_call_failed",
]


@dataclass
class ChatMessage:
    """One turn in the conversation. ``role`` is ``"user"`` or
    ``"assistant"``; ``content`` is the plain-text message.

    Re-exported from :mod:`tnv.ai` so PR #67's
    ``frontend.customer_pdf_chat`` refactor can swap its local
    dataclass for this one without callers noticing.
    """

    role: str
    content: str


@dataclass
class AskRequest:
    """The shape every :meth:`LLMClient.ask` accepts.

    Carries enough context for the audit emit so callers can't log
    different data than they sent to the backend.

    Attributes
    ----------
    user_question
        Plain-text natural-language question.
    system_prompt
        The system prompt the backend sends with the call. Built by
        :func:`tnv.ai.prompts.build_system_prompt` per Q7
        (JSON-context-in-system-prompt for α''–γ'').
    history
        Prior conversation turns. Capped to
        :data:`HISTORY_TURNS_MAX` at call time per PR #67's posture.
    sensitivity_class
        One of the five classes from :mod:`tnv.delivery.ship`. The
        factory uses this for routing; the audit emit logs it.
    role
        ``"operator"`` or ``"customer"``. Drives the system-prompt
        build + downstream tone defaults.
    surface
        Caller-supplied identifier (``"customer_pdf_chat"``,
        ``"operator_calibration_narrator"``, etc.). Audit-only — the
        backend doesn't see this.
    tenant_id
        Customer slug; audit-emit field. Cloud calls fail-fast if
        the tenant hasn't opted in (see :func:`get_client_for`).
    structured_context_token_count
        Caller's estimate of how many tokens the JSON context the
        prompt embeds takes. Not used at request time; populates the
        ``ai_assistance.query`` audit payload's ``prompt_token_count``
        field when the SDK doesn't return a usage block.
    """

    user_question: str
    system_prompt: str
    history: list[ChatMessage] = field(default_factory=list)
    sensitivity_class: str = "farmer_confidential"
    role: str = "operator"
    surface: str = ""
    tenant_id: str = ""
    structured_context_token_count: int = 0


@dataclass
class ToolCall:
    """One tool invocation the model emitted in a tool-use response.

    The model returns these on :meth:`LLMClient.ask_with_tools`; the
    panel layer runs each via the registered :class:`tnv.ai.tools.ToolDef`
    callable (with operator approval for side-effect tools) and feeds
    the results back to the model in a follow-up call.
    """

    id: str
    name: str
    inputs: dict


@dataclass
class AskResponse:
    """Outcome of :meth:`LLMClient.ask` or :meth:`LLMClient.ask_with_tools`.

    On success: ``text`` is the reply, ``unavailable=False``,
    ``model_version`` carries the model the backend used, and
    ``latency_ms`` is the wall-clock cost of the call.

    On failure / unavailable: ``text=""``, ``unavailable=True``,
    ``reason`` names the failure mode the surface should render
    ("AI assistance unavailable: <reason>").

    When :meth:`ask_with_tools` is called, ``tool_calls`` carries any
    tool invocations the model emitted (may be empty if the model
    answered without invoking a tool). ``stop_reason`` records why
    the model stopped (``"end_turn"`` / ``"tool_use"`` / ``"max_tokens"``)
    so the caller's agent loop can decide whether to continue.
    """

    text: str = ""
    unavailable: bool = False
    reason: UnavailableReason | None = None
    backend: str = ""
    model_version: str | None = None
    latency_ms: float | None = None
    response_token_count: int | None = None
    prompt_token_count: int | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str | None = None


class LLMClient:
    """Abstract LLM client. Concrete subclasses override
    :meth:`ask` (one-shot text response) and optionally
    :meth:`ask_with_tools` (tool-use mode added at PR δ''.2) to
    talk to a specific backend.

    The contract: both methods return an :class:`AskResponse`, never
    raise. Backend-specific errors are caught + surfaced as
    ``unavailable=True``. See :class:`UnavailableClient` for the
    "not even going to try" placeholder routed-to from
    :func:`get_client_for` when the tenant hasn't opted in or the
    backend isn't yet wired.
    """

    #: Backend label written into the audit event. Subclasses set.
    backend: str = "unknown"

    def ask(self, request: AskRequest) -> AskResponse:  # pragma: no cover
        raise NotImplementedError

    def ask_with_tools(
        self,
        request: AskRequest,
        tools: list,
        tool_results: list | None = None,
    ) -> AskResponse:  # pragma: no cover
        raise NotImplementedError


class ClaudeAPIClient(LLMClient):
    """Anthropic Claude cloud backend.

    Wraps the same `anthropic` SDK call PR #67's
    ``frontend.customer_pdf_chat`` made — :func:`messages.create`
    with the system prompt + history + user question. Returns an
    :class:`AskResponse` populated from the SDK response; on any
    failure (SDK import, env-var missing, API error, empty
    response) returns ``unavailable=True`` with the appropriate
    reason.

    The :func:`is_available` probe is intentionally NOT cached
    here — :func:`get_client_for` is the cached entry point for
    callers; instantiating this class directly is meant for tests
    and the PR #67 refactor's drop-in.
    """

    backend = "claude_api"

    def __init__(self, *, model: str = DEFAULT_MODEL, max_tokens: int = DEFAULT_MAX_TOKENS):
        self.model = model
        self.max_tokens = max_tokens

    @staticmethod
    def is_available() -> bool:
        """True iff :mod:`anthropic` is importable AND
        ``ANTHROPIC_API_KEY`` is set in the environment."""
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return False
        try:
            import anthropic  # noqa: F401
        except ImportError:
            return False
        return True

    def ask(self, request: AskRequest) -> AskResponse:
        if not request.user_question.strip():
            return AskResponse(unavailable=True, reason="empty_question", backend=self.backend)
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return AskResponse(unavailable=True, reason="api_key_missing", backend=self.backend)
        try:
            import anthropic
        except ImportError:
            return AskResponse(unavailable=True, reason="sdk_missing", backend=self.backend)

        messages = [
            {"role": msg.role, "content": msg.content}
            for msg in request.history[-HISTORY_TURNS_MAX:]
        ]
        messages.append({"role": "user", "content": request.user_question})

        started = time.monotonic()
        try:
            client = anthropic.Anthropic(timeout=DEFAULT_REQUEST_TIMEOUT_S)
            response = client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=request.system_prompt,
                messages=messages,
            )
        except Exception as exc:
            logger.warning("ClaudeAPIClient.ask: API call failed: %s", exc)
            return AskResponse(
                unavailable=True,
                reason="api_call_failed",
                backend=self.backend,
                latency_ms=(time.monotonic() - started) * 1000.0,
                model_version=self.model,
            )

        latency_ms = (time.monotonic() - started) * 1000.0

        text = "".join(
            block.text
            for block in (response.content or [])
            if getattr(block, "type", "") == "text" and getattr(block, "text", None)
        ).strip()

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
        if prompt_tokens is None:
            prompt_tokens = request.structured_context_token_count or None

        return AskResponse(
            text=text,
            unavailable=False,
            backend=self.backend,
            model_version=getattr(response, "model", self.model),
            latency_ms=latency_ms,
            response_token_count=output_tokens,
            prompt_token_count=prompt_tokens,
        )


    def ask_with_tools(
        self,
        request: AskRequest,
        tools: list,
        tool_results: list | None = None,
    ) -> AskResponse:
        """Tool-use mode (PR δ''.2): send the request with a list of
        registered :class:`tnv.ai.tools.ToolDef`-shaped tools.

        Returns an :class:`AskResponse` carrying any tool calls the
        model emitted (``tool_calls``) + the model's final text
        (``text``) + the ``stop_reason`` ("end_turn" /
        "tool_use" / "max_tokens"). The caller's agent loop
        decides whether to run the tool calls + invoke
        ``ask_with_tools`` again with *tool_results* filled in.

        Each tool in *tools* is passed verbatim to the Anthropic
        SDK as a tool definition dict (``{"name": ..., "description":
        ..., "input_schema": ...}``).

        *tool_results* — when non-None, a list of dicts of the
        shape ``{"tool_use_id": ..., "content": ..., "is_error": ...}``
        appended to the messages as a ``role="user"`` content block.
        The first call has *tool_results* = ``None`` (or an empty
        list); follow-up calls in the agent loop carry the prior
        round's results.
        """
        if not request.user_question.strip() and not tool_results:
            return AskResponse(
                unavailable=True, reason="empty_question", backend=self.backend
            )
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return AskResponse(
                unavailable=True, reason="api_key_missing", backend=self.backend
            )
        try:
            import anthropic
        except ImportError:
            return AskResponse(
                unavailable=True, reason="sdk_missing", backend=self.backend
            )

        messages: list[dict] = [
            {"role": msg.role, "content": msg.content}
            for msg in request.history[-HISTORY_TURNS_MAX:]
        ]
        if request.user_question.strip():
            messages.append({"role": "user", "content": request.user_question})
        if tool_results:
            messages.append({"role": "user", "content": tool_results})

        tool_defs = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            }
            for tool in tools
        ]

        started = time.monotonic()
        try:
            client = anthropic.Anthropic(timeout=DEFAULT_REQUEST_TIMEOUT_S)
            response = client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=request.system_prompt,
                messages=messages,
                tools=tool_defs,
            )
        except Exception as exc:
            logger.warning("ClaudeAPIClient.ask_with_tools: API call failed: %s", exc)
            return AskResponse(
                unavailable=True,
                reason="api_call_failed",
                backend=self.backend,
                latency_ms=(time.monotonic() - started) * 1000.0,
                model_version=self.model,
            )

        latency_ms = (time.monotonic() - started) * 1000.0

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in (response.content or []):
            block_type = getattr(block, "type", "")
            if block_type == "text":
                txt = getattr(block, "text", "")
                if txt:
                    text_parts.append(txt)
            elif block_type == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=getattr(block, "id", "") or "",
                        name=getattr(block, "name", "") or "",
                        inputs=dict(getattr(block, "input", {}) or {}),
                    )
                )

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
        if prompt_tokens is None:
            prompt_tokens = request.structured_context_token_count or None

        return AskResponse(
            text="".join(text_parts).strip(),
            unavailable=False,
            backend=self.backend,
            model_version=getattr(response, "model", self.model),
            latency_ms=latency_ms,
            response_token_count=output_tokens,
            prompt_token_count=prompt_tokens,
            tool_calls=tool_calls,
            stop_reason=getattr(response, "stop_reason", None),
        )


class UnavailableClient(LLMClient):
    """Always-unavailable placeholder client.

    Returned by :func:`get_client_for` when:

    * the sensitivity class routes to a backend that hasn't shipped
      yet (``BCSI`` / ``CEII`` / ``pseudonymised`` until the local
      LLM client lands), OR
    * the sensitivity class is cloud-eligible but the tenant
      hasn't opted in via the ``cloud_service.enabled`` event.

    Lets every caller's surface render an "AI assistance
    unavailable: <reason>" message without ever needing to check
    the client type — Q8's silent-degradation posture applied at
    the factory layer.
    """

    backend = "unavailable"

    def __init__(self, reason: UnavailableReason):
        self.reason = reason

    def ask(self, request: AskRequest) -> AskResponse:
        return AskResponse(
            unavailable=True, reason=self.reason, backend=self.backend
        )

    def ask_with_tools(
        self,
        request: AskRequest,
        tools: list,
        tool_results: list | None = None,
    ) -> AskResponse:
        return AskResponse(
            unavailable=True, reason=self.reason, backend=self.backend
        )


def get_client_for(
    sensitivity_class: str,
    tenant_dir: Path | None = None,
) -> LLMClient:
    """Return the right :class:`LLMClient` for *sensitivity_class*.

    Routing per the memo's Q1 (hybrid):

    * ``public`` / ``farmer_confidential`` → :class:`ClaudeAPIClient`
      when *tenant_dir* (or ``ANTHROPIC_API_KEY`` for the headless
      PR #67 surface) signals the tenant has opted into cloud AI;
      :class:`UnavailableClient` with reason
      ``tenant_not_opted_in`` otherwise.
    * ``BCSI`` / ``CEII`` / ``pseudonymised`` →
      :class:`UnavailableClient` with reason
      ``backend_not_yet_wired`` (the local LLM seam lands in a
      later PR).

    Unknown sensitivity classes route to
    :class:`UnavailableClient` with reason ``backend_not_yet_wired``
    — fail-closed posture.

    The *tenant_dir* parameter is the customer directory
    (``customers/<slug>/``); :func:`is_cloud_ai_enabled_for_tenant`
    walks that dir's audit log for the latest ``cloud_service``
    event keyed on :data:`CFG_FLAG_AI_CLOUD`. When *tenant_dir* is
    ``None`` and the class is cloud-eligible, the factory falls
    back to ``ANTHROPIC_API_KEY`` presence — preserves PR #67's
    headless dev posture (no per-tenant gate when the chat runs
    against bench fixtures).
    """
    if sensitivity_class not in _CLOUD_ALLOWED_CLASSES:
        return UnavailableClient(reason="backend_not_yet_wired")

    if tenant_dir is not None:
        if not is_cloud_ai_enabled_for_tenant(tenant_dir):
            return UnavailableClient(reason="tenant_not_opted_in")
    elif not ClaudeAPIClient.is_available():
        return UnavailableClient(reason="api_key_missing")

    return ClaudeAPIClient()


def is_cloud_ai_enabled_for_tenant(tenant_dir: Path) -> bool:
    """Read *tenant_dir*'s customer audit log + return True iff the
    most recent ``cloud_service.enabled`` / ``cloud_service.disabled``
    event keyed on :data:`tnv.ai.CFG_FLAG_AI_CLOUD` is ``.enabled``.

    Returns False when the tenant's audit log doesn't exist, has no
    events for the flag, or the most recent event was ``.disabled``.
    Best-effort throughout — a read error returns False (fail-
    closed).
    """
    try:
        from tnv.audit_log import read_customer_events
    except ImportError:  # pragma: no cover — in-repo
        return False
    from tnv.ai import CFG_FLAG_AI_CLOUD

    try:
        enabled = read_customer_events(
            tenant_dir, event_type="cloud_service.enabled"
        )
        disabled = read_customer_events(
            tenant_dir, event_type="cloud_service.disabled"
        )
    except Exception:  # pragma: no cover — best-effort
        return False

    matched_enabled = [
        e for e in enabled
        if (e.get("details") or {}).get("cfg_flag_name") == CFG_FLAG_AI_CLOUD
    ]
    matched_disabled = [
        e for e in disabled
        if (e.get("details") or {}).get("cfg_flag_name") == CFG_FLAG_AI_CLOUD
    ]

    last_enabled = _latest_timestamp(matched_enabled)
    last_disabled = _latest_timestamp(matched_disabled)

    if last_enabled is None:
        return False
    if last_disabled is None:
        return True
    return last_enabled > last_disabled


def _latest_timestamp(events: list[dict]) -> datetime | None:
    """Return the latest ``timestamp_utc`` from *events* as a
    timezone-aware datetime, or ``None`` if the list is empty or
    none parse."""
    latest: datetime | None = None
    for ev in events:
        raw = ev.get("timestamp_utc", "")
        try:
            ts = datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            continue
        if latest is None or ts > latest:
            latest = ts
    return latest


