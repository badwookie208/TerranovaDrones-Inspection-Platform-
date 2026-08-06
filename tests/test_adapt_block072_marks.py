"""Tests for ``scripts/adapt_block072_marks_to_gold_set.py``.

The load-bearing test here is ``test_unreturned_frames_are_excluded_not_clean``. The
eval harness treats "in the MANIFEST with no ``.gt.json``" as a **verified-clean
negative**, and negatives are the denominator of precision. So a frame the operator
never returned must never reach the MANIFEST — otherwise "I didn't get to it" silently
becomes "I checked it and it was clean", and precision inflates by exactly the number
of frames nobody looked at.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "adapt_block072_marks_to_gold_set.py"


def _mod():
    spec = importlib.util.spec_from_file_location("adapt_b072", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


MOD = _mod()


# --------------------------------------------------------------------------
# Ink detection
# --------------------------------------------------------------------------

def _grey(h=64, w=80, value=120) -> Image.Image:
    return Image.fromarray(np.full((h, w), value, np.uint8), "L").convert("RGB")


def test_greyscale_render_yields_no_ink():
    """An unmarked render must produce nothing — this is what makes a frame CLEAN."""
    assert not MOD._ink_mask(np.asarray(_grey())).any()


def test_magenta_is_detected_as_ink():
    im = _grey()
    ImageDraw.Draw(im).rectangle([10, 10, 40, 40], outline=(255, 0, 255), width=3)
    assert MOD._ink_mask(np.asarray(im)).any()


def test_bright_greyscale_is_not_mistaken_for_ink():
    """A white-hot saturated region has r==g==b and must not read as a mark."""
    assert not MOD._ink_mask(np.asarray(_grey(value=255))).any()


def test_ink_becomes_a_polygon():
    im = _grey(200, 200)
    ImageDraw.Draw(im).rectangle([40, 40, 120, 120], outline=(255, 0, 255), width=4)
    polys = MOD._polygons_from_mask(MOD._ink_mask(np.asarray(im)))
    assert len(polys) == 1
    assert len(polys[0]) >= 3
    assert all(len(pt) == 2 for pt in polys[0])


def test_two_separate_marks_become_two_polygons():
    im = _grey(200, 200)
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, 50, 50], outline=(255, 0, 255), width=3)
    d.rectangle([120, 120, 180, 180], outline=(255, 0, 255), width=3)
    assert len(MOD._polygons_from_mask(MOD._ink_mask(np.asarray(im)))) == 2


def test_speck_is_ignored():
    """A stray pixel is not a mark."""
    im = _grey(64, 64)
    im.putpixel((30, 30), (255, 0, 255))
    assert MOD._polygons_from_mask(MOD._ink_mask(np.asarray(im))) == []


# --------------------------------------------------------------------------
# Filename parsing
# --------------------------------------------------------------------------

@pytest.mark.parametrize("name,expected", [
    ("DJI_20260731133526_0001_T.png", ("DJI_20260731133526_0001_T", None)),
    ("DJI_20260731133526_0001_Thotspot.png", ("DJI_20260731133526_0001_T", "hotspot")),
    ("DJI_20260731133526_0001_Tdeadstring.png", ("DJI_20260731133526_0001_T", "deadstring")),
    ("DJI_20260731133526_0001_Treflection.png", ("DJI_20260731133526_0001_T", "reflection")),
])
def test_recognised_names(name, expected):
    assert MOD._parse_name(name) == expected


@pytest.mark.parametrize("name", [
    "notes.txt", "peeked.txt", "DJI_x_T.png",
    "DJI_20260731133526_0001_Tbanana.png",   # not a known class
    "screenshot.png",
])
def test_unrecognised_names_are_rejected(name):
    assert MOD._parse_name(name) is None


# --------------------------------------------------------------------------
# End-to-end through main()
# --------------------------------------------------------------------------

def _fixture(tmp_path: Path, returned: dict[str, str | None], n_expected: int = 5):
    """Build a frame list + a labelled dir. ``returned`` maps frame_id -> class|None."""
    ids = [f"DJI_2026073113{i:04d}_000{i}_T" for i in range(n_expected)]
    gold = tmp_path / "gold"
    gold.mkdir()
    (gold / "frames.json").write_text(json.dumps({
        "frames": [{"frame_id": i, "source_thermal_sha256": f"sha{n}"}
                   for n, i in enumerate(ids)]
    }), encoding="utf-8")

    lab = tmp_path / "labelled"
    lab.mkdir()
    for fid, cls in returned.items():
        im = _grey(120, 160)
        if cls:
            ImageDraw.Draw(im).rectangle([20, 20, 80, 80], outline=(255, 0, 255), width=4)
        im.save(lab / f"{fid}{cls or ''}.png")
    return ids, gold / "frames.json", lab, tmp_path / "out"


def _run(monkeypatch, frame_list, lab, out, stratum="a"):
    import sys
    monkeypatch.setattr(sys, "argv", [
        "prog", "--stratum", stratum, "--frame-list", str(frame_list),
        "--labelled-dir", str(lab), "--out-dir", str(out)])
    assert MOD.main() == 0
    return json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))


def test_unreturned_frames_are_excluded_not_clean(tmp_path, monkeypatch):
    """🔴 THE LOAD-BEARING TEST.

    5 frames expected, 2 returned. The 3 unreturned ones must NOT appear in the
    manifest — if they did, the harness would score them as verified-clean negatives
    and precision would be inflated by frames nobody reviewed.
    """
    ids, fl, lab, out = _fixture(tmp_path, {
        "DJI_20260731130000_0000_T": None,
        "DJI_20260731130001_0001_T": "hotspot",
    })
    man = _run(monkeypatch, fl, lab, out)

    assert man["n_frames"] == 2
    assert {f["frame_id"] for f in man["frames"]} == set(ids[:2])
    assert man["n_not_returned_excluded"] == 3
    assert set(man["not_returned_excluded"]) == set(ids[2:])


def test_operator_note_is_recorded_without_promoting_frames_to_clean(tmp_path, monkeypatch):
    """The operator's account of the un-returned frames is evidence, not a verdict.

    On stratum B the answer was "some were nothing found and the others I couldn't
    tell" — two different things, inseparable from outside. A can't-tell frame may
    hold a real fault, so the note is recorded and the frames stay excluded.
    """
    import sys

    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": "hotspot"})
    note = "some were nothing found and the others i couldnt tell"
    monkeypatch.setattr(sys, "argv", [
        "prog", "--stratum", "b", "--frame-list", str(fl),
        "--labelled-dir", str(lab), "--out-dir", str(out),
        "--not-returned-note", note])
    assert MOD.main() == 0
    man = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))

    assert man["not_returned_operator_note"] == note
    assert man["n_not_returned_excluded"] == 4
    assert man["n_clean_frames"] == 0                  # none promoted
    assert man["n_frames"] == 1                        # the note adds no frames


def test_clean_frame_gets_no_gt_file_but_is_in_the_manifest(tmp_path, monkeypatch):
    """That combination is precisely how the harness records a negative."""
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": None})
    man = _run(monkeypatch, fl, lab, out)

    assert man["n_clean_frames"] == 1
    assert not (out / f"{ids[0]}.gt.json").exists()
    assert man["frames"][0]["n_defects"] == 0


def test_marked_frame_writes_a_gt_file(tmp_path, monkeypatch):
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": "baddiode"})
    _run(monkeypatch, fl, lab, out)

    doc = json.loads((out / f"{ids[0]}.gt.json").read_text(encoding="utf-8"))
    assert doc["coordinate_frame"] == "pixel"
    assert doc["classes"] == ["baddiode"]
    assert len(doc["polygons"]) == 1
    assert doc["source_thermal_sha256"] == "sha0"      # taken from the frame list


def test_two_classes_on_one_frame_merge_into_one_gt_file(tmp_path, monkeypatch):
    """The operator saves one copy per class; the gold set wants one file per frame."""
    fid = "DJI_20260731130000_0000_T"
    ids, fl, lab, out = _fixture(tmp_path, {fid: "hotspot"})
    im = _grey(120, 160)
    ImageDraw.Draw(im).rectangle([100, 20, 150, 70], outline=(255, 0, 255), width=4)
    im.save(lab / f"{fid}deadstring.png")

    man = _run(monkeypatch, fl, lab, out)
    doc = json.loads((out / f"{fid}.gt.json").read_text(encoding="utf-8"))
    assert sorted(doc["classes"]) == ["deadstring", "hotspot"]
    assert len(doc["polygons"]) == 2
    assert man["n_frames"] == 1          # still ONE frame, not two


def test_a_class_named_file_with_no_ink_is_skipped(tmp_path, monkeypatch):
    """Named 'hotspot' but nothing drawn: do not invent a polygon."""
    fid = "DJI_20260731130000_0000_T"
    ids, fl, lab, out = _fixture(tmp_path, {})
    _grey(120, 160).save(lab / f"{fid}hotspot.png")

    man = _run(monkeypatch, fl, lab, out)
    assert man["n_defects"] == 0
    assert man["n_clean_frames"] == 1     # counted as reviewed-and-clean, which it is


def test_stray_files_do_not_enter_the_set(tmp_path, monkeypatch):
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": None})
    (lab / "peeked.txt").write_text("", encoding="utf-8")
    _grey(50, 50).save(lab / "random_screenshot.png")

    man = _run(monkeypatch, fl, lab, out)
    assert man["n_frames"] == 1


def test_peeked_frames_are_recorded_as_anchored(tmp_path, monkeypatch):
    """Blindness broken on one frame costs one frame — but it must be recorded."""
    fid = "DJI_20260731130000_0000_T"
    ids, fl, lab, out = _fixture(tmp_path, {fid: "hotspot"})
    (lab / "peeked.txt").write_text(f"{fid}.png\n", encoding="utf-8")

    man = _run(monkeypatch, fl, lab, out)
    assert man["anchored_frames"] == [fid]


def test_stratum_b_manifest_says_recall_only(tmp_path, monkeypatch):
    """B is selected for containing faults, so precision from it would be meaningless."""
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": "hotspot"})
    man = _run(monkeypatch, fl, lab, out, stratum="b")
    assert "RECALL ONLY" in man["measures"]
    assert man["never_pool_with"] == "stratum_a"


def test_stratum_a_manifest_claims_precision_and_recall(tmp_path, monkeypatch):
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": None})
    man = _run(monkeypatch, fl, lab, out, stratum="a")
    assert "precision" in man["measures"].lower()
    assert man["never_pool_with"] == "stratum_b"


def test_manifest_records_the_label_unit_caveat(tmp_path, monkeypatch):
    """R1 labels per module; this labels as-drawn. The difference must not be silent."""
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": "deadstring"})
    man = _run(monkeypatch, fl, lab, out)
    assert man["label_unit"] == "as_drawn_ink_blob"
    assert "affected_module" in man["label_unit_caveat"]


def test_reflection_is_flagged_as_a_non_defect(tmp_path, monkeypatch):
    """Sun glint is labelled so false positives can be measured — not as a defect."""
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": "reflection"})
    man = _run(monkeypatch, fl, lab, out)
    assert "reflection" in man["non_defect_classes"]


def test_manifest_records_the_accountable_detector(tmp_path, monkeypatch):
    """Scoring a uniform fault against the hotspot head understates by construction."""
    ids, fl, lab, out = _fixture(tmp_path, {"DJI_20260731130000_0000_T": "deadstring"})
    man = _run(monkeypatch, fl, lab, out)
    assert man["accountable_detector"]["deadstring"] == "uniform_anomaly"
    assert man["accountable_detector"]["hotspot"] == "hotspot_unet"
