from __future__ import annotations

"""Tests for the office-side FieldTabletPanel.

The panel owns the start/stop UI and reacts to the FieldTabletServer's
signals; we mock the server class out so no port is bound during the
test suite.
"""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QObject, Signal

from terranova_operator.screens.inspection_intake import InspectionIntakeScreen
from terranova_operator.screens.intake_panels.field_tablet import FieldTabletPanel
from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    load_draft,
    save_draft,
)


class _FakeServer(QObject):
    started_listening = Signal(str)
    stopped_listening = Signal()
    failed = Signal(str)
    submission_received = Signal(str)

    def __init__(
        self,
        url: str = "http://192.168.1.20:8765/",
        auth_code: str | None = "654321",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._url = url
        self._auth_code = auth_code
        self.start_called = 0
        self.stop_called = 0

    def url(self) -> str:
        return self._url

    def auth_code(self) -> str | None:
        return self._auth_code

    def start(self) -> None:
        self.start_called += 1
        self.started_listening.emit(self._url)

    def request_stop(self) -> None:
        self.stop_called += 1
        self.stopped_listening.emit()

    def wait(self, _ms: int) -> bool:
        return True


def test_panel_disabled_until_short_id_set(qtbot, tmp_path: Path):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    assert not panel._start_btn.isEnabled()
    assert "site short id" in panel._gate_label.text().lower()

    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-04"))
    assert panel._start_btn.isEnabled()
    assert panel._gate_label.text() == ""


def test_starting_server_updates_url_label(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-05"))

    fake = _FakeServer(url="http://10.0.0.5:8765/")
    monkeypatch.setattr(panel, "_build_server", lambda: fake)

    panel._on_start_clicked()

    assert fake.start_called == 1
    assert "10.0.0.5" in panel._url_label.text()
    assert panel._stop_btn.isEnabled()
    assert not panel._start_btn.isEnabled()


def test_starting_server_shows_qr_code(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-05-qr"))

    fake = _FakeServer(url="http://10.0.0.5:8765/")
    monkeypatch.setattr(panel, "_build_server", lambda: fake)

    assert not panel._qr_label.isVisible()
    panel._on_start_clicked()

    assert panel._qr_label.isVisible() or not panel._qr_label.pixmap().isNull()
    assert not panel._qr_label.pixmap().isNull()


def test_stopping_server_hides_qr_code(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-05-qr2"))

    fake = _FakeServer(url="http://10.0.0.5:8765/")
    monkeypatch.setattr(panel, "_build_server", lambda: fake)

    panel._on_start_clicked()
    assert not panel._qr_label.pixmap().isNull()

    panel._on_stop_clicked()
    assert panel._qr_label.pixmap().isNull()
    assert not panel._qr_label.isVisible()


def test_auth_code_displayed_when_server_starts(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-04-auth"))

    fake = _FakeServer(auth_code="246810")
    monkeypatch.setattr(panel, "_build_server", lambda: fake)
    assert not panel._auth_code_label.isVisible()
    panel._on_start_clicked()
    assert panel._auth_code_label.isVisibleTo(panel)
    assert "246810" in panel._auth_code_label.text()
    assert "tablet" in panel._auth_code_label.text().lower()


def test_auth_code_hidden_when_server_stops(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-04-auth-stop"))

    fake = _FakeServer(auth_code="135790")
    monkeypatch.setattr(panel, "_build_server", lambda: fake)
    panel._on_start_clicked()
    assert "135790" in panel._auth_code_label.text()

    panel._on_stop_clicked()
    assert panel._auth_code_label.text() == ""
    assert not panel._auth_code_label.isVisible()


def test_real_build_server_generates_a_six_digit_code(qtbot, tmp_path: Path):
    """The production ``_build_server`` should produce a server with
    a fresh 6-digit auth code on every call. Validates that the panel
    is wired to ``generate_auth_code`` end-to-end."""
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    a = panel._build_server()
    b = panel._build_server()
    try:
        code_a = a.auth_code()
        code_b = b.auth_code()
        assert code_a is not None and len(code_a) == 6 and code_a.isdigit()
        assert code_b is not None and len(code_b) == 6 and code_b.isdigit()
        # Two consecutive calls → ~always different. 1-in-1M collision OK.
    finally:
        a.deleteLater()
        b.deleteLater()


def test_lan_hint_visible_only_while_running(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-05-hint"))

    fake = _FakeServer(url="http://10.0.0.5:8765/")
    monkeypatch.setattr(panel, "_build_server", lambda: fake)

    # Idle (server not running) → no hint.
    assert not panel._lan_hint_label.isVisibleTo(panel)
    # Hint text covers the four blockers that appeared on the first
    # smoke (firewall, Wi-Fi profile, antivirus, phone-side relay).
    hint_text = panel._lan_hint_label.text().lower()
    for needle in ("firewall", "private", "antivirus", "vpn"):
        assert needle in hint_text, f"hint missing keyword: {needle}"

    panel._on_start_clicked()
    assert panel._lan_hint_label.isVisibleTo(panel)

    panel._on_stop_clicked()
    assert not panel._lan_hint_label.isVisibleTo(panel)


def test_stopping_server_clears_state(qtbot, tmp_path: Path, monkeypatch):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    panel.populate_from_draft(IntakeDraft(short_id="acme-test-2026-06-06"))

    fake = _FakeServer()
    monkeypatch.setattr(panel, "_build_server", lambda: fake)

    panel._on_start_clicked()
    panel._on_stop_clicked()

    assert fake.stop_called == 1
    assert "not running" in panel._url_label.text().lower()
    assert panel._start_btn.isEnabled()
    assert not panel._stop_btn.isEnabled()


def test_submission_logs_entry(qtbot, tmp_path: Path):
    panel = FieldTabletPanel(tmp_path)
    qtbot.addWidget(panel)
    received: list[str] = []
    panel.submissionReceived.connect(received.append)

    panel.record_submission("acme-test-2026-06-07")

    assert received == ["acme-test-2026-06-07"]
    assert "acme-test-2026-06-07" in panel._log.toPlainText()


def test_screen_handles_tablet_submission_by_reloading_draft(
    qtbot, synthetic_repo: Path
):
    """End-to-end: a pilot POST writes the draft → the panel signals
    the screen → the screen reloads the draft + repopulates panels."""
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    # Office operator typed a short id + customer slug on the
    # Customer & Site panel.
    cs_panel = screen._intake_panels[0]
    cs_panel._site_picker.setEditText("acme-tablet-2026-06-08")
    cs_panel._site_name_edit.setText("Tablet Block A")
    cs_panel.apply_to_draft(screen._draft)
    # Persist so load_draft has something to read back.
    screen._perform_autosave()

    # Pilot POSTs from the tablet — simulated by writing the draft as
    # the server's endpoint would.
    pilot_draft = load_draft(synthetic_repo, "acme-tablet-2026-06-08")
    assert pilot_draft is not None
    pilot_draft.pilot = "Lopez, R."
    pilot_draft.aircraft = "DJI Matrice 400 + H30T"
    pilot_draft.ambient_c_takeoff = 27.4
    save_draft(synthetic_repo, pilot_draft)

    # Field-tablet panel re-emits the submission — the screen handles it.
    screen._on_field_tablet_submission("acme-tablet-2026-06-08")

    operator_panel = screen._intake_panels[1]
    assert operator_panel._pilot_edit.text() == "Lopez, R."
    assert "Matrice 400" in operator_panel._aircraft_combo.currentText()

    acquisition_panel = screen._panel_of_type(AcquisitionPanel)
    assert acquisition_panel._ambient_takeoff.value() == pytest.approx(27.4)


def test_screen_ignores_submission_for_different_site(
    qtbot, synthetic_repo: Path
):
    screen = InspectionIntakeScreen(repo_root=synthetic_repo)
    qtbot.addWidget(screen)

    cs_panel = screen._intake_panels[0]
    cs_panel._site_picker.setEditText("acme-tablet-2026-06-09")
    cs_panel.apply_to_draft(screen._draft)

    # The office screen is editing draft "...2026-06-09"; the tablet
    # somehow POSTs for a different site. The handler should no-op.
    operator_panel = screen._intake_panels[1]
    operator_panel._pilot_edit.setText("Original, O.")
    operator_panel.apply_to_draft(screen._draft)

    screen._on_field_tablet_submission("some-other-site-2026-06-09")
    assert operator_panel._pilot_edit.text() == "Original, O."
