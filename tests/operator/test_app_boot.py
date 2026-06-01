from __future__ import annotations

"""Smoke test: the operator shell builds and exposes the five nav entries.

This is the only Qt-driven test in PR #1. It confirms the QApplication
boots, the main window builds, the navigation rail and the screen stack
agree on order, and the placeholder widgets are addressable by their
stable screen ids. Later PRs add per-screen tests under tests/operator/
for the customers model, the dashboard, the wizard flow, and the audit
tail.
"""

import pytest

pytest.importorskip("PySide6", reason="PySide6 not installed (operator HMI dependency)")
pytest.importorskip("pytestqt", reason="pytest-qt not installed (operator HMI dev dependency)")

from terranova_operator.app import APPLICATION_NAME, build_app, build_main_window
from terranova_operator.navigation import NAV_ENTRIES


EXPECTED_SCREEN_IDS = ("customers", "sites", "wizard", "dashboard", "audit")


def test_nav_entries_are_the_five_expected_screens():
    assert tuple(e.screen_id for e in NAV_ENTRIES) == EXPECTED_SCREEN_IDS


def test_main_window_builds_with_five_screens(qtbot):
    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)

    assert window.windowTitle() == APPLICATION_NAME
    assert window.nav_entry_count() == len(EXPECTED_SCREEN_IDS)

    for index, expected_id in enumerate(EXPECTED_SCREEN_IDS):
        assert window.screen_id_at(index) == expected_id


def test_nav_logo_loaded_from_assets(qtbot):
    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)
    logo = window._nav_logo
    assert logo is not None, "expected the nav-rail logo to be built"
    pixmap = logo.pixmap()
    assert not pixmap.isNull(), "logo pixmap should load from assets/terranova_logo.png"
    # The logo is scaled to ~180 px wide, less than the nav-rail width.
    assert 0 < pixmap.width() <= 200
    assert pixmap.hasAlphaChannel(), "white background must be keyed out — pixmap should carry an alpha channel"


def test_nav_logo_corner_pixel_is_transparent(qtbot):
    """Spot-check the keying: a corner pixel (originally white) should
    be transparent after the runtime mask is applied."""
    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)
    logo = window._nav_logo
    assert logo is not None
    image = logo.pixmap().toImage()
    corner = image.pixelColor(0, 0)
    assert corner.alpha() < 30, (
        f"corner pixel was {corner.red(),corner.green(),corner.blue(),corner.alpha()!r}; "
        "expected fully or near-fully transparent after white-key"
    )


def test_status_bar_shows_version(qtbot):
    from PySide6.QtWidgets import QLabel

    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)

    labels = window.statusBar().findChildren(QLabel)
    label_texts = [lbl.text() for lbl in labels]
    assert any(text.startswith("v") for text in label_texts), label_texts
