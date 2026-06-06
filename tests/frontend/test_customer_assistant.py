"""Tests for frontend.customer_assistant — PR γ'' of the
adaptive-assistant arc.

Mirrors the frontend.customer_pdf_chat tests' shape: mock the
anthropic SDK boundary; tests verify the call shape +
response parsing + audit-event emit + redaction. No real API calls.

Coverage:
- is_available env-var + SDK probe (same lru-cached pattern PR #67
  established).
- ask_about_findings short-circuits on empty question + on
  unavailable backend.
- BCSI / CEII sensitivity classes route to UnavailableClient
  (backend_not_yet_wired) regardless of API key.
- ask_about_finding wraps ask_about_findings with a single-finding
  list + the canonical "explain this finding" question.
- Redaction is applied to findings BEFORE they reach the LLM —
  the mock's last_kwargs['system'] doesn't contain filtered fields.
- Tenant gate via tenant_dir: cloud_service.enabled opt-in required;
  no opt-in routes to UnavailableClient(tenant_not_opted_in).
- Audit events #32 + #33 emit when site_dir is passed; backward-
  compat shape when it isn't.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from frontend import customer_assistant


@pytest.fixture(autouse=True)
def _clear_lru_cache(monkeypatch):
    customer_assistant.is_available.cache_clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield
    customer_assistant.is_available.cache_clear()


def _stub_anthropic(monkeypatch, *, reply_text: str = "stub reply"):
    """Install a stub anthropic.Anthropic for the ClaudeAPIClient.ask
    call shape without the real SDK installed.

    Uses monkeypatch.setitem on sys.modules (not bare assignment) when
    anthropic isn't already imported, so the SimpleNamespace stub is
    reverted at test teardown. Without that, the stub leaks into
    later tests in the same pytest session (e.g.
    tests/frontend/test_customer_pdf_chat.py would inherit a
    SimpleNamespace lacking an Anthropic attribute and its
    monkeypatch.setattr calls would fail with raising=True).
    Caught on CI by PR #95's tnv shard; same bug existed latently
    in test_ai_client.py since PR α''.
    """
    captured: dict = {}

    class _StubMessages:
        @staticmethod
        def create(**kwargs):
            captured["last_kwargs"] = kwargs
            return SimpleNamespace(
                content=[SimpleNamespace(type="text", text=reply_text)],
                model="claude-sonnet-4-6",
                usage=SimpleNamespace(input_tokens=150, output_tokens=42),
            )

    class _StubClient:
        messages = _StubMessages()

    if "anthropic" not in sys.modules:
        stub_mod = SimpleNamespace(
            Anthropic=lambda *a, **kw: _StubClient(),
        )
        monkeypatch.setitem(sys.modules, "anthropic", stub_mod)
    else:
        stub_mod = sys.modules["anthropic"]
        monkeypatch.setattr(
            stub_mod, "Anthropic", lambda *a, **kw: _StubClient(),
            raising=False,
        )
    return captured


def _solar_anomaly(**overrides) -> dict:
    base = {
        "id": "A-001",
        "lat": 32.1054,
        "lon": -102.5891,
        "delta_t_c": -11.2,
        "class_slug": "string_outage",
        "class_name": "String / combiner outage",
        "severity": "High",
        "confidence": 0.9,
        "recommended_action": "Inspect inverter INV-03 string STR-12.",
        "production_derate": 0.5,
        "address": "INV-03 / STR-12",
        "rgb_thumbnail": "data:image/png;base64,SECRET_BLOB",
        "kw_affected": 12.3,
        "annual_loss_usd": 524.71,
        "priority": "P1",
    }
    base.update(overrides)
    return base


def _read_audit_events(site_dir: Path) -> list[dict]:
    path = site_dir / "analysis" / "audit_log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


# --------------------------------------------------------------------------- #
# is_available                                                                 #
# --------------------------------------------------------------------------- #


def test_is_available_false_when_no_api_key():
    assert customer_assistant.is_available() is False


def test_is_available_true_when_key_set_and_sdk(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    assert customer_assistant.is_available() is True


# --------------------------------------------------------------------------- #
# ask_about_findings — short-circuits + unavailable path                       #
# --------------------------------------------------------------------------- #


def test_ask_about_findings_empty_question_returns_empty():
    assert customer_assistant.ask_about_findings([_solar_anomaly()], "   ") == ""


def test_ask_about_findings_unavailable_returns_empty(monkeypatch):
    """No ANTHROPIC_API_KEY → UnavailableClient(api_key_missing);
    returns empty string per Q8."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    out = customer_assistant.ask_about_findings(
        [_solar_anomaly()], "what's the loss?"
    )
    assert out == ""


def test_ask_about_findings_bcsi_routes_to_unavailable(monkeypatch):
    """BCSI never reaches the cloud regardless of API key."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    out = customer_assistant.ask_about_findings(
        [_solar_anomaly()], "what is this?",
        sensitivity_class="BCSI",
    )
    assert out == ""


def test_ask_about_findings_ceii_routes_to_unavailable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    out = customer_assistant.ask_about_findings(
        [_solar_anomaly()], "what is this?",
        sensitivity_class="CEII",
    )
    assert out == ""


# --------------------------------------------------------------------------- #
# Success path + redaction-before-egress invariant                             #
# --------------------------------------------------------------------------- #


def test_ask_about_findings_success_returns_reply(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch, reply_text="Annual loss is $525 for this finding.")
    out = customer_assistant.ask_about_findings(
        [_solar_anomaly()], "what is the annual loss?",
    )
    assert out == "Annual loss is $525 for this finding."


def test_redaction_applied_before_egress_filters_thumbnails(monkeypatch):
    """The customer_assistant policy excludes rgb_thumbnail /
    thermal_thumbnail from the egress shape — they're large base64
    blobs that shouldn't go to the LLM. The system prompt must NOT
    contain the SECRET_BLOB sentinel."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    customer_assistant.ask_about_findings(
        [_solar_anomaly()], "explain", sensitivity_class="farmer_confidential",
    )
    system_prompt = captured["last_kwargs"]["system"]
    assert "SECRET_BLOB" not in system_prompt
    # But the operational fields ARE present.
    assert "annual_loss_usd" in system_prompt or "524.71" in system_prompt
    assert "INV-03" in system_prompt  # address survives at farmer_confidential


def test_system_prompt_carries_customer_assistant_rules(monkeypatch):
    """The build_system_prompt(surface="customer_assistant") rules
    block carries forward — same as PR α'' pre-staged."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    customer_assistant.ask_about_findings(
        [_solar_anomaly()], "explain",
    )
    system_prompt = captured["last_kwargs"]["system"]
    assert "customer's questions" in system_prompt.lower()
    assert "refuse to discuss other customers" in system_prompt.lower()


def test_history_flows_through_to_anthropic_call(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    history = [
        customer_assistant.ChatMessage(role="user", content="prior question"),
        customer_assistant.ChatMessage(role="assistant", content="prior answer"),
    ]
    customer_assistant.ask_about_findings(
        [_solar_anomaly()], "follow-up", history=history,
    )
    msgs = captured["last_kwargs"]["messages"]
    # 2 history turns + 1 new user message.
    assert len(msgs) == 3
    assert msgs[0] == {"role": "user", "content": "prior question"}
    assert msgs[-1] == {"role": "user", "content": "follow-up"}


# --------------------------------------------------------------------------- #
# ask_about_finding — per-row inline button                                    #
# --------------------------------------------------------------------------- #


def test_ask_about_finding_uses_canonical_question_when_blank(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    customer_assistant.ask_about_finding(_solar_anomaly(), "")
    user_msg = captured["last_kwargs"]["messages"][-1]
    assert "Explain this finding" in user_msg["content"]


def test_ask_about_finding_uses_caller_question_when_provided(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    customer_assistant.ask_about_finding(
        _solar_anomaly(), "What's the urgency?",
    )
    user_msg = captured["last_kwargs"]["messages"][-1]
    assert user_msg["content"] == "What's the urgency?"


def test_ask_about_finding_passes_single_finding_list(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    customer_assistant.ask_about_finding(_solar_anomaly(), "")
    system_prompt = captured["last_kwargs"]["system"]
    # The label carries the count (Findings (1):).
    assert "Findings (1):" in system_prompt


# --------------------------------------------------------------------------- #
# Audit emit                                                                   #
# --------------------------------------------------------------------------- #


def test_ask_emits_audit_events_when_site_dir_passed(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    site_dir = tmp_path / "sites" / "acme-x-2026-06-06"
    site_dir.mkdir(parents=True)
    customer_assistant.ask_about_findings(
        [_solar_anomaly()], "explain",
        site_dir=site_dir, tenant_id="acme",
    )
    events = _read_audit_events(site_dir)
    queries = [e for e in events if e["event_type"] == "ai_assistance.query"]
    responses = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(queries) == 1
    assert len(responses) == 1
    assert queries[0]["details"]["surface"] == "customer_assistant"
    assert queries[0]["details"]["role"] == "customer"
    assert queries[0]["tenant_id"] == "acme"
    assert responses[0]["details"]["unavailable_reason"] is None


def test_ask_does_not_emit_when_site_dir_omitted(monkeypatch, tmp_path):
    """Backward-compat shape — Streamlit callers without a site_dir
    context don't write audit events. Matches PR α'' customer_pdf_chat
    posture."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    customer_assistant.ask_about_findings([_solar_anomaly()], "explain")
    # No audit_log.jsonl was created anywhere on disk; this assertion
    # checks nothing landed in tmp_path either.
    assert not (tmp_path / "analysis" / "audit_log.jsonl").exists()


def test_audit_event_carries_unavailable_reason_on_bcsi(monkeypatch, tmp_path):
    """Compliance trail: the BCSI route renders unavailable to the
    customer, but the audit event still records that the customer
    attempted an AI call against BCSI content."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    site_dir = tmp_path / "sites" / "acme-bcsi-2026-06-06"
    site_dir.mkdir(parents=True)
    customer_assistant.ask_about_findings(
        [_solar_anomaly()], "explain",
        site_dir=site_dir, tenant_id="acme",
        sensitivity_class="BCSI",
    )
    events = _read_audit_events(site_dir)
    responses = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(responses) == 1
    assert responses[0]["details"]["unavailable_reason"] == "backend_not_yet_wired"
    assert responses[0]["details"]["sensitivity_class"] == "BCSI"


# --------------------------------------------------------------------------- #
# Tenant gate                                                                  #
# --------------------------------------------------------------------------- #


def test_tenant_dir_without_optin_routes_to_unavailable(monkeypatch, tmp_path):
    """tenant_dir present + no cloud_service.enabled event keyed on
    use_anthropic_api → UnavailableClient(tenant_not_opted_in)."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    site_dir = tmp_path / "sites" / "acme-x"
    site_dir.mkdir(parents=True)
    tenant_dir = tmp_path / "customers" / "acme"
    tenant_dir.mkdir(parents=True)
    customer_assistant.ask_about_findings(
        [_solar_anomaly()], "explain",
        site_dir=site_dir, tenant_id="acme", tenant_dir=tenant_dir,
    )
    events = _read_audit_events(site_dir)
    responses = [e for e in events if e["event_type"] == "ai_assistance.response"]
    assert len(responses) == 1
    assert responses[0]["details"]["unavailable_reason"] == "tenant_not_opted_in"
