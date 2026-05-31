from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from terranova_operator.models.site_model import (
    COLUMN_FLIGHT_DATE,
    COLUMN_NAME,
    COLUMN_SHORT_ID,
    SiteTableModel,
)
from terranova_operator.services.customers import load_sites, sites_for_customer


def test_set_sites_replaces_contents(synthetic_repo, qtbot):
    sites = sites_for_customer(load_sites(synthetic_repo), "acme")
    model = SiteTableModel()
    with qtbot.waitSignal(model.modelReset, timeout=500):
        model.set_sites(sites)
    assert model.rowCount() == 2

    short_ids = {
        model.data(model.index(row, COLUMN_SHORT_ID)) for row in range(model.rowCount())
    }
    assert short_ids == {"acme-east-2026-03-15", "acme-west-2026-04-20"}


def test_name_falls_back_to_short_id(synthetic_repo):
    sites = sites_for_customer(load_sites(synthetic_repo), "acme")
    sites_no_name = [
        type(s)(
            short_id=s.short_id,
            name="",
            customer_slug=s.customer_slug,
            customer_name=s.customer_name,
            location=s.location,
            capacity_mw=s.capacity_mw,
            flight_date=s.flight_date,
            aircraft=s.aircraft,
            source_path=s.source_path,
        )
        for s in sites
    ]
    model = SiteTableModel(sites_no_name)
    assert model.data(model.index(0, COLUMN_NAME)) == sites_no_name[0].short_id


def test_site_at_bounds(synthetic_repo):
    model = SiteTableModel(load_sites(synthetic_repo))
    assert model.site_at(0) is not None
    assert model.site_at(-1) is None
    assert model.site_at(9999) is None


def test_flight_date_column_present(synthetic_repo):
    sites = sites_for_customer(load_sites(synthetic_repo), "acme")
    model = SiteTableModel(sites)
    dates = {
        model.data(model.index(row, COLUMN_FLIGHT_DATE)) for row in range(model.rowCount())
    }
    assert dates == {"2026-03-15", "2026-04-20"}
