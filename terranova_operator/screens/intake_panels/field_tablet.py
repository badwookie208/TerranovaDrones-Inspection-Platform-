from __future__ import annotations

"""Field-tablet panel — operator-side controls for the LAN HTTP form.

The office operator turns the field-tablet server on; the pilot opens
the LAN URL on a tablet browser, fills the same form fields the office
operator would otherwise type from a paper field sheet, hits Submit;
this side hears the submission and shows a "received at HH:MM" status.

The form payload is dropped into ``sites/<short_id>/.intake-draft.toml``
by the same :func:`terranova_operator.services.intake_draft.save_draft`
the office operator uses — so when the operator next clicks back to
the other intake panels and reloads the draft, the pilot's data is
already there.

Gating
------

A site short id MUST be set on the Customer & Site panel before the
server can start. The save path is
``sites/<short_id>/.intake-draft.toml``; without a short id we have
no path to write to. The Start button stays disabled until the draft
has a non-empty short id.
"""

from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
)

from terranova_operator.field_tablet.qr import qr_pixmap
from terranova_operator.field_tablet.server import (
    DEFAULT_PORT,
    FieldTabletServer,
    build_lan_url,
    generate_auth_code,
)
from terranova_operator.screens.intake_panels._base import (
    IntakePanelBase,
    make_card,
    make_section_header,
)
from terranova_operator.services.intake_draft import IntakeDraft


class FieldTabletPanel(IntakePanelBase):
    section_title = "Field tablet"

    serverStarted = Signal(str)
    serverStopped = Signal()
    submissionReceived = Signal(str)

    def __init__(self, repo_root: Path, parent=None) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._server: FieldTabletServer | None = None
        self._draft_has_short_id = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(make_section_header(self.section_title, self))

        card = make_card(self)
        card_layout: QVBoxLayout = card.layout()  # type: ignore[assignment]

        intro = QLabel(
            "Serve a mobile-friendly intake form to the field tablet over the office "
            "LAN. The pilot opens the URL below on their tablet's browser, fills in "
            "their pilot/aircraft/acquisition fields, and submits — the data is "
            "written into the same intake draft this office screen is editing.",
            card,
        )
        intro.setObjectName("fieldTabletIntro")
        intro.setWordWrap(True)
        card_layout.addWidget(intro)

        button_row = QHBoxLayout()
        self._start_btn = QPushButton("Start field-tablet server", card)
        self._start_btn.setObjectName("fieldTabletStartButton")
        self._start_btn.clicked.connect(self._on_start_clicked)
        button_row.addWidget(self._start_btn)

        self._stop_btn = QPushButton("Stop server", card)
        self._stop_btn.setObjectName("fieldTabletStopButton")
        self._stop_btn.setProperty("secondary", True)
        self._stop_btn.clicked.connect(self._on_stop_clicked)
        self._stop_btn.setEnabled(False)
        button_row.addWidget(self._stop_btn)
        button_row.addStretch(1)
        card_layout.addLayout(button_row)

        self._gate_label = QLabel("", card)
        self._gate_label.setObjectName("fieldTabletGateLabel")
        self._gate_label.setWordWrap(True)
        card_layout.addWidget(self._gate_label)

        self._url_label = QLabel("Server is not running.", card)
        self._url_label.setObjectName("fieldTabletUrlLabel")
        url_font = QFont("Consolas")
        url_font.setStyleHint(QFont.StyleHint.Monospace)
        url_font.setPointSize(12)
        self._url_label.setFont(url_font)
        self._url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self._url_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        card_layout.addWidget(self._url_label)

        self._qr_label = QLabel(card)
        self._qr_label.setObjectName("fieldTabletQrLabel")
        self._qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._qr_label.setContentsMargins(0, 8, 0, 8)
        self._qr_label.setVisible(False)
        card_layout.addWidget(self._qr_label)

        # 6-digit auth code, regenerated per server start. Closes the
        # "anyone on the LAN can POST" hole left open in PR #53 — the
        # pilot has to read the code off this label and type it into
        # the tablet form before they can submit.
        self._auth_code_label = QLabel("", card)
        self._auth_code_label.setObjectName("fieldTabletAuthCodeLabel")
        self._auth_code_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._auth_code_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        auth_font = QFont("Consolas")
        auth_font.setStyleHint(QFont.StyleHint.Monospace)
        auth_font.setPointSize(28)
        auth_font.setBold(True)
        self._auth_code_label.setFont(auth_font)
        self._auth_code_label.setContentsMargins(0, 4, 0, 4)
        self._auth_code_label.setVisible(False)
        card_layout.addWidget(self._auth_code_label)

        # Visible only while the server is running. Walks the four
        # blockers that turned up on the first smoke (2026-06-03 — see
        # the terranova-field-tablet-lan-gotchas memory): firewall,
        # network profile, antivirus, phone-side traffic interception.
        # Each customer deploy hits some subset of these; surfacing the
        # checklist in-panel is cheaper than walking it by phone.
        self._lan_hint_label = QLabel(
            "Tablet can't reach this URL? Check, in order: (1) Windows Firewall "
            "allows inbound TCP 8765 on the active profile; (2) the Wi-Fi network "
            "is set to Private, not Public; (3) any antivirus (Norton / McAfee) "
            "isn't intercepting plaintext HTTP to local IPs; (4) the tablet has no "
            "VPN, iOS Private Relay, or Android Private DNS active.",
            card,
        )
        self._lan_hint_label.setObjectName("fieldTabletLanHint")
        self._lan_hint_label.setWordWrap(True)
        self._lan_hint_label.setVisible(False)
        card_layout.addWidget(self._lan_hint_label)

        log_label = QLabel("Submissions", card)
        log_label.setObjectName("fieldTabletLogLabel")
        card_layout.addWidget(log_label)

        self._log = QTextEdit(card)
        self._log.setObjectName("fieldTabletLog")
        self._log.setReadOnly(True)
        log_font = QFont("Consolas")
        log_font.setStyleHint(QFont.StyleHint.Monospace)
        self._log.setFont(log_font)
        self._log.setMinimumHeight(120)
        self._log.setPlaceholderText("Submissions from the field tablet appear here.")
        card_layout.addWidget(self._log)

        layout.addWidget(card)
        layout.addStretch(1)

        self._refresh_gate_state()

    # ------------------------------------------------------------------
    # IntakePanelBase contract
    # ------------------------------------------------------------------

    def populate_from_draft(self, draft: IntakeDraft) -> None:
        self._draft_has_short_id = bool(draft.short_id)
        self._refresh_gate_state()

    def apply_to_draft(self, draft: IntakeDraft) -> None:
        # The field-tablet panel has no editable office-side fields;
        # the tablet's POST is what mutates the draft.
        return

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------

    def _on_start_clicked(self) -> None:
        if self._server is not None:
            return
        if not self._draft_has_short_id:
            QMessageBox.warning(
                self,
                "Site short id required",
                "Pick a site short id on the Customer & Site panel before starting "
                "the field-tablet server — that's the draft the pilot's submission "
                "writes into.",
            )
            return
        self._server = self._build_server()
        self._server.started_listening.connect(self._on_server_started)
        self._server.stopped_listening.connect(self._on_server_stopped)
        self._server.failed.connect(self._on_server_failed)
        self._server.submission_received.connect(self.record_submission)
        # The QThread will emit ``started_listening`` right after the
        # uvicorn loop binds; we update the UI in that handler.
        self._start_btn.setEnabled(False)
        self._url_label.setText(f"Starting on port {DEFAULT_PORT}…")
        self._server.start()

    def _on_stop_clicked(self) -> None:
        if self._server is None:
            return
        self._stop_btn.setEnabled(False)
        self._url_label.setText("Stopping…")
        # request_stop may emit ``stopped_listening`` synchronously
        # (the connected slot then takes over the label text — see
        # _on_server_stopped).
        self._server.request_stop()

    # ------------------------------------------------------------------
    # Server signals
    # ------------------------------------------------------------------

    @Slot(str)
    def _on_server_started(self, url: str) -> None:
        self._url_label.setText(f"Serving at {url}")
        self._stop_btn.setEnabled(True)
        try:
            pixmap = qr_pixmap(url)
        except (ValueError, OSError):
            self._qr_label.clear()
            self._qr_label.setVisible(False)
        else:
            self._qr_label.setPixmap(pixmap)
            self._qr_label.setVisible(True)
        code = self._server.auth_code() if self._server is not None else None
        if code:
            self._auth_code_label.setText(
                f"Pilot enters this code on the tablet: {code}"
            )
            self._auth_code_label.setVisible(True)
        else:
            self._auth_code_label.clear()
            self._auth_code_label.setVisible(False)
        self._lan_hint_label.setVisible(True)
        self.serverStarted.emit(url)

    @Slot()
    def _on_server_stopped(self) -> None:
        self._url_label.setText("Server is not running.")
        self._start_btn.setEnabled(self._draft_has_short_id)
        self._stop_btn.setEnabled(False)
        self._qr_label.clear()
        self._qr_label.setVisible(False)
        self._auth_code_label.clear()
        self._auth_code_label.setVisible(False)
        self._lan_hint_label.setVisible(False)
        if self._server is not None:
            self._server.wait(2000)
            self._server.deleteLater()
            self._server = None
        self.serverStopped.emit()

    @Slot(str)
    def _on_server_failed(self, message: str) -> None:
        # 🔴 THIS USED TO STRAND THE OPERATOR. It re-enabled Start but never
        # cleared `self._server`, and `_on_start_clicked` begins with
        # `if self._server is not None: return` — so the button looked live and
        # did nothing, forever. The only exit was restarting the app, on the most
        # common failure there is (port already in use, usually from this app's
        # own previous run, because shutdown was never wired).
        if self._server is not None:
            self._server.deleteLater()
            self._server = None
        self._url_label.setText(message)
        self._start_btn.setEnabled(self._draft_has_short_id)
        self._stop_btn.setEnabled(False)
        self._qr_label.clear()
        self._qr_label.setVisible(False)
        self._auth_code_label.clear()
        self._auth_code_label.setVisible(False)
        self._lan_hint_label.setVisible(False)

    # ------------------------------------------------------------------
    # External hooks
    # ------------------------------------------------------------------

    def record_submission(self, short_id: str) -> None:
        """Called by :class:`InspectionIntakeScreen` whenever the
        server reports a submission — we append a one-line entry to
        the log and re-emit on ``submissionReceived`` so the screen
        can re-read the draft."""
        stamp = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
        self._log.append(f"[{stamp}] {short_id}")
        self.submissionReceived.emit(short_id)

    def shutdown(self) -> None:
        """Best-effort stop. Called by MainWindow.closeEvent.

        ⚠️ This docstring claimed a MainWindow caller from the day it was written
        and there was none — no `closeEvent` existed anywhere. Closing the app
        with the server running left a live uvicorn QThread bound to the port,
        so Qt warned "QThread: Destroyed while thread is still running", the
        process could hang on exit, and the NEXT launch failed to bind — which
        is the failure the handler above could not report either.
        """
        if self._server is None:
            return
        self._server.request_stop()
        self._server.wait(3000)
        self._server.deleteLater()
        self._server = None

    def is_server_running(self) -> bool:
        return self._server is not None

    def current_url(self) -> str:
        return build_lan_url() if self._server is None else self._server.url()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _build_server(self) -> FieldTabletServer:
        return FieldTabletServer(
            self._repo_root,
            port=DEFAULT_PORT,
            auth_code=generate_auth_code(),
            parent=self,
        )

    def _refresh_gate_state(self) -> None:
        if self._server is not None:
            return  # leave the running state alone
        if self._draft_has_short_id:
            self._gate_label.setText("")
            self._start_btn.setEnabled(True)
            return
        self._gate_label.setText(
            "Set a site short id on the Customer & Site panel before starting the server."
        )
        self._start_btn.setEnabled(False)
