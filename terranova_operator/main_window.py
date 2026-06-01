from __future__ import annotations

"""Main window: left-rail navigation + QStackedWidget of five screens.

Each screen owns its own data refresh. The window's role is to lay
them out and wire cross-screen interactions: activating a customer in
the Customers screen jumps to the Sites screen with that customer
pre-selected; clicking "New inspection" on the Sites screen jumps to
the Wizard screen (which lands real in PR #4).
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.__version__ import __version__
from terranova_operator.navigation import NAV_ENTRIES
from terranova_operator.screens.audit import AuditScreen
from terranova_operator.screens.customers import CustomersScreen
from terranova_operator.screens.dashboard import DashboardScreen
from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.sites import SitesScreen
from terranova_operator.services.config import locate_assets_dir, locate_repo_root


_NAV_RAIL_WIDTH = 220
_NAV_LOGO_WIDTH = 180


# Module-level cache for the keyed nav-rail logo pixmap.
#
# The keying pass is per-pixel Python in :func:`_key_out_white_background`
# and the source PNG goes through QImage -> scale -> key -> QPixmap.
# Done per ``MainWindow`` build, that's ~32K iterations + 4 QImage
# allocations every test that instantiates ``MainWindow``. PR #50's
# initial CI crashed deterministically around test 158 (end of
# test_pipeline_panels.py / start of test_process_worker.py) — the
# extra QImage pressure across 200+ operator tests pushed the runner
# over the resource ceiling that the autouse cleanup fixture catches.
# Caching the result once per process is the structural fix: every
# subsequent ``MainWindow`` reuses the cached pixmap.
#
# Sentinel values:
#   None         — not yet built; first call builds it
#   QPixmap()    — build attempted but asset missing / failed
#   real pixmap  — cached result
_NAV_LOGO_PIXMAP_CACHE: QPixmap | None = None


def _load_nav_logo_pixmap() -> QPixmap:
    """Return the scaled + white-keyed nav-rail logo pixmap.

    Builds it on first call and caches at module scope. The returned
    QPixmap is ``isNull()`` when the asset is missing / unreadable so
    callers can do a single ``isNull`` check instead of two-stage
    error handling.
    """
    global _NAV_LOGO_PIXMAP_CACHE
    if _NAV_LOGO_PIXMAP_CACHE is not None:
        return _NAV_LOGO_PIXMAP_CACHE
    logo_path = locate_assets_dir() / "terranova_logo.png"
    if not logo_path.is_file():
        _NAV_LOGO_PIXMAP_CACHE = QPixmap()
        return _NAV_LOGO_PIXMAP_CACHE
    image = QImage(str(logo_path))
    if image.isNull():
        _NAV_LOGO_PIXMAP_CACHE = QPixmap()
        return _NAV_LOGO_PIXMAP_CACHE
    scaled = image.scaledToWidth(
        _NAV_LOGO_WIDTH, Qt.TransformationMode.SmoothTransformation
    )
    keyed = _key_out_white_background(scaled)
    _NAV_LOGO_PIXMAP_CACHE = QPixmap.fromImage(keyed)
    return _NAV_LOGO_PIXMAP_CACHE


def _key_out_white_background(image: QImage) -> QImage:
    """Return a copy of *image* with white pixels keyed to transparent.

    Uses inverse white-distance as alpha so antialiased edges between
    the logo strokes and the white background fade smoothly into the
    rail's navy rather than leaving hard halos. A pixel at pure white
    (255, 255, 255) becomes fully transparent; navy stays fully
    opaque; the brighter-blue accent on the drone ends up ~80%
    opaque, which reads cleanly against navy.
    """
    image = image.convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            dr = 255 - color.red()
            dg = 255 - color.green()
            db = 255 - color.blue()
            # Max channel distance from white; scale to alpha.
            # A dr/dg/db of ~200 (deep navy) -> alpha 255.
            # A dr/dg/db of ~10 (near-white halo) -> alpha ~13.
            distance = max(dr, dg, db)
            alpha = min(255, distance + distance // 4)
            color.setAlpha(alpha)
            image.setPixelColor(x, y, color)
    return image


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.resize(QSize(1280, 800))

        central = QWidget(self)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Left-rail container holds the nav list at the top and the
        # branded logo plaque at the bottom. The container itself
        # inherits the navy `navRailContainer` style so the area
        # between the last nav entry and the logo plaque keeps the
        # rail's colour rather than falling back to the page background.
        nav_container = QWidget(central)
        nav_container.setObjectName("navRailContainer")
        nav_container.setFixedWidth(_NAV_RAIL_WIDTH)
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(0)

        self._nav = QListWidget(nav_container)
        self._nav.setObjectName("navRail")
        self._nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        nav_layout.addWidget(self._nav, stretch=1)

        self._nav_logo = self._build_nav_logo(nav_container)
        if self._nav_logo is not None:
            nav_layout.addWidget(self._nav_logo)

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

        layout.addWidget(nav_container)
        layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        status = QStatusBar(self)
        status.addPermanentWidget(QLabel(f"v{__version__}"))
        status.addWidget(QLabel(f"repo: {locate_repo_root()}"))
        self.setStatusBar(status)

        self._wire_cross_screen_signals()

    def _build_nav_logo(self, parent: QWidget) -> QLabel | None:
        """Return a `QLabel` displaying the cached, white-keyed Terranova
        logo pinned to the foot of the navy nav rail. Returns ``None``
        if the logo asset is missing — boot keeps working without it.

        The expensive part (load + scale + white-keying) lives in
        :func:`_load_nav_logo_pixmap` and is cached at module scope;
        this method just wraps the cached pixmap in a fresh ``QLabel``
        per :class:`MainWindow`.
        """
        pixmap = _load_nav_logo_pixmap()
        if pixmap.isNull():
            return None
        label = QLabel(parent)
        label.setObjectName("navRailLogo")
        label.setPixmap(pixmap)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFixedWidth(_NAV_RAIL_WIDTH)
        label.setContentsMargins(12, 16, 12, 16)
        return label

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
