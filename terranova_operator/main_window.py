from __future__ import annotations

import logging

"""Main window: left-rail navigation + QStackedWidget of six screens.

Each screen owns its own data refresh. The window's role is to lay
them out and wire cross-screen interactions: activating a customer in
the Customers screen jumps to the Sites screen with that customer
pre-selected; clicking "New inspection" on the Sites screen jumps to
the Wizard screen (which lands real in PR #4).

Screen count grew from five to six 2026-06-27 when PR β of the G7
aircraft-calibration-profile arc added the Aircraft screen between
Customers and Sites && Inspections.
"""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from terranova_operator.__version__ import __version__

# Module-level, above every use. `import logging` was already here but no
# logger was ever bound, so a `logger.warning` inside an `except` would raise
# NameError and take down the path it was protecting — the #558 bug. Second
# time this file pattern has bitten in one session (see process.py).
logger = logging.getLogger(__name__)
from terranova_operator.navigation import NAV_ENTRIES
from terranova_operator.screens.aircraft import AircraftScreen
from terranova_operator.screens.basestations import BasestationsScreen
from terranova_operator.screens.audit import AuditScreen
from terranova_operator.screens.customers import CustomersScreen
from terranova_operator.screens.dashboard import DashboardScreen
from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.learn import LearnScreen
from terranova_operator.screens.sites import SitesScreen
from terranova_operator.services.assistant_context import ContextSnapshot
from terranova_operator.services.config import locate_assets_dir, locate_repo_root


_NAV_RAIL_WIDTH = 220
_NAV_LOGO_WIDTH = 180


# Module-level cache for the nav-rail logo pixmap.
#
# Loading the PNG + scaling to ~180 px is cheap by itself, but per-
# ``MainWindow`` allocation of QImage / QPixmap value-type Qt
# resources still added enough memory pressure across the operator
# test suite to crash CI at test 158 in an earlier draft of this
# code (the white-key variant; see the PR #50 cache fix). Caching
# at module scope means the file is read + scaled exactly once per
# process even when many tests build ``MainWindow``.
#
# Sentinel values:
#   None         — not yet built; first call builds it
#   QPixmap()    — build attempted but asset missing / failed
#   real pixmap  — cached result
_NAV_LOGO_PIXMAP_CACHE: QPixmap | None = None


def _load_nav_logo_pixmap() -> QPixmap:
    """Return the scaled Terranova logo pixmap for the nav rail.

    Loads the original ``assets/terranova_logo.png`` brand mark
    (navy text + drone silhouette on white). The accompanying QSS
    in :mod:`terranova_operator.theme` gives the surrounding label
    a white background so the navy-on-white logo reads cleanly as a
    branded plaque pinned to the foot of the navy nav rail. Caches
    at module scope; subsequent calls return the same pixmap.
    """
    global _NAV_LOGO_PIXMAP_CACHE
    if _NAV_LOGO_PIXMAP_CACHE is not None:
        return _NAV_LOGO_PIXMAP_CACHE
    logo_path = locate_assets_dir() / "terranova_logo.png"
    if not logo_path.is_file():
        _NAV_LOGO_PIXMAP_CACHE = QPixmap()
        return _NAV_LOGO_PIXMAP_CACHE
    pixmap = QPixmap(str(logo_path))
    if pixmap.isNull():
        _NAV_LOGO_PIXMAP_CACHE = QPixmap()
        return _NAV_LOGO_PIXMAP_CACHE
    _NAV_LOGO_PIXMAP_CACHE = pixmap.scaledToWidth(
        _NAV_LOGO_WIDTH, Qt.TransformationMode.SmoothTransformation
    )
    return _NAV_LOGO_PIXMAP_CACHE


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
        self.aircraft_screen = AircraftScreen()
        self.basestations_screen = BasestationsScreen()
        self.sites_screen = SitesScreen()
        self.wizard_screen = InspectionIntakeScreen()
        self.dashboard_screen = DashboardScreen()
        self.audit_screen = AuditScreen()
        self.learn_screen = LearnScreen()

        screens_by_id = {
            "customers": self.customers_screen,
            "aircraft": self.aircraft_screen,
            "basestations": self.basestations_screen,
            "sites": self.sites_screen,
            "wizard": self.wizard_screen,
            "dashboard": self.dashboard_screen,
            "audit": self.audit_screen,
            "learn": self.learn_screen,
        }

        self._stack_index_by_id: dict[str, int] = {}
        for entry in NAV_ENTRIES:
            QListWidgetItem(entry.label, self._nav)
            screen = screens_by_id[entry.screen_id]
            screen.setObjectName(f"screen-{entry.screen_id}")
            self._stack_index_by_id[entry.screen_id] = self._stack.addWidget(screen)

        self._nav.currentRowChanged.connect(self._on_nav_changed)
        self._nav.setCurrentRow(0)

        layout.addWidget(nav_container)
        layout.addWidget(self._stack, stretch=1)
        self.setCentralWidget(central)

        status = QStatusBar(self)
        status.addPermanentWidget(QLabel(f"v{__version__}"))
        self.setStatusBar(status)

        self._wire_cross_screen_signals()

    def _build_nav_logo(self, parent: QWidget) -> QLabel | None:
        """Return a `QLabel` displaying the cached white-text Terranova
        logo pinned to the foot of the navy nav rail. Returns ``None``
        if the logo asset is missing — boot keeps working without it.

        :func:`_load_nav_logo_pixmap` does the file read + scale once
        at module scope; this method just wraps the cached pixmap in
        a fresh ``QLabel`` per :class:`MainWindow`.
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

    def _on_nav_changed(self, index: int) -> None:
        """Switch screens, and let the incoming one re-read from disk.

        🔴 Every screen is constructed ONCE at startup and was never rebuilt, so
        anything reading a list at construction time showed a snapshot of the
        moment the app launched. Add a customer on the Customers screen, switch
        to intake, and it was not in the picker — with no indication why and no
        fix short of restarting.

        Best-effort per screen: one that cannot refresh must still be reachable,
        so a failure is logged and navigation proceeds. Under pythonw the log
        file is the only place that can go (#565).
        """
        self._stack.setCurrentIndex(index)
        screen = self._stack.widget(index)
        for name in ("reload_reference_data", "refresh"):
            fn = getattr(screen, name, None)
            if callable(fn):
                try:
                    fn()
                except Exception:  # noqa: BLE001 - navigation must not be blockable
                    logger.warning("%s failed on %s", name,
                                   type(screen).__name__, exc_info=True)
                return

    def _wire_cross_screen_signals(self) -> None:
        self.customers_screen.customerSelected.connect(self._goto_sites_for)
        self.sites_screen.newInspectionRequested.connect(self._goto_wizard)
        self.sites_screen.resumeDraftRequested.connect(self._resume_draft)
        self.sites_screen.openInspectionRequested.connect(self._open_inspection)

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

    def _resume_draft(self, short_id: str) -> None:
        # Reopen an unfinished draft: repopulate every intake panel from the saved
        # draft, then switch to the wizard. If the draft vanished (e.g. discarded in
        # another view), just refresh the sites list instead of showing a blank form.
        if self.wizard_screen.load_existing_draft(short_id):
            self._nav.setCurrentRow(self._stack_index_by_id["wizard"])
        else:
            self.sites_screen.refresh()

    def _open_inspection(self, short_id: str) -> None:
        """Open an already-SUBMITTED site's pipeline panels.

        The sibling of ``_resume_draft``, for the other half of the lifecycle:
        a draft is work not yet submitted, this is work already submitted. Only
        the first half had a route back in, which meant the panels an operator
        needs most — Punchlist, Review queue, Deliver — were unreachable in any
        sitting after the flight.
        """
        problem = self.wizard_screen.open_submitted_inspection(short_id)
        if problem:
            QMessageBox.warning(self, "Can't open inspection", problem)
            self.sites_screen.refresh()
            return
        self._nav.setCurrentRow(self._stack_index_by_id["wizard"])

    def nav_entry_count(self) -> int:
        return self._nav.count()

    def screen_id_at(self, index: int) -> str:
        return NAV_ENTRIES[index].screen_id

    # ------------------------------------------------------------------
    # PR δ''.3 — AssistantContext snapshot for the AI assistant panel
    # ------------------------------------------------------------------

    def current_context_snapshot(self) -> ContextSnapshot:
        """Snapshot the operator's current workflow state for the
        AI assistant.

        Reads the active screen ID + the SitesScreen's selected
        site directory (when any) and resolves the corresponding
        customer directory via :func:`locate_repo_root`. The
        :class:`AIAssistantPanel`'s ``ask_assistant`` consumes this
        snapshot so the model sees what site / customer / screen
        the operator is on without the panel having to read
        MainWindow state directly.

        Best-effort: every "selected X" lookup is wrapped so a
        future screen-state refactor never breaks the snapshot.
        """
        screen_id = self._current_screen_id()
        repo_root = locate_repo_root()
        site_dir = self._resolve_selected_site_dir(repo_root)
        customer_dir = self._resolve_selected_customer_dir(repo_root, site_dir)
        return ContextSnapshot(
            screen_id=screen_id,
            site_dir=site_dir,
            customer_dir=customer_dir,
            repo_root=repo_root,
        )

    def _current_screen_id(self) -> str:
        """Map the active QStackedWidget index back to a screen_id.

        Inverts the ``_stack_index_by_id`` dict. Returns ``""`` when
        no screen is active (shouldn't happen in practice but the
        snapshot helper stays defensive)."""
        active_index = self._stack.currentIndex()
        for screen_id, idx in self._stack_index_by_id.items():
            if idx == active_index:
                return screen_id
        return ""

    def _resolve_selected_site_dir(self, repo_root):
        """Best-effort selected-site lookup against the SitesScreen.

        The SitesScreen exposes the current short_id via its
        screen-specific API. When no site is selected (or the
        screen doesn't expose the helper for any reason), returns
        ``None``."""
        try:
            getter = getattr(self.sites_screen, "selected_short_id", None)
            if getter is None:
                return None
            short_id = getter() if callable(getter) else getter
        except Exception:  # pragma: no cover — defensive
            return None
        if not isinstance(short_id, str) or not short_id.strip():
            return None
        try:
            candidate = repo_root / "sites" / short_id.strip()
        except Exception:  # pragma: no cover — defensive
            return None
        return candidate if candidate.is_dir() else None

    def _resolve_selected_customer_dir(self, repo_root, site_dir):
        """Resolve the customer dir from the SitesScreen's selected
        customer (when filtering by customer) or from the selected
        site's `[customer].slug` field."""
        slug = ""
        try:
            getter = getattr(self.sites_screen, "selected_customer_slug", None)
            if getter is not None:
                slug = getter() if callable(getter) else getter
        except Exception:  # pragma: no cover — defensive
            slug = ""
        if not slug and site_dir is not None:
            slug = self._read_site_customer_slug(site_dir)
        if not isinstance(slug, str) or not slug.strip():
            return None
        candidate = repo_root / "customers" / slug.strip()
        return candidate if candidate.is_dir() else None

    @staticmethod
    def _read_site_customer_slug(site_dir) -> str:
        """Best-effort read of `[customer].slug` from site.toml.
        Returns ``""`` on any failure."""
        import tomllib
        path = site_dir / "site.toml"
        if not path.is_file():
            return ""
        try:
            with open(path, "rb") as f:
                cfg = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError):
            return ""
        customer = cfg.get("customer") if isinstance(cfg.get("customer"), dict) else {}
        slug = customer.get("slug", "")
        return slug.strip() if isinstance(slug, str) else ""

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Stop anything still running before the window goes away.

        🔴 THERE WAS NO closeEvent AT ALL. `FieldTabletPanel.shutdown()` had said
        "called by MainWindow on close" since the day it was written, and grep
        found zero callers. Closing the app with the field-tablet server running
        left a live uvicorn QThread bound to TCP 8765: Qt warned "QThread:
        Destroyed while thread is still running", the process could hang on exit,
        and the port stayed held — so the NEXT launch could not bind, which is
        exactly the failure the panel could not report.

        Also flushes the intake autosave, which otherwise loses the last edit made
        inside the 350 ms debounce window.

        Best-effort throughout: a teardown error must never stop the window from
        closing, or the operator cannot quit the app.
        """
        try:
            self.wizard_screen.shutdown_panels()
        except Exception:
            logging.getLogger(__name__).warning(
                "panel shutdown failed on close", exc_info=True)
        super().closeEvent(event)
