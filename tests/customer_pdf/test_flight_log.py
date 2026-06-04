from __future__ import annotations

"""Tests for the FlightLog abstraction."""

from pathlib import Path

import pytest

from tnv.customer_pdf.flight_log import FlightLog, FlightLogEntry


@pytest.fixture
def sample_csv(tmp_path: Path) -> Path:
    path = tmp_path / "log.csv"
    path.write_text(
        "timestamp,latitude,longitude,altitude\n"
        "2026-05-31T14:00:00Z,31.6000,-103.5000,1100\n"
        "2026-05-31T14:00:10Z,31.6010,-103.5010,1105\n"
        "2026-05-31T14:00:20Z,31.6020,-103.5020,1110\n",
        encoding="utf-8",
    )
    return path


def test_from_csv_loads_three_entries(sample_csv: Path):
    log = FlightLog.from_csv(sample_csv)
    assert len(log) == 3


def test_at_returns_nearest_entry(sample_csv: Path):
    log = FlightLog.from_csv(sample_csv)
    # 14:00:11 → should pick 14:00:10 (1 second away vs 9 seconds away)
    entry = log.at("2026-05-31T14:00:11Z")
    assert entry is not None
    assert entry.timestamp == "2026-05-31T14:00:10Z"
    assert entry.lat == pytest.approx(31.6010)


def test_at_returns_first_entry_when_target_before_log(sample_csv: Path):
    log = FlightLog.from_csv(sample_csv)
    entry = log.at("2026-05-31T13:00:00Z")
    assert entry is not None
    assert entry.timestamp == "2026-05-31T14:00:00Z"


def test_at_returns_last_entry_when_target_after_log(sample_csv: Path):
    log = FlightLog.from_csv(sample_csv)
    entry = log.at("2026-05-31T15:00:00Z")
    assert entry is not None
    assert entry.timestamp == "2026-05-31T14:00:20Z"


def test_empty_log_returns_none():
    log = FlightLog([])
    assert log.at("2026-05-31T14:00:00Z") is None


def test_bad_timestamp_returns_none(sample_csv: Path):
    log = FlightLog.from_csv(sample_csv)
    assert log.at("not-a-timestamp") is None
    assert log.at("") is None


def test_naive_timestamp_treated_as_utc(sample_csv: Path):
    log = FlightLog.from_csv(sample_csv)
    # No Z → naive parse → assumed UTC by _parse_ts.
    entry = log.at("2026-05-31T14:00:11")
    assert entry is not None
    assert entry.timestamp == "2026-05-31T14:00:10Z"


def test_csv_row_with_missing_cells_is_skipped(tmp_path: Path):
    path = tmp_path / "messy.csv"
    path.write_text(
        "timestamp,latitude,longitude,altitude\n"
        "2026-05-31T14:00:00Z,31.6000,-103.5000,1100\n"
        ",31.6010,-103.5010,1105\n"          # missing timestamp
        "2026-05-31T14:00:20Z,,-103.5020,1110\n"  # missing lat
        "2026-05-31T14:00:30Z,31.6030,-103.5030,1115\n",
        encoding="utf-8",
    )
    log = FlightLog.from_csv(path)
    assert len(log) == 2


def test_csv_row_with_non_numeric_lat_lon_is_skipped(tmp_path: Path):
    path = tmp_path / "messy.csv"
    path.write_text(
        "timestamp,latitude,longitude,altitude\n"
        "2026-05-31T14:00:00Z,abc,-103.5000,1100\n"
        "2026-05-31T14:00:10Z,31.6010,-103.5010,1105\n",
        encoding="utf-8",
    )
    log = FlightLog.from_csv(path)
    assert len(log) == 1


def test_csv_omits_altitude_column(tmp_path: Path):
    path = tmp_path / "no_alt.csv"
    path.write_text(
        "timestamp,latitude,longitude\n"
        "2026-05-31T14:00:00Z,31.6000,-103.5000\n",
        encoding="utf-8",
    )
    log = FlightLog.from_csv(path, elevation_col=None)
    entry = log.at("2026-05-31T14:00:00Z")
    assert entry is not None
    assert entry.elevation_m is None


def test_entry_dataclass_immutable():
    entry = FlightLogEntry(timestamp="2026-05-31T14:00:00Z", lat=1.0, lon=2.0)
    with pytest.raises(Exception):  # frozen=True → FrozenInstanceError
        entry.lat = 99.0  # type: ignore[misc]
