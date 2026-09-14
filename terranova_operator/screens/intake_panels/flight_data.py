from __future__ import annotations

"""Flight data panel — where this flight's photos came from.

⛔ WHY THIS EXISTS. There was no photo-folder field anywhere in the GUI. The
intake draft carried three DJI Terra export paths and nothing for an SD card,
so `[detect.rjpeg_frame].frames_dir` could only ever be hand-written into
`site.toml` — an SD-card inspection could not be created through the app at
all. Meanwhile `tnv/detect.py` told the operator, in as many words, to "open
the inspection, go to **Flight data**, and choose where this flight's photos
came from." There was no Flight data panel. The message named a screen that did
not exist, so the one instruction the operator was given could not be followed.

⚠️ The section title is load-bearing: it is the string that error message
names. Renaming this panel makes the error wrong again.

The folder is ECHOED, not just stored. A path typed into a box tells the
operator nothing about whether it is the right folder; a live count of the
image pairs found there does, before an hour of Detect is spent on it.
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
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

#: Extensions a DJI thermal flight writes. `_T` marks the radiometric frame;
#: the visible frame sits beside it with the same stem.
_IMAGE_SUFFIXES = {".jpg", ".jpeg"}


def describe_frames_folder(path_text: str) -> str:
    """One line telling the operator what is actually in that folder.

    Pure and importable without Qt so the wording is testable — the panel only
    renders what this returns.

    Every failure is NAMED rather than rendered as an empty or zero count: a
    folder that does not exist, one that cannot be read, and one that is
    genuinely empty are three different problems with three different fixes,
    and "0 photos" would look identical for all three.
    """
    text = (path_text or "").strip()
    if not text:
        return "No folder chosen yet."
    folder = Path(text)
    if not folder.exists():
        return "⚠ That folder does not exist. Check the drive letter and the card."
    if not folder.is_dir():
        return "⚠ That is a file, not a folder. Choose the folder the photos are in."
    try:
        names = [p for p in folder.iterdir() if p.suffix.lower() in _IMAGE_SUFFIXES]
    except OSError:
        return "⚠ That folder cannot be read. Is the card still plugged in?"
    if not names:
        return (
            "⚠ No photos in that folder. On a DJI card the photos are usually "
            "inside DCIM, in a numbered sub-folder."
        )
    thermal = sum(1 for p in names if p.stem.upper().endswith("_T"))
    visible = len(names) - thermal
    if thermal == 0:
        return (
            f"⚠ {len(names)} photos, but none are thermal. This flight looks "
            "like it was flown with the thermal payload off — the inspection "
            "cannot be produced from these."
        )
    return f"{len(names)} photos — {thermal} thermal, {visible} visible."


class FlightDataPanel(IntakePanelBase):
    #: ⚠️ Matched verbatim by `tnv/detect.py`'s operator-facing message. Do not
    #: rename without changing it too — a test pins the pair.
    section_title = "Flight data"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._suspend_signals = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        blurb = QLabel(
            "Point this at the folder the drone's photos are in — usually a "
            "numbered folder inside DCIM on the SD card. Leave it empty for a "
            "site processed from DJI Terra exports instead.",
            card,
        )
        blurb.setProperty("role", "hint")
        blurb.setWordWrap(True)
        card_layout.addWidget(blurb)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        row = QWidget(card)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self._frames_edit = QLineEdit(row)
        self._frames_edit.setObjectName("intakeFramesDirEdit")
        self._frames_edit.setPlaceholderText(r"D:\DCIM\100MEDIA")
        self._frames_edit.textChanged.connect(self._field_changed)
        browse = QPushButton("Browse…", row)
        browse.setProperty("secondary", True)
        browse.clicked.connect(self._on_browse)
        row_layout.addWidget(self._frames_edit, stretch=1)
        row_layout.addWidget(browse)

        form.addRow("Where are this flight's photos?", row)
        card_layout.addLayout(form)

        self._echo_label = QLabel("", card)
        self._echo_label.setObjectName("intakeFramesDirEcho")
        self._echo_label.setProperty("role", "hint")
        self._echo_label.setWordWrap(True)
        card_layout.addWidget(self._echo_label)

        layout.addWidget(card)
        layout.addStretch(1)
        self._refresh_echo()

    # ------------------------------------------------------------------

    def _on_browse(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Select this flight's photo folder", self._frames_edit.text().strip()
        )
        if path:
            self._frames_edit.setText(path)

    def _refresh_echo(self) -> None:
        self._echo_label.setText(describe_frames_folder(self._frames_edit.text()))

    def _field_changed(self, *_args) -> None:
        # The echo follows the text even while signals are suspended: it
        # describes what is on screen, and is never itself a draft change.
        self._refresh_echo()
        if self._suspend_signals:
            return
        self.fieldChanged.emit()

    # ------------------------------------------------------------------

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._suspend_signals = True
        self._frames_edit.setText(draft.frames_dir)
        self._suspend_signals = False
        self._refresh_echo()

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        draft.frames_dir = self._frames_edit.text().strip()
