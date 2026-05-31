from __future__ import annotations

"""Main window: left-rail navigation + QStackedWidget of five screens.

The screen modules under :mod:`terranova_operator.screens` ship as
placeholder widgets in PR #1; PRs #2-#4 fill in the real implementations
behind the same screen ids declared in :mod:`terranova_operator.navigation`.
Adding or reordering screens means editing ``NAV_ENTRIES`` and the
``_SCREEN_FACTORIES`` table here — the rail and the stack pick up the
change uniformly.
"""

from typing import Callable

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
from terranova_operator.screens.sites import SitesScreen
from terranova_operator.screens.wizard import WizardScreen
from terranova_operator.services.config import locate_repo_root

_SCREEN_FACTORIES: dict[str, Callable[[], QWidget]] = {
    "customers": CustomersScreen,
    "sites": SitesScreen,
    "wizard": WizardScreen,
    "dashboard": DashboardScreen,
    "audit": AuditScreen,
}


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

        for entry in NAV_ENTRIES:
            QListWidgetItem(entry.label, self._nav)
            screen = _SCREEN_FACTORIES[entry.screen_id]()
            screen.setObjectName(f"screen-{entry.screen_id}")
            self._stack.addWidget(screen)

        self._nav.currentRowChanged.connect(self._stack.setCurrentIndex)
        self._nav.setCurrentRow(0)

        layout.addWidget(self._nav)
        layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        status = QStatusBar(self)
        status.addPermanentWidget(QLabel(f"v{__version__}"))
        status.addWidget(QLabel(f"repo: {locate_repo_root()}"))
        self.setStatusBar(status)

    def nav_entry_count(self) -> int:
        return self._nav.count()

    def screen_id_at(self, index: int) -> str:
        return NAV_ENTRIES[index].screen_id
