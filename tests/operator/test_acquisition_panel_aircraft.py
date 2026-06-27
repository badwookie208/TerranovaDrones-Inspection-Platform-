"""Tests for the G7 PR γ aircraft picker on the AcquisitionPanel.

PR γ of the G7 arc — closes the arc end-to-end. Covers:

* Picker has "(none)" as row 0 + every active profile after
* Decommissioned profiles are NOT in the picker
* Selecting a profile autofills the five fields
  (emissivity / sensor_calibration_id / calibration_date_utc /
  nuc_last_done_utc / distance_to_target_m) AND emits the
  ``acquisition.aircraft_profile_applied`` event
* Selecting "(none)" CLEARS the five autofill-eligible fields +
  clears the cache + does NOT emit
* The three non-autofilled atmospheric fields (rh_percent,
  pressure_hpa, reflected_temp_c) are untouched by autofill /
  clear (G7 Q3: site-meteorological, stay hand-edited)
* Initial selection defaults to last-used aircraft from the cache
* Initial population doesn't emit (signal-suspended)
* Stale-cal warning re-renders after autofill (cal_date may have
  changed under the suspend_signals path)
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("PySide6", reason="PySide6 not installed")
pytest.importorskip("pytestqt", reason="pytest-qt not installed")

from tnv.aircraft_profiles import AircraftProfile, save_profiles
from tnv.last_aircraft_cache import save_last_aircraft

from terranova_operator.screens.intake_panels.acquisition import (
    AcquisitionPanel,
)


@pytest.fixture
def isolated_user_home(tmp_path, monkeypatch):
    """Point ``~`` at tmp_path so the cache lives in test scope."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def isolated_repo_root(tmp_path, monkeypatch):
    """Point locate_repo_root() at a fresh tmp_path so profile
    reads / audit writes go to test scope, not the real repo."""
    repo = tmp_path / "_isolated_repo"
    repo.mkdir()
    monkeypatch.setattr(
        "terranova_operator.services.config.locate_repo_root",
        lambda: repo,
    )
    monkeypatch.setattr(
        "terranova_operator.screens.intake_panels.acquisition.locate_repo_root",
        lambda: repo,
        raising=False,
    )
    return repo


@pytest.fixture
def emit_recorder(monkeypatch):
    """Patch tnv.audit_log.emit_platform_event into a recorder."""
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    monkeypatch.setattr(
        "tnv.audit_log.emit_platform_event", _record,
    )
    return emitted


# ---------------------------------------------------------------------------
# Picker contents
# ---------------------------------------------------------------------------


def test_picker_has_none_as_row_zero(
    qtbot, isolated_user_home, isolated_repo_root,
):
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.count() >= 1
    assert "none" in panel._aircraft_picker.itemText(0).lower()
    assert panel._aircraft_picker.itemData(0) == ""


def test_picker_lists_active_profiles_after_none(
    qtbot, isolated_user_home, isolated_repo_root,
):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T", display_name="Charlie"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.count() == 3  # (none) + 2 active
    serials = [
        panel._aircraft_picker.itemData(i)
        for i in range(panel._aircraft_picker.count())
    ]
    assert serials == ["", "SN1", "SN2"]


def test_picker_excludes_decommissioned_profiles(
    qtbot, isolated_user_home, isolated_repo_root,
):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(
                serial="SN2", model="H20T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.count() == 2  # (none) + 1 active
    serials = [
        panel._aircraft_picker.itemData(i)
        for i in range(panel._aircraft_picker.count())
    ]
    assert "SN2" not in serials


# ---------------------------------------------------------------------------
# Initial selection from last-used cache
# ---------------------------------------------------------------------------


def test_initial_selection_defaults_to_last_used_serial(
    qtbot, isolated_user_home, isolated_repo_root,
):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        isolated_repo_root,
    )
    save_last_aircraft("SN2")
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.currentData() == "SN2"


def test_initial_selection_defaults_to_none_when_cache_empty(
    qtbot, isolated_user_home, isolated_repo_root,
):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.currentIndex() == 0
    assert panel._aircraft_picker.currentData() == ""


def test_initial_selection_falls_back_to_none_when_cache_serial_unknown(
    qtbot, isolated_user_home, isolated_repo_root,
):
    """A decommissioned-since-last-use scenario: cache points at
    serial X but X is no longer active. Picker falls back to (none)."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    save_last_aircraft("DECOMMISSIONED-LONG-AGO")
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert panel._aircraft_picker.currentIndex() == 0


def test_initial_population_does_not_emit_audit(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """Booting the panel with a cached last-used aircraft must NOT
    fire the audit event — emit only on operator-initiated picks."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T", emissivity=0.92)],
        isolated_repo_root,
    )
    save_last_aircraft("SN1")
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    assert emit_recorder == []


# ---------------------------------------------------------------------------
# Autofill on selection
# ---------------------------------------------------------------------------


def test_picking_aircraft_autofills_five_calibration_fields(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
                emissivity=0.92,
                sensor_calibration_id="DJI-2024Q3-1245",
                calibration_date_utc="2024-07-15",
                nuc_last_done_utc="2026-06-21T18:30:00Z",
                distance_to_target_m=45.0,
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    idx = panel._aircraft_picker.findData("SN1")
    panel._aircraft_picker.setCurrentIndex(idx)

    assert panel._emissivity_spin.value() == pytest.approx(0.92)
    assert panel._sensor_cal_id_edit.text() == "DJI-2024Q3-1245"
    assert panel._cal_date_edit.text() == "2024-07-15"
    assert panel._nuc_date_edit.text() == "2026-06-21T18:30:00Z"
    assert panel._distance_spin.value() == pytest.approx(45.0)


def test_picking_aircraft_emits_audit_event_with_payload(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    idx = panel._aircraft_picker.findData("SN1")
    panel._aircraft_picker.setCurrentIndex(idx)

    assert len(emit_recorder) == 1
    event = emit_recorder[0]
    assert event["event_type"] == "acquisition.aircraft_profile_applied"
    assert event["severity"] == "info"
    assert event["details"]["serial"] == "SN1"
    assert event["details"]["model"] == "M3T"
    assert event["details"]["display_name"] == "Charlie"
    applied_fields = event["details"]["applied_fields"]
    assert set(applied_fields) == {
        "emissivity",
        "sensor_calibration_id",
        "calibration_date_utc",
        "nuc_last_done_utc",
        "distance_to_target_m",
    }


def test_picking_aircraft_does_not_touch_non_autofill_fields(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """G7 Q3 resolution: rh_percent / pressure_hpa / reflected_temp_c
    are site-meteorological and MUST stay hand-edited even when an
    aircraft profile is picked."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                emissivity=0.92,
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    # Pre-set the three hand-edit-only fields.
    panel._rh_spin.setValue(45.0)
    panel._pressure_spin.setValue(1013.0)
    panel._reflected_temp.setValue(22.0)

    idx = panel._aircraft_picker.findData("SN1")
    panel._aircraft_picker.setCurrentIndex(idx)

    # Hand-edited fields preserved.
    assert panel._rh_spin.value() == pytest.approx(45.0)
    assert panel._pressure_spin.value() == pytest.approx(1013.0)
    assert panel._reflected_temp.value() == pytest.approx(22.0)


def test_picking_aircraft_updates_last_used_cache(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    idx = panel._aircraft_picker.findData("SN2")
    panel._aircraft_picker.setCurrentIndex(idx)

    from tnv.last_aircraft_cache import load_last_aircraft_serial
    assert load_last_aircraft_serial() == "SN2"


# ---------------------------------------------------------------------------
# Clear on "(none)"
# ---------------------------------------------------------------------------


def test_picking_none_clears_five_autofill_fields(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                emissivity=0.92,
                sensor_calibration_id="ABC",
                calibration_date_utc="2024-07-15",
                nuc_last_done_utc="2026-06-21T18:30:00Z",
                distance_to_target_m=45.0,
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    # First pick the profile (autofills).
    idx = panel._aircraft_picker.findData("SN1")
    panel._aircraft_picker.setCurrentIndex(idx)
    # Now pick (none) — clears.
    panel._aircraft_picker.setCurrentIndex(0)

    from terranova_operator.services.intake_draft import (
        DEFAULT_EMISSIVITY_PV_GLASS,
    )
    assert panel._emissivity_spin.value() == pytest.approx(
        DEFAULT_EMISSIVITY_PV_GLASS,
    )
    assert panel._sensor_cal_id_edit.text() == ""
    assert panel._cal_date_edit.text() == ""
    assert panel._nuc_date_edit.text() == ""
    assert panel._distance_spin.value() == pytest.approx(0.0)


def test_picking_none_does_not_emit_audit(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """Per the scoping memo's narrative: picking (none) clears
    fields but does NOT emit (clearing is not 'applying a profile')."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    idx = panel._aircraft_picker.findData("SN1")
    panel._aircraft_picker.setCurrentIndex(idx)
    assert len(emit_recorder) == 1  # one for the autofill

    # Pick (none).
    panel._aircraft_picker.setCurrentIndex(0)
    assert len(emit_recorder) == 1  # still 1 — no new emit


def test_picking_none_clears_last_used_cache(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    save_last_aircraft("SN1")
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._aircraft_picker.setCurrentIndex(0)

    from tnv.last_aircraft_cache import load_last_aircraft_serial
    assert load_last_aircraft_serial() == ""


# ---------------------------------------------------------------------------
# Stale-cal warning re-render after autofill
# ---------------------------------------------------------------------------


def test_autofill_with_stale_cal_date_shows_warning(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """The cal_date textChanged signal is suppressed during autofill
    (the _apply path runs with _suspend_signals=True). The autofill
    explicitly re-runs _refresh_calibration_warning so a stale cal
    date still surfaces."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                calibration_date_utc="2020-01-01",  # very stale
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    idx = panel._aircraft_picker.findData("SN1")
    panel._aircraft_picker.setCurrentIndex(idx)

    # NB: Qt's isVisible() returns False for any widget whose ancestor
    # chain isn't shown (the test doesn't show() the panel). Assert
    # the warning's content + the not-isHidden() intent instead.
    assert panel._cal_warning_label.isHidden() is False
    assert "old" in panel._cal_warning_label.text()


# ---------------------------------------------------------------------------
# Field changed signal fires on autofill / clear
# ---------------------------------------------------------------------------


def test_autofill_emits_field_changed_signal(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """The parent intake screen relies on fieldChanged to know the
    draft is dirty + needs re-projection on Save."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", emissivity=0.92,
            ),
        ],
        isolated_repo_root,
    )
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    idx = panel._aircraft_picker.findData("SN1")
    with qtbot.waitSignal(panel.fieldChanged, timeout=1000):
        panel._aircraft_picker.setCurrentIndex(idx)


# ---------------------------------------------------------------------------
# Newcomer-assessment polish — S2.3 (shipped 2026-06-27)
#
# First-paint autofill when cached aircraft + draft has no calibration values.
# Conservative heuristic: only autofill if sensor_calibration_id +
# calibration_date_utc + nuc_last_done_utc are ALL blank. Edit-mode drafts
# with prior values are NOT overwritten.
# ---------------------------------------------------------------------------


def _empty_draft():
    from terranova_operator.services.intake_draft import IntakeDraft
    return IntakeDraft()


def _draft_with_calibration():
    """Draft that has hand-entered calibration fields, simulating an
    edit-mode load of an existing inspection."""
    from terranova_operator.services.intake_draft import IntakeDraft
    return IntakeDraft(
        sensor_calibration_id="PRE-EXISTING-CAL",
        calibration_date_utc="2025-01-15",
        nuc_last_done_utc="2026-06-20T10:00:00Z",
    )


def test_first_paint_autofill_fires_when_cache_set_and_draft_empty(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """Fresh draft + cached last-used aircraft → autofill should
    apply at populate_from_draft time + emit the event."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
                emissivity=0.92,
                sensor_calibration_id="DJI-2024",
                calibration_date_utc="2024-07-15",
                nuc_last_done_utc="2026-06-21T18:30:00Z",
                distance_to_target_m=42.0,
            ),
        ],
        isolated_repo_root,
    )
    save_last_aircraft("SN1")

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    # Apply a fresh draft — first-paint autofill should fire.
    panel.populate_from_draft(_empty_draft())

    # Calibration fields autofilled from the profile.
    assert panel._emissivity_spin.value() == pytest.approx(0.92)
    assert panel._sensor_cal_id_edit.text() == "DJI-2024"
    assert panel._cal_date_edit.text() == "2024-07-15"
    assert panel._nuc_date_edit.text() == "2026-06-21T18:30:00Z"
    assert panel._distance_spin.value() == pytest.approx(42.0)

    # Audit event fired (closes the audit-log gap from S2.3).
    assert len(emit_recorder) == 1
    assert emit_recorder[0]["event_type"] == "acquisition.aircraft_profile_applied"
    assert emit_recorder[0]["details"]["serial"] == "SN1"


def test_first_paint_autofill_does_not_fire_when_no_cached_aircraft(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """No cache → picker stays at (none) → no autofill, no event.
    Existing behavior preserved."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    # No save_last_aircraft call — cache is empty.

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel.populate_from_draft(_empty_draft())

    assert panel._aircraft_picker.currentData() == ""
    assert panel._sensor_cal_id_edit.text() == ""
    assert emit_recorder == []


def test_first_paint_autofill_does_not_overwrite_edit_mode_calibration_values(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """Edit-mode draft loaded from an existing site.toml with hand-
    entered values: the cached aircraft must NOT overwrite. Preserves
    operator intent. Conservative heuristic in action."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                sensor_calibration_id="WOULD-OVERWRITE",
                calibration_date_utc="2024-07-15",
            ),
        ],
        isolated_repo_root,
    )
    save_last_aircraft("SN1")

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel.populate_from_draft(_draft_with_calibration())

    # Draft's hand-entered values preserved — autofill skipped.
    assert panel._sensor_cal_id_edit.text() == "PRE-EXISTING-CAL"
    assert panel._cal_date_edit.text() == "2025-01-15"
    assert panel._nuc_date_edit.text() == "2026-06-20T10:00:00Z"
    # No event fired (conservative path, intent preserved).
    assert emit_recorder == []


def test_first_paint_autofill_does_not_fire_when_cache_serial_unknown(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """Cached serial points at an aircraft that's no longer active
    (decommissioned in another window). Picker falls back to (none)
    in _populate_aircraft_picker; first-paint autofill correctly
    sees the (none) state + does nothing."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    save_last_aircraft("DECOMMISSIONED-LONG-AGO")

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel.populate_from_draft(_empty_draft())

    assert panel._sensor_cal_id_edit.text() == ""
    assert emit_recorder == []


def test_first_paint_autofill_fires_only_once_per_populate_call(
    qtbot, isolated_user_home, isolated_repo_root, emit_recorder,
):
    """Two calls to populate_from_draft with the same empty-draft +
    cached aircraft → two emits (one per call). Prevents a regression
    where suspend_signals state from the prior call would silence
    the second emit."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], isolated_repo_root,
    )
    save_last_aircraft("SN1")

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel.populate_from_draft(_empty_draft())
    assert len(emit_recorder) == 1

    # Second populate with another empty draft — should fire again.
    # (Imagine the operator navigated away + back.)
    # Need to clear the fields first since the prior autofill set them.
    panel._sensor_cal_id_edit.setText("")
    panel._cal_date_edit.setText("")
    panel._nuc_date_edit.setText("")

    panel.populate_from_draft(_empty_draft())
    assert len(emit_recorder) == 2
