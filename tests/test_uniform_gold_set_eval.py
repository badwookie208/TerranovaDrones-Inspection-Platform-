from __future__ import annotations

"""The uniform-warm gold-set harness.

Two things here are load-bearing and neither is obvious from reading the code:

* ``frame_order`` must index ``frame_medians`` the way ``tnv.detect`` stamps it —
  a frame that yields no observations advances NEITHER. Off by one frame and
  every module is compared against a different frame's conditions, which would
  quietly change the recall this harness exists to report.
* predictions must come back in the frame's OWN pixel space. The clustering
  happens in WGS84; only cluster membership may cross back, never a position.

The heavy extract/segment step is monkeypatched out — no real frames, torch or
DJI SDK needed.
"""

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("shapely")

from ml.eval.solar.thermal import uniform_gold_set_eval as uge


def _obs(lat, lon, temp, *, box=((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))):
    from ml.inference.solar.thermal.uniform_anomaly import ModuleObservation

    return ModuleObservation(
        lat=lat, lon=lon, median_temp_c=temp, frame_order=-1,
        frame_id="f", pixel_box=box, frame_hw=(512, 640))


# --------------------------------------------------------------------------
# frame_order bookkeeping
# --------------------------------------------------------------------------

def test_frames_without_modules_advance_neither_order_nor_medians(monkeypatch, tmp_path):
    """🔴 THE LOAD-BEARING TEST — mirrors ``tnv.detect``'s stamping exactly.

    Frame 2 yields nothing. If it still consumed a ``frame_order``, frame 3's
    modules would be scored against frame 2's baseline slot and every excess
    would be measured against the wrong conditions.
    """
    paths = [tmp_path / f"f{i}_T.JPG" for i in range(4)]
    for p in paths:
        p.write_bytes(b"")

    def fake(frame_path, sink):
        if frame_path.stem == "f2_T":
            return None                      # no modules in this frame
        sink.append(_obs(32.0, -102.0, 40.0))
        return 30.0

    monkeypatch.setattr(uge, "_observations_for_frame", fake)

    obs, medians, order_to_frame, examined = uge.collect_observations(paths)

    assert len(obs) == 3
    assert len(medians) == 3
    assert examined == {"f0_T": 1, "f1_T": 1, "f3_T": 1}
    assert [m.frame_order for m in obs] == [0, 1, 2]      # contiguous, no gap
    assert order_to_frame == {0: "f0_T", 1: "f1_T", 2: "f3_T"}
    # The skipped frame is absent, not mapped to a neighbour's slot.
    assert "f2_T" not in order_to_frame.values()


def test_a_frame_that_raises_is_skipped_without_shifting_the_rest(monkeypatch, tmp_path):
    paths = [tmp_path / f"f{i}_T.JPG" for i in range(3)]
    for p in paths:
        p.write_bytes(b"")

    def fake(frame_path, sink):
        if frame_path.stem == "f1_T":
            raise RuntimeError("extraction blew up")
        sink.append(_obs(32.0, -102.0, 40.0))
        return 30.0

    monkeypatch.setattr(uge, "_observations_for_frame", fake)

    obs, medians, order_to_frame, examined = uge.collect_observations(paths)

    assert len(medians) == 2
    assert order_to_frame == {0: "f0_T", 1: "f2_T"}
    assert "f1_T" not in examined


# --------------------------------------------------------------------------
# Cluster membership -> per-frame pixel predictions
# --------------------------------------------------------------------------

def test_predictions_come_back_in_the_frames_own_pixel_space():
    """Membership crosses back from the WGS84 clustering; positions do not."""
    from ml.inference.solar.thermal.uniform_anomaly import UniformAnomaly

    a = _obs(32.0, -102.0, 50.0, box=((0, 0), (5, 0), (5, 5), (0, 5)))
    b = _obs(32.0, -102.0, 50.0, box=((9, 9), (14, 9), (14, 14), (9, 14)))
    a.frame_order, b.frame_order = 0, 1
    anomaly = UniformAnomaly(modules=[a, b], mean_excess_k=6.0)

    preds = uge._predictions_by_frame([anomaly], {0: "frame_a", 1: "frame_b"})

    assert set(preds) == {"frame_a", "frame_b"}
    assert preds["frame_a"] == [[(0.0, 0.0), (5.0, 0.0), (5.0, 5.0), (0.0, 5.0)]]
    assert preds["frame_b"][0][0] == (9.0, 9.0)


def test_observation_without_pixel_geometry_is_dropped_not_fabricated():
    """The ortho path has no pixel box. A fabricated one would be scored as if
    it were a real position — silently wrong in the coordinate system that
    decides every match."""
    from ml.inference.solar.thermal.uniform_anomaly import UniformAnomaly

    m = _obs(32.0, -102.0, 50.0)
    m.pixel_box = None
    m.frame_order = 0

    preds = uge._predictions_by_frame(
        [UniformAnomaly(modules=[m], mean_excess_k=6.0)], {0: "frame_a"})

    assert preds == {}


def test_module_from_an_unmapped_frame_order_is_dropped():
    """A frame that produced observations but never reached the map cannot be
    scored — better absent than attributed to whichever frame is nearby."""
    from ml.inference.solar.thermal.uniform_anomaly import UniformAnomaly

    m = _obs(32.0, -102.0, 50.0)
    m.frame_order = 99

    preds = uge._predictions_by_frame(
        [UniformAnomaly(modules=[m], mean_excess_k=6.0)], {0: "frame_a"})

    assert preds == {}


# --------------------------------------------------------------------------
# End to end through run_uniform, with the extraction faked
# --------------------------------------------------------------------------

def _gold_set(tmp_path, *, frame_id="DJI_20260731133526_0001_T", cls="deadstring"):
    gt = tmp_path / "gold"
    gt.mkdir()
    (gt / "MANIFEST.json").write_text(json.dumps({
        "class_vocabulary": ["hotspot", "baddiode", "deadstring", "reflection"],
        "non_defect_classes": ["reflection"],
        "accountable_detector": {"hotspot": "hotspot_unet",
                                 "baddiode": "hotspot_unet",
                                 "deadstring": "uniform_anomaly",
                                 "reflection": "hotspot_unet"},
        "measures": "RECALL ONLY — frames were selected for containing faults",
        "frames": [{"frame_id": frame_id, "source_thermal_sha256": None}],
    }), encoding="utf-8")
    (gt / f"{frame_id}.gt.json").write_text(json.dumps({
        "frame_id": frame_id,
        "coordinate_frame": "pixel",
        "polygons": [[[0, 0], [40, 0], [40, 40], [0, 40]]],
        "classes": [cls],
    }), encoding="utf-8")
    return gt


def test_run_uniform_scores_a_marked_dead_string_it_clustered(monkeypatch, tmp_path):
    """A cluster covering the marked module counts as found, and the report is
    attributed to ``uniform_anomaly`` — not to whichever head last ran."""
    frames = tmp_path / "frames"
    frames.mkdir()
    frame_id = "DJI_20260731133526_0001_T"
    gt = _gold_set(tmp_path, frame_id=frame_id)

    # 30 frames: the labelled one plus enough neighbours for a rolling baseline.
    ids = [frame_id] + [f"DJI_2026073113{i:04d}_{i:04d}_T" for i in range(2, 31)]
    for fid in ids:
        (frames / f"{fid}.JPG").write_bytes(b"")

    def fake(frame_path, sink):
        # One hot module in every frame, walking along a row so they link into a
        # single cluster; the rest of the population sits at the baseline.
        i = ids.index(frame_path.stem)
        sink.append(_obs(32.0 + i * 0.000009, -102.0, 60.0,
                         box=((0, 0), (30, 0), (30, 30), (0, 30))))
        for k in range(12):
            sink.append(_obs(32.01 + k * 0.0005, -102.01, 40.0,
                             box=((200, 200), (230, 200), (230, 230), (200, 230))))
        return 40.0

    monkeypatch.setattr(uge, "_observations_for_frame", fake)

    report = uge.run_uniform(frames, gt, excess_sweep=(4.0,), verify_sha256=False)

    assert report["component_scored"] == "uniform_anomaly"
    assert report["accountable_classes"] == ["deadstring"]
    assert report["n_flight_frames"] == 30
    row = report["per_excess_k"][0]
    assert row["is_shipped_default"] is True
    assert row["n_anomalies_reported"] >= 1
    assert row["accountable"]["gt"] == 1
    assert row["accountable"]["recall"] == pytest.approx(1.0)


def test_run_uniform_does_not_claim_a_hotspot_it_is_not_accountable_for(
        monkeypatch, tmp_path):
    """Same geometry, but the mark is a hotspot — the seg-head's class. The
    uniform pass may well flag that module; it must not be credited for it."""
    frames = tmp_path / "frames"
    frames.mkdir()
    frame_id = "DJI_20260731133526_0001_T"
    gt = _gold_set(tmp_path, frame_id=frame_id, cls="hotspot")

    ids = [frame_id] + [f"DJI_2026073113{i:04d}_{i:04d}_T" for i in range(2, 31)]
    for fid in ids:
        (frames / f"{fid}.JPG").write_bytes(b"")

    def fake(frame_path, sink):
        i = ids.index(frame_path.stem)
        sink.append(_obs(32.0 + i * 0.000009, -102.0, 60.0,
                         box=((0, 0), (30, 0), (30, 30), (0, 30))))
        for k in range(12):
            sink.append(_obs(32.01 + k * 0.0005, -102.01, 40.0))
        return 40.0

    monkeypatch.setattr(uge, "_observations_for_frame", fake)

    report = uge.run_uniform(frames, gt, excess_sweep=(4.0,), verify_sha256=False)
    acc = report["per_excess_k"][0]["accountable"]

    assert acc["gt"] == 0            # nothing of ITS class is marked here
    assert acc["recall"] is None     # and it reports no recall rather than 0/0 = 1.0


def test_flag_rate_denominator_is_modules_examined_not_predictions():
    """The rate that qualifies the recall. Its denominator must be everything the
    detector LOOKED at — using the predictions themselves gives 100% and says
    nothing."""
    gt_frames = {
        "marked": {"polys": ["p"], "classes": ["deadstring"]},
        "clean": {"polys": [], "classes": []},
    }
    preds = {"marked": [1, 2, 3], "clean": [1]}
    examined = {"marked": 50, "clean": 50}

    rates = uge._flag_rates(gt_frames, preds, examined)

    assert rates["all_labelled_frames"]["flag_rate"] == pytest.approx(4 / 100)
    # The false-positive rate: one box on a frame the operator marked nothing on.
    assert rates["clean_frames"]["n_frames"] == 1
    assert rates["clean_frames"]["flag_rate"] == pytest.approx(1 / 50)
    assert rates["marked_frames"]["flag_rate"] == pytest.approx(3 / 50)


def test_flag_rate_reports_no_clean_frames_rather_than_a_zero():
    """A recall-only stratum has none by construction. Reporting 0.0 would read as
    'no false positives' — the opposite of 'not measurable here'."""
    gt_frames = {"marked": {"polys": ["p"], "classes": ["deadstring"]}}

    clean = uge._flag_rates(gt_frames, {"marked": [1]}, {"marked": 10})["clean_frames"]

    assert clean["n_frames"] == 0
    assert clean["flag_rate"] is None


def test_run_uniform_refuses_a_frames_dir_with_no_frames(tmp_path):
    gt = _gold_set(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()

    with pytest.raises(ValueError, match="no _T.JPG frames"):
        uge.run_uniform(empty, gt, excess_sweep=(4.0,), verify_sha256=False)
