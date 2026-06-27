"""Tests for ``terranova_operator.models.aircraft_model.AircraftTableModel``.

PR β of the G7 arc. Lightweight unit tests for the Qt table model
that backs :class:`AircraftScreen`. Heavier integration coverage
lives in test_aircraft_screen.py.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6", reason="PySide6 not installed")

from PySide6.QtCore import Qt

from tnv.aircraft_profiles import AircraftProfile

from terranova_operator.models.aircraft_model import (
    COLUMN_CAL_DATE,
    COLUMN_LABEL,
    COLUMN_MODEL,
    COLUMN_NUC,
    COLUMN_SERIAL,
    COLUMN_STATUS,
    AircraftTableModel,
)


def test_empty_model_has_zero_rows():
    model = AircraftTableModel()
    assert model.rowCount() == 0


def test_column_count_matches_header_set():
    model = AircraftTableModel()
    assert model.columnCount() == 6


def test_header_data_returns_expected_labels():
    model = AircraftTableModel()
    headers = [
        model.headerData(c, Qt.Orientation.Horizontal)
        for c in range(model.columnCount())
    ]
    assert headers == [
        "Aircraft", "Serial", "Model", "Last NUC",
        "Last factory cal", "Status",
    ]


def test_set_data_resets_rows():
    model = AircraftTableModel()
    model.set_data([AircraftProfile(serial="SN1", model="M3T")])
    assert model.rowCount() == 1
    model.set_data([])
    assert model.rowCount() == 0


def test_data_returns_display_label_for_label_column_with_display_name():
    model = AircraftTableModel([
        AircraftProfile(serial="SN1", model="M3T", display_name="Charlie"),
    ])
    label = model.data(model.index(0, COLUMN_LABEL))
    assert label == "Charlie"


def test_data_falls_back_to_serial_for_label_column_when_no_display_name():
    model = AircraftTableModel([
        AircraftProfile(serial="SN1", model="M3T"),
    ])
    label = model.data(model.index(0, COLUMN_LABEL))
    assert label == "SN1"


def test_data_returns_serial_model_nuc_caldate_status_in_columns():
    model = AircraftTableModel([
        AircraftProfile(
            serial="SN1", model="H20T",
            nuc_last_done_utc="2026-06-21T18:30:00Z",
            calibration_date_utc="2024-07-15",
        ),
    ])
    assert model.data(model.index(0, COLUMN_SERIAL)) == "SN1"
    assert model.data(model.index(0, COLUMN_MODEL)) == "H20T"
    assert (
        model.data(model.index(0, COLUMN_NUC))
        == "2026-06-21T18:30:00Z"
    )
    assert model.data(model.index(0, COLUMN_CAL_DATE)) == "2024-07-15"
    assert model.data(model.index(0, COLUMN_STATUS)) == "Active"


def test_data_status_column_reflects_decommissioned():
    model = AircraftTableModel([
        AircraftProfile(
            serial="SN1", model="M3T",
            decommissioned_at_utc="2026-05-01",
        ),
    ])
    status = model.data(model.index(0, COLUMN_STATUS))
    assert status == "Decommissioned 2026-05-01"


def test_aircraft_at_returns_underlying_profile():
    p = AircraftProfile(serial="SN1", model="M3T")
    model = AircraftTableModel([p])
    assert model.aircraft_at(0) is p


def test_aircraft_at_returns_none_for_out_of_range():
    model = AircraftTableModel([AircraftProfile(serial="SN1", model="M3T")])
    assert model.aircraft_at(-1) is None
    assert model.aircraft_at(99) is None


def test_data_returns_none_for_non_display_role():
    """Non-display roles (decoration, tooltip, etc.) should return
    None so Qt's default handling kicks in."""
    model = AircraftTableModel([AircraftProfile(serial="SN1", model="M3T")])
    assert (
        model.data(model.index(0, COLUMN_LABEL), Qt.ItemDataRole.ToolTipRole)
        is None
    )
