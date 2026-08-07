from __future__ import annotations

"""Three ways the GUI silently destroyed or hid measured values. All fixed here.

Found by a seven-agent audit on 2026-08-07, all three CONFIRMED by execution, and none
of them caught by the 647-test suite that was green at the time. That is the point
worth remembering: the suite tests the pure-Python services beneath the widgets and
treats Qt wiring as plumbing, so a value could be destroyed on the way to disk without
a single test going red.

Each test below FAILS against the old behaviour — verified by mutation, not assumed.
"""

import logging
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

import tomllib

from terranova_operator.screens.intake_panels.acquisition import AcquisitionPanel
from terranova_operator.services.intake_draft import (
    DEFAULT_EMISSIVITY_PV_GLASS,
    IntakeDraft,
    IrradianceReading,
    promote_to_site_toml,
)

# --------------------------------------------------------------------------- #
# 1. Re-submitting an existing site must not wipe its measured acquisition     #
# --------------------------------------------------------------------------- #

_MEASURED = """[detect]
source_type = "rjpeg_frame"

[acquisition]
ambient_c_takeoff = 33.9
ambient_c_landing = 34.5
wind_avg_m_per_s = 3.1
wind_gust_m_per_s = 5.0
reflected_temp_c = 33.9
rh_percent = 25.0
pressure_hpa = 1010.0
distance_to_target_m = 22.9
irradiance_readings = [{time = "13:05", w_per_m2 = 1012}]
"""


def _site_with_measurements(tmp_path: Path, short_id: str = "blk-2026-08-08") -> Path:
    site = tmp_path / "sites" / short_id
    site.mkdir(parents=True)
    (site / "site.toml").write_text(_MEASURED, encoding="utf-8")
    return site


def _acq(site: Path) -> dict:
    return tomllib.loads((site / "site.toml").read_text(encoding="utf-8"))["acquisition"]


def test_resubmitting_an_existing_site_preserves_every_measured_value(tmp_path):
    """🔴 THE DATA LOSS. The operator picks an existing site to fix a typo in its
    NAME, never opens the Acquisition panel, and hits Submit. A draft full of 0.0
    sentinels used to overwrite the flight's measured radiometry.

    `reflected_temp_c = 0.0` is the value that makes 100% of a flight's frames read
    implausible; an empty readings list fails the IEC irradiance gate CLOSED on a
    flight whose irradiance was measured. Both are silent until detect time.
    """
    site = _site_with_measurements(tmp_path)

    promote_to_site_toml(tmp_path, IntakeDraft(short_id="blk-2026-08-08",
                                               site_name="Corrected Name"))

    acq = _acq(site)
    assert acq["ambient_c_takeoff"] == 33.9
    assert acq["ambient_c_landing"] == 34.5
    assert acq["wind_avg_m_per_s"] == 3.1
    assert acq["wind_gust_m_per_s"] == 5.0
    assert acq["reflected_temp_c"] == 33.9
    assert acq["rh_percent"] == 25.0
    assert acq["pressure_hpa"] == 1010.0
    assert acq["distance_to_target_m"] == 22.9
    assert acq["irradiance_readings"] == [{"time": "13:05", "w_per_m2": 1012}]


def test_a_real_edit_still_writes_through(tmp_path):
    """🔴 Guards the guard. Preserving must not become "ignore the operator" — a
    typed value has to win over what is on disk, or the panel is read-only."""
    site = _site_with_measurements(tmp_path)

    promote_to_site_toml(tmp_path, IntakeDraft(
        short_id="blk-2026-08-08",
        ambient_c_takeoff=41.0, reflected_temp_c=12.5, rh_percent=18.0,
        irradiance_readings=[IrradianceReading(time="14:10", w_per_m2=900)],
    ))

    acq = _acq(site)
    assert acq["ambient_c_takeoff"] == 41.0
    assert acq["reflected_temp_c"] == 12.5
    assert acq["rh_percent"] == 18.0
    assert acq["irradiance_readings"] == [{"time": "14:10", "w_per_m2": 900}]


def test_a_brand_new_site_still_records_zeros_as_entered(tmp_path):
    """A first intake has nothing on disk to preserve, so 0.0 writes through — and
    downstream checks (`acquisition_check`, the scene gate) are what flag it. The fix
    must not make a genuinely-unfilled field invisible instead."""
    promote_to_site_toml(tmp_path, IntakeDraft(short_id="fresh-2026-08-08"))

    acq = _acq(tmp_path / "sites" / "fresh-2026-08-08")
    assert acq["rh_percent"] == 0.0
    assert acq["irradiance_readings"] == []


# --------------------------------------------------------------------------- #
# 2. Aircraft autofill must not overwrite what the operator measured           #
# --------------------------------------------------------------------------- #


def _panel_with_profile(qtbot, monkeypatch, *, emissivity=0.95, distance=12.0):
    """A panel whose aircraft picker HAS a selection and a resolvable profile.

    ⚠️ Both preconditions matter. `_apply_first_paint_autofill_if_appropriate`
    returns immediately when the picker is "(none)", so a bare panel never reaches
    the guard at all — a test without this setup passes whether the guard is right or
    wrong. (It did: the first version of this test survived the mutation.)
    """
    import terranova_operator.screens.intake_panels.acquisition as acq_mod

    class _Profile:
        serial = "SN-1"
        emissivity = None
        distance_to_target_m = None
        sensor_calibration_id = ""      # blank strings are the common real case —
        calibration_date_utc = ""       # they are what left the old guard true
        nuc_last_done_utc = ""          # forever, so autofill re-fired every visit
        display_name = "M3T"
        model = "M3T"

    _Profile.emissivity = emissivity
    _Profile.distance_to_target_m = distance
    monkeypatch.setattr(acq_mod, "get_profile_by_serial",
                        lambda *a, **kw: _Profile(), raising=False)
    monkeypatch.setattr("tnv.aircraft_profiles.get_profile_by_serial",
                        lambda *a, **kw: _Profile(), raising=False)

    panel = AcquisitionPanel()
    qtbot.addWidget(panel)
    panel._aircraft_picker.addItem("M3T (SN-1)", "SN-1")
    panel._aircraft_picker.setCurrentIndex(panel._aircraft_picker.count() - 1)
    return panel


def test_autofill_does_not_clobber_a_typed_emissivity(qtbot, monkeypatch):
    """🔴 The old guard inspected three STRING fields while the autofill wrote FIVE.
    Any profile with blank cal-ID strings re-wrote `emissivity` and
    `distance_to_target_m` on EVERY visit to this panel — including overwriting
    values a pilot had just submitted from the field tablet.

    Emissivity feeds the Planck inversion: it sets every temperature in the flight.
    """
    panel = _panel_with_profile(qtbot, monkeypatch)
    draft = IntakeDraft(short_id="s-2026-08-08", emissivity=0.85,
                        distance_to_target_m=45.0)

    panel.populate_from_draft(draft)      # the revisit that used to re-fire autofill
    panel.apply_to_draft(draft)

    assert draft.emissivity == 0.85, "a measured emissivity was overwritten"
    assert draft.distance_to_target_m == 45.0, "a measured distance was overwritten"


def test_autofill_still_fills_a_genuinely_empty_form(qtbot, monkeypatch):
    """Guards the guard the other way: the autofill exists to save typing, so a form
    with nothing entered must still receive the profile's defaults. If this stops
    passing, the fix has turned into "never autofill"."""
    panel = _panel_with_profile(qtbot, monkeypatch, emissivity=0.93, distance=38.0)
    draft = IntakeDraft(short_id="s-2026-08-08")

    panel.populate_from_draft(draft)
    panel.apply_to_draft(draft)

    assert draft.emissivity == pytest.approx(0.93), "autofill no longer fills a blank form"
    assert draft.distance_to_target_m == pytest.approx(38.0)


# --------------------------------------------------------------------------- #
# 3. The app must have somewhere to log                                        #
# --------------------------------------------------------------------------- #


def test_configure_logging_attaches_a_file_handler(tmp_path, monkeypatch):
    """🔴 THE AMPLIFIER. Nothing in terranova_operator/ ever configured logging, and
    the shipped launcher is a .pyw under pythonw where sys.stderr is None. So every
    `except Exception: logger.warning(...)` in this app — the codebase's standard
    safety pattern — was `except: pass` in production. It is why a dead button, a
    server that reported "listening" without binding, and a silent data wipe all
    survived review and a green suite.
    """
    import terranova_operator.logging_setup as ls

    monkeypatch.setattr(ls, "LOG_DIR", tmp_path / ".terranova")
    monkeypatch.setattr(ls, "LOG_PATH", tmp_path / ".terranova" / "operator.log")
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        path = ls.configure_logging()
        assert path is not None
        logging.getLogger("terranova_operator.test").warning("canary-12345")
        for h in root.handlers:
            h.flush()
        assert "canary-12345" in path.read_text(encoding="utf-8")
    finally:
        for h in list(root.handlers):
            if h not in before:
                root.removeHandler(h)
                h.close()


def test_configure_logging_is_idempotent(tmp_path, monkeypatch):
    """Called twice — tests, a re-entrant launcher — it must not double every line."""
    import terranova_operator.logging_setup as ls

    monkeypatch.setattr(ls, "LOG_DIR", tmp_path / ".terranova")
    monkeypatch.setattr(ls, "LOG_PATH", tmp_path / ".terranova" / "operator.log")
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        ls.configure_logging()
        ls.configure_logging()
        added = [h for h in root.handlers if h not in before]
        assert len(added) == 1, f"logging configured {len(added)} handlers, not 1"
    finally:
        for h in list(root.handlers):
            if h not in before:
                root.removeHandler(h)
                h.close()


def test_configure_logging_never_raises_on_an_unwritable_home(tmp_path, monkeypatch):
    """🔴 A logging failure must not stop the app starting. An operator in a truck
    cannot act on "logging could not initialise"; degrading to no logging is exactly
    the old behaviour, so it can only improve matters."""
    import terranova_operator.logging_setup as ls

    monkeypatch.setattr(ls, "LOG_DIR", tmp_path / "nope")
    monkeypatch.setattr(ls, "LOG_PATH", tmp_path / "nope" / "operator.log")
    monkeypatch.setattr(
        ls.Path, "mkdir",
        lambda *a, **kw: (_ for _ in ()).throw(OSError("read-only")))

    assert ls.configure_logging() is None      # must not raise
