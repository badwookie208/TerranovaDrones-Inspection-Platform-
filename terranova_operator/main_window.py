from __future__ import annotations

"""Main window: left-rail navigation + QStackedWidget of five screens.

Each screen owns its own data refresh. The window's role is to lay
them out and wire cross-screen interactions: activating a customer in
the Customers screen jumps to the Sites screen with that customer
pre-selected; clicking "New inspection" on the Sites screen jumps to
the Wizard screen (which lands real in PR #4).
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QStatusBar,
    QWidget,
)

from terranova_operator.__version__ import __version__
from terranova_operator.navigation import NAV_ENTRIES
from terranova_operator.screens.audit import AuditScreen
from terranova_operator.screens.customers import CustomersScreen
from terranova_operator.screens.dashboard import DashboardScreen
from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.sites import SitesScreen
from terranova_operator.services.config import locate_repo_root


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.resize(QSize(1280, 800))

        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._nav = QListWidget(central)
        self._nav.setObjectName("navRail")
        self._nav.setFixedWidth(220)
        self._nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._stack = QStackedWidget(central)
        self._stack.setObjectName("screenStack")

        self.customers_screen = CustomersScreen()
        self.sites_screen = SitesScreen()
        self.wizard_screen = InspectionIntakeScreen()
        self.dashboard_screen = DashboardScreen()
        self.audit_screen = AuditScreen()

        screens_by_id = {
            "customers": self.customers_screen,
            "sites": self.sites_screen,
            "wizard": self.wizard_screen,
            "dashboard": self.dashboard_screen,
            "audit": self.audit_screen,
        }

        self._stack_index_by_id: dict[str, int] = {}
        for entry in NAV_ENTRIES:
            QListWidgetItem(entry.label, self._nav)
            screen = screens_by_id[entry.screen_id]
            screen.setObjectName(f"screen-{entry.screen_id}")
            self._stack_index_by_id[entry.screen_id] = self._stack.addWidget(screen)

        self._nav.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._nav.setCurrentRow(0)

        layout.addWidget(self._nav)
        layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        status = QStatusBar(self)
        status.addPermanentWidget(QLabel(f"v{__version__}"))
        status.addWidget(QLabel(f"repo: {locate_repo_root()}"))
        self.setStatusBar(status)

        self._wire_cross_screen_signals()

    def _wire_cross_screen_signals(self) -> None:
        self.customers_screen.customerSelected.connect(self._goto_sites_for)
        self.sites_screen.newInspectionRequested.connect(self._goto_wizard)

    def _goto_sites_for(self, slug: str) -> None:
        self.sites_screen.select_customer(slug)
        self._nav.setCurrentRow(self._stack_index_by_id["sites"])

    def _goto_wizard(self, customer_slug: str) -> None:
        # Pre-select the customer on the intake's Customer & Site panel
        # so the operator doesn't have to re-pick the customer they
        # just came from. set_initial_customer is a no-op on empty
        # slugs / unknown customers, so it's safe to call unconditionally.
        self.wizard_screen.set_initial_customer(customer_slug)
        self._nav.setCurrentRow(self._stack_index_by_id["wizard"])

    def nav_entry_count(self) -> int:
        return self._nav.count()

    def screen_id_at(self, index: int) -> str:
        return NAV_ENTRIES[index].screen_id
