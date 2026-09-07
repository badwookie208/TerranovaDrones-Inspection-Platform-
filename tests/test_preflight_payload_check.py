"""The mission file knew the payload would not capture thermal.

`payload_image_format` has been parsed out of the flown KMZ into
`DjiMissionTemplate` since the mission-template work landed, and until
2026-09-06 it was read NOWHERE in the repo — grep found zero consumers outside
the parse itself.

⛔ That is the December 2025 Permian substation flight. 220 `_V.JPG` frames,
ZERO `_T.JPG` — the payload was never set to record thermal, and nobody
noticed until the card was on a desk. The sortie was wasted, on a site that
then went under construction. The mission file said so the whole time.

It is a BLOCKING gate reason (owner decision, 2026-09-06), not an
informational mismatch: the paper pre-flight form already marks this
"STOP IF NO", and this is the one failure where proceeding costs a whole
sortie rather than a re-run.
"""
from __future__ import annotations

import pytest

from tnv.preflight import (
    _declares_thermal,
    _detect_mismatches,
    _expects_thermal_capture,
)


class Mission:
    """Minimal stand-in for DjiMissionTemplate."""

    def __init__(self, image_format="", available=True):
        self.available = available
        self.payload_image_format = image_format
        self.altitude_m_agl = None
        self.gimbal_pitch_deg = None


SOLAR = {"identity": {"vertical": "solar"}}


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
    assert _declares_thermal("wideir") is False
    assert _declares_thermal("zoomir") is False


# --------------------------------------------------------------------------
# Which inspections the gate applies to
# --------------------------------------------------------------------------

@pytest.mark.parametrize("cfg", [
    {"identity": {"vertical": "solar"}},
    {"identity": {"vertical": "substation"},
     "substation": {"modality": "thermal_radiometric"}},
    {"substation": {"bay_id": "Bay 4"}},          # structural, no modality
    {"detect": {"source_type": "rjpeg_frame"}},   # structural solar
])
def test_thermal_inspections_are_in_scope(cfg):
    assert _expects_thermal_capture(cfg) is True


@pytest.mark.parametrize("cfg", [
    {"identity": {"vertical": "agriculture"}},    # NDVI / multispectral
    {"identity": {"vertical": "methane"}},        # OGI
    {"identity": {"vertical": "substation"},
     "substation": {"modality": "visual"}},
    {"site": {"name": "X"}},
])
def test_non_thermal_work_is_NOT_blocked(cfg):
    """A gate that refuses flights it should not is how a real gate gets
    switched off."""
    assert _expects_thermal_capture(cfg) is False


# --------------------------------------------------------------------------
# It no longer double-reports as a mismatch
# --------------------------------------------------------------------------

def test_the_payload_finding_is_not_also_an_informational_mismatch():
    """Reported once, as a blocking reason — not twice."""
    out = _detect_mismatches(SOLAR, Mission("wide,zoom"))
    assert not any("payload" in m for m in out)


def test_altitude_and_pitch_mismatches_still_work():
    """Removing the payload case must not disturb the two originals."""
    m = Mission("wide,ir")
    m.altitude_m_agl = 40.0
    out = _detect_mismatches({"flight": {"altitude_m_agl": 25.0}}, m)
    assert any("altitude mismatch" in x for x in out)


# --------------------------------------------------------------------------
# The gate itself, through the real entry point
# --------------------------------------------------------------------------

def _gate(tmp_path, cfg, monkeypatch, mission):
    from tnv import preflight

    monkeypatch.setattr(preflight, "_resolve_mission", lambda *a, **k: mission)
    return preflight.run_preflight_gate(tmp_path, cfg)


def _confirmed(extra=None):
    cfg = {
        "identity": {"vertical": "solar"},
        "pre_flight_gate": {"checklist_completed": True,
                            "confirmed_by": "J. Doe"},
    }
    if extra:
        cfg.update(extra)
    return cfg


def test_a_visible_only_mission_BLOCKS_a_thermal_inspection(tmp_path, monkeypatch):
    res = _gate(tmp_path, _confirmed(), monkeypatch, Mission("wide,zoom"))
    assert res.blocked is True
    assert any("no thermal/IR component" in r for r in res.reasons)


def test_the_reason_names_the_format_and_the_fix(tmp_path, monkeypatch):
    res = _gate(tmp_path, _confirmed(), monkeypatch, Mission("wide,zoom"))
    reason = next(r for r in res.reasons if "thermal/IR" in r)
    assert "wide,zoom" in reason
    assert "DJI Pilot" in reason
    assert "bypass" in reason


def test_a_thermal_mission_does_NOT_block(tmp_path, monkeypatch):
    res = _gate(tmp_path, _confirmed(), monkeypatch, Mission("wide,ir"))
    assert not any("thermal/IR" in r for r in res.reasons)


def test_an_EMPTY_format_does_not_block(tmp_path, monkeypatch):
    """Silence is not "visible only".

    An empty string means the KMZ did not declare a format — refusing on it
    would block every mission whose template predates the field.
    """
    res = _gate(tmp_path, _confirmed(), monkeypatch, Mission(""))
    assert not any("thermal/IR" in r for r in res.reasons)


def test_a_hand_flown_sortie_with_no_KMZ_does_not_block(tmp_path, monkeypatch):
    res = _gate(tmp_path, _confirmed(), monkeypatch,
                Mission("wide,zoom", available=False))
    assert not any("thermal/IR" in r for r in res.reasons)


def test_agriculture_is_not_blocked_by_a_visible_mission(tmp_path, monkeypatch):
    cfg = {"identity": {"vertical": "agriculture"},
           "pre_flight_gate": {"checklist_completed": True,
                               "confirmed_by": "J. Doe"}}
    res = _gate(tmp_path, cfg, monkeypatch, Mission("wide,zoom"))
    assert not any("thermal/IR" in r for r in res.reasons)


def test_a_substation_visible_only_mission_blocks(tmp_path, monkeypatch):
    """The Ohio flight is the reason this exists."""
    cfg = {
        "identity": {"vertical": "substation"},
        "substation": {"modality": "thermal_radiometric"},
        "pre_flight_gate": {"checklist_completed": True,
                            "confirmed_by": "J. Doe"},
    }
    res = _gate(tmp_path, cfg, monkeypatch, Mission("wide"))
    assert res.blocked is True
    assert any("no thermal/IR component" in r for r in res.reasons)
