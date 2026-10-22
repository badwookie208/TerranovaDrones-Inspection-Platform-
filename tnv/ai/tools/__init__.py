"""Tool registry for AI-assistance tool-use (PR δ''.2 of the
adaptive-assistant arc).

Q7 of the memo flips here from "JSON-in-system-prompt" to "tool-use"
where it pays rent. The assistant surfaces (operator panel + future
customer-side) call :func:`tnv.ai.ClaudeAPIClient.ask_with_tools`
with a subset of these tools; the model decides which to invoke;
the panel runs them (with operator-approval for side-effect tools)
and feeds the results back in a follow-up call.

Three initial tools (all small + auditable):

* :data:`READ_EVENTS_TOOL` — read recent audit events for a site.
  Wraps :func:`tnv.audit_log.read_events`. Read-only; available
  across every sensitivity class (we already pass the prompt
  context — surfacing the audit log doesn't add new cloud-egress
  risk).
* :data:`COMPUTE_ROLLUP_TOOL` — per-customer fleet rollup.
  Walks ``<repo>/sites/*/site.toml`` + ``analysis/summary.json``
  for the customer slug. Read-only; aggregates anomaly counts +
  recoverable loss across all the customer's sites.
* :data:`RECATEGORISE_TOOL` — re-classify an anomaly. **Side-
  effect** — records a confirmed verdict in
  ``review_queue/adjudications.json`` and re-runs the analysis
  overlay (the edit is the verdict, so it survives re-runs). Cloud-egress
  gate: only available against ``public`` + ``farmer_confidential``.
  Operator-approval required at the panel layer before execution
  (the approval flag flows into the ``ai_assistance.tool_call``
  audit event so compliance can verify the approval was traversed).

Each tool exposes:

* An Anthropic-API-compatible JSON schema (``input_schema``) the
  SDK passes to the model.
* A Python callable that executes the tool given the validated
  inputs.
* A sensitivity-class gate (``allowed_sensitivity_classes``).
* A ``side_effects`` flag (the panel surfaces an approval modal
  when this is ``True``).

The :data:`TOOLS_BY_NAME` registry maps tool name → :class:`ToolDef`
so the panel can look up by name from the model's response.
"""
from __future__ import annotations

from ._types import ToolDef
from .audit import emit_tool_call
from .audit_log import (
    READ_EVENTS_TOOL,
    READ_EVENTS_TOOL_NAME,
    read_events_tool,
)
from .classify import (
    RECATEGORISE_TOOL,
    RECATEGORISE_TOOL_NAME,
    recategorise_tool,
)
from .dashboard import (
    COMPUTE_ROLLUP_TOOL,
    COMPUTE_ROLLUP_TOOL_NAME,
    compute_rollup_tool,
)


#: :class:`ToolDef` field-by-field documentation lives in
#: :mod:`tnv.ai.tools._types`. The class itself is re-exported here
#: so callers can write ``from tnv.ai.tools import ToolDef``.
#:
#: ``ToolDef`` carries:
#:
#: * ``name`` — dotted identifier (e.g. ``audit_log.read_events``).
#:   Matches the ``name`` field in the Anthropic SDK's
#:   ``tools=[...]`` payload.
#: * ``description`` — plain-text description the model uses to
#:   decide when to invoke the tool. Short + specific.
#: * ``input_schema`` — JSON Schema dict describing the tool's
#:   inputs. Passed verbatim to the Anthropic SDK.
#: * ``callable`` — Python function the panel calls with the
#:   validated inputs. Returns a small dict that becomes the
#:   tool's output the model sees in the follow-up call.
#: * ``allowed_sensitivity_classes`` — tuple of sensitivity-class
#:   strings the tool may be invoked against. ``public`` /
#:   ``farmer_confidential`` are cloud-eligible per Q1; ``BCSI`` /
#:   ``CEII`` / ``pseudonymised`` route the model to
#:   UnavailableClient at the parent ask call, so side-effect tools
#:   generally gate at cloud-eligible classes only.
#: * ``side_effects`` — ``True`` for tools that mutate platform
#:   state (rewrites anomalies.json, sends an email). The panel
#:   surfaces an approval modal before executing these.
#: * ``summarise_output`` — optional callable that takes the tool's
#:   full output dict and returns a metadata-only summary for the
#:   ``ai_assistance.tool_call`` audit event payload.

#: Tool registry. Maps tool name (the ``name`` field on the
#: :class:`ToolDef`) to the def itself. Future tools land here.
TOOLS_BY_NAME: dict[str, ToolDef] = {
    READ_EVENTS_TOOL.name: READ_EVENTS_TOOL,
    COMPUTE_ROLLUP_TOOL.name: COMPUTE_ROLLUP_TOOL,
    RECATEGORISE_TOOL.name: RECATEGORISE_TOOL,
}


def filter_tools_for_sensitivity(
    sensitivity_class: str,
) -> list[ToolDef]:
    """Return the tools allowed for *sensitivity_class*.

    Used by callers building a tool list for ``ask_with_tools``.
    Order matches insertion order in :data:`TOOLS_BY_NAME` so
    callers get a stable list across calls (helps prompt-caching
    if/when we wire it).
    """
    return [t for t in TOOLS_BY_NAME.values() if t.is_allowed_for(sensitivity_class)]


__all__ = [
    "COMPUTE_ROLLUP_TOOL",
    "COMPUTE_ROLLUP_TOOL_NAME",
    "READ_EVENTS_TOOL",
    "READ_EVENTS_TOOL_NAME",
    "RECATEGORISE_TOOL",
    "RECATEGORISE_TOOL_NAME",
    "TOOLS_BY_NAME",
    "ToolDef",
    "compute_rollup_tool",
    "emit_tool_call",
    "filter_tools_for_sensitivity",
    "read_events_tool",
    "recategorise_tool",
]
