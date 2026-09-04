"""The GUI asked for a measurement it gave the operator no way to record.

🔴 The camera has carried a `sensor_calibration_id` + `calibration_date_utc`
pair since the beginning. The instrument that measures IRRADIANCE had none,
anywhere — and a number without an instrument is not a measurement, which is
the whole of `tnv.irradiance.irradiance_traceability`.

#791 added the three fields to `site.toml` and taught `check_acquisition` to
report their absence. But only the CLI wizard (`tnv/wizard/preflight.py`) could
write them: `IntakeDraft` had no such fields and the acquisition panel had no
such boxes. So every GUI-created site produced a warning the operator could not
answer, and `test_a_fully_filled_draft_including_sun_elevation_is_silent` — the
test whose docstring says "or the check becomes noise and gets clicked through"
— had been RED since #791 shipped, in a suite that runs separately from the
main one.

⚠️ The failure mode these tests exist for is the #555 shape: a field the
GUI collects that never reaches the file the pipeline reads
(`irradiance_readings` written, `irradiance_w_per_m2` read). Collected-and-
dropped looks exactly like never-collected from the operator's side, and the
warning it silences is a conformance claim.
"""
from __future__ import annotations

from pathlib import Path

from terranova_operator.screens.intake_panels.acquisition import (
    AcquisitionPanel,
)
from terranova_operator.services.intake_draft import (
    IntakeDraft,
    _draft_to_toml_dict,
    _toml_dict_to_draft,
    preview_site_toml,
)

_TRIPLE = {
    "irradiance_instrument": "Apogee MP-100",
    "irradiance_cal_cert_id": "MP100-88213",
    "irradiance_cal_date": "2025-06-01",
}


def _draft(**over) -> IntakeDraft:
    return IntakeDraft(short_id="pyr-2026-09-04", customer_slug="acme",
                       site_name="Pyranometer Site", capacity_mw=50.0,
                       pilot="O. Operator", flight_date="2026-09-04", **over)


def test_the_pyranometer_reaches_site_toml(tmp_path: Path):
    """Collected-and-dropped is the failure this pins. The keys must land in
    `[acquisition]` under the exact names `tnv.irradiance` reads."""
    acq = preview_site_toml(tmp_path, _draft(**_TRIPLE))["acquisition"]
    for key, value in _TRIPLE.items():
        assert acq.get(key) == value, f"{key} did not reach site.toml"


def test_an_unrecorded_pyranometer_leaves_the_keys_ABSENT(tmp_path: Path):
    """⚠️ Absent, not empty — the same terms the camera's pair is written on.

    `irradiance_traceability` refuses on both, so nothing downstream changes.
    What changes is the conversation: a key that is absent reads as "never
    asked", an empty one reads as "asked and skipped", and only one of those is
    a reason to go back to the operator.
    """
    acq = preview_site_toml(tmp_path, _draft())["acquisition"]
    for key in _TRIPLE:
        assert key not in acq, f"{key} was written blank"


def test_the_pyranometer_survives_a_draft_save_and_reload():
    """A draft is saved and reopened between the field and the office. A field
    that does not round-trip is silently lost at exactly the moment the
    operator stops being able to see it."""
    back = _toml_dict_to_draft(_draft_to_toml_dict(_draft(**_TRIPLE)),
                               "pyr-2026-09-04")
    assert back.irradiance_instrument == _TRIPLE["irradiance_instrument"]
    assert back.irradiance_cal_cert_id == _TRIPLE["irradiance_cal_cert_id"]
    assert back.irradiance_cal_date == _TRIPLE["irradiance_cal_date"]


def test_the_panel_shows_the_fields_and_collects_what_is_typed(qtbot):
    """🔴 THE HALF THAT MAKES THE REST WORTH ANYTHING. The dataclass and
    the writer can both be correct while the operator still has nowhere to
    type — which is precisely the state #791 left this in."""
    panel = AcquisitionPanel()
    qtbot.addWidget(panel)

    panel.populate_from_draft(_draft(**_TRIPLE))
    assert panel._irr_instrument_edit.text() == _TRIPLE["irradiance_instrument"]
    assert panel._irr_cert_edit.text() == _TRIPLE["irradiance_cal_cert_id"]
    assert panel._irr_cal_date_edit.text() == _TRIPLE["irradiance_cal_date"]

    panel._irr_instrument_edit.setText("Kipp & Zonen SMP10")
    panel._irr_cert_edit.setText("SMP10-4471")
    panel._irr_cal_date_edit.setText("2026-02-14")
    out = _draft()
    panel.apply_to_draft(out)
    assert out.irradiance_instrument == "Kipp & Zonen SMP10"
    assert out.irradiance_cal_cert_id == "SMP10-4471"
    assert out.irradiance_cal_date == "2026-02-14"


def test_a_GUI_draft_with_the_pyranometer_recorded_passes_the_intake_check(
        tmp_path: Path):
    """The end the whole change exists for: the operator can now answer the
    warning, and answering it makes the warning stop."""
    from tnv.acquisition_check import check_acquisition

    payload = preview_site_toml(tmp_path, _draft(**_TRIPLE))
    payload["acquisition"]["irradiance_w_per_m2"] = 982.0
    payload.setdefault("flight", {})["date"] = "2026-09-04"
    findings = [f for f in check_acquisition(payload) if "irradiance" in f.field]
    assert not findings, [(f.field, f.message) for f in findings]


def test_a_GUI_draft_WITHOUT_it_still_fails_the_intake_check(tmp_path: Path):
    """The control. If the check stopped firing, the test above would pass for
    the wrong reason and this change would be cosmetic."""
    from tnv.acquisition_check import check_acquisition

    payload = preview_site_toml(tmp_path, _draft())
    payload["acquisition"]["irradiance_w_per_m2"] = 982.0
    findings = [f for f in check_acquisition(payload) if "irradiance" in f.field]
    assert findings, "the intake check no longer asks for the instrument"


def test_an_EXPIRED_pyranometer_certificate_is_caught_at_intake(tmp_path: Path):
    """⚠️ Fully recorded is not in date, and the moment to notice is BEFORE
    the flight. `irradiance_traceability` returns no gaps for a stale
    calibration — it encodes the age in its provenance string — so a caller
    branching on gaps alone reads an expired certificate as fully traceable."""
    from tnv.acquisition_check import check_acquisition

    payload = preview_site_toml(
        tmp_path, _draft(**{**_TRIPLE, "irradiance_cal_date": "2018-01-01"}))
    payload["acquisition"]["irradiance_w_per_m2"] = 982.0
    payload.setdefault("flight", {})["date"] = "2026-09-04"
    findings = [f for f in check_acquisition(payload) if "irradiance" in f.field]
    assert findings, "an 8-year-expired certificate passed intake"
    assert any("calibration is past its interval" in f.message for f in findings)
