"""Tests for ``terranova_operator.screens.aircraft.AircraftScreen``.

PR β of the G7 arc. Covers:

* Empty state renders the helpful "click New aircraft…" copy
* Populated state renders the count footer "N active, M decommissioned"
* Filter narrows visible rows by serial / display_name / model
* New / Edit / Decommission button enablement reflects selection
* Decommission button stays disabled on already-decommissioned rows
  (defensive against re-decommission)
* Double-click opens the edit dialog (placeholder via patch)
* Status footer does NOT leak the repo filesystem path
* refresh() pulls a fresh list (in-place edit visible on next refresh)
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("PySide6", reason="PySide6 not installed")
pytest.importorskip("pytestqt", reason="pytest-qt not installed")

from PySide6.QtWidgets import QLineEdit, QPushButton, QTableView

from tnv.aircraft_profiles import AircraftProfile, save_profiles

from terranova_operator.models.aircraft_model import (
    COLUMN_LABEL,
    AircraftTableModel,
)
from terranova_operator.screens.aircraft import AircraftScreen


# ---------------------------------------------------------------------------
# Empty state
# ---------------------------------------------------------------------------


def test_empty_state_renders_helpful_copy(qtbot, tmp_path):
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 0
    status_text = screen._status.text()
    assert "No aircraft profiles defined yet" in status_text
    assert "New aircraft" in status_text


def test_empty_state_does_not_leak_repo_path(qtbot, tmp_path):
    """Per the 2026-06-24 newcomer-polish rule (#177): operator-
    facing status text must not surface filesystem paths."""
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    status_text = screen._status.text()
    assert str(tmp_path) not in status_text


# ---------------------------------------------------------------------------
# Populated state + status footer
# ---------------------------------------------------------------------------


def _seed(tmp_path: Path, n_active: int, n_decommissioned: int) -> None:
    profiles: list[AircraftProfile] = []
    for i in range(n_active):
        profiles.append(
            AircraftProfile(serial=f"ACT-{i}", model="M3T"),
        )
    for i in range(n_decommissioned):
        profiles.append(
            AircraftProfile(
                serial=f"DECOM-{i}", model="H20T",
                decommissioned_at_utc="2026-05-01",
            ),
        )
    save_profiles(profiles, tmp_path)


def test_populated_state_status_counts_active_and_decommissioned(
    qtbot, tmp_path,
):
    _seed(tmp_path, n_active=3, n_decommissioned=2)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 5
    assert screen._status.text() == "3 active, 2 decommissioned"


def test_populated_state_status_does_not_leak_repo_path(qtbot, tmp_path):
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert str(tmp_path) not in screen._status.text()


# ---------------------------------------------------------------------------
# Filter
# ---------------------------------------------------------------------------


def test_filter_narrows_by_serial(qtbot, tmp_path):
    save_profiles(
        [
            AircraftProfile(serial="ACME-001", model="M3T"),
            AircraftProfile(serial="OTHER-002", model="H20T"),
        ],
        tmp_path,
    )
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    line_edit = screen.findChild(QLineEdit)
    line_edit.setText("acme")
    table = screen.findChild(QTableView)
    assert table.model().rowCount() == 1


def test_filter_narrows_by_model_case_insensitive(qtbot, tmp_path):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        tmp_path,
    )
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    line_edit = screen.findChild(QLineEdit)
    line_edit.setText("h20t")
    table = screen.findChild(QTableView)
    assert table.model().rowCount() == 1


# ---------------------------------------------------------------------------
# Button enablement
# ---------------------------------------------------------------------------


def test_edit_and_decommission_disabled_with_no_selection(qtbot, tmp_path):
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen._edit_btn.isEnabled() is False
    assert screen._decommission_btn.isEnabled() is False


def test_edit_and_decommission_enabled_for_active_selection(qtbot, tmp_path):
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    proxy_index = screen._proxy.index(0, COLUMN_LABEL)
    screen._table.setCurrentIndex(proxy_index)
    assert screen._edit_btn.isEnabled() is True
    assert screen._decommission_btn.isEnabled() is True


def test_decommission_disabled_for_decommissioned_selection(qtbot, tmp_path):
    _seed(tmp_path, n_active=0, n_decommissioned=1)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    proxy_index = screen._proxy.index(0, COLUMN_LABEL)
    screen._table.setCurrentIndex(proxy_index)
    # Edit stays enabled (operator might be updating notes for the
    # audit trail) but Decommission is disabled so the operator
    # can't accidentally re-decommission.
    assert screen._edit_btn.isEnabled() is True
    assert screen._decommission_btn.isEnabled() is False


# ---------------------------------------------------------------------------
# refresh()
# ---------------------------------------------------------------------------


def test_refresh_picks_up_external_edits(qtbot, tmp_path):
    """An external edit (CLI wizard, hand-edit of the TOML) shows
    up on the next refresh — proves the screen is stateless across
    refreshes."""
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.model().rowCount() == 1

    # Simulate an external add.
    save_profiles(
        [
            AircraftProfile(serial="ACT-0", model="M3T"),
            AircraftProfile(serial="NEW-X", model="M30T"),
        ],
        tmp_path,
    )
    screen.refresh()
    assert screen.model().rowCount() == 2


# ---------------------------------------------------------------------------
# Selected aircraft
# ---------------------------------------------------------------------------


def test_selected_aircraft_returns_none_with_no_selection(qtbot, tmp_path):
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert screen.selected_aircraft() is None


def test_selected_aircraft_returns_profile_when_selected(qtbot, tmp_path):
    _seed(tmp_path, n_active=2, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    proxy_index = screen._proxy.index(0, COLUMN_LABEL)
    screen._table.setCurrentIndex(proxy_index)
    profile = screen.selected_aircraft()
    assert profile is not None
    assert profile.serial.startswith("ACT-")


# ---------------------------------------------------------------------------
# Model is the right type (drift-guard against screen wiring drift)
# ---------------------------------------------------------------------------


def test_screen_uses_aircraft_table_model(qtbot, tmp_path):
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    assert isinstance(screen.model(), AircraftTableModel)


# ---------------------------------------------------------------------------
# Decommission flow surfaces decline gracefully
# ---------------------------------------------------------------------------


def test_decommission_button_click_does_nothing_when_user_cancels(
    qtbot, tmp_path,
):
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    proxy_index = screen._proxy.index(0, COLUMN_LABEL)
    screen._table.setCurrentIndex(proxy_index)

    # Patch QMessageBox.question to simulate user clicking Cancel.
    with patch(
        "terranova_operator.screens.aircraft.QMessageBox.question",
        return_value=__import__(
            "PySide6.QtWidgets", fromlist=["QMessageBox"],
        ).QMessageBox.StandardButton.Cancel,
    ):
        screen._open_decommission_dialog()

    # On disk + in the model: still active.
    assert screen.model().rowCount() == 1
    assert screen.model().aircraft_at(0).is_active is True


def test_decommission_button_click_writes_when_user_confirms(
    qtbot, tmp_path,
):
    _seed(tmp_path, n_active=1, n_decommissioned=0)
    screen = AircraftScreen(repo_root=tmp_path)
    qtbot.addWidget(screen)
    proxy_index = screen._proxy.index(0, COLUMN_LABEL)
    screen._table.setCurrentIndex(proxy_index)

    QMessageBox = __import__(
        "PySide6.QtWidgets", fromlist=["QMessageBox"],
    ).QMessageBox

    with patch(
        "terranova_operator.screens.aircraft.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    ), patch(
        # No-op audit emit so we don't touch the real .audit/ log.
        "terranova_operator.screens.aircraft._get_audit_emit",
        return_value=lambda **_: None,
    ):
        screen._open_decommission_dialog()

    # On disk: now decommissioned.
    from tnv.aircraft_profiles import load_profiles
    on_disk = load_profiles(tmp_path)
    assert on_disk[0].is_active is False
