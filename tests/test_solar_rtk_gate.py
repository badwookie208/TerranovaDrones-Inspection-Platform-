"""Tests for the per-site non-RTK acknowledgement (`[rtk_gate]` in site.toml).

Context: the 2026-07-14 Permian M3T flew with NO RTK module — its XMP carries no
`RtkFlag` and `GpsStatus="Normal"` — so `check_rtk` raised the BLOCKING
`rtk_lost` on all 1,973 frames and the entire flight was unprocessable. That
default is right for an RTK-equipped aircraft that loses its fix mid-mission
(the geolocation silently degraded), and wrong for an aircraft that never had
RTK at all, which is a deliberate operator choice.

`[rtk_gate].bypass` expresses that choice. It DOWNGRADES `rtk_lost` to the soft
`rtk_absent_acknowledged` — it never drops it, so the deliverable still says the
coordinates are ~1-3 m GPS rather than centimetre RTK.
"""
from __future__ import annotations

import pytest

from thermography.extract.solar import quality as solar_quality


# --------------------------------------------------------------------------- #
# Flag semantics                                                              #
# --------------------------------------------------------------------------- #


def test_rtk_absent_acknowledged_is_a_known_flag():
    assert "rtk_absent_acknowledged" in solar_quality.QUALITY_FLAGS


def test_rtk_absent_acknowledged_is_not_blocking():
    """The whole point: an acknowledged non-RTK site can still be processed."""
    assert "rtk_absent_acknowledged" not in solar_quality.BLOCKING_FLAGS


def test_rtk_lost_remains_blocking():
    """The default must not soften. An RTK-equipped flight that LOSES its fix
    has silently-degraded geolocation and must still hard-block — that is a
    different fact from never having had RTK."""
    assert "rtk_lost" in solar_quality.BLOCKING_FLAGS


# --------------------------------------------------------------------------- #
# _resolve_rtk_gate — the site.toml projection                                 #
# --------------------------------------------------------------------------- #


def test_resolve_rtk_gate_absent_block_defaults_to_enforcing():
    """No [rtk_gate] in site.toml → gate enforced. Safe default."""
    from tnv.detect import _resolve_rtk_gate

    assert _resolve_rtk_gate({})["bypass"] is False


def test_resolve_rtk_gate_reads_bypass_and_reason():
    from tnv.detect import _resolve_rtk_gate

    out = _resolve_rtk_gate(
        {"rtk_gate": {"bypass": True, "bypass_reason": "M3T has no RTK module"}}
    )
    assert out["bypass"] is True
    assert out["bypass_reason"] == "M3T has no RTK module"


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_resolve_rtk_gate_bypass_without_reason_is_refused(reason):
    """A bypass with no reason is refused. The reason IS the artefact — it is
    what an auditor reads to justify publishing a non-RTK flight's accuracy
    claim. An unexplained bypass is indistinguishable from an accident."""
    from tnv.detect import _resolve_rtk_gate

    cfg = {"rtk_gate": {"bypass": True}}
    if reason is not None:
        cfg["rtk_gate"]["bypass_reason"] = reason
    with pytest.raises(KeyError, match="bypass_reason"):
        _resolve_rtk_gate(cfg)


def test_resolve_rtk_gate_no_bypass_needs_no_reason():
    """Only a bypass demands justification; enforcing is the default."""
    from tnv.detect import _resolve_rtk_gate

    assert _resolve_rtk_gate({"rtk_gate": {"bypass": False}})["bypass"] is False


# --------------------------------------------------------------------------- #
# Extractor behaviour                                                          #
# --------------------------------------------------------------------------- #


class _NoRtkPose:
    """A pose from an aircraft with no RTK module — exactly what the real
    2026-07-14 Permian frames produce."""

    rtk_fix = False


def test_check_rtk_still_reports_rtk_lost_for_a_non_rtk_pose():
    """The gate lives in the extractor, not in check_rtk — the raw check stays
    a pure statement of fact about the pose."""
    assert solar_quality.check_rtk(_NoRtkPose()) == "rtk_lost"


def test_rjpeg_params_default_enforces_the_rtk_gate():
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams

    assert RJPEGExtractionParams().rtk_gate_bypass is False


def test_rjpeg_params_accepts_the_bypass():
    from thermography.extract.solar.rjpeg import RJPEGExtractionParams

    assert RJPEGExtractionParams(rtk_gate_bypass=True).rtk_gate_bypass is True
