from __future__ import annotations

"""Common scaffolding for intake panels.

Every panel:

* Receives the shared :class:`IntakeDraft` instance.
* Implements :meth:`populate_from_draft` (called by the shell when
  the draft is loaded / swapped).
* Implements :meth:`apply_to_draft` (called by the shell right
  before auto-save).
* Emits :attr:`fieldChanged` so the shell knows when to schedule
  the auto-save.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from terranova_operator.services.intake_draft import IntakeDraft


class IntakePanelBase(QWidget):
    fieldChanged = Signal()

    section_title: str = ""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        raise NotImplementedError

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        raise NotImplementedError


def make_section_header(title: str, parent: QWidget) -> QLabel:
    label = QLabel(title, parent)
    label.setObjectName("sectionHeader")
    return label


def make_card(parent: QWidget) -> QWidget:
    card = QWidget(parent)
    card.setObjectName("card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 12, 16, 16)
    layout.setSpacing(8)
    return card
