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
        """Bind the panel to a site — after the intake's Submit, or when the
        operator opens an already-submitted site from the Sites screen.

        Subclasses override to populate themselves from the site dir, and call
        ``super().set_site(...)`` FIRST so the per-site reset below happens
        before they repopulate.
        """
        if short_id != self._short_id:
            # 🔴 Widget state is per-panel, but the data it describes is
            # per-SITE. Anything the operator toggled for the previous site
            # keeps its value across the rebind unless the panel clears it, and
            # `refresh()` only rebuilds what it reads off disk. Verified before
            # this hook existed: tick the Deliver panel's DLP checklist for
            # site A, rebind to site B, and Ship is enabled on B against a
            # checklist that was never completed for it — across customers.
            self.reset_for_new_site()
        self._short_id = short_id
        self._vertical = vertical

    def reset_for_new_site(self) -> None:
        """Drop operator-entered widget state that belongs to the OLD site.

        Called by :meth:`set_site` only when the site actually changes, so a
        re-submit of the site already open does not throw away work in
        progress. Default is a no-op: panels that render purely from disk
        (Punchlist, Review queue) rebuild themselves in ``refresh()``.
        """

    def is_busy(self) -> bool:
        """True while this panel owns a running worker.

        The shell refuses to rebind the panels mid-run: the log, the stage
        list and the status line would then describe site B while the thread
        is still writing into site A.
        """
        return False

    def short_id(self) -> str:
        return self._short_id

    def vertical(self) -> str:
        return self._vertical
