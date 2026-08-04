"""Uniform detections carry pixel geometry, so they can be scored against a
pixel-space gold set.

Before this, ``ModuleObservation`` had lat/lon only and ``to_detections`` emitted
``pixel_polygon=None``. The 24 dead-string polygons in the block-072 stratum-A gold
set were therefore unmeasurable — more than half the ground truth, for a component
that gates publishability.

⛔ The alternative (projecting the gold set INTO lat/lon) is the mistake that
produced a spurious 1.66 m offset on 2026-08-02. Stay in the frame the marks were
drawn in.
"""
from __future__ import annotations

import pytest

from ml.inference.solar.thermal.uniform_anomaly import (
    ModuleObservation,
    UniformAnomaly,
    to_detections,
)

BOX_A = ((10.0, 10.0), (30.0, 10.0), (30.0, 40.0), (10.0, 40.0))
BOX_B = ((30.0, 10.0), (50.0, 10.0), (50.0, 40.0), (30.0, 40.0))


def _obs(lat, lon, t, frame_id, box=None, hw=(512, 640), order=0):
    return ModuleObservation(lat=lat, lon=lon, median_temp_c=t, frame_order=order,
                             frame_id=frame_id, pixel_box=box, frame_hw=hw)


def _emit(mods, excess=6.0):
    return to_detections([UniformAnomaly(modules=mods, mean_excess_k=excess)],
                         tenant_id="t", mission_id="m", site_id="s",
                         source_type="rjpeg_frame", model_version="uniform_anomaly-0.1.0-candidate")


def test_pixel_polygon_is_emitted_when_observations_carry_boxes():
    d = _emit([_obs(32.0, -102.0, 60.0, "fr1", BOX_A),
               _obs(32.0001, -102.0, 58.0, "fr1", BOX_B)])[0]
    assert d.pixel_polygon is not None
    assert d.frame_hw == (512, 640)


def test_polygon_spans_only_the_primary_frames_modules():
    """An anomaly spans many frames; the record names ONE, so its geometry must
    describe that one — not a blend of several."""
    hot = _obs(32.0, -102.0, 70.0, "fr1", BOX_A)          # hottest ⇒ primary
    same = _obs(32.0001, -102.0, 65.0, "fr1", BOX_B)
    other = _obs(32.0002, -102.0, 64.0, "fr2", ((900.0, 900.0), (950.0, 900.0),
                                                (950.0, 950.0), (900.0, 950.0)))
    d = _emit([hot, same, other])[0]
    xs = [x for x, _ in d.pixel_polygon]
    assert d.frame_id == "fr1"
    assert max(xs) == 50.0          # fr1's two boxes only
    assert max(xs) < 900.0          # fr2's box excluded


def test_polygon_is_the_extent_of_those_modules():
    d = _emit([_obs(32.0, -102.0, 70.0, "fr1", BOX_A),
               _obs(32.0001, -102.0, 65.0, "fr1", BOX_B)])[0]
    xs = [x for x, _ in d.pixel_polygon]; ys = [y for _, y in d.pixel_polygon]
    assert (min(xs), max(xs)) == (10.0, 50.0)
    assert (min(ys), max(ys)) == (10.0, 40.0)


def test_absent_boxes_leave_the_polygon_unset_rather_than_invented():
    """The ortho path has no pixel geometry; it must not get a fabricated one."""
    d = _emit([_obs(32.0, -102.0, 60.0, "fr1", None),
               _obs(32.0001, -102.0, 58.0, "fr1", None)])[0]
    assert d.pixel_polygon is None


def test_partial_boxes_use_only_what_exists():
    d = _emit([_obs(32.0, -102.0, 70.0, "fr1", BOX_A),
               _obs(32.0001, -102.0, 65.0, "fr1", None)])[0]
    assert d.pixel_polygon is not None
    assert max(x for x, _ in d.pixel_polygon) == 30.0     # BOX_A only


def test_lat_lon_geometry_is_unchanged():
    """The WGS84 footprint is what the punchlist and YoY paths consume — adding
    pixel geometry must not disturb it."""
    mods = [_obs(32.0, -102.0, 70.0, "fr1", BOX_A),
            _obs(32.001, -102.001, 65.0, "fr1", BOX_B)]
    d = _emit(mods)[0]
    assert d.geometry is not None and d.geometry.area > 0
    assert d.affected_module_count >= 1


def test_observation_defaults_keep_old_callers_working():
    """Both new fields are optional; nothing that constructed observations before
    needs to change."""
    o = ModuleObservation(lat=1.0, lon=2.0, median_temp_c=3.0, frame_order=0)
    assert o.pixel_box is None and o.frame_hw is None
