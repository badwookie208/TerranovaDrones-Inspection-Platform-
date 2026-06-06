"""Tests for ClaudeAPIClient.ask_with_tools — PR δ''.2 of the
adaptive-assistant arc.

Mirrors the test_ai_client.py boundary-mock pattern. No real
Anthropic API calls; the SDK is stubbed so we can verify the call
shape + tool_use response parsing without the SDK installed.

Coverage:
- Empty question + no tool results short-circuits to empty_question
  unavailable.
- Tools list is passed verbatim as tools=[{name, description,
  input_schema}, ...] to messages.create.
- Tool-use response blocks parse into AskResponse.tool_calls
  (ToolCall(id, name, inputs)).
- Text blocks alongside tool_use blocks both flow through.
- stop_reason flows from the SDK response into AskResponse.
- tool_results param wires through as a follow-up user message.
- UnavailableClient.ask_with_tools returns unavailable with the
  constructor reason (no SDK call).
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tnv.ai import (
    AskRequest,
    ChatMessage,
    ClaudeAPIClient,
    ToolCall,
    UnavailableClient,
)


def _stub_anthropic_with_tools(
    monkeypatch, *,
    text_parts: list[str] | None = None,
    tool_use_blocks: list[dict] | None = None,
    stop_reason: str = "tool_use",
    raise_on_create: Exception | None = None,
):
    """Install a stubbed anthropic SDK that records the
    messages.create kwargs + returns a configurable response."""
    captured: dict = {}

    class _StubMessages:
        @staticmethod
        def create(**kwargs):
            captured["last_kwargs"] = kwargs
            if raise_on_create is not None:
                raise raise_on_create
            blocks: list = []
            for txt in (text_parts or []):
                blocks.append(SimpleNamespace(type="text", text=txt))
            for tu in (tool_use_blocks or []):
                blocks.append(SimpleNamespace(
                    type="tool_use",
                    id=tu["id"],
                    name=tu["name"],
                    input=tu["input"],
                ))
            return SimpleNamespace(
                content=blocks,
                model="claude-sonnet-4-6",
                usage=SimpleNamespace(input_tokens=200, output_tokens=80),
                stop_reason=stop_reason,
            )

    class _StubClient:
        messages = _StubMessages()

    if "anthropic" not in sys.modules:
        stub_mod = SimpleNamespace(Anthropic=lambda *a, **kw: _StubClient())
        monkeypatch.setitem(sys.modules, "anthropic", stub_mod)
    else:
        monkeypatch.setattr(
            sys.modules["anthropic"], "Anthropic",
            lambda *a, **kw: _StubClient(), raising=False,
        )
    return captured


@pytest.fixture(autouse=True)
def _set_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    yield


def _make_tool(name: str) -> SimpleNamespace:
    """A minimal ToolDef-shaped stand-in for the SDK tool list."""
    return SimpleNamespace(
        name=name,
        description=f"Stub description for {name}",
        input_schema={"type": "object", "properties": {}, "required": []},
    )


# --------------------------------------------------------------------------- #
# Empty / missing inputs                                                       #
# --------------------------------------------------------------------------- #


def test_ask_with_tools_empty_question_and_no_results_returns_unavailable(monkeypatch):
    _stub_anthropic_with_tools(monkeypatch)
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="   ", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
    )
    assert response.unavailable is True
    assert response.reason == "empty_question"


def test_ask_with_tools_empty_question_with_tool_results_proceeds(monkeypatch):
    """Follow-up calls in an agent loop carry tool_results but no
    new user question — that's a valid call, not empty."""
    _stub_anthropic_with_tools(monkeypatch, text_parts=["Final answer."], stop_reason="end_turn")
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
        tool_results=[{"type": "tool_result", "tool_use_id": "t1", "content": "result"}],
    )
    assert response.unavailable is False
    assert response.text == "Final answer."


def test_ask_with_tools_missing_api_key_returns_unavailable(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="anything", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
    )
    assert response.unavailable is True
    assert response.reason == "api_key_missing"


# --------------------------------------------------------------------------- #
# Tools passed verbatim                                                        #
# --------------------------------------------------------------------------- #


def test_ask_with_tools_passes_tool_definitions_to_sdk(monkeypatch):
    captured = _stub_anthropic_with_tools(monkeypatch, text_parts=["ok"], stop_reason="end_turn")
    ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="explain", system_prompt="s"),
        tools=[
            _make_tool("audit_log.read_events"),
            _make_tool("dashboard.compute_rollup"),
        ],
    )
    sdk_tools = captured["last_kwargs"]["tools"]
    assert [t["name"] for t in sdk_tools] == [
        "audit_log.read_events", "dashboard.compute_rollup",
    ]
    # input_schema flows verbatim.
    assert sdk_tools[0]["input_schema"] == {
        "type": "object", "properties": {}, "required": [],
    }


# --------------------------------------------------------------------------- #
# Tool-use response parsing                                                    #
# --------------------------------------------------------------------------- #


def test_ask_with_tools_parses_tool_use_blocks(monkeypatch):
    _stub_anthropic_with_tools(
        monkeypatch,
        text_parts=["I need to check the audit log."],
        tool_use_blocks=[{
            "id": "toolu_01",
            "name": "audit_log.read_events",
            "input": {"site_dir": "/sites/acme", "limit": 10},
        }],
        stop_reason="tool_use",
    )
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="what fired", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
    )
    assert response.unavailable is False
    assert response.text == "I need to check the audit log."
    assert response.stop_reason == "tool_use"
    assert len(response.tool_calls) == 1
    call = response.tool_calls[0]
    assert isinstance(call, ToolCall)
    assert call.id == "toolu_01"
    assert call.name == "audit_log.read_events"
    assert call.inputs == {"site_dir": "/sites/acme", "limit": 10}


def test_ask_with_tools_parses_multiple_tool_uses(monkeypatch):
    _stub_anthropic_with_tools(
        monkeypatch,
        tool_use_blocks=[
            {"id": "t1", "name": "audit_log.read_events", "input": {"site_dir": "/x"}},
            {"id": "t2", "name": "dashboard.compute_rollup", "input": {"repo_root": "/r", "customer_slug": "acme"}},
        ],
        stop_reason="tool_use",
    )
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="explain", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events"), _make_tool("dashboard.compute_rollup")],
    )
    assert [c.name for c in response.tool_calls] == [
        "audit_log.read_events", "dashboard.compute_rollup",
    ]


def test_ask_with_tools_end_turn_response_has_empty_tool_calls(monkeypatch):
    """Model answered without invoking a tool — text only; no
    tool_calls."""
    _stub_anthropic_with_tools(
        monkeypatch,
        text_parts=["The answer is 42."],
        stop_reason="end_turn",
    )
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="meaning of life", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
    )
    assert response.text == "The answer is 42."
    assert response.tool_calls == []
    assert response.stop_reason == "end_turn"


# --------------------------------------------------------------------------- #
# History + tool_results wiring                                                #
# --------------------------------------------------------------------------- #


def test_ask_with_tools_history_capped_at_max_turns(monkeypatch):
    captured = _stub_anthropic_with_tools(monkeypatch, text_parts=["ok"], stop_reason="end_turn")
    long_history = [ChatMessage(role="user", content=f"q{i}") for i in range(20)]
    ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="latest", system_prompt="s", history=long_history),
        tools=[_make_tool("audit_log.read_events")],
    )
    msgs = captured["last_kwargs"]["messages"]
    # 8 history turns + 1 new user message.
    assert len(msgs) == 9


def test_ask_with_tools_tool_results_appended_as_user_message(monkeypatch):
    """Follow-up call: tool_results becomes a role=user message with
    the result content list."""
    captured = _stub_anthropic_with_tools(monkeypatch, text_parts=["Final."], stop_reason="end_turn")
    ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
        tool_results=[
            {"type": "tool_result", "tool_use_id": "t1", "content": "event count=2"},
        ],
    )
    msgs = captured["last_kwargs"]["messages"]
    last_user = msgs[-1]
    assert last_user["role"] == "user"
    assert isinstance(last_user["content"], list)
    assert last_user["content"][0]["tool_use_id"] == "t1"


# --------------------------------------------------------------------------- #
# Failure modes                                                                #
# --------------------------------------------------------------------------- #


def test_ask_with_tools_api_failure_returns_unavailable(monkeypatch):
    _stub_anthropic_with_tools(monkeypatch, raise_on_create=RuntimeError("simulated"))
    response = ClaudeAPIClient().ask_with_tools(
        AskRequest(user_question="anything", system_prompt="s"),
        tools=[_make_tool("audit_log.read_events")],
    )
    assert response.unavailable is True
    assert response.reason == "api_call_failed"


# --------------------------------------------------------------------------- #
# UnavailableClient.ask_with_tools                                             #
# --------------------------------------------------------------------------- #


def test_unavailable_client_ask_with_tools_returns_constructor_reason():
    client = UnavailableClient(reason="tenant_not_opted_in")
    response = client.ask_with_tools(
        AskRequest(user_question="x", system_prompt="s"),
        tools=[],
    )
    assert response.unavailable is True
    assert response.reason == "tenant_not_opted_in"
    assert response.tool_calls == []
