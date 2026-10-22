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
- recategorise_tool records a confirmed verdict in
  review_queue/adjudications.json and re-runs the analysis overlay;
  unknown_class / not_found / file_missing / overlay-failed status
  codes flow through; the change survives the next analyze run.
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


_SITE_TOML = """
[site]
name        = "Synthetic"
short_id    = "acme-x"
capacity_mw = 100
location    = "TX"
[customer]
slug      = ""
name      = "Test Customer"
logo_path = ""
[flight]
date              = "2026-05-30"
pilot             = "A. Pilot"
pilot_credential  = "Part 107"
aircraft          = "M3T"
altitude_m_agl    = 40
thermal_gsd_cm    = 4.7
overlap           = "80 / 80"
photogrammetry    = "DJI Terra"
[loss_model]
module_w_dc                  = 405.0
specific_yield_kwh_per_kw    = 1600.0
tariff_usd_per_kwh           = 0.045
performance_ratio            = 0.85
[acquisition]
irradiance_w_per_m2     = 750
wind_avg_m_per_s        = 3.0
wind_gust_m_per_s       = 6.0
reflected_temp_c        = 12
[pre_flight_gate]
bypass        = true
bypass_reason = "synthetic test fixture; no flight conducted"
"""


def _analysed_site(tmp_path: Path) -> Path:
    """A site `tnv.analyze` can run: raw anomalies + site.toml; anomalies.json
    is what a first run writes (the detector's own classes)."""
    from tnv.analyze import run

    site = tmp_path / "sites" / "acme-x"
    (site / "analysis").mkdir(parents=True)
    (site / "site.toml").write_text(_SITE_TOML, encoding="utf-8")
    (site / "analysis" / "raw_anomalies.json").write_text(json.dumps([
        {"id": "A-001", "lat": 31.97582, "lon": -102.07731, "delta_t_c": 4.72,
         "module_id": "MOD-08", "inverter_id": "INV-03", "string_id": "STR-12",
         "pattern_hints": ["sub_threshold_warm_cell"]},
        {"id": "A-002", "lat": 31.97600, "lon": -102.07750, "delta_t_c": 12.0,
         "module_id": "MOD-09", "inverter_id": "INV-03", "string_id": "STR-13",
         "pattern_hints": ["single_cell"]},
    ]), encoding="utf-8")
    run(site)
    return site


def _record(site: Path, anomaly_id: str) -> dict:
    rows = json.loads((site / "analysis" / "anomalies.json").read_text(encoding="utf-8"))
    return next(r for r in rows if r["id"] == anomaly_id)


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
    assert not (site_dir / "review_queue" / "adjudications.json").exists()


def test_recategorise_refuses_a_class_that_is_not_configured(tmp_path):
    """The label, action and derate come from the class config; a slug the
    config does not know would re-class to nothing. Nothing is written."""
    site_dir = tmp_path / "sites" / "acme-x"
    _write_anomalies(site_dir, [{"id": "A-001", "class_slug": "string_outage"}])
    result = recategorise_tool(
        str(site_dir), anomaly_id="A-001", new_class_slug="hot_thing",
    )
    assert result["status"] == "unknown_class"
    assert result["wrote_file"] is False
    assert not (site_dir / "review_queue" / "adjudications.json").exists()


def test_recategorise_records_a_verdict_and_the_overlay_rebuilds_the_record(tmp_path):
    """The re-class is a confirmed adjudication, applied by the one re-class
    path: the record carries the config label, the verified action (4.72 K
    is below the 15 K diode floor), class_source = inspector and the model's
    class on model_class_slug; severity is NOT moved; the other anomaly and
    the other anomaly's verdict are untouched."""
    from tnv.review_queue import load_adjudications, save_adjudications

    site = _analysed_site(tmp_path)
    before = _record(site, "A-001")
    assert before["class_slug"] == "warm_cell_monitor" and before["class_source"] == "model"
    other_before = _record(site, "A-002")
    save_adjudications(site, {"A-002": {"verdict": "unsure", "notes": "glare?"}})

    result = recategorise_tool(
        str(site), anomaly_id="A-001", new_class_slug="bypass_diode",
        note="substring-shaped band",
    )
    assert result["status"] == "ok", result
    assert result["wrote_file"] is True and result["overlay_applied"] is True
    assert result["old_class_slug"] == "warm_cell_monitor"
    assert result["recommended_action"] == (
        "Verify on site; if confirmed: replace module; check for shorted diode and substring damage")

    verdicts = load_adjudications(site)
    v = verdicts["A-001"]
    assert v["verdict"] == "confirmed" and v["verdict_class"] == "bypass_diode"
    assert v["notes"].startswith("assistant re-class (classify.recategorise), operator-approved")
    assert v["notes"].endswith(": substring-shaped band")
    assert v["actor"].startswith("operator:")
    assert v["decided_at_utc"] and "keyed_at_utc" not in v, (
        "nobody pressed a key: keyed_at_utc is the panel's field and the "
        "throughput measurement reads every one as a keypress")
    assert verdicts["A-002"]["verdict"] == "unsure" and verdicts["A-002"]["notes"] == "glare?"

    after = _record(site, "A-001")
    assert after["class_slug"] == "bypass_diode"
    assert after["class_name"] == "Bypass-diode activated (substring)"
    assert after["recommended_action"] == result["recommended_action"]
    assert after["class_source"] == "inspector"
    assert after["model_class_slug"] == "warm_cell_monitor"
    assert after["severity"] == before["severity"], "a verdict never moves severity"
    assert after["confidence"] is None
    assert _record(site, "A-002")["class_slug"] == other_before["class_slug"]


def test_recategorise_survives_the_next_process_run(tmp_path):
    """The whole point: anomalies.json is rebuilt by every analyze run, so
    an in-place edit was wiped; a verdict is what the run reads."""
    from tnv.analyze import run

    from tnv.ai.tools.classify import ASSISTANT_NOTE_PREFIX
    from tnv.review_queue import load_adjudications

    site = _analysed_site(tmp_path)
    recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode")
    run(site)
    assert _record(site, "A-001")["class_slug"] == "bypass_diode"
    # No note given: the marker alone, not "…: None".
    assert load_adjudications(site)["A-001"]["notes"] == ASSISTANT_NOTE_PREFIX


def test_recategorise_over_an_existing_verdict_replaces_its_keypress_and_records_what_it_replaced(tmp_path):
    """The old keypress facts describe the OLD decision (a stale shown_at
    beside a fresh keyed_at reads as an hours-long span); the old verdict
    and its reason are not silently gone."""
    from tnv.review_queue import load_adjudications, save_adjudications

    site = _analysed_site(tmp_path)
    save_adjudications(site, {"A-001": {
        "verdict": "rejected", "rejection_reason": "glare", "notes": "sun on glass",
        "decided_at_utc": "2026-10-01T10:00:00+00:00",
        "keyed_at_utc": "2026-10-01T10:00:00+00:00", "shown_at_utc": "2026-10-01T09:59:00+00:00",
        "on_screen_s": 3.0, "on_item_since_key_s": 2.5, "actor": "operator:x"}})

    result = recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode",
                               note="substring band")
    assert result["status"] == "ok"
    v = load_adjudications(site)["A-001"]
    assert v["verdict"] == "confirmed" and v["verdict_class"] == "bypass_diode"
    assert v["actor"].startswith("operator:")
    assert v["decided_at_utc"] > "2026-10-02", "a prior decided_at passed back would date this decision to the old one"
    for stale in ("keyed_at_utc", "shown_at_utc", "on_screen_s", "on_item_since_key_s", "rejection_reason"):
        assert stale not in v, stale
    assert v["superseded_verdict"] == "rejected"
    assert v["notes"].endswith(": substring band (previously: sun on glass)")
    assert _record(site, "A-001")["class_slug"] == "bypass_diode"


def test_recategorise_when_the_verdict_cannot_be_written_changes_nothing(tmp_path, monkeypatch):
    import tnv.analyze
    import tnv.review_queue

    site = _analysed_site(tmp_path)
    before = (site / "analysis" / "anomalies.json").read_bytes()

    def _boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(tnv.review_queue, "save_adjudications", _boom)
    ran = []
    monkeypatch.setattr(tnv.analyze, "run", lambda s: ran.append(s))

    result = recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode")
    assert result["status"] == "verdict_write_failed"
    assert result["wrote_file"] is False and result["overlay_applied"] is False
    assert result["old_class_slug"] == "warm_cell_monitor"
    assert ran == [], "the overlay must not run on a verdict that was not saved"
    assert (site / "analysis" / "anomalies.json").read_bytes() == before
    assert not (site / "review_queue" / "adjudications.json").exists()


def test_recategorise_above_the_floor_carries_the_plain_work_order(tmp_path):
    site = _analysed_site(tmp_path)
    result = recategorise_tool(str(site), anomaly_id="A-002", new_class_slug="multi_cell_hotspot")
    assert result["status"] == "ok"
    assert result["recommended_action"] == "Replace module within next O&M window"   # 12 K ≥ 10 K floor


def test_recategorise_when_the_overlay_cannot_run_says_so(tmp_path):
    """No raw_anomalies.json: the verdict is recorded (the next Process run
    applies it) but the status is NOT ok — the record the deliverables read
    is still the old one, and the model must not tell the operator it is
    done."""
    from tnv.review_queue import load_adjudications

    site_dir = tmp_path / "sites" / "acme-x"
    _write_anomalies(site_dir, [{"id": "A-001", "class_slug": "string_outage"}])
    result = recategorise_tool(
        str(site_dir), anomaly_id="A-001", new_class_slug="bypass_diode",
    )
    assert result["status"] == "verdict_recorded_overlay_failed"
    assert result["wrote_file"] is True and result["overlay_applied"] is False
    assert result["overlay_error"] and result["recommended_action"] is None
    assert load_adjudications(site_dir)["A-001"]["verdict_class"] == "bypass_diode"
    # The record itself is untouched: the tool no longer edits it in place.
    rows = json.loads((site_dir / "analysis" / "anomalies.json").read_text(encoding="utf-8"))
    assert rows[0]["class_slug"] == "string_outage"


def test_recategorise_audit_summary_carries_the_overlay_outcome():
    from tnv.ai.tools.classify import _summarise_recategorise

    s = _summarise_recategorise({"status": "verdict_recorded_overlay_failed", "anomaly_id": "A-1",
                                 "old_class_slug": "pid", "new_class_slug": "bypass_diode",
                                 "wrote_file": True, "overlay_applied": False, "site_id": "x",
                                 "overlay_error": "PreflightGateError: blocked",
                                 "recommended_action": "not in the summary"})
    assert s == {"status": "verdict_recorded_overlay_failed", "anomaly_id": "A-1",
                 "old_class_slug": "pid", "new_class_slug": "bypass_diode",
                 "wrote_file": True, "overlay_applied": False, "site_id": "x",
                 "overlay_error": "PreflightGateError: blocked"}


def test_recategorise_refuses_to_replace_an_unreadable_adjudications_file(tmp_path):
    """load_adjudications answers {} for a corrupt file as for a missing one;
    writing would atomically REPLACE every prior verdict with this one."""
    site = _analysed_site(tmp_path)
    f = site / "review_queue" / "adjudications.json"
    f.parent.mkdir(exist_ok=True)
    corrupt = b"\xef\xbb\xbf" + json.dumps({"schema_version": 1, "adjudications": {
        "A-002": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"}}}).encode()
    f.write_bytes(corrupt)                                     # a BOM: a PowerShell round-trip
    result = recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode")
    assert result["status"] == "adjudications_unreadable"
    assert result["wrote_file"] is False and result["overlay_applied"] is False
    assert f.read_bytes() == corrupt, "the operator's file is left for hand recovery"
    assert _record(site, "A-001")["class_slug"] == "warm_cell_monitor"


def test_recategorise_on_a_stale_anomalies_json_says_the_verdict_joined_nothing(tmp_path):
    """Detect re-ran (ids are per run) but analyze did not: the id the tool
    finds in anomalies.json is in no current raw anomaly. The run completes,
    the verdict matches nothing, and ok would be a lie."""
    from tnv.review_queue import load_adjudications

    site = _analysed_site(tmp_path)
    raw_path = site / "analysis" / "raw_anomalies.json"
    raws = json.loads(raw_path.read_text(encoding="utf-8"))
    raws[0]["id"] = "A-001-NEW"
    raw_path.write_text(json.dumps(raws), encoding="utf-8")

    result = recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode")
    assert result["status"] == "verdict_recorded_not_applied"
    assert result["wrote_file"] is True and result["overlay_applied"] is False
    assert result["recommended_action"] is None and "joined no record" in result["overlay_error"]
    assert load_adjudications(site)["A-001"]["verdict_class"] == "bypass_diode"
    assert _record(site, "A-001-NEW")["class_slug"] == "warm_cell_monitor"


def test_recategorise_reports_a_half_rebuilt_analysis_honestly(tmp_path, monkeypatch):
    """analyze writes anomalies.json before the summary and exports; a
    failure after that leaves the record re-classed and the rest stale.
    overlay_applied says what the record now says; the status is not ok."""
    import tnv.analyze

    site = _analysed_site(tmp_path)

    def _late_failure(*a, **k):
        raise RuntimeError("exports: disk full")
    monkeypatch.setattr(tnv.analyze, "export_all", _late_failure)

    result = recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode")
    assert result["status"] == "verdict_recorded_overlay_failed"
    assert result["overlay_error"].startswith("RuntimeError: exports")
    assert result["overlay_applied"] is True, "the record WAS rebuilt before the failure"
    assert result["recommended_action"].startswith("Verify on site")
    assert _record(site, "A-001")["class_slug"] == "bypass_diode"


def test_recategorise_refuses_a_reject_severity_class(tmp_path):
    """reflection_artifact is configured (severity Reject) but a confirm
    naming it is one the overlay refuses and WITHHOLDS the finding on;
    reported ok, the model would quote the old action for a finding that
    just left the deliverable. Nothing is written."""
    site = _analysed_site(tmp_path)
    result = recategorise_tool(str(site), anomaly_id="A-002", new_class_slug="reflection_artifact")
    assert result["status"] == "reject_class_is_not_a_verdict"
    assert result["wrote_file"] is False
    assert not (site / "review_queue" / "adjudications.json").exists()
    assert _record(site, "A-002")["withheld_from_deliverable"] is False


def test_recategorise_is_not_a_keypress_to_the_throughput_measurement(tmp_path):
    """An assistant re-class must not become adjudication labour."""
    from tnv.adjudication_throughput import timed_keypresses
    from tnv.review_queue import load_adjudications

    site = _analysed_site(tmp_path)
    recategorise_tool(str(site), anomaly_id="A-001", new_class_slug="bypass_diode")
    assert timed_keypresses(load_adjudications(site))["keypresses"] == []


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
