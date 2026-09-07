from __future__ import annotations

"""Learn screen — the **Learn** nav-rail entry.

One place a new hire can find the training material from inside the app,
because until now there was none. The documents existed in ``docs/operator/``
and nothing in the running application pointed at them, so finding them
required already knowing they were there.

⛔ **Every resource here is checked on disk before its button is enabled**, and
a missing one says so on the screen. This is not defensive habit — it is the
specific defect this screen must not reproduce. The two Start Menu shortcuts
ship pointing at files that no longer exist, and because they launch under
``pythonw`` they show no window and no error at all: a new hire clicks, nothing
happens, forever, and concludes they broke it. A disabled button with a reason
beside it is the opposite of that failure.
"""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.screens.intake_panels._base import make_section_header
from terranova_operator.services.config import locate_repo_root


class LearnResource:
    """One openable document, and what to say when it is not there."""

    def __init__(self, key: str, title: str, blurb: str, relative_path: str) -> None:
        self.key = key
        self.title = title
        self.blurb = blurb
        self.relative_path = relative_path

    def path(self, repo_root: Path) -> Path:
        return repo_root / self.relative_path


# Ordered as a new hire meets them: the deck to sit through, the written
# procedure to work from, the glossary to look things up in, and the paper
# form that goes to site.
LEARN_RESOURCES: tuple[LearnResource, ...] = (
    LearnResource(
        "deck",
        "Training deck — your first inspection",
        "Eighteen slides, with real screenshots of this app. Start here on "
        "day one. Opens in your browser; arrow keys move between slides.",
        "docs/operator/training/first-inspection.html",
    ),
    LearnResource(
        "start_here",
        "Start here — the written procedure",
        "The same journey as the deck, with every command you can copy. "
        "Half a day, plus about an hour where the computer works alone.",
        "docs/operator/START-HERE.md",
    ),
    LearnResource(
        "glossary",
        "Glossary",
        "Plain-English meanings for every term you will meet — ΔT, "
        "emissivity, irradiance, bypass diode, publishable.",
        "docs/operator/GLOSSARY.md",
    ),
    LearnResource(
        "preflight_form",
        "Pre-flight intake form",
        "The paper form filled in at the site. Print it and take it with "
        "you. The rows marked STOP IF NO mean it.",
        "customers/_template/PRE-FLIGHT-INTAKE.md",
    ),
    LearnResource(
        "substation",
        "Substations",
        "Substation review and delivery are terminal-only today. This "
        "explains what the app cannot yet do for you, and what to run "
        "instead.",
        "docs/operator/substation-bootstrap.md",
    ),
    LearnResource(
        "substation_first_flight",
        "Substation first-flight checklist",
        "Read this before planning a substation flight, not on the day. "
        "Several items are phone calls to the utility that cannot be made "
        "from site, and one of them decides whether the imagery can be "
        "processed at all.",
        "docs/operator/substation-first-flight-checklist.md",
    ),
)


class LearnScreen(QWidget):
    """Top-level screen for the **Learn** nav-rail entry.

    Stateless across refreshes: :meth:`refresh` re-checks every path, so a
    document that arrives (or is deleted) after the app started is reflected
    the next time the screen is shown, without a file watcher.
    """

    def __init__(self, repo_root: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()
        self._rows: dict[str, tuple[QPushButton, QLabel]] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Same header treatment as every other screen, so Learn does not
        # read as a bolt-on.
        layout.addWidget(make_section_header("Learn", self))

        intro = QLabel(
            "Everything written for someone who started this week. You do not "
            "need a solar, electrical, drone or programming background to "
            "follow any of it.",
            self,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        for resource in LEARN_RESOURCES:
            layout.addWidget(self._build_row(resource))

        note = QLabel(
            "If you get stuck somewhere none of these cover, that is a gap in "
            "the documentation, not a failure on your part. Say so, so it can "
            "be fixed for the next person.",
            self,
        )
        note.setWordWrap(True)
        note.setObjectName("learnFooterNote")
        layout.addWidget(note)

        layout.addStretch(1)
        self.refresh()

    # -- construction ------------------------------------------------------

    def _build_row(self, resource: LearnResource) -> QFrame:
        card = QFrame(self)
        # Two object names: "card" picks up the shared surface styling from
        # the theme, the per-resource name is what the tests address.
        card.setObjectName("card")
        card.setProperty("learnKey", resource.key)
        card.setFrameShape(QFrame.Shape.NoFrame)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(4)

        title = QLabel(resource.title, card)
        title.setObjectName(f"learn-title-{resource.key}")
        card_layout.addWidget(title)

        blurb = QLabel(resource.blurb, card)
        blurb.setWordWrap(True)
        card_layout.addWidget(blurb)

        action_row = QHBoxLayout()
        button = QPushButton("Open", card)
        button.setObjectName(f"learn-open-{resource.key}")
        button.clicked.connect(lambda _=False, r=resource: self._open(r))
        action_row.addWidget(button)

        status = QLabel("", card)
        status.setObjectName(f"learn-status-{resource.key}")
        status.setWordWrap(True)
        status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        action_row.addWidget(status, stretch=1)

        card_layout.addLayout(action_row)
        self._rows[resource.key] = (button, status)
        return card

    # -- behaviour ---------------------------------------------------------

    def refresh(self) -> None:
        """Re-check every path and enable or disable its button accordingly.

        A button that is enabled here is a promise that clicking it opens
        something. Leaving one enabled over a missing file would reproduce
        the silent Start Menu failure inside the app.
        """
        for resource in LEARN_RESOURCES:
            button, status = self._rows[resource.key]
            path = resource.path(self._repo_root)
            if path.is_file():
                button.setEnabled(True)
                status.setText(str(path))
            else:
                button.setEnabled(False)
                status.setText(
                    f"Not found at {path} — this document is missing from "
                    f"this checkout. Ask for it rather than working around it."
                )

    def _open(self, resource: LearnResource) -> bool:
        """Open one resource in the OS default handler.

        Returns whether the open was attempted, so the caller (and the tests)
        can tell a refusal from a handoff. Re-checks existence at click time:
        the file may have been deleted since the last refresh, and opening a
        stale path is exactly how a silent no-op happens.
        """
        path = resource.path(self._repo_root)
        if not path.is_file():
            self.refresh()
            return False
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        return True
