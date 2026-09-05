"""The sheet must not become a second, unblinded view of the same sample.

⭐ A contact sheet is a convenience: 171 items one dialog at a time is
slow for a reason unrelated to the hard ones, since most crops are obvious in a
second. But a convenience laid over an evaluation sample is exactly where the
sample gets quietly ruined — by sorting it, by showing the model's score, or by
letting someone answer from a low-resolution reproduction.

These tests pin the three properties that keep it a convenience.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "holdout_contact_sheet",
    Path(__file__).resolve().parents[1] / "scripts" / "holdout_contact_sheet.py")
sheet_mod = importlib.util.module_from_spec(_SPEC)
sys.modules["holdout_contact_sheet"] = sheet_mod
_SPEC.loader.exec_module(sheet_mod)


def _site(tmp_path: Path, n=6, *, adjudications=None) -> Path:
    import cv2

    site = tmp_path / "site"
    (site / "analysis" / "thumbnails").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    dets = []
    for i in range(n):
        for kind in ("thermal", "rgb"):
            cv2.imwrite(str(site / "analysis" / "thumbnails" / f"cur{i}_{kind}.png"),
                        np.full((256, 256, 3), 10 * i, np.uint8))
        dets.append({
            "detection_id": f"cur{i}", "module_id": f"m{i}",
            "delta_t_c": 10.0 + i,
            "crop_fabricated_fraction": 0.9 if i == 3 else 0.0,
            "artifact_score": 0.99,
            "thermal_thumbnail": f"thumbnails/cur{i}_thermal.png",
            "rgb_thumbnail": f"thumbnails/cur{i}_rgb.png",
        })
    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adjudications or {}}), encoding="utf-8")
    return site


def _doc(order):
    return {"members": [{"detection_id": f"cur{i}", "module_id": f"m{i}"}
                        for i in order]}


def test_tiles_are_in_DRAW_ORDER_and_nothing_re_sorts_them(tmp_path):
    """🔴 Grouping by temperature or similarity is the obvious convenience
    and it is the one that breaks the sample: it puts the easy ones together,
    so they get worked as a block and answered out of order. The holdout is the
    fully-adjudicated PREFIX of the draw, so the order IS the sample."""
    site = _site(tmp_path)
    order = [4, 1, 5, 0, 3, 2]
    tiles = sheet_mod._tiles(site, _doc(order), limit=99)
    assert [t["module_id"] for t in tiles] == [f"m{i}" for i in order]
    assert [t["pos"] for t in tiles] == list(range(6))


def test_the_limit_takes_a_PREFIX_not_a_selection(tmp_path):
    site = _site(tmp_path)
    tiles = sheet_mod._tiles(site, _doc(range(6)), limit=3)
    assert [t["pos"] for t in tiles] == [0, 1, 2]


def test_an_ALREADY_ANSWERED_member_is_marked_so_it_can_be_skipped(tmp_path):
    """The panel pre-fills it, so the operator's time is the thing being saved.
    29 of the first 200 on block 087 are in this state."""
    site = _site(tmp_path, adjudications={
        "OLD-k": {"module_id": "m2", "verdict": "rejected"}})
    tiles = sheet_mod._tiles(site, _doc(range(6)), limit=99)
    assert [t["done"] for t in tiles] == [False, False, True, False, False, False]


def test_a_CONFLICTED_module_is_not_marked_done(tmp_path):
    """⚠️ It has verdicts, but they contradict on the training label, so
    the panel deliberately leaves it unanswered and it BLOCKS the prefix.
    Marking it done would send the operator past the one item that stops the
    holdout from completing."""
    site = _site(tmp_path, adjudications={
        "k1": {"module_id": "m2", "verdict": "rejected"},
        "k2": {"module_id": "m2", "verdict": "confirmed",
               "verdict_class": "multi_cell_hotspot"}})
    t = sheet_mod._tiles(site, _doc(range(6)), limit=99)[2]
    assert t["ambiguous"] is True and t["done"] is False


def test_an_UNJUDGEABLE_crop_is_flagged_rather_than_dropped(tmp_path):
    """Above the adjudicability limit the crop is partly invented by the warp's
    edge smear. Flagged so it is marked `unsure` quickly — dropping it would
    stop the prefix there permanently."""
    tiles = sheet_mod._tiles(_site(tmp_path), _doc(range(6)), limit=99)
    assert tiles[3]["fab"] == 0.9
    assert all(t["fab"] == 0.0 for t in tiles if t["pos"] != 3)


def test_the_sheet_carries_NO_model_score_and_NO_class(tmp_path):
    """The same blinding as the queue. A sheet that showed the score would
    reintroduce the model's prior on every item, which is the one thing these
    labels exist to be independent of."""
    tiles = sheet_mod._tiles(_site(tmp_path), _doc(range(6)), limit=99)
    for t in tiles:
        assert set(t) == {"pos", "module_id", "det", "done", "ambiguous", "fab"}
    # ...and the label drawn on the tile mentions neither.
    assert "score" not in sheet_mod.BANNER.lower()


def test_the_banner_states_the_CURRENT_registration_not_the_old_one(tmp_path):
    """🔴 Changed 2026-09-05, and the DIRECTION of the change is the point.

    This used to assert the banner says "UNREGISTERED", resting on an offset
    measured at up to ~136 px of a 256 px crop. #812 found the cause — the two
    cameras do not fire together, ~150 ms = ~96 visible px at cruise — and
    correcting it from XMP alone leaves ~11 visible px, about **3 thermal px**.
    #772 separately recovered the 4.5% of frames that were being shown a DJI
    palette RENDER of the thermal instead of a photograph.

    ⚠️ An overstated caveat is not the safe default here. "Use RGB for context
    only" teaches the reader to discount evidence that is now good, and a label
    recorded that way is as much a product of a wrong banner as of a wrong
    crop. The banner has to track the crops in BOTH directions.

    ⚠️ And it describes the CROPS, not the code: a sheet rendered from
    thumbnails written before #808/#812/#772 still shows the old geometry
    whatever this string says. Re-cut before rendering.
    """
    assert "UNREGISTERED" not in sheet_mod.BANNER, (
        "the retired claim is back, and it overstates the offset ~40x")
    assert "context only" not in sheet_mod.BANNER
    assert "3 thermal px" in sheet_mod.BANNER
    # Still ON THE IMAGE, which was the original point and is unchanged.
    assert "DRAW ORDER" in sheet_mod.BANNER


def test_a_MISSING_crop_is_drawn_not_skipped(tmp_path):
    """⚠️ Skipping would shift every tile after it and silently break the
    #position labels the operator navigates by — the sheet would then point at
    the wrong item in the panel."""
    site = _site(tmp_path)
    (site / "analysis" / "thumbnails" / "cur2_thermal.png").unlink()
    out = tmp_path / "sheets"
    tiles = sheet_mod._tiles(site, _doc(range(6)), limit=99)
    paths = sheet_mod._render(site, tiles, out, per_sheet=40)
    assert len(paths) == 1 and paths[0].is_file()
    assert [t["pos"] for t in tiles] == list(range(6)), "positions shifted"


def test_it_refuses_a_legacy_holdout_that_has_no_draw_order(tmp_path, capsys):
    """A bare list has no order, so sheeting it would invent one and present it
    as the sample."""
    site = _site(tmp_path)
    p = tmp_path / "old.json"
    p.write_text(json.dumps(["cur0", "cur1"]), encoding="utf-8")
    rc = sheet_mod.main([str(site), str(p), str(tmp_path / "out")])
    assert rc == 1
    assert "no ordered members" in capsys.readouterr().out
