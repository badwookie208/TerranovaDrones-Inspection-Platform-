"""Tests for ``terranova_operator.screens.aircraft_form.AircraftFormDialog``.

PR β of the G7 arc. Covers:

* Create mode: fields blank, serial editable
* Edit mode: fields populated, serial read-only, decommissioned
  field preserved on save
* Validation: required serial + required model; lightweight ISO
  date format check on cal date + NUC; status label surfaces
  errors
* ValidationHintWidget fires for stale cal date (>2y) + NUC
  thresholds (>7d yellow, >30d red)
* Save → emits aircraftSaved with the serial + closes dialog
* Save with serial collision → status label shows error, dialog
  stays open
* Emissivity spin box clamps to [0.80, 0.95]
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("PySide6", reason="PySide6 not installed")
pytest.importorskip("pytestqt", reason="pytest-qt not installed")

from tnv.aircraft_profiles import (
    AircraftProfile,
    load_profiles,
    save_profiles,
)

from terranova_operator.screens.aircraft_form import AircraftFormDialog


# ---------------------------------------------------------------------------
# Create mode
# ---------------------------------------------------------------------------


def test_create_mode_serial_field_editable(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert dialog._serial.isReadOnly() is False
    assert dialog._serial.text() == ""


def test_create_mode_emissivity_defaults_to_0_88(qtbot, tmp_path):
    """IEC TS 62446-3 §6.2 / Annex A PV-glass default."""
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert dialog._emissivity.value() == pytest.approx(0.88)


def test_create_mode_title_is_new_aircraft(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "New aircraft"


# ---------------------------------------------------------------------------
# Edit mode
# ---------------------------------------------------------------------------


def test_edit_mode_serial_field_is_read_only(qtbot, tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    dialog = AircraftFormDialog(tmp_path, serial_to_edit="SN1")
    qtbot.addWidget(dialog)
    assert dialog._serial.isReadOnly() is True


def test_edit_mode_populates_fields_from_existing_profile(qtbot, tmp_path):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="H20T", display_name="Bravo",
                emissivity=0.92, sensor_calibration_id="DJI-2024",
                calibration_date_utc="2024-07-15",
                nuc_last_done_utc="2026-06-21T18:30:00Z",
                distance_to_target_m=45.0, notes="some notes",
            ),
        ],
        tmp_path,
    )
    dialog = AircraftFormDialog(tmp_path, serial_to_edit="SN1")
    qtbot.addWidget(dialog)
    assert dialog._serial.text() == "SN1"
    assert dialog._model.currentText() == "H20T"
    assert dialog._display_name.text() == "Bravo"
    assert dialog._emissivity.value() == pytest.approx(0.92)
    assert dialog._sensor_calibration_id.text() == "DJI-2024"
    assert dialog._calibration_date_utc.text() == "2024-07-15"
    assert dialog._nuc_last_done_utc.text() == "2026-06-21T18:30:00Z"
    assert dialog._distance_to_target_m.value() == pytest.approx(45.0)
    assert dialog._notes.toPlainText() == "some notes"


def test_edit_mode_title_includes_serial(qtbot, tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    dialog = AircraftFormDialog(tmp_path, serial_to_edit="SN1")
    qtbot.addWidget(dialog)
    assert "SN1" in dialog.windowTitle()


def test_edit_mode_preserves_decommissioned_field_on_save(qtbot, tmp_path):
    """Operator might edit notes on a decommissioned aircraft for
    the audit trail; the form should NOT silently re-activate it."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )
    dialog = AircraftFormDialog(tmp_path, serial_to_edit="SN1")
    qtbot.addWidget(dialog)
    dialog._notes.setPlainText("post-decommission note")

    with patch(
        "terranova_operator.screens.aircraft_form._get_audit_emit",
        return_value=lambda **_: None,
    ):
        dialog._on_save()

    on_disk = load_profiles(tmp_path)
    assert on_disk[0].decommissioned_at_utc == "2026-05-01"
    assert on_disk[0].is_active is False
    assert on_disk[0].notes == "post-decommission note"


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_save_blocks_when_serial_blank(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._on_save()
    assert "Serial is required" in dialog._status_label.text()
    # No file written.
    assert load_profiles(tmp_path) == []


def test_save_blocks_when_calibration_date_malformed(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("SN1")
    dialog._calibration_date_utc.setText("not-a-date")
    dialog._on_save()
    assert "Factory cal date" in dialog._status_label.text()
    assert load_profiles(tmp_path) == []


def test_save_blocks_when_nuc_malformed(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("SN1")
    dialog._nuc_last_done_utc.setText("garbage timestamp")
    dialog._on_save()
    assert "Last NUC" in dialog._status_label.text()
    assert load_profiles(tmp_path) == []


def test_save_surfaces_serial_collision_in_status_label(qtbot, tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("SN1")
    dialog._on_save()
    assert "already in use" in dialog._status_label.text()
    # File stays as the original single profile.
    assert len(load_profiles(tmp_path)) == 1


# ---------------------------------------------------------------------------
# Hints (ValidationHintWidget)
# ---------------------------------------------------------------------------


def test_cal_date_hint_fires_for_stale_date(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    # 2024-01-01 is ~30 months back from today → stale.
    dialog._calibration_date_utc.setText("2024-01-01")
    assert dialog._cal_date_hint.is_visible() is True
    assert "2 years" in dialog._cal_date_hint.text()


def test_cal_date_hint_clears_for_recent_date(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._calibration_date_utc.setText("2026-01-01")
    assert dialog._cal_date_hint.is_visible() is False


def test_cal_date_hint_clears_for_blank(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._calibration_date_utc.setText("2024-01-01")
    assert dialog._cal_date_hint.is_visible() is True
    dialog._calibration_date_utc.setText("")
    assert dialog._cal_date_hint.is_visible() is False


def test_nuc_hint_fires_red_for_very_stale(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._nuc_last_done_utc.setText("2026-01-01")  # > 30d
    assert dialog._nuc_hint.is_visible() is True
    # Red threshold message references the 30-day window.
    assert "30 days" in dialog._nuc_hint.text()


def test_nuc_hint_clears_for_blank(qtbot, tmp_path):
    """A fresh profile with no NUC date should not flash an alarming
    hint — operator might genuinely not know the last NUC date."""
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    assert dialog._nuc_hint.is_visible() is False


# ---------------------------------------------------------------------------
# Save → signal + close
# ---------------------------------------------------------------------------


def test_save_happy_path_emits_signal_and_closes(qtbot, tmp_path):
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._serial.setText("SN1")

    with patch(
        "terranova_operator.screens.aircraft_form._get_audit_emit",
        return_value=lambda **_: None,
    ):
        with qtbot.waitSignal(dialog.aircraftSaved, timeout=1000) as blocker:
            dialog._on_save()

    assert blocker.args == ["SN1"]
    # accept() was called.
    assert dialog.result() == dialog.DialogCode.Accepted
    # On disk.
    assert load_profiles(tmp_path) == [
        AircraftProfile(serial="SN1", model="M3T"),
    ]


# ---------------------------------------------------------------------------
# Emissivity range clamp
# ---------------------------------------------------------------------------


def test_emissivity_spin_box_clamps_to_iec_pv_glass_range(qtbot, tmp_path):
    """Per the camera-cal arc precedent, emissivity is clamped to
    [0.80, 0.95]. The spin box must enforce this even if the
    operator types a value out of range."""
    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    dialog._emissivity.setValue(2.0)
    assert dialog._emissivity.value() <= 0.95
    dialog._emissivity.setValue(0.1)
    assert dialog._emissivity.value() >= 0.80


# ---------------------------------------------------------------------------
# Model combo populated from canonical MODELS list
# ---------------------------------------------------------------------------


def test_model_combo_lists_all_canonical_models(qtbot, tmp_path):
    """The combo must mirror tnv.aircraft_profiles.MODELS verbatim
    so a drift between the data layer's allowed set + the GUI
    options surfaces as a test failure."""
    from tnv.aircraft_profiles import MODELS

    dialog = AircraftFormDialog(tmp_path)
    qtbot.addWidget(dialog)
    combo_items = [
        dialog._model.itemText(i) for i in range(dialog._model.count())
    ]
    assert combo_items == list(MODELS)
