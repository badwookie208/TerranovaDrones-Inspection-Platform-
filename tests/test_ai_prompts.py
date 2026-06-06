"""Tests for tnv.ai.prompts — PR α'' of the adaptive-assistant arc.

Coverage:
- Role branches: operator (terse + technical) vs customer (plain
  language + ROI-framed). Persona block selected correctly.
- Classification block selected per sensitivity_class; public
  emits no block; BCSI / CEII / pseudonymised get the right
  refusal language.
- Per-surface rules block selected per surface; unknown surface
  falls through to a generic block.
- structured_context appended as JSON with the right label +
  cardinality descriptor (Findings (47) / Data (12) / Data:).
- Order is stable: persona / classification / rules / context.
"""
from __future__ import annotations

import json

import pytest

from tnv.ai.prompts import build_system_prompt


def test_operator_persona_terse_and_technical():
    prompt = build_system_prompt(role="operator")
    assert "terse" in prompt.lower() or "technical" in prompt.lower()


def test_customer_persona_plain_language():
    prompt = build_system_prompt(role="customer")
    assert "plain language" in prompt.lower() or "business outcome" in prompt.lower()


def test_public_class_emits_no_classification_block():
    prompt = build_system_prompt(role="operator", sensitivity_class="public")
    # No "classified" / "BCSI" / "CEII" reminder lines should appear.
    assert "BCSI" not in prompt
    assert "CEII" not in prompt
    assert "Do not summarise" not in prompt


def test_farmer_confidential_class_documents_confidentiality():
    prompt = build_system_prompt(role="operator", sensitivity_class="farmer_confidential")
    assert "confidential" in prompt.lower()


def test_bcsi_class_refuses_classified_echo():
    prompt = build_system_prompt(role="operator", sensitivity_class="BCSI")
    assert "BCSI" in prompt
    assert "NERC CIP" in prompt
    assert "refuse" in prompt.lower()


def test_ceii_class_refuses_classified_echo():
    prompt = build_system_prompt(role="operator", sensitivity_class="CEII")
    assert "CEII" in prompt


def test_pseudonymised_class_refuses_reidentification():
    prompt = build_system_prompt(role="operator", sensitivity_class="pseudonymised")
    assert "pseudonymised" in prompt.lower()
    assert "re-identify" in prompt.lower()


def test_customer_pdf_chat_surface_preserves_pr_67_rules():
    """Refactor MUST NOT change what the model sees on the PR #67
    surface; the customer_pdf_chat rules block is preserved verbatim."""
    prompt = build_system_prompt(surface="customer_pdf_chat")
    assert "honor the source field" in prompt.lower()
    assert "do not invent findings" in prompt.lower()
    assert "component_id" in prompt


def test_operator_calibration_narrator_surface_has_iec_rules():
    """PR β'' target surface — rules block references IEC TS 62446-3."""
    prompt = build_system_prompt(surface="operator_calibration_narrator")
    assert "IEC TS 62446-3" in prompt or "iec" in prompt.lower()


def test_unknown_surface_falls_through_to_generic_block():
    """Forward-compat — new surfaces work with the generic block
    until a specific rules block is added."""
    prompt = build_system_prompt(surface="brand_new_surface_2027")
    assert "brand_new_surface_2027" in prompt
    assert "do not invent" in prompt.lower()


def test_empty_surface_falls_through_to_generic_block():
    prompt = build_system_prompt(surface="")
    assert "do not invent" in prompt.lower()


def test_structured_context_appended_as_json():
    payload = [{"id": 1, "value": "a"}, {"id": 2, "value": "b"}]
    prompt = build_system_prompt(
        structured_context=payload, context_label="Findings"
    )
    assert "Findings (2):" in prompt
    # Locate the JSON tail + parse to confirm it round-trips.
    _, _, json_part = prompt.partition("Findings (2):\n")
    assert json.loads(json_part) == [{"id": 1, "value": "a"}, {"id": 2, "value": "b"}]


def test_structured_context_dict_with_findings_list_gets_count_label():
    payload = {"findings": [{"id": 1}, {"id": 2}, {"id": 3}]}
    prompt = build_system_prompt(structured_context=payload)
    assert "Data (3):" in prompt


def test_structured_context_dict_without_list_uses_bare_label():
    """Shapes the count-extractor can't read fall through to a bare
    label — better than guessing wrong."""
    payload = {"alpha": 1, "beta": 2}
    prompt = build_system_prompt(structured_context=payload)
    assert "Data:" in prompt
    assert "Data (" not in prompt


def test_no_context_skips_context_block():
    prompt = build_system_prompt(structured_context=None)
    assert "Findings (" not in prompt
    assert "Data (" not in prompt


def test_prompt_ordering_is_stable():
    """Persona / classification / rules / context must appear in
    that order so readers (operators debugging a prompt) can find
    each block in a predictable place."""
    prompt = build_system_prompt(
        role="operator",
        sensitivity_class="BCSI",
        surface="operator_calibration_narrator",
        structured_context=[{"id": 1}],
    )
    persona_idx = prompt.find("terse")
    classification_idx = prompt.find("BCSI")
    rules_idx = prompt.find("calibration audit event")
    context_idx = prompt.find('"id": 1')
    assert -1 < persona_idx < classification_idx < rules_idx < context_idx
