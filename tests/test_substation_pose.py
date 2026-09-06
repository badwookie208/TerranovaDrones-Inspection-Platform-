"""Tests for substation telemetry pose interpolation and NUC-age parsing.

Both functions under test sat on the critical path of every substation run and
neither worked. `_pose_at` was an unimplemented stub, and the NUC timestamp
reached `_nuc_age_seconds` as an unparsed string from site.toml, so the run
died with a TypeError after yielding zero extractions. Verified 2026-09-06 by
driving `tnv.substation.run()` over three real DJI M3T radiometric frames: it
raised `NotImplementedError: Pose interpolation binding required` before the
fix, and after it completed to a written XLSX/KML/GeoJSON deliverable with
`total_extractions = 6`.

The emphasis below is on the directions these functions can be WRONG SAFELY
versus wrong dangerously. A pose is a position that a substation finding is
reported against -- a confidently wrong one attributes a fault to equipment
that is fine.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from thermography.extract.substation import thermal as thermal_mod
from thermography.extract.substation.thermal import (
    _lerp_angle_deg,
    _nuc_age_seconds,
    _parse_utc,
    _pose_at,
    _read_telemetry,
)

HDR = "t_utc,lat,lon,alt_m_wgs84,yaw,pitch,roll,rtk_fix"
T0 = datetime(2026, 7, 31, 13, 14, 0, tzinfo=timezone.utc)


def _write(tmp_path: Path, rows, header: str = HDR) -> Path:
    p = tmp_path / "flight_log.csv"
    p.write_text("\n".join([header, *rows]), encoding="utf-8")
    return p


def _at(seconds: int) -> str:
    return (T0 + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


# --------------------------------------------------------------------------
# Interpolation itself
# --------------------------------------------------------------------------

def test_midpoint_interpolates_each_axis_linearly(tmp_path):
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
    ])
    pose = _pose_at(p, T0 + timedelta(seconds=5))
    assert pose.lat_deg == pytest.approx(32.1)
    assert pose.lon_deg == pytest.approx(-102.2)
    assert pose.alt_m_wgs84 == pytest.approx(110.0)
    assert pose.yaw_deg == pytest.approx(15.0)
    assert pose.pitch_deg == pytest.approx(-85.0)
    assert pose.roll_deg == pytest.approx(2.0)


def test_an_exact_sample_time_returns_that_sample(tmp_path):
    """Zero-width interval: the fraction is undefined and must not divide."""
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
    ])
    pose = _pose_at(p, T0)
    assert pose.lat_deg == pytest.approx(32.0)
    assert pose.yaw_deg == pytest.approx(10.0)


def test_rows_out_of_order_in_the_file_are_still_interpolated_correctly(tmp_path):
    """A log written out of order is a formatting accident, not new data."""
    p = _write(tmp_path, [
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
    ])
    assert _pose_at(p, T0 + timedelta(seconds=5)).lat_deg == pytest.approx(32.1)


# --------------------------------------------------------------------------
# Yaw wrap -- the classic silent defect
# --------------------------------------------------------------------------

def test_yaw_crossing_north_takes_the_SHORT_arc(tmp_path):
    """359 deg -> 1 deg is a 2 deg turn through north, not 358 deg the other way.

    Plain linear interpolation gives 180.0 here -- a drone pointing due SOUTH
    when it is in fact pointing north. That pose would be handed downstream
    with no error of any kind.
    """
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,359.0,-90.0,0.0,1",
        f"{_at(10)},32.0,-102.0,100.0,1.0,-90.0,0.0,1",
    ])
    yaw = _pose_at(p, T0 + timedelta(seconds=5)).yaw_deg
    assert yaw == pytest.approx(0.0, abs=1e-9) or yaw == pytest.approx(360.0)
    assert not (170.0 < yaw < 190.0), "took the long way round through south"


@pytest.mark.parametrize("a,b,f,expected", [
    (359.0, 1.0, 0.5, 0.0),
    (1.0, 359.0, 0.5, 0.0),      # and symmetrically back
    (10.0, 20.0, 0.5, 15.0),     # no wrap involved
    (350.0, 10.0, 0.25, 355.0),
    (90.0, 270.0, 0.5, 0.0),     # exactly opposite: normalised into range
])
def test_lerp_angle_cases(a, b, f, expected):
    got = _lerp_angle_deg(a, b, f) % 360.0
    assert got == pytest.approx(expected % 360.0, abs=1e-9)


# --------------------------------------------------------------------------
# rtk_fix -- a boolean that decides whether the run is gated
# --------------------------------------------------------------------------

def test_rtk_fix_is_AND_not_interpolated(tmp_path):
    """Between a fixed and an unfixed sample, the pose is NOT fixed.

    `rtk_lost` is a BLOCKING quality flag, so this boolean decides whether a
    run is gated at all. Interpolating it -- or taking the nearer neighbour --
    would let a frame mid-way through a dropout report a fix it never had, and
    that error points at "publishable".
    """
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,0",
    ])
    # nearest-neighbour would say True at t=1s; AND says False throughout.
    assert _pose_at(p, T0 + timedelta(seconds=1)).rtk_fix is False
    assert _pose_at(p, T0 + timedelta(seconds=9)).rtk_fix is False


def test_rtk_fix_true_only_when_both_ends_are_fixed(tmp_path):
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,true",
    ])
    assert _pose_at(p, T0 + timedelta(seconds=5)).rtk_fix is True


def test_an_unrecognised_rtk_token_is_NOT_a_fix(tmp_path):
    """Unknown means unknown, and unknown must not read as fixed."""
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,float",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,float",
    ])
    assert _pose_at(p, T0 + timedelta(seconds=5)).rtk_fix is False


# --------------------------------------------------------------------------
# Refusing to invent a pose
# --------------------------------------------------------------------------

@pytest.mark.parametrize("offset", [-1, -3600, 11, 3600])
def test_a_frame_outside_the_telemetry_window_RAISES(tmp_path, offset):
    """No clamping. A clamped pose is well-formed and wrong."""
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
    ])
    with pytest.raises(ValueError, match="outside the telemetry window"):
        _pose_at(p, T0 + timedelta(seconds=offset))


def test_empty_telemetry_RAISES_rather_than_returning_a_default(tmp_path):
    p = _write(tmp_path, [])
    with pytest.raises(ValueError, match="no telemetry rows"):
        _pose_at(p, T0)


def test_a_malformed_row_RAISES_rather_than_being_skipped(tmp_path):
    """Skipping it would widen the gap and interpolate straight across."""
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(5)},NOT_A_NUMBER,-102.2,110.0,15.0,-85.0,2.0,1",
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
    ])
    with pytest.raises(ValueError, match="not a valid telemetry row"):
        _pose_at(p, T0 + timedelta(seconds=7))


def test_a_blank_padding_line_is_tolerated(tmp_path):
    """A trailing newline is formatting, not a malformed sample."""
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
        ",,,,,,,",
    ])
    assert _pose_at(p, T0 + timedelta(seconds=5)).lat_deg == pytest.approx(32.1)


# --------------------------------------------------------------------------
# bay_name and accuracy
# --------------------------------------------------------------------------

def test_bay_name_forward_fills_and_does_not_take_the_next_bay(tmp_path):
    """The operator keys a bay; it stands until they key the next one.

    Nearest-neighbour would attribute a frame to the bay the operator walks to
    NEXT -- naming the wrong breaker in the deliverable.
    """
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1,Bay 4",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,1,Bay 5",
    ], header=HDR + ",bay_name")
    # t=9s is nearer to the "Bay 5" sample, but Bay 5 has not been keyed yet.
    assert _pose_at(p, T0 + timedelta(seconds=9)).bay_name == "Bay 4"
    assert _pose_at(p, T0 + timedelta(seconds=10)).bay_name == "Bay 5"


def test_bay_name_is_None_when_never_keyed(tmp_path):
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
    ])
    assert _pose_at(p, T0 + timedelta(seconds=5)).bay_name is None


def test_accuracy_takes_the_WORSE_of_the_bracketing_samples(tmp_path):
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1,0.5,0.8",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,1,2.5,3.0",
    ], header=HDR + ",horizontal_accuracy_m,vertical_accuracy_m")
    pose = _pose_at(p, T0 + timedelta(seconds=5))
    assert pose.horizontal_accuracy_m == pytest.approx(2.5)
    assert pose.vertical_accuracy_m == pytest.approx(3.0)


def test_absent_accuracy_is_None_not_zero(tmp_path):
    """Zero would read as a perfect fix -- the value that means 'fine'."""
    p = _write(tmp_path, [
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(10)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
    ])
    pose = _pose_at(p, T0 + timedelta(seconds=5))
    assert pose.horizontal_accuracy_m is None
    assert pose.vertical_accuracy_m is None


# --------------------------------------------------------------------------
# Timestamp parsing / NUC age
# --------------------------------------------------------------------------

def test_naive_telemetry_timestamps_are_read_as_UTC(tmp_path):
    """The column is named t_utc; a naive value there is UTC, not local."""
    naive = "2026-07-31T13:14:00"
    p = _write(tmp_path, [
        f"{naive},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"2026-07-31T13:14:10,32.2,-102.4,120.0,20.0,-80.0,4.0,1",
    ])
    assert _pose_at(p, T0 + timedelta(seconds=5)).lat_deg == pytest.approx(32.1)


@pytest.mark.parametrize("raw", [
    "2026-05-22T08:00:00Z",
    "2026-05-22T08:00:00+00:00",
    "2026-05-22T08:00:00",
])
def test_parse_utc_accepts_the_forms_site_toml_actually_contains(raw):
    assert _parse_utc(raw) == datetime(2026, 5, 22, 8, 0, tzinfo=timezone.utc)


def test_nuc_age_is_computed_from_a_STRING_timestamp_end_to_end():
    """The exact defect: site.toml hands through a str, this subtracts it.

    Before the fix this raised `TypeError: unsupported operand type(s) for -:
    'datetime.datetime' and 'str'` on the first frame of every real flight.
    """
    frame_t = datetime(2026, 7, 31, 13, 14, 0, tzinfo=timezone.utc)
    age = _nuc_age_seconds(_parse_utc("2026-07-31T13:00:00Z"), frame_t)
    assert age == pytest.approx(840.0)


def test_read_telemetry_sorts_by_time(tmp_path):
    p = _write(tmp_path, [
        f"{_at(10)},32.2,-102.4,120.0,20.0,-80.0,4.0,1",
        f"{_at(0)},32.0,-102.0,100.0,10.0,-90.0,0.0,1",
        f"{_at(5)},32.1,-102.2,110.0,15.0,-85.0,2.0,1",
    ])
    rows = _read_telemetry(p)
    assert [r["t"] for r in rows] == sorted(r["t"] for r in rows)
