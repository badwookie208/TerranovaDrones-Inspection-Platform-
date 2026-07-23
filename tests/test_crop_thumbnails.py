from __future__ import annotations

"""Tests for per-detection crop thumbnails (review-queue adjudication images)."""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from ml.inference.solar.thermal.crop_thumbnails import (
    THUMBNAIL_SUBDIR,
    _map_thermal_pt_to_visible,
    resolve_visible_frame,
    save_rgb_crop,
    save_thermal_crop,
)


def test_save_thermal_crop_writes_png_and_returns_rel_path(tmp_path):
    arr = (np.random.rand(256, 256).astype("float32") * 30) + 20  # °C-ish
    rel = save_thermal_crop(arr, tmp_path, "abc123")
    assert rel == f"{THUMBNAIL_SUBDIR}/abc123_thermal.png"
    assert (tmp_path / "abc123_thermal.png").is_file()


def test_thermal_crop_handles_flat_array(tmp_path):
    # A uniform crop (hi-lo ~ 0) must not divide-by-zero / crash.
    arr = np.full((256, 256), 42.0, dtype="float32")
    assert save_thermal_crop(arr, tmp_path, "flat") is not None


def test_map_center_maps_to_visible_center():
    vx, vy = _map_thermal_pt_to_visible(320, 256, (512, 640), (3000, 4000))
    assert abs(vx - 2000) < 1 and abs(vy - 1500) < 1


def test_map_thermal_corner_stays_inside_visible():
    # The thermal FOV is narrower than the visible, so a thermal corner maps to a
    # centred sub-region, not the visible frame's own corner.
    vx, vy = _map_thermal_pt_to_visible(640, 512, (512, 640), (3000, 4000))
    assert 2000 < vx < 4000
    assert 1500 < vy < 3000


def test_save_rgb_crop_writes_png(tmp_path):
    vis = (np.random.rand(3000, 4000, 3) * 255).astype("uint8")
    box = [(100.0, 100.0), (100.0, 150.0), (150.0, 150.0), (150.0, 100.0)]
    rel = save_rgb_crop(vis, box, tmp_path, "abc123", (512, 640))
    assert rel == f"{THUMBNAIL_SUBDIR}/abc123_rgb.png"
    assert (tmp_path / "abc123_rgb.png").is_file()


def test_save_rgb_crop_none_without_visible(tmp_path):
    box = [(0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0)]
    assert save_rgb_crop(None, box, tmp_path, "x", (512, 640)) is None


def test_resolve_visible_frame_none_without_raw_paths():
    assert resolve_visible_frame({}) is None
    assert resolve_visible_frame({"raw_paths": []}) is None
    assert resolve_visible_frame({"raw_paths": ["/nope/DJI_0001_T.JPG"]}) is None


def test_resolve_visible_frame_finds_sibling_v_frame(tmp_path):
    # A real _V sibling next to the _T path is loaded.
    v = tmp_path / "DJI_0001_V.JPG"
    cv2.imwrite(str(v), (np.random.rand(64, 64, 3) * 255).astype("uint8"))
    img = resolve_visible_frame({"raw_paths": [str(tmp_path / "DJI_0001_T.JPG")]})
    assert img is not None
    assert img.shape[:2] == (64, 64)
