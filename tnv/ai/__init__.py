"""Shared AI assistance infrastructure (PR α'' of the adaptive-
assistant arc).

The platform's single AI-call surface. PR α'' is the **foundation**
— no user-facing change yet. PR β''+ wires real assistants
(calibration narrator first, per Q2 = operator-first) on top of
this layer.

Public surface re-exported here:

* :func:`get_client_for` — factory that returns an :class:`LLMClient`
  for a given sensitivity_class + tenant. Honours the per-tenant
  cloud opt-in established by ``cloud_service.enabled``.
* :class:`LLMClient` (abstract), :class:`ClaudeAPIClient`,
  :class:`UnavailableClient` — the three concrete client types.
  Cloud + "AI assistance unavailable" today; a local-LLM client
  lands in PR α''' (or β'', whichever exposes a sensitive-class
  surface first).
* :class:`AskRequest` / :class:`AskResponse` — the call shape every
  client honours. Same data carries the audit-emit payload so
  callers can't accidentally log different data than they sent.
* :class:`ChatMessage` — one turn in the conversation, re-exported
  from :mod:`tnv.ai.client` for PR #67's drop-in refactor.
* :func:`build_system_prompt` — role + sensitivity + surface
  branching for the system prompt; per Q7 the structured JSON
  context goes in here.
* :func:`redact_for_egress` — allow-list redaction per Q5.
* :func:`emit_query_event` / :func:`emit_response_event` — audit
  events #32 + #33.

Q1 routing (per the memo):

* ``public`` / ``farmer_confidential`` → :class:`ClaudeAPIClient`
  when the tenant has opted in via ``cloud_service.enabled``;
  :class:`UnavailableClient` with reason ``tenant_not_opted_in``
  otherwise.
* ``BCSI`` / ``CEII`` / ``pseudonymised`` → :class:`UnavailableClient`
  with reason ``backend_not_yet_wired`` (the local LLM seam lands
  in a later PR).

Q8 failure-mode posture: every call returns an :class:`AskResponse`,
never raises. Backend down / SDK missing / API timeout all surface
as ``unavailable=True`` with a ``reason`` the caller can render.
"""
from .audit import (
    AI_ASSISTANCE_QUERY,
    AI_ASSISTANCE_RESPONSE,
    emit_query_event,
    emit_response_event,
)
from .client import (
    AskRequest,
    AskResponse,
    ChatMessage,
    ClaudeAPIClient,
    LLMClient,
    ToolCall,
    UnavailableClient,
    UnavailableReason,
    get_client_for,
    is_cloud_ai_enabled_for_tenant,
)
from .prompts import build_system_prompt
from .redact import RedactionPolicy, redact_for_egress

#: The five-class sensitivity vocabulary from
#: :mod:`tnv.delivery.ship` — repeated here so the AI layer can
#: import its single source of truth without a dependency on the
#: delivery module's heavier surface (S3 + email).
SENSITIVITY_CLASSES = (
    "public",
    "farmer_confidential",
    "BCSI",
    "CEII",
    "pseudonymised",
)

#: The cfg_flag_name used in ``cloud_service.enabled`` / ``.disabled``
#: events for AI assistance cloud-API consent. Matches the existing
#: ``use_wandb`` / ``use_mlflow`` naming convention for per-tenant
#: cloud sub-service opt-ins.
CFG_FLAG_AI_CLOUD = "use_anthropic_api"

__all__ = [
    "AI_ASSISTANCE_QUERY",
    "AI_ASSISTANCE_RESPONSE",
    "AskRequest",
    "AskResponse",
    "CFG_FLAG_AI_CLOUD",
    "ChatMessage",
    "ClaudeAPIClient",
    "LLMClient",
    "RedactionPolicy",
    "SENSITIVITY_CLASSES",
    "ToolCall",
    "UnavailableClient",
    "UnavailableReason",
    "build_system_prompt",
    "emit_query_event",
    "emit_response_event",
    "get_client_for",
    "is_cloud_ai_enabled_for_tenant",
    "redact_for_egress",
]
