from __future__ import annotations

"""Aircraft create / edit modal dialog.

PR β of the G7 arc. Single-tab form (the schema is small enough
to not warrant tabs; ~10 fields vs customer_form's ~50). Mirrors
:class:`CustomerFormDialog`'s posture:

* :class:`QDialog` with :class:`QDialogButtonBox` Save / Cancel
  at the bottom + a red ``_status_label`` for blocking validation
  messages (above the buttons).
* Slug-like primary key (``serial``) is **read-only in edit mode**
  — re-assigning a serial mid-life would silently change the
  identity of the audit-log records pointing at the old serial.
  Create flow lets the operator type it.
* :class:`ValidationHintWidget` (reused from PR β of the GUI-parity
  arc) surfaces stale-cal + stale-NUC warnings inline without
  blocking Save — operator might be adding a profile retroactively
  for a drone that hasn't been NUC'd in months, that's data, not
  a UX violation.
* Emissivity is range-clamped at the spin box to ``[0.80, 0.95]``
  matching the AcquisitionPanel's clamp (PR α of the camera-cal
  arc) so the two surfaces agree on the IEC PV-glass valid range.
* Save → :func:`save_aircraft` → emit
  ``aircraft_profile.created`` / ``aircraft_profile.updated`` (the
  service layer picks which based on ``is_new``).

Validation gating:

* Required fields are ``serial`` + ``model``.
* Serial format is loose — DJI serials are alphanumeric and
  case-meaningful; we accept any non-blank string.
* Active-serial collision detection lives in the service layer
  (:func:`save_aircraft` raises :class:`AircraftSaveError`); the
  dialog surfaces the error via the status label rather than
  doing a pre-flight check (avoids TOCTOU between check + save).
"""

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from tnv.aircraft_profiles import (
    MODELS,
    AircraftProfile,
    get_profile_by_serial,
)

from terranova_operator.screens._hint_widget import ValidationHintWidget
from terranova_operator.services.aircraft import (
    AircraftSaveError,
    NUC_RED_DAYS,
    NUC_YELLOW_DAYS,
    cal_date_is_stale,
    nuc_staleness_level,
    save_aircraft,
)


class AircraftFormDialog(QDialog):
    """Modal dialog for adding a new aircraft profile or editing
    an existing one.

    *serial_to_edit* selects edit-vs-create mode: None → create
    (blank fields, editable serial); string → edit (loads the
    matching profile, serial field read-only).
    """

    aircraftSaved = Signal(str)

    def __init__(
        self,
        repo_root: Path,
        *,
        serial_to_edit: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._mode_create = serial_to_edit is None
        self._initial_serial = serial_to_edit
        self._existing_profile: AircraftProfile | None = None

        self.setWindowTitle(
            "New aircraft" if self._mode_create
            else f"Edit aircraft — {serial_to_edit}"
        )
        self.setMinimumWidth(520)

        outer = QVBoxLayout(self)
        form = QFormLayout()
        form.setContentsMargins(8, 8, 8, 8)
        form.setSpacing(8)

        self._serial = QLineEdit(self)
        self._serial.setObjectName("aircraftSerialEdit")
        self._serial.setPlaceholderText(
            "device serial (e.g. 1ZNCK7T0014567)"
        )
        if not self._mode_create:
            self._serial.setText(self._initial_serial or "")
            self._serial.setReadOnly(True)
        form.addRow("Serial *", self._serial)

        self._model = QComboBox(self)
        self._model.setObjectName("aircraftModelCombo")
        for model_name in MODELS:
            self._model.addItem(model_name)
        form.addRow("Model *", self._model)

        self._display_name = QLineEdit(self)
        self._display_name.setObjectName("aircraftDisplayNameEdit")
        self._display_name.setPlaceholderText(
            "optional friendly name (e.g. \"Charlie\")"
        )
        form.addRow("Display name", self._display_name)

        self._emissivity = QDoubleSpinBox(self)
        self._emissivity.setObjectName("aircraftEmissivitySpin")
        self._emissivity.setRange(0.80, 0.95)
        self._emissivity.setSingleStep(0.01)
        self._emissivity.setDecimals(3)
        self._emissivity.setValue(0.88)
        form.addRow("Emissivity", self._emissivity)

        self._sensor_calibration_id = QLineEdit(self)
        self._sensor_calibration_id.setObjectName(
            "aircraftSensorCalibrationIdEdit",
        )
        self._sensor_calibration_id.setPlaceholderText(
            "factory cal ID (e.g. DJI-FACTORY-2024Q3-1245)"
        )
        form.addRow("Sensor calibration ID", self._sensor_calibration_id)

        self._calibration_date_utc = QLineEdit(self)
        self._calibration_date_utc.setObjectName(
            "aircraftCalibrationDateEdit",
        )
        self._calibration_date_utc.setPlaceholderText("YYYY-MM-DD")
        self._calibration_date_utc.textChanged.connect(
            self._refresh_cal_date_hint,
        )
        form.addRow("Factory cal date (UTC)", self._calibration_date_utc)
        self._cal_date_hint = ValidationHintWidget(
            "", parent=self, object_name="aircraftCalDateHint",
        )
        form.addRow("", self._cal_date_hint)

        self._nuc_last_done_utc = QLineEdit(self)
        self._nuc_last_done_utc.setObjectName("aircraftNucEdit")
        self._nuc_last_done_utc.setPlaceholderText(
            "YYYY-MM-DDTHH:MM:SSZ (or YYYY-MM-DD)"
        )
        self._nuc_last_done_utc.textChanged.connect(self._refresh_nuc_hint)
        form.addRow("Last NUC (UTC)", self._nuc_last_done_utc)
        self._nuc_hint = ValidationHintWidget(
            "", parent=self, object_name="aircraftNucHint",
        )
        form.addRow("", self._nuc_hint)

        self._distance_to_target_m = QDoubleSpinBox(self)
        self._distance_to_target_m.setObjectName("aircraftDistanceSpin")
        self._distance_to_target_m.setRange(0.0, 500.0)
        self._distance_to_target_m.setSingleStep(1.0)
        self._distance_to_target_m.setDecimals(1)
        self._distance_to_target_m.setSuffix(" m")
        form.addRow(
            "Typical distance to target", self._distance_to_target_m,
        )

        self._notes = QTextEdit(self)
        self._notes.setObjectName("aircraftNotesEdit")
        self._notes.setPlaceholderText(
            "free-form notes (e.g. service-center history, known "
            "quirks)"
        )
        self._notes.setMaximumHeight(80)
        form.addRow("Notes", self._notes)

        outer.addLayout(form)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("aircraftFormStatus")
        self._status_label.setStyleSheet("color: #c62828;")
        outer.addWidget(self._status_label)

        button_row = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        button_row.setObjectName("aircraftFormButtons")
        button_row.accepted.connect(self._on_save)
        button_row.rejected.connect(self.reject)
        outer.addWidget(button_row)

        if self._initial_serial is not None:
            self._existing_profile = get_profile_by_serial(
                self._initial_serial, self._repo_root,
            )
            if self._existing_profile is not None:
                self._populate(self._existing_profile)

        # Initial-state hint pass so a loaded record's stale dates
        # surface immediately rather than after the operator types.
        self._refresh_cal_date_hint(self._calibration_date_utc.text())
        self._refresh_nuc_hint(self._nuc_last_done_utc.text())

    # ------------------------------------------------------------------
    # Load + project
    # ------------------------------------------------------------------

    def _populate(self, profile: AircraftProfile) -> None:
        """Pre-fill the form fields from an existing profile."""
        # Serial already populated in __init__ for edit mode.
        idx = self._model.findText(profile.model)
        if idx >= 0:
            self._model.setCurrentIndex(idx)
        self._display_name.setText(profile.display_name)
        self._emissivity.setValue(
            max(0.80, min(0.95, profile.emissivity)),
        )
        self._sensor_calibration_id.setText(profile.sensor_calibration_id)
        self._calibration_date_utc.setText(profile.calibration_date_utc)
        self._nuc_last_done_utc.setText(profile.nuc_last_done_utc)
        self._distance_to_target_m.setValue(profile.distance_to_target_m)
        self._notes.setPlainText(profile.notes)

    def _project(self) -> AircraftProfile:
        """Project the form's current state into an AircraftProfile.

        Preserves the existing ``decommissioned_at_utc`` on edit so
        an Edit-then-Save against a decommissioned record (rare,
        but possible — operator updating notes on a sold drone for
        the audit trail) doesn't accidentally re-activate it.
        """
        existing_decommissioned = (
            self._existing_profile.decommissioned_at_utc
            if self._existing_profile is not None
            else ""
        )
        return AircraftProfile(
            serial=self._serial.text().strip(),
            model=self._model.currentText(),
            display_name=self._display_name.text().strip(),
            emissivity=float(self._emissivity.value()),
            sensor_calibration_id=self._sensor_calibration_id.text().strip(),
            calibration_date_utc=self._calibration_date_utc.text().strip(),
            nuc_last_done_utc=self._nuc_last_done_utc.text().strip(),
            distance_to_target_m=float(self._distance_to_target_m.value()),
            notes=self._notes.toPlainText().rstrip(),
            decommissioned_at_utc=existing_decommissioned,
        )

    # ------------------------------------------------------------------
    # Hints
    # ------------------------------------------------------------------

    def _refresh_cal_date_hint(self, text: str) -> None:
        if cal_date_is_stale(text):
            self._cal_date_hint.show_hint(
                "⚠ factory calibration is more than 2 years old; "
                "consider returning the aircraft for re-calibration "
                "before relying on quantitative ΔT readings."
            )
        else:
            self._cal_date_hint.clear_hint()

    def _refresh_nuc_hint(self, text: str) -> None:
        level = nuc_staleness_level(text)
        if level == "red":
            self._nuc_hint.show_hint(
                f"⚠ NUC is more than {NUC_RED_DAYS} days old; "
                "run a NUC before next flight (M3T/H30T NUC has "
                "minutes-to-hours stability)."
            )
        elif level == "yellow":
            self._nuc_hint.show_hint(
                f"⚠ NUC is more than {NUC_YELLOW_DAYS} days old; "
                "consider running a NUC before next flight."
            )
        else:
            self._nuc_hint.clear_hint()

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------

    def _on_save(self) -> None:
        self._status_label.setText("")

        if not self._serial.text().strip():
            self._status_label.setText("Serial is required.")
            return
        if not self._model.currentText():
            # Shouldn't be reachable — combo always has a selection —
            # but defensive against a future "(none)" placeholder row.
            self._status_label.setText("Model is required.")
            return

        # Lightweight ISO 8601 validation — empty allowed; malformed
        # gets a status message; full RFC 3339 lives in the service
        # layer's load_profiles which absorbs malformed dates as
        # blank.
        cal_date_raw = self._calibration_date_utc.text().strip()
        if cal_date_raw and not _looks_like_iso_date(cal_date_raw):
            self._status_label.setText(
                f"Factory cal date {cal_date_raw!r} is not in "
                "YYYY-MM-DD format."
            )
            return

        nuc_raw = self._nuc_last_done_utc.text().strip()
        if nuc_raw and not _looks_like_iso_timestamp_or_date(nuc_raw):
            self._status_label.setText(
                f"Last NUC {nuc_raw!r} is not in "
                "YYYY-MM-DDTHH:MM:SSZ or YYYY-MM-DD format."
            )
            return

        projected = self._project()
        try:
            saved = save_aircraft(
                repo_root=self._repo_root,
                profile=projected,
                is_new=self._mode_create,
                audit_emit=_get_audit_emit(),
            )
        except AircraftSaveError as exc:
            self._status_label.setText(str(exc))
            return
        except ValueError as exc:
            # Edit mode with no matching record — shouldn't happen
            # from the GUI (we loaded existing in __init__) but
            # belt-and-suspenders for tests / programmatic paths.
            self._status_label.setText(str(exc))
            return

        self.aircraftSaved.emit(saved.serial)
        self.accept()


# ---------------------------------------------------------------------------
# Validation helpers (lightweight; full validation lives in
# tnv.wizard.aircraft for the CLI path + tnv.aircraft_profiles for
# the load path).
# ---------------------------------------------------------------------------


def _looks_like_iso_date(value: str) -> bool:
    """True when *value* parses as ``YYYY-MM-DD``."""
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _looks_like_iso_timestamp_or_date(value: str) -> bool:
    """True when *value* parses as ``YYYY-MM-DD`` or
    ``YYYY-MM-DDTHH:MM:SS[Z|+HH:MM]``."""
    if _looks_like_iso_date(value):
        return True
    # Strip trailing Z (Python <3.11 datetime doesn't accept it
    # in %z; this codebase requires 3.13 but the parse is cheaper
    # without the offset noise).
    candidate = value
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        return False
    return True


def _get_audit_emit():
    """Late import of the audit emit so widget tests that don't
    care about audit don't pay the import cost. Returns the real
    function in production; tests can swap via :func:`patch.object`."""
    from tnv.audit_log import emit_platform_event
    return emit_platform_event


__all__ = ["AircraftFormDialog"]
