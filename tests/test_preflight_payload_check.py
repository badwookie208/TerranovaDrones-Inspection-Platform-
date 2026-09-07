"""The mission file knew the payload would not capture thermal.

`payload_image_format` has been parsed out of the flown KMZ into
`DjiMissionTemplate` since the mission-template work landed, and until
2026-09-06 it was read NOWHERE in the repo — not by `_detect_mismatches`, not
by anything else (grep: zero consumers outside the parse).

⛔ That is the December 2025 Permian substation flight. 220 `_V.JPG` frames,
ZERO `_T.JPG` — the payload was never set to record thermal, and nobody
noticed until the card was on a desk. The sortie was wasted, on a site that
then went under construction. The mission file said so the whole time.

The paper pre-flight form already marks this "STOP IF NO", so the check
existed as a human step and only ever as a human step.
"""
from __future__ import annotations

import pytest

from tnv.preflight import _declares_thermal, _detect_mismatches


class Mission:
    """Minimal stand-in for DjiMissionTemplate."""

    def __init__(self, image_format="", available=True):
        self.available = available
        self.payload_image_format = image_format
        self.altitude_m_agl = None
        self.gimbal_pitch_deg = None


# --------------------------------------------------------------------------
# Token detection
# --------------------------------------------------------------------------

@pytest.mark.parametrize("fmt", ["ir", "wide,ir", "wide,zoom,ir", "infrared",
                                 "WIDE,IR", "wide;ir", " wide , ir "])
def test_formats_that_DO_capture_thermal(fmt):
    assert _declares_thermal(fmt.lower()) is True


@pytest.mark.parametrize("fmt", ["wide", "zoom", "wide,zoom", "visible", ""])
def test_formats_that_DO_NOT_capture_thermal(fmt):
    assert _declares_thermal(fmt.lower()) is False


def test_matching_is_on_TOKENS_not_substrings():
    """A substring match could read a visible-only format as thermal —
    the direction that lets the December failure through again."""
    # "wide" contains no thermal token; a naive `"ir" in fmt` would also be
    # False here, but these guard the general rule.
    assert _declares_thermal("wideir") is False
    assert _declares_thermal("zoomir") is False


# --------------------------------------------------------------------------
# The finding
# --------------------------------------------------------------------------

def test_a_visible_only_mission_is_FLAGGED():
    out = _detect_mismatches({}, Mission("wide,zoom"))
    assert any("payload mismatch" in m for m in out)
    assert any("visible frames only" in m for m in out)


def test_the_finding_names_the_declared_format():
    """The operator has to be able to see WHAT the mission says."""
    out = _detect_mismatches({}, Mission("wide,zoom"))
    assert any("wide,zoom" in m for m in out)


def test_a_thermal_mission_is_NOT_flagged():
    assert _detect_mismatches({}, Mission("wide,ir")) == ()


def test_an_EMPTY_format_is_not_flagged():
    """Silence is not "visible only".

    An empty string means the KMZ did not declare a format. Inventing a
    finding from an absent value is the failure this file guards against
    elsewhere — and it would fire on every mission whose template predates
    the field.
    """
    assert _detect_mismatches({}, Mission("")) == ()


def test_nothing_fires_when_no_mission_is_available():
    """A hand-flown sortie has no KMZ to check."""
    assert _detect_mismatches({}, Mission("wide,zoom", available=False)) == ()


def test_the_payload_finding_is_independent_of_the_other_two():
    """Altitude and pitch are None here, so only the payload can fire."""
    out = _detect_mismatches({"flight": {}}, Mission("wide"))
    assert len(out) == 1
    assert "payload" in out[0]
