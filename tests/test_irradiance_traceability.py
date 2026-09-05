"""An irradiance NUMBER is not a MEASUREMENT without an instrument.

The platform has recorded the irradiance value since the beginning and never the
device that produced it — no model, no calibration certificate, no calibration
date, anywhere in `site.toml`, the intake or the report. The camera has all
three; the pyranometer has none.

That is survivable while the report merely states a condition. It stops being
survivable the moment anyone signs a conformance statement on it: a signed claim
of "measured to IEC TS 62446-3 ±5%" resting on an instrument with no recorded
traceability is the #590/#591/#608/#612 pattern — a value carrying the authority
of MEASURED with nothing behind it — with a signature attached and money
changing hands.
"""
from __future__ import annotations

import pytest

from tnv.irradiance import (IRRADIANCE_CAL_INTERVAL_DAYS,
                            irradiance_traceability)

FULL = {"irradiance_instrument": "Apogee MP-100",
        "irradiance_cal_cert_id": "A-1234",
        "irradiance_cal_date": "2025-06-01"}


def test_complete_traceability_reads_back():
    prov, gaps = irradiance_traceability(FULL, "2026-07-31")
    assert gaps == []
    for token in ("Apogee MP-100", "A-1234", "2025-06-01"):
        assert token in prov


def test_nothing_recorded_names_every_gap():
    prov, gaps = irradiance_traceability({})
    assert prov is None
    assert set(gaps) == {"irradiance_instrument", "irradiance_cal_cert_id",
                         "irradiance_cal_date"}


@pytest.mark.parametrize("drop", sorted(FULL))
def test_a_PARTIAL_record_gives_NO_provenance_string(drop):
    """🔴 The load-bearing refusal. 'Apogee MP-100, calibration unknown' reads
    as more traceable than 'instrument not recorded' while being worth exactly
    the same. Any missing field means None, not a partial string."""
    acq = {k: v for k, v in FULL.items() if k != drop}
    prov, gaps = irradiance_traceability(acq)
    assert prov is None
    assert drop in gaps


def test_an_empty_string_counts_as_missing():
    """An intake field the operator tabbed past is not a recorded instrument."""
    prov, gaps = irradiance_traceability({**FULL, "irradiance_cal_cert_id": "  "})
    assert prov is None and "irradiance_cal_cert_id" in gaps


def test_a_stale_calibration_is_stated_not_silently_accepted():
    prov, gaps = irradiance_traceability(
        {**FULL, "irradiance_cal_date": "2022-01-01"}, "2026-07-31")
    assert gaps == [] and "OVER" in prov and "YEARS OLD" in prov


def test_a_fresh_calibration_carries_no_warning():
    prov, _ = irradiance_traceability(FULL, "2026-07-31")
    assert "OVER" not in prov and "UNKNOWN" not in prov


def test_an_unparseable_date_is_UNKNOWN_not_FRESH():
    """⚠️ None is not False. An unreadable calibration date is not a recent
    one, and the qualifier must not be silently omitted."""
    prov, gaps = irradiance_traceability(
        {**FULL, "irradiance_cal_date": "soon"}, "2026-07-31")
    assert gaps == [] and "UNKNOWN" in prov


def test_the_provenance_string_is_ascii():
    """It flows into XLSX, CSV and PDF as well as HTML. An emoji that renders
    in one and mojibakes in another is worse than caps."""
    for acq, fd in ((FULL, "2026-07-31"),
                    ({**FULL, "irradiance_cal_date": "2022-01-01"}, "2026-07-31"),
                    ({**FULL, "irradiance_cal_date": "soon"}, "2026-07-31")):
        prov, _ = irradiance_traceability(acq, fd)
        prov.encode("ascii")


def test_the_interval_is_the_manufacturer_figure_not_invented():
    """Apogee recommend 2 years for the MP-100 class; IEC TS 62446-3 requires
    ±5% and is silent on interval, so the manufacturer's figure binds."""
    assert IRRADIANCE_CAL_INTERVAL_DAYS == 730


def test_the_report_row_says_when_the_instrument_is_unrecorded():
    """The conditions table must not print a traceable and an untraceable
    reading identically."""
    import ast as _ast
    import importlib
    import inspect
    mod = importlib.import_module("tnv.report")
    src = inspect.getsource(mod)
    assert "instrument not recorded" in src


def test_the_acquisition_check_flags_a_reading_with_no_instrument():
    from tnv.acquisition_check import check_acquisition
    cfg = {"acquisition": {"irradiance_w_per_m2": 981.6, "rh_percent": 25.0,
                           "pressure_hpa": 1013.0, "emissivity": 0.88,
                           "reflected_temp_c": 33.9, "wind_avg_m_per_s": 3.5,
                           "distance_to_target_m": 30.0,
                           "ambient_c_takeoff": 35.0}}
    fields = {f.field for f in check_acquisition(cfg)}
    assert "irradiance_traceability" in fields


def test_no_reading_no_traceability_complaint():
    """Do not nag about the instrument on a site that recorded no irradiance at
    all — the missing READING is the finding there, and it is already made."""
    from tnv.acquisition_check import check_acquisition
    cfg = {"acquisition": {"rh_percent": 25.0, "pressure_hpa": 1013.0,
                           "emissivity": 0.88, "reflected_temp_c": 33.9,
                           "wind_avg_m_per_s": 3.5, "ambient_c_takeoff": 35.0,
                           "distance_to_target_m": 30.0}}
    fields = {f.field for f in check_acquisition(cfg)}
    assert "irradiance_traceability" not in fields
