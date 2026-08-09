"""The intake's camera vocabulary and the pipeline's must be the same language.

🔴 THE DEFECT, found by driving the real detect path against real frames
(2026-08-09 dry run). `_camera_model_from_exif` normalised EXIF to a canonical
`KNOWN_THERMAL_CAMERAS` code, but the calibration side compared its RAW string
with `!=`. The operator intake writes the friendly label its combo box offers —
"DJI Mavic 3 Thermal (M3T)" — while EXIF reports "M3T", so **every frame of
every GUI-created site emitted a `camera_model_mismatch` quality flag**. Twelve
of twelve frames in the dry run.

⚠️ WHY IT MATTERED EVEN THOUGH IT IS NON-BLOCKING. `camera_model_mismatch` is
not in BLOCKING_FLAGS, so it never stopped a run. It just meant the flag was
permanently on — and a flag that is always on is a flag nobody reads. It would
have masked a genuine calibration-vs-airframe mismatch, which is the entire
reason the check exists.

🔑 THE REGRESSION GUARD THAT MATTERS is
`test_every_intake_choice_resolves_to_a_known_camera`. It binds the GUI's
vocabulary to the pipeline's, so adding a combo entry the pipeline cannot
recognise fails here rather than silently flagging every future flight.
"""
from __future__ import annotations

import pytest

from tnv.ingest import KNOWN_THERMAL_CAMERAS, canonical_camera_model


# --------------------------------------------------------------------------- #
# ⭐ The contract between the intake and the pipeline                          #
# --------------------------------------------------------------------------- #


def test_every_intake_choice_resolves_to_a_known_camera():
    """⭐ THE GUARD. Every string the operator can pick in New Inspection →
    Operator must resolve to a camera the extractor knows. A new combo entry
    that does not fails HERE, rather than by flagging every frame of every
    flight taken with it."""
    from terranova_operator.screens.intake_panels.operator import (
        _AIRCRAFT_CHOICES,
    )

    unresolved = [
        choice for choice in _AIRCRAFT_CHOICES
        if canonical_camera_model(choice) is None
    ]
    assert not unresolved, (
        "these intake choices resolve to no known camera, so every frame of "
        f"every flight using them would be flagged: {unresolved}"
    )


def test_the_intake_default_is_the_case_that_was_broken():
    """The combo's FIRST entry is its default, so it is what an operator who
    never touches the field ships with. That exact string flagged 12/12 frames
    in the dry run."""
    from terranova_operator.screens.intake_panels.operator import (
        _AIRCRAFT_CHOICES,
    )

    assert canonical_camera_model(_AIRCRAFT_CHOICES[0]) == "M3T"


# --------------------------------------------------------------------------- #
# Resolution                                                                   #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("raw, expected", [
    ("M3T", "M3T"),
    ("DJI Mavic 3 Thermal (M3T)", "M3T"),
    ("DJI Matrice 400 + H30T", "H30T"),
    ("DJI Mavic 30T (M30T)", "M30T"),
    ("DJI Matrice 200 + XT2", "XT2"),
    ("DJI Matrice 300 + H20T", "H20T"),
    ("  m3t  ", "M3T"),          # case + whitespace
    ("MAVIC-3T", None),          # not a code; hyphen stripping must not invent one
])
def test_labels_resolve_to_their_code(raw, expected):
    assert canonical_camera_model(raw) == expected


@pytest.mark.parametrize("raw", ["", None, "unknown", "Skydio X10", "Autel EVO II"])
def test_unrecognised_input_resolves_to_none(raw):
    """🔑 None, not a guess. "We do not know what camera this is" must keep
    mismatching — otherwise the fix would silence the real defect the check
    exists to catch."""
    assert canonical_camera_model(raw) is None


def test_m3t_does_not_match_inside_m30t():
    """⚠️ The substring hazard. These two codes differ by one character and a
    naive scan could resolve an M30T flight to M3T — silently attributing a
    flight to the wrong camera, which is worse than the flag it replaced."""
    assert canonical_camera_model("M30T") == "M30T"
    assert canonical_camera_model("DJI Mavic 30T (M30T)") == "M30T"


def test_longest_code_wins():
    """Matching is substring-based, so iteration order decides when one code
    sits inside another. Sorting longest-first makes correctness a property of
    the function rather than of the current list's contents."""
    assert canonical_camera_model("H30T") == "H30T"
    assert canonical_camera_model("H20T") == "H20T"


def test_every_known_code_resolves_to_itself():
    """Round trip: the canonical form of a canonical code is itself."""
    for code in KNOWN_THERMAL_CAMERAS:
        assert canonical_camera_model(code) == code


# --------------------------------------------------------------------------- #
# ⚠️ A genuine mismatch must still be caught                                   #
# --------------------------------------------------------------------------- #


def test_a_real_camera_disagreement_still_resolves_to_different_codes():
    """🔑 THE FIX MUST NOT SILENCE THE CHECK. A site whose calibration names an
    H30T while the EXIF says M3T is exactly what `camera_model_mismatch` is
    for — the calibration record is from a different airframe. Normalising both
    sides must leave that disagreement visible."""
    exif_side = canonical_camera_model("M3T")
    calibration_side = canonical_camera_model("DJI Matrice 400 + H30T")
    assert exif_side != calibration_side
    assert exif_side == "M3T" and calibration_side == "H30T"


def test_an_unrecorded_calibration_still_mismatches_a_real_exif_camera():
    """An empty or unknown calibration string must not become "agrees with
    whatever EXIF said"."""
    assert canonical_camera_model("unknown") != canonical_camera_model("M3T")
    assert canonical_camera_model("") != canonical_camera_model("M3T")


# --------------------------------------------------------------------------- #
# The EXIF reader keeps its old behaviour                                      #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("model, expected", [
    ("M3T", "M3T"),
    ("MAVIC 3T", None),
    ("XT2", "XT2"),
])
def test_exif_reader_still_normalises(model, expected):
    """`_camera_model_from_exif` now delegates to the shared resolver. Its
    contract is unchanged for recognised cameras."""
    from tnv.ingest import _camera_model_from_exif

    got = _camera_model_from_exif({"Image Model": model})
    if expected is None:
        # Unrecognised: falls back to the raw string so the caller's
        # KNOWN_THERMAL_CAMERAS check has something to name in its error,
        # rather than a bare None.
        assert got == model
    else:
        assert got == expected


def test_exif_reader_returns_none_for_a_missing_model():
    from tnv.ingest import _camera_model_from_exif

    assert _camera_model_from_exif({}) is None
