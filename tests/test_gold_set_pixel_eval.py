from __future__ import annotations

"""gold_set_pixel_eval harness: it must load the _V frame and pass the warped
visible crop to the scorer, so a gate-aware scorer runs the same RGB
false-positive gates as production (fidelity gap C4). These exercise the harness
plumbing with the heavy extract/segment step monkeypatched out — no real frames,
torch, or DJI SDK needed."""

import json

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


# --------------------------------------------------------------------------- #
# Vocabulary + accountable scoring                                             #
# --------------------------------------------------------------------------- #

_BLOCK072_VOCAB = gpe.GoldSetVocabulary(
    classes=("hotspot", "baddiode", "deadstring", "reflection"),
    non_defect=("reflection",),
    accountable={
        "hotspot": "hotspot_unet", "baddiode": "hotspot_unet",
        "deadstring": "uniform_anomaly", "reflection": "hotspot_unet",
    },
)


def _sq(x0, y0, size=10.0):
    return [(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)]


def _frame(gt: list[tuple[str, tuple]], dets: list[tuple]):
    """One per-frame record: GT as (class, origin) pairs, detections as origins."""
    from shapely.geometry import Polygon

    return {
        "frame_id": "f",
        "n_modules": 10,
        "gt_polys": [Polygon(_sq(*origin)) for _, origin in gt],
        "gt_classes": [cls for cls, _ in gt],
        "detections": [{"box": _sq(*o), "score": 1.0} for o in dets],
    }


def test_vocabulary_comes_from_the_manifest_not_a_hardcoded_list(tmp_path):
    (tmp_path / "MANIFEST.json").write_text(json.dumps({
        "class_vocabulary": ["hotspot", "deadstring", "reflection"],
        "non_defect_classes": ["reflection"],
        "accountable_detector": {"hotspot": "hotspot_unet",
                                 "deadstring": "uniform_anomaly",
                                 "reflection": "hotspot_unet"},
    }), encoding="utf-8")

    vocab = gpe._load_vocabulary(tmp_path)

    assert vocab.classes == ("hotspot", "deadstring", "reflection")
    # A non-defect probe is not a fault to find...
    assert vocab.defect_classes() == ("hotspot", "deadstring")
    # ...and the seg-head owns only what it can structurally see.
    assert vocab.classes_owned_by("hotspot_unet") == ("hotspot",)
    assert vocab.classes_owned_by("uniform_anomaly") == ("deadstring",)


def test_vocabulary_falls_back_to_r1_trio_when_manifest_declares_none(tmp_path):
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"frames": []}), encoding="utf-8")

    vocab = gpe._load_vocabulary(tmp_path)

    assert vocab.classes == gpe._CLASSES
    assert vocab.classes_owned_by("hotspot_unet") == ()   # no map => nothing claimed


def test_accountable_recall_ignores_classes_another_component_owns():
    """The bug this exists to prevent: charging the seg-head for dead strings.

    One detection, landing on the one hotspot. Two dead strings are also
    labelled — ``uniform_anomaly``'s job — and must not enter the seg-head's
    recall denominator.
    """
    per_frame = [_frame(
        gt=[("hotspot", (0, 0)), ("deadstring", (100, 0)), ("deadstring", (200, 0))],
        dets=[(0, 0)],
    )]

    row = gpe._score_at_threshold(per_frame, 0.0, _BLOCK072_VOCAB, "hotspot_unet")

    # Roll-up charges it for all three: 1 of 3.
    assert row["recall"] == pytest.approx(1 / 3)
    # Accountable scores it on the one class it owns and can see: 1 of 1.
    assert row["accountable"]["gt"] == 1
    assert row["accountable"]["recall"] == pytest.approx(1.0)
    assert row["accountable"]["classes"] == ["baddiode", "hotspot"]


def test_a_hit_on_a_reflection_probe_is_a_false_positive_not_a_match():
    """``reflection`` is labelled glint — a detection landing on one is the exact
    false positive the probe exists to catch, and must never score as a find."""
    per_frame = [_frame(gt=[("reflection", (0, 0)), ("hotspot", (100, 0))],
                        dets=[(0, 0)])]

    row = gpe._score_at_threshold(per_frame, 0.0, _BLOCK072_VOCAB, "hotspot_unet")

    acc = row["accountable"]
    assert acc["matched"] == 0                       # the hotspot was missed
    assert acc["recall"] == pytest.approx(0.0)
    assert acc["precision_strict"] == pytest.approx(0.0)
    assert acc["precision_any_real_defect"] == pytest.approx(0.0)
    # It DID land on a labelled polygon, so it is not "unmarked area" either.
    assert acc["flags_on_unmarked_area"] == 0


def test_strict_and_any_real_defect_precision_split_on_a_wrong_head_hit():
    """A flag on a real dead string: an FP for the seg-head (it is not that
    head's class), but a real fault found. Both numbers are reported so the
    difference between them is visible instead of being a judgement call."""
    per_frame = [_frame(gt=[("deadstring", (0, 0)), ("hotspot", (100, 0))],
                        dets=[(0, 0)])]

    acc = gpe._score_at_threshold(
        per_frame, 0.0, _BLOCK072_VOCAB, "hotspot_unet")["accountable"]

    assert acc["precision_strict"] == pytest.approx(0.0)
    assert acc["precision_any_real_defect"] == pytest.approx(1.0)


def test_flags_on_unmarked_area_counts_only_what_matched_nothing():
    per_frame = [_frame(gt=[("hotspot", (0, 0))], dets=[(0, 0), (500, 500)])]

    acc = gpe._score_at_threshold(
        per_frame, 0.0, _BLOCK072_VOCAB, "hotspot_unet")["accountable"]

    assert acc["matched"] == 1
    assert acc["flags_on_unmarked_area"] == 1
    assert acc["precision_strict"] == pytest.approx(0.5)


def test_recall_only_stratum_is_flagged_from_its_own_manifest(tmp_path):
    """Stratum B's frames were chosen because they hold faults, so it has no
    verified-clean frame in which a false positive could have occurred. The
    report must carry that forward, or its precision gets quoted by someone who
    never opened the manifest."""
    (tmp_path / "MANIFEST.json").write_text(json.dumps({
        "measures": "RECALL ONLY — frames were selected for containing faults",
    }), encoding="utf-8")

    assert gpe._stratum_measures(tmp_path).startswith("RECALL ONLY")
    assert gpe.measures_recall_only(
        {"stratum_measures": gpe._stratum_measures(tmp_path)})
    assert not gpe.measures_recall_only(
        {"stratum_measures": "precision AND recall"})
    assert not gpe.measures_recall_only({})           # unstated is not recall-only


def test_no_component_means_no_accountable_block():
    per_frame = [_frame(gt=[("hotspot", (0, 0))], dets=[(0, 0)])]

    row = gpe._score_at_threshold(per_frame, 0.0, _BLOCK072_VOCAB, None)

    assert "accountable" not in row
