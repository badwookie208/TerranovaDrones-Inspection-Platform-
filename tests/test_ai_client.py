"""Tests for tnv.ai.client — PR α'' of the adaptive-assistant arc.

Coverage:
- get_client_for routing per Q1 (hybrid): public/farmer_confidential
  → ClaudeAPIClient when tenant opted in OR API key set in headless
  mode; UnavailableClient(tenant_not_opted_in) otherwise.
- BCSI/CEII/pseudonymised → UnavailableClient(backend_not_yet_wired)
  regardless of tenant opt-in (Q1 routes them to local backend
  which hasn't shipped).
- Unknown sensitivity class → UnavailableClient(backend_not_yet_wired)
  (fail-closed).
- ClaudeAPIClient.is_available env-var + SDK probe.
- ClaudeAPIClient.ask response parsing + failure paths (empty
  question, missing key, missing SDK, API exception).
- is_cloud_ai_enabled_for_tenant uses the cloud_service.enabled
  event keyed on use_anthropic_api; most-recent event wins;
  disabled-after-enabled returns False.
- UnavailableClient.ask returns AskResponse with the constructor
  reason.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from tnv.ai import (
    CFG_FLAG_AI_CLOUD,
    AskRequest,
    AskResponse,
    ChatMessage,
    ClaudeAPIClient,
    UnavailableClient,
    get_client_for,
    is_cloud_ai_enabled_for_tenant,
)


# --------------------------------------------------------------------------- #
# get_client_for routing                                                       #
# --------------------------------------------------------------------------- #


@pytest.fixture(autouse=True)
def _clear_is_available_cache(monkeypatch):
    """ClaudeAPIClient.is_available isn't lru-cached itself (only
    the customer_pdf_chat module's wrapper is), but tests still want
    a clean ANTHROPIC_API_KEY state. Make every test explicit."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield


def _stub_anthropic(monkeypatch, *, reply_text: str = "stub reply",
                    response_attrs: dict | None = None,
                    raise_on_create: Exception | None = None):
    """Install a stub anthropic SDK so is_available() + ClaudeAPIClient.ask
    see a real-looking module without the real SDK being installed.

    Uses monkeypatch.setitem on sys.modules (not bare assignment) when
    anthropic isn't already imported, so the SimpleNamespace stub is
    reverted at test teardown. Without that, the stub leaks into
    later test files in the same pytest session (e.g.
    tests/frontend/test_customer_pdf_chat.py would inherit a
    SimpleNamespace lacking an Anthropic attribute and its
    monkeypatch.setattr calls would fail with raising=True).
    """
    captured: dict = {}

    class _StubMessages:
        @staticmethod
        def create(**kwargs):
            captured["last_kwargs"] = kwargs
            if raise_on_create is not None:
                raise raise_on_create
            attrs = response_attrs or {
                "content": [SimpleNamespace(type="text", text=reply_text)],
                "model": "claude-sonnet-4-6",
                "usage": SimpleNamespace(input_tokens=120, output_tokens=42),
            }
            return SimpleNamespace(**attrs)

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


def test_routing_public_with_api_key_returns_claude_client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    client = get_client_for("public")
    assert isinstance(client, ClaudeAPIClient)


def test_routing_farmer_confidential_with_api_key_returns_claude_client(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    client = get_client_for("farmer_confidential")
    assert isinstance(client, ClaudeAPIClient)


def test_routing_public_without_api_key_returns_unavailable(monkeypatch):
    """Headless dev posture: no tenant_dir + no API key → unavailable
    with api_key_missing reason (matches PR #67's gate)."""
    client = get_client_for("public")
    assert isinstance(client, UnavailableClient)
    assert client.reason == "api_key_missing"


def test_routing_bcsi_routes_to_unavailable_regardless_of_api_key(monkeypatch):
    """BCSI MUST NOT reach the cloud backend — the local LLM seam
    that handles classified content hasn't shipped yet."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    client = get_client_for("BCSI")
    assert isinstance(client, UnavailableClient)
    assert client.reason == "backend_not_yet_wired"


def test_routing_ceii_routes_to_unavailable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    client = get_client_for("CEII")
    assert isinstance(client, UnavailableClient)
    assert client.reason == "backend_not_yet_wired"


def test_routing_pseudonymised_routes_to_unavailable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    client = get_client_for("pseudonymised")
    assert isinstance(client, UnavailableClient)
    assert client.reason == "backend_not_yet_wired"


def test_routing_unknown_class_fails_closed(monkeypatch):
    """Defense-in-depth: unrecognised sensitivity class is treated
    as classified content — never routes to cloud."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    client = get_client_for("not_a_real_class")
    assert isinstance(client, UnavailableClient)
    assert client.reason == "backend_not_yet_wired"


# --------------------------------------------------------------------------- #
# Per-tenant cloud opt-in gate                                                 #
# --------------------------------------------------------------------------- #


def _seed_cloud_event(
    tenant_dir: Path, *, event_type: str, cfg_flag_name: str,
    timestamp: datetime,
) -> None:
    """Write a cloud_service.enabled/disabled audit event to the
    tenant's customer audit log."""
    tenant_dir.mkdir(parents=True, exist_ok=True)
    audit_log = tenant_dir / "audit_log.jsonl"
    event = {
        "schema_version": 1,
        "timestamp_utc": timestamp.isoformat(),
        "event_type": event_type,
        "severity": "notice",
        "tenant_id": "test_tenant",
        "site_id": "",
        "mission_id": "",
        "domain": "platform",
        "actor": "test",
        "details": {
            "cfg_flag_name": cfg_flag_name,
            "vendor": "anthropic",
        },
    }
    with open(audit_log, "a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def test_is_cloud_ai_enabled_false_when_no_audit_log(tmp_path):
    """No audit log at all → fail closed."""
    assert is_cloud_ai_enabled_for_tenant(tmp_path / "missing_tenant") is False


def test_is_cloud_ai_enabled_false_when_no_events_for_flag(tmp_path):
    """Audit log exists but has no events for use_anthropic_api."""
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.enabled",
        cfg_flag_name="use_wandb",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert is_cloud_ai_enabled_for_tenant(tmp_path) is False


def test_is_cloud_ai_enabled_true_after_enabled_event(tmp_path):
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.enabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert is_cloud_ai_enabled_for_tenant(tmp_path) is True


def test_is_cloud_ai_enabled_false_when_disabled_after_enabled(tmp_path):
    """Most-recent event wins. Enabled at T1, disabled at T2 (T2 > T1)
    → currently disabled."""
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.enabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.disabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD,
        timestamp=datetime(2026, 6, 1, tzinfo=timezone.utc),
    )
    assert is_cloud_ai_enabled_for_tenant(tmp_path) is False


def test_is_cloud_ai_enabled_true_when_re_enabled(tmp_path):
    """Enabled → disabled → enabled. Currently enabled."""
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.enabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD, timestamp=base,
    )
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.disabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD, timestamp=base + timedelta(days=30),
    )
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.enabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD, timestamp=base + timedelta(days=60),
    )
    assert is_cloud_ai_enabled_for_tenant(tmp_path) is True


def test_routing_with_tenant_dir_opted_in(monkeypatch, tmp_path):
    """tenant_dir takes precedence over ANTHROPIC_API_KEY: opt-in
    via cloud_service.enabled → ClaudeAPIClient even without env var."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")  # would otherwise route
    _seed_cloud_event(
        tmp_path, event_type="cloud_service.enabled",
        cfg_flag_name=CFG_FLAG_AI_CLOUD,
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    client = get_client_for("farmer_confidential", tenant_dir=tmp_path)
    assert isinstance(client, ClaudeAPIClient)


def test_routing_with_tenant_dir_not_opted_in(tmp_path):
    """tenant_dir without cloud_service.enabled → unavailable with
    tenant_not_opted_in reason. Even ANTHROPIC_API_KEY presence
    cannot override the tenant gate."""
    client = get_client_for("public", tenant_dir=tmp_path)
    assert isinstance(client, UnavailableClient)
    assert client.reason == "tenant_not_opted_in"


# --------------------------------------------------------------------------- #
# ClaudeAPIClient                                                              #
# --------------------------------------------------------------------------- #


def test_claude_api_client_is_available_false_when_no_api_key():
    assert ClaudeAPIClient.is_available() is False


def test_claude_api_client_is_available_true_when_key_and_sdk(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch)
    assert ClaudeAPIClient.is_available() is True


def test_claude_api_client_ask_empty_question_returns_unavailable():
    response = ClaudeAPIClient().ask(
        AskRequest(user_question="   ", system_prompt="anything")
    )
    assert response.unavailable is True
    assert response.reason == "empty_question"


def test_claude_api_client_ask_missing_key_returns_unavailable():
    response = ClaudeAPIClient().ask(
        AskRequest(user_question="hi", system_prompt="x")
    )
    assert response.unavailable is True
    assert response.reason == "api_key_missing"


def test_claude_api_client_ask_success_parses_text(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch, reply_text="There are 2 findings.")
    response = ClaudeAPIClient().ask(
        AskRequest(user_question="how many findings?", system_prompt="sys")
    )
    assert response.unavailable is False
    assert response.text == "There are 2 findings."
    assert response.backend == "claude_api"
    assert response.model_version == "claude-sonnet-4-6"
    assert response.prompt_token_count == 120
    assert response.response_token_count == 42
    assert response.latency_ms is not None and response.latency_ms >= 0
    # System prompt + user question land in the SDK call.
    assert captured["last_kwargs"]["system"] == "sys"
    assert captured["last_kwargs"]["messages"][-1] == {
        "role": "user",
        "content": "how many findings?",
    }


def test_claude_api_client_ask_history_capped(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    captured = _stub_anthropic(monkeypatch)
    long_history = [ChatMessage(role="user", content=f"q{i}") for i in range(20)]
    ClaudeAPIClient().ask(
        AskRequest(
            user_question="latest", system_prompt="s", history=long_history,
        )
    )
    # 8 history turns + 1 final user message.
    assert len(captured["last_kwargs"]["messages"]) == 9
    # Tail of history preserved.
    assert captured["last_kwargs"]["messages"][0]["content"] == "q12"


def test_claude_api_client_ask_api_failure_returns_unavailable(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(monkeypatch, raise_on_create=RuntimeError("simulated"))
    response = ClaudeAPIClient().ask(
        AskRequest(user_question="anything", system_prompt="s")
    )
    assert response.unavailable is True
    assert response.reason == "api_call_failed"
    assert response.backend == "claude_api"
    assert response.latency_ms is not None  # Failed call still measures latency.


def test_claude_api_client_skips_non_text_blocks(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    _stub_anthropic(
        monkeypatch,
        response_attrs={
            "content": [
                SimpleNamespace(type="text", text="hello "),
                SimpleNamespace(type="image", text=None),
                SimpleNamespace(type="text", text="world"),
            ],
            "model": "claude-sonnet-4-6",
            "usage": SimpleNamespace(input_tokens=10, output_tokens=2),
        },
    )
    response = ClaudeAPIClient().ask(
        AskRequest(user_question="x", system_prompt="s")
    )
    assert response.text == "hello world"


# --------------------------------------------------------------------------- #
# UnavailableClient                                                            #
# --------------------------------------------------------------------------- #


def test_unavailable_client_ask_returns_constructor_reason():
    client = UnavailableClient(reason="tenant_not_opted_in")
    response = client.ask(AskRequest(user_question="x", system_prompt="s"))
    assert response.unavailable is True
    assert response.reason == "tenant_not_opted_in"
    assert response.backend == "unavailable"
    assert response.text == ""
