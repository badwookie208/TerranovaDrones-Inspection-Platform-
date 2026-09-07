from __future__ import annotations

"""Smoke test: the operator shell builds and exposes the six nav entries.

This is the only Qt-driven test in PR #1. It confirms the QApplication
boots, the main window builds, the navigation rail and the screen stack
agree on order, and the placeholder widgets are addressable by their
stable screen ids. Later PRs add per-screen tests under tests/operator/
for the customers model, the dashboard, the wizard flow, and the audit
tail.

Grew from five to six entries 2026-06-27 when PR β of the G7 arc
added the **Aircraft** screen between Customers and Sites &&
Inspections (operator-org-owned setup resources group at top of
nav above inspection-flow entries).
"""

import pytest

pytest.importorskip("PySide6", reason="PySide6 not installed (operator HMI dependency)")
pytest.importorskip("pytestqt", reason="pytest-qt not installed (operator HMI dev dependency)")

from terranova_operator.app import APPLICATION_NAME, build_app, build_main_window
from terranova_operator.navigation import NAV_ENTRIES


# The nav rail's exact contents and ORDER. This tuple is a guard, not a
# restatement: G8 β2b added "basestations" and this test failed until the
# addition was made deliberately here — which is the point. Order matters
# because operators navigate by position.
EXPECTED_SCREEN_IDS = (
    "customers", "aircraft", "basestations", "sites", "wizard",
    "dashboard", "audit", "learn",
)


def test_nav_entries_are_the_expected_screens_in_order():
    assert tuple(e.screen_id for e in NAV_ENTRIES) == EXPECTED_SCREEN_IDS


def test_main_window_builds_with_every_screen(qtbot):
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


def test_nav_logo_corner_pixel_is_white(qtbot):
    """The original asset has a white background; the QSS-styled
    plaque rests on that, so the corner pixel of the pixmap should
    still be (near-)white."""
    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)
    logo = window._nav_logo
    assert logo is not None
    image = logo.pixmap().toImage()
    corner = image.pixelColor(0, 0)
    assert corner.red() > 240 and corner.green() > 240 and corner.blue() > 240, (
        f"corner pixel was {corner.red(),corner.green(),corner.blue(),corner.alpha()!r}; "
        "expected near-white (original asset, no runtime keying)"
    )


def test_status_bar_shows_version(qtbot):
    from PySide6.QtWidgets import QLabel

    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)

    labels = window.statusBar().findChildren(QLabel)
    label_texts = [lbl.text() for lbl in labels]
    assert any(text.startswith("v") for text in label_texts), label_texts


def test_status_bar_does_not_leak_repo_path(qtbot):
    """Drift-guard: the MainWindow status bar no longer surfaces the
    repo filesystem path. Per the 2026-06-24 newcomer assessment —
    'repo: <path>' is debugging info that a no-code hire reads as
    noise.
    """
    from PySide6.QtWidgets import QLabel

    from terranova_operator.services.config import locate_repo_root

    app = build_app([])
    window = build_main_window(app)
    qtbot.addWidget(window)

    labels = window.statusBar().findChildren(QLabel)
    label_texts = " | ".join(lbl.text() for lbl in labels)
    assert "repo:" not in label_texts, label_texts
    assert str(locate_repo_root()) not in label_texts, label_texts


def test_audit_nav_entry_reads_audit_log():
    """Drift-guard: nav-rail label matches the customer SaaS frontend's
    sidebar entry ('Audit log'). Per the 2026-06-24 newcomer assessment
    — drone tech moving between products sees the same name for the
    same concept.
    """
    audit_entries = [e for e in NAV_ENTRIES if e.screen_id == "audit"]
    assert len(audit_entries) == 1
    assert audit_entries[0].label == "Audit log", audit_entries[0].label
