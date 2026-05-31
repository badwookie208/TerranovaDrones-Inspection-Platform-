from __future__ import annotations

"""Dashboard screen — portfolio rollup + per-customer drill-down.

The data layer (``tnv.dashboard.load_all_customers`` /
``load_all_sites``) is the same code path the ``python -m tnv.dashboard``
text dashboard uses; the screen is a thin renderer that swaps between
``PortfolioModel`` (all customers) and ``CustomerDashboardModel`` (one
customer) based on a top-of-screen picker.

Empty portfolio surface
-----------------------

If the on-disk repo has no customers (e.g. CI's fresh checkout before
any onboarding), the picker still shows "Portfolio" and the table is
empty. This matches what ``render_portfolio`` does when no profiles
are present, just without the "Run: .\bin\tnv-new-customer.ps1 ..."
operator hint (that's a CLI affordance; the GUI's equivalent lives on
the Customers screen).
"""

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from tnv.dashboard import (
    CustomerProfile,
    SiteRecord,
    load_all_customers,
    load_all_sites,
)

from terranova_operator.models.dashboard_model import (
    CUSTOMER_COLUMN_SITE,
    CustomerDashboardModel,
    PORTFOLIO_COLUMN_CUSTOMER,
    PortfolioModel,
)
from terranova_operator.services.config import locate_repo_root

PORTFOLIO_SLUG = "__portfolio__"
PORTFOLIO_LABEL = "Portfolio (all customers)"


class DashboardScreen(QWidget):
    def __init__(
        self,
        repo_root: Path | None = None,
        today: date | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo_root = repo_root or locate_repo_root()
        self._today = today or date.today()

        self._profiles: list[CustomerProfile] = []
        self._sites: list[SiteRecord] = []

        self._portfolio_model = PortfolioModel()
        self._customer_model = CustomerDashboardModel()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.addWidget(QLabel("View:", self))

        self._picker = QComboBox(self)
        self._picker.setObjectName("dashboardPicker")
        self._picker.setMinimumWidth(280)
        self._picker.currentIndexChanged.connect(self._on_view_changed)
        top_row.addWidget(self._picker)

        top_row.addStretch(1)
        self._rollup = QLabel("", self)
        self._rollup.setObjectName("dashboardRollup")
        top_row.addWidget(self._rollup)
        layout.addLayout(top_row)

        self._table = QTableView(self)
        self._table.setObjectName("dashboardTable")
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(False)
        self._table.verticalHeader().setVisible(False)
        layout.addWidget(self._table)

        self.refresh()

    def refresh(self) -> None:
        self._profiles = load_all_customers(self._repo_root)
        self._sites = load_all_sites(self._repo_root)
        self._portfolio_model.set_data(self._profiles, self._sites, self._today)
        self._rebuild_picker()
        self._apply_view()

    def selected_slug(self) -> str | None:
        data = self._picker.currentData()
        return data if isinstance(data, str) else None

    def select_view(self, slug: str) -> None:
        for index in range(self._picker.count()):
            if self._picker.itemData(index) == slug:
                self._picker.setCurrentIndex(index)
                return

    def _rebuild_picker(self) -> None:
        prior_slug = self.selected_slug()
        self._picker.blockSignals(True)
        self._picker.clear()
        self._picker.addItem(PORTFOLIO_LABEL, PORTFOLIO_SLUG)
        for profile in self._profiles:
            label = profile.trade_name or profile.legal_name or profile.slug
            self._picker.addItem(label, profile.slug)
        if prior_slug is not None:
            for index in range(self._picker.count()):
                if self._picker.itemData(index) == prior_slug:
                    self._picker.setCurrentIndex(index)
                    break
        self._picker.blockSignals(False)

    def _apply_view(self) -> None:
        slug = self.selected_slug() or PORTFOLIO_SLUG
        if slug == PORTFOLIO_SLUG:
            self._table.setModel(self._portfolio_model)
            self._table.horizontalHeader().setSectionResizeMode(
                PORTFOLIO_COLUMN_CUSTOMER, QHeaderView.ResizeMode.Stretch
            )
            self._rollup.setText(self._portfolio_rollup_text())
            return

        profile = next((p for p in self._profiles if p.slug == slug), None)
        if profile is None:
            self._customer_model.set_data([], "ad-hoc", self._today)
            self._table.setModel(self._customer_model)
            self._rollup.setText(f"No data for {slug}.")
            return

        cust_sites = [s for s in self._sites if s.customer_slug == profile.slug]
        self._customer_model.set_data(cust_sites, profile.cadence, self._today)
        self._table.setModel(self._customer_model)
        self._table.horizontalHeader().setSectionResizeMode(
            CUSTOMER_COLUMN_SITE, QHeaderView.ResizeMode.Stretch
        )
        self._rollup.setText(self._customer_rollup_text(profile, cust_sites))

    def _portfolio_rollup_text(self) -> str:
        delivered = [s for s in self._sites if s.pipeline_status == "delivered"]
        mw_inspected = sum(s.capacity_mw for s in delivered)
        mw_contracted = sum(p.portfolio_mw_contracted for p in self._profiles)
        coverage = (
            f"{100 * mw_inspected / mw_contracted:.0f}%"
            if mw_contracted > 0
            else "n/a"
        )
        return (
            f"{len(self._profiles)} customers, {len(self._sites)} sites "
            f"({len(delivered)} delivered) · coverage {coverage} of "
            f"{mw_contracted:.0f} MW"
        )

    def _customer_rollup_text(
        self, profile: CustomerProfile, sites: list[SiteRecord]
    ) -> str:
        delivered = [s for s in sites if s.pipeline_status == "delivered"]
        mw_inspected = sum(s.capacity_mw for s in delivered)
        anomalies = sum(s.anomaly_count or 0 for s in delivered)
        total_loss = sum(s.annual_loss_usd or 0 for s in delivered)
        return (
            f"{len(delivered)}/{len(sites)} delivered · "
            f"{mw_inspected:.0f} MW inspected · "
            f"{anomalies} anomalies · ${total_loss:,.0f}/yr loss surfaced"
        )

    def _on_view_changed(self, _index: int) -> None:
        self._apply_view()

    # Test affordances --------------------------------------------------

    def current_model(self):
        return self._table.model()

    def portfolio_model(self) -> PortfolioModel:
        return self._portfolio_model

    def customer_model(self) -> CustomerDashboardModel:
        return self._customer_model
