"""Tests for :mod:`tnv.solar_position`.

The astronomy is checked against **analytically derivable** anchors rather than
against this module's own output — a test that only compares the code to itself
would pass just as happily with a broken algorithm.

The timezone tests are the load-bearing ones. See the module docstring: on the real
block-072 frames, reading ``DateTimeOriginal`` as UTC produced a 49° error that still
looked like a plausible sun elevation. The tests below pin the refusal to guess.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from tnv.solar_position import (
    DEFAULT_SAMPLE_SIZE,
    FlightSunElevation,
    _parse_utc_at_exposure,
    _sample_indices,
    derive_flight_sun_elevation,
    sun_elevation_deg,
)


# --------------------------------------------------------------------------
# The astronomy, against independent anchors
# --------------------------------------------------------------------------

def _peak_elevation(lat: float, lon: float, date: tuple[int, int, int]) -> float:
    """Highest elevation on a given date, sampled at 2-minute resolution."""
    y, m, d = date
    return max(
        sun_elevation_deg(lat, lon, datetime(y, m, d, h, mi, tzinfo=timezone.utc))
        for h in range(24)
        for mi in range(0, 60, 2)
    )


def test_solar_noon_peak_matches_declination_geometry():
    """Peak elevation ≈ 90 - |latitude - declination|.

    This is the independent check: the identity comes from spherical geometry, not
    from this implementation. Permian block 072 on 2026-07-31, where declination is
    ~+18.2°, so the peak should sit near 90 - (32.11 - 18.2) = 76.1°.
    """
    peak = _peak_elevation(32.112523, -102.555729, (2026, 7, 31))
    assert peak == pytest.approx(76.1, abs=0.5)


def test_tropic_of_cancer_at_summer_solstice_is_overhead():
    """The sun is directly overhead at the Tropic of Cancer on the solstice."""
    peak = _peak_elevation(23.44, 0.0, (2026, 6, 21))
    assert peak == pytest.approx(90.0, abs=0.6)


def test_equator_at_equinox_is_overhead():
    peak = _peak_elevation(0.0, 0.0, (2026, 3, 20))
    assert peak == pytest.approx(90.0, abs=0.7)


def test_polar_night_gives_negative_elevation():
    """Above the Arctic Circle at the winter solstice the sun never rises."""
    peak = _peak_elevation(78.0, 15.0, (2026, 12, 21))
    assert peak < 0.0


def test_southern_hemisphere_peaks_in_december():
    """Guards against a sign error in declination that a one-hemisphere test misses."""
    december = _peak_elevation(-33.9, 151.2, (2026, 12, 21))
    june = _peak_elevation(-33.9, 151.2, (2026, 6, 21))
    assert december > june


def test_longitude_shifts_solar_noon_by_four_minutes_per_degree():
    """Solar noon moves ~4 min per degree of longitude — pins the hour-angle term."""
    def noon_minute(lon: float) -> float:
        best = max(
            (sun_elevation_deg(40.0, lon, datetime(2026, 5, 15, h, mi, tzinfo=timezone.utc)), h * 60 + mi)
            for h in range(24)
            for mi in range(0, 60, 1)
        )
        return best[1]

    assert noon_minute(-15.0) - noon_minute(0.0) == pytest.approx(60.0, abs=3.0)


def test_refraction_lifts_the_horizon_by_about_half_a_degree():
    """At a geometric horizon the standard refraction correction is ~34 arcmin."""
    from tnv.solar_position import _refraction_deg
    assert _refraction_deg(0.0) == pytest.approx(0.48, abs=0.05)
    assert _refraction_deg(89.0) == 0.0


# --------------------------------------------------------------------------
# Timezone handling — the part that fails silently
# --------------------------------------------------------------------------

def test_naive_datetime_is_rejected():
    """A naive timestamp is the dangerous input; it must raise, not be assumed UTC."""
    with pytest.raises(ValueError):
        sun_elevation_deg(32.11, -102.56, datetime(2026, 7, 31, 17, 35, 43))


def test_local_clock_vs_utc_is_a_large_silent_error():
    """The measured block-072 case: the two timestamps differ by 4 h and ~49°.

    Both outputs look like plausible sun elevations, which is exactly why this
    cannot be left to a fallback that guesses.
    """
    lat, lon = 32.112523, -102.555729
    correct = sun_elevation_deg(lat, lon, datetime(2026, 7, 31, 17, 35, 43, tzinfo=timezone.utc))
    from_local_clock = sun_elevation_deg(lat, lon, datetime(2026, 7, 31, 13, 35, 26, tzinfo=timezone.utc))

    assert correct == pytest.approx(67.0, abs=1.0)
    assert from_local_clock == pytest.approx(17.6, abs=1.0)
    # The gate is 30.0: the correct value passes, the naive one would block the flight.
    assert correct >= 30.0 > from_local_clock


def test_parse_utc_at_exposure_real_format():
    parsed = _parse_utc_at_exposure("2026-07-31T17:35:43.946221")
    assert parsed == datetime(2026, 7, 31, 17, 35, 43, 946221, tzinfo=timezone.utc)
    assert parsed.tzinfo is timezone.utc


@pytest.mark.parametrize("raw", ["", "   ", "not-a-date", "2026:07:31"])
def test_parse_utc_at_exposure_returns_none_rather_than_guessing(raw):
    assert _parse_utc_at_exposure(raw) is None


def test_parse_utc_at_exposure_accepts_trailing_z():
    assert _parse_utc_at_exposure("2026-07-31T17:35:43Z") == datetime(
        2026, 7, 31, 17, 35, 43, tzinfo=timezone.utc)


# --------------------------------------------------------------------------
# Sampling
# --------------------------------------------------------------------------

def test_sample_always_includes_first_and_last_frame():
    """The minimum elevation lives at an endpoint, so endpoints must be sampled."""
    idx = _sample_indices(2000, 25)
    assert idx[0] == 0
    assert idx[-1] == 1999
    assert len(idx) <= 25


def test_sample_smaller_than_requested_returns_everything():
    assert _sample_indices(3, 25) == [0, 1, 2]


# --------------------------------------------------------------------------
# Deriving from a folder — every failure returns None, never a guess
# --------------------------------------------------------------------------

def _write_fake_frames(tmp_path: Path, n: int = 3) -> Path:
    folder = tmp_path / "frames"
    folder.mkdir()
    for i in range(n):
        (folder / f"DJI_2026073113{i:04d}_T.JPG").write_bytes(b"not-a-real-jpeg")
    return folder


def test_missing_directory_returns_none(tmp_path):
    assert derive_flight_sun_elevation(tmp_path / "nope") is None


def test_empty_directory_returns_none(tmp_path):
    (tmp_path / "frames").mkdir()
    assert derive_flight_sun_elevation(tmp_path / "frames") is None


def test_frames_without_utc_tag_return_none(monkeypatch, tmp_path):
    """🔴 THE REGRESSION TEST: DateTimeOriginal must NOT be used as a fallback.

    A frame carrying a perfectly good local timestamp and good GPS still yields
    None, because the local clock is not UTC and cannot be converted safely. The
    caller then asks the operator, which is today's behaviour.
    """
    folder = _write_fake_frames(tmp_path)
    import thermography.extract.solar.rjpeg as rjpeg

    monkeypatch.setattr(rjpeg, "read_exif", lambda p: {
        "EXIF DateTimeOriginal": "2026:07:31 13:35:26",   # present, and a trap
        "drone-dji:GpsLatitude": "+32.112523330",
        "drone-dji:GpsLongitude": "-102.555729301",
    })
    assert derive_flight_sun_elevation(folder) is None


def test_frames_without_gps_return_none(monkeypatch, tmp_path):
    folder = _write_fake_frames(tmp_path)
    import thermography.extract.solar.rjpeg as rjpeg

    monkeypatch.setattr(rjpeg, "read_exif", lambda p: {
        "drone-dji:UTCAtExposure": "2026-07-31T17:35:43.946221",
    })
    assert derive_flight_sun_elevation(folder) is None


def test_unreadable_frames_do_not_crash_the_derivation(monkeypatch, tmp_path):
    """One corrupt frame must not take down a 2,000-frame flight."""
    folder = _write_fake_frames(tmp_path, n=4)
    import thermography.extract.solar.rjpeg as rjpeg
    calls = {"n": 0}

    def flaky(path):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("truncated file")
        return {
            "drone-dji:UTCAtExposure": "2026-07-31T17:35:43.946221",
            "drone-dji:GpsLatitude": "+32.112523330",
            "drone-dji:GpsLongitude": "-102.555729301",
        }

    monkeypatch.setattr(rjpeg, "read_exif", flaky)
    result = derive_flight_sun_elevation(folder)
    assert result is not None
    assert result.n_frames_used == 3


def test_derivation_reports_the_minimum_as_the_gate_value(monkeypatch, tmp_path):
    """The IEC criterion is a floor, so the gate value must be the min, not the mean."""
    folder = _write_fake_frames(tmp_path, n=3)
    import thermography.extract.solar.rjpeg as rjpeg

    # Three times spanning the afternoon: elevation falls as the flight goes on.
    stamps = iter([
        "2026-07-31T17:35:43",
        "2026-07-31T20:35:43",
        "2026-07-31T23:35:43",
    ])
    monkeypatch.setattr(rjpeg, "read_exif", lambda p: {
        "drone-dji:UTCAtExposure": next(stamps),
        "drone-dji:GpsLatitude": "+32.112523330",
        "drone-dji:GpsLongitude": "-102.555729301",
    })

    result = derive_flight_sun_elevation(folder)
    assert result is not None
    assert result.gate_value_deg == result.min_deg
    assert result.min_deg < result.median_deg < result.max_deg
    assert result.n_frames_used == 3


def test_summary_mentions_the_provenance(monkeypatch, tmp_path):
    """The operator must be able to see WHERE the number came from."""
    folder = _write_fake_frames(tmp_path, n=2)
    import thermography.extract.solar.rjpeg as rjpeg
    monkeypatch.setattr(rjpeg, "read_exif", lambda p: {
        "drone-dji:UTCAtExposure": "2026-07-31T17:35:43",
        "drone-dji:GpsLatitude": "+32.112523330",
        "drone-dji:GpsLongitude": "-102.555729301",
    })
    result = derive_flight_sun_elevation(folder)
    assert result is not None
    assert "UTCAtExposure" in result.summary()
