from __future__ import annotations

"""QApplication bootstrap for the Terranova Operator HMI.

Public surface
--------------

- :func:`build_app` constructs (or reuses) a QApplication and returns it.
  Separated from :func:`run` so tests can drive the same construction path
  under ``pytest-qt`` without spinning the event loop.
- :func:`build_main_window` constructs the main window against a given
  QApplication. Returns the window without showing it; the caller decides
  whether to call ``show()``. Tests use this to assert the window's
  structure without going visible.
- :func:`run` is the production entry point: build app, build window,
  show window, ``exec()`` the event loop, return the exit code.

Why split this way
------------------

The .pyw launcher and ``python -m terranova_operator`` both call
:func:`run`. The pytest-qt test suite imports :func:`build_main_window`
directly and asserts against the returned QMainWindow without entering
the event loop. This keeps the smoke test fast (~50ms) and deterministic
under ``QT_QPA_PLATFORM=offscreen``.
"""

import logging
from typing import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from terranova_operator.main_window import MainWindow
from terranova_operator.services.config import locate_assets_dir
from terranova_operator.theme import apply_palette

APPLICATION_NAME = "Terranova Operator"
ORGANIZATION_NAME = "Terranova Drones"


def build_app(argv: Sequence[str] | None = None) -> QApplication:
    """Construct or reuse a QApplication. Idempotent under pytest-qt."""
    existing = QApplication.instance()
    if existing is not None:
        return existing  # type: ignore[return-value]

    app = QApplication(list(argv) if argv is not None else [])
    app.setApplicationName(APPLICATION_NAME)
    app.setOrganizationName(ORGANIZATION_NAME)
    app.setApplicationDisplayName(APPLICATION_NAME)

    icon_path = locate_assets_dir() / "terranova.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    # High-DPI is enabled by default on Qt 6; we set the rounding policy so
    # the navigation rail aligns to whole pixels on fractional-scale displays.
    app.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    apply_palette(app)
    return app


def build_main_window(app: QApplication) -> MainWindow:
    """Construct the main window without showing it."""
    window = MainWindow()
    window.setWindowTitle(APPLICATION_NAME)
    return window


def run(argv: Sequence[str] | None = None) -> int:
    """Production entry point. Returns the Qt event-loop exit code."""
    # FIRST, before anything that might need to report a problem: give the app
    # somewhere to log. Until 2026-08-07 there was NO handler anywhere, and the
    # shipped launcher is a .pyw under pythonw where stderr is None — so every
    # "best-effort, but we log it" handler in this app was `except: pass` in
    # production. See terranova_operator/logging_setup.py.
    from terranova_operator.logging_setup import (
        configure_logging,
        install_qt_exception_logging,
    )

    _log_path = configure_logging()
    install_qt_exception_logging()
    logging.getLogger(__name__).info(
        "operator app starting (log: %s)", _log_path or "unavailable")

    # Verify TLS against the OS trust store before any panel can reach the
    # network. TLS-inspecting antivirus re-signs HTTPS with a locally-trusted
    # root Python doesn't know, which silently breaks delivery + cloud-publish
    # while every browser on the machine works fine. Never raises; see tnv._tls.
    from tnv._tls import enable_os_trust_store
    enable_os_trust_store()

    app = build_app(argv)
    window = build_main_window(app)
    window.show()
    return app.exec()
