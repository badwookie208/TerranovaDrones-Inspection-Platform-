from __future__ import annotations

from datetime import date

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from tests.operator.conftest import (
    attach_analysis,
    attach_deliverable_pdf,
    make_synthetic_customer,
    make_synthetic_site,
)

from terranova_operator.screens.dashboard import (
    PORTFOLIO_LABEL,
    PORTFOLIO_SLUG,
    DashboardScreen,
)


@pytest.fixture
def two_customer_repo(tmp_path):
    make_synthetic_customer(
        tmp_path, "acme", trade_name="Acme Energy", total_capacity_mw=400,
        inspection_cadence="semi-annual",
    )
    make_synthetic_customer(
        tmp_path, "permian", legal_name="Orsted", total_capacity_mw=120,
        inspection_cadence="annual",
    )
    acme_site = make_synthetic_site(
        tmp_path, "acme-1-2024-06-10", name="Acme 1", customer_slug="acme",
        capacity_mw=80, flight_date="2024-06-10",
    )
    attach_analysis(acme_site)
    attach_deliverable_pdf(acme_site, name="acme-1-2024-06-10")
    make_synthetic_site(
        tmp_path, "permian-1-2026-04-20", name="Permian 1", customer_slug="permian",
        capacity_mw=60, flight_date="2026-04-20",
    )
    return tmp_path


def test_screen_loads_with_portfolio_view_by_default(qtbot, two_customer_repo):
    screen = DashboardScreen(repo_root=two_customer_repo, today=date(2026, 5, 31))
    qtbot.addWidget(screen)
    assert screen.selected_slug() == PORTFOLIO_SLUG
    assert screen.current_model() is screen.portfolio_model()
    assert screen.portfolio_model().rowCount() == 2


def test_picker_lists_portfolio_first_then_customers(qtbot, two_customer_repo):
    screen = DashboardScreen(repo_root=two_customer_repo, today=date(2026, 5, 31))
    qtbot.addWidget(screen)
    picker = screen._picker
    labels = [picker.itemText(i) for i in range(picker.count())]
    assert labels[0] == PORTFOLIO_LABEL
    assert "Acme Energy" in labels
    assert "Orsted" in labels


def test_selecting_customer_switches_model(qtbot, two_customer_repo):
    screen = DashboardScreen(repo_root=two_customer_repo, today=date(2026, 5, 31))
    qtbot.addWidget(screen)

    screen.select_view("acme")
    assert screen.current_model() is screen.customer_model()
    assert screen.customer_model().rowCount() == 1


def test_selecting_portfolio_after_customer_works(qtbot, two_customer_repo):
    screen = DashboardScreen(repo_root=two_customer_repo, today=date(2026, 5, 31))
    qtbot.addWidget(screen)
    screen.select_view("acme")
    screen.select_view(PORTFOLIO_SLUG)
    assert screen.current_model() is screen.portfolio_model()


def test_rollup_text_shows_coverage(qtbot, two_customer_repo):
    screen = DashboardScreen(repo_root=two_customer_repo, today=date(2026, 5, 31))
    qtbot.addWidget(screen)
    assert "customers" in screen._rollup.text()
    assert "MW" in screen._rollup.text()


def test_empty_repo_renders_empty_portfolio(qtbot, tmp_path):
    screen = DashboardScreen(repo_root=tmp_path, today=date(2026, 5, 31))
    qtbot.addWidget(screen)
    assert screen.portfolio_model().rowCount() == 0
    # Picker still shows the Portfolio entry.
    assert screen._picker.count() == 1
    assert screen._picker.itemData(0) == PORTFOLIO_SLUG


def test_unknown_customer_slug_is_noop(qtbot, two_customer_repo):
    screen = DashboardScreen(repo_root=two_customer_repo, today=date(2026, 5, 31))
    qtbot.addWidget(screen)
    initial = screen.selected_slug()
    screen.select_view("nonexistent")
    assert screen.selected_slug() == initial
