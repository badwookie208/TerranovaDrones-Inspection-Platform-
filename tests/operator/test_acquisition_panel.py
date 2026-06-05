from __future__ import annotations

"""Tests for the acquisition panel — irradiance readings table + chart."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")
pytest.importorskip("matplotlib")

from datetime import datetime, timedelta, timezone

from terranova_operator.screens.intake_panels.acquisition import (
    CALIBRATION_STALE_AFTER_DAYS,
    IEC_IRRADIANCE_THRESHOLD_W_PER_M2,
    AcquisitionPanel,
    _calibration_warning,
)
from terranova_operator.services.intake_draft import (
    DEFAULT_EMISSIVITY_PV_GLASS,
    EMISSIVITY_VALID_MAX,
    EMISSIVITY_VALID_MIN,
    IntakeDraft,
    IrradianceReading,
)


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


# ----------------------------------------------------------------------
# Calibration section (PR α of the camera-calibration arc)
# ----------------------------------------------------------------------


def test_emissivity_spin_defaults_to_iec_pv_glass(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._emissivity_spin.value() == DEFAULT_EMISSIVITY_PV_GLASS == 0.88


def test_emissivity_spin_range_matches_iec_valid_band(qtbot):
    """Out-of-range entry should be impossible at the UI layer — the
    spinbox itself enforces [0.80, 0.95] so we don't need a separate
    submit-time validator."""
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._emissivity_spin.minimum() == EMISSIVITY_VALID_MIN == 0.80
    assert panel._emissivity_spin.maximum() == EMISSIVITY_VALID_MAX == 0.95


def test_apply_to_draft_captures_calibration_fields(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._emissivity_spin.setValue(0.91)
    panel._rh_spin.setValue(42.0)
    panel._pressure_spin.setValue(1013.0)
    panel._distance_spin.setValue(38.5)
    panel._sensor_cal_id_edit.setText("FLIR-ITC-2025-1138")
    panel._cal_date_edit.setText("2025-11-04")
    panel._nuc_date_edit.setText("2026-05-31")

    draft = IntakeDraft(short_id="cal-x")
    panel.apply_to_draft(draft)
    assert draft.emissivity == 0.91
    assert draft.rh_percent == 42.0
    assert draft.pressure_hpa == 1013.0
    assert draft.distance_to_target_m == 38.5
    assert draft.sensor_calibration_id == "FLIR-ITC-2025-1138"
    assert draft.calibration_date_utc == "2025-11-04"
    assert draft.nuc_last_done_utc == "2026-05-31"


def test_populate_from_draft_seeds_calibration_fields(qtbot):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    draft = IntakeDraft(
        short_id="cal-y",
        emissivity=0.87,
        rh_percent=51.0,
        pressure_hpa=987.0,
        distance_to_target_m=42.0,
        sensor_calibration_id="MX-2026-0001",
        calibration_date_utc="2026-01-15",
        nuc_last_done_utc="2026-06-04",
    )
    panel.populate_from_draft(draft)
    assert panel._emissivity_spin.value() == pytest.approx(0.87)
    assert panel._rh_spin.value() == pytest.approx(51.0)
    assert panel._pressure_spin.value() == pytest.approx(987.0)
    assert panel._distance_spin.value() == pytest.approx(42.0)
    assert panel._sensor_cal_id_edit.text() == "MX-2026-0001"
    assert panel._cal_date_edit.text() == "2026-01-15"
    assert panel._nuc_date_edit.text() == "2026-06-04"


def test_calibration_warning_fires_for_stale_cal_date():
    """A calibration date older than the 2-year IEC recommendation
    produces a warning string mentioning years and the IEC threshold."""
    now = datetime(2026, 6, 5, tzinfo=timezone.utc)
    stale = (now - timedelta(days=CALIBRATION_STALE_AFTER_DAYS + 30)).strftime("%Y-%m-%d")
    warning = _calibration_warning(stale, now)
    assert warning != ""
    assert "2 years" in warning or "≤ 2" in warning


def test_calibration_warning_silent_when_recent_or_empty_or_garbage():
    """Three cases all return empty: a fresh cal date, an empty field,
    and a garbage non-parseable string (operator typing). We don't
    want to nag the operator before they've filled the field in."""
    now = datetime(2026, 6, 5, tzinfo=timezone.utc)
    recent = (now - timedelta(days=180)).strftime("%Y-%m-%d")
    assert _calibration_warning(recent, now) == ""
    assert _calibration_warning("", now) == ""
    assert _calibration_warning("not a date", now) == ""


def test_cal_date_field_drives_warning_visibility(qtbot):
    """The warning label is hidden by default, lights up once the
    operator types a stale date, and goes back to hidden once they
    clear the field. Uses isHidden() instead of isVisible() because
    qtbot panels aren't actually shown on screen — isVisible() always
    returns False even after setVisible(True), but isHidden() tracks
    the explicit setVisible() state we care about."""
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._cal_warning_label.isHidden() is True

    panel._cal_date_edit.setText("2020-01-01")
    assert panel._cal_warning_label.isHidden() is False
    assert panel._cal_warning_label.text() != ""

    panel._cal_date_edit.setText("")
    assert panel._cal_warning_label.isHidden() is True
