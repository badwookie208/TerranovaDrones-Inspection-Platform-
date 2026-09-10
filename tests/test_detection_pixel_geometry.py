"""Frame-space identity + geometry on ``SolarDetection`` (PR-1 of the
frame-to-frame matching arc).

Why these fields exist: on a non-RTK flight absolute WGS84 position cannot be an
association key — GPS error is 1–3 m against a 1.13 m module pitch, so on block
85 clustering merged 0 of 4,127 detections. PR-0 measured *relative* pose between
consecutive frames at p90 0.46 m, so matching has to happen in frame space, which
requires the frame-space coordinates ``predict()`` used to compute and discard.

The last test in this file is the one that matters most over time: it fails if
any future field is added to ``SolarDetection`` without a decision about whether
the pattern-refinement copy carries it. That copy enumerates fields by hand, and
a silently-dropped field would make refined detections unmatchable while looking
complete.
"""
from __future__ import annotations

import dataclasses
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from shapely.geometry import Polygon

from ml.inference.solar.thermal.record import SolarDetection

# A plausible module box in a 512x640 frame: ~34 x 60 px at 3.3 cm/px.
BOX = [(100.0, 200.0), (160.0, 200.0), (160.0, 234.0), (100.0, 234.0)]
HW = (512, 640)
TS = datetime(2026, 7, 29, 14, 1, 56, tzinfo=timezone.utc)


def _det(**over):
    kw = dict(
        tenant_id="t1",
        mission_id="m1",
        site_id="s1",
        source_type="rjpeg_frame",
        geometry=Polygon([(-102.3, 31.9), (-102.29, 31.9),
                          (-102.29, 31.91), (-102.3, 31.91)]),
        delta_t_c=12.5,
        confidence=0.8,
        pattern_hint="single_cell",
        model_version="hotspot_unet-0.4.0-candidate",
        head_key="hotspot",
        extraction_provenance={"raw_sha256": {"a_T.JPG": "abc123def456789"}},
    )
    kw.update(over)
    return SolarDetection(**kw)


# --------------------------------------------------------------------------- #
# Happy path                                                                   #
# --------------------------------------------------------------------------- #


def test_frame_space_fields_persist_and_derive():
    d = _det(frame_id="abc123def456", frame_timestamp_utc=TS,
             pixel_polygon=BOX, frame_hw=HW)
    assert d.frame_id == "abc123def456"
    assert d.frame_timestamp_utc == TS
    assert d.pixel_polygon == BOX
    assert d.frame_hw == HW
    assert d.pixel_bbox == (100.0, 200.0, 160.0, 234.0)
    assert d.pixel_centroid == (130.0, 217.0)
    assert d.has_pixel_geometry is True
    assert d.is_frame_matchable is True


def test_absent_by_default_and_not_matchable():
    """The whole point of Optional here: a record that cannot say which frame it
    came from must report that, not be silently treated as matchable."""
    d = _det()
    assert d.frame_id is None
    assert d.frame_timestamp_utc is None
    assert d.pixel_polygon is None
    assert d.frame_hw is None
    assert d.pixel_bbox is None
    assert d.pixel_centroid is None
    assert d.has_pixel_geometry is False
    assert d.is_frame_matchable is False


@pytest.mark.parametrize("missing", ["frame_id", "frame_timestamp_utc"])
def test_matchability_needs_identity_AND_adjacency(missing):
    """A partially-populated record is the dangerous case: it looks populated.

    The matcher needs BOTH which frame (``frame_id``) and when (adjacency —
    only frames close in time have the small relative-pose error that makes
    matching work). Either alone is not enough.
    """
    kw = {"frame_id": "abc123def456", "frame_timestamp_utc": TS}
    kw[missing] = None
    assert _det(**kw).is_frame_matchable is False


def test_matchability_does_NOT_require_pixel_geometry():
    """Deliberate: PR-1 gated matchability on pixel geometry, but the matcher
    associates WGS84 centroids scoped to near-neighbour frames and never
    reprojects into pixel space. Requiring pixels here would reject records the
    matcher can handle."""
    d = _det(frame_id="abc123def456", frame_timestamp_utc=TS)
    assert d.has_pixel_geometry is False
    assert d.is_frame_matchable is True


@pytest.mark.parametrize("missing", ["pixel_polygon", "frame_hw"])
def test_pixel_geometry_needs_both_halves(missing):
    kw = {"pixel_polygon": BOX, "frame_hw": HW}
    kw[missing] = None
    assert _det(**kw).has_pixel_geometry is False


# --------------------------------------------------------------------------- #
# Frame timestamp — adjacency, deliberately NOT ordering                       #
# --------------------------------------------------------------------------- #


def test_naive_timestamp_is_normalised_to_utc_not_rejected():
    """The extractor derives this from EXIF, which carries no zone. Mixing naive
    and aware datetimes would make subtraction raise mid-run, so a naive value is
    assumed UTC — a no-op for differences within one flight."""
    d = _det(frame_timestamp_utc=datetime(2026, 7, 29, 14, 1, 55))
    assert d.frame_timestamp_utc.tzinfo is timezone.utc
    assert d.frame_timestamp_utc == datetime(
        2026, 7, 29, 14, 1, 55, tzinfo=timezone.utc
    )


def test_aware_timestamp_is_preserved_unchanged():
    d = _det(frame_timestamp_utc=TS)
    assert d.frame_timestamp_utc == TS


@pytest.mark.parametrize("bad", ["2026-07-29T14:01:55", 1785000000, 3.5])
def test_non_datetime_timestamp_rejected(bad):
    """An ISO string would silently compare and subtract wrongly (or raise deep
    in the matcher); reject it at construction."""
    with pytest.raises(ValueError, match="frame_timestamp_utc"):
        _det(frame_timestamp_utc=bad)


def test_timestamps_are_subtractable_across_records():
    """The only operation the matcher performs on this field. Guards against a
    naive/aware mix, which raises TypeError rather than returning a wrong
    answer — and would do so mid-flight, not at construction."""
    a = _det(frame_timestamp_utc=datetime(2026, 7, 29, 14, 1, 55))  # naive
    b = _det(frame_timestamp_utc=TS)                                 # aware
    delta = abs((b.frame_timestamp_utc - a.frame_timestamp_utc).total_seconds())
    assert delta == 1.0


def test_timestamp_round_trips_through_json():
    d = _det(frame_timestamp_utc=TS)
    loaded = json.loads(json.dumps(d.to_dict()))
    assert datetime.fromisoformat(loaded["frame_timestamp_utc"]) == TS


def test_pixel_polygon_survives_json_round_trip():
    d = _det(frame_id="abc123def456", pixel_polygon=BOX, frame_hw=HW)
    loaded = json.loads(json.dumps(d.to_dict()))
    assert loaded["frame_id"] == "abc123def456"
    assert loaded["frame_hw"] == [512, 640]
    # json.load yields lists; the values must still compare equal to the source.
    assert [tuple(p) for p in loaded["pixel_polygon"]] == BOX


def test_to_dict_emits_nulls_when_absent():
    out = _det().to_dict()
    for key in ("frame_id", "pixel_polygon", "frame_hw"):
        assert key in out, f"{key} missing from to_dict — it would never persist"
        assert out[key] is None


def test_tuple_input_is_normalised_to_list_of_tuples():
    """Accepts any sequence of pairs (numpy rows, tuples) but stores one shape,
    so equality comparisons downstream are not shape-sensitive."""
    d = _det(pixel_polygon=tuple([list(p) for p in BOX]), frame_hw=HW)
    assert d.pixel_polygon == BOX
    assert all(isinstance(p, tuple) for p in d.pixel_polygon)


# --------------------------------------------------------------------------- #
# Validation                                                                   #
# --------------------------------------------------------------------------- #


def test_wgs84_degrees_stored_as_pixels_is_rejected():
    """THE bug class this guards. A module spans ~1e-5 degrees but tens of
    pixels, so a sub-pixel ring in both axes cannot be a pixel ring.

    Note a bounds check would NOT catch this: longitude -102.3 sits comfortably
    inside a 640-px-wide frame's tolerance."""
    degrees = [(-102.3, 31.9), (-102.29999, 31.9),
               (-102.29999, 31.90001), (-102.3, 31.90001)]
    with pytest.raises(ValueError, match="less than one pixel"):
        _det(pixel_polygon=degrees, frame_hw=HW)


def test_edge_module_overhang_is_allowed():
    """Regression: `crop_box_px` uses cv2.boxPoints on a ROTATED rect, so a
    module at the frame edge legitimately has corners outside the frame. An
    earlier draft of this validation rejected those, which would have dropped
    real edge modules — the opposite of the goal."""
    overhang = [(-12.0, -8.0), (48.0, -8.0), (48.0, 26.0), (-12.0, 26.0)]
    d = _det(pixel_polygon=overhang, frame_hw=HW)
    assert d.pixel_polygon == overhang

    far_side = [(620.0, 500.0), (680.0, 500.0), (680.0, 534.0), (620.0, 534.0)]
    assert _det(pixel_polygon=far_side, frame_hw=HW).pixel_polygon == far_side


def test_grossly_out_of_frame_is_rejected():
    absurd = [(5000.0, 200.0), (5060.0, 200.0), (5060.0, 234.0), (5000.0, 234.0)]
    with pytest.raises(ValueError, match="far outside"):
        _det(pixel_polygon=absurd, frame_hw=HW)


def test_bounds_are_not_checked_without_frame_hw():
    """frame_hw is what makes bounds meaningful; without it only structure and
    the degenerate-extent check apply."""
    absurd = [(5000.0, 200.0), (5060.0, 200.0), (5060.0, 234.0), (5000.0, 234.0)]
    assert _det(pixel_polygon=absurd).pixel_polygon == absurd


def test_too_few_points_rejected():
    with pytest.raises(ValueError, match="at least 3 points"):
        _det(pixel_polygon=[(1.0, 2.0), (3.0, 4.0)], frame_hw=HW)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_coordinate_rejected(bad):
    ring = [(100.0, 200.0), (bad, 200.0), (160.0, 234.0), (100.0, 234.0)]
    with pytest.raises(ValueError, match="non-finite"):
        _det(pixel_polygon=ring, frame_hw=HW)


@pytest.mark.parametrize("bad", ["nope", [1, 2, 3], [(1,), (2,), (3,)]])
def test_malformed_pixel_polygon_rejected(bad):
    with pytest.raises(ValueError, match="pixel_polygon"):
        _det(pixel_polygon=bad, frame_hw=HW)


@pytest.mark.parametrize("bad", [(0, 640), (-512, 640), (512,), (512, 640, 3),
                                 (512.5, 640.0)])
def test_malformed_frame_hw_rejected(bad):
    with pytest.raises(ValueError, match="frame_hw"):
        _det(pixel_polygon=BOX, frame_hw=bad)


# --------------------------------------------------------------------------- #
# The refinement copy must not silently drop fields                            #
# --------------------------------------------------------------------------- #

# Every field of SolarDetection, split by what _with_refined_hint does to it.
# A field in neither set is an unmade decision, which is what the guard catches.
_REFINE_TRANSFORMS = {"pattern_hint", "model_version"}
_REFINE_PRESERVES = {
    "crop_fabricated_fraction",
    "crop_grid_version",
    "tenant_id", "mission_id", "site_id", "source_type", "geometry",
    "delta_t_c", "confidence", "head_key", "extraction_provenance", "crs",
    "centroid_lat", "centroid_lon", "peak_temp_c", "baseline_temp_c",
    "module_id", "inverter_id", "string_id", "rgb_thumbnail",
    # Which physical MODULE, across every frame that saw it. Refinement
    # relabels the pattern; it does not re-observe, so the track is
    # unchanged. `module_id` beside it is FRAME-local and names one
    # observation — both are carried, they answer different questions.
    "track_id",
    # How many hot regions the crop held, and how far apart. Refinement
    # relabels the pattern; it does not re-read the crop, so both are
    # unchanged. Diagnostic only — nothing branches on them.
    "n_hot_components", "hot_component_gap_m",
    "thermal_thumbnail", "frame_id", "frame_timestamp_utc", "pixel_polygon",
    "frame_hw", "detection_id", "created_at_utc", "affected_module_count",
    "affected_module_count_max",
    # Where inside the crop the head fired. Refinement relabels the pattern; it
    # does not move the blob, so this is PRESERVED rather than transformed.
    "defect_bbox_crop_px",
    # Which file the frame came from. Refinement relabels; it does not re-shoot.
    "source_frame_name",
    # P(artifact) from the rejector. Refinement relabels the pattern; it does not
    # re-read the crop the score was computed from, so it is PRESERVED.
    "artifact_score",
    # 🔴 MUST travel with the score it attributes. `tnv.suppression.usable_scores`
    # drops any score whose rejector version does not match the loaded model, and
    # an UNATTRIBUTED score is dropped too. So a refinement that carried
    # `artifact_score` forward while losing this would silently make the finding
    # unsuppressible - it would look scored and behave unscored.
    "artifact_rejector_version",
    # 🔴 AND THE MAPPING THAT PRODUCED THE RGB CROP THE SCORE WAS READ OFF.
    # Same argument as the rejector version one line up, one axis over: 13 of
    # the 54 features come from the warped visible crop, and a refinement that
    # carried the score while losing this would leave the record reading as
    # pre-#812 — so its score would be discarded by a checkpoint that in fact
    # produced it. Refinement relabels the pattern; it does not re-warp.
    "visible_mapping_version",
    # Which sub-string band the geometry rule measured. Refinement relabels the
    # pattern; it does not re-measure the crop.
    "submodule_band",
    # Which detect-layer RGB gate flagged the crop. Refinement relabels the
    # pattern; it does not re-run the gate, and the flag describes the CROP not
    # the classification. PRESERVED.
    "rgb_gate_hint",
    # The same-frame excess the uniform gate measured. Refinement relabels the
    # pattern; it does not re-measure the frame. PRESERVED.
    "same_frame_excess_k",
}


def _fully_populated() -> SolarDetection:
    """Every field set to a DISTINCTIVE non-default value.

    Non-default matters: if a field defaults to None and the copy drops it, a
    default-valued source would compare equal and the test would pass while the
    field was being lost.
    """
    return _det(
        peak_temp_c=61.25,
        baseline_temp_c=48.75,
        module_id="abc123def456:r1m7",
        inverter_id="inv-3",
        string_id="str-11",
        rgb_thumbnail="thumbs/x_rgb.png",
        thermal_thumbnail="thumbs/x_therm.png",
        frame_id="abc123def456",
        frame_timestamp_utc=TS,
        pixel_polygon=BOX,
        frame_hw=HW,
        # Distinctive and non-default, per this function's docstring: left at
        # None, a dropped copy would compare equal and the guard would pass.
        defect_bbox_crop_px=(41, 57, 96, 118),
        source_frame_name="DJI_20260811141930_0001_T.JPG",
        # Non-default for the same reason: at None, a refined copy that dropped
        # it would compare equal and the smeared-crop gate would silently stop
        # applying to refined detections.
        crop_fabricated_fraction=0.037,
        affected_module_count=31,
        # 🔴 Both non-default, and that is the whole point. Until 2026-08-25 this
        # fixture left them at None, so the loop below compared None to None and
        # passed while `_with_refined_hint` was DROPPING the version stamp — a
        # refined finding carried a score no longer attributable to any model,
        # which `tnv.suppression.usable_scores` discards, making it permanently
        # unsuppressible. A preserved-field guard whose fixture uses defaults is
        # not a guard.
        artifact_score=0.9137,
        artifact_rejector_version="artifact_rejector-0.3.0-candidate",
        submodule_band="two_thirds",
        # Non-default for the same reason as the two above. Left at None this
        # would compare None to None while `_with_refined_hint` dropped the grid
        # identity, and a module_id whose grid is unknown is exactly the state
        # the version guard exists to prevent.
        crop_grid_version="cropgrid-9.9.9+dims:1.130x2.280",
        # Non-default for the same reason as the two above: left at None this
        # would compare None to None and pin nothing.
        rgb_gate_hint="ground",
        # Non-default for the same reason, and with a sharper edge: None is a
        # MEANINGFUL value for this field ("no in-frame reference"), so a
        # fixture that left it at None would compare the dropped value to the
        # value that means something else entirely.
        same_frame_excess_k=4.62,
        crs="EPSG:4326",
        detection_id=uuid4(),
        created_at_utc=datetime(2026, 7, 29, 18, 30, tzinfo=timezone.utc),
    )


def test_field_split_is_exhaustive_and_the_enumeration_is_not_empty():
    """Anti-vacuity + drift guard.

    The vacuity half matters because this whole test rests on
    ``dataclasses.fields`` returning something; if it ever returns an empty
    tuple the set comparison below passes trivially while checking nothing.
    (That exact failure mode killed three other guards in this repo.)
    """
    names = {f.name for f in dataclasses.fields(SolarDetection)}
    assert len(names) >= 25, f"only {len(names)} fields enumerated — sanity"
    for sentinel in ("tenant_id", "geometry", "pixel_polygon", "frame_id",
                     "frame_timestamp_utc"):
        assert sentinel in names, f"enumeration lost {sentinel}"

    classified = _REFINE_PRESERVES | _REFINE_TRANSFORMS
    unclassified = names - classified
    assert not unclassified, (
        f"New SolarDetection field(s) {sorted(unclassified)} are not classified "
        "here. Decide whether pattern_classifier._with_refined_hint should carry "
        "them (add to _REFINE_PRESERVES and to that function) or deliberately "
        "change them (add to _REFINE_TRANSFORMS). A dropped field makes refined "
        "detections unmatchable across frames while looking complete."
    )
    assert not classified - names, (
        f"stale entries {sorted(classified - names)} — field(s) removed from "
        "SolarDetection but still listed here"
    )


def test_refinement_preserves_every_field_it_should():
    pytest.importorskip("torch")
    from ml.inference.solar.thermal.models.pattern_classifier import (
        _with_refined_hint,
    )

    src = _fully_populated()
    out = _with_refined_hint(src, "sub_string", "pattern_classifier-0.1.0")

    for name in sorted(_REFINE_PRESERVES):
        assert getattr(out, name) == getattr(src, name), (
            f"_with_refined_hint dropped or altered {name!r}: "
            f"{getattr(src, name)!r} -> {getattr(out, name)!r}"
        )

    # And the two it is supposed to change, actually changed.
    assert out.pattern_hint == "sub_string"
    assert out.model_version != src.model_version
    assert "pattern_classifier-0.1.0" in out.model_version

    # Still matchable after refinement — the reason this test exists.
    assert out.is_frame_matchable is True


def test_to_dict_emits_EVERY_field_of_the_dataclass():
    """⛔ Anti-drift guard, added after `rgb_gate_hint` shipped missing from
    `to_dict` — the only field of the dataclass that was absent.

    `tnv.detect` writes `analysis/solar_detections.json` from `to_dict`, so a
    field missing here is destroyed at the process boundary: the review queue,
    the training corpus, `tnv/screening.py` and the operator GUI all read the
    JSON, not the object. Nothing validated the field set, so it failed silently
    and the annotation simply did not exist downstream.

    Compares NAMES, not values, so it cannot be satisfied by a `None`.
    """
    import inspect
    import re

    names = {f.name for f in dataclasses.fields(SolarDetection)}
    assert len(names) >= 25, f"only {len(names)} fields enumerated — sanity"

    src = inspect.getsource(SolarDetection.to_dict)
    emitted = set(re.findall(r'"([a-z_0-9]+)":', src))
    assert emitted, "no keys parsed out of to_dict — the guard would be vacuous"

    missing = names - emitted
    assert not missing, (
        f"SolarDetection field(s) {sorted(missing)} are never written by "
        f"to_dict(), so they cannot survive `analysis/solar_detections.json`. "
        f"Add them, or if a field is deliberately transient say so here."
    )
