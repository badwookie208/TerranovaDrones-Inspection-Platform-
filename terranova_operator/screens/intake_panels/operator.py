from __future__ import annotations

"""Operator panel — pilot, credentials, aircraft, flight date."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLineEdit,
    QVBoxLayout,
)

from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.intake_draft import IntakeDraft


_AIRCRAFT_CHOICES = (
    "DJI Mavic 3 Thermal (M3T)",
    "DJI Matrice 400 + H30T",
    "DJI Mavic 30T (M30T)",
    "DJI Matrice 200 + XT2",
    "DJI Matrice 300 + H20T",
)


class OperatorPanel(IntakePanelBase):
    section_title = "Operator"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._suspend_signals = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self._pilot_edit = QLineEdit(card)
        self._pilot_edit.setObjectName("intakePilotEdit")
        self._pilot_edit.setPlaceholderText("Last name, first initial (e.g. Martinez, J.)")
        self._pilot_edit.textChanged.connect(self._field_changed)

        self._credential_edit = QLineEdit(card)
        self._credential_edit.setObjectName("intakeCredentialEdit")
        self._credential_edit.setPlaceholderText("Part 107 sUAS, ITC Level II, ...")
        self._credential_edit.textChanged.connect(self._field_changed)

        self._aircraft_combo = QComboBox(card)
        self._aircraft_combo.setObjectName("intakeAircraftCombo")
        self._aircraft_combo.setEditable(True)
        for choice in _AIRCRAFT_CHOICES:
            self._aircraft_combo.addItem(choice, choice)
        self._aircraft_combo.lineEdit().textEdited.connect(self._field_changed)
        self._aircraft_combo.currentIndexChanged.connect(self._field_changed)

        self._flight_date_edit = QLineEdit(card)
        self._flight_date_edit.setObjectName("intakeFlightDateEdit")
        self._flight_date_edit.setPlaceholderText("YYYY-MM-DD")
        self._flight_date_edit.textChanged.connect(self._field_changed)

        form.addRow("Pilot", self._pilot_edit)
        form.addRow("Credentials", self._credential_edit)
        form.addRow("Aircraft", self._aircraft_combo)
        form.addRow("Flight date", self._flight_date_edit)
        card_layout.addLayout(form)

        layout.addWidget(card)
        layout.addStretch(1)

    def _field_changed(self, *_args) -> None:
        if self._suspend_signals:
            return
        self.fieldChanged.emit()

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._suspend_signals = True
        self._pilot_edit.setText(draft.pilot)
        self._credential_edit.setText(draft.pilot_credential)
        if draft.aircraft:
            self._aircraft_combo.setEditText(draft.aircraft)
        self._flight_date_edit.setText(draft.flight_date)
        self._suspend_signals = False

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        draft.pilot = self._pilot_edit.text().strip()
        draft.pilot_credential = self._credential_edit.text().strip()
        draft.aircraft = self._aircraft_combo.currentText().strip()
        draft.flight_date = self._flight_date_edit.text().strip()
