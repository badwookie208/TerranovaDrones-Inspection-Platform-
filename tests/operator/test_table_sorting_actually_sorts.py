from __future__ import annotations

"""Clicking a column header reorders the table, on the value not the rendering.

🔴 THE DEFECT. Sites, Punchlist and Audit all call `setSortingEnabled(True)` and
`sortByColumn(...)`, and none of their models implemented `sort()`.
`QAbstractTableModel.sort` is a no-op by default, so the header painted an arrow,
the operator clicked, and nothing moved. Driven before the fix:

    5: rows as loaded           : ['Alpha', 'Mike', 'Zulu']
    5: after sort ascending     : ['Alpha', 'Mike', 'Zulu']
    5: after sort descending    : ['Alpha', 'Mike', 'Zulu']
    5: model implements sort()  : False

🔑 THE LIST IS REORDERED, NOT WRAPPED IN A PROXY. `QSortFilterProxyModel` is the
shorter fix and the wrong one: all three models expose `site_at(row)` /
`anomaly_at(row)` / `event_at(row)`, and callers pass VIEW rows straight in —
`SitesScreen.selected_site` does exactly that. Behind a proxy those become proxy
rows and each call quietly returns the neighbouring record. The "still returns
the right record after sorting" tests below are the ones that would have caught
that, and they matter more than the sorting itself: wrong-record-silently is a
worse bug than does-not-sort.

⚠️ AND THE KEY IS THE VALUE, NOT THE STRING. These tables render `f"{cap:g}"`,
`f"{dt:+.1f}"`, `f"${loss:,.0f}"`. Sorting the text puts 10 before 9 and $1,200
before $900.
"""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt

from tests.operator.conftest import make_synthetic_customer, make_synthetic_site
from terranova_operator.models.site_model import (
    COLUMN_CAPACITY_MW,
    COLUMN_FLIGHT_DATE,
    COLUMN_NAME,
    SiteTableModel,
)
from terranova_operator.services.customers import Site


def _site(short_id: str, name: str, capacity: float = 0.0,
          flight_date: str = "2026-01-01") -> Site:
    return Site(short_id=short_id, name=name, customer_slug="acme",
                customer_name="Acme", location="TX", capacity_mw=capacity,
                flight_date=flight_date, aircraft="M3T",
                source_path=__import__("pathlib").Path("."))


def _col(model, column: int) -> list:
    return [model.data(model.index(r, column), Qt.ItemDataRole.DisplayRole)
            for r in range(model.rowCount())]


# --------------------------------------------------------------------------- #
# It sorts at all                                                              #
# --------------------------------------------------------------------------- #


def test_sorting_reorders_the_rows():
    """🔴 THE DEFECT ITSELF."""
    model = SiteTableModel([_site("c", "Zulu"), _site("a", "Alpha"),
                            _site("b", "Mike")])

    model.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)

    assert _col(model, COLUMN_NAME) == ["Alpha", "Mike", "Zulu"]


def test_descending_is_the_reverse():
    model = SiteTableModel([_site("a", "Alpha"), _site("c", "Zulu"),
                            _site("b", "Mike")])

    model.sort(COLUMN_NAME, Qt.SortOrder.DescendingOrder)

    assert _col(model, COLUMN_NAME) == ["Zulu", "Mike", "Alpha"]


def test_numbers_sort_as_numbers_not_as_text():
    """⚠️ Capacity renders `f"{x:g}"`. As text, "10" precedes "9"."""
    model = SiteTableModel([_site("a", "A", capacity=9.0),
                            _site("b", "B", capacity=10.0),
                            _site("c", "C", capacity=100.0)])

    model.sort(COLUMN_CAPACITY_MW, Qt.SortOrder.AscendingOrder)

    assert _col(model, COLUMN_NAME) == ["A", "B", "C"]


def test_text_sorts_case_insensitively():
    """Operators read these as words. A byte sort files "acme" after "Zulu"."""
    model = SiteTableModel([_site("a", "zulu"), _site("b", "Alpha")])

    model.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)

    assert _col(model, COLUMN_NAME) == ["Alpha", "zulu"]


def test_blanks_go_last_in_both_directions():
    """🔑 Folding blanks into the comparison would float every unmeasured row to
    the top of a DESCENDING sort — which is exactly where the operator looks."""
    model = SiteTableModel([_site("a", "A", capacity=5.0),
                            _site("b", "B"),                 # no capacity
                            _site("c", "C", capacity=9.0)])

    model.sort(COLUMN_CAPACITY_MW, Qt.SortOrder.AscendingOrder)
    assert _col(model, COLUMN_NAME)[-1] == "B"

    model.sort(COLUMN_CAPACITY_MW, Qt.SortOrder.DescendingOrder)
    assert _col(model, COLUMN_NAME)[-1] == "B"


def test_an_unsortable_column_leaves_the_order_alone():
    """Silently sorting by something else would be its own lie."""
    model = SiteTableModel([_site("c", "Zulu"), _site("a", "Alpha")])
    before = _col(model, COLUMN_NAME)

    model.sort(999, Qt.SortOrder.AscendingOrder)

    assert _col(model, COLUMN_NAME) == before


def test_sorting_an_empty_table_does_not_raise():
    SiteTableModel([]).sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)


def test_a_key_that_raises_does_not_kill_the_slot(monkeypatch):
    """Model rows are data off disk. A field of the wrong type must not raise
    inside a Qt slot, where the exception is swallowed to a stderr that is None
    under pythonw and the table simply stops responding."""
    model = SiteTableModel([_site("a", "A"), _site("b", "B")])
    monkeypatch.setitem(
        SiteTableModel.SORT_KEYS, COLUMN_NAME,
        lambda s: (_ for _ in ()).throw(RuntimeError("bad row")))

    model.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)   # must not raise

    assert model.rowCount() == 2, "no row was lost"


# --------------------------------------------------------------------------- #
# The accessors still return the right record                                  #
# --------------------------------------------------------------------------- #


def test_site_at_follows_the_sort():
    """🔑 THE PROXY TRAP, pinned. Callers pass VIEW rows into `site_at`; behind a
    QSortFilterProxyModel this would return the wrong site with nothing to
    indicate it."""
    model = SiteTableModel([_site("c", "Zulu"), _site("a", "Alpha")])

    model.sort(COLUMN_NAME, Qt.SortOrder.AscendingOrder)

    assert model.site_at(0).short_id == "a"
    assert model.site_at(1).short_id == "c"


def test_the_sites_screen_selection_survives_sorting(qtbot, tmp_path):
    """End-to-end through the real screen: sort, select row 0, and the short_id
    must be the one displayed there — the exact path #568 wired up."""
    from terranova_operator.screens.sites import SitesScreen

    make_synthetic_customer(tmp_path, "acme")
    for short_id, name in (("acme-z-2026-01-01", "Zulu"),
                           ("acme-a-2026-01-01", "Alpha")):
        make_synthetic_site(tmp_path, short_id, name=name, customer_slug="acme")
    screen = SitesScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)

    screen._table.sortByColumn(COLUMN_NAME, Qt.SortOrder.AscendingOrder)
    screen._table.selectRow(0)

    shown = screen._model.data(screen._model.index(0, COLUMN_NAME),
                               Qt.ItemDataRole.DisplayRole)
    assert shown == "Alpha"
    assert screen.selected_short_id() == "acme-a-2026-01-01"


# --------------------------------------------------------------------------- #
# The other two tables                                                         #
# --------------------------------------------------------------------------- #


def test_audit_events_sort_and_event_at_follows():
    from terranova_operator.models.audit_model import (
        COLUMN_TIMESTAMP,
        AuditTableModel,
    )

    model = AuditTableModel([
        {"timestamp_utc": "2026-08-08T12:00:00Z", "event_type": "late"},
        {"timestamp_utc": "2026-08-08T09:00:00Z", "event_type": "early"},
    ])

    model.sort(COLUMN_TIMESTAMP, Qt.SortOrder.AscendingOrder)

    assert model.event_at(0)["event_type"] == "early"


def test_an_audit_event_missing_the_key_does_not_raise():
    """Events are plain dicts off the log; older ones lack newer fields."""
    from terranova_operator.models.audit_model import (
        COLUMN_TIMESTAMP,
        AuditTableModel,
    )

    model = AuditTableModel([{"event_type": "no timestamp"},
                             {"timestamp_utc": "2026-08-08T09:00:00Z"}])

    model.sort(COLUMN_TIMESTAMP, Qt.SortOrder.AscendingOrder)

    assert model.rowCount() == 2
    assert model.event_at(1).get("timestamp_utc") is None, "blank sorts last"
