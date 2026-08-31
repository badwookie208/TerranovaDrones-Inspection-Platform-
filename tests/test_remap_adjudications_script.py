"""Tests for scripts/remap_adjudications_across_grid.py.

The script carries verdicts across a grid re-key. It needs BOTH conditions:
the module must be exactly remappable (identity), and the verdict must be a
rejection (content) -- because the crop GREW, adding ground at the top and
bottom edges, which reinforces a rejection but can flip a confirmation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import remap_adjudications_across_grid as R  # noqa: E402
from ml.inference.solar.thermal.module_crops import CROP_GRID_VERSION  # noqa: E402


def _poly(x, y, h=2.0):
    return [[x - h, y - h], [x + h, y - h], [x + h, y + h], [x - h, y + h]]


def _site(tmp_path, adjs, old, new):
    (tmp_path / "analysis").mkdir(parents=True, exist_ok=True)
    (tmp_path / "review_queue").mkdir(parents=True, exist_ok=True)
    (tmp_path / "analysis" / "solar_detections.json").write_text(
        json.dumps(new), encoding="utf-8")
    oldp = tmp_path / "old_detections.json"
    oldp.write_text(json.dumps(old), encoding="utf-8")
    (tmp_path / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": adjs}), encoding="utf-8")
    return tmp_path, oldp


def _read(site):
    return json.loads(
        (site / "review_queue" / "adjudications.json").read_text("utf-8")
    )["adjudications"]


#: One module that re-keyed r1m3 -> r1m4, seen at the same pixel position.
_OLD = [{"frame_id": "F1", "module_id": "F1:r1m3", "pixel_polygon": _poly(100, 100)}]
_NEW = [{"frame_id": "F1", "module_id": "F1:r1m4", "pixel_polygon": _poly(100, 100)}]


def test_a_REJECTION_on_a_remapped_module_is_carried(tmp_path):
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "rejection_reason": "bare ground",
               "module_id": "F1:r1m3"}}, _OLD, _NEW)
    assert R.main([str(site), str(oldp), "--apply"]) == 0
    rec = _read(site)["d1"]
    assert rec["module_id"] == "F1:r1m4"
    assert rec["module_id_remapped_from"] == "F1:r1m3"
    assert rec["crop_grid_version"] == CROP_GRID_VERSION


def test_a_CONFIRMATION_is_not_carried_even_when_the_module_remaps(tmp_path):
    """The crop grew and now shows ground nobody judged. More ground reinforces
    a rejection; it can flip a confirmation."""
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot",
               "module_id": "F1:r1m3"}}, _OLD, _NEW)
    assert R.main([str(site), str(oldp), "--apply"]) == 0
    rec = _read(site)["d1"]
    assert rec["module_id"] == "F1:r1m3"          # untouched
    assert "crop_grid_version" not in rec          # so the join still refuses


def test_an_UNMAPPABLE_module_is_not_carried_even_when_it_is_a_rejection(tmp_path):
    """Both conditions are required. Here the identity half fails."""
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r9m9"}}, _OLD, _NEW)
    assert R.main([str(site), str(oldp), "--apply"]) == 0
    assert "crop_grid_version" not in _read(site)["d1"]


def test_refusal_is_the_DEFAULT_and_needs_no_write(tmp_path):
    """Nothing this script declines to touch can be admitted by accident: a
    carry takes a positive write, and everything else stays unstamped."""
    site, oldp = _site(tmp_path, {
        "a": {"verdict": "confirmed", "module_id": "F1:r1m3"},
        "b": {"verdict": "unsure", "module_id": "F1:r1m3"},
        "c": {"verdict": "rejected", "module_id": "F1:r9m9"},
        "d": {"verdict": "rejected"},
    }, _OLD, _NEW)
    assert R.main([str(site), str(oldp), "--apply"]) == 0
    assert all("crop_grid_version" not in r for r in _read(site).values())


def test_the_same_file_on_both_sides_is_refused(tmp_path):
    """Comparing a detection set with itself would report a confident success
    for a comparison that never happened."""
    site, _ = _site(tmp_path, {}, _OLD, _NEW)
    same = site / "analysis" / "solar_detections.json"
    assert R.main([str(site), str(same), "--apply"]) == 2


def test_a_dry_run_writes_nothing(tmp_path):
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r1m3"}}, _OLD, _NEW)
    assert R.main([str(site), str(oldp)]) == 0
    assert "crop_grid_version" not in _read(site)["d1"]
    assert not (site / "review_queue" /
                "adjudications.json.pre-remap.bak").exists()


def test_it_is_idempotent(tmp_path):
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r1m3"}}, _OLD, _NEW)
    R.main([str(site), str(oldp), "--apply"])
    first = _read(site)["d1"]
    R.main([str(site), str(oldp), "--apply"])
    assert _read(site)["d1"] == first


@pytest.mark.parametrize("field,value", [
    ("verdict", "confirmed"), ("verdict_class", "bypass_diode"),
    ("rejection_reason", "bare ground"), ("decided_at_utc", "2026-08-20T00:00:00Z"),
])
def test_no_verdict_field_is_ever_altered(tmp_path, field, value):
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r1m3", field: value}},
        _OLD, _NEW)
    R.main([str(site), str(oldp), "--apply"])
    assert _read(site)["d1"][field] == value


def test_the_immutable_field_check_ABORTS_and_is_not_decorative(tmp_path, monkeypatch):
    """The verification is a net, so the script passing does not exercise it.
    Corrupt the baseline it compares against and the write must be reported as
    a failure rather than sailing through."""
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r1m3"}}, _OLD, _NEW)
    monkeypatch.setattr(
        R.copy, "deepcopy",
        lambda d: {k: {**v, "verdict": "TAMPERED"} for k, v in d.items()})
    assert R.main([str(site), str(oldp), "--apply"]) == 3


def test_a_lost_adjudication_ABORTS(tmp_path, monkeypatch):
    """Losing a record is the failure that would be quietest of all."""
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r1m3"}}, _OLD, _NEW)
    monkeypatch.setattr(R.copy, "deepcopy",
                        lambda d: {**d, "ghost": {"verdict": "rejected"}})
    assert R.main([str(site), str(oldp), "--apply"]) == 3


def test_a_second_run_cannot_apply_a_CHAINED_remap(tmp_path):
    """🔴 The bite the already-stamped short circuit actually takes.

    Here the remap contains BOTH r1m3 -> r1m4 and r1m4 -> r1m5, because a
    one-module row shift moves every index. After one run the record says r1m4;
    a second pass that re-read it would follow the next link and land on r1m5 --
    a verdict walking down the row, one module per run, silently.
    """
    old = [{"frame_id": "F1", "module_id": "F1:r1m3", "pixel_polygon": _poly(100, 100)},
           {"frame_id": "F1", "module_id": "F1:r1m4", "pixel_polygon": _poly(200, 200)}]
    new = [{"frame_id": "F1", "module_id": "F1:r1m4", "pixel_polygon": _poly(100, 100)},
           {"frame_id": "F1", "module_id": "F1:r1m5", "pixel_polygon": _poly(200, 200)}]
    site, oldp = _site(tmp_path, {
        "d1": {"verdict": "rejected", "module_id": "F1:r1m3"}}, old, new)

    assert R.main([str(site), str(oldp), "--apply"]) == 0
    assert _read(site)["d1"]["module_id"] == "F1:r1m4"

    assert R.main([str(site), str(oldp), "--apply"]) == 0
    assert _read(site)["d1"]["module_id"] == "F1:r1m4"      # NOT r1m5
    assert _read(site)["d1"]["module_id_remapped_from"] == "F1:r1m3"
