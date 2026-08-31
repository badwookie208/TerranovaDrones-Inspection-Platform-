"""Tests for scripts/stamp_content_invariant_adjudications.py.

The script's job is to decide which operator verdicts survive a crop-grid
change. On 2026-08-30 it stamped 368 of block 087's adjudications against a
transition the corpus **never crossed**: it validated the inset it was moving
TO (against the running code) and took the inset it was moving FROM out of a
hard-coded table, with nothing tying that to the detections on disk.

Most of these tests are about the origin now being checked.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import stamp_content_invariant_adjudications as S  # noqa: E402

_TAIL = "dims:1002x2008+gsd:0.894+gap:0.0"


def _gv(sem):
    return f"cropgrid-{sem}+{_TAIL}"


# --------------------------------------------------------------------------- #
# corpus_grid_semver — can this corpus state its own grid?
# --------------------------------------------------------------------------- #

def test_a_unanimous_corpus_states_its_grid():
    dets = {"a": {"crop_grid_version": _gv("1.1.0")},
            "b": {"crop_grid_version": _gv("1.1.0")}}
    assert S.corpus_grid_semver(dets) == "1.1.0"


def test_ONE_unstamped_record_makes_the_whole_corpus_silent():
    """🔑 The partial-stamp trap. Taking the semver of whichever records happen
    to carry one lets a stamped minority speak for an unstamped majority."""
    dets = {"a": {"crop_grid_version": _gv("1.1.0")}, "b": {}}
    assert S.corpus_grid_semver(dets) is None


def test_a_disagreeing_corpus_is_silent():
    dets = {"a": {"crop_grid_version": _gv("1.1.0")},
            "b": {"crop_grid_version": _gv("1.2.0")}}
    assert S.corpus_grid_semver(dets) is None


def test_an_empty_corpus_is_silent_not_agreeing():
    assert S.corpus_grid_semver({}) is None


# --------------------------------------------------------------------------- #
# retained_band — the direction check
# --------------------------------------------------------------------------- #

def test_a_shrink_yields_a_band_inside_the_old_crop():
    lo, hi = S.retained_band(0.06, 0.09)
    assert 0 < lo < hi < S.CROP_PX


def test_a_GROW_refuses_and_says_what_to_do_instead():
    """Block 087's real move was 0.12 -> 0.09: the crop GREW. Nothing was
    cropped out, so this script's question is vacuous, and the live risk (added
    ground at top and bottom) is one it cannot see."""
    with pytest.raises(ValueError, match="GREW"):
        S.retained_band(0.12, 0.09)
    with pytest.raises(ValueError, match="verdict type"):
        S.retained_band(0.12, 0.09)


# --------------------------------------------------------------------------- #
# main() — the origin guard, end to end
# --------------------------------------------------------------------------- #

def _site(tmp_path, det_gv, n=3):
    (tmp_path / "analysis").mkdir(parents=True)
    (tmp_path / "review_queue").mkdir(parents=True)
    dets = [{"detection_id": f"d{i}",
             "defect_bbox_crop_px": [120, 120, 130, 130]} for i in range(n)]
    if det_gv is not None:
        for d in dets:
            d["crop_grid_version"] = det_gv
    (tmp_path / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (tmp_path / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": {
            f"d{i}": {"verdict": "confirmed"} for i in range(n)}}),
        encoding="utf-8")
    return tmp_path


def test_an_UNSTAMPED_corpus_refuses_rather_than_being_assumed_to_match(tmp_path, capsys):
    """This is block 087 exactly: detected 2026-08-12, before grid stamping
    shipped, so it cannot state its own grid. It was stamped anyway."""
    site = _site(tmp_path, det_gv=None)
    assert S.main([str(site), "--apply"]) == 2
    err = capsys.readouterr().err
    assert "do not state which grid produced them" in err
    # and nothing was written
    doc = json.loads((site / "review_queue" / "adjudications.json").read_text("utf-8"))
    assert all("content_invariant_through" not in v
               for v in doc["adjudications"].values())


def test_a_corpus_from_the_WRONG_source_grid_refuses(tmp_path, capsys):
    site = _site(tmp_path, det_gv=_gv("1.0.0"))
    assert S.main([str(site), "--apply"]) == 2
    assert "'1.0.0'" in capsys.readouterr().err


def test_the_declared_source_grid_is_accepted(tmp_path):
    """The guard must refuse the wrong origin without refusing the right one."""
    site = _site(tmp_path, det_gv=_gv("1.1.0"))
    assert S.main([str(site)]) == 0


def test_the_origin_guard_runs_BEFORE_anything_is_written(tmp_path):
    """Same rule the money gate follows: a file that exists is a file that can
    be acted on."""
    site = _site(tmp_path, det_gv=None)
    S.main([str(site), "--apply"])
    assert not (site / "review_queue" /
                "adjudications.json.pre-content-stamp.bak").exists()
