"""A detection without a trustworthy position must not claim one.

The per-frame projector used to invent a scale when the caller gave it none:

    ifov = deg2rad(60.0) / hypot(h, w)
    ground_m_per_pixel = pose.alt_m_wgs84 * tan(ifov)

Two compounding errors. `alt_m_wgs84` is height above the WGS84 **ellipsoid**
— the extraction contract says so — and it was read as height above **ground**;
at a substation on ~250 m terrain a drone 10 m up reports ~226 m. And 60° was
a placeholder matching no camera in the fleet. Positions came out roughly 20×
wrong.

⛔ The failure was quiet in the worst way: the polygon is well-formed, the
centroid plots on a map, and nothing about it announces that it is fiction. On
a substation it also poisons `tnv/substation_identity.py`, which matches
findings **by position** — at that scale it merges the whole yard or nothing.

The scale now comes from the recorded standoff, and where there is no standoff
the projector refuses. These tests hold both halves: that a real standoff
produces the right number, and that its absence produces no number at all.
"""

import math
from types import SimpleNamespace

import pytest

from geo.transform import _perframe_pixel_to_world_coords
from thermography.extract.substation.thermal import _gsd_from_standoff


HW = (512, 640)


def _pose(**kw):
    base = dict(lat_deg=31.95, lon_deg=-102.13, alt_m_wgs84=226.0, yaw_deg=0.0)
    base.update(kw)
    return SimpleNamespace(**base)


# --------------------------------------------------------------------------
# The scale itself
# --------------------------------------------------------------------------

@pytest.mark.parametrize("distance_m,expected_cm_per_px", [
    (5.0, 0.659),
    (10.0, 1.319),
    (15.0, 1.978),
])
def test_gsd_matches_the_published_standoff_table(distance_m, expected_cm_per_px):
    """The numbers a pilot reads in the first-flight checklist.

    Derived here from the intrinsics table; the checklist derives them from
    the HFOV. Two independent routes to the same figure — if they ever
    disagree, one of them is wrong and this catches it.
    """
    got = _gsd_from_standoff(distance_m, "M3T")
    assert got == pytest.approx(expected_cm_per_px / 100.0, rel=1e-3)


def test_gsd_is_linear_in_standoff():
    a, b = _gsd_from_standoff(5.0, "M3T"), _gsd_from_standoff(10.0, "M3T")
    assert b == pytest.approx(2 * a)


@pytest.mark.parametrize("model", ["M3T", "DJI M3T", "dji m3t", "M30T"])
def test_camera_model_spellings_that_operators_actually_write(model):
    """An exact-match lookup would refuse most of these.

    The shipped example site.toml says "FLIR T-865"; the first rehearsal file
    said "DJI M3T". An operator writing a correct camera name and getting no
    GSD looks identical to one who never recorded a standoff — two different
    problems with one symptom.
    """
    assert _gsd_from_standoff(10.0, model) is not None


@pytest.mark.parametrize("bad", [None, 0.0, -1.0, "", "not a number"])
def test_gsd_refuses_rather_than_guessing(bad):
    """0.0 is this repo's unset sentinel, not a standoff of zero metres.

    A zero would collapse every pixel onto the pose — one point carrying every
    detection in the frame, silently.
    """
    assert _gsd_from_standoff(bad, "M3T") is None


def test_an_unknown_camera_refuses():
    """Better no position than one computed with another camera's optics."""
    assert _gsd_from_standoff(10.0, "FLIR T-865") is None


# --------------------------------------------------------------------------
# The projector
# --------------------------------------------------------------------------

def test_the_projector_refuses_without_a_scale():
    """The fix itself. Before this, an ellipsoidal altitude became a scale."""
    assert _perframe_pixel_to_world_coords(
        [(320.0, 256.0)], _pose(), HW, gsd_m_per_px=None) is None


def test_the_projector_places_a_pixel_when_given_a_scale():
    """The negative control — without it, every assertion above passes for a
    projector that refuses everything."""
    out = _perframe_pixel_to_world_coords(
        [(320.0, 256.0)], _pose(), HW, gsd_m_per_px=_gsd_from_standoff(8.0, "M3T"))
    assert out is not None and len(out) == 1


def test_an_ellipsoidal_altitude_no_longer_leaks_into_the_scale():
    """The bug, stated as a property.

    Two poses differing only in `alt_m_wgs84` — one an ellipsoidal height,
    one a plausible AGL — must now project a pixel to the SAME place, because
    altitude no longer participates in the scale at all.
    """
    gsd = _gsd_from_standoff(10.0, "M3T")
    px = [(0.0, 0.0)]
    ellipsoidal = _perframe_pixel_to_world_coords(
        px, _pose(alt_m_wgs84=226.0), HW, gsd_m_per_px=gsd)
    agl = _perframe_pixel_to_world_coords(
        px, _pose(alt_m_wgs84=10.0), HW, gsd_m_per_px=gsd)
    assert ellipsoidal == agl


def test_the_offset_a_corner_pixel_gets_is_physically_sane():
    """A 640x512 frame at 10 m standoff spans ~8.4 m across, so a corner sits
    a few metres from the centre — not the ~90 m the old path produced."""
    gsd = _gsd_from_standoff(10.0, "M3T")
    pose = _pose()
    centre = _perframe_pixel_to_world_coords([(320.0, 256.0)], pose, HW,
                                             gsd_m_per_px=gsd)[0]
    corner = _perframe_pixel_to_world_coords([(0.0, 0.0)], pose, HW,
                                             gsd_m_per_px=gsd)[0]
    # Rough metres, good enough to separate "a few" from "tens".
    dlon_m = (corner[0] - centre[0]) * 111_320 * math.cos(math.radians(pose.lat_deg))
    dlat_m = (corner[1] - centre[1]) * 110_540
    offset_m = math.hypot(dlon_m, dlat_m)
    assert 3.0 < offset_m < 8.0, offset_m


# --------------------------------------------------------------------------
# The pose carries it
# --------------------------------------------------------------------------

def test_the_pose_has_somewhere_to_put_the_scale():
    """The heads read `capture_pose.gsd_m_per_px`. If the field is dropped
    they fall back to None and every detection silently loses its position —
    the same outcome as the original bug, arrived at from the other side."""
    import dataclasses
    from thermography.extract.substation.contract import SubstationCapturePose
    names = {f.name for f in dataclasses.fields(SubstationCapturePose)}
    assert "gsd_m_per_px" in names


@pytest.mark.parametrize("module_path", [
    "ml.inference.substation.models.component_classifier",
    "ml.inference.substation.models.corona_detector",
    "ml.inference.substation.models.vegetation_encroachment",
])
def test_every_substation_head_passes_the_scale_through(module_path):
    """All three call the projector. A head that forgets the argument gets the
    refusal rather than a wrong position, but it also gets NO positions at
    all — so this catches the omission at the source."""
    import importlib
    import inspect
    mod = importlib.import_module(module_path)
    src = inspect.getsource(mod)
    assert "gsd_m_per_px=" in src, module_path
