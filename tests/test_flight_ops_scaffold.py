from __future__ import annotations

"""
Flight-ops scaffold test suite.

Per ADR-0026 §Verification:
- Package + adapter importability.
- DJI MSDK adapter scaffold gate fires (NotImplementedError on serialize +
  parse_telemetry).
- Tenant isolation enforced at the Mission + TelemetryRecord layer.
- Mission cross-reference consistency (gimbal_action_index validation).
- Waypoint + GimbalAction value-range gates.

These tests do NOT exercise any real vendor SDK. They cover the contract +
the scaffold gates only.
"""

from datetime import datetime, timezone

import pytest

from flight_ops import (
    AdapterVersion,
    CaptureMode,
    FlightSpeed,
    GimbalAction,
    MODEL_VERSION_REGISTRY,
    Mission,
    RtkFix,
    TelemetryRecord,
    Waypoint,
)
from flight_ops.adapters.dji_msdk import DjiMsdkExporter
from flight_ops.adapters.mavlink import MavlinkExporter
from flight_ops.adapters.skydio import SkydioExporter


# ---------------------------------------------------------------------------
# Registry + version
# ---------------------------------------------------------------------------


def test_registry_has_dji_msdk_at_scaffold() -> None:
    assert "dji_msdk" in MODEL_VERSION_REGISTRY
    v = MODEL_VERSION_REGISTRY["dji_msdk"]
    assert isinstance(v, AdapterVersion)
    assert v.name == "dji_msdk_exporter"
    assert v.stage == "scaffold"
    assert str(v) == "dji_msdk_exporter-0.1.0-scaffold"


def test_registry_has_skydio_at_scaffold() -> None:
    assert "skydio" in MODEL_VERSION_REGISTRY
    v = MODEL_VERSION_REGISTRY["skydio"]
    assert isinstance(v, AdapterVersion)
    assert v.name == "skydio_exporter"
    assert v.stage == "scaffold"
    assert str(v) == "skydio_exporter-0.1.0-scaffold"


def test_registry_has_mavlink_at_scaffold() -> None:
    assert "mavlink" in MODEL_VERSION_REGISTRY
    v = MODEL_VERSION_REGISTRY["mavlink"]
    assert isinstance(v, AdapterVersion)
    assert v.name == "mavlink_exporter"
    assert v.stage == "scaffold"
    assert str(v) == "mavlink_exporter-0.1.0-scaffold"


def test_registry_contains_three_vendor_adapters() -> None:
    """Registry has DJI + Skydio + MAVLink at scaffold; all first-class entries."""
    assert set(MODEL_VERSION_REGISTRY.keys()) == {"dji_msdk", "skydio", "mavlink"}
    for v in MODEL_VERSION_REGISTRY.values():
        assert v.stage == "scaffold"


# ---------------------------------------------------------------------------
# Mission construction + validation
# ---------------------------------------------------------------------------


def _valid_mission(**overrides) -> Mission:
    defaults = dict(
        mission_id="m1",
        tenant_id="t1",
        site_id="s1",
        target_asset_kind="solar_array",
        waypoints=(
            Waypoint(index=0, lat=40.0, lon=-105.0, alt_m_wgs84=1610.0,
                     hover_seconds=0.0, heading_deg=0.0),
            Waypoint(index=1, lat=40.001, lon=-105.0, alt_m_wgs84=1610.0,
                     hover_seconds=2.0, heading_deg=180.0,
                     gimbal_action_index=0),
        ),
        gimbal_actions=(
            GimbalAction(index=0, pitch_deg=-30.0, yaw_deg=0.0,
                         capture_mode="single_shot"),
        ),
        home_lat=40.0,
        home_lon=-105.0,
        home_alt_m_wgs84=1610.0,
        flight_speed_m_s=5.0,
        max_altitude_m_agl=120.0,
        rtk_required=True,
    )
    defaults.update(overrides)
    return Mission(**defaults)


def test_mission_construction_happy_path() -> None:
    m = _valid_mission()
    assert m.tenant_id == "t1"
    assert len(m.waypoints) == 2
    assert m.waypoints[1].gimbal_action_index == 0


def test_mission_tenant_isolation_empty_tenant() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_mission(tenant_id="")


def test_mission_tenant_isolation_whitespace_tenant() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_mission(tenant_id="   ")


def test_mission_tenant_isolation_empty_mission_id() -> None:
    with pytest.raises(ValueError, match="mission_id"):
        _valid_mission(mission_id="")


def test_mission_tenant_isolation_empty_site_id() -> None:
    with pytest.raises(ValueError, match="site_id"):
        _valid_mission(site_id="")


def test_mission_geofence_ceiling_zero_rejected() -> None:
    with pytest.raises(ValueError, match="max_altitude_m_agl"):
        _valid_mission(max_altitude_m_agl=0.0)


def test_mission_geofence_ceiling_above_part_107_default_rejected() -> None:
    with pytest.raises(ValueError, match="max_altitude_m_agl"):
        _valid_mission(max_altitude_m_agl=500.0)


def test_mission_flight_speed_must_be_positive() -> None:
    with pytest.raises(ValueError, match="flight_speed_m_s"):
        _valid_mission(flight_speed_m_s=0.0)


def test_mission_waypoint_gimbal_index_unknown_rejected() -> None:
    bad_wp = Waypoint(index=2, lat=40.0, lon=-105.0, alt_m_wgs84=1610.0,
                      hover_seconds=0.0, heading_deg=0.0, gimbal_action_index=99)
    with pytest.raises(ValueError, match="gimbal_action_index"):
        _valid_mission(waypoints=(bad_wp,))


def test_mission_to_dict_round_trip_shape() -> None:
    m = _valid_mission()
    d = m.to_dict()
    assert d["mission_id"] == "m1"
    assert d["tenant_id"] == "t1"
    assert d["site_id"] == "s1"
    assert d["target_asset_kind"] == "solar_array"
    assert len(d["waypoints"]) == 2
    assert len(d["gimbal_actions"]) == 1
    assert d["waypoints"][1]["gimbal_action_index"] == 0
    assert d["rtk_required"] is True


# ---------------------------------------------------------------------------
# Waypoint + GimbalAction value-range gates
# ---------------------------------------------------------------------------


def test_waypoint_lat_out_of_range() -> None:
    with pytest.raises(ValueError, match="lat"):
        Waypoint(index=0, lat=91.0, lon=0.0, alt_m_wgs84=100.0,
                 hover_seconds=0.0, heading_deg=0.0)


def test_waypoint_lon_out_of_range() -> None:
    with pytest.raises(ValueError, match="lon"):
        Waypoint(index=0, lat=0.0, lon=-181.0, alt_m_wgs84=100.0,
                 hover_seconds=0.0, heading_deg=0.0)


def test_waypoint_negative_hover_rejected() -> None:
    with pytest.raises(ValueError, match="hover_seconds"):
        Waypoint(index=0, lat=0.0, lon=0.0, alt_m_wgs84=100.0,
                 hover_seconds=-1.0, heading_deg=0.0)


def test_waypoint_heading_360_rejected() -> None:
    with pytest.raises(ValueError, match="heading_deg"):
        Waypoint(index=0, lat=0.0, lon=0.0, alt_m_wgs84=100.0,
                 hover_seconds=0.0, heading_deg=360.0)


def test_gimbal_pitch_out_of_range() -> None:
    with pytest.raises(ValueError, match="pitch_deg"):
        GimbalAction(index=0, pitch_deg=-91.0, yaw_deg=0.0,
                     capture_mode="single_shot")


def test_gimbal_yaw_out_of_range() -> None:
    with pytest.raises(ValueError, match="yaw_deg"):
        GimbalAction(index=0, pitch_deg=0.0, yaw_deg=360.0,
                     capture_mode="single_shot")


# ---------------------------------------------------------------------------
# TelemetryRecord
# ---------------------------------------------------------------------------


def _valid_telemetry(**overrides) -> TelemetryRecord:
    defaults = dict(
        tenant_id="t1",
        mission_id="m1",
        site_id="s1",
        timestamp_utc=datetime(2026, 6, 22, 12, 0, 0, tzinfo=timezone.utc),
        lat=40.0,
        lon=-105.0,
        alt_m_wgs84=1610.0,
        battery_percent=82.0,
        rtk_fix="fixed",
        gps_satellites=22,
    )
    defaults.update(overrides)
    return TelemetryRecord(**defaults)


def test_telemetry_construction_happy_path() -> None:
    t = _valid_telemetry()
    assert t.rtk_fix == "fixed"
    assert t.gps_satellites == 22


def test_telemetry_tenant_isolation_empty_tenant() -> None:
    with pytest.raises(ValueError, match="tenant_id"):
        _valid_telemetry(tenant_id="")


def test_telemetry_battery_above_100_rejected() -> None:
    with pytest.raises(ValueError, match="battery_percent"):
        _valid_telemetry(battery_percent=101.0)


def test_telemetry_negative_gps_satellites_rejected() -> None:
    with pytest.raises(ValueError, match="gps_satellites"):
        _valid_telemetry(gps_satellites=-1)


# ---------------------------------------------------------------------------
# DJI MSDK adapter scaffold gates
# ---------------------------------------------------------------------------


def test_dji_msdk_exporter_empty_sdk_version_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_sdk_version"):
        DjiMsdkExporter(vendor_sdk_version="")


def test_dji_msdk_exporter_adapter_version_round_trip() -> None:
    e = DjiMsdkExporter(vendor_sdk_version="V5")
    assert e.adapter_version_str == "dji_msdk_exporter-0.1.0-scaffold"
    assert e.adapter_version.stage == "scaffold"


def test_dji_msdk_exporter_serialize_raises_at_scaffold() -> None:
    e = DjiMsdkExporter(vendor_sdk_version="V5")
    m = _valid_mission()
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        e.serialize(m)


def test_dji_msdk_exporter_parse_telemetry_raises_at_scaffold() -> None:
    e = DjiMsdkExporter(vendor_sdk_version="V5")
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        e.parse_telemetry({"some": "blob"})


# ---------------------------------------------------------------------------
# Skydio adapter scaffold gates (parallel to DJI MSDK)
# ---------------------------------------------------------------------------


def test_skydio_exporter_empty_sdk_version_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_sdk_version"):
        SkydioExporter(vendor_sdk_version="")


def test_skydio_exporter_whitespace_sdk_version_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_sdk_version"):
        SkydioExporter(vendor_sdk_version="   ")


def test_skydio_exporter_adapter_version_round_trip() -> None:
    e = SkydioExporter(vendor_sdk_version="CloudAPI v0")
    assert e.adapter_version_str == "skydio_exporter-0.1.0-scaffold"
    assert e.adapter_version.stage == "scaffold"
    assert e.vendor_sdk_version == "CloudAPI v0"


def test_skydio_exporter_serialize_raises_at_scaffold() -> None:
    e = SkydioExporter(vendor_sdk_version="CloudAPI v0")
    m = _valid_mission()
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        e.serialize(m)


def test_skydio_exporter_parse_telemetry_raises_at_scaffold() -> None:
    e = SkydioExporter(vendor_sdk_version="CloudAPI v0")
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        e.parse_telemetry({"some": "blob"})


def test_skydio_exporter_serialize_error_mentions_dpa_requirement() -> None:
    """The Skydio scaffold's error message should reference per-tenant DPA + Enterprise subscription."""
    e = SkydioExporter(vendor_sdk_version="CloudAPI v0")
    with pytest.raises(NotImplementedError) as exc_info:
        e.serialize(_valid_mission())
    msg = str(exc_info.value)
    assert "Enterprise" in msg or "DPA" in msg, (
        f"Skydio scaffold error should mention Enterprise subscription or DPA gate; got: {msg}"
    )


# ---------------------------------------------------------------------------
# MAVLink adapter scaffold gates (parallel to DJI MSDK + Skydio)
# ---------------------------------------------------------------------------


def test_mavlink_exporter_empty_sdk_version_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_sdk_version"):
        MavlinkExporter(vendor_sdk_version="")


def test_mavlink_exporter_whitespace_sdk_version_rejected() -> None:
    with pytest.raises(ValueError, match="vendor_sdk_version"):
        MavlinkExporter(vendor_sdk_version="   ")


def test_mavlink_exporter_adapter_version_round_trip() -> None:
    e = MavlinkExporter(vendor_sdk_version="PX4 v1.14 / pymavlink")
    assert e.adapter_version_str == "mavlink_exporter-0.1.0-scaffold"
    assert e.adapter_version.stage == "scaffold"
    assert e.vendor_sdk_version == "PX4 v1.14 / pymavlink"


def test_mavlink_exporter_serialize_raises_at_scaffold() -> None:
    e = MavlinkExporter(vendor_sdk_version="PX4 v1.14 / pymavlink")
    m = _valid_mission()
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        e.serialize(m)


def test_mavlink_exporter_parse_telemetry_raises_at_scaffold() -> None:
    e = MavlinkExporter(vendor_sdk_version="PX4 v1.14 / pymavlink")
    with pytest.raises(NotImplementedError, match="ADR-0026"):
        e.parse_telemetry({"some": "blob"})


def test_mavlink_exporter_serialize_error_mentions_dialect_selection() -> None:
    """MAVLink scaffold's error should reference PX4 vs ArduPilot dialect choice."""
    e = MavlinkExporter(vendor_sdk_version="PX4 v1.14")
    with pytest.raises(NotImplementedError) as exc_info:
        e.serialize(_valid_mission())
    msg = str(exc_info.value)
    assert "PX4" in msg and "ArduPilot" in msg, (
        f"MAVLink scaffold error should mention PX4 + ArduPilot dialects; got: {msg}"
    )


def test_mavlink_accepts_ardupilot_vendor_sdk_version_string() -> None:
    """Operator can declare ArduPilot as their dialect at construction time."""
    e = MavlinkExporter(vendor_sdk_version="ArduPilot v4.5 / dronekit")
    assert e.vendor_sdk_version == "ArduPilot v4.5 / dronekit"
    assert e.adapter_version.stage == "scaffold"


# ---------------------------------------------------------------------------
# Vendor adapter pre-validation (per 2026-06-30 reviewer-agent M3)
# All three adapters must reject non-Mission / non-dict inputs BEFORE
# raising NotImplementedError. Without this, a candidate-stage promotion
# would silently pass bad inputs into the real implementation.
# ---------------------------------------------------------------------------


def test_dji_serialize_rejects_non_mission_before_notimplemented() -> None:
    e = DjiMsdkExporter(vendor_sdk_version="V5")
    with pytest.raises(TypeError, match="Mission"):
        e.serialize("not a mission")  # type: ignore[arg-type]


def test_dji_parse_telemetry_rejects_non_dict_before_notimplemented() -> None:
    e = DjiMsdkExporter(vendor_sdk_version="V5")
    with pytest.raises(TypeError, match="dict"):
        e.parse_telemetry("not a dict")  # type: ignore[arg-type]


def test_skydio_serialize_rejects_non_mission_before_notimplemented() -> None:
    e = SkydioExporter(vendor_sdk_version="CloudAPI v0")
    with pytest.raises(TypeError, match="Mission"):
        e.serialize(None)  # type: ignore[arg-type]


def test_skydio_parse_telemetry_rejects_non_dict_before_notimplemented() -> None:
    e = SkydioExporter(vendor_sdk_version="CloudAPI v0")
    with pytest.raises(TypeError, match="dict"):
        e.parse_telemetry(42)  # type: ignore[arg-type]


def test_mavlink_serialize_rejects_non_mission_before_notimplemented() -> None:
    e = MavlinkExporter(vendor_sdk_version="PX4 v1.14 / pymavlink")
    with pytest.raises(TypeError, match="Mission"):
        e.serialize({"fake": "mission"})  # type: ignore[arg-type]


def test_mavlink_parse_telemetry_rejects_non_dict_before_notimplemented() -> None:
    e = MavlinkExporter(vendor_sdk_version="PX4 v1.14 / pymavlink")
    with pytest.raises(TypeError, match="dict"):
        e.parse_telemetry([1, 2, 3])  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Flight speed enum
# ---------------------------------------------------------------------------


def test_flight_speed_enum_values() -> None:
    assert FlightSpeed.SLOW_2MS.value == "slow_2ms"
    assert FlightSpeed.NORMAL_5MS.value == "normal_5ms"
    assert FlightSpeed.FAST_8MS.value == "fast_8ms"
