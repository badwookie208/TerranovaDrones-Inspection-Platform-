from __future__ import annotations

"""Sorting for the operator's tables, keyed on VALUES rather than renderings.

🔴 WHY THIS EXISTS. Sites, Punchlist and Audit all call
``QTableView.setSortingEnabled(True)`` and ``sortByColumn(...)``, and none of
their models implemented ``sort()``. ``QAbstractTableModel.sort`` is a no-op by
default, so the header painted an arrow, the operator clicked it, and nothing
moved — a control that looks like it works and does nothing. Driven:

    5: rows as loaded           : ['Alpha', 'Mike', 'Zulu']
    5: after sort ascending     : ['Alpha', 'Mike', 'Zulu']
    5: after sort descending    : ['Alpha', 'Mike', 'Zulu']

🔑 REORDER THE UNDERLYING LIST, DO NOT WRAP IN A PROXY. A
``QSortFilterProxyModel`` is the shorter fix and the wrong one here: every one of
these models exposes ``site_at(row)`` / ``anomaly_at(row)`` / ``event_at(row)``,
and callers pass VIEW rows straight into them (``SitesScreen.selected_site``
does exactly that). Behind a proxy those rows are proxy rows, and every such call
would quietly return the neighbouring record — a wrong site, a wrong anomaly, a
wrong audit event, with nothing to indicate it. Sorting the list keeps model rows
and view rows identical, so those accessors stay correct by construction.

⚠️ AND SORT THE VALUE, NOT THE STRING. The tables render `f"{capacity:g}"`,
`f"{delta_t:+.1f}"`, `f"${loss:,.0f}"`. Sorting the rendered text puts 10 MW
before 9 MW, and ``$1,200`` before ``$900``. Each model declares key functions
that reach the underlying field.
"""

from typing import Any, Callable

from PySide6.QtCore import QAbstractTableModel, Qt


class SortableTableModel(QAbstractTableModel):
    """Mixin-ish base: subclasses declare ``SORT_KEYS`` and the row accessors.

    ``SORT_KEYS`` maps a column index to a callable taking the row object and
    returning something comparable. A column absent from the mapping is not
    sortable and clicking it leaves the order untouched — deliberately, because
    silently sorting by something else would be its own lie.
    """

    #: column index -> key function over the row object.
    SORT_KEYS: dict[int, Callable[[Any], Any]] = {}

    def _rows(self) -> list:
        raise NotImplementedError

    def _set_rows(self, rows: list) -> None:
        raise NotImplementedError

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder):
        key = self.SORT_KEYS.get(column)
        if key is None:
            return
        rows = list(self._rows())
        if not rows:
            return

        def _safe(row: Any):
            # A model row is data off disk: a missing field, a None, or a string
            # where a number was expected must not raise INSIDE a Qt slot, where
            # the exception is swallowed to a stderr that is None under pythonw
            # and the table simply stops responding.
            try:
                value = key(row)
            except Exception:  # noqa: BLE001
                value = None
            return value

        # Two passes so blanks land LAST in both directions. Folding them into
        # the comparison instead would float every unmeasured row to the top on
        # a descending sort, which is where the operator's attention goes.
        keyed = [(_safe(r), r) for r in rows]
        present = [(v, r) for v, r in keyed if v is not None and v != ""]
        missing = [r for v, r in keyed if v is None or v == ""]

        self.layoutAboutToBeChanged.emit()
        present.sort(key=lambda pair: pair[0],
                     reverse=(order == Qt.SortOrder.DescendingOrder))
        self._set_rows([r for _, r in present] + missing)
        self.layoutChanged.emit()


def as_float(value: Any) -> float | None:
    """Numeric sort key that never raises. ``None`` for anything unusable, so
    the blank-handling above catches it rather than a comparison exploding."""
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def as_text(value: Any) -> str:
    """Case-insensitive text key. Operators read these as words, not bytes, so
    "acme" and "Acme" belong next to each other."""
    return str(value or "").casefold()
