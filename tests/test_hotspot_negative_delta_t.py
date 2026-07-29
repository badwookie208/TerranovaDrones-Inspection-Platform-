"""A hotspot must be HOTTER than the panel around it.

`HotspotUNet.predict` computed `delta_t_c = peak - baseline` and then tested
`abs(delta_t_c)` against the noise floor. That was deliberate — the docstring
said `|ΔT|`, on the reasoning that any strong thermal contrast is signal rather
than noise — but the emitted record still carried
`pattern_hint="single_cell"` / `"hotspot_cluster"`, and `tnv/classify.py` then
applied IEC *hot*-anomaly severity to it.

Measured on the 2026-07-29 Permian block-85 flight: **790 of 4,127** emitted
detections had negative ΔT, the most extreme **-23.6 °C** — regions 23 °C
COLDER than their surroundings, reported as hotspots.

Cold anomalies are dropped (no cold class exists in the `pattern_hint`
vocabulary, and IEC TS 62446-3 severity is defined for hot anomalies), but they
are counted and logged separately from ordinary noise.
"""
from __future__ import annotations

import logging

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from ml.inference.solar.thermal.config import HOTSPOT_DELTA_T_MIN_C  # noqa: E402
from ml.inference.solar.thermal.models.hotspot_unet import HotspotUNet  # noqa: E402
from thermography.extract.solar.contract import SolarCapturePose  # noqa: E402

_H = _W = 64
_BLOB = (slice(26, 38), slice(26, 38))   # the region the fake mask selects

# A real pose is REQUIRED, not decoration. On the rjpeg path with
# geotransform=None/crs=None, `pixel_polygon_to_wgs84` needs a pose to do the
# flat-earth fallback; without one every component is dropped as
# `dropped_geometry` and predict() returns [] no matter what the ΔT is. The
# first version of this file omitted it, so the cold-blob test passed for the
# wrong reason — it was measuring the projection guard, not the ΔT sign. The
# `test_hot_blob_is_emitted` control is what caught that.
_POSE = SolarCapturePose(
    lat_deg=32.1188,
    lon_deg=-102.5377,
    alt_m_wgs84=900.0,
    yaw_deg=0.0,
    pitch_deg=0.0,
    roll_deg=0.0,
    rtk_fix=False,
    gimbal_yaw_deg=0.0,
    gimbal_pitch_deg=-90.0,
    gimbal_roll_deg=0.0,
)

_PREDICT_KW = dict(
    geotransform=None,
    crs=None,
    gsd_m_per_px=0.033,
    extraction_provenance={"extractor_version": "test-0.1.0-scaffold"},
    tenant_id="t1",
    mission_id="m1",
    site_id="s1",
    model_version="hotspot_unet-0.0.0-test",
    source_type="rjpeg_frame",
    capture_pose=_POSE,
)


@pytest.fixture
def model_selecting_the_blob(monkeypatch):
    """A HotspotUNet whose mask always selects `_BLOB`.

    Random weights are irrelevant — forward is replaced so the test controls
    exactly which region reaches the ΔT decision. That is the code under test.
    """
    model = HotspotUNet()

    def _fake_forward(x):
        logits = torch.full((1, 1, _H, _W), -10.0)
        logits[..., _BLOB[0], _BLOB[1]] = 10.0        # sigmoid -> ~1
        return {"mask_logits": logits, "confidence": torch.full((1, 1, _H, _W), 0.4)}

    monkeypatch.setattr(model, "forward", _fake_forward)
    return model


def _temps(blob_c: float, surround_c: float) -> np.ndarray:
    a = np.full((_H, _W), surround_c, dtype=np.float32)
    a[_BLOB[0], _BLOB[1]] = blob_c
    return a


def test_hot_blob_is_emitted(model_selecting_the_blob):
    """Control: a genuinely hotter region still comes through."""
    temps = _temps(blob_c=60.0, surround_c=45.0)

    dets = model_selecting_the_blob.predict(temps, **_PREDICT_KW)

    assert len(dets) == 1
    assert dets[0].delta_t_c > 0
    assert dets[0].delta_t_c >= HOTSPOT_DELTA_T_MIN_C


def test_cold_blob_is_not_emitted_as_a_hotspot(model_selecting_the_blob):
    """The bug: a region 23 C COLDER than the panel was returned as a hotspot."""
    temps = _temps(blob_c=45.0, surround_c=68.0)   # dT ~ -23 C, as measured

    dets = model_selecting_the_blob.predict(temps, **_PREDICT_KW)

    assert dets == [], "a region colder than the panel is not a hotspot"


def test_no_emitted_detection_ever_has_negative_delta_t(model_selecting_the_blob):
    """The invariant, stated directly, across a sweep of contrasts."""
    for blob, surround in [
        (45.0, 68.0), (30.0, 55.0), (50.0, 53.0), (60.0, 45.0), (80.0, 50.0),
    ]:
        dets = model_selecting_the_blob.predict(
            _temps(blob_c=blob, surround_c=surround), **_PREDICT_KW
        )
        assert all(d.delta_t_c > 0 for d in dets), (
            f"negative dT emitted for blob={blob} surround={surround}"
        )


def test_cold_drop_is_logged_not_silent(model_selecting_the_blob, caplog):
    """'We saw strongly cold regions and discarded them' is information.

    It must not be folded into the ordinary signal-noise count, or the operator
    cannot tell a clean frame from one whose cold features were thrown away.
    """
    temps = _temps(blob_c=45.0, surround_c=68.0)

    with caplog.at_level(logging.WARNING):
        model_selecting_the_blob.predict(temps, **_PREDICT_KW)

    assert "COLDER" in caplog.text
    assert "hotspot head cannot classify a cold anomaly" in caplog.text


def test_weak_contrast_is_still_ordinary_noise(model_selecting_the_blob, caplog):
    """A near-flat region is dropped as noise, and must NOT be reported as a
    cold anomaly — the two drop reasons stay distinct."""
    temps = _temps(blob_c=50.0, surround_c=50.2)

    with caplog.at_level(logging.WARNING):
        dets = model_selecting_the_blob.predict(temps, **_PREDICT_KW)

    assert dets == []
    assert "COLDER" not in caplog.text
