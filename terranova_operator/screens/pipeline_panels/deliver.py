from __future__ import annotations

"""Deliver panel — standalone QWidget version of the wizard's DeliverPage.

Lists the contents of ``sites/<short_id>/deliverable/`` and exposes
an Open-folder button that hands off to the OS file browser via
``QDesktopServices.openUrl``. Customer-side delivery channels stay
in PS1 for v1."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from terranova_operator.screens.intake_panels._base import (
    make_card,
    make_section_header,
)
from terranova_operator.screens.pipeline_panels._base import PipelinePanelBase


class DeliverPanel(PipelinePanelBase):
    section_title = "Deliver"

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        self._site_label = QLabel("Site folder:  (submit intake first)", card)
        self._site_label.setObjectName("deliverSiteLabel")
        card_layout.addWidget(self._site_label)

        self._files_list = QListWidget(card)
        self._files_list.setObjectName("deliverFilesList")
        card_layout.addWidget(self._files_list)

        button_row = QHBoxLayout()
        self._open_btn = QPushButton("Open deliverable folder", card)
        self._open_btn.setObjectName("deliverOpenButton")
        self._open_btn.setEnabled(False)
        self._open_btn.clicked.connect(self._on_open_folder)
        button_row.addWidget(self._open_btn)
        button_row.addStretch(1)
        self._status_label = QLabel("", card)
        self._status_label.setObjectName("deliverStatusLabel")
        button_row.addWidget(self._status_label)
        card_layout.addLayout(button_row)

        layout.addWidget(card)
        layout.addStretch(1)

    def set_site(self, short_id: str, vertical: str) -> None:
        super().set_site(short_id, vertical)
        self.refresh()

    def refresh(self) -> None:
        site_dir = self._resolved_site_dir()
        self._files_list.clear()
        if site_dir is None:
            self._site_label.setText("Site folder:  (submit intake first)")
            self._open_btn.setEnabled(False)
            self._status_label.setText("")
            return

        deliverable = site_dir / "deliverable"
        self._site_label.setText(f"Site folder:  {site_dir}")
        if not deliverable.is_dir():
            self._open_btn.setEnabled(False)
            self._status_label.setText("(no deliverable/ folder yet — run Process)")
            return

        for path in sorted(deliverable.iterdir()):
            if not path.is_file():
                continue
            size_kb = path.stat().st_size / 1024
            self._files_list.addItem(f"{path.name}    ({size_kb:,.1f} KB)")
        self._open_btn.setEnabled(True)
        self._status_label.setText(
            f"{self._files_list.count()} file{'s' if self._files_list.count() != 1 else ''} in deliverable/"
        )

    # public test affordances ------------------------------------------
    def deliverable_dir(self) -> Path | None:
        site_dir = self._resolved_site_dir()
        return site_dir / "deliverable" if site_dir is not None else None

    # internals --------------------------------------------------------
    def _resolved_site_dir(self) -> Path | None:
        if not self._short_id:
            return None
        return self._repo_root / "sites" / self._short_id

    def _on_open_folder(self) -> None:
        path = self.deliverable_dir()
        if path is None or not path.is_dir():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
