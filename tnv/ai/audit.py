"""Audit-event emit helpers for the AI assistance layer (PR α'' of
the adaptive-assistant arc).

Two events:

* :data:`AI_ASSISTANCE_QUERY` (severity info, every call) —
  records that an AI call was attempted. Carries the call's
  routing metadata (surface, role, sensitivity_class, backend) +
  the prompt token count so cost can be tallied per-tenant per-
  month against the future ``ai_assistance.usage_billed`` event
  (memo's Q6).
* :data:`AI_ASSISTANCE_RESPONSE` (severity info, every successful
  call) — records the response payload's metadata (token count,
  latency, model_version). Fires only when the backend returned a
  non-unavailable response; the :data:`AI_ASSISTANCE_QUERY` event
  is always emitted regardless of outcome.

Per the audit-log contract: no PII / full content / detection
records ever land in details. The prompt + response themselves are
never logged — only their metadata. Best-effort emit throughout —
a write failure logs at ``error`` but never propagates, matching
the posture every other audit emit in the platform follows.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

#: Event type strings; kept as constants so callers (and tests)
#: have a single source of truth.
AI_ASSISTANCE_QUERY = "ai_assistance.query"
AI_ASSISTANCE_RESPONSE = "ai_assistance.response"


def emit_query_event(
    site_dir: Path,
    *,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    domain: Literal[
        "methane", "solar", "substation", "agriculture", "frontend", "platform"
    ] = "platform",
    actor: str = "tnv.ai.client",
    surface: str,
    role: str,
    sensitivity_class: str,
    backend: str,
    prompt_token_count: int | None = None,
    history_turn_count: int = 0,
) -> None:
    """Emit one ``ai_assistance.query`` event per call attempted.

    Fires regardless of outcome — a failed call (unavailable
    backend, API timeout) still needs a query event so the
    audit-log has a complete trail of attempted assistance use
    for compliance + per-tenant cost accounting.

    Best-effort: catches all exceptions so an audit-log write
    failure can never break the AI surface's render path.
    """
    try:
        from tnv.audit_log import emit as _audit_emit
    except ImportError:  # pragma: no cover — in-repo
        return
    try:
        _audit_emit(
            site_dir=site_dir,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            domain=domain,
            actor=actor,
            event_type=AI_ASSISTANCE_QUERY,
            severity="info",
            details={
                "surface": surface,
                "role": role,
                "sensitivity_class": sensitivity_class,
                "backend": backend,
                "prompt_token_count": prompt_token_count,
                "history_turn_count": history_turn_count,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception("emit_query_event: audit emit failed for %s", site_dir)


def emit_response_event(
    site_dir: Path,
    *,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    domain: Literal[
        "methane", "solar", "substation", "agriculture", "frontend", "platform"
    ] = "platform",
    actor: str = "tnv.ai.client",
    surface: str,
    role: str,
    sensitivity_class: str,
    backend: str,
    response_token_count: int | None = None,
    latency_ms: float | None = None,
    model_version: str | None = None,
    unavailable_reason: str | None = None,
) -> None:
    """Emit one ``ai_assistance.response`` event per call outcome.

    Fires for both successful and unavailable outcomes — the
    payload's ``unavailable_reason`` distinguishes them.
    Successful calls carry the model_version + latency_ms +
    response_token_count; unavailable calls carry just the reason.

    Best-effort: catches all exceptions.
    """
    try:
        from tnv.audit_log import emit as _audit_emit
    except ImportError:  # pragma: no cover — in-repo
        return
    try:
        _audit_emit(
            site_dir=site_dir,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            domain=domain,
            actor=actor,
            event_type=AI_ASSISTANCE_RESPONSE,
            severity="info",
            details={
                "surface": surface,
                "role": role,
                "sensitivity_class": sensitivity_class,
                "backend": backend,
                "response_token_count": response_token_count,
                "latency_ms": latency_ms,
                "model_version": model_version,
                "unavailable_reason": unavailable_reason,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception("emit_response_event: audit emit failed for %s", site_dir)
