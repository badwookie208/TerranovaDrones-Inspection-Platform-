from __future__ import annotations

"""Tests for the field-tablet HTTP server.

Drive the endpoints through FastAPI's :class:`TestClient` so we don't
have to spin a real uvicorn loop (and don't have to bind a port). The
QThread wrapper is tested separately in
``test_field_tablet_panel.py`` where it's mocked out — we don't want
a real listener on CI.
"""

from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from terranova_operator.field_tablet.server import (
    DEFAULT_PORT,
    build_app,
    build_lan_url,
    detect_lan_ip,
)
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    draft_path,
    load_draft,
    save_draft,
)


@pytest.fixture
def tmp_repo(tmp_path: Path) -> Path:
    (tmp_path / "sites").mkdir()
    return tmp_path


def test_health_endpoint(tmp_repo: Path):
    with TestClient(build_app(tmp_repo)) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


def test_index_serves_html(tmp_repo: Path):
    with TestClient(build_app(tmp_repo)) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Terranova Drones" in response.text
        # Static-asset references the HTML expects to load:
        assert "/static/styles.css" in response.text
        assert "/static/app.js" in response.text


def test_index_carries_offline_queue_badge_markup(tmp_repo: Path):
    """PR #81 wires the offline queue badge into the header so the
    JS layer can show pending-submission count. The badge ships
    hidden by default; the JS reveals it when localStorage has
    queued entries."""
    with TestClient(build_app(tmp_repo)) as client:
        body = client.get("/").text
    assert 'id="queue-badge"' in body
    assert 'id="queue-count"' in body
    assert 'id="queue-retry"' in body
    assert "hidden" in body  # ships hidden — JS reveals on queue presence


def test_app_js_declares_queue_storage_key(tmp_repo: Path):
    """Belt and braces: verify the JS module the index page pulls
    in actually carries the offline-queue plumbing. Catches a
    regression where the JS gets reverted to the pre-PR-#81 version
    without the HTML changing."""
    with TestClient(build_app(tmp_repo)) as client:
        body = client.get("/static/app.js").text
    assert "tnv_field_tablet_queue" in body
    assert "retryQueue" in body
    assert "enqueue" in body


def test_static_assets_served(tmp_repo: Path):
    with TestClient(build_app(tmp_repo)) as client:
        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/static/app.js").status_code == 200


def test_submit_creates_draft_file(tmp_repo: Path):
    payload = {
        "short_id": "acme-test-2026-06-01",
        "pilot": "Martinez, J.",
        "pilot_credential": "Part 107",
        "aircraft": "DJI Mavic 3 Thermal (M3T)",
        "flight_date": "2026-06-01",
        "irradiance_readings": [
            {"time": "09:30", "w_per_m2": 720},
            {"time": "10:00", "w_per_m2": 850},
        ],
        "ambient_c_takeoff": 28.5,
        "ambient_c_landing": 31.2,
        "wind_avg_m_per_s": 3.1,
        "wind_gust_m_per_s": 5.4,
        "reflected_temp_c": 24.0,
        "notes": "Clear sky, light haze east edge",
    }
    with TestClient(build_app(tmp_repo)) as client:
        response = client.post("/api/intake-submit", json=payload)
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "short_id": "acme-test-2026-06-01"}

    assert draft_path(tmp_repo, "acme-test-2026-06-01").is_file()
    loaded = load_draft(tmp_repo, "acme-test-2026-06-01")
    assert loaded is not None
    assert loaded.pilot == "Martinez, J."
    assert loaded.aircraft == "DJI Mavic 3 Thermal (M3T)"
    assert loaded.flight_date == "2026-06-01"
    assert loaded.ambient_c_takeoff == pytest.approx(28.5)
    assert loaded.wind_gust_m_per_s == pytest.approx(5.4)
    assert loaded.acquisition_notes == "Clear sky, light haze east edge"
    assert len(loaded.irradiance_readings) == 2
    assert loaded.irradiance_readings[0].time == "09:30"
    assert loaded.irradiance_readings[1].w_per_m2 == 850


def test_submit_preserves_office_typed_customer_fields(tmp_repo: Path):
    """The office operator may have typed the customer + site fields
    on their screen before the pilot fills in the operator/acquisition
    half on the tablet. The tablet POST must not overwrite those."""
    pre_existing = IntakeDraft(
        short_id="acme-test-2026-06-02",
        customer_slug="acme",
        customer_name="Acme Energy",
        site_name="Acme East 7",
        capacity_mw=42.5,
        location="Permian, TX",
        vertical="solar",
    )
    save_draft(tmp_repo, pre_existing)

    with TestClient(build_app(tmp_repo)) as client:
        response = client.post(
            "/api/intake-submit",
            json={
                "short_id": "acme-test-2026-06-02",
                "pilot": "Smith, A.",
            },
        )
    assert response.status_code == 200

    loaded = load_draft(tmp_repo, "acme-test-2026-06-02")
    assert loaded is not None
    # Office-side fields preserved:
    assert loaded.customer_slug == "acme"
    assert loaded.customer_name == "Acme Energy"
    assert loaded.site_name == "Acme East 7"
    assert loaded.capacity_mw == pytest.approx(42.5)
    assert loaded.location == "Permian, TX"
    # Pilot field overwritten:
    assert loaded.pilot == "Smith, A."


def test_submit_invokes_on_submission_callback(tmp_repo: Path):
    received: list[str] = []
    app = build_app(tmp_repo, on_submission=received.append)
    with TestClient(app) as client:
        response = client.post(
            "/api/intake-submit",
            json={"short_id": "acme-test-2026-06-03"},
        )
    assert response.status_code == 200
    assert received == ["acme-test-2026-06-03"]


def test_submit_requires_short_id(tmp_repo: Path):
    with TestClient(build_app(tmp_repo)) as client:
        response = client.post("/api/intake-submit", json={"short_id": ""})
    assert response.status_code == 422  # pydantic min_length validation


def test_detect_lan_ip_returns_string():
    ip = detect_lan_ip()
    assert isinstance(ip, str)
    assert len(ip.split(".")) == 4


def test_build_lan_url_explicit_host_port():
    assert build_lan_url("192.168.1.42", 9000) == "http://192.168.1.42:9000/"


def test_build_lan_url_default_port():
    url = build_lan_url("10.0.0.5")
    assert url == f"http://10.0.0.5:{DEFAULT_PORT}/"


# ---------------------------------------------------------------------------
# Auth-code gating (PR #68)
# ---------------------------------------------------------------------------


def test_auth_config_endpoint_reports_no_auth_required(tmp_repo: Path):
    with TestClient(build_app(tmp_repo)) as client:
        response = client.get("/api/auth-config")
    assert response.status_code == 200
    assert response.json() == {"required": False}


def test_auth_config_endpoint_reports_auth_required_when_code_set(tmp_repo: Path):
    with TestClient(build_app(tmp_repo, auth_code="123456")) as client:
        response = client.get("/api/auth-config")
    assert response.json() == {"required": True}


def test_submit_with_correct_auth_code_succeeds(tmp_repo: Path):
    with TestClient(build_app(tmp_repo, auth_code="123456")) as client:
        response = client.post(
            "/api/intake-submit",
            json={"short_id": "acme-test-2026-06-04-auth", "auth_code": "123456"},
        )
    assert response.status_code == 200


def test_submit_with_wrong_auth_code_returns_401(tmp_repo: Path):
    with TestClient(build_app(tmp_repo, auth_code="123456")) as client:
        response = client.post(
            "/api/intake-submit",
            json={"short_id": "acme-test-2026-06-04-wrong", "auth_code": "999999"},
        )
    assert response.status_code == 401
    assert "auth_code" in response.json()["detail"]


def test_submit_without_auth_code_returns_401_when_required(tmp_repo: Path):
    with TestClient(build_app(tmp_repo, auth_code="123456")) as client:
        response = client.post(
            "/api/intake-submit",
            json={"short_id": "acme-test-2026-06-04-missing"},
        )
    assert response.status_code == 401


def test_submit_without_auth_code_succeeds_when_not_required(tmp_repo: Path):
    """Legacy behavior: when build_app gets auth_code=None, the
    endpoint accepts payloads without an auth_code field."""
    with TestClient(build_app(tmp_repo)) as client:
        response = client.post(
            "/api/intake-submit",
            json={"short_id": "acme-test-2026-06-04-legacy"},
        )
    assert response.status_code == 200


def test_failed_auth_does_not_invoke_callback(tmp_repo: Path):
    received: list[str] = []
    app = build_app(tmp_repo, on_submission=received.append, auth_code="123456")
    with TestClient(app) as client:
        client.post(
            "/api/intake-submit",
            json={"short_id": "acme-x", "auth_code": "wrong"},
        )
    assert received == []


def test_generate_auth_code_is_six_digits():
    from terranova_operator.field_tablet.server import generate_auth_code

    code = generate_auth_code()
    assert len(code) == 6
    assert code.isdigit()


def test_generate_auth_code_produces_distinct_values():
    """1M-possibility space — two consecutive calls should ~always
    differ. (1-in-a-million collision is acceptable test noise.)"""
    from terranova_operator.field_tablet.server import generate_auth_code

    codes = {generate_auth_code() for _ in range(20)}
    assert len(codes) > 1


# ----------------------------------------------------------------------
# Calibration section (PR δ of the camera-calibration arc)
# ----------------------------------------------------------------------


def test_submit_persists_calibration_fields(tmp_repo: Path):
    """Tablet POST writes the seven PR α calibration fields through to
    the on-disk IntakeDraft TOML. The office side reads the same draft
    schema so the values surface on the AcquisitionPanel calibration
    card without any further wiring."""
    payload = {
        "short_id": "acme-test-cal-2026-06-05",
        "pilot": "Martinez, J.",
        "emissivity": 0.91,
        "rh_percent": 42.0,
        "pressure_hpa": 1013.0,
        "distance_to_target_m": 38.5,
        "sensor_calibration_id": "FLIR-ITC-2025-1138",
        "calibration_date_utc": "2025-11-04",
        "nuc_last_done_utc": "2026-05-31",
    }
    with TestClient(build_app(tmp_repo)) as client:
        response = client.post("/api/intake-submit", json=payload)
    assert response.status_code == 200

    loaded = load_draft(tmp_repo, "acme-test-cal-2026-06-05")
    assert loaded is not None
    assert loaded.emissivity == pytest.approx(0.91)
    assert loaded.rh_percent == pytest.approx(42.0)
    assert loaded.pressure_hpa == pytest.approx(1013.0)
    assert loaded.distance_to_target_m == pytest.approx(38.5)
    assert loaded.sensor_calibration_id == "FLIR-ITC-2025-1138"
    assert loaded.calibration_date_utc == "2025-11-04"
    assert loaded.nuc_last_done_utc == "2026-05-31"


def test_submit_defaults_emissivity_to_iec_pv_glass_when_omitted(tmp_repo: Path):
    """A tablet form that doesn't send emissivity (e.g. older app.js
    revision) still produces a draft with PR α's IEC PV-glass default
    rather than 0.0 — matches the IntakeSubmissionPayload default
    field value."""
    payload = {"short_id": "acme-test-cal-default-2026-06-05"}
    with TestClient(build_app(tmp_repo)) as client:
        response = client.post("/api/intake-submit", json=payload)
    assert response.status_code == 200

    loaded = load_draft(tmp_repo, "acme-test-cal-default-2026-06-05")
    assert loaded is not None
    assert loaded.emissivity == pytest.approx(0.88)


def test_submit_empty_string_calibration_preserves_office_value(tmp_repo: Path):
    """The handler's preserve-empty-strings convention applies to the
    new calibration strings: the pilot leaving the sensor_calibration_id
    field blank on the tablet shouldn't wipe an office-typed value.
    Numerics always overwrite (pilot measurement wins) — that's the
    documented asymmetry."""
    pre_existing = IntakeDraft(
        short_id="acme-test-cal-preserve-2026-06-05",
        sensor_calibration_id="OFFICE-SET-2024-99",
        calibration_date_utc="2024-12-01",
        nuc_last_done_utc="2026-04-15",
    )
    save_draft(tmp_repo, pre_existing)

    with TestClient(build_app(tmp_repo)) as client:
        response = client.post(
            "/api/intake-submit",
            json={
                "short_id": "acme-test-cal-preserve-2026-06-05",
                "pilot": "Smith, A.",
                # Strings empty — preserve.
                "sensor_calibration_id": "",
                "calibration_date_utc": "",
                "nuc_last_done_utc": "",
            },
        )
    assert response.status_code == 200

    loaded = load_draft(tmp_repo, "acme-test-cal-preserve-2026-06-05")
    assert loaded is not None
    assert loaded.sensor_calibration_id == "OFFICE-SET-2024-99"
    assert loaded.calibration_date_utc == "2024-12-01"
    assert loaded.nuc_last_done_utc == "2026-04-15"


def test_submit_numeric_calibration_always_overwrites(tmp_repo: Path):
    """Numeric calibration fields follow the existing ambient/wind
    convention — always overwrite. The pilot's tablet IS authoritative
    for measured values (RH, pressure, distance); a tablet submit with
    no measurement still ships the form's default and overrides the
    office-typed value. Documented contract."""
    pre_existing = IntakeDraft(
        short_id="acme-test-cal-overwrite-2026-06-05",
        emissivity=0.95,
        rh_percent=99.0,
        pressure_hpa=900.0,
        distance_to_target_m=99.0,
    )
    save_draft(tmp_repo, pre_existing)

    with TestClient(build_app(tmp_repo)) as client:
        response = client.post(
            "/api/intake-submit",
            json={
                "short_id": "acme-test-cal-overwrite-2026-06-05",
                "emissivity": 0.88,
                "rh_percent": 50.0,
                "pressure_hpa": 1013.0,
                "distance_to_target_m": 30.0,
            },
        )
    assert response.status_code == 200

    loaded = load_draft(tmp_repo, "acme-test-cal-overwrite-2026-06-05")
    assert loaded is not None
    assert loaded.emissivity == pytest.approx(0.88)
    assert loaded.rh_percent == pytest.approx(50.0)
    assert loaded.pressure_hpa == pytest.approx(1013.0)
    assert loaded.distance_to_target_m == pytest.approx(30.0)


def test_index_carries_calibration_section_markup(tmp_repo: Path):
    """Regression guard on the index template — the seven calibration
    inputs the JS layer expects must be present. PR #81 used the same
    HTML-ships-markup-then-JS-expects-it test pattern; mirror it here
    so a future revert of the HTML (without a matching app.js change)
    surfaces as a focused test failure."""
    with TestClient(build_app(tmp_repo)) as client:
        body = client.get("/").text
    assert ">Calibration<" in body
    assert 'name="emissivity"' in body
    assert 'name="rh_percent"' in body
    assert 'name="pressure_hpa"' in body
    assert 'name="distance_to_target_m"' in body
    assert 'name="sensor_calibration_id"' in body
    assert 'name="calibration_date_utc"' in body
    assert 'name="nuc_last_done_utc"' in body


def test_index_clamps_emissivity_to_iec_band(tmp_repo: Path):
    """Mirrors PR α's spin-box clamp to [0.80, 0.95] — the HTML
    number input MUST carry min/max so the tablet keyboard's
    numeric-step controls also enforce the band."""
    with TestClient(build_app(tmp_repo)) as client:
        body = client.get("/").text
    # Compact assertion: the emissivity input is present with both
    # bounds and the IEC PV-glass default.
    assert 'name="emissivity"' in body
    assert 'min="0.80"' in body
    assert 'max="0.95"' in body
    assert 'value="0.88"' in body


def test_app_js_gathers_calibration_fields(tmp_repo: Path):
    """Belt-and-braces companion to the HTML markup test — confirms the
    JS gatherPayload writes the seven new field names into the
    submitted JSON. Same pattern as PR #81's queue-key check."""
    with TestClient(build_app(tmp_repo)) as client:
        body = client.get("/static/app.js").text
    assert "emissivity:" in body
    assert "rh_percent:" in body
    assert "pressure_hpa:" in body
    assert "distance_to_target_m:" in body
    assert "sensor_calibration_id:" in body
    assert "calibration_date_utc:" in body
    assert "nuc_last_done_utc:" in body
