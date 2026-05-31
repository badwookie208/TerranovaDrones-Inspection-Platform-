from __future__ import annotations

"""DJI Terra exports panel — file pickers for the three deliverables
that come out of a Terra reconstruction (radiometric ortho, RGB
ortho, AT report PDF). The wizard's downstream Validate page reads
the radiometric path from here."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.intake_draft import IntakeDraft


class TerraExportsPanel(IntakePanelBase):
    section_title = "DJI Terra exports"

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

        self._radiometric_row, self._radiometric_edit = self._make_file_row(
            card, "intakeTerraRadiometricEdit", "GeoTIFF (*.tif *.tiff)"
        )
        self._rgb_row, self._rgb_edit = self._make_file_row(
            card, "intakeTerraRgbEdit", "GeoTIFF (*.tif *.tiff)"
        )
        self._at_row, self._at_edit = self._make_file_row(
            card, "intakeTerraAtReportEdit", "Report (*.pdf)"
        )

        form.addRow("Radiometric ortho", self._radiometric_row)
        form.addRow("RGB ortho", self._rgb_row)
        form.addRow("AT report (PDF)", self._at_row)

        card_layout.addLayout(form)

        layout.addWidget(card)
        layout.addStretch(1)

    def _make_file_row(
        self, parent: QWidget, object_name: str, filter_pattern: str
    ) -> tuple[QWidget, QLineEdit]:
        wrapper = QWidget(parent)
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(wrapper)
        edit.setObjectName(object_name)
        edit.textChanged.connect(self._field_changed)
        button = QPushButton("Browse…", wrapper)
        button.setProperty("secondary", True)
        button.clicked.connect(lambda _checked, e=edit, f=filter_pattern: self._on_browse(e, f))
        row.addWidget(edit, stretch=1)
        row.addWidget(button)
        return wrapper, edit

    def _on_browse(self, edit: QLineEdit, filter_pattern: str) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Terra export", filter=f"{filter_pattern};;All files (*)"
        )
        if path:
            edit.setText(path)

    def _field_changed(self, *_args) -> None:
        if self._suspend_signals:
            return
        self.fieldChanged.emit()

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._suspend_signals = True
        self._radiometric_edit.setText(draft.radiometric_tif_path)
        self._rgb_edit.setText(draft.rgb_tif_path)
        self._at_edit.setText(draft.at_report_pdf_path)
        self._suspend_signals = False

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        draft.radiometric_tif_path = self._radiometric_edit.text().strip()
        draft.rgb_tif_path = self._rgb_edit.text().strip()
        draft.at_report_pdf_path = self._at_edit.text().strip()
