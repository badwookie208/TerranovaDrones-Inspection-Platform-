"""Tests for terranova_operator.services.assistant_runner —
PR δ''.3 of the adaptive-assistant arc (agent-loop control flow).

Coverage:
- Empty tool_calls + end_turn stop_reason terminates after 1 round.
- Tool calls dispatch to the registered ToolDef callable.
- Side-effect tools call the approval_gate; read-only tools do not.
- Rejected approvals → status="operator_rejected" tool result;
  audit emit fires with approved_by_operator=False.
- Audit emit fires per tool call with the right parameters
  (tool_def + raw output + latency + approval flag).
- Multi-round loop: round 1 returns tool_use → round 2 returns
  end_turn → loop terminates.
- Round cap halts the loop + flags halted_at_round_cap=True.
- Unavailable response on the first call terminates immediately.
- Unknown tool name (model invented one not in our registry)
  produces an is_error tool_result block + no audit emit.
- Tool callable raising → status="error" tool result; audit emit
  still fires.
- audit_emit raising never breaks the loop (best-effort posture).
"""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from terranova_operator.services.assistant_runner import (
    AssistantRunResult,
    run_assistant_loop,
)
from tnv.ai import AskRequest, AskResponse, LLMClient, ToolCall
from tnv.ai.tools import ToolDef


# --------------------------------------------------------------------------- #
# Test doubles                                                                 #
# --------------------------------------------------------------------------- #


class _FakeClient(LLMClient):
    """LLMClient that returns a scripted sequence of AskResponses
    from a queue. Each .ask_with_tools call pops the next one;
    after the queue is empty, returns end_turn with no tool_calls.
    """

    backend = "fake"

    def __init__(self, responses: list[AskResponse]):
        self._responses = list(responses)
        self.calls: list[tuple[AskRequest, list, list | None]] = []

    def ask_with_tools(self, request, tools, tool_results=None):
        self.calls.append((request, list(tools), tool_results))
        if self._responses:
            return self._responses.pop(0)
        return AskResponse(text="done", stop_reason="end_turn")


def _make_tool(
    name: str, *, side_effects: bool = False,
    callable_fn=None, summariser=None,
) -> ToolDef:
    return ToolDef(
        name=name,
        description=f"Stub {name}",
        input_schema={"type": "object", "properties": {}, "required": []},
        callable=callable_fn or (lambda **kwargs: {"echo": kwargs}),
        allowed_sensitivity_classes=("public", "farmer_confidential"),
        side_effects=side_effects,
        summarise_output=summariser,
    )


def _request() -> AskRequest:
    return AskRequest(user_question="what is going on", system_prompt="s")


def _collect_emits() -> tuple[list, callable]:
    """Return a list + an audit_emit callable that appends to it."""
    captured: list[tuple] = []

    def _emit(tc, td, out, latency, approved):
        captured.append((tc.name, td.name, dict(out), latency, approved))

    return captured, _emit


def _always_approve(tc, td) -> bool:
    return True


def _always_reject(tc, td) -> bool:
    return False


# --------------------------------------------------------------------------- #
# Trivial paths                                                                #
# --------------------------------------------------------------------------- #


def test_end_turn_without_tool_calls_terminates_after_one_round():
    client = _FakeClient([
        AskResponse(text="The answer is 42.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [_make_tool("audit_log.read_events")],
        audit_emit=emit, approval_gate=_always_approve,
    )
    assert result.unavailable is False
    assert result.final_text == "The answer is 42."
    assert result.rounds_used == 1
    assert result.tool_calls_made == 0
    assert result.halted_at_round_cap is False
    assert result.last_stop_reason == "end_turn"
    assert captured == []  # No tool calls, no audit emit


def test_unavailable_first_call_terminates_immediately():
    client = _FakeClient([
        AskResponse(unavailable=True, reason="tenant_not_opted_in"),
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [_make_tool("audit_log.read_events")],
        audit_emit=emit, approval_gate=_always_approve,
    )
    assert result.unavailable is True
    assert result.reason == "tenant_not_opted_in"
    assert result.rounds_used == 1
    assert result.tool_calls_made == 0
    assert captured == []


# --------------------------------------------------------------------------- #
# Tool dispatch + approval                                                     #
# --------------------------------------------------------------------------- #


def test_read_only_tool_runs_without_approval_gate_consulted():
    """Approval gate raises if called — confirms read-only tools
    skip the gate entirely."""
    def _gate_should_not_run(tc, td):
        raise AssertionError("approval_gate must not run for read-only tools")

    callable_fn = lambda **kwargs: {"events": [], "event_count": 0}
    tool = _make_tool("audit_log.read_events", callable_fn=callable_fn)
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="audit_log.read_events",
                                  inputs={"site_dir": "/x"})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Done.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_gate_should_not_run,
    )
    assert result.tool_calls_made == 1
    assert result.rounds_used == 2
    assert captured[0][0] == "audit_log.read_events"
    assert captured[0][4] is True  # approved


def test_side_effect_tool_calls_approval_gate():
    approval_calls = []

    def _gate(tc, td):
        approval_calls.append((tc.name, td.name))
        return True

    callable_fn = lambda **kwargs: {"status": "ok", "wrote_file": True}
    tool = _make_tool(
        "classify.recategorise", side_effects=True, callable_fn=callable_fn,
    )
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="classify.recategorise",
                                  inputs={"anomaly_id": "A-001"})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Recategorised.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_gate,
    )
    assert approval_calls == [("classify.recategorise", "classify.recategorise")]
    assert result.tool_calls_made == 1
    assert captured[0][4] is True  # approved


def test_side_effect_tool_rejection_skips_callable():
    """Approval rejected → tool callable is NOT invoked; the audit
    event records approved_by_operator=False; the tool result block
    has is_error=True so the model can recover gracefully."""
    callable_called = []

    def _callable(**kwargs):
        callable_called.append(kwargs)
        return {"status": "ok"}

    tool = _make_tool(
        "classify.recategorise", side_effects=True, callable_fn=_callable,
    )
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="classify.recategorise",
                                  inputs={"anomaly_id": "A-001"})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Acknowledged.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_always_reject,
    )
    assert callable_called == []  # rejected → callable not invoked
    assert captured[0][4] is False  # approved_by_operator=False
    assert captured[0][2] == {"status": "operator_rejected"}
    # The follow-up call's tool_results carries is_error=True.
    follow_up_results = client.calls[1][2]
    assert follow_up_results[0]["is_error"] is True


# --------------------------------------------------------------------------- #
# Audit emit                                                                   #
# --------------------------------------------------------------------------- #


def test_audit_emit_fires_per_tool_call_with_latency():
    callable_fn = lambda **kwargs: {"event_count": 3}
    tool = _make_tool("audit_log.read_events", callable_fn=callable_fn)
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="audit_log.read_events",
                                  inputs={"site_dir": "/x"})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Done.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_always_approve,
    )
    assert len(captured) == 1
    tool_name, td_name, output, latency, approved = captured[0]
    assert tool_name == "audit_log.read_events"
    assert output == {"event_count": 3}
    assert latency >= 0
    assert approved is True


def test_unknown_tool_produces_error_block_no_audit_emit():
    """Defensive: model invented a tool name not in our registry.
    The runner emits an is_error tool result block but does NOT
    audit the call (no ToolDef to anchor against)."""
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="invented.tool",
                                  inputs={})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Recovered.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    run_assistant_loop(
        client, _request(), [_make_tool("audit_log.read_events")],
        audit_emit=emit, approval_gate=_always_approve,
    )
    assert captured == []  # no audit emit for unknown tool
    follow_up_results = client.calls[1][2]
    assert follow_up_results[0]["is_error"] is True


def test_tool_callable_raising_returns_error_status():
    def _raising_tool(**kwargs):
        raise RuntimeError("simulated tool failure")

    tool = _make_tool("audit_log.read_events", callable_fn=_raising_tool)
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="audit_log.read_events",
                                  inputs={"site_dir": "/x"})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Recovered.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_always_approve,
    )
    # The audit emit still fires — the platform records what
    # happened, even when the tool failed.
    assert len(captured) == 1
    assert captured[0][2]["status"] == "error"


def test_audit_emit_raising_does_not_break_loop():
    """Best-effort: an audit_emit that raises must not propagate."""
    def _bad_emit(tc, td, out, latency, approved):
        raise RuntimeError("simulated audit failure")

    callable_fn = lambda **kwargs: {"ok": True}
    tool = _make_tool("audit_log.read_events", callable_fn=callable_fn)
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="audit_log.read_events",
                                  inputs={})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Done.", stop_reason="end_turn"),
    ])
    result = run_assistant_loop(
        client, _request(), [tool],
        audit_emit=_bad_emit, approval_gate=_always_approve,
    )
    # Loop completed without raising.
    assert result.unavailable is False
    assert result.final_text == "Done."


# --------------------------------------------------------------------------- #
# Multi-round + round cap                                                      #
# --------------------------------------------------------------------------- #


def test_multi_round_tool_use_then_end_turn():
    callable_fn = lambda **kwargs: {"event_count": 1}
    tool = _make_tool("audit_log.read_events", callable_fn=callable_fn)
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id="t1", name="audit_log.read_events",
                                  inputs={})],
            stop_reason="tool_use",
        ),
        AskResponse(
            tool_calls=[ToolCall(id="t2", name="audit_log.read_events",
                                  inputs={})],
            stop_reason="tool_use",
        ),
        AskResponse(text="Two tool calls run.", stop_reason="end_turn"),
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_always_approve,
    )
    assert result.rounds_used == 3
    assert result.tool_calls_made == 2
    assert len(captured) == 2


def test_round_cap_halts_loop():
    """Defensive: if the model never returns end_turn, the loop
    terminates after max_rounds."""
    callable_fn = lambda **kwargs: {"ok": True}
    tool = _make_tool("audit_log.read_events", callable_fn=callable_fn)
    client = _FakeClient([
        AskResponse(
            tool_calls=[ToolCall(id=f"t{i}", name="audit_log.read_events", inputs={})],
            stop_reason="tool_use",
        )
        for i in range(10)
    ])
    captured, emit = _collect_emits()
    result = run_assistant_loop(
        client, _request(), [tool],
        audit_emit=emit, approval_gate=_always_approve,
        max_rounds=3,
    )
    assert result.halted_at_round_cap is True
    assert result.rounds_used == 3
    assert result.tool_calls_made == 3
