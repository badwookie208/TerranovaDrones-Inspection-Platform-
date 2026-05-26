from __future__ import annotations

"""
Flight-ops geofence utility test suite.

Covers ``flight_ops.geofence`` per ADR-0026 §"Forward work":
- ``is_point_in_geofence`` with + without buffer
- ``validate_mission_against_geofence`` happy path + violation cases
- ``union_polygons_buffered`` polygon-merge utility
- ``StubLaancLookup`` returns Part 107 default (400 ft)
- ``FaaUasFacilityMapLookup`` raises NotImplementedError at scaffold
- ``validate_mission_against_laanc`` happy path + violation cases
"""

import json
from datetime import datetime, timezone

import pytest
from shapely.geometry import shape

from flight_ops.geofence import (
    FAA_PART_107_DEFAULT_CEILING_FT,
    FAA_PART_107_DEFAULT_CEILING_M,
    FaaUasFacilityMapLookup,
    GeofenceViolation,
    StubLaancLookup,
    is_point_in_geofence,
    union_polygons_buffered,
    validate_mission_against_geofence,
    validate_mission_against_laanc,
)
from flight_ops.mission import GimbalAction, Mission, Waypoint


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #

DENVER_SQUARE = {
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

ADJACENT_SQUARE = {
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


def _mission_with_waypoints(*coords: tuple[float, float, float]) -> Mission:
    """Build a Mission with the given (lat, lon, alt_m_wgs84) waypoints."""
    waypoints = tuple(
        Waypoint(
            index=i,
            lat=lat,
            lon=lon,
            alt_m_wgs84=alt,
            hover_seconds=0.0,
            heading_deg=0.0,
            gimbal_action_index=0,
        )
        for i, (lat, lon, alt) in enumerate(coords)
    )
    return Mission(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        target_asset_kind="manual",
        waypoints=waypoints,
        gimbal_actions=(
            GimbalAction(index=0, pitch_deg=-30.0, yaw_deg=0.0,
                         capture_mode="single_shot"),
        ),
        home_lat=coords[0][0],
        home_lon=coords[0][1],
        home_alt_m_wgs84=1620.0,
        flight_speed_m_s=4.0,
        max_altitude_m_agl=120.0,
        rtk_required=True,
        geofence_geojson=json.dumps(DENVER_SQUARE),
    )


# --------------------------------------------------------------------------- #
# is_point_in_geofence
# --------------------------------------------------------------------------- #


def test_point_inside_geofence_no_buffer() -> None:
    assert is_point_in_geofence(40.0155, -105.2695, DENVER_SQUARE) is True


def test_point_outside_geofence_no_buffer() -> None:
    assert is_point_in_geofence(40.020, -105.260, DENVER_SQUARE) is False


def test_point_just_outside_with_buffer_passes() -> None:
    """A point ~5m outside the geofence passes with a 10m buffer."""
    # The geofence is roughly at lon=-105.269; a point at lon=-105.2689 is
    # ~8m east (at lat 40°). With buffer_m=20, it should be tolerated.
    assert is_point_in_geofence(
        40.0155, -105.2689, DENVER_SQUARE, buffer_m=20.0
    ) is True


def test_point_far_outside_buffer_still_outside() -> None:
    """A point ~50m outside is NOT tolerated by a 10m buffer."""
    assert is_point_in_geofence(
        40.0155, -105.2680, DENVER_SQUARE, buffer_m=10.0
    ) is False


def test_point_on_boundary_no_buffer_inside() -> None:
    """Point exactly on the boundary edge counts as inside (intersects)."""
    assert is_point_in_geofence(40.0155, -105.270, DENVER_SQUARE) is True


def test_geofence_as_geojson_string_accepted() -> None:
    geojson_str = json.dumps(DENVER_SQUARE)
    assert is_point_in_geofence(40.0155, -105.2695, geojson_str) is True


def test_non_polygon_geofence_rejected() -> None:
    line = {"type": "LineString", "coordinates": [[-105.27, 40.01], [-105.26, 40.02]]}
    with pytest.raises(ValueError, match="Polygon"):
        is_point_in_geofence(40.0, -105.0, line)


def test_negative_buffer_rejected() -> None:
    with pytest.raises(ValueError, match="buffer_m"):
        is_point_in_geofence(40.0155, -105.2695, DENVER_SQUARE, buffer_m=-1.0)


def test_invalid_lat_rejected() -> None:
    with pytest.raises(ValueError, match="lat"):
        is_point_in_geofence(91.0, -105.0, DENVER_SQUARE)


def test_invalid_lon_rejected() -> None:
    with pytest.raises(ValueError, match="lon"):
        is_point_in_geofence(40.0, 181.0, DENVER_SQUARE)


# --------------------------------------------------------------------------- #
# validate_mission_against_geofence
# --------------------------------------------------------------------------- #


def test_mission_all_waypoints_inside_no_violations() -> None:
    mission = _mission_with_waypoints(
        (40.0155, -105.2695, 1660.0),
        (40.0156, -105.2696, 1660.0),
    )
    violations = validate_mission_against_geofence(mission)
    assert violations == []


def test_mission_with_one_outside_waypoint_one_violation() -> None:
    mission = _mission_with_waypoints(
        (40.0155, -105.2695, 1660.0),  # inside
        (40.020, -105.260, 1660.0),    # well outside
    )
    violations = validate_mission_against_geofence(mission)
    assert len(violations) == 1
    assert violations[0].waypoint_index == 1
    assert violations[0].reason == "outside_geofence"
    assert "outside the geofence" in violations[0].detail


def test_mission_no_geofence_returns_empty() -> None:
    """A mission without a geofence + no override returns no violations."""
    mission = _mission_with_waypoints(
        (40.020, -105.260, 1660.0),
    )
    # Strip the geofence by replacing the field. Mission is frozen, but we can
    # construct a new Mission without the geofence field set.
    no_geofence_mission = Mission(
        mission_id=mission.mission_id,
        tenant_id=mission.tenant_id,
        site_id=mission.site_id,
        target_asset_kind=mission.target_asset_kind,
        waypoints=mission.waypoints,
        gimbal_actions=mission.gimbal_actions,
        home_lat=mission.home_lat,
        home_lon=mission.home_lon,
        home_alt_m_wgs84=mission.home_alt_m_wgs84,
        flight_speed_m_s=mission.flight_speed_m_s,
        max_altitude_m_agl=mission.max_altitude_m_agl,
        rtk_required=mission.rtk_required,
        geofence_geojson=None,
    )
    violations = validate_mission_against_geofence(no_geofence_mission)
    assert violations == []


def test_mission_geofence_override_takes_precedence() -> None:
    """Caller-supplied geofence override takes precedence over Mission's own."""
    mission = _mission_with_waypoints(
        (40.0155, -105.2695, 1660.0),  # inside Mission's own DENVER_SQUARE
    )
    # Override with a faraway polygon — the waypoint is now outside.
    overseas = {
        "type": "Polygon",
        "coordinates": [[[10.0, 50.0], [10.1, 50.0], [10.1, 50.1], [10.0, 50.1], [10.0, 50.0]]],
    }
    violations = validate_mission_against_geofence(
        mission, geofence_geojson=overseas
    )
    assert len(violations) == 1


def test_mission_with_buffer_relaxes_violations() -> None:
    """A waypoint just outside a geofence is tolerated with a sufficient buffer."""
    mission = _mission_with_waypoints(
        (40.0155, -105.2689, 1660.0),  # ~8m outside the east edge
    )
    # Without buffer: violation.
    violations_strict = validate_mission_against_geofence(mission)
    assert len(violations_strict) == 1
    # With 20m buffer: no violation.
    violations_lax = validate_mission_against_geofence(mission, buffer_m=20.0)
    assert violations_lax == []


# --------------------------------------------------------------------------- #
# union_polygons_buffered
# --------------------------------------------------------------------------- #


def test_union_two_adjacent_polygons_no_buffer() -> None:
    result = union_polygons_buffered((DENVER_SQUARE, ADJACENT_SQUARE), buffer_m=0.0)
    assert result["type"] == "Polygon"  # adjacent → single polygon
    geom = shape(result)
    # Should encompass both squares.
    raw_a = shape(DENVER_SQUARE)
    raw_b = shape(ADJACENT_SQUARE)
    assert geom.area >= raw_a.area + raw_b.area * 0.99  # union is roughly the sum


def test_union_with_buffer_grows_area() -> None:
    unbuffered = union_polygons_buffered((DENVER_SQUARE,), buffer_m=0.0)
    buffered = union_polygons_buffered((DENVER_SQUARE,), buffer_m=10.0)
    assert shape(buffered).area > shape(unbuffered).area


def test_union_single_polygon_passthrough() -> None:
    result = union_polygons_buffered((DENVER_SQUARE,), buffer_m=0.0)
    geom = shape(result)
    raw = shape(DENVER_SQUARE)
    assert abs(geom.area - raw.area) < 1e-12


def test_union_empty_input_rejected() -> None:
    with pytest.raises(ValueError, match="at least one"):
        union_polygons_buffered((), buffer_m=0.0)


def test_union_non_polygon_input_rejected() -> None:
    line = {"type": "LineString", "coordinates": [[-105.27, 40.01], [-105.26, 40.02]]}
    with pytest.raises(ValueError, match="Polygon"):
        union_polygons_buffered((DENVER_SQUARE, line))


def test_union_negative_buffer_rejected() -> None:
    with pytest.raises(ValueError, match="buffer_m"):
        union_polygons_buffered((DENVER_SQUARE,), buffer_m=-1.0)


# --------------------------------------------------------------------------- #
# StubLaancLookup
# --------------------------------------------------------------------------- #


def test_stub_laanc_returns_part_107_default() -> None:
    lookup = StubLaancLookup()
    assert lookup.max_altitude_ft_agl(40.0, -105.0) == FAA_PART_107_DEFAULT_CEILING_FT
    assert lookup.max_altitude_ft_agl(0.0, 0.0) == FAA_PART_107_DEFAULT_CEILING_FT
    # Verify the 400 ft constant matches expected metric value.
    assert abs(FAA_PART_107_DEFAULT_CEILING_M - 121.92) < 0.01


def test_stub_laanc_invalid_lat_rejected() -> None:
    lookup = StubLaancLookup()
    with pytest.raises(ValueError, match="lat"):
        lookup.max_altitude_ft_agl(91.0, 0.0)


# --------------------------------------------------------------------------- #
# FaaUasFacilityMapLookup scaffold
# --------------------------------------------------------------------------- #


def test_faa_uas_facility_map_lookup_raises_not_implemented() -> None:
    lookup = FaaUasFacilityMapLookup()
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        lookup.max_altitude_ft_agl(40.0, -105.0)


def test_faa_uas_facility_map_lookup_invalid_lat_rejected_before_notimplemented() -> None:
    """Per 2026-06-30 reviewer-agent M2: lat-range pre-validation fires BEFORE NotImplementedError."""
    lookup = FaaUasFacilityMapLookup()
    with pytest.raises(ValueError, match="lat"):
        lookup.max_altitude_ft_agl(91.0, -105.0)


def test_faa_uas_facility_map_lookup_invalid_lon_rejected_before_notimplemented() -> None:
    """Per 2026-06-30 reviewer-agent M2: lon-range pre-validation fires BEFORE NotImplementedError."""
    lookup = FaaUasFacilityMapLookup()
    with pytest.raises(ValueError, match="lon"):
        lookup.max_altitude_ft_agl(40.0, 181.0)


# --------------------------------------------------------------------------- #
# validate_mission_against_laanc
# --------------------------------------------------------------------------- #


def test_mission_under_400ft_no_laanc_violations() -> None:
    """Mission with all waypoints under 400 ft AGL is clean against stub LAANC."""
    mission = _mission_with_waypoints(
        (40.0155, -105.2695, 1620.0 + 30.0),  # 30 m AGL
        (40.0156, -105.2696, 1620.0 + 100.0),  # 100 m AGL
    )
    violations = validate_mission_against_laanc(mission, StubLaancLookup())
    assert violations == []


def test_mission_above_400ft_yields_laanc_violations() -> None:
    """Waypoint at 200 m AGL exceeds the 400 ft (≈121.92 m) ceiling."""
    mission = _mission_with_waypoints(
        (40.0155, -105.2695, 1620.0 + 50.0),   # 50 m AGL — OK
        (40.0156, -105.2696, 1620.0 + 200.0),  # 200 m AGL — over ceiling
    )
    violations = validate_mission_against_laanc(mission, StubLaancLookup())
    assert len(violations) == 1
    assert violations[0].waypoint_index == 1
    assert violations[0].reason == "exceeds_laanc_ceiling"
    assert "exceeds LAANC ceiling" in violations[0].detail


def test_mission_below_home_altitude_not_flagged_as_laanc() -> None:
    """Waypoints below home altitude are skipped (below-terrain isn't a LAANC issue)."""
    mission = _mission_with_waypoints(
        (40.0155, -105.2695, 1600.0),  # 20 m BELOW home (1620)
    )
    violations = validate_mission_against_laanc(mission, StubLaancLookup())
    assert violations == []
