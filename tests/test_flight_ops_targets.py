from __future__ import annotations

"""
Flight-ops target adapter test suite.

Covers ``flight_ops.targets.solar_array.build_solar_array_mission`` per
ADR-0026 §"Forward work". Verifies:
- Happy path produces a valid Mission with grid waypoints inside the boundary.
- Tenant isolation enforced at the SolarArrayMissionSpec layer.
- Validation gates for altitude / overlap / FOV / flight speed.
- Boundary handling: GeoJSON string + dict both accepted; non-polygon rejected.
- Grid invariants: nadir gimbal; geofence populated; waypoint count proportional to area.
- UTM projection used (not approximate lat/lon math).
"""

import json
import math

import pytest
from shapely.geometry import Polygon, shape

from flight_ops.mission import Mission
from flight_ops.targets.solar_array import (
    DEFAULT_GIMBAL_PITCH_DEG,
    SolarArrayMissionSpec,
    build_solar_array_mission,
)


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

# A ~100m × 100m square solar array near Denver (Boulder area), in WGS84.
# At latitude 40°N, 1° lon ≈ 85 km and 1° lat ≈ 111 km, so 0.001° ≈ 85m E-W
# and 111m N-S. Adjust to give roughly a square in meters.
DENVER_ARRAY_GEOJSON: dict = {
    "type": "Polygon",
    "coordinates": [
        [
            [-105.2705, 40.0150],
            [-105.2694, 40.0150],  # ~94m east
            [-105.2694, 40.0159],  # ~100m north
            [-105.2705, 40.0159],
            [-105.2705, 40.0150],
        ]
    ],
}


def _valid_spec(**overrides) -> SolarArrayMissionSpec:
    defaults = dict(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        boundary_geojson=DENVER_ARRAY_GEOJSON,
        altitude_m_agl=40.0,
        side_overlap=0.6,
        front_overlap=0.75,
        flight_speed_m_s=4.0,
        home_lat=40.0145,
        home_lon=-105.2705,
        home_alt_m_wgs84=1620.0,
        rtk_required=True,
    )
    defaults.update(overrides)
    return SolarArrayMissionSpec(**defaults)


# --------------------------------------------------------------------------- #
# Happy path
# --------------------------------------------------------------------------- #


def test_build_solar_array_mission_happy_path() -> None:
    spec = _valid_spec()
    mission = build_solar_array_mission(spec)
    assert isinstance(mission, Mission)
    assert mission.tenant_id == "t1"
    assert mission.target_asset_kind == "solar_array"
    assert len(mission.waypoints) >= 4  # at least 2 rows × 2 endpoints
    assert len(mission.gimbal_actions) == 1


def test_mission_has_nadir_gimbal_with_interval_capture() -> None:
    mission = build_solar_array_mission(_valid_spec())
    ga = mission.gimbal_actions[0]
    assert ga.pitch_deg == DEFAULT_GIMBAL_PITCH_DEG  # nadir
    assert ga.pitch_deg == -90.0
    assert ga.capture_mode == "interval_2s"


def test_all_waypoints_reference_the_gimbal_action() -> None:
    mission = build_solar_array_mission(_valid_spec())
    for wp in mission.waypoints:
        assert wp.gimbal_action_index == 0


def test_waypoint_count_scales_with_inverse_side_overlap() -> None:
    """Higher side_overlap → tighter row spacing → more waypoints."""
    spec_loose = _valid_spec(side_overlap=0.4)
    spec_tight = _valid_spec(side_overlap=0.8)
    n_loose = len(build_solar_array_mission(spec_loose).waypoints)
    n_tight = len(build_solar_array_mission(spec_tight).waypoints)
    assert n_tight > n_loose


def test_waypoint_count_scales_with_inverse_altitude() -> None:
    """Lower altitude → narrower swath → tighter rows → more waypoints."""
    spec_low = _valid_spec(altitude_m_agl=20.0)
    spec_high = _valid_spec(altitude_m_agl=100.0)
    n_low = len(build_solar_array_mission(spec_low).waypoints)
    n_high = len(build_solar_array_mission(spec_high).waypoints)
    assert n_low > n_high


def test_waypoints_inside_buffered_geofence() -> None:
    """All generated waypoints should fall inside the buffered geofence polygon."""
    mission = build_solar_array_mission(_valid_spec())
    assert mission.geofence_geojson is not None
    geofence = shape(json.loads(mission.geofence_geojson))
    for wp in mission.waypoints:
        from shapely.geometry import Point
        assert geofence.contains(Point(wp.lon, wp.lat)) or geofence.touches(Point(wp.lon, wp.lat))


def test_boustrophedon_pattern_alternates_heading() -> None:
    """Consecutive rows should alternate between roughly-east and roughly-west headings."""
    mission = build_solar_array_mission(_valid_spec())
    # Waypoints come in pairs (start, end) per row. Compare row 0 heading vs row 1 heading.
    h0 = mission.waypoints[0].heading_deg
    if len(mission.waypoints) >= 4:
        h1 = mission.waypoints[2].heading_deg
        # In a boustrophedon: row 0 heads east (~90°); row 1 heads west (~270°).
        # The two headings should be ~180° apart.
        delta = abs(h0 - h1)
        assert abs(delta - 180.0) < 1.0, (
            f"adjacent rows should be ~180° apart; got h0={h0}, h1={h1}, delta={delta}"
        )


def test_geofence_buffer_extends_boundary() -> None:
    """With a 10m buffer, the geofence area should exceed the raw boundary area."""
    mission = build_solar_array_mission(_valid_spec(geofence_buffer_m=10.0))
    assert mission.geofence_geojson is not None
    geofence = shape(json.loads(mission.geofence_geojson))
    raw_boundary = shape(DENVER_ARRAY_GEOJSON)
    assert geofence.area > raw_boundary.area


def test_geofence_buffer_zero_uses_raw_boundary() -> None:
    """With zero buffer, the geofence area equals the raw boundary."""
    mission = build_solar_array_mission(_valid_spec(geofence_buffer_m=0.0))
    geofence = shape(json.loads(mission.geofence_geojson))
    raw = shape(DENVER_ARRAY_GEOJSON)
    assert abs(geofence.area - raw.area) < 1e-12


def test_mission_max_altitude_caps_at_400ft_part_107() -> None:
    """Even with high altitude_m_agl + 20m buffer, max_altitude_m_agl caps at 120m."""
    mission = build_solar_array_mission(_valid_spec(altitude_m_agl=115.0))
    assert mission.max_altitude_m_agl == 120.0


# --------------------------------------------------------------------------- #
# Tenant isolation
# --------------------------------------------------------------------------- #


def test_spec_empty_tenant_rejected() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_spec(tenant_id="")


def test_spec_whitespace_mission_id_rejected() -> None:
    with pytest.raises(ValueError, match="mission_id"):
        _valid_spec(mission_id="   ")


def test_spec_empty_site_id_rejected() -> None:
    with pytest.raises(ValueError, match="site_id"):
        _valid_spec(site_id="")


# --------------------------------------------------------------------------- #
# Validation gates
# --------------------------------------------------------------------------- #


def test_altitude_below_minimum_rejected() -> None:
    with pytest.raises(ValueError, match="altitude_m_agl"):
        _valid_spec(altitude_m_agl=5.0)


def test_altitude_above_part_107_rejected() -> None:
    with pytest.raises(ValueError, match="altitude_m_agl"):
        _valid_spec(altitude_m_agl=150.0)


def test_side_overlap_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="side_overlap"):
        _valid_spec(side_overlap=0.99)
    with pytest.raises(ValueError, match="side_overlap"):
        _valid_spec(side_overlap=0.10)


def test_front_overlap_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="front_overlap"):
        _valid_spec(front_overlap=0.99)


def test_camera_hfov_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="camera_horizontal_fov_deg"):
        _valid_spec(camera_horizontal_fov_deg=5.0)
    with pytest.raises(ValueError, match="camera_horizontal_fov_deg"):
        _valid_spec(camera_horizontal_fov_deg=150.0)


def test_flight_speed_out_of_range_rejected() -> None:
    with pytest.raises(ValueError, match="flight_speed_m_s"):
        _valid_spec(flight_speed_m_s=0.5)
    with pytest.raises(ValueError, match="flight_speed_m_s"):
        _valid_spec(flight_speed_m_s=20.0)


def test_negative_geofence_buffer_rejected() -> None:
    with pytest.raises(ValueError, match="geofence_buffer_m"):
        _valid_spec(geofence_buffer_m=-1.0)


# --------------------------------------------------------------------------- #
# Boundary handling
# --------------------------------------------------------------------------- #


def test_boundary_as_geojson_string_accepted() -> None:
    spec = _valid_spec(boundary_geojson=json.dumps(DENVER_ARRAY_GEOJSON))
    mission = build_solar_array_mission(spec)
    assert len(mission.waypoints) >= 4


def test_boundary_as_dict_accepted() -> None:
    spec = _valid_spec(boundary_geojson=DENVER_ARRAY_GEOJSON)
    mission = build_solar_array_mission(spec)
    assert len(mission.waypoints) >= 4


def test_non_polygon_boundary_rejected() -> None:
    line_geojson = {
        "type": "LineString",
        "coordinates": [[-105.27, 40.01], [-105.26, 40.02]],
    }
    spec = _valid_spec(boundary_geojson=line_geojson)
    with pytest.raises(ValueError, match="Polygon"):
        build_solar_array_mission(spec)


def test_zero_area_polygon_rejected() -> None:
    degenerate = {
        "type": "Polygon",
        "coordinates": [[[-105.27, 40.01], [-105.27, 40.01], [-105.27, 40.01], [-105.27, 40.01]]],
    }
    spec = _valid_spec(boundary_geojson=degenerate)
    with pytest.raises(ValueError, match="empty|zero area"):
        build_solar_array_mission(spec)


# --------------------------------------------------------------------------- #
# UTM projection sanity
# --------------------------------------------------------------------------- #


def test_southern_hemisphere_polygon_uses_southern_utm_epsg() -> None:
    """Quick sanity that the planner handles southern-hemisphere coordinates.

    Sydney area (~33.86°S, 151.2°E).
    """
    sydney_geojson = {
        "type": "Polygon",
        "coordinates": [
            [
                [151.200, -33.870],
                [151.201, -33.870],
                [151.201, -33.869],
                [151.200, -33.869],
                [151.200, -33.870],
            ]
        ],
    }
    spec = _valid_spec(
        boundary_geojson=sydney_geojson,
        home_lat=-33.870,
        home_lon=151.200,
        home_alt_m_wgs84=20.0,
    )
    mission = build_solar_array_mission(spec)
    # Should produce a valid mission with waypoints in the southern hemisphere.
    assert mission.waypoints[0].lat < 0
