"""Audit emit helper for ai_assistance.tool_call (event #34).

PR δ''.2 of the adaptive-assistant arc. Fires once per tool
invocation. The payload follows the audit-log metadata-only
contract: tool name + SHA-256 hash of canonical-JSON input + a
small output summary dict + routing metadata + the side-effect /
approval flags. NEVER carries the full tool input (privacy +
audit-log size) or output (PII / network topology risk on
substation / methane sites).

Best-effort throughout — emit failures are logged but never
propagate. Same posture every other audit-emit helper in the
platform follows.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

#: Event type constant. Kept here so callers + tests have a single
#: source of truth.
AI_ASSISTANCE_TOOL_CALL = "ai_assistance.tool_call"


def hash_tool_inputs(inputs: dict) -> str:
    """Return the SHA-256 hex digest of *inputs* canonically
    serialised.

    Uses ``json.dumps(inputs, sort_keys=True, default=str)`` for
    canonical form so semantically-identical inputs always produce
    the same hash. Pure function; no IO.

    The hash is the audit anchor — compliance reviewers can
    re-derive it from a known input set without the audit log
    having stored the inputs themselves. Matches the existing
    ``data.destroyed`` / ``data.destruction_certificate_issued``
    posture of "hashes prove what happened without storing the
    sensitive material."
    """
    try:
        serialised = json.dumps(inputs, sort_keys=True, default=str)
    except Exception as exc:  # pragma: no cover — extreme edge
        logger.warning("hash_tool_inputs: serialisation failed: %s", exc)
        # Defensive: fall back to repr so callers always get a
        # deterministic hash even when the inputs are exotic.
        serialised = repr(sorted(inputs.items()) if isinstance(inputs, dict) else inputs)
    return hashlib.sha256(serialised.encode("utf-8")).hexdigest()


def default_summary(tool_outputs: dict) -> dict:
    """Default :class:`ToolDef` ``summarise_output`` implementation.

    Returns a metadata-only summary: the top-level keys + a count
    for each value that's a list/dict. NEVER includes the values
    themselves. Tools that produce richer output (counts per
    severity, IDs touched, etc.) define their own
    ``summarise_output`` callable so the audit event carries the
    most useful metadata without leaking content.
    """
    if not isinstance(tool_outputs, dict):
        return {"output_type": type(tool_outputs).__name__}
    summary: dict = {"keys": sorted(tool_outputs.keys())}
    for key, value in tool_outputs.items():
        if isinstance(value, list):
            summary[f"{key}_count"] = len(value)
        elif isinstance(value, dict):
            summary[f"{key}_keys"] = sorted(value.keys())
    return summary


def emit_tool_call(
    site_dir: Path,
    *,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    domain: Literal[
        "methane", "solar", "substation", "agriculture", "frontend", "platform"
    ] = "platform",
    actor: str = "tnv.ai.tools",
    tool_name: str,
    tool_inputs: dict,
    tool_outputs_summary: dict,
    latency_ms: float | None,
    surface: str,
    role: str,
    sensitivity_class: str,
    side_effects: bool,
    approved_by_operator: bool,
) -> None:
    """Emit one ``ai_assistance.tool_call`` event (#34).

    Best-effort: catches all exceptions so a tool's audit emit can
    never break the panel's tool-execution path. Lazy-imports
    :func:`tnv.audit_log.emit` so this module stays importable
    from thin contexts without the audit-log dep loaded.

    Parameters
    ----------
    site_dir
        Path the audit log lives under. The tool's ``site_dir``
        argument when applicable; for cross-site tools (e.g.
        :func:`compute_rollup_tool` over a customer's fleet), the
        caller picks the most-relevant per-customer audit log
        (typically the customer dir's audit log, but the customer-
        scoped audit emit is a different surface; for now we just
        write to the inspection's site_dir).
    tool_name, tool_inputs, tool_outputs_summary, latency_ms
        Per the audit-log narrative + the docstring in
        :mod:`tnv.audit_log`.
    surface, role, sensitivity_class
        Routing metadata from the parent ai_assistance.query so
        the compliance chain (query → response → tool_call) is
        reconstructable.
    side_effects, approved_by_operator
        ``side_effects`` from the :class:`ToolDef` registry;
        ``approved_by_operator`` from the panel's approval modal.
        For read-only tools ``approved_by_operator`` is still
        recorded (typically ``True`` since the operator implicitly
        approved by triggering the AI call); compliance reviewers
        can filter on this field to spot any bypassed-approval
        cases.
    """
    try:
        from tnv.audit_log import emit as _audit_emit
    except ImportError:  # pragma: no cover — in-repo
        return
    try:
        inputs_hash = hash_tool_inputs(tool_inputs)
    except Exception:  # pragma: no cover — hash_tool_inputs is best-effort
        logger.exception("emit_tool_call: hash_tool_inputs raised")
        inputs_hash = ""
    try:
        _audit_emit(
            site_dir=site_dir,
            tenant_id=tenant_id,
            site_id=site_id,
            mission_id=mission_id,
            domain=domain,
            actor=actor,
            event_type=AI_ASSISTANCE_TOOL_CALL,
            severity="info",
            details={
                "tool_name": tool_name,
                "tool_inputs_hash": inputs_hash,
                "tool_outputs_summary": tool_outputs_summary,
                "latency_ms": latency_ms,
                "surface": surface,
                "role": role,
                "sensitivity_class": sensitivity_class,
                "side_effects": side_effects,
                "approved_by_operator": approved_by_operator,
            },
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception("emit_tool_call: audit emit failed for %s", site_dir)


__all__ = [
    "AI_ASSISTANCE_TOOL_CALL",
    "default_summary",
    "emit_tool_call",
    "hash_tool_inputs",
]
