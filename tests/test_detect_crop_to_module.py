"""Crop-to-module path: segment -> subdivide -> classify each module.

WHY THIS PATH EXISTS, measured on the real 2026-07-14 Permian flight: the
full-frame rjpeg path put **100% of 24,462 detections on hot desert** and not one
on a panel. HotspotUNet is trained on IRSAD single-module chips resized to
256x256; production fed it 640x512 frames where a module is ~26x52 px. That is a
CONTENT mismatch (mostly ground) and a ~10x SCALE mismatch, and the head
faithfully found the hottest thing present, which is dirt.

These lock the WIRING, not the model's skill. Whether HotspotUNet is any good at
finding real defects is Phase 4's gold set; crop-to-module removes an EXCUSE, not
necessarily a defect.
"""
from __future__ import annotations

import importlib
from datetime import datetime, timezone

import numpy as np
import pytest

pytest.importorskip("cv2")
pytest.importorskip("torch")

from thermography.extract.solar.contract import SolarThermalExtraction  # noqa: E402

sdetect = importlib.import_module("ml.inference.solar.thermal.detect")


# --------------------------------------------------------------------------- #
# Fixtures                                                                      #
# --------------------------------------------------------------------------- #


class _Pose:
    lat_deg = 31.9
    lon_deg = -102.3
    alt_m_wgs84 = 30.566
    yaw_deg = 0.0


def _extraction(*, source_type="rjpeg_frame", sha="deadbeefcafe0123", data=None):
    if data is None:
        data = np.full((512, 640), 40.0, dtype=np.float32)
    return SolarThermalExtraction(
        source_type=source_type,
        data=data,
        crs=None if source_type == "rjpeg_frame" else "EPSG:32613",
        geotransform=None if source_type == "rjpeg_frame" else (0, 1, 0, 0, 0, -1),
        tile_bounds=None if source_type == "rjpeg_frame" else (0.0, 0.0, 640.0, 512.0),
        gsd_m_per_px=0.044,
        capture_timestamp_utc=datetime(2026, 7, 14, 12, 0, tzinfo=timezone.utc),
        capture_pose=_Pose() if source_type == "rjpeg_frame" else None,
        ambient=None,
        calibration=None,
        quality_flags=[],
        provenance={
            "raw_paths": ["DJI_20260714120000_0001_T.JPG"],
            "raw_sha256": {"DJI_20260714120000_0001_T.JPG": sha},
            "extractor_version": "thermography.extract.solar.rjpeg-1.0.0-prod",
            "extractor_params": {},
            "tenant_id": "t1",
            "site_id": "s1",
            "mission_id": "m1",
        },
    )


class _FakeSegmenter:
    """Two horizontal panel rows, 54 px deep - the real measured row depth."""

    def segment(self, temp_array):
        m = np.zeros(temp_array.shape, dtype=bool)
        m[100:154, 50:450] = True
        m[300:354, 50:450] = True
        return m


class _FakeHead:
    """Records each `predict` call. Reports every module defective by default."""

    def __init__(self, detect_on=None, delta_t_c=15.0, pattern_hint="single_cell"):
        self.calls = []
        self._detect_on = detect_on or (lambda i: True)
        self._dt = delta_t_c
        self._hint = pattern_hint

    def predict(self, temp_array, geotransform, crs, gsd, prov, **kw):
        from shapely.geometry import Polygon

        from ml.inference.solar.thermal.record import SolarDetection

        i = len(self.calls)
        self.calls.append({"shape": temp_array.shape, "gsd": gsd,
                           "mv": kw["model_version"], "gt": geotransform})
        if not self._detect_on(i):
            return []
        return [SolarDetection(
            tenant_id=kw["tenant_id"], mission_id=kw["mission_id"],
            site_id=kw["site_id"], source_type=kw["source_type"],
            # A crop-pixel polygon wearing an EPSG:4326 label: latitude 200 is
            # not a place. This is exactly what the identity transform returns.
            geometry=Polygon([(10, 10), (200, 10), (200, 200), (10, 200)]),
            delta_t_c=self._dt, confidence=0.9, pattern_hint=self._hint,
            model_version=kw["model_version"], head_key="hotspot",
            extraction_provenance=prov, peak_temp_c=40.5 + self._dt, baseline_temp_c=40.5,
        )]


@pytest.fixture(autouse=True)
def _clear_caches():
    sdetect._HEADS.clear()
    sdetect._SEGMENTER.clear()
    yield
    sdetect._HEADS.clear()
    sdetect._SEGMENTER.clear()


def _wire(monkeypatch, head, segmenter=None):
    seg = _FakeSegmenter() if segmenter is None else segmenter
    monkeypatch.setattr(sdetect, "_get_head",
                        lambda k: head if k == "hotspot" else None)
    monkeypatch.setattr(sdetect, "_get_segmenter", lambda: seg)


# --------------------------------------------------------------------------- #
# The head is fed a MODULE, not a frame                                         #
# --------------------------------------------------------------------------- #


def test_head_receives_module_crops_not_the_full_frame(monkeypatch):
    """THE fix. The head must never see 512x640 on this path - that input is
    what produced 24,462 detections on desert."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    sdetect.detect(_extraction())
    assert head.calls, "head was never called"
    shapes = {c["shape"] for c in head.calls}
    assert shapes == {(256, 256)}, f"head saw non-crop shapes: {shapes}"


def test_one_call_per_module_not_per_row(monkeypatch):
    """400 px of row at ~26.8 px pitch is ~15 modules, x2 rows ~= 30 crops."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    sdetect.detect(_extraction())
    assert 26 <= len(head.calls) <= 34, f"{len(head.calls)} crops"


def test_crop_gsd_is_the_module_scale_not_the_frame_scale(monkeypatch):
    """The head sizes its single-cell-vs-cluster hint by area = px * gsd**2.
    Passing the FRAME gsd (0.044) for a crop where one module fills 256 px would
    inflate every area ~50x and call every hotspot a cluster."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    sdetect.detect(_extraction())
    gsd = head.calls[0]["gsd"]
    assert gsd == pytest.approx(float(np.sqrt(2.28 * 1.13)) / 256, rel=1e-6)
    assert gsd < 0.044 / 5


# --------------------------------------------------------------------------- #
# The fake geometry must not escape                                             #
# --------------------------------------------------------------------------- #


def test_emitted_geometry_is_the_module_box_on_earth_not_crop_pixels(monkeypatch):
    """The head is handed an identity transform so its polygons survive, which
    means they come back as crop pixels labelled EPSG:4326 - latitude 200. That
    must NOT reach the record: the emitted geometry is rebuilt from the module's
    box in FRAME pixels, projected through the frame's own pose."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert dets
    for d in dets:
        assert -90 <= d.centroid_lat <= 90, f"lat {d.centroid_lat} is not a place"
        assert -180 <= d.centroid_lon <= 180
        assert abs(d.centroid_lat - _Pose.lat_deg) < 0.01, "not near the drone"


def test_modules_land_in_different_places(monkeypatch):
    """The trap this path invites: predict() georeferences using image_hw and the
    pose, so feeding it crops would project EVERY module to the frame centre -
    30 detections stacked on one point, silently."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    pts = {(round(d.centroid_lat, 7), round(d.centroid_lon, 7)) for d in dets}
    assert len(pts) > 1, "every module projected to the same point"


# --------------------------------------------------------------------------- #
# Module identity                                                               #
# --------------------------------------------------------------------------- #


def test_module_id_is_namespaced_to_the_frame(monkeypatch):
    """`ModuleCrop.module_key` is frame-LOCAL: "r0m3" exists in all 1,973 frames
    of a flight. Emitting it raw would let any consumer that groups by module_id
    merge unrelated modules into one - an undercount that looks like a result."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    a = sdetect.detect(_extraction(sha="aaaa1111bbbb2222"))
    b = sdetect.detect(_extraction(sha="cccc3333dddd4444"))
    ids_a = {d.module_id for d in a}
    ids_b = {d.module_id for d in b}
    assert ids_a and ids_b
    assert not (ids_a & ids_b), "module ids collide across frames"
    assert all(i.startswith("aaaa1111bbbb:") for i in ids_a)


def test_module_ids_are_unique_within_a_frame(monkeypatch):
    head = _FakeHead()
    _wire(monkeypatch, head)
    ids = [d.module_id for d in sdetect.detect(_extraction())]
    assert len(ids) == len(set(ids))


def test_every_module_id_carries_the_grid_that_produced_it(monkeypatch):
    """`module_id` is `r{row}m{index_in_row}` — an INDEX INTO A GRID. Emitting it
    without the grid identity leaves `tnv.verdicts` unable to tell a re-keyed
    grid from the original, so a verdict recorded on the old grid joins onto
    different glass with no error. This is the HOTSPOT path; the sub-module path
    has the same assertion in test_submodule_geometry.py."""
    from ml.inference.solar.thermal.module_crops import crop_grid_version

    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = [d for d in sdetect.detect(_extraction()) if d.module_id]
    assert dets, "fixture produced no module-keyed detections — nothing asserted"
    expected = crop_grid_version(None)
    assert all(d.crop_grid_version == expected for d in dets), (
        "a detection carries a module_id but not the grid it indexes into: "
        f"{sorted({d.crop_grid_version for d in dets})}"
    )


def test_frame_key_reads_the_contract_dict_shape_not_the_filename():
    """raw_sha256 is dict[path -> sha] per the extraction contract, and rjpeg.py
    builds it that way. A str-only check silently downgrades to filenames, and
    DJI restarts its frame counter per card."""
    assert sdetect._frame_key(
        {"raw_sha256": {"a.JPG": "abcdef0123456789"}}) == "abcdef012345"
    # Filename fallback: weaker, but better than losing module identity.
    assert sdetect._frame_key({"raw_paths": ["x/DJI_0001_T.JPG"]}) == "DJI_0001_T"
    assert sdetect._frame_key({}) is None


def test_no_frame_key_yields_null_module_id_not_a_colliding_one(monkeypatch):
    """Without a frame key the honest answer is "no id" - a frame-local key
    would collide across frames and merge distinct modules."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    ex = _extraction()
    ex.provenance.pop("raw_sha256")
    ex.provenance.pop("raw_paths")
    assert all(d.module_id is None for d in sdetect.detect(ex))


# --------------------------------------------------------------------------- #
# Frame-space geometry for cross-frame matching (frame-to-frame arc, PR-1)      #
# --------------------------------------------------------------------------- #


def test_emitted_records_carry_frame_space_geometry(monkeypatch):
    """Absolute WGS84 cannot associate a module across frames on a non-RTK
    flight (1-3 m GPS error vs 1.13 m pitch - block 85 merged 0 of 4,127). The
    matcher works in frame space, so the record has to carry it."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction(sha="aaaa1111bbbb2222"))
    assert dets
    for d in dets:
        assert d.is_frame_matchable, "record cannot be matched across frames"
        assert d.frame_id == "aaaa1111bbbb"
        assert d.frame_hw == (512, 640)


def test_pixel_polygon_is_frame_pixels_not_crop_pixels(monkeypatch):
    """THE trap on this path. The head runs on a 256x256 crop, so anything it
    returns is crop-relative; only the module box is in frame coordinates.

    The fake segmenter puts panel rows at y=100-154 and y=300-354. A crop-pixel
    ring could never have y~300 - it is bounded by 256 - so this assertion
    distinguishes the two coordinate spaces rather than just checking presence."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert dets

    ys = [d.pixel_centroid[1] for d in dets]
    xs = [d.pixel_centroid[0] for d in dets]
    # Every module centre must sit inside one of the two seeded panel rows.
    for y in ys:
        assert (95 <= y <= 159) or (295 <= y <= 359), (
            f"module centre y={y:.1f} is in neither seeded panel row - these "
            "look like crop pixels, not frame pixels"
        )
    # Both rows found, and the far row proves it: y~300 is unreachable in a
    # 256-px crop coordinate space.
    assert max(ys) > 256, "no module from the second row - crop-space leak?"
    # And they spread along the row (x=50..450), not stacked on one point.
    assert max(xs) - min(xs) > 200, f"modules not spread in x: {min(xs)}..{max(xs)}"


def test_each_module_gets_its_own_pixel_box(monkeypatch):
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    boxes = {d.pixel_centroid for d in dets}
    assert len(boxes) == len(dets), "distinct modules share a pixel box"


def test_pixel_box_matches_the_projected_wgs84_geometry(monkeypatch):
    """The pixel ring must be the SAME box that was projected to WGS84, not a
    second independently-derived one - otherwise the matcher and the map would
    disagree about where a detection is."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert dets
    for d in dets:
        # Both are 4-corner module boxes; ordering is shared since one is the
        # projection of the other.
        assert len(d.pixel_polygon) == 4
        wgs_pts = list(d.geometry.exterior.coords)[:4]
        assert len(wgs_pts) == 4
    # Ordering along the row must agree between the two spaces: the module with
    # the smallest pixel x must also be the westernmost on earth (yaw=0, nadir).
    by_px = sorted(dets, key=lambda d: d.pixel_centroid[0])
    assert by_px[0].centroid_lon < by_px[-1].centroid_lon, (
        "pixel-space and WGS84 orderings disagree - the two geometries are not "
        "the same box"
    )


def test_frame_timestamp_comes_from_the_extraction(monkeypatch):
    """Adjacency for the matcher. Without it a record knows WHICH frame it came
    from but not which frames are its neighbours, and only nearby frames have the
    small relative-pose error that makes matching possible at all."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    ex = _extraction()
    dets = sdetect.detect(ex)
    assert dets
    for d in dets:
        assert d.frame_timestamp_utc == ex.capture_timestamp_utc
        assert d.is_frame_matchable, "identity present but adjacency missing"


def test_frames_captured_at_different_times_carry_different_timestamps(monkeypatch):
    """The matcher gates candidate pairs on |delta t|, so a constant timestamp
    would collapse an entire flight into one neighbourhood and merge unrelated
    modules."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    a = _extraction(sha="aaaa1111bbbb2222")
    b = _extraction(sha="cccc3333dddd4444")
    b.capture_timestamp_utc = datetime(2026, 7, 14, 12, 0, 1, tzinfo=timezone.utc)
    da, db = sdetect.detect(a), sdetect.detect(b)
    assert da and db
    delta = abs(
        (db[0].frame_timestamp_utc - da[0].frame_timestamp_utc).total_seconds()
    )
    assert delta == 1.0


def test_no_frame_key_means_not_matchable_rather_than_wrongly_matchable(monkeypatch):
    """Same discipline as module_id: no frame identity must read as "cannot be
    matched", never as a key that would merge unrelated frames."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    ex = _extraction()
    ex.provenance.pop("raw_sha256")
    ex.provenance.pop("raw_paths")
    dets = sdetect.detect(ex)
    assert dets
    for d in dets:
        assert d.frame_id is None
        assert d.is_frame_matchable is False
        # The pixel geometry is still recorded - it is the frame IDENTITY that
        # is missing, and the two are independently useful.
        assert d.pixel_polygon is not None


# --------------------------------------------------------------------------- #
# One detection per DEFECTIVE module                                            #
# --------------------------------------------------------------------------- #


def test_only_defective_modules_are_emitted(monkeypatch):
    """A module is not a defect. Emitting one record per module would turn every
    panel on site into a "detection" and corrupt every count the platform
    reports."""
    head = _FakeHead(detect_on=lambda i: i == 3)
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert len(head.calls) > 10, "should have examined many modules"
    assert len(dets) == 1, f"emitted {len(dets)} for one defective module"


def test_bare_desert_frame_emits_nothing(monkeypatch):
    """The answer the full-frame path could not give. 21 of 61 hand-labelled
    real frames are exactly this."""

    class _Empty:
        def segment(self, a):
            return np.zeros(a.shape, dtype=bool)

    head = _FakeHead()
    _wire(monkeypatch, head, segmenter=_Empty())
    assert sdetect.detect(_extraction()) == []
    assert head.calls == [], "head ran on a frame with no panels"


# --------------------------------------------------------------------------- #
# Version stamping - the publishability gate's only sense organ                 #
# --------------------------------------------------------------------------- #


def test_segmenter_version_is_stamped_into_model_version(monkeypatch):
    """The segmenter emits no SolarDetection, so it is invisible to the
    publishability gate unless its version rides on the records it shaped. A
    -scaffold segmenter deciding which pixels a -prod head ever sees, with the
    run still marked publishable, is the hole this closes."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert dets
    for d in dets:
        assert "+segment:module_segmenter-" in d.model_version


def test_stamped_version_blocks_publication(monkeypatch):
    """End to end: a candidate segmenter must keep the record unpublishable."""
    from tnv.detect import _is_publishable_model_version

    head = _FakeHead()
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert dets
    assert all(_is_publishable_model_version(d.model_version) is False
               for d in dets)


def test_ortho_path_is_not_stamped_with_a_segmenter(monkeypatch):
    """segmenting=None must mean "no segmenter ran", never "I forgot"."""
    head = _FakeHead()
    monkeypatch.setattr(sdetect, "_get_head",
                        lambda k: head if k == "hotspot" else None)
    monkeypatch.setattr(sdetect, "_get_segmenter",
                        lambda: pytest.fail("segmenter resolved for an ortho"))
    dets = sdetect.detect(_extraction(source_type="validated_ortho"))
    assert dets
    assert all("+segment:" not in d.model_version for d in dets)
    assert head.calls[0]["shape"] == (512, 640), "ortho must stay full-frame"


# --------------------------------------------------------------------------- #
# No silent fallback to the known-wrong path                                    #
# --------------------------------------------------------------------------- #


def test_rjpeg_without_a_segmenter_skips_rather_than_running_full_frame(monkeypatch):
    """The full-frame rjpeg path is not a degraded mode, it is a measured wrong
    answer (100% of 24,462 detections on ground). Emitting nothing is honest;
    emitting 24k confident falsehoods looks like a working detector."""
    head = _FakeHead()
    monkeypatch.setattr(sdetect, "_get_head",
                        lambda k: head if k == "hotspot" else None)
    monkeypatch.setattr(sdetect, "_get_segmenter", lambda: None)
    dets = sdetect.detect(_extraction())
    assert dets == []
    assert head.calls == [], "fell back to the known-wrong full-frame path"


# --------------------------------------------------------------------------- #
# Soiling: suppressed on the per-frame rjpeg path, full-strength on the ortho    #
# --------------------------------------------------------------------------- #


class _FakeSoiling:
    """Records each `predict` call and always emits one soiling detection."""

    def __init__(self):
        self.calls = []

    def predict(self, temp_array, geotransform, crs, gsd, prov, **kw):
        from shapely.geometry import Polygon

        from ml.inference.solar.thermal.record import SolarDetection

        self.calls.append({"shape": temp_array.shape})
        return [SolarDetection(
            tenant_id=kw["tenant_id"], mission_id=kw["mission_id"],
            site_id=kw["site_id"], source_type=kw["source_type"],
            geometry=Polygon([(10, 10), (20, 10), (20, 20), (10, 20)]),
            delta_t_c=2.0, confidence=0.5, pattern_hint="random",
            model_version=kw["model_version"], head_key="soiling",
            extraction_provenance=prov, peak_temp_c=42.0, baseline_temp_c=40.0,
        )]


def test_soiling_suppressed_on_rjpeg_frame(monkeypatch):
    """On a single 640x512 frame soiling's broad-warm residual is indistinguishable
    from row-edge convection / irradiance / emissivity gradients — no threshold
    separates dust from confounders (5,076 unadjudicatable detections on
    permian-r1-full). Suppressed on the rjpeg path by policy, not run-then-filtered."""
    head = _FakeHead()
    soiling = _FakeSoiling()
    monkeypatch.setattr(sdetect, "_get_head",
                        lambda k: {"hotspot": head, "soiling": soiling}.get(k))
    monkeypatch.setattr(sdetect, "_get_segmenter", lambda: _FakeSegmenter())
    dets = sdetect.detect(_extraction(source_type="rjpeg_frame"))
    assert soiling.calls == [], "soiling head must NOT run on a per-frame rjpeg"
    assert all(d.head_key != "soiling" for d in dets), "no soiling on the rjpeg path"


def test_soiling_runs_full_strength_on_the_ortho_path(monkeypatch):
    """The ortho path keeps soiling: its panel-population baseline makes the broad-
    warm residual meaningful, and that is where soiling legitimately belongs. The
    suppression is a per-frame-rjpeg policy, NOT a global disable of the head."""
    head = _FakeHead()
    soiling = _FakeSoiling()
    monkeypatch.setattr(sdetect, "_get_head",
                        lambda k: {"hotspot": head, "soiling": soiling}.get(k))
    # The ortho path must never resolve a segmenter (source_type-gated upstream).
    monkeypatch.setattr(sdetect, "_get_segmenter",
                        lambda: pytest.fail("segmenter resolved for an ortho"))
    dets = sdetect.detect(_extraction(source_type="validated_ortho"))
    assert soiling.calls, "soiling head MUST run on the validated-ortho path"
    assert soiling.calls[0]["shape"] == (512, 640), "ortho soiling stays full-frame"
    assert any(d.head_key == "soiling" for d in dets), "ortho path keeps soiling"


# --------------------------------------------------------------------------- #
# Single-cell ΔT floor (over-calling fix) + reflection gate                     #
# --------------------------------------------------------------------------- #


def test_single_cell_below_delta_t_floor_is_dropped(monkeypatch):
    """A `single_cell` hint below 10 °C is thermal texture the classifier would
    still over-call single_cell_hotspot; the detection-side floor drops it.

    ⚠️ Asserted at 3.0 K, below the MONITOR floor as well. At 7.5 K — the value
    this test used before 2026-08-05 — the module is now emitted as a Low-severity
    monitor record instead of discarded, so keeping 7.5 here would have made the
    test fail for the right reason and read as a regression."""
    head = _FakeHead(delta_t_c=3.0, pattern_hint="single_cell")
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())
    assert len(head.calls) > 10, "modules were examined"
    assert dets == [], "single_cell under the monitor floor must be dropped"


def test_single_cell_above_floor_is_kept(monkeypatch):
    head = _FakeHead(delta_t_c=12.0, pattern_hint="single_cell")
    _wire(monkeypatch, head)
    assert len(sdetect.detect(_extraction())) > 0


def test_cluster_hint_is_not_subject_to_single_cell_floor(monkeypatch):
    """The floor is single_cell-specific; a hotspot_cluster keeps the generic floor."""
    head = _FakeHead(delta_t_c=7.5, pattern_hint="hotspot_cluster")
    _wire(monkeypatch, head)
    assert len(sdetect.detect(_extraction())) > 0


# --------------------------------------------------------------------------- #
# _gated_module_verdict — the SHARED production/eval per-module decision (C4)    #
#                                                                              #
# _detect_per_module (production) and the gold-set eval seg-head scorer both    #
# route the per-module keep/drop through this one function, so eval_report.json #
# measures the shipped pipeline (gates and all), not the raw classifier verdict.#
# --------------------------------------------------------------------------- #

_REFL = "ml.inference.solar.thermal.crop_thumbnails.is_specular_reflection"
_GROUND = "ml.inference.solar.thermal.crop_thumbnails.is_ground_crop"


def _gate(head, vis_crop=None, *, fabricated=None, thermal=None,
          frame_panel_median_c=None):
    return sdetect._gated_module_verdict(
        head,
        np.full((256, 256), 40.0, dtype=np.float32) if thermal is None else thermal,
        vis_crop,
        {},
        tenant_id="t",
        mission_id="m",
        site_id="s",
        model_version="hotspot_unet-0.4.0-candidate",
        source_type="rjpeg_frame",
        fabricated=fabricated,
        frame_panel_median_c=frame_panel_median_c,
    )


def test_gated_verdict_no_detection():
    verdict, reason = _gate(_FakeHead(detect_on=lambda i: False))
    assert reason == "no_detection" and verdict is None


def test_gated_verdict_below_floor():
    """Under the MONITOR floor (4.0 K) as well as the IEC one: still discarded.

    ⚠️ This case used to assert 7.5 K. That value now returns ``monitor`` — see
    the test below — so "dropped entirely" has to be asserted under 4.0 K or the
    test would keep passing on the wrong outcome.
    """
    verdict, reason = _gate(_FakeHead(delta_t_c=3.0, pattern_hint="single_cell"))
    assert reason == "below_floor" and verdict is None


def test_gated_verdict_monitor_tier():
    """Between the monitor floor and the IEC floor: a record, not a discard.

    Block 072's gold set is why this exists: the head fired on 34 of the 39
    operator-marked hotspots and every one measured 2.2-8.4 K, so all 39 were
    discarded and the platform reported nothing where a human could see the fault.
    """
    verdict, reason = _gate(_FakeHead(delta_t_c=7.5, pattern_hint="single_cell"))
    assert reason == "monitor"
    assert verdict is not None
    # The hint MUST be rewritten. Routed downstream as single_cell this would be
    # tiered an IEC single-cell hotspot, claiming a severity 7.5 K does not have.
    assert verdict.pattern_hint == "sub_floor_single_cell"
    assert verdict.delta_t_c == 7.5


@pytest.mark.parametrize("delta_t", [4.0, 9.9])
def test_monitor_band_is_inclusive_at_the_bottom_exclusive_at_the_top(delta_t):
    _v, reason = _gate(_FakeHead(delta_t_c=delta_t, pattern_hint="single_cell"))
    assert reason == "monitor"


def test_monitor_tier_never_touches_a_real_hotspot():
    """At the IEC floor the verdict is kept and the hint is left alone."""
    verdict, reason = _gate(_FakeHead(delta_t_c=10.0, pattern_hint="single_cell"))
    assert reason == "kept"
    assert verdict.pattern_hint == "single_cell"


def test_monitor_is_not_counted_as_a_kept_detection_by_the_eval_scorer():
    """🔴 THE METRIC-PROTECTION TEST.

    The gold-set seg-head scorer keys on ``reason == "kept"``. If a monitor record
    counted as a detection, stratum A's measured flag rate would jump ~7x and its
    precision would collapse — silently changing the number the detector is judged
    by, without the detector having changed at all.
    """
    verdict, reason = _gate(_FakeHead(delta_t_c=7.5, pattern_hint="single_cell"))
    score = float(verdict.confidence) if reason == "kept" else None   # the scorer's rule
    assert score is None


def test_gated_verdict_reflection(monkeypatch):
    """🔴 Changed 2026-09-05: `reflection` returns the VERDICT, not None.

    The record is built, scored, queued and adjudicable, with the flag on it.
    """
    monkeypatch.setattr(_REFL, lambda *a, **k: True)
    verdict, reason = _gate(_FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))
    assert verdict is not None, "the reflection gate must no longer delete"
    assert verdict.rgb_gate_hint == "reflection"
    assert reason != "reflection", "`reason` is flow control; the flag is the record"


def test_the_ground_gate_ANNOTATES_and_does_not_delete(monkeypatch):
    """🔴 Changed 2026-08-27: `ground` returns the VERDICT, not None.

    It used to return None, which made the caller `continue` — so the record was
    never built, got no `artifact_score`, never reached the review queue, and
    could never be adjudicated.

    The predicate lost its delete authority because the FEATURE has no signal:
    RGB dirt scores AUC 0.431 at the crop centre — below chance — and an
    841-point sweep of both its constants finds no operating point meeting this
    arc's 0.5% wrongly-rejected bar at all.

    The flag still travels — as `rgb_gate_hint` on the record — and
    `tnv.suppression` makes the call. Contrast `reflection` below, which still
    drops: #729 measured that gate to be worth its cost.
    """
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: True)
    verdict, reason = _gate(_FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))
    assert verdict is not None, (
        "a ground-flagged crop must still produce a verdict — returning None "
        "here is what deleted it from the pipeline before it could be scored")
    assert verdict.rgb_gate_hint == "ground", "the flag must be recorded"
    assert reason == "kept", (
        f"`reason` is the keep/drop decision and must NOT carry the annotation — "
        f"overloading it is what skipped the sub-floor rewrite; got {reason!r}")
    assert verdict.confidence == 0.9, "the verdict must be the head's, unaltered"


def test_NEITHER_rgb_gate_deletes_and_the_hints_do_not_collide(monkeypatch):
    """⛔ REPLACES `test_the_reflection_gate_still_DROPS` (2026-09-05).

    That test existed so the two gates "cannot be changed together by
    accident", on the stated grounds that the ground gate was measured
    net-negative and the reflection gate was not. The second half stopped being
    true: the reflection gate has never been measured at all in the sense that
    matters, because it DELETED its own evidence.

    Two independent findings retired it:

    * its constants were fitted on the gate's own FALSE NEGATIVES — the 156
      operator-labelled reflections are crops that SURVIVED it, so the sample
      is the complement of its acceptance region, and the "41% have a footprint
      over 0.35" argument for widening the ceiling is the old ceiling's own
      value read back out of the sample it created;
    * #812 moved its firing rate 5.77% -> 9.07% over 3,065 pre-filter verdicts
      with one boolean changed, so its constants were compensating for a
      displacement that no longer exists.

    What still must not happen is the two flags colliding, so that is what this
    pins instead: each gate sets ITS OWN hint, and neither deletes.
    """
    monkeypatch.setattr(_REFL, lambda *a, **k: True)
    monkeypatch.setattr(_GROUND, lambda *a, **k: False)
    v_refl, _ = _gate(_FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))

    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: True)
    v_ground, _ = _gate(_FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))

    assert v_refl is not None and v_ground is not None
    assert v_refl.rgb_gate_hint == "reflection"
    assert v_ground.rgb_gate_hint == "ground"


def test_gated_verdict_kept():
    verdict, reason = _gate(_FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))
    assert reason == "kept"
    assert verdict is not None and verdict.confidence == 0.9


def test_production_keep_drop_matches_the_shared_gate(monkeypatch):
    """Production's emitted set IS the 'kept' set of the shared gate: a below-floor
    single_cell that _gated_module_verdict drops is emitted by neither the
    production path nor (by construction, same helper) the eval scorer.

    ⚠️ 3.0 K, not the 7.5 K this used to use: 7.5 is now a MONITOR record, which
    production emits on purpose (see the monitor test below)."""
    dropped_head = _FakeHead(delta_t_c=3.0, pattern_hint="single_cell")
    assert _gate(dropped_head)[1] == "below_floor"
    _wire(monkeypatch, dropped_head)
    assert sdetect.detect(_extraction()) == []  # production drops it too

    kept_head = _FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster")
    assert _gate(kept_head)[1] == "kept"
    _wire(monkeypatch, kept_head)
    assert len(sdetect.detect(_extraction())) > 0  # production keeps it too


def test_production_emits_a_monitor_record_and_it_reaches_the_report_as_LOW(monkeypatch):
    """End to end: a 7.5 K single cell becomes a record, and the whole vocabulary
    chain keeps it OUT of the IEC hotspot class and out of the money.

    Three hops have to agree — cv-ml hint -> RawAnomaly slug -> IEC class — and
    each was a place the finding could have been silently promoted."""
    from tnv.classify import classify

    head = _FakeHead(delta_t_c=7.5, pattern_hint="single_cell")
    _wire(monkeypatch, head)
    dets = sdetect.detect(_extraction())

    assert dets, "a sub-floor warm cell above the monitor floor must be emitted"
    assert all(d.pattern_hint == "sub_floor_single_cell" for d in dets)

    raw = dets[0].to_raw_anomaly()
    assert raw.pattern_hints == ["sub_threshold_warm_cell"]

    classified = classify([raw])[0]
    assert classified.class_slug == "warm_cell_monitor"
    assert classified.severity == "Low"
    assert classified.priority == "P3"
    # 🔴 Zero derate is load-bearing: tnv/production_loss.py multiplies by it, and
    # a ~7x increase in findings must not move a dollar figure shown to a customer.
    assert classified.production_derate == 0.0


# --------------------------------------------------------------------------- #
# module_sink: EVERY module examined, not just the defective ones              #
# --------------------------------------------------------------------------- #


def test_module_sink_receives_every_module_examined(monkeypatch):
    """The uniform-warm post-pass compares a module against the HEALTHY
    population, so the sink must receive all of them.

    This test exists because the first version of the wiring tests could not
    catch it: they monkeypatch `detect()` with a fake that fills the sink itself,
    so disabling the real sink here left them green. Exercising the REAL
    _detect_per_module is the only way to guard it.
    """
    head = _FakeHead(detect_on=lambda i: i == 3)   # exactly ONE defective module
    _wire(monkeypatch, head)
    sink = []
    dets = sdetect.detect(_extraction(), module_sink=sink)

    assert len(dets) == 1, "fixture should yield exactly one defective module"
    assert len(head.calls) > 10, "many modules should have been examined"
    assert len(sink) == len(head.calls), (
        f"sink got {len(sink)} of {len(head.calls)} modules examined — healthy "
        "modules are being dropped, which removes the detector's baseline"
    )
    for obs in sink:
        assert -90 <= obs.lat <= 90 and -180 <= obs.lon <= 180
        assert obs.median_temp_c > 0


def test_module_sink_is_optional(monkeypatch):
    """Omitting it must change nothing — the ortho path never passes one."""
    head = _FakeHead()
    _wire(monkeypatch, head)
    assert len(sdetect.detect(_extraction())) == len(
        sdetect.detect(_extraction(), module_sink=[]))


# --------------------------------------------------------------------------- #
# The shadow gate reads a crop-wide median, so invented pixels move it
#
# SHADOW_BELOW_FRAME_MEDIAN_K is -18.0: a crop whose median sits 18 K below the
# frame's panel median is called shadow. BORDER_REPLICATE copies whatever lies at
# the box edge, so a module overhanging into the cold inter-row gap has that cold
# edge smeared across the invented region — dragging the median past the rail and
# manufacturing a shadow verdict for a module the sensor saw as warm.
# --------------------------------------------------------------------------- #

def _fab_right_half():
    m = np.zeros((256, 256), dtype=bool)
    m[:, 128:] = True
    return m


def test_shadow_verdict_driven_by_invented_pixels_is_refused():
    fab = _fab_right_half()
    thermal = np.full((256, 256), 40.0, dtype=np.float32)
    thermal[fab] = -40.0                      # the smeared cold gap
    head = _FakeHead()

    _, blind = _gate(head, thermal=thermal, frame_panel_median_c=40.0)
    assert blind == "shadow"                  # median falls in the invented half

    _, seeing = _gate(head, thermal=thermal, fabricated=fab,
                      frame_panel_median_c=40.0)
    assert seeing != "shadow"                 # median of what was actually seen


def test_a_genuinely_shadowed_crop_is_still_shadow_with_a_mask_present():
    """The gate must not go blind merely because a mask was supplied."""
    fab = np.zeros((256, 256), dtype=bool)
    fab[:, 250:] = True                       # a sliver, not the story
    thermal = np.full((256, 256), -40.0, dtype=np.float32)

    _, reason = _gate(_FakeHead(), thermal=thermal, fabricated=fab,
                      frame_panel_median_c=40.0)
    assert reason == "shadow"


def test_production_passes_a_REAL_mask_to_the_gates(monkeypatch):
    """The gates masking correctly is worth nothing if the caller never wires it.

    🔴 This test exists because a mutation that set the production call site to
    ``fabricated = None`` passed the ENTIRE suite: every gate-level test supplies
    its own mask, so all of them stayed green while the shipped path had silently
    reverted to voting on invented pixels. Asserting at the call chain, not the
    symbol table.
    """
    import ml.inference.solar.thermal.crop_thumbnails as ct

    seen: dict[str, object] = {}
    real = ct.is_specular_reflection

    def spy(thermal, vis, peak, *, fabricated):
        seen.setdefault("mask", fabricated)
        return real(thermal, vis, peak, fabricated=fabricated)

    monkeypatch.setattr(ct, "is_specular_reflection", spy)

    head = _FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster")
    _wire(monkeypatch, head)
    sdetect.detect(_extraction())

    mask = seen.get("mask")
    assert isinstance(mask, np.ndarray), (
        "production called the reflection gate without a fabricated mask "
        f"(got {mask!r}) — the smear is voting again"
    )
    assert mask.dtype == bool and mask.shape[0] == mask.shape[1] == 256


# --------------------------------------------------------------------------- #
# The monitor tier must pass the artifact gates too (2026-08-25)
#
# 🔴 It used to return "monitor" BEFORE the reflection, ground and shadow gates,
# so ~74% of everything detected was never screened for glint, hot desert or
# row-edge shadow — and reached the customer punch-list as `warm_cell_monitor`
# (tnv/report.py counts it). With 80% of this site's false positives being
# ground, that was a live leak. No test caught it: the whole suite passed with
# the gates bypassed.
# --------------------------------------------------------------------------- #

def _sub_floor_head():
    """delta_t in [4.0, 10.0) — the monitor band — with a single_cell hint."""
    return _FakeHead(delta_t_c=7.5, pattern_hint="single_cell")


def test_a_sub_floor_GLINT_becomes_a_FLAGGED_monitor_finding(monkeypatch):
    """⚠️ THE COST OF THE 2026-09-05 DEMOTION, PINNED SO IT IS NOT A SURPRISE.

    This test used to assert `reason == "reflection"`, with the reasoning "a
    sun glint that happens to be sub-floor is an artifact, not a monitor
    finding — and monitor findings reach the customer". That reasoning is still
    correct; what changed is what the project is willing to pay to act on it.

    Deleting the crop bought that protection at the price of destroying the
    only evidence that could ever say whether the gate was right — and the gate
    turned out to be fitted on its own false negatives. So the finding is now
    EMITTED and FLAGGED, exactly as #732 chose for `ground`, which is the
    larger population (80% of this site's false positives are ground against
    reflection's 19%). A posture accepted for the larger one is not refusable
    for the smaller.

    🔑 The protection that remains is the flag: `rgb_gate_hint == "reflection"`
    travels on the record, into the queue and into the rejector's training
    data. What must never happen is the finding arriving UNMARKED.
    """
    monkeypatch.setattr(_REFL, lambda *a, **k: True)
    verdict, reason = _gate(_sub_floor_head(), vis_crop=object())
    assert verdict is not None, "the glint must survive as an adjudicable record"
    assert verdict.rgb_gate_hint == "reflection", (
        "an emitted glint that carries no flag is worse than a deleted one: it "
        "reaches the monitor tier looking exactly like an unremarkable finding"
    )
    assert reason == "monitor"


def test_a_ground_flag_does_not_PROMOTE_a_sub_floor_finding(monkeypatch):
    """🔴 REGRESSION. The first cut of the annotation change returned
    `(verdict, "ground")` straight from the gate, which short-circuited the
    sub-floor rewrite below it.

    The effect was backwards from every intention: flagging a crop as GROUND
    turned a Low-severity, zero-derate `warm_cell_monitor` into a Medium-High
    `single_cell_hotspot` carrying a 0.05 production derate and the recommended
    action *"Schedule module replacement"* — because `pattern_hint` never got
    rewritten to `sub_floor_single_cell`. A 7.5 K ground-flagged crop that
    survived the rejector would have been billed as a module replacement, and it
    would have entered `count_stability.reportable_anomalies`, which is on the
    critical path.

    An annotation that changes severity is not an annotation. This pins that the
    flag rides on the verdict and every later gate still gets its turn.
    """
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: True)
    verdict, reason = _gate(_sub_floor_head(), vis_crop=object())

    assert reason == "monitor", (
        f"a sub-floor crop must still be demoted to monitor when the ground gate "
        f"flags it; got reason={reason!r}")
    assert verdict is not None
    assert verdict.pattern_hint == "sub_floor_single_cell", (
        f"the sub-floor rewrite was skipped — this is the severity promotion; "
        f"got {verdict.pattern_hint!r}")
    assert verdict.rgb_gate_hint == "ground", (
        "the flag must still travel, or the demotion came for free")


def test_a_sub_floor_SHADOW_detection_is_reported_as_shadow_not_monitor():
    import numpy as np

    thermal = np.full((256, 256), -40.0, dtype=np.float32)
    _v, reason = _gate(_sub_floor_head(), thermal=thermal,
                       frame_panel_median_c=40.0)
    assert reason == "shadow"


def test_a_CLEAN_sub_floor_detection_is_still_monitor():
    """The gates must not have swallowed the tier they were added to screen."""
    verdict, reason = _gate(_sub_floor_head())
    assert reason == "monitor"
    assert verdict is not None
    assert verdict.pattern_hint == "sub_floor_single_cell"


def test_below_floor_still_short_circuits_before_the_gates(monkeypatch):
    """Below the monitor floor the record is discarded either way, so the gates
    are wasted work on the largest population here — it must not start paying
    for three RGB tests per discarded detection."""
    called = {"n": 0}

    def _spy(*a, **k):
        called["n"] += 1
        return False

    monkeypatch.setattr(_REFL, _spy)
    monkeypatch.setattr(_GROUND, _spy)
    _v, reason = _gate(_FakeHead(delta_t_c=3.0, pattern_hint="single_cell"),
                       vis_crop=object())
    assert reason == "below_floor"
    assert called["n"] == 0, "gates ran on a detection that was discarded anyway"


def test_monitor_is_still_a_DISTINCT_reason_not_a_flavour_of_kept():
    """The gold-set scorer keys on `reason == "kept"`. Only the ORDER changed."""
    _v, reason = _gate(_sub_floor_head())
    assert reason == "monitor" and reason != "kept"


def test_a_ground_flagged_crop_REACHES_THE_OUTPUT_carrying_its_hint(monkeypatch):
    """The behaviour the annotation change exists for, asserted end-to-end.

    Before 2026-08-27 this produced ZERO records: `_gated_module_verdict`
    returned None for `ground` and the emit loop skipped it, so the crop got no
    `artifact_score`, never entered the review queue, and could never be
    adjudicated. The evidence was deleted from the active-learning loop that is
    supposed to fix the detector.

    ⛔ The hint must be an ANNOTATION and nothing more — it may not alter the
    verdict, the severity, or the confidence. the decision belongs downstream:
    `tnv.suppression` on the analyze path, the OPERATOR on the screening path
    (`rank_confirmed` never calls suppression; it only SORTS by the score).
    """
    head = _FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster")
    _wire(monkeypatch, head)
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: True)

    out = sdetect.detect(_extraction())

    assert out, (
        "a ground-flagged crop produced no record at all — this is the deletion "
        "the change removes")
    assert all(r.rgb_gate_hint == "ground" for r in out), (
        "every emitted record must carry the flag that was raised on it")
    assert all(d.get("rgb_gate_hint") == "ground" for d in (r.to_dict() for r in out)), (
        "the flag must survive `to_dict` — `analysis/solar_detections.json` is "
        "what the review queue and the training corpus actually read, and the "
        "field was missing from it when this change first shipped")
    assert all(r.confidence == 0.9 for r in out), (
        "the hint must not touch the head's confidence")
    assert all(r.delta_t_c == 15.0 for r in out), (
        "nor the measurement")


def test_an_UNFLAGGED_crop_carries_no_hint(monkeypatch):
    """The other half: `rgb_gate_hint` must be None when no gate fired, or the
    field means nothing. Without this, stamping the literal "ground" on every
    record would pass the test above.
    """
    head = _FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster")
    _wire(monkeypatch, head)
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: False)

    out = sdetect.detect(_extraction())
    assert out, "fixture emitted nothing"
    assert all(r.rgb_gate_hint is None for r in out), (
        f"unflagged records carry a hint: "
        f"{ {r.rgb_gate_hint for r in out} }")


# ---------------------------------------------------------------------------
# The neighbour-referenced reading — the diode class's blind spot
# ---------------------------------------------------------------------------

def test_the_neighbour_reference_is_peak_against_the_REST_of_the_frame():
    """🔴 WHY A SECOND READING EXISTS AT ALL.

    `HotspotUNet` prices a hot region against a ring INSIDE the same crop, so
    its sensitivity falls as the defect grows to fill the module — the ring
    fills with the very thing it is a reference for. A bypass diode heats about
    a third of a module: too large for an intra-crop ring, too small for
    `uniform_anomaly`'s whole-module pass. The diode class falls in the gap
    between the platform's two detectors.

    Measured through the shipped path on the block-072 gold set: the diode
    class goes from 8/33 to 14/33 above the 10 K gate (+75%), and the
    single-cell class does not move at all (3/25 either way) — the predicted
    shape, since a single hot cell barely raises its own module's median.
    """
    from ml.inference.solar.thermal.detect import neighbour_referenced_excess_k

    assert neighbour_referenced_excess_k(60.0, 48.0) == pytest.approx(12.0)


def test_a_missing_reference_yields_NONE_not_zero():
    """⛔ 0.0 would read as "measured, and this module is exactly average" —
    the value that means fine. A frame with no segmented panel has no
    reference, and that is an absent reading, not an unremarkable one."""
    from ml.inference.solar.thermal.detect import neighbour_referenced_excess_k

    assert neighbour_referenced_excess_k(None, 48.0) is None
    assert neighbour_referenced_excess_k(60.0, None) is None
    assert neighbour_referenced_excess_k(None, None) is None


def test_it_does_NOT_replace_the_heads_delta_t(monkeypatch):
    """⛔ THE PRIMARY ΔT IS UNTOUCHED, and that is the whole safety of this
    change. `delta_t_c` drives severity, priority and price; swapping the
    reference underneath it would silently re-tier and re-price every existing
    finding on every site. The second reading is published ALONGSIDE it so the
    gap can be seen, and acting on it is a separate, deliberate decision.
    """
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: False)
    verdict, _reason = _gate(
        _FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))
    assert verdict is not None
    assert verdict.delta_t_c == pytest.approx(15.0), (
        "the head's own ΔT must survive the second reading unchanged")


def test_the_verdict_carries_the_second_reading_when_a_frame_reference_exists(
        monkeypatch):
    """The plumbing: a frame median in, a neighbour excess out."""
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: False)
    head = _FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster")
    verdict, _ = _gate(head, frame_panel_median_c=40.0)
    assert verdict is not None
    if verdict.peak_temp_c is not None:
        assert verdict.neighbour_excess_k == pytest.approx(
            verdict.peak_temp_c - 40.0)


def test_without_a_frame_reference_the_verdict_still_builds(monkeypatch):
    """⚠️ Harnesses and tests call the gate with no frame context. The second
    reading must be absent there, never a fabricated zero, and it must not cost
    the verdict."""
    monkeypatch.setattr(_REFL, lambda *a, **k: False)
    monkeypatch.setattr(_GROUND, lambda *a, **k: False)
    verdict, _ = _gate(_FakeHead(delta_t_c=15.0, pattern_hint="hotspot_cluster"))
    assert verdict is not None
    assert verdict.neighbour_excess_k is None
