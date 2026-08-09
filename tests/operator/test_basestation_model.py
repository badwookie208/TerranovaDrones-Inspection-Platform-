"""Base-station Qt table model (G8 β2a).

🔑 THE TWO THINGS WORTH TESTING HERE ARE BOTH ABOUT NOT LYING:

1. `basestation_at()` takes a SOURCE row. β2b puts a QSortFilterProxyModel in
   front of this model, so a view row and a source row diverge the moment the
   operator clicks a column header. #577 fixed exactly this bug elsewhere in the
   app, where a sort proxy made a row-index accessor return the NEIGHBOURING
   record. The proxy test below is the guard for β2b.
2. A typical antenna height of 0.0 means NO PREFILL, and must not render as
   "0.00 m" — which would state that the antenna sat at ground level. Same
   fabrication pattern as #590/#591, in the one cell a reader is most likely to
   mistake for a measurement.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QSortFilterProxyModel, Qt  # noqa: E402

from terranova_operator.models.basestation_model import (  # noqa: E402
    COLUMN_LABEL,
    COLUMN_MODEL,
    COLUMN_SERIAL,
    COLUMN_STATUS,
    COLUMN_TYPICAL_HEIGHT,
    NO_PREFILL_DISPLAY,
    BasestationTableModel,
)
from tnv.basestation_profiles import BasestationProfile  # noqa: E402


def _p(serial, **kw):
    return BasestationProfile(
        serial=serial, model=kw.pop("model", "DJI D-RTK 2"), **kw
    )


def _text(model, row, col):
    return model.data(model.index(row, col), Qt.ItemDataRole.DisplayRole)


# --------------------------------------------------------------------------- #
# Shape                                                                        #
# --------------------------------------------------------------------------- #


def test_row_and_column_counts(qtbot):
    model = BasestationTableModel([_p("A"), _p("B")])
    assert model.rowCount() == 2
    assert model.columnCount() == 5


def test_set_data_replaces_the_rows(qtbot):
    model = BasestationTableModel([_p("A")])
    model.set_data([_p("X"), _p("Y")])
    assert [_text(model, r, COLUMN_SERIAL) for r in range(2)] == ["X", "Y"]


def test_an_out_of_range_row_is_none_not_an_exception(qtbot):
    model = BasestationTableModel([_p("A")])
    assert model.basestation_at(5) is None
    assert model.basestation_at(-1) is None


# --------------------------------------------------------------------------- #
# Rendering                                                                    #
# --------------------------------------------------------------------------- #


def test_the_label_falls_back_to_the_serial(qtbot):
    model = BasestationTableModel([_p("A"), _p("B", display_name="Yellow")])
    assert _text(model, 0, COLUMN_LABEL) == "A"
    assert _text(model, 1, COLUMN_LABEL) == "Yellow"


def test_status_shows_the_decommission_date(qtbot):
    model = BasestationTableModel([
        _p("A"), _p("B", decommissioned_at_utc="2026-08-09"),
    ])
    assert _text(model, 0, COLUMN_STATUS) == "Active"
    assert "2026-08-09" in _text(model, 1, COLUMN_STATUS)


def test_model_column_shows_the_model(qtbot):
    model = BasestationTableModel([_p("A", model="Emlid Reach RS2")])
    assert _text(model, 0, COLUMN_MODEL) == "Emlid Reach RS2"


# --------------------------------------------------------------------------- #
# ⚠️ The prefill cell must not read as a measurement                           #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("height", [0.0, -1.0])
def test_no_prefill_renders_as_a_dash_not_as_zero_metres(qtbot, height):
    """🔴 "0.00 m" would state the antenna sat at ground level. 0.0 is the
    no-prefill sentinel — the same class of bug as a fabricated sun elevation
    (#571) or a config constant printed as measured (#590/#591)."""
    model = BasestationTableModel([_p("A", typical_antenna_height_m=height)])
    assert _text(model, 0, COLUMN_TYPICAL_HEIGHT) == NO_PREFILL_DISPLAY


def test_a_real_prefill_is_labelled_typical(qtbot):
    """The word carries the meaning. Without it the column is indistinguishable
    from a measured height."""
    model = BasestationTableModel([_p("A", typical_antenna_height_m=1.8)])
    cell = _text(model, 0, COLUMN_TYPICAL_HEIGHT)
    assert "1.80 m" in cell
    assert "typical" in cell.lower(), cell


# --------------------------------------------------------------------------- #
# ⭐ The proxy hazard — the guard for β2b                                       #
# --------------------------------------------------------------------------- #


def test_basestation_at_takes_a_SOURCE_row_and_a_proxy_reorders_them(qtbot):
    """⭐ THE #577 SHAPE. Sorting the view changes which record sits at view row
    0, while `basestation_at(0)` still answers about SOURCE row 0. β2b must
    `mapToSource()` before calling it — this test demonstrates that the two
    genuinely diverge, so the requirement is not theoretical."""
    model = BasestationTableModel([_p("Z"), _p("A"), _p("M")])
    proxy = QSortFilterProxyModel()
    proxy.setSourceModel(model)
    proxy.sort(COLUMN_SERIAL, Qt.SortOrder.AscendingOrder)

    view_row_0 = proxy.data(proxy.index(0, COLUMN_SERIAL),
                            Qt.ItemDataRole.DisplayRole)
    assert view_row_0 == "A", "the proxy did not sort; the test proves nothing"

    # The trap: same row number, different record.
    assert model.basestation_at(0).serial == "Z"

    # The correct route.
    source_row = proxy.mapToSource(proxy.index(0, COLUMN_SERIAL)).row()
    assert model.basestation_at(source_row).serial == "A"


def test_the_accessor_returns_the_dataclass_not_a_display_string(qtbot):
    """Selection-driven actions (Edit / Decommission) need the record, not the
    rendered text."""
    model = BasestationTableModel([_p("A", display_name="Yellow")])
    got = model.basestation_at(0)
    assert isinstance(got, BasestationProfile)
    assert got.serial == "A"
