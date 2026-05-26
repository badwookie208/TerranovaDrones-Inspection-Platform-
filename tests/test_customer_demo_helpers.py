from __future__ import annotations

"""
Tests for the pure helper functions in frontend.customer_demo_app.

The Streamlit page itself is GUI-only and not unit-testable; the helpers
that produce demo data + augment with filterable entries + synthesize the
audit trail are pure functions and ARE tested here.
"""

import pytest

from flight_ops.targets.solar_array import (
    SolarArrayMissionSpec,
    build_solar_array_mission,
)
from flight_ops.targets.substation import (
    SubstationMissionSpec,
    build_substation_mission,
)
from frontend.customer_demo_app import (
    DEMO_MISSION_ID,
    DEMO_SITE_ID,
    DEMO_TENANT_ID,
    load_demo_detections,
    make_audit_trail_entries,
    make_demo_solar_array_spec,
    make_demo_substation_spec,
    synthesize_filterable_detections,
)
from frontend.customer_view import filter_detections_for_customer


def test_demo_solar_spec_is_valid_for_mission_builder() -> None:
    spec = make_demo_solar_array_spec()
    assert isinstance(spec, SolarArrayMissionSpec)
    mission = build_solar_array_mission(spec)
    assert mission.tenant_id == DEMO_TENANT_ID
    assert mission.site_id == DEMO_SITE_ID
    assert mission.mission_id == DEMO_MISSION_ID
    assert mission.target_asset_kind == "solar_array"
    assert len(mission.waypoints) > 0
    assert len(mission.gimbal_actions) == 1


def test_demo_substation_spec_is_valid_for_mission_builder() -> None:
    spec = make_demo_substation_spec()
    assert isinstance(spec, SubstationMissionSpec)
    mission = build_substation_mission(spec)
    assert mission.tenant_id == DEMO_TENANT_ID
    assert mission.target_asset_kind == "substation_bay"
    assert len(mission.waypoints) == 3  # 3 inspection targets
    assert len(mission.gimbal_actions) == 3


def test_demo_substation_nerc_cip_intent_is_public() -> None:
    """Demo substation defaults to public so the demo doesn't trigger the BCSI gate
    in the happy path; deliberately-BCSI entries are added by
    synthesize_filterable_detections."""
    spec = make_demo_substation_spec()
    assert spec.nerc_cip_classification_intent == "public"


def test_load_demo_detections_substation_non_empty() -> None:
    """Existing demo data should load cleanly."""
    detections = load_demo_detections("substation")
    assert isinstance(detections, list)
    assert len(detections) > 0
    assert all("tenant_id" in d for d in detections)


def test_load_demo_detections_unknown_domain_returns_empty() -> None:
    assert load_demo_detections("zzz_no_such_domain") == []


def test_synthesize_filterable_detections_adds_scaffold_and_diagnostic() -> None:
    base = [{"detection_id": "x", "tenant_id": DEMO_TENANT_ID,
             "model_version": "hotspot_unet-0.2.0-candidate"}]
    augmented = synthesize_filterable_detections("solar", base)
    assert len(augmented) > len(base)
    versions = {d.get("model_version", "") for d in augmented}
    assert any("scaffold" in v for v in versions)
    assert any("diagnostic" in v for v in versions)


def test_synthesize_filterable_detections_substation_adds_bcsi() -> None:
    base = [{"detection_id": "x", "tenant_id": DEMO_TENANT_ID,
             "model_version": "component_classifier-0.2.0-candidate",
             "nerc_cip_classification": "public"}]
    augmented = synthesize_filterable_detections("substation", base)
    nerc_values = {d.get("nerc_cip_classification") for d in augmented}
    assert "BCSI" in nerc_values


def test_synthesize_filterable_detections_solar_no_bcsi() -> None:
    """Solar detections don't have nerc_cip_classification — augmentation skips BCSI."""
    base = [{"detection_id": "x", "tenant_id": DEMO_TENANT_ID,
             "model_version": "hotspot_unet-0.2.0-candidate"}]
    augmented = synthesize_filterable_detections("solar", base)
    nerc_values = {d.get("nerc_cip_classification") for d in augmented}
    assert "BCSI" not in nerc_values


def test_synthesize_filterable_detections_cross_tenant_present() -> None:
    base = [{"detection_id": "x", "tenant_id": DEMO_TENANT_ID,
             "model_version": "hotspot_unet-0.2.0-candidate"}]
    augmented = synthesize_filterable_detections("solar", base)
    tenants = {d.get("tenant_id") for d in augmented}
    assert "different-tenant" in tenants


def test_synthesize_filterable_detections_empty_base_returns_empty() -> None:
    """Without a base to copy from, augmentation can't synthesize."""
    assert synthesize_filterable_detections("solar", []) == []


def test_customer_view_filters_synthesized_entries() -> None:
    """End-to-end: synthesized filterable detections feed into customer_view + the
    expected 4 entries get refused (scaffold, diagnostic, BCSI substation only, cross-tenant)."""
    base = [{
        "detection_id": "real-1",
        "tenant_id": DEMO_TENANT_ID,
        "model_version": "component_classifier-0.2.0-candidate",
        "nerc_cip_classification": "public",
    }]
    augmented = synthesize_filterable_detections("substation", base)
    filtered = filter_detections_for_customer(augmented, tenant_id=DEMO_TENANT_ID)
    # Only the original "real-1" passes; the 4 synthesized are all refused.
    assert len(filtered) == 1
    assert filtered[0]["detection_id"] == "real-1"


def test_make_audit_trail_entries_returns_seven_layers() -> None:
    """The audit trail covers each platform layer's involvement."""
    entries = make_audit_trail_entries("substation", DEMO_MISSION_ID, 42)
    assert len(entries) == 7
    for e in entries:
        assert "timestamp_utc" in e
        assert "actor" in e
        assert "event" in e


def test_make_audit_trail_entries_includes_detection_count() -> None:
    entries = make_audit_trail_entries("solar", "m1", 99)
    detection_events = [e for e in entries if "detections_emitted" in e["event"]]
    assert len(detection_events) == 1
    assert "99" in detection_events[0]["details"]
