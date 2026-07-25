from __future__ import annotations

"""SoilingDetector panel-mask restriction — soiling on modules, not desert.

Without the mask the head runs full-frame and a broad warm desert patch is the
classic soiling signature (12,030 detections on the real 2026-07-14 flight). With
the segmenter's panel mask, the baseline is the panel median and candidates are
restricted to panel pixels — so the desert no longer fires.
"""

import numpy as np
import pytest

pytest.importorskip("scipy")
pytest.importorskip("skimage")

from ml.inference.solar.thermal.models.soiling_detector import SoilingDetector

_GT = (0.0, 1.0, 0.0, 0.0, 0.0, -1.0)
_CRS = "EPSG:32613"
_KW = dict(tenant_id="t", mission_id="m", site_id="s", model_version="soiling-x",
           source_type="validated_ortho")


def _scene():
    # Desert 50 °C with a broad warm patch (52 °C); a cooler panel band (30 °C) with
    # a mild soiling patch (32 °C, warm relative to the panel baseline).
    t = np.full((100, 100), 50.0, dtype=np.float32)
    t[60:90, 10:90] = 52.0     # broad warm desert -> soiling signature full-frame
    t[20:45, :] = 30.0         # panel band, cooler than desert
    t[25:40, 40:70] = 32.0     # mild soiling ON the panel
    mask = np.zeros((100, 100), dtype=bool)
    mask[20:45, :] = True
    return t, mask


def test_full_frame_fires_on_the_desert():
    t, _ = _scene()
    dets = SoilingDetector().predict(t, _GT, _CRS, 0.044, {}, **_KW)
    assert dets, "full-frame soiling should fire on the broad warm desert patch"
    # The hot desert patch is what it found (peak well above the panel band).
    assert max(d.peak_temp_c for d in dets) > 45


def test_panel_mask_excludes_the_desert():
    t, mask = _scene()
    dets = SoilingDetector().predict(t, _GT, _CRS, 0.044, {}, panel_mask=mask, **_KW)
    # No desert detection survives; anything emitted is the cool panel soiling.
    assert all(d.peak_temp_c < 40 for d in dets), (
        f"panel-masked soiling should not fire on 50+ °C desert; "
        f"peaks={[round(d.peak_temp_c, 1) for d in dets]}"
    )


def test_empty_panel_mask_emits_nothing():
    # A SUPPLIED but empty mask = the segmenter found no panels in this frame. Soiling
    # is a panel defect, so emit nothing — do NOT fall back to the frame median, which
    # paints the hot desert (that fallback was 95% of the real flight's ground FPs).
    t, _ = _scene()
    empty = np.zeros((100, 100), dtype=bool)
    dets = SoilingDetector().predict(t, _GT, _CRS, 0.044, {}, panel_mask=empty, **_KW)
    assert dets == [], "empty panel mask must emit no soiling (no panels -> no soiling)"


def test_none_mask_still_full_frames_on_ortho_path():
    # panel_mask=None is the ortho path (no segmenter; panels fill the tile) — there
    # the full-frame baseline is correct, so soiling still fires. Only a SUPPLIED-empty
    # mask means "no panels here".
    t, _ = _scene()
    dets = SoilingDetector().predict(t, _GT, _CRS, 0.044, {}, panel_mask=None, **_KW)
    assert dets, "None mask (ortho) must keep full-frame soiling"
