from __future__ import annotations

"""Review + Submit panel — final read-only echo of every section, plus
the Submit button that promotes the draft to ``site.toml``.

The text rendering is intentionally minimal; the operator's
verification gesture is "scan, click Submit". Anything that should
require an explicit "approve" gesture would move to its own field on
the Submit button (a checkbox / confirmation) — out of scope here.
"""

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.intake_draft import IntakeDraft, promote_to_site_toml


class ReviewSubmitPanel(IntakePanelBase):
    section_title = "Review & Submit"

    submitted = Signal(str)

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._current_draft: IntakeDraft | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        self._summary = QTextEdit(card)
        self._summary.setObjectName("intakeReviewSummary")
        self._summary.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self._summary.setFont(mono)
        self._summary.setMinimumHeight(280)
        card_layout.addWidget(self._summary)

        button_row = QHBoxLayout()
        self._status_label = QLabel("", card)
        self._status_label.setObjectName("intakeReviewStatusLabel")
        button_row.addWidget(self._status_label)
        button_row.addStretch(1)
        self._submit_btn = QPushButton("Submit intake → site.toml", card)
        self._submit_btn.setObjectName("intakeSubmitButton")
        self._submit_btn.clicked.connect(self._on_submit)
        button_row.addWidget(self._submit_btn)
        card_layout.addLayout(button_row)

        layout.addWidget(card)
        layout.addStretch(1)

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._current_draft = draft
        readings_line = (
            ", ".join(f"{r.time}={r.w_per_m2}" for r in draft.irradiance_readings)
            or "(none)"
        )
        self._summary.setPlainText(
            f"== Customer & Site ==\n"
            f"  customer slug:  {draft.customer_slug or '(unset)'}\n"
            f"  customer name:  {draft.customer_name or '(unset)'}\n"
            f"  short id:       {draft.short_id or '(unset)'}\n"
            f"  site name:      {draft.site_name or '(unset)'}\n"
            f"  capacity:       {draft.capacity_mw} MW\n"
            f"  location:       {draft.location or '(unset)'}\n"
            f"  vertical:       {draft.vertical}\n"
            f"\n== Operator ==\n"
            f"  pilot:          {draft.pilot or '(unset)'}\n"
            f"  credentials:    {draft.pilot_credential or '(unset)'}\n"
            f"  aircraft:       {draft.aircraft or '(unset)'}\n"
            f"  flight date:    {draft.flight_date or '(unset)'}\n"
            f"\n== DJI Terra exports ==\n"
            f"  radiometric:    {draft.radiometric_tif_path or '(unset)'}\n"
            f"  RGB ortho:      {draft.rgb_tif_path or '(unset)'}\n"
            f"  AT report:      {draft.at_report_pdf_path or '(unset)'}\n"
            f"\n== Acquisition ==\n"
            f"  readings:       {readings_line}\n"
            f"  ambient °C:     {draft.ambient_c_takeoff} (takeoff) / "
            f"{draft.ambient_c_landing} (landing)\n"
            f"  wind m/s:       {draft.wind_avg_m_per_s} avg / "
            f"{draft.wind_gust_m_per_s} gust\n"
            f"  reflected °C:   {draft.reflected_temp_c}\n"
            f"  notes:          {draft.acquisition_notes or '(none)'}\n"
            f"\n== Draft ==\n"
            f"  last saved:     {draft.last_saved_utc or '(never)'}\n"
        )

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        # Review/Submit has no editable fields — it only reflects state.
        return

    def _on_submit(self) -> None:
        if self._current_draft is None or not self._current_draft.short_id:
            QMessageBox.warning(
                self,
                "Site short id required",
                "Pick or type a site short id on the Customer & Site panel "
                "before submitting — it's the key the site.toml is written to.",
            )
            return
        try:
            path = promote_to_site_toml(self._repo_root, self._current_draft)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self, "Submit failed", f"Could not write site.toml: {exc}"
            )
            return
        self._status_label.setText(f"Submitted to {path}")
        self.submitted.emit(self._current_draft.short_id)
