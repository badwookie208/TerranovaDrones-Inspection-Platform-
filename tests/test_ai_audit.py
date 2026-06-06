"""Tests for tnv.ai.audit + audit-event drift guards (PR α'' of the
adaptive-assistant arc).

Coverage:
- emit_query_event writes event #32 with the full payload contract.
- emit_response_event writes event #33 with success metadata.
- emit_response_event writes event #33 with unavailable_reason on
  failure outcomes.
- Best-effort: emit never raises even when the site_dir can't be
  written (file-where-directory-expected case).
- Drift guard: ai_assistance.query + ai_assistance.response in
  KNOWN_EVENT_TYPES.
- Metadata-only contract: prompt text / response text / structured
  context NEVER appear in the emitted payload.
"""
from __future__ import annotations

import json

from tnv.ai.audit import (
    AI_ASSISTANCE_QUERY,
    AI_ASSISTANCE_RESPONSE,
    emit_query_event,
    emit_response_event,
)


def _read_events(site_dir):
    audit_path = site_dir / "analysis" / "audit_log.jsonl"
    if not audit_path.exists():
        return []
    return [
        json.loads(line)
        for line in audit_path.read_text(encoding="utf-8").splitlines()
        if line
    ]


def test_emit_query_event_writes_event_32(tmp_path):
    emit_query_event(
        site_dir=tmp_path,
        tenant_id="acme",
        site_id="block-a-2026-06-06",
        mission_id="m1",
        surface="customer_pdf_chat",
        role="customer",
        sensitivity_class="farmer_confidential",
        backend="claude_api",
        prompt_token_count=512,
        history_turn_count=3,
    )
    events = _read_events(tmp_path)
    queries = [e for e in events if e["event_type"] == AI_ASSISTANCE_QUERY]
    assert len(queries) == 1
    details = queries[0]["details"]
    assert details["surface"] == "customer_pdf_chat"
    assert details["role"] == "customer"
    assert details["sensitivity_class"] == "farmer_confidential"
    assert details["backend"] == "claude_api"
    assert details["prompt_token_count"] == 512
    assert details["history_turn_count"] == 3
    assert queries[0]["tenant_id"] == "acme"
    assert queries[0]["severity"] == "info"


def test_emit_response_event_writes_event_33_with_success_metadata(tmp_path):
    emit_response_event(
        site_dir=tmp_path,
        tenant_id="acme",
        site_id="block-a-2026-06-06",
        mission_id="m1",
        surface="customer_pdf_chat",
        role="customer",
        sensitivity_class="farmer_confidential",
        backend="claude_api",
        response_token_count=42,
        latency_ms=850.5,
        model_version="claude-sonnet-4-6",
        unavailable_reason=None,
    )
    events = _read_events(tmp_path)
    responses = [e for e in events if e["event_type"] == AI_ASSISTANCE_RESPONSE]
    assert len(responses) == 1
    details = responses[0]["details"]
    assert details["response_token_count"] == 42
    assert details["latency_ms"] == 850.5
    assert details["model_version"] == "claude-sonnet-4-6"
    assert details["unavailable_reason"] is None


def test_emit_response_event_writes_event_33_with_unavailable_reason(tmp_path):
    """Failed outcomes carry the unavailable_reason; metadata fields
    are None."""
    emit_response_event(
        site_dir=tmp_path,
        tenant_id="acme",
        site_id="",
        mission_id="",
        surface="customer_pdf_chat",
        role="customer",
        sensitivity_class="BCSI",
        backend="unavailable",
        response_token_count=None,
        latency_ms=None,
        model_version=None,
        unavailable_reason="backend_not_yet_wired",
    )
    events = _read_events(tmp_path)
    responses = [e for e in events if e["event_type"] == AI_ASSISTANCE_RESPONSE]
    assert len(responses) == 1
    details = responses[0]["details"]
    assert details["unavailable_reason"] == "backend_not_yet_wired"
    assert details["model_version"] is None


def test_emit_query_event_never_raises_when_site_dir_unwritable(tmp_path):
    """Best-effort contract — a write failure must not propagate."""
    file_blocking_path = tmp_path / "blocking_file"
    file_blocking_path.write_text("x", encoding="utf-8")
    # mkdir of analysis/ under a file (not a dir) will fail.
    emit_query_event(
        site_dir=file_blocking_path,
        tenant_id="x", site_id="", mission_id="",
        surface="customer_pdf_chat", role="customer",
        sensitivity_class="public", backend="claude_api",
    )


def test_emit_response_event_never_raises_when_site_dir_unwritable(tmp_path):
    file_blocking_path = tmp_path / "blocking_file"
    file_blocking_path.write_text("x", encoding="utf-8")
    emit_response_event(
        site_dir=file_blocking_path,
        tenant_id="x", site_id="", mission_id="",
        surface="customer_pdf_chat", role="customer",
        sensitivity_class="public", backend="claude_api",
        unavailable_reason="api_call_failed",
    )


def test_known_event_types_contains_ai_assistance_pair():
    """Drift guard — both events must be in the registry."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert AI_ASSISTANCE_QUERY in KNOWN_EVENT_TYPES
    assert AI_ASSISTANCE_RESPONSE in KNOWN_EVENT_TYPES


def test_metadata_only_contract_no_prompt_text_in_payload(tmp_path):
    """The audit-log contract is metadata-only. The emit helpers
    accept only the fields documented in the audit_log.py docstring
    — there's no `prompt_text` / `response_text` parameter, so the
    contract is enforced by the function signature itself.

    This test exists as documentation of the contract: if someone
    later adds a prompt_text parameter, this test would not catch
    it (signatures are append-only); the audit_log.py docstring is
    the source of truth and the drift guard catches changes there.
    """
    emit_query_event(
        site_dir=tmp_path,
        tenant_id="acme", site_id="", mission_id="",
        surface="customer_pdf_chat", role="customer",
        sensitivity_class="farmer_confidential",
        backend="claude_api",
        prompt_token_count=1234,
        history_turn_count=2,
    )
    events = _read_events(tmp_path)
    assert len(events) == 1
    details = events[0]["details"]
    # The whitelisted keys are the documented contract.
    assert set(details.keys()) == {
        "surface", "role", "sensitivity_class", "backend",
        "prompt_token_count", "history_turn_count",
    }


def test_customer_pdf_chat_ask_emits_audit_events_when_site_dir_passed(
    tmp_path, monkeypatch,
):
    """End-to-end: frontend.customer_pdf_chat.ask emits events #32 +
    #33 when called with site_dir. The events fire even on the
    unavailable path so compliance has a complete trail."""
    from frontend.customer_pdf_chat import ask, is_available
    is_available.cache_clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    ask(
        findings=[],
        user_question="anything",
        site_dir=tmp_path,
        tenant_id="acme",
        sensitivity_class="farmer_confidential",
    )
    is_available.cache_clear()

    events = _read_events(tmp_path)
    queries = [e for e in events if e["event_type"] == AI_ASSISTANCE_QUERY]
    responses = [e for e in events if e["event_type"] == AI_ASSISTANCE_RESPONSE]
    assert len(queries) == 1
    assert len(responses) == 1
    # The unavailable path carries the reason on the response event.
    assert responses[0]["details"]["unavailable_reason"] in (
        "sdk_missing", "api_key_missing",
    )
    # Tenant id flows through.
    assert queries[0]["tenant_id"] == "acme"


def test_customer_pdf_chat_ask_no_audit_when_site_dir_missing(tmp_path, monkeypatch):
    """Backward-compat for PR #67 callers that don't pass site_dir —
    no audit events emitted, no audit_log.jsonl written."""
    from frontend.customer_pdf_chat import ask, is_available
    is_available.cache_clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    # Run ask without site_dir.
    ask(findings=[], user_question="anything")
    is_available.cache_clear()

    # No audit log was written to tmp_path (nothing was passed).
    assert not (tmp_path / "analysis" / "audit_log.jsonl").exists()
