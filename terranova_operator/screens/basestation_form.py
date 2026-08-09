from __future__ import annotations

"""RTK base-station create / edit modal dialog.

G8 PR β2b. Memo: ``docs/scoping/equipment-catalog-arc-2026-08-09.md``.

Mirrors :class:`AircraftFormDialog`'s posture so the two screens feel identical:

* :class:`QDialog` with Save / Cancel and a red ``_status_label`` for blocking
  validation messages above the buttons.
* ``serial`` is the primary key and is **read-only in edit mode** — re-assigning
  it mid-life would silently change the identity of the audit-log records
  pointing at the old serial, and of any flight that referenced it.
* Active-serial collision detection lives in the service layer
  (:func:`save_basestation` raises :class:`BasestationSaveError`); the dialog
  surfaces that error rather than pre-checking, which avoids a TOCTOU window
  between the check and the save.

⚠️ THE ANTENNA-HEIGHT FIELD IS A PREFILL AND THE FORM SAYS SO, TWICE.

The real antenna height is measured at the tripod on every setup and recorded
per flight (β3). This field exists only so the operator does not retype a
familiar number. It is therefore:

* labelled "Typical antenna height" — not "Antenna height";
* accompanied by a permanent hint stating it is a starting value that β3 will
  ask the operator to confirm;
* left at 0.0 by default, which the catalog and the table render as "—" rather
  than "0.00 m".

That last point is the #571 lesson applied deliberately rather than tripped
over: an untouched spin box there wrote a FABRICATED 0.0° sun elevation into
every GUI-created site, because 0.0 was the widget default AND a plausible
measurement. Here 0.0 is the documented "no prefill" sentinel, so an untouched
box means exactly what it appears to mean, and nothing downstream reads it as a
height.
"""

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

from tnv.basestation_profiles import (
    MODELS,
    BasestationProfile,
    get_profile_by_serial,
)

from terranova_operator.screens._hint_widget import ValidationHintWidget
from terranova_operator.services.basestations import (
    BasestationSaveError,
    save_basestation,
)

#: Shown permanently under the height field. Not a validation warning — a
#: standing statement about what the number is, because the field's whole risk
#: is being mistaken for a measurement.
PREFILL_HINT = (
    "Starting value only — the real antenna height is measured at the tripod "
    "and confirmed per flight. Leave at 0.00 for no prefill."
)


class BasestationFormDialog(QDialog):
    """Modal dialog for adding a new base-station profile or editing one.

    *serial_to_edit* selects edit-vs-create: ``None`` → create (blank fields,
    editable serial); a string → edit (loads the matching profile, serial
    read-only).
    """

    basestationSaved = Signal(str)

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
        self._existing_profile: BasestationProfile | None = None

        self.setWindowTitle(
            "New base station" if self._mode_create
            else f"Edit base station — {serial_to_edit}"
        )
        self.setMinimumWidth(520)

        outer = QVBoxLayout(self)
        form = QFormLayout()
        form.setContentsMargins(8, 8, 8, 8)
        form.setSpacing(8)

        self._serial = QLineEdit(self)
        self._serial.setObjectName("basestationSerialEdit")
        self._serial.setPlaceholderText("device serial (e.g. 3RTK7X0021884)")
        if not self._mode_create:
            self._serial.setText(self._initial_serial or "")
            self._serial.setReadOnly(True)
        form.addRow("Serial *", self._serial)

        self._model = QComboBox(self)
        self._model.setObjectName("basestationModelCombo")
        for model_name in MODELS:
            self._model.addItem(model_name)
        form.addRow("Model *", self._model)

        self._display_name = QLineEdit(self)
        self._display_name.setObjectName("basestationDisplayNameEdit")
        self._display_name.setPlaceholderText(
            'optional friendly name (e.g. "Yellow tripod")'
        )
        form.addRow("Display name", self._display_name)

        self._typical_antenna_height_m = QDoubleSpinBox(self)
        self._typical_antenna_height_m.setObjectName(
            "basestationTypicalHeightSpin",
        )
        # 0.0 is the no-prefill sentinel and also the minimum, so an untouched
        # box means "no prefill" rather than "ground level".
        self._typical_antenna_height_m.setRange(0.0, 10.0)
        self._typical_antenna_height_m.setSingleStep(0.05)
        self._typical_antenna_height_m.setDecimals(2)
        self._typical_antenna_height_m.setSuffix(" m")
        form.addRow(
            "Typical antenna height", self._typical_antenna_height_m,
        )
        self._height_hint = ValidationHintWidget(
            "", parent=self, object_name="basestationHeightHint",
        )
        form.addRow("", self._height_hint)

        self._notes = QTextEdit(self)
        self._notes.setObjectName("basestationNotesEdit")
        self._notes.setPlaceholderText(
            "free-form notes (e.g. service history, which case it lives in)"
        )
        self._notes.setMaximumHeight(80)
        form.addRow("Notes", self._notes)

        outer.addLayout(form)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("basestationFormStatus")
        self._status_label.setStyleSheet("color: #c62828;")
        outer.addWidget(self._status_label)

        button_row = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        button_row.setObjectName("basestationFormButtons")
        button_row.accepted.connect(self._on_save)
        button_row.rejected.connect(self.reject)
        outer.addWidget(button_row)

        if self._initial_serial is not None:
            self._existing_profile = get_profile_by_serial(
                self._initial_serial, self._repo_root,
            )
            if self._existing_profile is not None:
                self._populate(self._existing_profile)

        # Standing statement, not a conditional warning: the field is a prefill
        # whether or not a value has been typed into it.
        self._height_hint.show_hint(PREFILL_HINT)

    # ------------------------------------------------------------------
    # Load + project
    # ------------------------------------------------------------------

    def _populate(self, profile: BasestationProfile) -> None:
        """Pre-fill the form fields from an existing profile."""
        idx = self._model.findText(profile.model)
        if idx >= 0:
            self._model.setCurrentIndex(idx)
        self._display_name.setText(profile.display_name)
        self._typical_antenna_height_m.setValue(
            max(0.0, min(10.0, profile.typical_antenna_height_m)),
        )
        self._notes.setPlainText(profile.notes)

    def _project(self) -> BasestationProfile:
        """Project the form's current state into a BasestationProfile.

        🔑 Preserves the existing ``decommissioned_at_utc`` on edit, so editing
        a retired record (updating notes on a sold base station for the audit
        trail) does not silently re-activate it.
        """
        existing_decommissioned = (
            self._existing_profile.decommissioned_at_utc
            if self._existing_profile is not None
            else ""
        )
        return BasestationProfile(
            serial=self._serial.text().strip(),
            model=self._model.currentText(),
            display_name=self._display_name.text().strip(),
            typical_antenna_height_m=float(
                self._typical_antenna_height_m.value()
            ),
            notes=self._notes.toPlainText().rstrip(),
            decommissioned_at_utc=existing_decommissioned,
        )

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------

    def _on_save(self) -> None:
        self._status_label.setText("")

        if not self._serial.text().strip():
            self._status_label.setText("Serial is required.")
            return
        if not self._model.currentText():
            # Not reachable today — the combo always has a selection — but
            # defensive against a future "(none)" placeholder row.
            self._status_label.setText("Model is required.")
            return

        projected = self._project()
        try:
            saved = save_basestation(
                repo_root=self._repo_root,
                profile=projected,
                is_new=self._mode_create,
                audit_emit=_get_audit_emit(),
            )
        except BasestationSaveError as exc:
            # Duplicate active serial, or the disk write failed. Both are
            # operator-actionable, so they belong in the status label rather
            # than as an exception that closes the dialog.
            self._status_label.setText(str(exc))
            return
        except ValueError as exc:
            # Edit mode against a record that is not there — a screen bug, not
            # operator error. Surfaced rather than swallowed.
            self._status_label.setText(str(exc))
            return

        self.basestationSaved.emit(saved.serial)
        self.accept()


def _get_audit_emit():
    """Late import of the audit emit so widget tests that do not care about
    audit do not pay the import cost. Returns the real function in production;
    tests swap it via ``patch.object``."""
    from tnv.audit_log import emit_platform_event
    return emit_platform_event


__all__ = ["PREFILL_HINT", "BasestationFormDialog"]
