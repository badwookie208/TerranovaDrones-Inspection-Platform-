"""Direct tests for ``geo/transform.py`` — previously it had NONE.

This module is the single authoritative pixel<->world transform for all four
inference domains, and until now the only tests that touched ``geo`` at all
(``test_geo_pipelines_scaffold.py``, ``test_masking.py``) exercised neither
transform. The documented "yaw-sign traps" were therefore entirely unguarded,
and one of them was real: the per-frame path was 180° out, mirroring every
R-JPEG detection through the frame centre.

The load-bearing test here is
``test_two_frames_agree_about_the_same_ground_point``. It encodes the property
that actually matters — a fixed point on the ground has ONE position on earth,
so projecting it through two different frames' poses must agree — and it is the
property that failed on real data. A test that merely pinned the old numbers
would have locked the bug in.
"""
from __future__ import annotations

import math

import pytest
from shapely.geometry import Point, Polygon

from geo.transform import (
    _perframe_pixel_to_world_coords,
    geotransform_to_affine,
    pixel_point_to_wgs84,
    pixel_polygon_to_wgs84,
)

M_PER_DEG = 111_320.0
HW = (512, 640)          # DJI M3T thermal
GSD = 0.033              # m/px at ~23 m AGL
LAT0, LON0 = 31.9, -102.3


class Pose:
    """Duck-typed pose. Mirrors the ``lat_deg``/``lon_deg``/``yaw_deg`` spelling
    used by every domain except agriculture."""

    def __init__(self, lat=LAT0, lon=LON0, alt=22.9, yaw=0.0):
        self.lat_deg = lat
        self.lon_deg = lon
        self.alt_m_wgs84 = alt
        self.yaw_deg = yaw


class AgPose:
    """Agriculture's spelling — ``lat``/``lon``/``yaw``. The transform supports
    both via getattr fallback chains, so both are exercised."""

    def __init__(self, lat=LAT0, lon=LON0, alt=22.9, yaw=0.0):
        self.lat = lat
        self.lon = lon
        self.alt_m_wgs84 = alt
        self.yaw = yaw


def _enu_between(lon_a, lat_a, lon_b, lat_b):
    """Metres east/north from A to B under the same flat-earth model."""
    dn = (lat_b - lat_a) * M_PER_DEG
    de = (lon_b - lon_a) * M_PER_DEG * math.cos(math.radians(lat_a))
    return de, dn


def _project(pose, pts):
    out = _perframe_pixel_to_world_coords(pts, pose, HW, gsd_m_per_px=GSD)
    assert out is not None, "projection returned None for a valid pose"
    return out


def _expected_lonlat(pose, px, py):
    """Independent reference implementation of the MEASURED axis convention.

    Written out longhand from the specification rather than by calling the code
    under test, so this pins the signs instead of agreeing with whatever they
    happen to be:

      - image +x (rightward)  -> right of the heading  (east at yaw=0)
      - image -y (upward)     -> along the heading     (north at yaw=0)
      - yaw is a bearing, clockwise from north

    Both signs were measured on the real 2026-07-29 block-85 flight, and they
    needed *different* experiments: the y sign from 81 consecutive frame pairs,
    the x sign from 85 cross-pass pairs, because consecutive frames cannot
    constrain the lateral axis at all (see the cross-pass test below).
    """
    h, w = HW
    lat0 = getattr(pose, "lat_deg", getattr(pose, "lat", 0.0))
    lon0 = getattr(pose, "lon_deg", getattr(pose, "lon", 0.0))
    yaw = math.radians(getattr(pose, "yaw_deg", getattr(pose, "yaw", 0.0)))

    right_m = (px - w / 2.0) * GSD      # metres to the right of frame centre
    up_m = (h / 2.0 - py) * GSD         # metres up the frame from centre

    east = right_m * math.cos(yaw) + up_m * math.sin(yaw)
    north = -right_m * math.sin(yaw) + up_m * math.cos(yaw)

    return (
        lon0 + east / (M_PER_DEG * math.cos(math.radians(lat0))),
        lat0 + north / M_PER_DEG,
    )


@pytest.mark.parametrize("yaw", [0.0, 23.0, 90.0, 175.0, 180.0, 265.0, 359.0])
def test_matches_an_independent_implementation_of_the_convention(yaw):
    """Pins BOTH axis signs against a longhand reference.

    The cross-frame consistency tests below cannot do this on their own: a
    wrong-but-self-consistent convention satisfies them. This is the test that
    fails if either sign is flipped.
    """
    h, w = HW
    pose = Pose(yaw=yaw)
    pts = [(0.0, 0.0), (w - 1.0, 0.0), (0.0, h - 1.0), (w - 1.0, h - 1.0),
           (w / 2.0, h / 2.0), (137.0, 401.0)]
    got = _project(pose, pts)
    for (lon_g, lat_g), (px, py) in zip(got, pts):
        lon_e, lat_e = _expected_lonlat(pose, px, py)
        assert lon_g == pytest.approx(lon_e, abs=1e-12), f"lon at {(px, py)}"
        assert lat_g == pytest.approx(lat_e, abs=1e-12), f"lat at {(px, py)}"


# --------------------------------------------------------------------------- #
# THE property: cross-frame consistency                                        #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("yaw", [0.0, 37.0, 90.0, 180.0, 270.0, 344.0])
@pytest.mark.parametrize("step_m", [3.07, 9.0])
def test_two_frames_agree_about_the_same_ground_point(yaw, step_m):
    """A rock does not move.

    The camera advances ``step_m`` along its heading. A ground feature at the
    centre of frame 1 must project to the same lat/lon from frame 2, where it
    now appears offset by the pixel equivalent of that advance.

    This is the exact property that failed on the real 2026-07-29 block-85
    flight: two consecutive frames disagreed by p50 6.10 m, which was 1.99x the
    3.07 m inter-frame step — the arithmetic signature of a sign flip. It is
    also precisely what the frame-to-frame matcher depends on, so it is pinned
    here rather than left to a comment.
    """
    yaw_rad = math.radians(yaw)
    # Advance along the heading (bearing measured clockwise from north).
    de = step_m * math.sin(yaw_rad)
    dn = step_m * math.cos(yaw_rad)
    pose_a = Pose(yaw=yaw)
    pose_b = Pose(
        lat=LAT0 + dn / M_PER_DEG,
        lon=LON0 + de / (M_PER_DEG * math.cos(math.radians(LAT0))),
        yaw=yaw,
    )

    h, w = HW
    centre = (w / 2.0, h / 2.0)
    # The feature was at frame A's centre. Frame B has moved forward, so the
    # feature now sits BEHIND centre — and with top-of-frame = forward, "behind"
    # is further DOWN the image.
    in_b = (w / 2.0, h / 2.0 + step_m / GSD)

    (lon_a, lat_a) = _project(pose_a, [centre])[0]
    (lon_b, lat_b) = _project(pose_b, [in_b])[0]

    off_e, off_n = _enu_between(lon_a, lat_a, lon_b, lat_b)
    disagreement = math.hypot(off_e, off_n)
    assert disagreement < 0.05, (
        f"the two frames place the same ground point {disagreement:.2f} m apart "
        f"(yaw={yaw}, step={step_m} m). A value near {2 * step_m:.1f} m means "
        "the per-frame axis sign is inverted."
    )


@pytest.mark.parametrize("lateral_m", [6.0, 10.0])
def test_reversed_heading_frames_agree_about_the_same_ground_point(lateral_m):
    """The CROSS-PASS property — the only thing that constrains the x axis.

    On a lawnmower survey, adjacent passes fly in opposite directions. Two such
    frames see the same ground from headings 180 deg apart, so their image x axes
    point in opposite ground directions and a lateral sign error DOUBLES instead
    of cancelling.

    Consecutive-frame tests are blind to this: they displace almost purely
    along-track, both frames apply the same x sign, and the error cancels
    exactly. Measured on the real flight, the four sign hypotheses collapsed to
    two ties on consecutive pairs (0.24 m and 6.10 m) and only separated on 85
    cross-pass pairs (1.38 m for the correct one vs 11.65 m for the next).

    That is exactly why this test exists alongside the along-track one.
    """
    h, w = HW
    # Pass 1 heads north; pass 2 heads south, offset east by `lateral_m`.
    pose_a = Pose(yaw=0.0)
    pose_b = Pose(
        lon=LON0 + lateral_m / (M_PER_DEG * math.cos(math.radians(LAT0))),
        yaw=180.0,
    )
    # A ground point 2 m east and 3 m north of pose A. Pixel positions come from
    # the longhand reference, so this is not the code agreeing with itself.
    east_m, north_m = 2.0, 3.0
    px_a = w / 2.0 + east_m / GSD
    py_a = h / 2.0 - north_m / GSD
    # Relative to pose B the same point is (east_m - lateral_m) east, and B's
    # frame is rotated 180 deg, so right/up both invert.
    px_b = w / 2.0 - (east_m - lateral_m) / GSD
    py_b = h / 2.0 + north_m / GSD

    (lon_a, lat_a) = _project(pose_a, [(px_a, py_a)])[0]
    (lon_b, lat_b) = _project(pose_b, [(px_b, py_b)])[0]
    de, dn = _enu_between(lon_a, lat_a, lon_b, lat_b)
    disagreement = math.hypot(de, dn)
    assert disagreement < 0.05, (
        f"reversed-heading frames disagree by {disagreement:.2f} m — a value "
        f"near {2 * abs(east_m - lateral_m / 2):.1f} m or larger means the "
        "LATERAL (x) axis sign is wrong. Consecutive-frame tests cannot see this."
    )


def test_top_of_frame_is_ahead_of_the_camera():
    """Pins the axis convention in the most direct form available.

    At yaw=0 (heading north) the top of the frame must map NORTH of the pose and
    the bottom SOUTH. The pre-2026-07-29 implementation had this exactly
    backwards.
    """
    h, w = HW
    pose = Pose(yaw=0.0)
    (_, lat_top), (_, lat_bottom) = _project(pose, [(w / 2.0, 0.0),
                                                   (w / 2.0, h - 1.0)])
    assert lat_top > LAT0 > lat_bottom, (
        "top of frame must be north of the pose at yaw=0; got "
        f"top={lat_top}, pose={LAT0}, bottom={lat_bottom}"
    )
    # And the magnitude is the half-frame height in metres.
    assert (lat_top - LAT0) * M_PER_DEG == pytest.approx(
        (h / 2.0) * GSD, rel=0.01
    )


def test_right_of_frame_is_to_the_right_of_the_heading():
    """At yaw=0, +x in the image must be EAST — a left/right mirror is just as
    wrong as a fore/aft one, and negating both axes (the fix) preserves neither
    by accident."""
    h, w = HW
    pose = Pose(yaw=0.0)
    (lon_left, _), (lon_right, _) = _project(pose, [(0.0, h / 2.0),
                                                   (w - 1.0, h / 2.0)])
    assert lon_left < LON0 < lon_right, (
        f"left={lon_left}, pose={LON0}, right={lon_right} — x axis mirrored"
    )


def test_yaw_90_rotates_the_frame_onto_east():
    """Heading east: the top of the frame must now map EAST, not north."""
    h, w = HW
    lon, lat = _project(Pose(yaw=90.0), [(w / 2.0, 0.0)])[0]
    de, dn = _enu_between(LON0, LAT0, lon, lat)
    assert de == pytest.approx((h / 2.0) * GSD, rel=0.01)
    assert abs(dn) < 0.05, f"north component should vanish at yaw=90, got {dn}"


def test_frame_centre_is_the_pose_itself():
    lon, lat = _project(Pose(), [(HW[1] / 2.0, HW[0] / 2.0)])[0]
    assert lat == pytest.approx(LAT0, abs=1e-9)
    assert lon == pytest.approx(LON0, abs=1e-9)


def test_yaw_is_a_rotation_so_distance_from_centre_is_preserved():
    """Whatever the sign convention, rotating the frame must not change how far
    a pixel is from the pose — a scale or shear bug would show up here."""
    h, w = HW
    px = (w / 2.0 + 100.0, h / 2.0 + 60.0)
    dists = []
    for yaw in (0.0, 45.0, 137.0, 250.0, 359.0):
        lon, lat = _project(Pose(yaw=yaw), [px])[0]
        de, dn = _enu_between(LON0, LAT0, lon, lat)
        dists.append(math.hypot(de, dn))
    expected = math.hypot(100.0, 60.0) * GSD
    for d in dists:
        assert d == pytest.approx(expected, rel=0.01)


def test_agriculture_pose_spelling_is_equivalent():
    """AgCapturePose uses lat/lon/yaw; everything else uses lat_deg/lon_deg/
    yaw_deg. The getattr fallback must make them indistinguishable, or the
    agriculture domain silently projects to (0, 0)."""
    px = [(100.0, 200.0), (400.0, 300.0)]
    assert _project(Pose(yaw=42.0), px) == _project(AgPose(yaw=42.0), px)


def test_missing_yaw_defaults_to_zero_not_to_a_crash():
    class NoYaw:
        lat_deg, lon_deg, alt_m_wgs84 = LAT0, LON0, 22.9

    px = [(100.0, 200.0)]
    assert _project(NoYaw(), px) == _project(Pose(yaw=0.0), px)


# --------------------------------------------------------------------------- #
# Never-raise contract                                                         #
# --------------------------------------------------------------------------- #


def test_a_measured_gsd_projects_and_an_absent_one_refuses():
    """Rewritten 2026-09-07 when the FOV fallback was removed.

    It used to assert only that a measured GSD differed from the estimate.
    The estimate was `alt_m_wgs84 * tan(60deg / diagonal)` — an ellipsoidal
    height read as height above ground, times a placeholder FOV — which came
    out ~20x wrong at substation elevations. Differing from it was never the
    property worth holding; refusing to produce it is.
    """
    px = [(0.0, 0.0)]
    assert _perframe_pixel_to_world_coords(px, Pose(), HW, gsd_m_per_px=GSD)
    assert _perframe_pixel_to_world_coords(px, Pose(), HW, gsd_m_per_px=None) is None


@pytest.mark.parametrize("bad_gsd", [0.0, -1.0])
def test_non_positive_gsd_refuses_rather_than_collapsing(bad_gsd):
    """A zero GSD would put every pixel at the pose — 4,127 detections on one
    point, silently.

    The original guard sent this to the FOV estimate. That estimate is gone,
    so the refusal is now the guard, and it is a stronger one: no position at
    all, rather than a position derived from a placeholder.
    """
    px = [(0.0, 0.0)]
    assert _perframe_pixel_to_world_coords(
        px, Pose(), HW, gsd_m_per_px=bad_gsd) is None


def test_no_pose_returns_none_rather_than_raising():
    assert _perframe_pixel_to_world_coords([(1.0, 2.0)], None, HW) is None


def test_pose_without_altitude_returns_none():
    class NoAlt:
        lat_deg, lon_deg, yaw_deg = LAT0, LON0, 0.0
        alt_m_wgs84 = None

    assert _perframe_pixel_to_world_coords([(1.0, 2.0)], NoAlt(), HW) is None


def test_public_polygon_entry_point_never_raises_without_context():
    """Called per-detection in a tight loop: one bad polygon must not kill the
    batch. No geotransform, no pose -> None and a warning."""
    assert pixel_polygon_to_wgs84([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)],
                                  None, None) is None


def test_public_polygon_entry_point_closes_the_ring():
    ring = [(100.0, 100.0), (200.0, 100.0), (200.0, 200.0), (100.0, 200.0)]
    poly = pixel_polygon_to_wgs84(ring, None, None, pose=Pose(),
                                  image_hw=HW, gsd_m_per_px=GSD)
    assert isinstance(poly, Polygon)
    coords = list(poly.exterior.coords)
    assert coords[0] == coords[-1], "ring not closed"
    assert poly.area > 0


def test_degenerate_polygon_returns_none_not_an_exception():
    assert pixel_polygon_to_wgs84([(0.0, 0.0), (1.0, 1.0)], None, None,
                                  pose=Pose(), image_hw=HW) is None


def test_point_entry_point_matches_the_polygon_path():
    """pixel_point_to_wgs84 and pixel_polygon_to_wgs84 must not drift apart —
    they are two doors onto the same maths."""
    px = (137.0, 401.0)
    pt = pixel_point_to_wgs84(px, None, None, pose=Pose(yaw=23.0),
                              image_hw=HW, gsd_m_per_px=GSD)
    assert isinstance(pt, Point)
    lon, lat = _project(Pose(yaw=23.0), [px])[0]
    assert pt.x == pytest.approx(lon)
    assert pt.y == pytest.approx(lat)


# --------------------------------------------------------------------------- #
# Ortho path                                                                   #
# --------------------------------------------------------------------------- #


def test_geotransform_to_affine_maps_gdal_order_correctly():
    """GDAL order is (xoff, xscale, xskew, yoff, yskew, yscale) but Affine takes
    (a, b, c, d, e, f) = (xscale, xskew, xoff, yskew, yscale, yoff). Getting
    this wrong swaps origin and scale, which is silent for a 1.0-scale tile."""
    pytest.importorskip("rasterio")
    gt = (500000.0, 0.5, 0.0, 4000000.0, 0.0, -0.5)
    aff = geotransform_to_affine(gt)
    assert (aff.c, aff.f) == (500000.0, 4000000.0)   # origin
    assert (aff.a, aff.e) == (0.5, -0.5)             # pixel size, y flipped


@pytest.mark.parametrize("bad", [(1, 2, 3), (1, 2, 3, 4, 5, 6, 7), ()])
def test_geotransform_must_be_six_elements(bad):
    pytest.importorskip("rasterio")
    with pytest.raises(ValueError, match="6-element"):
        geotransform_to_affine(bad)


def test_ortho_path_uses_pixel_centres_not_corners():
    """The ortho path adds 0.5 to hit the pixel CENTRE. A half-pixel bias is
    invisible on a 0.5 m ortho but is 1.65 cm of systematic error per pixel at
    thermal GSD, and it compounds with any later resampling."""
    pytest.importorskip("rasterio")
    pytest.importorskip("pyproj")
    gt = (0.0, 1.0, 0.0, 0.0, 0.0, -1.0)
    pt = pixel_point_to_wgs84((10.0, 20.0), gt, "EPSG:4326")
    assert pt is not None
    assert pt.x == pytest.approx(10.5)
    assert pt.y == pytest.approx(-20.5)


def test_ortho_path_takes_precedence_over_pose():
    """Both supplied: the real geotransform must win over the flat-earth
    approximation, or an ortho would silently be georeferenced by pose."""
    pytest.importorskip("rasterio")
    pytest.importorskip("pyproj")
    gt = (0.0, 1.0, 0.0, 0.0, 0.0, -1.0)
    pt = pixel_point_to_wgs84((10.0, 20.0), gt, "EPSG:4326",
                              pose=Pose(), image_hw=HW, gsd_m_per_px=GSD)
    assert pt.x == pytest.approx(10.5)
    assert abs(pt.y - LAT0) > 1.0, "pose path was used despite a geotransform"
