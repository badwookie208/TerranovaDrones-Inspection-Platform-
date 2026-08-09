"""The RTK setup survives the intake round trip without changing meaning (β3b).

🔑 THIS IS WHERE THE PREFILL MEETS THE FLIGHT RECORD. β1's catalog offers a
`typical_antenna_height_m` so the operator does not retype a familiar number.
These tests exist so that number cannot become the flight's MEASURED height by
travelling through the draft.

The failure mode has happened three times in a week — a value presented as
measured that nobody measured (#571 fabricated sun elevation; #590/#591 a config
constant printed in a column headed *measured*) — and once as a stranded key
(#555: written under `irradiance_readings`, read under `irradiance_w_per_m2`, so
the IEC gate refused flights whose irradiance HAD been measured).

⚠️ The round trip is the test, not the write. A field that saves correctly and
reloads as something else is the #555 shape, and only a load-edit-save cycle
shows it.
"""
from __future__ import annotations

import pytest

from terranova_operator.services.intake_draft import (
    IntakeDraft,
    _apply_draft_to_site_dict,
    _draft_to_toml_dict,
    _site_shape_to_draft_shape,
    _toml_dict_to_draft,
)
from tnv.rtk_setup import SOURCE_LOCAL_BASE, SOURCE_NTRIP, load_rtk_setup


def _draft(**kw) -> IntakeDraft:
    return IntakeDraft(short_id="dryrun", **kw)


def _site(draft: IntakeDraft) -> dict:
    """The site.toml document promote_to_site_toml would write."""
    return _apply_draft_to_site_dict({}, draft)


def _draft_round_trip(draft: IntakeDraft) -> IntakeDraft:
    """Autosave path: draft -> .intake-draft.toml -> draft."""
    return _toml_dict_to_draft(_draft_to_toml_dict(draft), draft.short_id)


def _site_round_trip(draft: IntakeDraft) -> IntakeDraft:
    """Submit-then-reopen path: draft -> site.toml -> draft.

    ⚠️ THE TWO FILES ARE DIFFERENT SHAPES. Testing only the draft round trip
    would miss a key that reaches the autosave file and never the deliverable —
    which is the half that matters.
    """
    return _toml_dict_to_draft(
        _site_shape_to_draft_shape(_site(draft), draft.short_id), draft.short_id
    )


# --------------------------------------------------------------------------- #
# Nothing captured must stay nothing                                           #
# --------------------------------------------------------------------------- #


def test_no_rtk_data_writes_no_table_at_all():
    """🔑 An empty [rtk_setup] would assert "RTK was used, everything
    unrecorded". A non-RTK flight declares itself through [rtk_gate] instead."""
    shape = _site(_draft())
    assert "rtk_setup" not in shape


def test_a_bare_confirmation_tick_does_not_create_a_record():
    """⚠️ A confirmation of nothing describes nothing. Writing the table for it
    would turn an empty record into an apparent RTK claim."""
    shape = _site(_draft(rtk_antenna_height_confirmed=True))
    assert "rtk_setup" not in shape


def test_an_absent_setup_reads_back_as_absent():
    assert load_rtk_setup(_site(_draft())) is None


# --------------------------------------------------------------------------- #
# ⭐ The height must not gain or lose meaning in transit                        #
# --------------------------------------------------------------------------- #


def test_a_missing_height_survives_the_round_trip_as_missing():
    """🔴 THE #571 SHAPE. If this returned 0.0, a flight where nobody measured
    the antenna would claim it sat at its own ground point."""
    out = _draft_round_trip(_draft(rtk_correction_source=SOURCE_LOCAL_BASE))
    assert out.rtk_antenna_height_m is None


def test_a_measured_height_survives_intact():
    out = _draft_round_trip(_draft(
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_antenna_height_m=1.842,
        rtk_antenna_height_confirmed=True,
    ))
    assert out.rtk_antenna_height_m == pytest.approx(1.842)
    assert out.rtk_antenna_height_confirmed is True


def test_the_height_key_is_absent_not_null_when_unmeasured():
    """tomli_w cannot serialise None, so the key must simply not be written —
    otherwise the save crashes on a perfectly ordinary flight."""
    shape = _site(_draft(rtk_basestation_serial="BS-1"))
    assert "antenna_height_m" not in shape["rtk_setup"]


# --------------------------------------------------------------------------- #
# ⭐ Confirmation is the load-bearing field                                     #
# --------------------------------------------------------------------------- #


def test_an_unconfirmed_height_round_trips_as_unconfirmed():
    """⭐ THE POINT. A prefill the operator never affirmed must still be
    unaffirmed after a save and reload — otherwise the reload launders it."""
    out = _draft_round_trip(_draft(
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_basestation_serial="BS-1",
        rtk_antenna_height_m=1.8,
        rtk_antenna_height_confirmed=False,
    ))
    assert out.rtk_antenna_height_confirmed is False
    assert not load_rtk_setup(_site(_draft(
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_basestation_serial="BS-1",
        rtk_antenna_height_m=1.8,
    ))).is_traceable


def test_site_toml_records_an_UNCONFIRMED_height_explicitly():
    """⚠️ THE TWO FILES DIFFER ON PURPOSE, and this pins which is which.

    site.toml writes `antenna_height_confirmed = false` EXPLICITLY — the same
    convention `ground_truth_method` follows: a present-but-negative key makes
    the omission visible in the deliverable's config, rather than leaving a
    reader to wonder whether it was dropped in transit. It fails closed either
    way, because the reader tests `is True`.

    The autosave draft omits it, because that file is internal scratch space
    and nobody audits it.
    """
    shape = _site(_draft(
        rtk_antenna_height_m=1.8, rtk_antenna_height_confirmed=False,
    ))
    assert shape["rtk_setup"]["antenna_height_confirmed"] is False

    draft_doc = _draft_to_toml_dict(_draft(
        rtk_antenna_height_m=1.8, rtk_antenna_height_confirmed=False,
    ))
    assert "antenna_height_confirmed" not in draft_doc["rtk_setup"]


def test_an_explicit_false_still_reads_back_as_unconfirmed():
    """Guards the guard: writing the key explicitly must not make it look
    affirmed on the way back in."""
    from tnv.rtk_setup import load_rtk_setup as _load

    setup = _load(_site(_draft(
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_basestation_serial="BS-1",
        rtk_antenna_height_m=1.8,
        rtk_antenna_height_confirmed=False,
    )))
    assert setup.antenna_height_confirmed is False
    assert not setup.is_traceable


@pytest.mark.parametrize("junk", ["true", 1, "yes", "false", []])
def test_a_truthy_non_boolean_does_not_reload_as_confirmed(junk):
    """⚠️ A hand-edited site.toml could carry anything. Only a real boolean True
    is an affirmation; truthiness would let `"false"` promote a prefill."""
    out = _toml_dict_to_draft(
        {"rtk_setup": {"antenna_height_m": 1.8,
                       "antenna_height_confirmed": junk}},
        "dryrun",
    )
    assert out.rtk_antenna_height_confirmed is False


# --------------------------------------------------------------------------- #
# The reader and the writer agree                                              #
# --------------------------------------------------------------------------- #


def test_a_fully_recorded_local_base_is_traceable_end_to_end():
    """The writer here and the reader in tnv.rtk_setup must agree — two surfaces
    each doing their own .get() under different keys is exactly how the
    pyranometer reading got stranded (#555)."""
    setup = load_rtk_setup(_site(_draft(
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_basestation_serial="BS-1",
        rtk_antenna_height_m=1.842,
        rtk_antenna_height_confirmed=True,
        rtk_survey_method="2h static observation",
    )))
    assert setup is not None
    assert setup.is_traceable
    assert setup.basestation_serial == "BS-1"
    assert setup.antenna_height_m == pytest.approx(1.842)


def test_an_ntrip_flight_round_trips_without_an_antenna():
    setup = load_rtk_setup(_site(_draft(
        rtk_correction_source=SOURCE_NTRIP,
        rtk_survey_method="VRS mountpoint RTCM3-MSM4",
    )))
    assert setup is not None
    assert not setup.uses_local_antenna
    assert setup.is_traceable


def test_every_field_survives_a_full_round_trip():
    """Guards the guard: a field that is written but never read back would make
    every assertion above pass while the operator's entry silently vanished on
    reload."""
    original = _draft(
        rtk_basestation_serial="BS-7",
        rtk_antenna_height_m=2.05,
        rtk_antenna_height_confirmed=True,
        rtk_correction_source=SOURCE_LOCAL_BASE,
        rtk_survey_method="known monument PB-14",
    )
    out = _draft_round_trip(original)
    for field in (
        "rtk_basestation_serial", "rtk_antenna_height_m",
        "rtk_antenna_height_confirmed", "rtk_correction_source",
        "rtk_survey_method",
    ):
        assert getattr(out, field) == getattr(original, field), field


# --------------------------------------------------------------------------- #
# ⚠️ It must not collide with [rtk_gate] or [acquisition]                      #
# --------------------------------------------------------------------------- #


def test_the_setup_lands_in_its_own_table_not_in_acquisition():
    """#555 stranded a reading by writing it under one key and reading it under
    another. tnv.rtk_setup reads [rtk_setup]; the writer must put it there."""
    shape = _site(_draft(rtk_basestation_serial="BS-1"))
    assert "rtk_setup" in shape
    assert not any(k.startswith("rtk_") for k in shape["acquisition"])


def test_an_rtk_gate_bypass_is_not_mistaken_for_a_setup():
    out = _toml_dict_to_draft(
        {"rtk_gate": {"bypass": True, "bypass_reason": "no RTK module"}},
        "dryrun",
    )
    assert out.rtk_basestation_serial == ""
    assert out.rtk_antenna_height_m is None
