from __future__ import annotations

"""Qt model tests — no QApplication needed for QAbstractTableModel APIs."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QModelIndex, Qt

from terranova_operator.models.customer_model import (
    COLUMN_CADENCE,
    COLUMN_CAPACITY_MW,
    COLUMN_NAME,
    COLUMN_SITES,
    COLUMN_SLUG,
    CustomerTableModel,
)
from terranova_operator.services.customers import (
    load_customers,
    load_sites,
    site_counts_by_customer,
)


def test_empty_model_has_zero_rows():
    model = CustomerTableModel()
    assert model.rowCount() == 0
    assert model.columnCount() > 0


def test_set_data_populates_rows(synthetic_repo, qtbot):
    customers = load_customers(synthetic_repo)
    sites = load_sites(synthetic_repo)
    counts = site_counts_by_customer(sites)

    model = CustomerTableModel()
    with qtbot.waitSignal(model.modelReset, timeout=500):
        model.set_data(customers, counts)

    assert model.rowCount() == len(customers)

    rows_by_slug = {
        model.data(model.index(row, COLUMN_SLUG)): row for row in range(model.rowCount())
    }
    assert "acme" in rows_by_slug
    acme_row = rows_by_slug["acme"]
    assert model.data(model.index(acme_row, COLUMN_NAME)) == "Acme Energy"
    assert model.data(model.index(acme_row, COLUMN_SITES)) == 2
    assert model.data(model.index(acme_row, COLUMN_CAPACITY_MW)) == "850"
    assert model.data(model.index(acme_row, COLUMN_CADENCE)) == "annual"


def test_customer_at_returns_record(synthetic_repo):
    customers = load_customers(synthetic_repo)
    model = CustomerTableModel(customers, {})
    assert model.customer_at(0) is not None
    assert model.customer_at(99) is None


def test_slug_column_header_is_short_id_not_slug():
    """Drift-guard: the user-visible column header for the slug
    column reads 'Short ID', not 'Slug'. Per the strategic-direction
    memo's fresh-hire UX bar — 'slug' is dev jargon that a no-code
    drone-tech hire wouldn't recognize.
    """
    model = CustomerTableModel()
    header = model.headerData(
        COLUMN_SLUG, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole
    )
    assert header == "Short ID", (
        f"Customer-table slug column header changed to {header!r}; "
        "should be 'Short ID' per the 2026-06-24 newcomer assessment "
        "(docs/scoping/operator-gui-newcomer-assessment-2026-06-24.md)."
    )


def test_data_only_responds_to_display_role(synthetic_repo):
    customers = load_customers(synthetic_repo)
    model = CustomerTableModel(customers, {})
    index = model.index(0, COLUMN_NAME)
    assert model.data(index, Qt.ItemDataRole.DisplayRole) is not None
    assert model.data(index, Qt.ItemDataRole.EditRole) is None


def test_invalid_index_returns_none(synthetic_repo):
    customers = load_customers(synthetic_repo)
    model = CustomerTableModel(customers, {})
    assert model.data(QModelIndex()) is None
    assert model.rowCount(model.index(0, 0)) == 0
