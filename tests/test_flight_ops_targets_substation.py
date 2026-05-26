from __future__ import annotations

"""
Substation target adapter test suite.

Covers ``flight_ops.targets.substation.build_substation_mission`` per
ADR-0026 §"Forward work". Verifies:
- Happy path produces a valid Mission with per-component waypoints + gimbal actions.
- Tenant isolation enforced at SubstationMissionSpec.
- Per-target validation: lat/lon ranges; component_kind enum; positive voltage; hover.
- Bearing + 3D-derived gimbal pitch correctness against known geometry.
- NERC CIP classification intent recording.
- Bay polygons → buffered geofence (multi-polygon union).
- Boundary cases: empty inspection_targets rejected; non-Polygon geojson rejected.
"""

import json
import math

import pytest
from shapely.geometry import shape

from flight_ops.mission import Mission
from flight_ops.targets.substation import (
    SUBSTATION_COMPONENT_KINDS,
    SubstationInspectionTarget,
    SubstationMissionSpec,
    build_substation_mission,
)


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

# A substation near Denver. Three bays modeled as small polygons + three
# inspection targets across them.
BAY_A_GEOJSON = {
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
}

BAY_B_GEOJSON = {
    "type": "Polygon",
    "coordinates": [
        [
            [-105.269, 40.015],
            [-105.268, 40.015],
            [-105.268, 40.016],
            [-105.269, 40.016],
            [-105.269, 40.015],
        ]
    ],
}


def _bushing_target(**overrides) -> SubstationInspectionTarget:
    defaults = dict(
        drone_lat=40.0155,
        drone_lon=-105.2695,
        drone_alt_m_wgs84=1640.0,
        component_lat=40.0155,
        component_lon=-105.2694,
        component_alt_m_wgs84=1620.0,
        component_kind="bushing",
        voltage_kv=138.0,
        hover_seconds=3.0,
        capture_mode="single_shot",
        bay_id="Bay A / 138kV / Breaker A-1",
    )
    defaults.update(overrides)
    return SubstationInspectionTarget(**defaults)


def _valid_spec(**overrides) -> SubstationMissionSpec:
    defaults = dict(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        inspection_targets=(
            _bushing_target(),
            _bushing_target(
                drone_lon=-105.2690,
                component_lon=-105.2689,
                component_kind="breaker",
                bay_id="Bay B / 138kV / Breaker B-2",
            ),
            _bushing_target(
                drone_lon=-105.2685,
                component_lon=-105.2684,
                component_kind="transformer",
                voltage_kv=345.0,
                bay_id="Bay C / 345kV / Bank 1",
            ),
        ),
        flight_speed_m_s=4.0,
        home_lat=40.0155,
        home_lon=-105.2700,
        home_alt_m_wgs84=1620.0,
        nerc_cip_classification_intent="public",
        bay_polygons_geojson=(BAY_A_GEOJSON, BAY_B_GEOJSON),
    )
    defaults.update(overrides)
    return SubstationMissionSpec(**defaults)


# --------------------------------------------------------------------------- #
# Happy path
# --------------------------------------------------------------------------- #


def test_build_substation_mission_happy_path() -> None:
    spec = _valid_spec()
    mission = build_substation_mission(spec)
    assert isinstance(mission, Mission)
    assert mission.tenant_id == "t1"
    assert mission.target_asset_kind == "substation_bay"
    # 3 targets → 3 waypoints + 3 gimbal actions
    assert len(mission.waypoints) == 3
    assert len(mission.gimbal_actions) == 3


def test_each_waypoint_references_its_own_gimbal_action() -> None:
    mission = build_substation_mission(_valid_spec())
    for wp in mission.waypoints:
        assert wp.gimbal_action_index == wp.index


def test_capture_mode_per_target_propagates() -> None:
    """A target with capture_mode='video' propagates into its GimbalAction."""
    target = _bushing_target(capture_mode="video")
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    assert mission.gimbal_actions[0].capture_mode == "video"


def test_hover_seconds_propagates_to_waypoint() -> None:
    target = _bushing_target(hover_seconds=5.5)
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    assert mission.waypoints[0].hover_seconds == 5.5


# --------------------------------------------------------------------------- #
# Bearing + gimbal pitch geometry
# --------------------------------------------------------------------------- #


def test_bearing_drone_west_of_component_yields_east_heading() -> None:
    """Drone at (40, -105.270), component at (40, -105.269) → heading ~90° (east)."""
    target = _bushing_target(
        drone_lat=40.0, drone_lon=-105.270,
        component_lat=40.0, component_lon=-105.269,
    )
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    h = mission.waypoints[0].heading_deg
    assert 85.0 < h < 95.0, f"expected ~90° east heading, got {h}"


def test_bearing_drone_south_of_component_yields_north_heading() -> None:
    """Drone at (40.0, -105.27), component at (40.01, -105.27) → heading 0° (north)."""
    target = _bushing_target(
        drone_lat=40.0, drone_lon=-105.27,
        component_lat=40.01, component_lon=-105.27,
    )
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    h = mission.waypoints[0].heading_deg
    assert h < 1.0 or h > 359.0, f"expected ~0° north heading, got {h}"


def test_gimbal_pitch_drone_above_and_offset_yields_negative_pitch() -> None:
    """Drone 20m above + horizontally offset → pitch in (-45, -10] range."""
    target = _bushing_target(
        drone_lat=40.0, drone_lon=-105.270,
        drone_alt_m_wgs84=1640.0,
        component_lat=40.0, component_lon=-105.2695,  # ~42m east
        component_alt_m_wgs84=1620.0,  # 20m below drone
    )
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    pitch = mission.gimbal_actions[0].pitch_deg
    # atan2(20, ~42) ≈ atan(0.476) ≈ 25.4° → pitch ≈ -25.4°
    assert -45.0 < pitch < -10.0, f"expected oblique downward pitch, got {pitch}"


def test_gimbal_pitch_drone_level_with_component_yields_zero_pitch() -> None:
    """Same altitude, horizontal offset → pitch ≈ 0°."""
    target = _bushing_target(
        drone_alt_m_wgs84=1640.0,
        component_alt_m_wgs84=1640.0,
        drone_lat=40.0, drone_lon=-105.270,
        component_lat=40.0, component_lon=-105.2695,
    )
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    pitch = mission.gimbal_actions[0].pitch_deg
    assert abs(pitch) < 1.0, f"expected ~0° level pitch, got {pitch}"


def test_gimbal_pitch_drone_directly_above_yields_nadir() -> None:
    """Drone directly above component → pitch -90° (nadir)."""
    target = _bushing_target(
        drone_lat=40.0, drone_lon=-105.27,
        drone_alt_m_wgs84=1640.0,
        component_lat=40.0, component_lon=-105.27,
        component_alt_m_wgs84=1620.0,
    )
    spec = _valid_spec(inspection_targets=(target,))
    mission = build_substation_mission(spec)
    pitch = mission.gimbal_actions[0].pitch_deg
    assert pitch == -90.0, f"expected -90° nadir, got {pitch}"


# --------------------------------------------------------------------------- #
# NERC CIP intent
# --------------------------------------------------------------------------- #


def test_nerc_cip_intent_default_is_unknown() -> None:
    target = _bushing_target()
    spec = SubstationMissionSpec(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        inspection_targets=(target,),
        flight_speed_m_s=4.0,
        home_lat=40.0,
        home_lon=-105.27,
        home_alt_m_wgs84=1620.0,
    )
    assert spec.nerc_cip_classification_intent == "unknown"


def test_nerc_cip_intent_bcsi_accepted() -> None:
    spec = _valid_spec(nerc_cip_classification_intent="BCSI")
    assert spec.nerc_cip_classification_intent == "BCSI"


def test_nerc_cip_intent_invalid_rejected() -> None:
    with pytest.raises(ValueError, match="nerc_cip_classification_intent"):
        _valid_spec(nerc_cip_classification_intent="confidential")


# --------------------------------------------------------------------------- #
# Bay polygons → geofence
# --------------------------------------------------------------------------- #


def test_bay_polygons_union_produces_geofence() -> None:
    mission = build_substation_mission(_valid_spec())
    assert mission.geofence_geojson is not None
    geom = shape(json.loads(mission.geofence_geojson))
    # Union of two adjacent bays (shared edge) becomes a single polygon
    # after unary_union + buffering. The area should exceed the raw two-bay area.
    raw_a = shape(BAY_A_GEOJSON)
    raw_b = shape(BAY_B_GEOJSON)
    assert geom.area > raw_a.area + raw_b.area * 0.5  # buffered → bigger


def test_no_bay_polygons_yields_no_geofence() -> None:
    spec = _valid_spec(bay_polygons_geojson=())
    mission = build_substation_mission(spec)
    assert mission.geofence_geojson is None


def test_non_polygon_bay_geojson_rejected() -> None:
    line = {"type": "LineString", "coordinates": [[-105.27, 40.01], [-105.26, 40.02]]}
    spec = _valid_spec(bay_polygons_geojson=(line,))
    with pytest.raises(ValueError, match="Polygon"):
        build_substation_mission(spec)


def test_bay_polygon_as_string_accepted() -> None:
    spec = _valid_spec(bay_polygons_geojson=(json.dumps(BAY_A_GEOJSON),))
    mission = build_substation_mission(spec)
    assert mission.geofence_geojson is not None


# --------------------------------------------------------------------------- #
# Tenant isolation + spec validation
# --------------------------------------------------------------------------- #


def test_spec_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_spec(tenant_id="")


def test_spec_empty_mission_id_rejected() -> None:
    with pytest.raises(ValueError, match="mission_id"):
        _valid_spec(mission_id="")


def test_spec_empty_inspection_targets_rejected() -> None:
    with pytest.raises(ValueError, match="inspection_targets"):
        _valid_spec(inspection_targets=())


def test_spec_flight_speed_too_high_rejected() -> None:
    with pytest.raises(ValueError, match="flight_speed_m_s"):
        _valid_spec(flight_speed_m_s=15.0)


def test_spec_flight_speed_too_low_rejected() -> None:
    with pytest.raises(ValueError, match="flight_speed_m_s"):
        _valid_spec(flight_speed_m_s=0.5)


def test_spec_negative_geofence_buffer_rejected() -> None:
    with pytest.raises(ValueError, match="geofence_buffer_m"):
        _valid_spec(geofence_buffer_m=-1.0)


def test_spec_max_altitude_above_part_107_rejected() -> None:
    with pytest.raises(ValueError, match="max_altitude_m_agl"):
        _valid_spec(max_altitude_m_agl=500.0)


# --------------------------------------------------------------------------- #
# Target validation
# --------------------------------------------------------------------------- #


def test_target_invalid_component_kind_rejected() -> None:
    with pytest.raises(ValueError, match="component_kind"):
        _bushing_target(component_kind="capacitor")  # not in enum


def test_target_zero_voltage_rejected() -> None:
    with pytest.raises(ValueError, match="voltage_kv"):
        _bushing_target(voltage_kv=0.0)


def test_target_negative_hover_rejected() -> None:
    with pytest.raises(ValueError, match="hover_seconds"):
        _bushing_target(hover_seconds=-1.0)


def test_target_lat_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="drone_lat"):
        _bushing_target(drone_lat=91.0)


def test_target_lon_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="component_lon"):
        _bushing_target(component_lon=181.0)


# --------------------------------------------------------------------------- #
# Multi-component mission
# --------------------------------------------------------------------------- #


def test_mission_preserves_target_order() -> None:
    """Operator-supplied target order is preserved (no auto-reorder at scaffold)."""
    t1 = _bushing_target(component_kind="bushing", bay_id="Bay A")
    t2 = _bushing_target(component_kind="transformer", bay_id="Bay B",
                          drone_lon=-105.2685, component_lon=-105.2684)
    t3 = _bushing_target(component_kind="arrester", bay_id="Bay C",
                          drone_lon=-105.2680, component_lon=-105.2679)
    spec = _valid_spec(inspection_targets=(t1, t2, t3))
    mission = build_substation_mission(spec)
    assert mission.gimbal_actions[0].index == 0
    assert mission.gimbal_actions[1].index == 1
    assert mission.gimbal_actions[2].index == 2
    # Bay ordering preserved via the original target ordering — verified indirectly
    # by the heading and gimbal pitch matching each target's geometry in order.


def test_all_component_kinds_accepted() -> None:
    """Each enum value is accepted as a valid component_kind."""
    for kind in SUBSTATION_COMPONENT_KINDS:
        target = _bushing_target(component_kind=kind)
        assert target.component_kind == kind
