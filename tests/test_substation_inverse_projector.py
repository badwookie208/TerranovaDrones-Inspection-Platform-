"""The substation thermal head can measure a component again.

`_polygon_pixel_bbox` returned `None` unconditionally, so the head skipped
every component and **could not emit a record on any input** — no
`peak_temp_c`, no `delta_t_phase_c`, no NETA `severity_tier`, for anything in
the yard, regardless of what was wrong with it.

That refusal was correct. What it replaced ignored the polygon entirely and
returned a fixed rectangle at the centre of the frame, so every component was
priced off the same window: a real fault anywhere but the middle read as
ambient, and it did not fail — it produced a well-formed, plausible temperature
that flowed into a customer deliverable. Refusing was right *until there was
something honest to return*.

`geo.transform._perframe_world_to_pixel_coords` is that something: the exact
inverse of the forward projection, so a polygon the component classifier
produced from a frame maps back to the pixels it came from.

⚠️ The two properties that matter most here are both about **not over-reading**:
`peak_temp_c` is a MAX over the window, so a window larger than the component
reports a neighbour's heat as this component's — and a crew is sent to the
wrong apparatus while the real fault keeps running. Bigger is not safer.
"""

import math
from types import SimpleNamespace

import numpy as np
import pytest

shapely = pytest.importorskip("shapely.geometry")
Polygon = shapely.Polygon

from geo.transform import (  # noqa: E402
    _perframe_pixel_to_world_coords,
    _perframe_world_to_pixel_coords,
)
from ml.inference.substation.models.thermal_anomaly_detector import (  # noqa: E402
    ThermalAnomalyDetector,
    _polygon_pixel_bbox,
)


HW = (512, 640)
GSD = 0.013186813186813187  # M3T at 10 m standoff


def _pose(yaw=0.0, **kw):
    base = dict(lat_deg=40.12, lon_deg=-82.9, alt_m_wgs84=226.0,
                yaw_deg=yaw, gsd_m_per_px=GSD, bay_name="Bay 4")
    base.update(kw)
    return SimpleNamespace(**base)


def _component(px_poly, pose, cid="c1", material="porcelain_insulator"):
    """A component polygon in WGS84, produced exactly as the classifier does."""
    world = _perframe_pixel_to_world_coords(px_poly, pose, HW, gsd_m_per_px=GSD)
    return SimpleNamespace(
        component_material=material, component_class="insulator",
        geometry=Polygon(world), detection_id=cid, confidence=0.8,
    )


# --------------------------------------------------------------------------
# The projector round-trips
# --------------------------------------------------------------------------

@pytest.mark.parametrize("yaw", [0.0, 37.5, 122.0, 271.3, 359.9])
def test_the_round_trip_is_exact_on_every_heading(yaw):
    """Both directions share the same flat-earth approximation, so the error
    cancels rather than accumulating. A residual here means the inverse is not
    the inverse."""
    pose = _pose(yaw)
    px_in = [(0.0, 0.0), (320.0, 256.0), (639.0, 511.0), (100.0, 400.0)]
    world = _perframe_pixel_to_world_coords(px_in, pose, HW, gsd_m_per_px=GSD)
    back = _perframe_world_to_pixel_coords(world, pose, HW, gsd_m_per_px=GSD)
    for (ax, ay), (bx, by) in zip(px_in, back):
        assert math.isclose(ax, bx, abs_tol=1e-4)
        assert math.isclose(ay, by, abs_tol=1e-4)


def test_the_inverse_refuses_without_a_scale():
    """Symmetric with the forward direction, which refuses on the same
    condition rather than deriving a scale from the altitude field."""
    assert _perframe_world_to_pixel_coords(
        [(-82.9, 40.12)], _pose(), HW, gsd_m_per_px=None) is None
    assert _perframe_world_to_pixel_coords(
        [(-82.9, 40.12)], None, HW, gsd_m_per_px=GSD) is None


# --------------------------------------------------------------------------
# The bbox is the component's, not something larger
# --------------------------------------------------------------------------

@pytest.mark.parametrize("yaw", [0.0, 37.5, 122.0])
def test_the_bbox_recovers_the_component_not_its_lonlat_bounds(yaw):
    """The failure this test exists for.

    Using `polygon.bounds` — axis-aligned in lon/lat — against a yaw-rotated
    frame gave a 118x118 px window for a 60x60 px component on a 37.5 deg
    heading: nearly four times the area. `peak_temp_c` is a MAX, so that
    window reads a neighbour's heat.
    """
    pose = _pose(yaw)
    comp = _component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)],
                      pose)
    r0, c0, r1, c1 = _polygon_pixel_bbox(comp.geometry, HW, pose=pose,
                                         gsd_m_per_px=GSD)
    # +-1 px of slack for the floor/ceil at the edges; not 4x the area.
    assert 99 <= r0 <= 101 and 159 <= r1 <= 161, (r0, r1)
    assert 199 <= c0 <= 201 and 259 <= c1 <= 261, (c0, c1)


@pytest.mark.parametrize("missing", ["pose", "gsd"])
def test_the_bbox_refuses_when_it_cannot_answer_honestly(missing):
    pose = _pose()
    comp = _component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)],
                      pose)
    kw = dict(pose=pose, gsd_m_per_px=GSD)
    kw["pose" if missing == "pose" else "gsd_m_per_px"] = None
    assert _polygon_pixel_bbox(comp.geometry, HW, **kw) is None


def test_a_polygon_from_a_different_frame_is_refused():
    """Entirely outside the array means the polygon did not come from this
    frame. An empty window would be read downstream as "measured, found
    nothing" — the failure path producing the value that means fine."""
    pose = _pose()
    far = SimpleNamespace(lat_deg=31.9, lon_deg=-102.1, alt_m_wgs84=226.0,
                          yaw_deg=0.0, gsd_m_per_px=GSD)
    comp = _component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)],
                      far)
    assert _polygon_pixel_bbox(comp.geometry, HW, pose=pose,
                               gsd_m_per_px=GSD) is None


def test_none_geometry_is_refused():
    assert _polygon_pixel_bbox(None, HW, pose=_pose(), gsd_m_per_px=GSD) is None


# --------------------------------------------------------------------------
# The head, end to end
# --------------------------------------------------------------------------

def _run_head(data, comps, pose):
    det = ThermalAnomalyDetector.__new__(ThermalAnomalyDetector)
    stats: dict = {}
    out = det.predict(
        data, pose, {},
        tenant_id="t", mission_id="m", site_id="s", model_version="v",
        nerc_cip_classification="public", bay_id="Bay 4", bay_name="Bay 4",
        voltage_level_kv=138.0,
        load_context=SimpleNamespace(inspection_load_class="full_load",
                                     load_percent=65.0),
        ambient=SimpleNamespace(air_temp_c=25.0),
        assumed_emissivity_value=0.9, component_detections=comps, stats=stats,
    )
    return out, stats


def test_the_head_now_measures_every_component_it_is_given():
    """Was 0 of N. The single number this whole change is about."""
    pose = _pose(37.5)
    comps = [
        _component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)], pose, "A"),
        _component([(300., 100.), (360., 100.), (360., 160.), (300., 160.)], pose, "B"),
        _component([(400., 100.), (460., 100.), (460., 160.), (400., 160.)], pose, "C"),
    ]
    data = np.full(HW, 25.0, dtype="float32")
    out, stats = _run_head(data, comps, pose)
    assert stats["components_seen"] == 3
    assert stats["components_measured"] == 3
    assert stats["components_skipped_no_bbox"] == 0
    assert len(out) == 3


def test_an_off_centre_fault_is_found_and_graded():
    """The property the centre-of-frame version could not have.

    The fault is planted at rows 110-150 / cols 210-250. The frame centre is
    (256, 320). Under the old code this window read ambient and the component
    graded clean.
    """
    pose = _pose(37.5)
    comps = [
        _component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)], pose, "A"),
        _component([(300., 100.), (360., 100.), (360., 160.), (300., 160.)], pose, "B"),
        _component([(400., 100.), (460., 100.), (460., 160.), (400., 160.)], pose, "C"),
    ]
    data = np.full(HW, 25.0, dtype="float32")
    data[110:150, 210:250] = 90.0          # 65 K over ambient, off-centre

    out, _ = _run_head(data, comps, pose)
    hot = [d for d in out if d.peak_temp_c > 60.0]
    cool = [d for d in out if d.peak_temp_c <= 60.0]
    assert len(hot) == 1 and len(cool) == 2

    d = hot[0]
    # Read back a little under the planted 90 C: the two-pass emissivity
    # correction moves it, which is the correction working, not an error.
    assert 85.0 < d.peak_temp_c < 90.0
    assert d.delta_t_phase_c is not None and d.delta_t_phase_c > 40.0
    assert d.severity_tier == "critical"
    assert all(c.severity_tier in (None, "none") for c in cool)


def test_the_measurement_is_position_dependent():
    """The single most direct refutation of the centre-of-frame behaviour.

    Same component, same array, fault moved. If the reading does not move with
    it, the head is not looking where it says it is.
    """
    pose = _pose()
    comp_a = _component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)],
                        pose, "A")
    comp_b = _component([(400., 300.), (460., 300.), (460., 360.), (400., 360.)],
                        pose, "B")

    on_a = np.full(HW, 25.0, dtype="float32"); on_a[110:150, 210:250] = 90.0
    on_b = np.full(HW, 25.0, dtype="float32"); on_b[310:350, 410:450] = 90.0

    out_a, _ = _run_head(on_a, [comp_a, comp_b], pose)
    out_b, _ = _run_head(on_b, [comp_a, comp_b], pose)
    peaks_a = [round(d.peak_temp_c, 1) for d in out_a]
    peaks_b = [round(d.peak_temp_c, 1) for d in out_b]
    assert peaks_a != peaks_b, (peaks_a, peaks_b)
    # And the hot one is the one the fault was actually on.
    assert peaks_a[0] > peaks_a[1]
    assert peaks_b[1] > peaks_b[0]


def test_a_head_with_no_scale_still_emits_nothing():
    """The refusal survives. A pose without a GSD must not start guessing
    again just because the projector now exists."""
    pose = _pose()
    comps = [_component([(200., 100.), (260., 100.), (260., 160.), (200., 160.)],
                        pose, "A")]
    pose_no_gsd = _pose(); pose_no_gsd.gsd_m_per_px = None
    data = np.full(HW, 25.0, dtype="float32")
    out, stats = _run_head(data, comps, pose_no_gsd)
    assert out == []
    assert stats["components_measured"] == 0
    assert stats["components_skipped_no_bbox"] == 1
