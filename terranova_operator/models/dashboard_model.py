from __future__ import annotations

"""Qt models for the Dashboard screen.

Two models, both backed verbatim by :mod:`tnv.dashboard`. The HMI is a
renderer over the same data the text dashboard uses; cadence math,
pipeline_status property, and the rollup aggregates all flow through
unchanged from ``tnv.dashboard.SiteRecord`` and
``tnv.dashboard.CustomerProfile``. PR #29 already covers the data
layer's correctness — these models only add presentation, no logic.

* :class:`PortfolioModel` — one row per customer with delivered /
  overdue / due-30d counts (the all-customers landing view).
* :class:`CustomerDashboardModel` — one row per site for a single
  customer (the drill-down view).

Both models expose ``BackgroundRole`` colors on the schedule-status
column so OVERDUE rows show red and DUE-30 rows show amber without
the screen layer having to second-guess the status string.
"""

from datetime import date

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor

from tnv.dashboard import CustomerProfile, SiteRecord


_OVERDUE_COLOR = QColor(255, 200, 200)
_DUE_COLOR = QColor(255, 230, 180)
_UPCOMING_COLOR = QColor(220, 240, 220)
_OK_COLOR = QColor(220, 250, 220)
_INCOMPLETE_COLOR = QColor(230, 230, 230)


def _status_color(status: str) -> QColor | None:
    if status.startswith("OVERDUE"):
        return _OVERDUE_COLOR
    if status.startswith("DUE"):
        return _DUE_COLOR
    if status.startswith("upcoming"):
        return _UPCOMING_COLOR
    if status.startswith("OK"):
        return _OK_COLOR
    if status in ("INCOMPLETE", "AD-HOC"):
        return _INCOMPLETE_COLOR
    return None


def _pipeline_color(pipeline_status: str) -> QColor | None:
    if pipeline_status == "delivered":
        return _OK_COLOR
    if pipeline_status in ("post-analysis", "post-Terra"):
        return _DUE_COLOR
    if pipeline_status == "pre-processing":
        return _INCOMPLETE_COLOR
    return None


PORTFOLIO_COLUMN_CUSTOMER = 0
PORTFOLIO_COLUMN_SITES = 1
PORTFOLIO_COLUMN_MW = 2
PORTFOLIO_COLUMN_CADENCE = 3
PORTFOLIO_COLUMN_DELIVERED = 4
PORTFOLIO_COLUMN_OVERDUE = 5
PORTFOLIO_COLUMN_DUE_30 = 6

_PORTFOLIO_HEADERS: tuple[str, ...] = (
    "Customer",
    "Sites",
    "MW",
    "Cadence",
    "Delivered",
    "Overdue",
    "Due 30d",
)


class PortfolioModel(QAbstractTableModel):
    def __init__(
        self,
        profiles: list[CustomerProfile] | None = None,
        sites: list[SiteRecord] | None = None,
        today: date | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._profiles: list[CustomerProfile] = list(profiles or [])
        self._sites: list[SiteRecord] = list(sites or [])
        self._today: date = today or date.today()

    def set_data(
        self,
        profiles: list[CustomerProfile],
        sites: list[SiteRecord],
        today: date,
    ) -> None:
        self.beginResetModel()
        self._profiles = list(profiles)
        self._sites = list(sites)
        self._today = today
        self.endResetModel()

    def profile_at(self, row: int) -> CustomerProfile | None:
        if 0 <= row < len(self._profiles):
            return self._profiles[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._profiles)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(_PORTFOLIO_HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return _PORTFOLIO_HEADERS[section]
        return section + 1

    def _customer_aggregate(self, profile: CustomerProfile) -> tuple[int, int, int]:
        cust_sites = [s for s in self._sites if s.customer_slug == profile.slug]
        delivered = [s for s in cust_sites if s.pipeline_status == "delivered"]
        overdue = sum(
            1
            for s in delivered
            if s.status_for(profile.cadence, self._today).startswith("OVERDUE")
        )
        due_30 = sum(
            1
            for s in delivered
            if s.status_for(profile.cadence, self._today).startswith("DUE")
        )
        return len(delivered), overdue, due_30

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None

        profile = self._profiles[index.row()]
        column = index.column()
        delivered, overdue, due_30 = self._customer_aggregate(profile)

        if role == Qt.ItemDataRole.DisplayRole:
            if column == PORTFOLIO_COLUMN_CUSTOMER:
                return profile.trade_name or profile.legal_name
            if column == PORTFOLIO_COLUMN_SITES:
                return profile.portfolio_sites_contracted
            if column == PORTFOLIO_COLUMN_MW:
                return f"{profile.portfolio_mw_contracted:.0f}"
            if column == PORTFOLIO_COLUMN_CADENCE:
                return profile.cadence
            if column == PORTFOLIO_COLUMN_DELIVERED:
                return delivered
            if column == PORTFOLIO_COLUMN_OVERDUE:
                return overdue
            if column == PORTFOLIO_COLUMN_DUE_30:
                return due_30
            return None

        if role == Qt.ItemDataRole.BackgroundRole:
            if column == PORTFOLIO_COLUMN_OVERDUE and overdue > 0:
                return QBrush(_OVERDUE_COLOR)
            if column == PORTFOLIO_COLUMN_DUE_30 and due_30 > 0:
                return QBrush(_DUE_COLOR)
            return None

        return None


CUSTOMER_COLUMN_SITE = 0
CUSTOMER_COLUMN_MW = 1
CUSTOMER_COLUMN_LAST_FLIGHT = 2
CUSTOMER_COLUMN_NEXT_DUE = 3
CUSTOMER_COLUMN_STATUS = 4
CUSTOMER_COLUMN_ANOMALIES = 5
CUSTOMER_COLUMN_HIGH = 6
CUSTOMER_COLUMN_LOSS = 7
CUSTOMER_COLUMN_PIPELINE = 8

_CUSTOMER_HEADERS: tuple[str, ...] = (
    "Site",
    "MW",
    "Last flight",
    "Next due",
    "Status",
    "Anomalies",
    "High",
    "Annual $ loss",
    "Pipeline",
)


class CustomerDashboardModel(QAbstractTableModel):
    def __init__(
        self,
        sites: list[SiteRecord] | None = None,
        cadence: str = "ad-hoc",
        today: date | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._sites: list[SiteRecord] = list(sites or [])
        self._cadence: str = cadence
        self._today: date = today or date.today()

    def set_data(
        self, sites: list[SiteRecord], cadence: str, today: date
    ) -> None:
        self.beginResetModel()
        self._sites = list(sites)
        self._cadence = cadence
        self._today = today
        self.endResetModel()

    def site_at(self, row: int) -> SiteRecord | None:
        if 0 <= row < len(self._sites):
            return self._sites[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._sites)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(_CUSTOMER_HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return _CUSTOMER_HEADERS[section]
        return section + 1

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None

        site = self._sites[index.row()]
        column = index.column()
        status = site.status_for(self._cadence, self._today)

        if role == Qt.ItemDataRole.DisplayRole:
            if column == CUSTOMER_COLUMN_SITE:
                return site.site_name
            if column == CUSTOMER_COLUMN_MW:
                return f"{site.capacity_mw:.1f}"
            if column == CUSTOMER_COLUMN_LAST_FLIGHT:
                return site.flight_date or "-"
            if column == CUSTOMER_COLUMN_NEXT_DUE:
                nd = site.next_due(self._cadence)
                return nd.isoformat() if nd else "-"
            if column == CUSTOMER_COLUMN_STATUS:
                return status
            if column == CUSTOMER_COLUMN_ANOMALIES:
                return site.anomaly_count if site.anomaly_count is not None else "-"
            if column == CUSTOMER_COLUMN_HIGH:
                return (
                    site.high_severity_count
                    if site.high_severity_count is not None
                    else "-"
                )
            if column == CUSTOMER_COLUMN_LOSS:
                return (
                    f"${site.annual_loss_usd:,.0f}"
                    if site.annual_loss_usd is not None
                    else "-"
                )
            if column == CUSTOMER_COLUMN_PIPELINE:
                return site.pipeline_status
            return None

        if role == Qt.ItemDataRole.BackgroundRole:
            if column == CUSTOMER_COLUMN_STATUS:
                color = _status_color(status)
                return QBrush(color) if color else None
            if column == CUSTOMER_COLUMN_PIPELINE:
                color = _pipeline_color(site.pipeline_status)
                return QBrush(color) if color else None
            return None

        return None
