from __future__ import annotations

"""HTTP server for the field-tablet UI.

The office operator runs the operator GUI; the pilot opens the
served HTML form on their tablet's browser; submissions land in
``sites/<short_id>/.intake-draft.toml`` via the existing
:func:`terranova_operator.services.intake_draft.save_draft`
write path.

Architecture
------------

* A FastAPI app served by uvicorn — a single GET ``/`` that returns
  the static HTML, three static assets (CSS, JS, favicon), and a
  POST ``/api/intake-submit`` that accepts a JSON payload.
* ``FieldTabletServer`` wraps the app in a :class:`QThread` so the
  operator GUI can start/stop it without blocking the UI thread.
  Same pattern :class:`PipelineWorker` uses for ``tnv`` calls.
* No authentication. v1 assumes LAN-only office Wi-Fi; the operator
  controls when the server is running. Auth lands when a customer
  asks for it.

Connectivity model is "office Wi-Fi at submit time" per the design
question ahead of this PR. No offline buffer, no service worker; the
pilot needs to reach the office laptop's IP when they hit Submit.
``lan_url`` returns the auto-detected URL the operator shows to the
pilot.
"""

import logging
import secrets
import socket
from pathlib import Path
from typing import Callable

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PySide6.QtCore import QThread, Signal
from pydantic import BaseModel, Field

from terranova_operator.services.intake_draft import (
    DEFAULT_EMISSIVITY_PV_GLASS,
    IntakeDraft,
    IrradianceReading,
    load_draft,
    save_draft,
)

logger = logging.getLogger(__name__)

DEFAULT_PORT = 8765
STATIC_DIR = Path(__file__).parent / "static"


# ---------------------------------------------------------------------------
# Wire payloads — match the form fields one-to-one.
# ---------------------------------------------------------------------------


class IrradianceReadingPayload(BaseModel):
    time: str
    w_per_m2: int


class IntakeSubmissionPayload(BaseModel):
    short_id: str = Field(..., min_length=1)
    auth_code: str = ""
    pilot: str = ""
    pilot_credential: str = ""
    aircraft: str = ""
    flight_date: str = ""
    irradiance_readings: list[IrradianceReadingPayload] = Field(default_factory=list)
    ambient_c_takeoff: float = 0.0
    ambient_c_landing: float = 0.0
    wind_avg_m_per_s: float = 0.0
    wind_gust_m_per_s: float = 0.0
    reflected_temp_c: float = 0.0
    notes: str = ""

    # Calibration fields (PR δ of the camera-calibration arc). Defaults
    # mirror PR α's IntakeDraft contract — emissivity is the IEC PV-glass
    # value (0.88) since it's a plausible operational default; the other
    # numerics use 0.0 as the "not entered" sentinel; strings are empty.
    # The handler below follows the existing tablet contract: numerics
    # always overwrite the office-typed value (so the pilot's
    # measurements win), strings only overwrite when non-empty (so a
    # pilot who skips the field doesn't blank the office-side value).
    emissivity: float = DEFAULT_EMISSIVITY_PV_GLASS
    rh_percent: float = 0.0
    pressure_hpa: float = 0.0
    distance_to_target_m: float = 0.0
    sensor_calibration_id: str = ""
    calibration_date_utc: str = ""
    nuc_last_done_utc: str = ""


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


def build_app(
    repo_root: Path,
    on_submission: Callable[[str], None] | None = None,
    auth_code: str | None = None,
) -> FastAPI:
    """Build the FastAPI app rooted at ``repo_root``.

    ``on_submission`` is invoked with the just-saved ``short_id``
    after every successful POST to ``/api/intake-submit``. The
    :class:`FieldTabletServer` wires this to a Qt signal so the
    office-side GUI knows to re-read the draft. Tests pass a simple
    list-append callback.

    ``auth_code`` — when set, the POST handler requires the inbound
    ``auth_code`` field to match. The operator panel generates a
    fresh 6-digit code per server start (PR #68) so a pilot has to
    read the code off the office laptop's screen before they can
    submit, closing the "anyone on the LAN can POST" hole left open
    in PR #53. ``None`` (the default) keeps the legacy "no auth"
    behavior — useful for the test fixtures that exercise the rest
    of the surface.

    Factored out so tests can drive the endpoints via ``TestClient``
    without spinning a real uvicorn loop.
    """
    app = FastAPI(title="Terranova Field Tablet", docs_url=None, redoc_url=None)

    app.mount(
        "/static",
        StaticFiles(directory=str(STATIC_DIR)),
        name="static",
    )

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/api/auth-config")
    def auth_config() -> dict:
        """Probe endpoint the tablet form uses on page load — lets it
        show / hide the auth-code input without exposing the code
        itself (the pilot reads the code off the operator screen)."""
        return {"required": auth_code is not None}

    @app.post("/api/intake-submit")
    def intake_submit(payload: IntakeSubmissionPayload) -> dict:
        if auth_code is not None and payload.auth_code != auth_code:
            raise HTTPException(status_code=401, detail="invalid or missing auth_code")
        draft = load_draft(repo_root, payload.short_id) or IntakeDraft(
            short_id=payload.short_id
        )
        # Carry over the customer/site fields the office operator
        # already typed; the field tablet overwrites only the
        # operator + acquisition + flight fields it has authority for.
        draft.short_id = payload.short_id
        if payload.pilot:
            draft.pilot = payload.pilot
        if payload.pilot_credential:
            draft.pilot_credential = payload.pilot_credential
        if payload.aircraft:
            draft.aircraft = payload.aircraft
        if payload.flight_date:
            draft.flight_date = payload.flight_date
        if payload.irradiance_readings:
            draft.irradiance_readings = [
                IrradianceReading(time=r.time, w_per_m2=int(r.w_per_m2))
                for r in payload.irradiance_readings
            ]
        draft.ambient_c_takeoff = float(payload.ambient_c_takeoff)
        draft.ambient_c_landing = float(payload.ambient_c_landing)
        draft.wind_avg_m_per_s = float(payload.wind_avg_m_per_s)
        draft.wind_gust_m_per_s = float(payload.wind_gust_m_per_s)
        draft.reflected_temp_c = float(payload.reflected_temp_c)
        if payload.notes:
            draft.acquisition_notes = payload.notes

        # Calibration: numerics always overwrite (pilot measurement wins);
        # strings only overwrite when non-empty (skip preserves office).
        draft.emissivity = float(payload.emissivity)
        draft.rh_percent = float(payload.rh_percent)
        draft.pressure_hpa = float(payload.pressure_hpa)
        draft.distance_to_target_m = float(payload.distance_to_target_m)
        if payload.sensor_calibration_id:
            draft.sensor_calibration_id = payload.sensor_calibration_id
        if payload.calibration_date_utc:
            draft.calibration_date_utc = payload.calibration_date_utc
        if payload.nuc_last_done_utc:
            draft.nuc_last_done_utc = payload.nuc_last_done_utc

        try:
            save_draft(repo_root, draft)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if on_submission is not None:
            try:
                on_submission(payload.short_id)
            except Exception:  # pragma: no cover — defensive
                logger.exception("on_submission callback raised")
        return {"status": "ok", "short_id": payload.short_id}

    return app


# ---------------------------------------------------------------------------
# QThread wrapper for the uvicorn loop
# ---------------------------------------------------------------------------


def detect_lan_ip() -> str:
    """Return the laptop's LAN IP without hitting any external host.

    Opens a connect-but-no-traffic UDP socket to a public IP so the
    OS routing table picks the right outbound interface, then reads
    the socket's local address. Returns ``"127.0.0.1"`` when no
    network is configured.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def build_lan_url(host: str | None = None, port: int = DEFAULT_PORT) -> str:
    return f"http://{host or detect_lan_ip()}:{port}/"


def generate_auth_code() -> str:
    """Six-digit numeric auth code, zero-padded.

    Uses :mod:`secrets` so it's not predictable from process state.
    Six digits = 1M possibilities; combined with the LAN-only posture
    and one-attempt-per-tablet-screen it's strong enough for the
    threat model documented in the
    terranova-field-tablet-lan-gotchas memory.
    """
    return f"{secrets.randbelow(1_000_000):06d}"


class FieldTabletServer(QThread):
    started_listening = Signal(str)
    stopped_listening = Signal()
    failed = Signal(str)
    submission_received = Signal(str)

    def __init__(
        self,
        repo_root: Path,
        port: int = DEFAULT_PORT,
        auth_code: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._repo_root = repo_root
        self._port = port
        self._auth_code = auth_code
        self._uvicorn_server: uvicorn.Server | None = None

    def url(self) -> str:
        return build_lan_url(port=self._port)

    def port(self) -> int:
        return self._port

    def auth_code(self) -> str | None:
        return self._auth_code

    def run(self) -> None:
        app = build_app(
            self._repo_root,
            on_submission=self._emit_submission,
            auth_code=self._auth_code,
        )
        config = uvicorn.Config(
            app,
            host="0.0.0.0",
            port=self._port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        self._uvicorn_server = server
        self.started_listening.emit(self.url())
        try:
            server.run()
        except Exception as exc:  # pragma: no cover — defensive
            self.failed.emit(str(exc))
            return
        self.stopped_listening.emit()

    def request_stop(self) -> None:
        if self._uvicorn_server is not None:
            self._uvicorn_server.should_exit = True

    def _emit_submission(self, short_id: str) -> None:
        # Called from uvicorn's worker (this QThread). Qt's queued
        # connection delivers the signal on the receiver's home
        # thread, so connected slots run on the main GUI thread.
        self.submission_received.emit(short_id)
