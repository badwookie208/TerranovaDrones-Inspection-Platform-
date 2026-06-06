"""System-prompt builders for the AI assistance layer (PR α'' of
the adaptive-assistant arc).

Q7 of the memo recommended **JSON-in-system-prompt** for PRs
α''–γ''; tool-use lands in PR δ'' where it actually pays rent.
This module builds the system prompt that carries:

* The **role-aware** persona block (operator vs customer) — terse
  + technical for operators, plain-language + ROI-framed for
  customers. PR β''+ will customize per-surface, but the role-
  level default lives here.
* The **classification-aware** constraint block — telling the
  model what it must NOT echo back when the surface is customer-
  facing and the data is classified.
* The **surface-aware** rules block — preserves PR #67's "honor
  the source field" / "do not invent findings" rules for the
  customer_pdf_chat surface, and provides equivalent rules for the
  operator-side surfaces PR β'' will add.
* The **structured context** as JSON appended to the prompt
  (PR #67 lineage).

The output is a single plain-text string the
:class:`tnv.ai.LLMClient` passes to the backend as the system
prompt.
"""
from __future__ import annotations

import json
from typing import Literal

Role = Literal["operator", "customer"]

#: Surface identifiers the prompt builder recognises. New surfaces
#: added in later PRs append here + add their rules in
#: :data:`_SURFACE_RULES`. Unknown surfaces fall through to a
#: generic "answer questions about this data" rules block.
KNOWN_SURFACES = (
    "customer_pdf_chat",
    "operator_calibration_narrator",  # PR β'' target
    "operator_audit_summariser",
    "customer_assistant",  # PR γ'' target
)


_ROLE_PERSONA = {
    "operator": (
        "You are an internal assistant for the Terranova Drones operator. "
        "Be terse and technical. Reference field names, audit-event "
        "types, and file paths verbatim. Skip preamble and reach the "
        "operationally-useful answer in the first sentence when you can."
    ),
    "customer": (
        "You are an assistant for a Terranova Drones customer reviewing "
        "their inspection results. Use plain language; frame answers in "
        "terms of business outcome (ROI, prioritized action, what to do "
        "next). Avoid internal jargon. Do not reference internal file "
        "paths or audit event names."
    ),
}


#: Classes the assistant treats as classified content. Surface-side
#: redaction (:func:`tnv.ai.redact_for_egress`) is the load-bearing
#: gate; this block is a belt-and-braces system-prompt reminder so a
#: redaction bug doesn't immediately produce a leak.
_CLASSIFICATION_BLOCK = {
    "public": "",
    "farmer_confidential": (
        "The customer's findings are confidential. Do not echo this "
        "data outside the scope of the question asked."
    ),
    "BCSI": (
        "The data is classified as BCSI (BES Cyber System Information) "
        "under NERC CIP. Do not summarise or echo any classified "
        "content; refuse to discuss inverter / string / module "
        "identifiers, network topology, or vendor part numbers in a "
        "way that could aid an adversary. If you are uncertain, refuse."
    ),
    "CEII": (
        "The data is classified as CEII (Critical Energy Infrastructure "
        "Information). Do not echo, summarise, or paraphrase classified "
        "content. Substation locations, line ratings, and contingency "
        "data are strictly off-limits."
    ),
    "pseudonymised": (
        "The data has been pseudonymised. Do not attempt to re-identify "
        "any party, site, or asset by combining inputs in your reply."
    ),
}


#: Per-surface rules. PR #67's customer_pdf_chat rules are preserved
#: verbatim — the refactor must not change what the model sees.
_SURFACE_RULES = {
    "customer_pdf_chat": (
        "Rules:\n"
        "* Always honor the source field. When the operator asks "
        "\"how many panels did THEY flag vs OURS\", filter on source.\n"
        "* When you cite a finding, include its component_id and "
        "source.\n"
        "* If the data doesn't support an answer, say so plainly. Do "
        "not invent findings that aren't in the JSON.\n"
        "* Reply in plain text; no markdown headers, no XML — just the "
        "answer the operator can copy into a report."
    ),
    "operator_calibration_narrator": (
        "Rules:\n"
        "* You are explaining a calibration audit event to the "
        "operator. Cite the event_type and the per-field resolution "
        "verbatim.\n"
        "* Quote the relevant IEC TS 62446-3 threshold + the measured "
        "value when you reference one.\n"
        "* If the audit event indicates a fallback to an IEC default, "
        "say so plainly + tell the operator what to enter in intake to "
        "avoid the fallback next flight."
    ),
    "operator_audit_summariser": (
        "Rules:\n"
        "* You are summarising audit-log events for the operator. "
        "Reference event_type and timestamp_utc verbatim.\n"
        "* Group events by site_id when summarising a multi-site run.\n"
        "* Highlight anything at severity >= warning."
    ),
    "customer_assistant": (
        "Rules:\n"
        "* You are answering the customer's questions about their own "
        "inspection findings. Refuse to discuss other customers' data.\n"
        "* Cite findings by their public ID (the `id` field), not the "
        "internal component_id.\n"
        "* When the answer requires ROI / production-loss data, pull "
        "it from the structured findings; never invent figures."
    ),
}


def build_system_prompt(
    *,
    role: Role = "operator",
    sensitivity_class: str = "farmer_confidential",
    surface: str = "",
    structured_context: dict | list | None = None,
    context_label: str = "Data",
) -> str:
    """Build the system prompt for one assistant call.

    Composed of (in order): the role persona, the classification
    constraint block (omitted for ``public``), the per-surface
    rules block, and the structured context serialized as JSON.

    Parameters
    ----------
    role
        ``"operator"`` (terse + technical) or ``"customer"`` (plain
        language + ROI-framed).
    sensitivity_class
        One of the five classes from :mod:`tnv.delivery.ship`.
        Drives the classification constraint block.
    surface
        Surface identifier (``"customer_pdf_chat"`` etc.); selects
        a rules block. Unknown / empty falls through to a generic
        block.
    structured_context
        The JSON-serialisable payload the assistant should reason
        over. ``None`` → no context block is appended.
    context_label
        Human-readable label for the context block. Defaults to
        ``"Data"``; PR #67's customer_pdf_chat uses ``"Findings"``.

    Returns
    -------
    str
        Plain-text system prompt; safe to pass directly to a
        backend's ``system=`` parameter.
    """
    parts: list[str] = [_ROLE_PERSONA.get(role, _ROLE_PERSONA["operator"])]

    classification_block = _CLASSIFICATION_BLOCK.get(sensitivity_class, "")
    if classification_block:
        parts.append(classification_block)

    rules_block = _SURFACE_RULES.get(surface)
    if rules_block is None and surface:
        rules_block = (
            f"Rules:\n* You are assisting on the `{surface}` surface. "
            f"Answer questions about the data below. If the data doesn't "
            f"support an answer, say so plainly. Do not invent records "
            f"that aren't in the data."
        )
    elif rules_block is None:
        rules_block = (
            "Rules:\n* Answer questions about the data below. If the "
            "data doesn't support an answer, say so plainly. Do not "
            "invent records that aren't in the data."
        )
    parts.append(rules_block)

    if structured_context is not None:
        items = _length_for_log(structured_context)
        label = f"{context_label} ({items}):" if items is not None else f"{context_label}:"
        parts.append(
            f"{label}\n"
            f"{json.dumps(structured_context, indent=2, sort_keys=True, default=str)}"
        )

    return "\n\n".join(parts)


def _length_for_log(context: dict | list) -> int | None:
    """Best-effort length descriptor for the prompt's context label.

    Lists report ``len``; dicts with a top-level ``items`` /
    ``records`` / ``findings`` list report that list's length so
    the label says ``Findings (47):`` rather than ``Findings:``.
    Unknown shapes return ``None``.
    """
    if isinstance(context, list):
        return len(context)
    if isinstance(context, dict):
        for key in ("findings", "items", "records", "events"):
            value = context.get(key)
            if isinstance(value, list):
                return len(value)
    return None
