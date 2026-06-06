"""Agent-loop runner for the AI assistant panel (PR δ''.3 of the
adaptive-assistant arc).

The Qt-free control flow the Qt panel calls into when the operator
asks a context-aware question. Wraps :meth:`tnv.ai.LLMClient
.ask_with_tools` in a multi-round agent loop:

1. Call ``ask_with_tools`` with the request + the filtered tool
   list.
2. For each ``tool_call`` in the response:
   * If the tool is side-effect (per its :class:`ToolDef
     .side_effects`), run the *approval_gate* callback to surface
     the panel's approval modal. The operator approves or rejects.
   * If approved (or the tool is read-only), invoke the tool's
     registered callable with the model's inputs.
   * Emit the ``ai_assistance.tool_call`` (#34) audit event via
     the *audit_emit* callback. Approval state flows into the
     payload.
   * Collect the tool's output for the follow-up call.
3. Re-call ``ask_with_tools`` with the collected tool results.
4. Repeat until ``stop_reason == "end_turn"`` (the model is done)
   or the round cap is hit (defensive stop — most queries
   complete in 1-3 rounds; a 5-round cap catches a runaway loop).

Pure-Python. The *audit_emit* + *approval_gate* callbacks are the
seams the Qt panel injects (audit-emit closes over site_dir /
tenant_id / surface / role; approval-gate wraps the
:class:`ApprovalDialog`). Tests inject test-double callbacks so
the loop's control flow is exercised without Qt or real audit-log
writes.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from tnv.ai import AskRequest, AskResponse, LLMClient, ToolCall
from tnv.ai.tools import ToolDef

logger = logging.getLogger(__name__)

#: Defensive round cap. Most queries complete in 1-3 rounds (one
#: model call → one tool round → one final model call); 5 rounds
#: gives headroom for multi-step reasoning without letting a
#: runaway loop burn through tokens / latency / cost.
DEFAULT_MAX_ROUNDS = 5


#: Approval-gate callback shape. The Qt panel passes a callable
#: that surfaces :class:`terranova_operator.screens.approval_dialog
#: .ApprovalDialog` and returns the operator's choice; tests pass a
#: stub. The runner ONLY calls this for tools where
#: ``tool_def.side_effects is True``; read-only tools are
#: implicitly approved.
ApprovalGate = Callable[[ToolCall, ToolDef], bool]

#: Audit-emit callback shape. Receives the executed tool call +
#: def + raw tool output + measured latency + the approval flag.
#: The closure on the panel side captures site_dir / tenant_id /
#: surface / role / sensitivity_class so the audit event payload
#: is consistent with the parent ``ai_assistance.query``.
AuditEmit = Callable[[ToolCall, ToolDef, dict, float, bool], None]


@dataclass
class AssistantRunResult:
    """Outcome of one :func:`run_assistant_loop` invocation.

    The panel renders ``final_text`` (or the unavailable reason
    when ``unavailable=True``) and uses ``tool_calls_made`` /
    ``rounds_used`` for an optional debug-line in the panel.
    """

    final_text: str = ""
    unavailable: bool = False
    reason: str | None = None
    rounds_used: int = 0
    tool_calls_made: int = 0
    halted_at_round_cap: bool = False
    last_stop_reason: str | None = None
    last_response: AskResponse | None = field(default=None, repr=False)


def run_assistant_loop(
    client: LLMClient,
    request: AskRequest,
    tools: list[ToolDef],
    *,
    audit_emit: AuditEmit,
    approval_gate: ApprovalGate,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
) -> AssistantRunResult:
    """Run the agent loop and return the result.

    Parameters
    ----------
    client
        The :class:`LLMClient` to call. Typically
        :class:`tnv.ai.ClaudeAPIClient` (or
        :class:`UnavailableClient` when the tenant hasn't opted in
        — in which case the first call returns unavailable + the
        loop terminates immediately).
    request
        The initial :class:`AskRequest`. The runner copies it for
        each round so the model's accumulating tool_results are
        kept out of the request's permanent fields.
    tools
        The tools list (already filtered for the request's
        sensitivity class by the caller via
        :func:`tnv.ai.tools.filter_tools_for_sensitivity`).
    audit_emit
        Callback that emits the ``ai_assistance.tool_call`` event
        per tool run. See :data:`AuditEmit`.
    approval_gate
        Callback that returns the operator's approval for a
        side-effect tool. See :data:`ApprovalGate`. Read-only
        tools (``side_effects=False``) skip this entirely.
    max_rounds
        Defensive cap on the number of model rounds. Defaults to
        :data:`DEFAULT_MAX_ROUNDS`.
    """
    tools_by_name = {t.name: t for t in tools}
    tool_results: list[dict] | None = None
    rounds = 0
    tool_calls_made = 0
    last_response: AskResponse | None = None

    while rounds < max_rounds:
        rounds += 1
        try:
            response = client.ask_with_tools(
                request, tools, tool_results=tool_results
            )
        except Exception:  # pragma: no cover — clients are best-effort
            logger.exception("run_assistant_loop: ask_with_tools raised")
            return AssistantRunResult(
                unavailable=True,
                reason="api_call_failed",
                rounds_used=rounds,
                tool_calls_made=tool_calls_made,
                last_stop_reason=None,
            )
        last_response = response

        if response.unavailable:
            return AssistantRunResult(
                unavailable=True,
                reason=response.reason,
                rounds_used=rounds,
                tool_calls_made=tool_calls_made,
                last_stop_reason=response.stop_reason,
                last_response=response,
            )

        if not response.tool_calls:
            return AssistantRunResult(
                final_text=response.text,
                rounds_used=rounds,
                tool_calls_made=tool_calls_made,
                last_stop_reason=response.stop_reason,
                last_response=response,
            )

        # Run each tool the model invoked. Failed/rejected tools
        # still produce a result block (with is_error=True) so the
        # model can recover gracefully on the next round.
        tool_results = []
        for tool_call in response.tool_calls:
            tool_def = tools_by_name.get(tool_call.name)
            if tool_def is None:
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_call.id,
                    "content": f"Unknown tool: {tool_call.name!r}",
                    "is_error": True,
                })
                continue

            approved = True
            if tool_def.side_effects:
                try:
                    approved = bool(approval_gate(tool_call, tool_def))
                except Exception:  # pragma: no cover — gate is best-effort
                    logger.exception(
                        "run_assistant_loop: approval_gate raised for %s",
                        tool_call.name,
                    )
                    approved = False

            if not approved:
                tool_output: dict = {"status": "operator_rejected"}
                latency = 0.0
            else:
                started = time.monotonic()
                try:
                    raw = tool_def.callable(**tool_call.inputs)
                except Exception as exc:
                    logger.warning(
                        "run_assistant_loop: tool %s raised: %s",
                        tool_call.name, exc,
                    )
                    raw = {"status": "error", "error": str(exc)}
                latency = (time.monotonic() - started) * 1000.0
                tool_output = raw if isinstance(raw, dict) else {"value": raw}

            tool_calls_made += 1
            _safe_audit_emit(
                audit_emit, tool_call, tool_def, tool_output, latency, approved
            )

            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tool_call.id,
                "content": _summarise_for_model(tool_output, tool_def),
                "is_error": tool_output.get("status") in ("error", "operator_rejected"),
            })

    # Round cap hit without an end_turn. Return whatever final text
    # the last response carried; the panel renders it but flags the
    # loop as halted so the operator can re-ask if needed.
    return AssistantRunResult(
        final_text=(last_response.text if last_response else ""),
        rounds_used=rounds,
        tool_calls_made=tool_calls_made,
        halted_at_round_cap=True,
        last_stop_reason=(last_response.stop_reason if last_response else None),
        last_response=last_response,
    )


def _safe_audit_emit(
    audit_emit: AuditEmit,
    tool_call: ToolCall,
    tool_def: ToolDef,
    tool_output: dict,
    latency_ms: float,
    approved: bool,
) -> None:
    """Wrap the audit-emit callback so a bad emit can never break
    the loop. Matches the best-effort posture every audit-emit
    surface in the platform follows."""
    try:
        audit_emit(tool_call, tool_def, tool_output, latency_ms, approved)
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "run_assistant_loop: audit_emit raised for %s", tool_call.name
        )


def _summarise_for_model(tool_output: dict, tool_def: ToolDef) -> Any:
    """Serialise the tool output into the content block shape the
    model expects.

    Anthropic's tool_result block content can be a plain string OR
    a list of content blocks. The simplest stable shape is a JSON
    string — it gives the model the full output to reason over
    without the audit log having to carry it.
    """
    import json
    try:
        return json.dumps(tool_output, default=str)
    except Exception:  # pragma: no cover — extreme edge
        return str(tool_output)
