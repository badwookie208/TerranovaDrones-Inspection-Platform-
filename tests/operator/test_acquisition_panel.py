from __future__ import annotations

"""Tests for the acquisition panel — irradiance readings table + chart."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")
pytest.importorskip("matplotlib")

from terranova_operator.screens.intake_panels.acquisition import (
    IEC_IRRADIANCE_THRESHOLD_W_PER_M2,
    AcquisitionPanel,
)
from terranova_operator.services.intake_draft import IntakeDraft, IrradianceReading


def test_panel_renders_with_zero_readings_by_default(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._table.rowCount() == 0


def test_add_reading_appends_a_row(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._add_reading()
    assert panel._table.rowCount() == 1
    assert panel._table.item(0, 0).text() == "09:30"


def test_default_next_time_advances_by_30_min(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._add_reading()  # 09:30
    panel._add_reading()  # 10:00
    panel._add_reading()  # 10:30
    times = [panel._table.item(r, 0).text() for r in range(panel._table.rowCount())]
    assert times == ["09:30", "10:00", "10:30"]


def test_default_next_time_wraps_past_midnight(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    from PySide6.QtWidgets import QTableWidgetItem

    panel._table.insertRow(0)
    panel._table.setItem(0, 0, QTableWidgetItem("23:45"))
    panel._table.setItem(0, 1, QTableWidgetItem("0"))
    panel._add_reading()  # +30 min -> 00:15
    assert panel._table.item(1, 0).text() == "00:15"


def test_remove_selected_reading_drops_row(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._add_reading()
    panel._add_reading()
    panel._table.selectRow(0)
    panel._remove_selected_reading()
    assert panel._table.rowCount() == 1


def test_apply_to_draft_captures_readings_and_acquisition_fields(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._add_reading()
    panel._add_reading()
    panel._table.item(0, 1).setText("720")
    panel._table.item(1, 1).setText("880")
    panel._ambient_takeoff.setValue(22.5)
    panel._wind_avg.setValue(2.4)
    panel._reflected_temp.setValue(-25.0)
    panel._notes_edit.setText("scattered cirrus")

    draft = IntakeDraft(short_id="acq-x")
    panel.apply_to_draft(draft)
    assert len(draft.irradiance_readings) == 2
    assert draft.irradiance_readings[0] == IrradianceReading(time="09:30", w_per_m2=720)
    assert draft.ambient_c_takeoff == 22.5
    assert draft.wind_avg_m_per_s == 2.4
    assert draft.reflected_temp_c == -25.0
    assert draft.acquisition_notes == "scattered cirrus"


def test_populate_from_draft_seeds_the_table(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    draft = IntakeDraft(
        short_id="acq-y",
        irradiance_readings=[
            IrradianceReading(time="08:00", w_per_m2=200),
            IrradianceReading(time="08:30", w_per_m2=420),
            IrradianceReading(time="09:00", w_per_m2=640),
            IrradianceReading(time="09:30", w_per_m2=820),
        ],
        ambient_c_takeoff=17.0,
        wind_avg_m_per_s=1.8,
    )
    panel.populate_from_draft(draft)
    assert panel._table.rowCount() == 4
    times = [panel._table.item(r, 0).text() for r in range(4)]
    assert times == ["08:00", "08:30", "09:00", "09:30"]
    assert panel._ambient_takeoff.value() == pytest.approx(17.0)


def test_iec_threshold_constant_matches_design():
    assert IEC_IRRADIANCE_THRESHOLD_W_PER_M2 == 600
