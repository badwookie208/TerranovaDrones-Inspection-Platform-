"""Tests for :mod:`tnv.acquisition_check`.

Two disciplines here:

* **Every check must fire on the real case it was built for**, and the block-072
  config is that case — its values are asserted directly rather than paraphrased.
* **Clean configs must produce nothing.** A checker that flags healthy input gets
  ignored, and an ignored checker catches nothing at all. The silence tests matter
  as much as the detection tests.
"""
from __future__ import annotations

import pytest

from tnv.acquisition_check import AcquisitionFinding, check_acquisition


def _cfg(**acq) -> dict:
    return {"acquisition": acq}


def _healthy() -> dict:
    """A config with nothing wrong with it — the baseline for silence tests."""
    return _cfg(
        emissivity=0.88,
        reflected_temp_c=33.9,
        ambient_c_takeoff=33.9,
        rh_percent=25.0,
        pressure_hpa=1013.0,
        wind_avg_m_per_s=2.5,
        wind_gust_m_per_s=4.0,
        irradiance_w_per_m2=1012.0,
        sun_elevation_deg=67.0,
        distance_to_target_m=22.9,
        # A healthy config now RECORDS THE INSTRUMENT, not only the reading.
        # An irradiance number with no device behind it cannot support the IEC
        # TS 62446-3 +/-5% claim, so `check_acquisition` flags it -- and a
        # fixture called "healthy" that omits it would be asserting the gap is
        # acceptable. Added 2026-09-01 with the traceability fields.
        irradiance_instrument="Apogee MP-100",
        irradiance_cal_cert_id="MP100-A-1234",
        irradiance_cal_date="2026-01-15",
    )


def _fields(findings) -> set[str]:
    return {f.field for f in findings}


# --------------------------------------------------------------------------
# Silence on healthy input
# --------------------------------------------------------------------------

def test_healthy_config_produces_no_findings():
    assert check_acquisition(_healthy()) == ()


def test_empty_config_does_not_crash():
    """A site with no [acquisition] block at all reports absences, not an exception."""
    findings = check_acquisition({})
    assert all(f.severity == "warning" for f in findings)


@pytest.mark.parametrize("garbage", [None, "not a dict", 42, []])
def test_non_dict_input_is_tolerated(garbage):
    assert isinstance(check_acquisition(garbage), tuple)


# --------------------------------------------------------------------------
# The placeholder zeros — the block-072 case
# --------------------------------------------------------------------------

def test_zero_humidity_is_an_error():
    findings = check_acquisition(_cfg(rh_percent=0.0))
    rh = [f for f in findings if f.field == "rh_percent"]
    assert len(rh) == 1
    assert rh[0].severity == "error"


def test_zero_pressure_is_an_error():
    findings = check_acquisition(_cfg(pressure_hpa=0.0))
    assert [f.severity for f in findings if f.field == "pressure_hpa"] == ["error"]


def test_impossible_zero_is_reported_once_not_twice():
    """0.0 is both 'impossible zero' and 'out of range'. Report the specific one.

    Double-reporting the same value trains the operator to skim the list.
    """
    findings = check_acquisition(_cfg(rh_percent=0.0, pressure_hpa=0.0))
    assert len([f for f in findings if f.field == "rh_percent"]) == 1
    assert len([f for f in findings if f.field == "pressure_hpa"]) == 1


def test_dead_calm_with_no_gust_is_a_warning_not_an_error():
    """Genuine calm exists, so this must not be an error."""
    findings = check_acquisition(_cfg(wind_avg_m_per_s=0.0))
    wind = [f for f in findings if f.field == "wind_avg_m_per_s"]
    assert any(f.severity == "warning" for f in wind)
    assert not any(f.severity == "error" for f in wind)


def test_zero_wind_with_a_recorded_gust_is_not_flagged():
    """If the gust was measured, the 0.0 average was measured too."""
    cfg = _healthy()
    cfg["acquisition"]["wind_avg_m_per_s"] = 0.0
    cfg["acquisition"]["wind_gust_m_per_s"] = 3.0
    assert "wind_avg_m_per_s" not in _fields(check_acquisition(cfg))


# --------------------------------------------------------------------------
# The Trefl signature
# --------------------------------------------------------------------------

def test_reflected_temp_far_above_ambient_is_an_error():
    """The real incident: 77 °C reflected against 33.9 °C ambient."""
    findings = check_acquisition(_cfg(reflected_temp_c=77.0, ambient_c_takeoff=33.9))
    trefl = [f for f in findings if f.field == "reflected_temp_c"]
    assert trefl and trefl[0].severity == "error"
    assert "6.2" in trefl[0].evidence   # cites what it actually caused


def test_reflected_temp_near_ambient_is_fine():
    assert "reflected_temp_c" not in _fields(
        check_acquisition(_cfg(reflected_temp_c=33.9, ambient_c_takeoff=33.9)))


def test_reflected_temp_below_ambient_is_fine():
    """Sky temperature is routinely BELOW ambient — this must not fire."""
    assert "reflected_temp_c" not in _fields(
        check_acquisition(_cfg(reflected_temp_c=10.0, ambient_c_takeoff=33.9)))


def test_trefl_check_needs_both_values():
    """With no ambient to compare against, don't invent a verdict."""
    assert "reflected_temp_c" not in _fields(check_acquisition(_cfg(reflected_temp_c=77.0)))


# --------------------------------------------------------------------------
# Ranges and emissivity
# --------------------------------------------------------------------------

@pytest.mark.parametrize("field,value", [
    ("rh_percent", 150.0),
    ("pressure_hpa", 200.0),
    ("emissivity", 1.4),
    ("ambient_c_takeoff", 200.0),
    ("distance_to_target_m", 900.0),
])
def test_out_of_range_values_are_errors(field, value):
    findings = check_acquisition(_cfg(**{field: value}))
    assert [f.severity for f in findings if f.field == field] == ["error"]


def test_emissivity_outside_the_pv_band_is_only_a_warning():
    """0.95 is the camera's default and plausible in general — but not PV glass."""
    findings = check_acquisition(_cfg(emissivity=0.97))
    em = [f for f in findings if f.field == "emissivity"]
    assert em and em[0].severity == "warning"


def test_pv_emissivity_is_silent():
    assert "emissivity" not in _fields(check_acquisition(_cfg(emissivity=0.88)))


# --------------------------------------------------------------------------
# Absent IEC fields — unguarded because the gate fails open on three of four
# --------------------------------------------------------------------------

def test_absent_iec_fields_are_reported():
    findings = check_acquisition(_cfg(emissivity=0.88))
    assert {"irradiance_w_per_m2", "wind_avg_m_per_s",
            "wind_gust_m_per_s", "sun_elevation_deg"} <= _fields(findings)


def test_absences_are_warnings_not_errors():
    """Absence is a gap in the record, not a wrong number. Don't inflate it."""
    findings = check_acquisition(_cfg(emissivity=0.88))
    absent = [f for f in findings if "absent" in f.message]
    assert absent and all(f.severity == "warning" for f in absent)


# --------------------------------------------------------------------------
# Distance vs the altitude actually flown
# --------------------------------------------------------------------------

def test_distance_mismatch_is_reported(monkeypatch, tmp_path):
    """block-072: configured 30.6 m, flown 22.9 m."""
    import tnv.acquisition_check as ac
    monkeypatch.setattr(ac, "_flown_altitude_m", lambda *a, **k: 22.9)

    findings = check_acquisition(_cfg(distance_to_target_m=30.6), frames_dir=tmp_path)
    d = [f for f in findings if f.field == "distance_to_target_m"]
    assert d and d[0].severity == "warning"
    assert "22.9" in d[0].message and "30.6" in d[0].message


def test_distance_within_tolerance_is_silent(monkeypatch, tmp_path):
    import tnv.acquisition_check as ac
    monkeypatch.setattr(ac, "_flown_altitude_m", lambda *a, **k: 22.9)
    assert "distance_to_target_m" not in _fields(
        check_acquisition(_cfg(distance_to_target_m=24.0), frames_dir=tmp_path))


def test_distance_check_skipped_without_frames():
    """No frames means no second source. Silence, not a guess."""
    assert "distance_to_target_m" not in _fields(
        check_acquisition(_cfg(distance_to_target_m=30.6)))


def test_altitude_helper_returns_none_on_a_bad_directory(tmp_path):
    """The helper swallows I/O trouble rather than propagating it."""
    import tnv.acquisition_check as ac
    assert ac._flown_altitude_m(tmp_path / "does-not-exist") is None


def test_altitude_helper_returns_none_when_exif_reads_fail(monkeypatch, tmp_path):
    """Frames that exist but cannot be parsed yield no altitude, not an exception."""
    import tnv.acquisition_check as ac
    import thermography.extract.solar.rjpeg as rjpeg

    (tmp_path / "DJI_0001_T.JPG").write_bytes(b"not-a-jpeg")

    def explode(_p):
        raise OSError("truncated")
    monkeypatch.setattr(rjpeg, "read_exif", explode)
    assert ac._flown_altitude_m(tmp_path) is None


def test_unreadable_frames_never_produce_a_finding(tmp_path):
    """A missing SD card must not manufacture a distance complaint."""
    assert "distance_to_target_m" not in _fields(
        check_acquisition(_cfg(distance_to_target_m=30.6),
                          frames_dir=tmp_path / "does-not-exist"))


# --------------------------------------------------------------------------
# Ordering and presentation
# --------------------------------------------------------------------------

def test_errors_sort_before_warnings():
    findings = check_acquisition(_cfg(rh_percent=0.0, emissivity=0.97))
    severities = [f.severity for f in findings]
    assert severities == sorted(severities, key=lambda s: 0 if s == "error" else 1)


def test_finding_str_is_operator_readable():
    f = AcquisitionFinding(field="rh_percent", severity="error",
                           message="0% relative humidity is not a measurement",
                           observed=0.0)
    assert str(f).startswith("[ERROR] rh_percent:")


def test_the_real_block072_config_is_caught():
    """End-to-end on the actual committed values, not a paraphrase of them."""
    cfg = _cfg(
        emissivity=0.88, reflected_temp_c=33.9, ambient_c_takeoff=33.9,
        rh_percent=0.0, pressure_hpa=0.0, wind_avg_m_per_s=0.0,
        distance_to_target_m=30.6,
    )
    findings = check_acquisition(cfg)
    errors = {f.field for f in findings if f.severity == "error"}
    assert errors == {"rh_percent", "pressure_hpa"}
    assert {"irradiance_w_per_m2", "sun_elevation_deg"} <= _fields(findings)


# --------------------------------------------------------------------------
# Ambient drift across the flight — a CONDITIONS signal, not a radiometric one
# --------------------------------------------------------------------------

def test_large_ambient_drift_is_warned():
    findings = check_acquisition(_cfg(ambient_c_takeoff=28.0, ambient_c_landing=36.0))
    d = [f for f in findings if f.field == "ambient_c_landing"]
    assert d and d[0].severity == "warning"
    assert "+8.0 K" in d[0].message


def test_drift_finding_disclaims_radiometric_impact():
    """It must not be mistaken for a temperature-accuracy problem.

    air_temp_c never reaches _invert_dji_radiometric; moving ambient 33.9 -> 41.9
    changes derived temperature by 0.00 C on real frames.
    """
    findings = check_acquisition(_cfg(ambient_c_takeoff=28.0, ambient_c_landing=36.0))
    d = [f for f in findings if f.field == "ambient_c_landing"][0]
    assert "does NOT affect derived temperature" in d.evidence


def test_small_ambient_drift_is_silent():
    """Normal warming over a flight must not fire."""
    assert "ambient_c_landing" not in _fields(
        check_acquisition(_cfg(ambient_c_takeoff=33.9, ambient_c_landing=36.9)))


def test_no_drift_is_silent():
    assert "ambient_c_landing" not in _fields(
        check_acquisition(_cfg(ambient_c_takeoff=33.9, ambient_c_landing=33.9)))


def test_template_zeros_do_not_produce_a_drift_finding():
    """0.0/0.0 is an unfilled template, not a 0 K drift worth reporting."""
    assert "ambient_c_landing" not in _fields(
        check_acquisition(_cfg(ambient_c_takeoff=0.0, ambient_c_landing=0.0)))


def test_drift_needs_both_ends():
    assert "ambient_c_landing" not in _fields(
        check_acquisition(_cfg(ambient_c_takeoff=28.0)))


def test_negative_drift_is_caught_too():
    """Cooling is just as much a conditions change as warming."""
    findings = check_acquisition(_cfg(ambient_c_takeoff=36.0, ambient_c_landing=28.0))
    assert "ambient_c_landing" in _fields(findings)


# --------------------------------------------------------------------------- #
# The CAMERA's own clock (2026-08-22)
#
# The 2026-08-11 flight ran 59 min 40 s fast — a wrong timezone plus drift — and
# nothing surfaced it. It cost nothing only because `tnv.frame_clock` anchors on
# UTCAtExposure rather than the local clock; anyone reconciling clocks by hand
# would have compared frames an hour away from the probe reading.
# --------------------------------------------------------------------------- #

_CLOCK_XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description '
    b'drone-dji:UTCAtExposure="2026-08-11T18:19:50.000000"/>'
    b"</rdf:RDF></x:xmpmeta>"
)


def _frame(dir_path, local: str, name="DJI_0001_T.JPG", xmp=_CLOCK_XMP):
    from PIL import Image

    dir_path.mkdir(parents=True, exist_ok=True)
    p = dir_path / name
    img = Image.new("L", (4, 4))
    exif = img.getexif()
    if local is not None:
        exif[306] = local
    img.save(p, exif=exif)
    if xmp:
        with open(p, "ab") as fh:
            fh.write(xmp)
    return p


def test_a_correct_clock_reports_no_error(tmp_path):
    from tnv.acquisition_check import camera_clock_error_s

    # True local for UTC-5 at 18:19:50Z is 13:19:50.
    _frame(tmp_path / "f", "2026:08:11 13:19:50")
    assert camera_clock_error_s(tmp_path / "f", -5.0) == pytest.approx(0.0, abs=1.0)


def test_the_real_2026_08_11_error_is_measured(tmp_path):
    """The camera read 14:19:30 when true CDT was 13:19:50 — 59m40s fast."""
    from tnv.acquisition_check import camera_clock_error_s

    _frame(tmp_path / "f", "2026:08:11 14:19:30")
    assert camera_clock_error_s(tmp_path / "f", -5.0) == pytest.approx(3580.0, abs=1.0)


def test_unmeasurable_is_None_not_zero(tmp_path):
    """🔴 A camera whose metadata cannot be read is NOT a camera with a correct
    clock, and the two must not render identically."""
    from tnv.acquisition_check import camera_clock_error_s

    _frame(tmp_path / "a", "2026:08:11 13:19:50", xmp=None)   # no UTCAtExposure
    assert camera_clock_error_s(tmp_path / "a", -5.0) is None
    (tmp_path / "b").mkdir()
    assert camera_clock_error_s(tmp_path / "b", -5.0) is None  # no frames at all


def test_check_acquisition_reports_a_wrong_clock(tmp_path):
    from tnv.acquisition_check import check_acquisition

    _frame(tmp_path / "f", "2026:08:11 14:19:30")
    findings = check_acquisition(
        {"acquisition": {"utc_offset_hours": -5.0}}, frames_dir=tmp_path / "f"
    )
    clock = [f for f in findings if f.field == "camera_clock"]
    assert len(clock) == 1
    assert "60 min ahead of" in clock[0].message
    assert clock[0].severity == "warning"


def test_a_correct_clock_produces_no_finding(tmp_path):
    from tnv.acquisition_check import check_acquisition

    _frame(tmp_path / "f", "2026:08:11 13:19:50")
    findings = check_acquisition(
        {"acquisition": {"utc_offset_hours": -5.0}}, frames_dir=tmp_path / "f"
    )
    assert [f for f in findings if f.field == "camera_clock"] == []


def test_silent_when_the_site_has_not_declared_its_zone(tmp_path):
    """A site that has not said what zone it is in cannot have its camera judged
    against one — reporting would be inventing the reference."""
    from tnv.acquisition_check import check_acquisition

    _frame(tmp_path / "f", "2026:08:11 14:19:30")
    findings = check_acquisition({"acquisition": {}}, frames_dir=tmp_path / "f")
    assert [f for f in findings if f.field == "camera_clock"] == []
