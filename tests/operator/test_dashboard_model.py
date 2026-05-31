from __future__ import annotations

"""Tests for the dashboard Qt models — verify they render tnv.dashboard
data verbatim, with the schedule-status / pipeline-status colors
applied per the documented banding.

Note: pipeline_status / status_for / cadence math are tested under
tnv.dashboard in tests/test_dashboard.py (PR #29). These tests only
verify the GUI layer wires that data through correctly.
"""

from datetime import date

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QBrush

from tests.operator.conftest import (
    attach_analysis,
    attach_deliverable_pdf,
    make_synthetic_customer,
    make_synthetic_site,
)
from tnv.dashboard import load_all_customers, load_all_sites

from terranova_operator.models.dashboard_model import (
    CUSTOMER_COLUMN_LOSS,
    CUSTOMER_COLUMN_PIPELINE,
    CUSTOMER_COLUMN_STATUS,
    CustomerDashboardModel,
    PORTFOLIO_COLUMN_CUSTOMER,
    PORTFOLIO_COLUMN_DELIVERED,
    PORTFOLIO_COLUMN_OVERDUE,
    PortfolioModel,
)


@pytest.fixture
def dashboard_repo(tmp_path):
    make_synthetic_customer(
        tmp_path, "acme", trade_name="Acme Energy", total_sites=3,
        total_capacity_mw=200, inspection_cadence="annual",
    )

    delivered_site = make_synthetic_site(
        tmp_path, "acme-delivered-2024-01-15", name="Acme Delivered",
        customer_slug="acme", capacity_mw=95, flight_date="2024-01-15",
    )
    attach_analysis(delivered_site, anomaly_count=10, high_severity_count=2,
                    annual_revenue_loss_usd=4200.0)
    attach_deliverable_pdf(delivered_site, name="acme-delivered-2024-01-15")

    in_flight_site = make_synthetic_site(
        tmp_path, "acme-inflight-2026-03-15", name="Acme In-Flight",
        customer_slug="acme", capacity_mw=60, flight_date="2026-03-15",
    )
    attach_analysis(in_flight_site, anomaly_count=5, high_severity_count=1,
                    annual_revenue_loss_usd=1800.0)

    make_synthetic_site(
        tmp_path, "acme-fresh-2026-05-01", name="Acme Fresh",
        customer_slug="acme", capacity_mw=45, flight_date="2026-05-01",
    )

    return tmp_path


def test_portfolio_model_rows_match_customer_count(dashboard_repo):
    profiles = load_all_customers(dashboard_repo)
    sites = load_all_sites(dashboard_repo)
    model = PortfolioModel(profiles, sites, today=date(2026, 5, 31))
    assert model.rowCount() == 1
    assert model.data(model.index(0, PORTFOLIO_COLUMN_CUSTOMER)) == "Acme Energy"


def test_portfolio_model_counts_delivered(dashboard_repo):
    profiles = load_all_customers(dashboard_repo)
    sites = load_all_sites(dashboard_repo)
    model = PortfolioModel(profiles, sites, today=date(2026, 5, 31))
    assert model.data(model.index(0, PORTFOLIO_COLUMN_DELIVERED)) == 1


def test_portfolio_model_flags_overdue_with_color(dashboard_repo):
    profiles = load_all_customers(dashboard_repo)
    sites = load_all_sites(dashboard_repo)
    # Today is well past the delivered site's annual cadence (flight 2024-01-15
    # + 12 months -> due 2025-01-15; today 2026-05-31 -> OVERDUE).
    model = PortfolioModel(profiles, sites, today=date(2026, 5, 31))
    assert model.data(model.index(0, PORTFOLIO_COLUMN_OVERDUE)) == 1
    brush = model.data(
        model.index(0, PORTFOLIO_COLUMN_OVERDUE), Qt.ItemDataRole.BackgroundRole
    )
    assert isinstance(brush, QBrush)


def test_portfolio_model_empty_repo(tmp_path):
    model = PortfolioModel([], [], today=date(2026, 5, 31))
    assert model.rowCount() == 0


def test_portfolio_model_invalid_index_returns_none(dashboard_repo):
    profiles = load_all_customers(dashboard_repo)
    sites = load_all_sites(dashboard_repo)
    model = PortfolioModel(profiles, sites, today=date(2026, 5, 31))
    assert model.data(QModelIndex()) is None
    assert model.data(model.index(0, 0), Qt.ItemDataRole.EditRole) is None


def test_customer_model_shows_delivered_site_with_loss(dashboard_repo):
    profiles = load_all_customers(dashboard_repo)
    sites = load_all_sites(dashboard_repo)
    acme = next(p for p in profiles if p.slug == "acme")
    acme_sites = [s for s in sites if s.customer_slug == "acme"]

    model = CustomerDashboardModel(acme_sites, acme.cadence, date(2026, 5, 31))
    assert model.rowCount() == 3

    delivered_row = next(
        row for row in range(model.rowCount())
        if model.data(model.index(row, CUSTOMER_COLUMN_PIPELINE)) == "delivered"
    )
    assert model.data(model.index(delivered_row, CUSTOMER_COLUMN_LOSS)) == "$4,200"


def test_customer_model_status_column_paints(dashboard_repo):
    profiles = load_all_customers(dashboard_repo)
    sites = load_all_sites(dashboard_repo)
    acme = next(p for p in profiles if p.slug == "acme")
    acme_sites = [s for s in sites if s.customer_slug == "acme"]

    model = CustomerDashboardModel(acme_sites, acme.cadence, date(2026, 5, 31))
    for row in range(model.rowCount()):
        index = model.index(row, CUSTOMER_COLUMN_STATUS)
        brush = model.data(index, Qt.ItemDataRole.BackgroundRole)
        # Every status string this fixture produces has a documented color.
        assert isinstance(brush, QBrush), model.data(index)


def test_customer_model_set_data_replaces_rows(dashboard_repo):
    model = CustomerDashboardModel([], "annual", date(2026, 5, 31))
    assert model.rowCount() == 0

    sites = load_all_sites(dashboard_repo)
    model.set_data(sites, "annual", date(2026, 5, 31))
    assert model.rowCount() == len(sites)
