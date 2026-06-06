"""Tests for tnv.ai.tools.audit — PR δ''.2 of the adaptive-assistant arc.

Coverage:
- hash_tool_inputs is deterministic + sensitive to changes (SHA-256
  property).
- default_summary returns metadata-only (keys + counts; no values).
- emit_tool_call writes event #34 with the full payload contract.
- emit_tool_call is best-effort — never raises even on unwritable
  site_dir (matches the posture every other audit-emit helper
  follows).
- Drift guard: ai_assistance.tool_call in KNOWN_EVENT_TYPES.
"""
from __future__ import annotations

import json
from pathlib import Path

from tnv.ai.tools.audit import (
    AI_ASSISTANCE_TOOL_CALL,
    default_summary,
    emit_tool_call,
    hash_tool_inputs,
)


# --------------------------------------------------------------------------- #
# hash_tool_inputs                                                             #
# --------------------------------------------------------------------------- #


def test_hash_tool_inputs_deterministic():
    """Same inputs → same hash. SHA-256 over canonical JSON."""
    inputs = {"site_dir": "/sites/acme", "event_type": "pipeline.run_started"}
    assert hash_tool_inputs(inputs) == hash_tool_inputs(inputs)


def test_hash_tool_inputs_sort_keys_invariant():
    """Different key order → same hash (sort_keys=True semantics)."""
    a = {"a": 1, "b": 2, "c": 3}
    b = {"c": 3, "a": 1, "b": 2}
    assert hash_tool_inputs(a) == hash_tool_inputs(b)


def test_hash_tool_inputs_sensitive_to_value_change():
    a = {"site_dir": "/sites/acme"}
    b = {"site_dir": "/sites/other"}
    assert hash_tool_inputs(a) != hash_tool_inputs(b)


def test_hash_tool_inputs_returns_sha256_hex():
    """SHA-256 is 64 hex chars."""
    out = hash_tool_inputs({"x": 1})
    assert len(out) == 64
    assert all(c in "0123456789abcdef" for c in out)


# --------------------------------------------------------------------------- #
# default_summary                                                              #
# --------------------------------------------------------------------------- #


def test_default_summary_metadata_only_for_dict_outputs():
    outputs = {
        "events": [
            {"event_type": "SECRET_EVENT_A"},
            {"event_type": "SECRET_EVENT_B"},
        ],
        "event_count": 2,
        "site_id": "SECRET_SITE_ID",
    }
    summary = default_summary(outputs)
    assert summary["keys"] == ["event_count", "events", "site_id"]
    assert summary["events_count"] == 2
    # Values themselves NEVER appear in the summary — only metadata
    # (counts + key names). The default summariser intentionally
    # discards content; per-tool summarise_output callables surface
    # whatever specific metadata that tool's audit trail wants.
    rendered = str(summary)
    assert "SECRET_EVENT_A" not in rendered
    assert "SECRET_EVENT_B" not in rendered
    assert "SECRET_SITE_ID" not in rendered


def test_default_summary_handles_non_dict_output():
    """Defensive: a tool returning a non-dict still gets a
    metadata-only summary (no full payload leakage)."""
    summary = default_summary("hello")  # type: ignore[arg-type]
    assert summary == {"output_type": "str"}


# --------------------------------------------------------------------------- #
# emit_tool_call                                                               #
# --------------------------------------------------------------------------- #


def _read_audit_events(site_dir: Path) -> list[dict]:
    path = site_dir / "analysis" / "audit_log.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_emit_tool_call_writes_event_34(tmp_path):
    emit_tool_call(
        site_dir=tmp_path,
        tenant_id="acme",
        site_id="block-a-2026-06-06",
        mission_id="m1",
        domain="solar",
        actor="test",
        tool_name="audit_log.read_events",
        tool_inputs={"site_dir": "/sites/acme", "event_type": "pipeline.run_started"},
        tool_outputs_summary={"event_count": 2, "event_types": ["pipeline.run_started"]},
        latency_ms=45.0,
        surface="operator_calibration_narrator",
        role="operator",
        sensitivity_class="farmer_confidential",
        side_effects=False,
        approved_by_operator=True,
    )
    events = _read_audit_events(tmp_path)
    calls = [e for e in events if e["event_type"] == AI_ASSISTANCE_TOOL_CALL]
    assert len(calls) == 1
    details = calls[0]["details"]
    assert details["tool_name"] == "audit_log.read_events"
    assert len(details["tool_inputs_hash"]) == 64  # SHA-256 hex
    assert details["tool_outputs_summary"] == {
        "event_count": 2, "event_types": ["pipeline.run_started"],
    }
    assert details["latency_ms"] == 45.0
    assert details["surface"] == "operator_calibration_narrator"
    assert details["role"] == "operator"
    assert details["sensitivity_class"] == "farmer_confidential"
    assert details["side_effects"] is False
    assert details["approved_by_operator"] is True


def test_emit_tool_call_side_effect_with_approval(tmp_path):
    emit_tool_call(
        site_dir=tmp_path,
        tenant_id="acme",
        site_id="",
        mission_id="",
        tool_name="classify.recategorise",
        tool_inputs={"site_dir": "/sites/x", "anomaly_id": "A-001",
                     "new_class_slug": "bypass_diode"},
        tool_outputs_summary={"status": "ok", "wrote_file": True,
                              "old_class_slug": "string_outage"},
        latency_ms=12.0,
        surface="operator_calibration_narrator",
        role="operator",
        sensitivity_class="farmer_confidential",
        side_effects=True,
        approved_by_operator=True,
    )
    events = _read_audit_events(tmp_path)
    calls = [e for e in events if e["event_type"] == AI_ASSISTANCE_TOOL_CALL]
    assert calls[0]["details"]["side_effects"] is True
    assert calls[0]["details"]["approved_by_operator"] is True


def test_emit_tool_call_records_bypassed_approval(tmp_path):
    """Defensive: emit captures the bypassed-approval case so
    compliance can detect it."""
    emit_tool_call(
        site_dir=tmp_path,
        tenant_id="acme",
        site_id="",
        mission_id="",
        tool_name="classify.recategorise",
        tool_inputs={"site_dir": "/sites/x", "anomaly_id": "A-001",
                     "new_class_slug": "bypass_diode"},
        tool_outputs_summary={"status": "ok", "wrote_file": True},
        latency_ms=12.0,
        surface="operator_calibration_narrator",
        role="operator",
        sensitivity_class="farmer_confidential",
        side_effects=True,
        approved_by_operator=False,
    )
    events = _read_audit_events(tmp_path)
    assert events[0]["details"]["approved_by_operator"] is False


def test_emit_tool_call_never_raises_on_unwritable_site_dir(tmp_path):
    """Best-effort: a write failure must not propagate."""
    file_blocking_path = tmp_path / "blocking_file"
    file_blocking_path.write_text("x", encoding="utf-8")
    # Calling with a file path (not a dir) means mkdir of analysis/
    # under it will fail.
    emit_tool_call(
        site_dir=file_blocking_path,
        tenant_id="x", site_id="", mission_id="",
        tool_name="audit_log.read_events",
        tool_inputs={},
        tool_outputs_summary={},
        latency_ms=None,
        surface="x", role="operator",
        sensitivity_class="public",
        side_effects=False, approved_by_operator=True,
    )


def test_emit_tool_call_metadata_only_contract(tmp_path):
    """The event #34 payload contract is metadata-only. The emit
    helper accepts only the documented fields; the full tool
    inputs + outputs NEVER appear in the audit event.
    """
    secret_input = {"sensitive_value": "BCSI-network-topology-data"}
    emit_tool_call(
        site_dir=tmp_path,
        tenant_id="acme", site_id="", mission_id="",
        tool_name="audit_log.read_events",
        tool_inputs=secret_input,
        # The summary is what compliance sees; full inputs go through
        # the hash only.
        tool_outputs_summary={"event_count": 0},
        latency_ms=10.0,
        surface="x", role="operator",
        sensitivity_class="farmer_confidential",
        side_effects=False, approved_by_operator=True,
    )
    events = _read_audit_events(tmp_path)
    serialised = json.dumps(events[0])
    # Sensitive value must NOT appear in the event payload.
    assert "BCSI-network-topology-data" not in serialised
    # The hash IS there (deterministic; compliance can recompute).
    assert events[0]["details"]["tool_inputs_hash"] == hash_tool_inputs(secret_input)
