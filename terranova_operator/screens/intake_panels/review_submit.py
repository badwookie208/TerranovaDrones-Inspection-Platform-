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
from tnv.acquisition_check import check_acquisition
from tnv.nameplate import nameplate_from

from terranova_operator.services.intake_draft import (
    IntakeDraft,
    UnreadableSiteToml,
    preview_site_toml,
    promote_to_site_toml,
)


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

    def _acquisition_findings_accepted(self) -> bool:
        """Run the `[acquisition]` plausibility check and let the operator decide.

        🔴 WHY THIS EXISTS. `tnv.acquisition_check` was built (#515) to catch exactly
        the placeholder values this panel can write, but it was wired ONLY into the
        CLI wizard — while the GUI is the canonical operator path. So an operator
        could submit with `reflected_temp_c` at its `0.0` DEFAULT and nothing said a
        word. 0.0 is not a neutral placeholder: it is the value that made 100% of
        block 85's frames read implausible, and since the run-fraction gate it costs
        the whole run at detect time — i.e. after the drive home. Same GUI/CLI parity
        gap that stranded the pyranometer reading (#555).

        ADVISORY, not a gate — the module is explicit that it "cannot tell a plausible
        wrong number from a right one", and the operator may have measured something
        genuinely unusual. Errors get a Yes/No defaulting to NO, so clicking through
        is a decision rather than a reflex; warnings are shown and pass on OK.

        Checked against `preview_site_toml` — the exact document about to be written,
        not a re-derivation of it.
        """
        draft = self._current_draft
        if draft is None:
            return True
        try:
            doc = preview_site_toml(self._repo_root, draft)
            frames = ((doc.get("detect") or {}).get("rjpeg_frame") or {}).get(
                "frames_dir")
            findings = check_acquisition(doc, frames_dir=frames or None)
        except Exception:
            # A validation aid must never be the reason intake cannot be submitted.
            return True

        # 🔁 The `sun_elevation_deg` filter that lived here was REMOVED once the
        # acquisition panel gained a field + "Derive from frames" button. Its
        # justification was "the GUI has no field for it and cannot" — that is no
        # longer true, and a filter whose stated reason has expired suppresses a
        # warning the operator can now act on. The IEC gate fails CLOSED on this
        # value, so hearing about it at intake is strictly better than at pre-flight.
        if not findings:
            return True

        if not findings:
            return True

        errors = [f for f in findings if f.severity == "error"]
        body = "\n".join(f"  • {f}" for f in findings)

        if errors:
            answer = QMessageBox.question(
                self,
                "Acquisition values look wrong",
                f"{len(errors)} value(s) look impossible rather than measured:\n\n"
                f"{body}\n\n"
                "These feed the radiometry — a wrong one shifts every temperature "
                "in the flight, and detect may refuse the run entirely.\n\n"
                "Submit anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            return answer == QMessageBox.StandardButton.Yes

        QMessageBox.information(
            self, "Acquisition values worth a second look",
            f"{body}\n\nSubmitting anyway is fine if these are what you measured.")
        return True

    def _on_submit(self) -> None:
        if self._current_draft is None or not self._current_draft.short_id:
            QMessageBox.warning(
                self,
                "Site short id required",
                "Pick or type a site short id on the Customer & Site panel "
                "before submitting — it's the key the site.toml is written to.",
            )
            return

        if not self._acquisition_findings_accepted():
            return

        try:
            path = promote_to_site_toml(self._repo_root, self._current_draft)
        except UnreadableSiteToml as exc:
            # 🔴 A DISTINCT MESSAGE ON PURPOSE, and it has to reach the operator.
            #
            # Nothing was written: the EXISTING file could not be read, so the
            # merge was refused rather than performed against an empty base.
            # "Could not write site.toml" would describe the opposite of what
            # happened and send them to look at permissions.
            #
            # ⚠️ `UnreadableSiteToml` is not a ValueError, so the generic handler
            # below does NOT catch it. Left uncaught it would escape this slot,
            # and Qt swallows slot exceptions to a stderr that is None under
            # pythonw — a Submit button that silently does nothing, which is the
            # exact failure mode the 2026-08-07 audit was about.
            QMessageBox.critical(
                self,
                "Submit refused — site.toml could not be read",
                f"{exc}\n\nNothing was changed. Submitting would have written a "
                f"new site.toml over the unreadable one, losing whatever it "
                f"holds — typically [detect] (which tells the pipeline where the "
                f"frames are), plus [notes] and [branding].\n\n"
                f"The usual cause on this machine is a BOM written by "
                f"PowerShell. Open the file, fix the offending line, save it as "
                f"UTF-8 without a BOM, and submit again.",
            )
            return
        except (OSError, ValueError) as exc:
            QMessageBox.critical(
                self, "Submit failed", f"Could not write site.toml: {exc}"
            )
            return
        note = ""
        try:
            import tomllib

            with open(path, "rb") as fh:
                written = tomllib.load(fh)
        except (OSError, ValueError):
            written = {}
        if nameplate_from(written) is None:
            # Said HERE, at Submit, not after an hour of Detect: the worker
            # will refuse this site. The fix is on the customer record.
            note = (" — ⚠️ no module nameplate: Run will stop before Detect. Open the "
                    "customer record, fill 'Module nameplate (W DC)', save, and Submit again.")
        self._status_label.setText(f"Submitted to {path}{note}")
        self.submitted.emit(self._current_draft.short_id)
