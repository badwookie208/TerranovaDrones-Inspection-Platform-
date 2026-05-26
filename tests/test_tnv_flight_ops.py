from __future__ import annotations

"""
tnv/flight_ops.py publishability gate test suite.

Covers ``tnv.flight_ops.validate_mission_for_upload`` +
``tnv.flight_ops.serialize_or_raise`` per ADR-0026 + ADR-0025.

The real vendor adapters (DJI / Skydio / MAVLink) are all at -scaffold
stage, so we use synthetic stub exporters at varying stages to exercise
the gate's stage-aware behavior. The pattern mirrors how downstream
candidate/shadow/prod adapters will plug in once vendor integration
advances.
"""

import json
from datetime import datetime, timezone

import pytest

from flight_ops._version import AdapterVersion
from flight_ops.adapters.dji_msdk import DjiMsdkExporter
from flight_ops.geofence import StubLaancLookup
from flight_ops.mission import GimbalAction, Mission, Waypoint
from tnv.flight_ops import (
    CUSTOMER_DELIVERABLE_STAGES,
    PUBLISHABLE_ADAPTER_STAGES,
    SCAFFOLD_STAGE,
    FlightOpsPublishabilityResult,
    PublishabilityError,
    serialize_or_raise,
    validate_mission_for_upload,
)


# --------------------------------------------------------------------------- #
# Synthetic stub exporter at arbitrary stage
# --------------------------------------------------------------------------- #


class _StubExporter:
    """Test-only exporter satisfying the Exporter protocol at an arbitrary stage."""

    def __init__(self, stage: str, *, name: str = "stub_exporter", semver: str = "0.1.0") -> None:
        self._adapter_version = AdapterVersion(name, semver, stage)

    @property
    def adapter_version(self) -> AdapterVersion:
        return self._adapter_version

    @property
    def adapter_version_str(self) -> str:
        return str(self._adapter_version)

    def serialize(self, mission: Mission) -> str:
        return json.dumps({"mission_id": mission.mission_id, "stub": True})


# --------------------------------------------------------------------------- #
# Mission fixtures
# --------------------------------------------------------------------------- #


DENVER_SQUARE_GEOFENCE = json.dumps({
    "type": "Polygon",
    "coordinates": [
        [
            [-105.270, 40.015],
            [-105.269, 40.015],
            [-105.269, 40.016],
            [-105.270, 40.016],
            [-105.270, 40.015],
        ]
    ],
})


def _mission_inside_geofence(home_alt: float = 1620.0, alt_offset: float = 30.0) -> Mission:
    """Build a Mission with all waypoints inside DENVER_SQUARE_GEOFENCE."""
    waypoints = (
        Waypoint(index=0, lat=40.0155, lon=-105.2695, alt_m_wgs84=home_alt + alt_offset,
                 hover_seconds=0.0, heading_deg=0.0, gimbal_action_index=0),
        Waypoint(index=1, lat=40.0156, lon=-105.2696, alt_m_wgs84=home_alt + alt_offset,
                 hover_seconds=0.0, heading_deg=0.0, gimbal_action_index=0),
    )
    return Mission(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        target_asset_kind="solar_array",
        waypoints=waypoints,
        gimbal_actions=(
            GimbalAction(index=0, pitch_deg=-90.0, yaw_deg=0.0,
                         capture_mode="single_shot"),
        ),
        home_lat=40.0155,
        home_lon=-105.2695,
        home_alt_m_wgs84=home_alt,
        flight_speed_m_s=4.0,
        max_altitude_m_agl=120.0,
        rtk_required=True,
        geofence_geojson=DENVER_SQUARE_GEOFENCE,
    )


def _mission_with_outside_waypoint() -> Mission:
    """Mission with one waypoint outside the geofence."""
    waypoints = (
        Waypoint(index=0, lat=40.0155, lon=-105.2695, alt_m_wgs84=1650.0,
                 hover_seconds=0.0, heading_deg=0.0, gimbal_action_index=0),
        Waypoint(index=1, lat=40.020, lon=-105.260, alt_m_wgs84=1650.0,
                 hover_seconds=0.0, heading_deg=0.0, gimbal_action_index=0),  # OUTSIDE
    )
    return Mission(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        target_asset_kind="solar_array",
        waypoints=waypoints,
        gimbal_actions=(
            GimbalAction(index=0, pitch_deg=-90.0, yaw_deg=0.0,
                         capture_mode="single_shot"),
        ),
        home_lat=40.0155,
        home_lon=-105.2695,
        home_alt_m_wgs84=1620.0,
        flight_speed_m_s=4.0,
        max_altitude_m_agl=120.0,
        rtk_required=True,
        geofence_geojson=DENVER_SQUARE_GEOFENCE,
    )


# --------------------------------------------------------------------------- #
# Stage policy
# --------------------------------------------------------------------------- #


def test_publishable_stages_set() -> None:
    assert PUBLISHABLE_ADAPTER_STAGES == frozenset({"candidate", "shadow", "prod"})


def test_customer_deliverable_stages_set() -> None:
    assert CUSTOMER_DELIVERABLE_STAGES == frozenset({"prod"})


def test_scaffold_stage_constant() -> None:
    assert SCAFFOLD_STAGE == "scaffold"


# --------------------------------------------------------------------------- #
# Stage gate behavior
# --------------------------------------------------------------------------- #


def test_scaffold_adapter_blocked() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="scaffold")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is False
    assert result.is_customer_deliverable is False
    assert any("scaffold" in r for r in result.blocking_reasons)


def test_real_dji_msdk_adapter_blocked() -> None:
    """The real DJI MSDK adapter is at -scaffold; gate must block it."""
    mission = _mission_inside_geofence()
    exporter = DjiMsdkExporter(vendor_sdk_version="V5")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is False
    assert "dji_msdk" in result.adapter_version
    assert result.adapter_stage == "scaffold"


def test_candidate_adapter_publishable_with_warning() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="candidate")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is True
    assert result.is_customer_deliverable is False  # candidate ≠ prod
    assert any("candidate" in w for w in result.warnings)


def test_shadow_adapter_publishable_not_customer_deliverable() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="shadow")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is True
    assert result.is_customer_deliverable is False
    assert any("shadow" in w for w in result.warnings)


def test_prod_adapter_publishable_and_customer_deliverable() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is True
    assert result.is_customer_deliverable is True
    # No stage-warning at prod (no candidate/shadow caveat).
    assert all("scaffold" not in w for w in result.warnings)


def test_unknown_stage_blocked() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="wonky")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is False
    assert any("not recognized" in r for r in result.blocking_reasons)


# --------------------------------------------------------------------------- #
# Geofence + LAANC gates
# --------------------------------------------------------------------------- #


def test_geofence_violation_blocks_even_at_prod() -> None:
    mission = _mission_with_outside_waypoint()
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter)
    assert result.is_publishable is False
    assert result.is_customer_deliverable is False
    assert len(result.geofence_violations) == 1
    assert result.geofence_violations[0].waypoint_index == 1


def test_geofence_override_takes_precedence() -> None:
    mission = _mission_inside_geofence()
    # Override with a faraway polygon — all waypoints now outside.
    faraway = json.dumps({
        "type": "Polygon",
        "coordinates": [[[10.0, 50.0], [10.1, 50.0], [10.1, 50.1], [10.0, 50.1], [10.0, 50.0]]],
    })
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter, geofence_geojson_override=faraway)
    assert result.is_publishable is False
    assert len(result.geofence_violations) == 2  # both waypoints out


def test_laanc_lookup_skipped_when_none() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter, laanc_lookup=None)
    assert result.laanc_violations == ()
    # Should emit a warning that LAANC was skipped.
    assert any("LAANC" in w for w in result.warnings)


def test_laanc_violation_blocks_mission() -> None:
    # Mission with waypoint at 200 m AGL (above 400 ft = ~122 m).
    mission = _mission_inside_geofence(home_alt=1620.0, alt_offset=200.0)
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter, laanc_lookup=StubLaancLookup())
    assert result.is_publishable is False
    assert len(result.laanc_violations) >= 1
    assert any("LAANC" in r for r in result.blocking_reasons)


def test_laanc_clean_mission_publishable() -> None:
    mission = _mission_inside_geofence(home_alt=1620.0, alt_offset=50.0)  # 50 m AGL
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter, laanc_lookup=StubLaancLookup())
    assert result.is_publishable is True
    assert result.is_customer_deliverable is True
    assert result.laanc_violations == ()


def test_geofence_and_laanc_violations_both_recorded() -> None:
    mission = _mission_with_outside_waypoint()
    # Push the waypoint altitude above the LAANC ceiling too.
    waypoints = tuple(
        Waypoint(
            index=wp.index, lat=wp.lat, lon=wp.lon,
            alt_m_wgs84=wp.alt_m_wgs84 + 200.0,  # +200m
            hover_seconds=wp.hover_seconds, heading_deg=wp.heading_deg,
            gimbal_action_index=wp.gimbal_action_index,
        )
        for wp in mission.waypoints
    )
    high_mission = Mission(
        mission_id=mission.mission_id,
        tenant_id=mission.tenant_id,
        site_id=mission.site_id,
        target_asset_kind=mission.target_asset_kind,
        waypoints=waypoints,
        gimbal_actions=mission.gimbal_actions,
        home_lat=mission.home_lat,
        home_lon=mission.home_lon,
        home_alt_m_wgs84=mission.home_alt_m_wgs84,
        flight_speed_m_s=mission.flight_speed_m_s,
        max_altitude_m_agl=mission.max_altitude_m_agl,
        rtk_required=mission.rtk_required,
        geofence_geojson=mission.geofence_geojson,
    )
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(high_mission, exporter, laanc_lookup=StubLaancLookup())
    assert result.is_publishable is False
    assert len(result.geofence_violations) >= 1
    assert len(result.laanc_violations) >= 1


# --------------------------------------------------------------------------- #
# Summary + error message shape
# --------------------------------------------------------------------------- #


def test_summary_publishable_includes_verdict() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="prod")
    result = validate_mission_for_upload(mission, exporter)
    summary = result.summary()
    assert "PUBLISHABLE + CUSTOMER-DELIVERABLE" in summary


def test_summary_blocked_lists_reasons() -> None:
    mission = _mission_with_outside_waypoint()
    exporter = _StubExporter(stage="scaffold")
    result = validate_mission_for_upload(mission, exporter)
    summary = result.summary()
    assert "BLOCKED" in summary
    assert "scaffold" in summary
    assert "waypoint[1]" in summary


# --------------------------------------------------------------------------- #
# serialize_or_raise
# --------------------------------------------------------------------------- #


def test_serialize_or_raise_returns_payload_when_clean() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="prod")
    payload = serialize_or_raise(mission, exporter)
    parsed = json.loads(payload)
    assert parsed["mission_id"] == "m1"


def test_serialize_or_raise_raises_when_scaffold() -> None:
    mission = _mission_inside_geofence()
    exporter = _StubExporter(stage="scaffold")
    with pytest.raises(PublishabilityError) as exc_info:
        serialize_or_raise(mission, exporter)
    assert "BLOCKED" in str(exc_info.value)
    assert exc_info.value.result.is_publishable is False


def test_serialize_or_raise_raises_on_geofence_violation() -> None:
    mission = _mission_with_outside_waypoint()
    exporter = _StubExporter(stage="prod")
    with pytest.raises(PublishabilityError) as exc_info:
        serialize_or_raise(mission, exporter)
    assert len(exc_info.value.result.geofence_violations) == 1
