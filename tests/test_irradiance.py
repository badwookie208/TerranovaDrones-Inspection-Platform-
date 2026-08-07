"""The operator's pyranometer reading reaches the pipeline.

`[acquisition].irradiance_readings` is collected by the intake GUI and the field-tablet
server and written to site.toml. Nothing outside those surfaces read it: detect and
report read `irradiance_w_per_m2`, a scalar the GUI never writes. A measurement taken
in the field landed in the config and stopped there — and since the IEC §6.2 check
fails CLOSED on a missing irradiance, the symptom was the gate refusing a flight whose
irradiance HAD been measured.

Two shapes exist in real files (GUI tables and hand-written bare numbers) and both are
pinned here, because a resolver that handles only the one it was written against would
reproduce the original failure on half the corpus.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tnv.irradiance import resolve_irradiance_w_per_m2


# --------------------------------------------------------------------------- #
# The shapes that exist on disk                                               #
# --------------------------------------------------------------------------- #


def test_the_shape_the_intake_gui_writes():
    """🔴 THE BUG. `intake_draft._acquisition_block` writes exactly this, and only
    this — every GUI-created site had its irradiance stranded."""
    acq = {"irradiance_readings": [{"time": "13:05", "w_per_m2": 1012}]}

    value, provenance = resolve_irradiance_w_per_m2(acq)

    assert value == 1012.0
    assert provenance == "derived_from_readings_min"


def test_the_bare_number_shape_hand_written_files_carry():
    """Block 072 on disk: `irradiance_readings = [1012.0]`. A resolver written only
    against the GUI's table shape would drop it."""
    value, provenance = resolve_irradiance_w_per_m2({"irradiance_readings": [1012.0]})

    assert value == 1012.0
    assert provenance == "derived_from_readings_min"


def test_mixed_shapes_in_one_list_all_count():
    acq = {"irradiance_readings": [900, {"time": "13:30", "w_per_m2": 1012}, 950.5]}

    assert resolve_irradiance_w_per_m2(acq)[0] == 900.0


# --------------------------------------------------------------------------- #
# Which reading becomes the scalar                                            #
# --------------------------------------------------------------------------- #


def test_the_minimum_is_used_not_the_mean():
    """🔴 IEC §6.2 states irradiance as a FLOOR, so the flight is governed by its
    worst moment. A mean (883) would clear the 600 W/m² hard floor on the strength of
    the good minutes while the flight actually dipped to 400."""
    acq = {"irradiance_readings": [
        {"time": "13:00", "w_per_m2": 1050},
        {"time": "13:20", "w_per_m2": 400},
        {"time": "13:40", "w_per_m2": 1200},
    ]}

    value, _ = resolve_irradiance_w_per_m2(acq)

    assert value == 400.0, "the flight dipped below the IEC floor and must say so"
    assert value != pytest.approx(883.33, abs=1.0), "a mean would hide the dip"


# --------------------------------------------------------------------------- #
# Precedence — a derived value never overwrites a recorded one                 #
# --------------------------------------------------------------------------- #


def test_an_explicit_scalar_wins_over_the_readings():
    """🔴 Block 072 sets BOTH deliberately: its 1012 was measured once and carried
    across the day's three flights, a judgement the readings list cannot express.
    Overwriting it would degrade a good measurement while wearing the authority of
    'derived from the operator's own log'."""
    acq = {"irradiance_readings": [{"time": "13:05", "w_per_m2": 400}],
           "irradiance_w_per_m2": 1012.0}

    value, provenance = resolve_irradiance_w_per_m2(acq)

    assert value == 1012.0
    assert provenance == "recorded"


def test_a_scalar_alone_is_unchanged():
    assert resolve_irradiance_w_per_m2({"irradiance_w_per_m2": 750.0}) == (
        750.0, "recorded")


# --------------------------------------------------------------------------- #
# Absent stays absent                                                          #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("acq", [
    {},
    {"irradiance_readings": []},
    {"irradiance_readings": None},
    {"irradiance_readings": "1012"},                    # not a list
    {"irradiance_readings": [{"time": "13:05"}]},       # entry with no value
    {"irradiance_readings": [None, "x", {}]},           # nothing parseable
])
def test_nothing_recorded_resolves_to_nothing(acq):
    """🔴 A missing irradiance fails the IEC check CLOSED, and that is CORRECT.
    Inventing a default here would convert a compliance stop into a silently
    non-compliant report."""
    assert resolve_irradiance_w_per_m2(acq) == (None, None)


def test_booleans_are_not_readings():
    """`True` is an int subclass; 1.0 W/m² is not a pyranometer reading."""
    assert resolve_irradiance_w_per_m2({"irradiance_readings": [True, False]}) == (
        None, None)
    assert resolve_irradiance_w_per_m2({"irradiance_w_per_m2": True})[0] is None


def test_a_malformed_entry_does_not_sink_the_good_ones():
    acq = {"irradiance_readings": [{"time": "13:05", "w_per_m2": 1012}, "junk", None]}

    assert resolve_irradiance_w_per_m2(acq)[0] == 1012.0


def test_a_non_dict_acquisition_block_is_survivable():
    assert resolve_irradiance_w_per_m2(None) == (None, None)


# --------------------------------------------------------------------------- #
# It reaches the CONSUMERS — the point of the change                           #
# --------------------------------------------------------------------------- #
#
# The resolver being correct is not the fix. The original bug was a correct value
# that never arrived, so these assert arrival at each of the two places that read it.


def test_detect_builds_ambient_from_the_readings_log(tmp_path):
    """🔴 `_build_ambient` read the scalar only, so a GUI-created site handed the
    radiometry `irradiance=None` while its pyranometer log sat in the same table."""
    from tnv.detect import _build_ambient

    cfg = {"acquisition": {"ambient_c_takeoff": 33.9,
                           "irradiance_readings": [{"time": "13:05",
                                                    "w_per_m2": 1012}]}}

    ambient = _build_ambient(cfg, {})

    assert ambient.irradiance_w_per_m2 == 1012.0, (
        "the measurement never reached SolarAmbient — the exact original failure"
    )


def test_the_iec_conditions_table_stops_reporting_a_measured_flight_as_zero(tmp_path):
    """🔴 The customer-visible half. The report printed '0 W/m^2' and a FAILED row
    for flights whose irradiance had been measured — an IEC non-conformance asserted
    in a deliverable, on a flight that conformed."""
    from tnv.report import _build_conditions_table

    site_cfg = {"acquisition": {"irradiance_readings": [{"time": "13:05",
                                                         "w_per_m2": 1012}]}}

    rows = _build_conditions_table(site_cfg, Path("."))
    irr_row = next(r for r in rows if "Irradiance" in r["parameter"])

    assert "1012" in irr_row["measured"]
    assert irr_row["passed"] is True


def test_the_conditions_table_still_fails_when_nothing_was_recorded():
    """Absent must keep failing: the row is how a reader learns it was not measured."""
    from tnv.report import _build_conditions_table

    rows = _build_conditions_table({"acquisition": {}}, Path("."))
    irr_row = next(r for r in rows if "Irradiance" in r["parameter"])

    assert "0 W/m^2" in irr_row["measured"]
    assert irr_row["passed"] is False
