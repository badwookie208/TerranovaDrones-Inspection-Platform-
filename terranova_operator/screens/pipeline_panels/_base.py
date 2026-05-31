from __future__ import annotations

"""Shared base for the post-Submit pipeline panels.

Each pipeline panel takes a (short_id, vertical) pair via
:meth:`set_site` once the intake's Submit fires; the panel uses
the values to resolve a site dir and start its own work
(``ProcessWorker``, loading anomalies, opening deliverable folder).

Distinct from :class:`IntakePanelBase` because:

* These panels do not read/write the intake draft — they consume the
  already-submitted site.toml on disk.
* Their lifecycle is gated: disabled until Submit, enabled after.
"""

from PySide6.QtWidgets import QWidget


class PipelinePanelBase(QWidget):
    section_title: str = ""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._short_id: str = ""
        self._vertical: str = ""

    def set_site(self, short_id: str, vertical: str) -> None:
        """Called by the shell after the intake's Submit succeeds.

        Subclasses override to populate themselves from the site dir.
        """
        self._short_id = short_id
        self._vertical = vertical

    def short_id(self) -> str:
        return self._short_id

    def vertical(self) -> str:
        return self._vertical
