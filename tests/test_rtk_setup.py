"""The RTK setup a flight used — reading it without inventing it (G8 β3a).

🔑 THIS MODULE IS THE SEAM THE WHOLE ARC WAS SHAPED FOR. The base-station
catalog carries a `typical_antenna_height_m` PREFILL so the operator does not
retype a familiar number. This is where that prefill meets a flight record, and
where it must NOT silently become the flight's measured height.

Three defects in the last week were the same shape — a value presented as
measured that nobody measured: a fabricated 0.0° sun elevation (#571), a config
constant printed in a column headed *measured* (#590), and the same constant
again in the equipment table (#591). The tests below exist so this seam does not
become the fourth.

⚠️ `[rtk_setup]` IS NOT `[rtk_gate]`. The gate records the ABSENCE of RTK (a
bypass, with a reason). This records its PRESENCE and provenance. Merging them
would conflate "we had no RTK and that is fine" with "we had RTK and here is
what produced it".
"""
from __future__ import annotations

import pytest

from tnv.rtk_setup import (
    SOURCE_LOCAL_BASE,
    SOURCE_NTRIP,
    RtkSetup,
    load_rtk_setup,
)


def _cfg(**block):
    return {"rtk_setup": block}


# --------------------------------------------------------------------------- #
# Absent is normal, not an error                                               #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("cfg", [{}, {"rtk_setup": {}}, None, "not a dict", []])
def test_no_block_means_none_not_a_blank_record(cfg):
    """A non-RTK flight declares itself through [rtk_gate]; absence here is a
    normal state. Returning a blank RtkSetup would be a claim that RTK was used
    with everything unrecorded."""
    assert load_rtk_setup(cfg) is None


# --------------------------------------------------------------------------- #
# ⚠️ The height must never be invented                                         #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("raw", [None, "", "n/a", "tall", [], {}])
def test_an_unrecorded_height_is_none_not_zero(raw):
    """🔴 0.0 metres is a REAL height. Coercing an unparseable value to it would
    put a fabricated measurement into the deliverable — #571's exact shape."""
    setup = load_rtk_setup(_cfg(correction_source=SOURCE_LOCAL_BASE,
                                antenna_height_m=raw))
    assert setup.antenna_height_m is None


def test_a_boolean_height_is_not_silently_one_metre():
    """`float(True)` is 1.0 — a plausible antenna height conjured from a typo."""
    setup = load_rtk_setup(_cfg(antenna_height_m=True))
    assert setup.antenna_height_m is None


@pytest.mark.parametrize("raw", [0, 0.0, -1.5])
def test_zero_or_negative_is_treated_as_not_recorded(raw):
    """An antenna cannot sit at or below its own ground point, so these are
    data-entry errors. Treating them as "not recorded" is honest; treating them
    as a measurement is not."""
    setup = load_rtk_setup(_cfg(antenna_height_m=raw))
    assert setup.antenna_height_m is None


def test_a_real_height_survives_intact():
    setup = load_rtk_setup(_cfg(antenna_height_m=1.842))
    assert setup.antenna_height_m == pytest.approx(1.842)


# --------------------------------------------------------------------------- #
# ⭐ Confirmation is what separates a measurement from a prefill               #
# --------------------------------------------------------------------------- #


def test_confirmation_defaults_to_false():
    """🔑 THE DEFAULT MUST BE 'NOT CONFIRMED'. A prefill the operator never
    affirmed is not a measurement, and silence must not be read as assent."""
    setup = load_rtk_setup(_cfg(antenna_height_m=1.8))
    assert setup.antenna_height_confirmed is False


@pytest.mark.parametrize("raw", ["true", 1, "yes", "TRUE", [], "false"])
def test_only_a_real_boolean_true_counts_as_confirmation(raw):
    """⚠️ Truthiness is not confirmation. A stray string like "false" is truthy
    in Python and would otherwise promote an unconfirmed prefill to a measured
    value — the confirmation flag has to mean exactly one thing."""
    setup = load_rtk_setup(_cfg(antenna_height_m=1.8,
                                antenna_height_confirmed=raw))
    assert setup.antenna_height_confirmed is False


def test_an_explicit_true_confirms():
    setup = load_rtk_setup(_cfg(antenna_height_m=1.8,
                                antenna_height_confirmed=True))
    assert setup.antenna_height_confirmed is True


# --------------------------------------------------------------------------- #
# ⭐ Traceability fails closed                                                  #
# --------------------------------------------------------------------------- #


def test_a_fully_recorded_local_base_is_traceable():
    setup = load_rtk_setup(_cfg(
        correction_source=SOURCE_LOCAL_BASE,
        basestation_serial="BS-1",
        antenna_height_m=1.842,
        antenna_height_confirmed=True,
    ))
    assert setup.is_traceable


def test_an_unconfirmed_height_is_NOT_traceable():
    """⭐ THE POINT OF THE WHOLE ARC. Everything recorded, height present — but
    nobody affirmed it for this setup, so it is a catalog prefill wearing a
    measurement's clothes. Not traceable."""
    setup = load_rtk_setup(_cfg(
        correction_source=SOURCE_LOCAL_BASE,
        basestation_serial="BS-1",
        antenna_height_m=1.8,
        antenna_height_confirmed=False,
    ))
    assert not setup.is_traceable


def test_a_local_base_without_a_serial_is_not_traceable():
    """Which physical base station produced the corrections is the question the
    catalog exists to answer."""
    setup = load_rtk_setup(_cfg(
        correction_source=SOURCE_LOCAL_BASE,
        antenna_height_m=1.8, antenna_height_confirmed=True,
    ))
    assert not setup.is_traceable


@pytest.mark.parametrize("source", ["", "unknown", "carrier_pigeon"])
def test_an_unrecorded_or_unknown_source_is_not_traceable(source):
    """🔑 FAILS CLOSED. "We do not know where the corrections came from" must
    not read as "they came from somewhere fine"."""
    setup = load_rtk_setup(_cfg(
        correction_source=source, basestation_serial="BS-1",
        antenna_height_m=1.8, antenna_height_confirmed=True,
    ))
    assert not setup.is_traceable


def test_ntrip_needs_no_antenna_height():
    """There is no local antenna on a network-corrections flight, so a height is
    NOT APPLICABLE rather than merely missing — demanding one would train the
    operator to type a number that means nothing."""
    setup = load_rtk_setup(_cfg(correction_source=SOURCE_NTRIP,
                                survey_method="VRS mountpoint RTCM3-MSM4"))
    assert not setup.uses_local_antenna
    assert setup.is_traceable


def test_ntrip_with_nothing_recorded_is_not_traceable():
    setup = load_rtk_setup(_cfg(correction_source=SOURCE_NTRIP))
    assert not setup.is_traceable


# --------------------------------------------------------------------------- #
# The human-readable line carries its own caveat                               #
# --------------------------------------------------------------------------- #


def test_describe_flags_an_unconfirmed_height_on_the_same_line():
    """🔑 A caveat that lives somewhere else is a caveat that will be separated
    from the number it qualifies — the reflected-temperature lesson."""
    setup = load_rtk_setup(_cfg(
        correction_source=SOURCE_LOCAL_BASE, basestation_serial="BS-1",
        antenna_height_m=1.8, antenna_height_confirmed=False,
    ))
    line = setup.describe()
    assert "1.8 m" in line
    assert "NOT confirmed" in line, line


def test_describe_says_when_the_height_was_never_recorded():
    setup = load_rtk_setup(_cfg(correction_source=SOURCE_LOCAL_BASE,
                                basestation_serial="BS-1"))
    assert "NOT RECORDED" in setup.describe()


def test_describe_on_an_empty_setup_says_so():
    assert "not recorded" in RtkSetup().describe().lower()


def test_a_confirmed_height_carries_no_caveat():
    """Guards the guard: the caveat must appear only when it is warranted, or
    operators learn to ignore it."""
    setup = load_rtk_setup(_cfg(
        correction_source=SOURCE_LOCAL_BASE, basestation_serial="BS-1",
        antenna_height_m=1.842, antenna_height_confirmed=True,
    ))
    line = setup.describe()
    assert "NOT confirmed" not in line
    assert "1.842 m" in line


# --------------------------------------------------------------------------- #
# ⚠️ It must stay distinct from [rtk_gate]                                     #
# --------------------------------------------------------------------------- #


def test_the_rtk_gate_block_is_not_read_as_a_setup():
    """The two blocks answer opposite questions. A flight that declared a
    no-RTK bypass has no setup to report, and must not appear to."""
    assert load_rtk_setup({
        "rtk_gate": {"bypass": True, "bypass_reason": "M3T has no RTK module"},
    }) is None
