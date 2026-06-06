"""Tests for tnv.ai.tools — PR δ''.2 of the adaptive-assistant arc.

Coverage:
- ToolDef shape (frozen; is_allowed_for filter).
- TOOLS_BY_NAME registry carries the three initial tools.
- filter_tools_for_sensitivity respects per-tool allow-lists:
  - read_events_tool available across all five classes.
  - compute_rollup_tool + recategorise_tool: public + farmer_confidential only.
- read_events_tool wraps tnv.audit_log.read_events correctly
  (windowing; event_type filter; limit cap; most-recent first).
- compute_rollup_tool walks customers' sites + aggregates summary
  totals; returns zero-rollup on missing/empty repos; skips sites
  whose customer slug doesn't match.
- recategorise_tool rewrites anomalies.json with the new
  class_slug + optional class_name + optional severity; not_found
  / file_missing / write_failed status codes flow through.
- Tool input schemas are JSON Schema dicts with the expected
  required fields (drift guards for the Anthropic SDK API shape).
- ai_assistance.tool_call event (#34) registered.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from tnv.ai.tools import (
    COMPUTE_ROLLUP_TOOL,
    COMPUTE_ROLLUP_TOOL_NAME,
    READ_EVENTS_TOOL,
    READ_EVENTS_TOOL_NAME,
    RECATEGORISE_TOOL,
    RECATEGORISE_TOOL_NAME,
    TOOLS_BY_NAME,
    ToolDef,
    compute_rollup_tool,
    filter_tools_for_sensitivity,
    read_events_tool,
    recategorise_tool,
)
from tnv.audit_log import emit as audit_emit


# --------------------------------------------------------------------------- #
# ToolDef + registry                                                           #
# --------------------------------------------------------------------------- #


def test_tool_def_is_frozen():
    """Frozen dataclass — callers can't mutate a registered tool
    post-load (audit integrity invariant)."""
    with pytest.raises(Exception):
        READ_EVENTS_TOOL.name = "tampered"  # type: ignore[misc]


def test_tools_by_name_registry_carries_three_initial_tools():
    assert set(TOOLS_BY_NAME.keys()) == {
        "audit_log.read_events",
        "dashboard.compute_rollup",
        "classify.recategorise",
    }


def test_tool_def_is_allowed_for_filter():
    """ToolDef.is_allowed_for honours the allow-list."""
    assert READ_EVENTS_TOOL.is_allowed_for("BCSI") is True
    assert COMPUTE_ROLLUP_TOOL.is_allowed_for("BCSI") is False
    assert COMPUTE_ROLLUP_TOOL.is_allowed_for("farmer_confidential") is True
    assert RECATEGORISE_TOOL.is_allowed_for("farmer_confidential") is True
    assert RECATEGORISE_TOOL.is_allowed_for("BCSI") is False


def test_filter_tools_for_sensitivity_bcsi_only_read_events():
    """BCSI / CEII / pseudonymised: only the read-only audit tool."""
    for sensitivity in ("BCSI", "CEII", "pseudonymised"):
        tools = filter_tools_for_sensitivity(sensitivity)
        assert [t.name for t in tools] == [READ_EVENTS_TOOL_NAME]


def test_filter_tools_for_sensitivity_farmer_confidential_all_three():
    tools = filter_tools_for_sensitivity("farmer_confidential")
    assert [t.name for t in tools] == [
        READ_EVENTS_TOOL_NAME,
        COMPUTE_ROLLUP_TOOL_NAME,
        RECATEGORISE_TOOL_NAME,
    ]


def test_filter_tools_for_sensitivity_unknown_returns_empty():
    """Unknown class falls through to empty — fail-closed."""
    assert filter_tools_for_sensitivity("not_a_real_class") == []


# --------------------------------------------------------------------------- #
# Input schema drift guards (Anthropic SDK shape)                              #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("tool", [READ_EVENTS_TOOL, COMPUTE_ROLLUP_TOOL, RECATEGORISE_TOOL])
def test_input_schema_is_json_schema_object(tool):
    """Anthropic SDK requires input_schema to be a JSON Schema
    object with a 'type' field. Drift guards catch a future schema
    refactor that breaks the SDK contract."""
    assert tool.input_schema["type"] == "object"
    assert "properties" in tool.input_schema
    assert "required" in tool.input_schema


def test_read_events_tool_required_fields():
    assert READ_EVENTS_TOOL.input_schema["required"] == ["site_dir"]


def test_compute_rollup_tool_required_fields():
    assert set(COMPUTE_ROLLUP_TOOL.input_schema["required"]) == {"repo_root", "customer_slug"}


def test_recategorise_tool_required_fields():
    assert set(RECATEGORISE_TOOL.input_schema["required"]) == {
        "site_dir", "anomaly_id", "new_class_slug",
    }


def test_side_effects_flag_only_on_recategorise():
    assert READ_EVENTS_TOOL.side_effects is False
    assert COMPUTE_ROLLUP_TOOL.side_effects is False
    assert RECATEGORISE_TOOL.side_effects is True


# --------------------------------------------------------------------------- #
# read_events_tool                                                             #
# --------------------------------------------------------------------------- #


def _emit_event(site_dir: Path, *, event_type: str, severity: str = "info") -> None:
    audit_emit(
        site_dir=site_dir, event_type=event_type, severity=severity,
        tenant_id="acme", site_id=site_dir.name, mission_id="",
        domain="solar", actor="test",
    )


def test_read_events_tool_returns_empty_when_no_audit_log(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    site_dir.mkdir(parents=True)
    result = read_events_tool(str(site_dir))
    assert result["events"] == []
    assert result["event_count"] == 0
    assert result["site_id"] == "acme-x"


def test_read_events_tool_surfaces_events_most_recent_first(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    site_dir.mkdir(parents=True)
    _emit_event(site_dir, event_type="pipeline.run_started")
    _emit_event(site_dir, event_type="pipeline.run_completed")
    result = read_events_tool(str(site_dir))
    assert result["event_count"] == 2
    assert result["events"][0]["event_type"] == "pipeline.run_completed"
    assert result["events"][1]["event_type"] == "pipeline.run_started"


def test_read_events_tool_filters_by_event_type(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    site_dir.mkdir(parents=True)
    _emit_event(site_dir, event_type="pipeline.run_started")
    _emit_event(site_dir, event_type="calibration.iec_validity_warning",
                severity="warning")
    result = read_events_tool(str(site_dir), event_type="calibration.iec_validity_warning")
    assert result["event_count"] == 1
    assert result["events"][0]["event_type"] == "calibration.iec_validity_warning"


def test_read_events_tool_caps_at_limit(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    site_dir.mkdir(parents=True)
    for _ in range(50):
        _emit_event(site_dir, event_type="pipeline.run_started")
    result = read_events_tool(str(site_dir), limit=5)
    assert result["event_count"] == 5


# --------------------------------------------------------------------------- #
# compute_rollup_tool                                                          #
# --------------------------------------------------------------------------- #


def _make_site(
    repo_root: Path, short_id: str, *, customer_slug: str,
    summary: dict | None = None,
) -> None:
    site_dir = repo_root / "sites" / short_id
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "site.toml").write_text(
        f'[site]\nshort_id = "{short_id}"\nname = "Test"\n'
        f'[customer]\nslug = "{customer_slug}"\n'
        f'[flight]\ndate = "2026-06-06"\n',
        encoding="utf-8",
    )
    if summary is not None:
        (site_dir / "analysis" / "summary.json").write_text(
            json.dumps(summary), encoding="utf-8"
        )


def test_compute_rollup_empty_repo_returns_zero(tmp_path):
    """No sites/ directory → zero rollup, not a crash."""
    result = compute_rollup_tool(str(tmp_path), customer_slug="acme")
    assert result["site_count"] == 0
    assert result["total_anomaly_count"] == 0
    assert result["customer_slug"] == "acme"


def test_compute_rollup_aggregates_across_matching_sites(tmp_path):
    _make_site(tmp_path, "acme-block-a-2026-01-01", customer_slug="acme",
               summary={"anomaly_count": 10, "high_severity_count": 3,
                        "affected_kw": 5.0, "p1_recoverable_annual_usd": 500.0})
    _make_site(tmp_path, "acme-block-b-2026-02-01", customer_slug="acme",
               summary={"anomaly_count": 7, "high_severity_count": 2,
                        "affected_kw": 3.5, "p1_recoverable_annual_usd": 350.0})
    result = compute_rollup_tool(str(tmp_path), customer_slug="acme")
    assert result["site_count"] == 2
    assert result["total_anomaly_count"] == 17
    assert result["total_high_severity_count"] == 5
    assert result["total_p1_recoverable_annual_usd"] == 850.0


def test_compute_rollup_skips_other_customers(tmp_path):
    _make_site(tmp_path, "acme-block-a", customer_slug="acme",
               summary={"anomaly_count": 10, "high_severity_count": 0,
                        "affected_kw": 5.0, "p1_recoverable_annual_usd": 500.0})
    _make_site(tmp_path, "other-site", customer_slug="other_customer",
               summary={"anomaly_count": 99, "high_severity_count": 99,
                        "affected_kw": 99.9, "p1_recoverable_annual_usd": 9999.0})
    result = compute_rollup_tool(str(tmp_path), customer_slug="acme")
    assert result["site_count"] == 1
    assert result["total_anomaly_count"] == 10


def test_compute_rollup_handles_missing_summary(tmp_path):
    """Site exists but has no summary.json → contributes zero to
    the rollup, doesn't crash."""
    _make_site(tmp_path, "acme-block-a", customer_slug="acme")  # No summary
    result = compute_rollup_tool(str(tmp_path), customer_slug="acme")
    assert result["site_count"] == 1
    assert result["total_anomaly_count"] == 0


# --------------------------------------------------------------------------- #
# recategorise_tool                                                            #
# --------------------------------------------------------------------------- #


def _write_anomalies(site_dir: Path, anomalies: list) -> None:
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps(anomalies), encoding="utf-8"
    )


def test_recategorise_file_missing(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    site_dir.mkdir(parents=True)
    result = recategorise_tool(
        str(site_dir), anomaly_id="A-001", new_class_slug="bypass_diode",
    )
    assert result["status"] == "file_missing"
    assert result["wrote_file"] is False


def test_recategorise_not_found(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    _write_anomalies(site_dir, [{"id": "A-002", "class_slug": "string_outage"}])
    result = recategorise_tool(
        str(site_dir), anomaly_id="A-001", new_class_slug="bypass_diode",
    )
    assert result["status"] == "not_found"
    assert result["wrote_file"] is False


def test_recategorise_rewrites_matched_anomaly(tmp_path):
    site_dir = tmp_path / "sites" / "acme-x"
    _write_anomalies(site_dir, [
        {"id": "A-001", "class_slug": "string_outage",
         "class_name": "String / combiner outage",
         "severity": "High"},
        {"id": "A-002", "class_slug": "module_outage",
         "class_name": "Module outage",
         "severity": "Medium"},
    ])
    result = recategorise_tool(
        str(site_dir), anomaly_id="A-001",
        new_class_slug="bypass_diode",
        new_class_name="Bypass diode activated",
        new_severity="Medium",
    )
    assert result["status"] == "ok"
    assert result["wrote_file"] is True
    assert result["old_class_slug"] == "string_outage"
    assert result["new_class_slug"] == "bypass_diode"

    # Verify the file was actually rewritten.
    written = json.loads(
        (site_dir / "analysis" / "anomalies.json").read_text(encoding="utf-8")
    )
    assert written[0]["class_slug"] == "bypass_diode"
    assert written[0]["class_name"] == "Bypass diode activated"
    assert written[0]["severity"] == "Medium"
    # Untouched anomaly stays untouched.
    assert written[1]["class_slug"] == "module_outage"
    assert written[1]["severity"] == "Medium"


def test_recategorise_partial_update_keeps_other_fields(tmp_path):
    """Optional new_class_name + new_severity not passed → only
    class_slug changes."""
    site_dir = tmp_path / "sites" / "acme-x"
    _write_anomalies(site_dir, [{
        "id": "A-001",
        "class_slug": "string_outage",
        "class_name": "String / combiner outage",
        "severity": "High",
        "kw_affected": 12.5,
    }])
    recategorise_tool(
        str(site_dir), anomaly_id="A-001", new_class_slug="single_cell_hotspot",
    )
    written = json.loads(
        (site_dir / "analysis" / "anomalies.json").read_text(encoding="utf-8")
    )
    assert written[0]["class_slug"] == "single_cell_hotspot"
    # Unchanged fields stay.
    assert written[0]["class_name"] == "String / combiner outage"
    assert written[0]["severity"] == "High"
    assert written[0]["kw_affected"] == 12.5


def test_recategorise_malformed_anomalies_json(tmp_path):
    """anomalies.json contains a dict instead of a list → status
    flags the malformation, no write attempted."""
    site_dir = tmp_path / "sites" / "acme-x"
    (site_dir / "analysis").mkdir(parents=True, exist_ok=True)
    (site_dir / "analysis" / "anomalies.json").write_text(
        json.dumps({"not": "a list"}), encoding="utf-8",
    )
    result = recategorise_tool(
        str(site_dir), anomaly_id="A-001", new_class_slug="bypass_diode",
    )
    assert result["status"] == "malformed_anomalies_json"
    assert result["wrote_file"] is False


# --------------------------------------------------------------------------- #
# Audit-event registration                                                     #
# --------------------------------------------------------------------------- #


def test_ai_assistance_tool_call_in_known_event_types():
    """Drift guard: event #34 must stay in the registry."""
    from tnv.audit_log import KNOWN_EVENT_TYPES
    assert "ai_assistance.tool_call" in KNOWN_EVENT_TYPES
