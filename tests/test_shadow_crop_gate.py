from __future__ import annotations

"""
The inter-row SHADOW gate (2026-08-02).

The module subdivision can place a box across a row edge, so the crop is mostly the
cold shadow under the tracker plus a sliver of sunlit ground. That yields a large
internal delta-T and reads as a hotspot. The operator adjudicated 4 such findings on
block 072 and named every one of them "shadow".

⚠️ This gate rejects a crop for being COLD, which is otherwise forbidden here -- the
ground gate's docstring records that a baseline-temperature test was refuted because it
drops real hot modules. It is admissible ONLY because the margin was measured against
every confirmed fault class, and a real defect never sits 18 K below its neighbours:

    the 4 shadow findings      -21.3 .. -23.2 K below the frame's panel median
    every other v5 card        >= -16.1 K
    36 confirmed real faults   worst -1.6 K (hotspot)

So the tests below pin the MARGIN, not the threshold: real fault classes must survive,
shadow must not.
"""

import numpy as np
import pytest

from ml.inference.solar.thermal.config import SHADOW_BELOW_FRAME_MEDIAN_K
from ml.inference.solar.thermal.detect import _ModuleVerdict, _gated_module_verdict


class _Head:
    """Stands in for HotspotUNet: always reports a plausible hotspot."""


def _verdict(monkeypatch, crop_median_c, frame_median_c):
    """Run the gate with the classifier forced to a clean, well-above-floor hotspot."""
    # `import ...thermal.detect as D` binds the detect FUNCTION re-exported by the
    # package __init__, not the module -- monkeypatching it silently targets the
    # wrong object. import_module returns the module itself.
    import importlib

    D = importlib.import_module("ml.inference.solar.thermal.detect")

    monkeypatch.setattr(D, "_classify_module", lambda *a, **k: _ModuleVerdict(
        delta_t_c=14.0, confidence=0.8, pattern_hint="multi_cell",
        peak_temp_c=70.0, baseline_temp_c=56.0,
    ))
    crop = np.full((256, 256), float(crop_median_c), dtype="float32")
    return _gated_module_verdict(
        _Head(), crop, None, {"extractor_version": "0.1.0"},
        tenant_id="t", mission_id="m", site_id="s",
        model_version="hotspot_unet-0.4.0-candidate", source_type="rjpeg_frame",
        # Nothing invented in this synthetic crop — said explicitly, because the
        # parameter has no default precisely so it cannot be forgotten.
        fabricated=None,
        frame_panel_median_c=frame_median_c,
    )


@pytest.mark.parametrize("delta", [-21.3, -22.0, -23.2])
def test_the_operators_shadow_findings_are_rejected(monkeypatch, delta):
    """The real measured values from the block-072 adjudication."""
    _v, reason = _verdict(monkeypatch, 58.0 + delta, 58.0)
    assert reason == "shadow"


@pytest.mark.parametrize("delta,cls", [
    (-1.6, "hotspot (most negative real fault on record)"),
    (-0.6, "baddiode"),
    (+1.6, "deadstring"),
    (+6.5, "reversepolarity"),
    (-16.1, "coldest non-shadow v5 card"),
])
def test_no_confirmed_fault_class_is_rejected(monkeypatch, delta, cls):
    """The margin is the safety property. If this fails, the gate is wrong."""
    _v, reason = _verdict(monkeypatch, 58.0 + delta, 58.0)
    assert reason == "kept", f"{cls} at {delta:+} K must survive the shadow gate"


def test_gate_is_inert_without_a_frame_reference(monkeypatch):
    """No frame median (ortho path, empty mask) must mean no shadow rejection."""
    _v, reason = _verdict(monkeypatch, 20.0, None)
    assert reason == "kept"


def test_threshold_keeps_a_wide_margin_either_side():
    """Pins the gap the calibration relies on, so a later tweak has to face it."""
    assert SHADOW_BELOW_FRAME_MEDIAN_K < -16.1, "must clear the coldest real card"
    assert SHADOW_BELOW_FRAME_MEDIAN_K > -21.3, "must still catch the shadow cluster"
