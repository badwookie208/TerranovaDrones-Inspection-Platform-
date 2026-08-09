"""The equipment table describes the aircraft from data, not from a code ladder.

🔴 WHAT THIS REPLACES. `render_html` mapped the free-text `[flight].aircraft`
string to payload / thermal sensor / thermal resolution with a hardcoded
`if/elif` ladder. Two consequences:

  1. Adding a drone meant editing Python — even though an operator can already
     add an airframe from the GUI (the G7 aircraft catalog). The catalog knew
     about the aircraft and the report could not describe it.
  2. The ladder handled M3T and M400 only. `MODELS` also contains M30T, XT2 and
     H20T, and every one of them rendered "Not specified" for payload, thermal
     sensor AND thermal resolution — three blank cells in a customer-facing
     equipment table for hardware the platform fully supports.

🔑 THE FIX MUST NOT INVENT SPECIFICATIONS. A model `config/aircraft_models.toml`
does not describe still renders "Not specified" for the sensor fields. Moving
the strings out of code is the goal; describing unknown hardware would be the
same fabrication family this arc came out of (#590, #591).

⚠️ AND IT MUST NOT REGRESS EXISTING SITES. `[flight].aircraft` is operator-typed
free text, and the old ladder matched loosely (`startswith` / `in`). An
exact-key lookup alone would turn "DJI M3T" from a described aircraft into three
blank cells. `test_the_real_sites_render_identically` is the guard.
"""
from __future__ import annotations

import tomllib

import pytest

from tnv.report import (
    _load_aircraft_models,
    find_repo_root,
    resolve_aircraft_specs,
)

_REPO = find_repo_root()
_MODELS = _load_aircraft_models(_REPO)


def _old_ladder(aircraft: str) -> tuple[str, str, str]:
    """The pre-change behaviour, verbatim, as the comparison reference.

    Kept in the test rather than the source so a future edit to the real
    resolver cannot silently redefine what "unchanged" means."""
    if aircraft.upper().startswith("M3T"):
        return ("DJI M3T integrated (Wide + Infrared 640x512)",
                "Uncooled microbolometer", "640 x 512")
    if "M400" in aircraft.upper():
        return ("DJI H30T (RGB + Telephoto + Infrared)",
                "Uncooled microbolometer (H30T)", "1280 x 1024")
    return (aircraft or "Not specified", "Not specified", "Not specified")


# --------------------------------------------------------------------------- #
# ⚠️ No regression on anything already shipped                                 #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("site_dir", [
    "sites/permian-demo-block-a-2026-05-18",
    "sites/acme-energy-permian-block-7-2026-06-15",
])
def test_the_real_sites_render_identically(site_dir):
    """Every site in the repo must produce byte-identical equipment strings.
    A deliverable that has already been sent to a customer must not change
    because the lookup moved."""
    cfg = tomllib.loads((_REPO / site_dir / "site.toml").read_text(encoding="utf-8"))
    aircraft = cfg["flight"].get("aircraft", "")
    assert resolve_aircraft_specs(aircraft, _MODELS) == _old_ladder(aircraft)


@pytest.mark.parametrize("aircraft", ["M3T", "M400+H30T", "", "Other", "Skydio X10"])
def test_the_cases_the_ladder_already_handled_are_unchanged(aircraft):
    assert resolve_aircraft_specs(aircraft, _MODELS) == _old_ladder(aircraft)


# --------------------------------------------------------------------------- #
# ⭐ The models the ladder silently could not describe                          #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("aircraft", ["M30T", "XT2", "H20T"])
def test_supported_models_are_no_longer_three_blank_cells(aircraft):
    """🔴 THE DEFECT. All three are in `MODELS`, all three were "Not specified"
    for payload, sensor AND resolution."""
    payload, sensor, resolution = resolve_aircraft_specs(aircraft, _MODELS)
    assert payload != "Not specified"
    assert sensor != "Not specified"
    assert resolution != "Not specified"
    assert _old_ladder(aircraft)[1] == "Not specified", (
        "this model was already described before the change — the test is "
        "asserting an improvement that did not happen"
    )


def test_free_text_still_matches_loosely():
    """The old ladder matched "DJI M3T" nowhere (it does not START with M3T) but
    matched "M400 + H30T" via `in`. Loose matching keeps operator free text
    working; an exact-key lookup would have quietly blanked it."""
    assert resolve_aircraft_specs("DJI M3T", _MODELS)[2] == "640 x 512"
    assert resolve_aircraft_specs("M400 + H30T", _MODELS)[2] == "1280 x 1024"


# --------------------------------------------------------------------------- #
# 🔑 It must not describe hardware it does not know                            #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("aircraft", ["Skydio X10", "Other", "Autel EVO II", "??"])
def test_unknown_hardware_claims_nothing_about_its_sensor(aircraft):
    """Moving strings out of code must not become licence to invent them. An
    unknown airframe echoes what the operator typed and says nothing further."""
    payload, sensor, resolution = resolve_aircraft_specs(aircraft, _MODELS)
    assert payload == aircraft
    assert sensor == "Not specified"
    assert resolution == "Not specified"


def test_an_empty_aircraft_says_nothing_at_all():
    assert resolve_aircraft_specs("", _MODELS) == (
        "Not specified", "Not specified", "Not specified"
    )


def test_a_missing_config_degrades_to_not_specified_rather_than_raising():
    """Running outside a checked-out repo must not crash report generation."""
    assert resolve_aircraft_specs("M3T", {}) == (
        "M3T", "Not specified", "Not specified"
    )


# --------------------------------------------------------------------------- #
# The catalog and the model list must not drift apart                          #
# --------------------------------------------------------------------------- #


def test_every_described_model_is_a_real_model():
    """🔑 The config could name a model `MODELS` does not have — a spec for
    hardware the catalog cannot record, which would never be reachable."""
    from tnv.aircraft_profiles import MODELS

    unknown = sorted(set(_MODELS) - set(MODELS))
    assert not unknown, f"aircraft_models.toml describes non-models: {unknown}"


def test_the_models_left_undescribed_are_deliberate():
    """The inverse direction is NOT an error — "Other" names no hardware, so
    there is nothing truthful to say about it. This records which models are
    intentionally absent, so a NEW one going undescribed is visible rather than
    quietly rendering blank."""
    from tnv.aircraft_profiles import MODELS

    assert sorted(set(MODELS) - set(_MODELS)) == ["Other"]
