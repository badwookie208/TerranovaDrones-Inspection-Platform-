from __future__ import annotations

"""The flight's independent temperature reference, and what it is worth.

WHY THIS EXISTS. The rjpeg extractor is pinned at `-candidate` for a reason
written into the code: the reflected-apparent-temperature input shifts every
absolute °C, so absolute temperatures are "not something to stand behind"
(thermography/extract/solar/rjpeg.py:87-90). What has been missing is anything to
check them AGAINST — there is no independent absolute-temperature measurement
anywhere in this repo. The scene-plausibility check compares the extracted scene
to AMBIENT AIR, which is a sanity bound, not ground truth.

🔑 THE METHOD IS LOAD-BEARING, NOT THE NUMBER. An IR spot thermometer applies the
same emissivity and reflected-temperature assumptions the camera does. Two
instruments sharing an assumption about the same surface agree even when the
assumption is wrong, so an IR reading that matches the extractor is the same
measurement taken twice — and treating it as confirmation would manufacture
confidence in exactly the value under suspicion. These tests pin that the
distinction survives storage, and that an unrecorded method fails CLOSED.
"""

from pathlib import Path

import pytest

from tnv.ground_truth import (
    METHOD_CONTACT,
    METHOD_IR_THERMOMETER,
    GroundTruthReading,
    load_ground_truth,
)

REPO = Path(__file__).resolve().parent.parent


def _acq(**kw) -> dict:
    base = {
        "ground_truth_temp_c": 47.2,
        "ground_truth_target": "row 12, module 8",
        "ground_truth_time_local": "12:40",
        "ground_truth_instrument": "type-K contact probe",
        "ground_truth_method": METHOD_CONTACT,
    }
    base.update(kw)
    return base


# --------------------------------------------------------------------------- #
# Independence                                                                 #
# --------------------------------------------------------------------------- #


def test_a_contact_reading_is_independent():
    """The only one of the two that carries no radiometric assumption — it reads
    the module, not its radiance."""
    assert load_ground_truth(_acq()).is_independent is True


def test_an_ir_gun_reading_is_not_independent():
    """🔴 THE POINT OF THE WHOLE MODULE. Agreement between the camera and an IR
    gun proves nothing about absolute temperature: both applied the same
    emissivity to the same surface."""
    reading = load_ground_truth(_acq(ground_truth_method=METHOD_IR_THERMOMETER))

    assert reading.is_independent is False
    assert "NOT an independent check" in reading.describe()


@pytest.mark.parametrize("method", ["", None, "probe", "thermal camera", 42])
def test_an_unrecorded_method_fails_closed(method):
    """A reading whose provenance nobody wrote down must not be promoted to
    ground truth by omission. Same shape as the reflected-temp provenance flag:
    a value that was ASSUMED must never read as one that was MEASURED."""
    reading = load_ground_truth(_acq(ground_truth_method=method))

    assert reading is not None, "the temperature is still recorded"
    assert reading.is_independent is False
    assert "independence is unproven" in reading.describe()


# --------------------------------------------------------------------------- #
# Absent vs zero                                                               #
# --------------------------------------------------------------------------- #


def test_no_reading_is_none_not_zero():
    assert load_ground_truth({}) is None
    assert load_ground_truth({"ambient_c_takeoff": 33.9}) is None
    assert load_ground_truth(None) is None


def test_zero_celsius_is_a_real_reading():
    """0 °C is a temperature, not a sentinel. Treating it as absent would drop a
    genuine winter measurement; treating absent as 0.0 would invent one."""
    reading = load_ground_truth(_acq(ground_truth_temp_c=0.0))

    assert reading is not None
    assert reading.temp_c == 0.0


@pytest.mark.parametrize("bad", ["47.2", None, True, False, [47.2], {"c": 47.2}])
def test_an_unusable_temperature_is_absent_not_zero(bad):
    """🔑 `True` is in here on purpose: bool is a subclass of int in Python, so a
    naive isinstance check turns `ground_truth_temp_c = true` — a plausible
    hand-edit meaning "yes we took one" — into a 1.0 °C measurement in the
    customer's deliverable."""
    assert load_ground_truth(_acq(ground_truth_temp_c=bad)) is None


def test_the_description_carries_the_provenance():
    """One line, assembled in one place, so every surface says the same thing
    rather than each re-deciding what to show."""
    text = load_ground_truth(_acq()).describe()

    assert "47.2 C" in text
    assert "row 12, module 8" in text
    assert "12:40" in text
    assert "type-K contact probe" in text


# --------------------------------------------------------------------------- #
# What the customer's report says                                              #
# --------------------------------------------------------------------------- #


def _rows(acq: dict) -> list:
    from tnv.report import _build_conditions_table

    return _build_conditions_table({"acquisition": acq}, REPO)


def _reference_row(acq: dict):
    return next((r for r in _rows(acq)
                 if r["parameter"] == "Independent temperature reference"), None)


def test_no_row_when_no_reading_was_taken():
    """IEC TS 62446-3 does not require this measurement, so its absence is not a
    failure and must not print a row that reads like one. Contrast irradiance
    and wind, which the standard DOES require and which print a failed row when
    unmeasured."""
    assert _reference_row({"ambient_c_takeoff": 33.9}) is None
    assert len(_rows({})) == len(_rows(_acq())) - 1


def test_a_contact_reading_passes_and_is_shown():
    row = _reference_row(_acq())

    assert row["passed"] is True
    assert "47.2 C" in row["measured"]
    assert "row 12, module 8" in row["measured"]


def test_an_ir_reading_does_not_pass_and_says_why():
    """🔴 `passed` follows INDEPENDENCE, not agreement — nothing here has
    compared the reading to the imagery. A tick next to "reference reading"
    would tell a reader absolute temperatures were verified, which is precisely
    the claim this platform is not yet entitled to make."""
    row = _reference_row(_acq(ground_truth_method=METHOD_IR_THERMOMETER))

    assert row["passed"] is False
    assert "emissivity" in row["measured"]


def test_the_row_does_not_disturb_the_required_ones():
    """The IEC rows are a compliance surface; adding an optional row after them
    must not change any of them."""
    required = [r for r in _rows({}) if r["parameter"] != "Independent temperature reference"]
    with_reading = [r for r in _rows(_acq())
                    if r["parameter"] != "Independent temperature reference"]

    assert required == with_reading


def test_describe_is_stable_for_a_bare_reading():
    """Only a temperature, nothing else recorded — must still render, and must
    still carry the unproven-independence caveat."""
    text = GroundTruthReading(temp_c=31.0).describe()

    assert text.startswith("31 C")
    assert "independence is unproven" in text
