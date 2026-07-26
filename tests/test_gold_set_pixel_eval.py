from __future__ import annotations

"""gold_set_pixel_eval harness: it must load the _V frame and pass the warped
visible crop to the scorer, so a gate-aware scorer runs the same RGB
false-positive gates as production (fidelity gap C4). These exercise the harness
plumbing with the heavy extract/segment step monkeypatched out — no real frames,
torch, or DJI SDK needed."""

import pytest

pytest.importorskip("shapely")

import numpy as np

from ml.eval.solar.thermal import gold_set_pixel_eval as gpe


class _Ext:
    def __init__(self) -> None:
        self.data = np.zeros((512, 640), dtype=np.float32)
        self.provenance = {"raw_paths": ["frame_T.JPG"]}


def _patch_crops(monkeypatch, crops):
    monkeypatch.setattr(gpe, "_extract_and_crop", lambda p: (_Ext(), crops))
    monkeypatch.setattr(
        "ml.inference.solar.thermal.module_crops.crop_to_array",
        lambda data, crop: np.full((256, 256), 40.0, dtype=np.float32),
    )
    monkeypatch.setattr(
        "ml.inference.solar.thermal.module_crops.crop_box_px",
        lambda crop: [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
    )


def test_score_frame_threads_vis_crop_to_the_scorer(monkeypatch, tmp_path):
    _patch_crops(monkeypatch, ["crop0", "crop1"])
    monkeypatch.setattr(
        "ml.inference.solar.thermal.crop_thumbnails.resolve_visible_frame",
        lambda prov: "VISIBLE",
    )
    # Sentinel that carries the warp inputs so we can assert what reached the scorer.
    monkeypatch.setattr(
        "ml.inference.solar.thermal.crop_thumbnails.warp_visible_to_crop",
        lambda visible, box, hw: (visible, hw),
    )

    seen = []

    def scorer(thermal_crop, vis_crop):
        seen.append((thermal_crop.shape, vis_crop))
        return 0.9

    n_modules, dets = gpe._score_frame(tmp_path / "frame.JPG", scorer)

    assert n_modules == 2
    assert len(dets) == 2
    # Both modules saw the visible crop warped from the resolved _V frame + frame hw.
    assert all(shape == (256, 256) for shape, _ in seen)
    assert all(vc == ("VISIBLE", (512, 640)) for _, vc in seen)


def test_score_frame_declined_module_is_not_emitted(monkeypatch, tmp_path):
    """A scorer returning None (gated out / no detection) yields no detection row,
    even though the module was segmented (so n_modules still counts it)."""
    _patch_crops(monkeypatch, ["only_crop"])
    monkeypatch.setattr(
        "ml.inference.solar.thermal.crop_thumbnails.resolve_visible_frame",
        lambda prov: None,  # no _V sibling; production behaviour is vis_crop=None
    )
    monkeypatch.setattr(
        "ml.inference.solar.thermal.crop_thumbnails.warp_visible_to_crop",
        lambda visible, box, hw: None,
    )

    got_vis = []

    def scorer(thermal_crop, vis_crop):
        got_vis.append(vis_crop)
        return None  # decline

    n_modules, dets = gpe._score_frame(tmp_path / "frame.JPG", scorer)

    assert n_modules == 1
    assert dets == []
    assert got_vis == [None]  # None _V propagates as vis_crop=None, like production
