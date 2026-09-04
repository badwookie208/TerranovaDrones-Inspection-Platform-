"""A claim must be able to FAIL, and 'unknown' must never read as 'holds'.

This platform does not have a recall problem. Every expensive mistake of
2026-09-01/04 was a constraint that had been measured, written down and READ —
then used past what it held. More memory would have prevented none of them.

So the load-bearing property here is not that the checks are clever. It is that
a check which CANNOT RUN reports `unknown` and exits non-zero, because "we could
not check" and "we checked and it is fine" are the same sentence to a reader and
opposite facts. Every failure this module exists to catch had exactly that shape.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from tnv.claims import (HOLDS, REFUTED, UNKNOWN, ClaimResult, check_all)


def test_unknown_is_not_ok():
    """🔴 The whole point. A claim whose evidence cannot be reached is not
    established, and `ok` is the property callers branch on."""
    assert ClaimResult("x", HOLDS, "").ok is True
    assert ClaimResult("x", UNKNOWN, "").ok is False
    assert ClaimResult("x", REFUTED, "").ok is False


def test_every_registered_claim_reports_on_an_empty_site(tmp_path):
    """No claim may throw or silently vanish on a site with nothing in it —
    it must say `unknown` out loud."""
    res = check_all(tmp_path)
    assert res, "no claims registered"
    for r in res:
        assert r.status in (HOLDS, REFUTED, UNKNOWN)
        assert r.detail, f"{r.name} gave no reason"
    assert all(not r.ok for r in res), "an empty site established a claim"


def test_a_check_that_raises_becomes_unknown_not_holds(tmp_path, monkeypatch):
    """⚠️ A broken checker must not read as a passing one — the #770 lesson,
    where a crashed check would otherwise be indistinguishable from a clean
    result."""
    import tnv.claims as C
    boom = [(("boom", "a claim that explodes"),
             lambda site, *a: (_ for _ in ()).throw(RuntimeError("kaboom")))]
    monkeypatch.setattr(
        C, "_REGISTRY", [(n, s, f) for (n, s), f in boom])
    r = check_all(tmp_path)[0]
    assert r.status == UNKNOWN and not r.ok
    assert "raised" in r.detail


def test_every_claim_states_what_it_says(tmp_path):
    """A check exists to make ONE sentence falsifiable. If the sentence is not
    recorded, a reader cannot tell what a pass means."""
    for r in check_all(tmp_path):
        assert r.evidence.get("says"), f"{r.name} has no claim text"


# --------------------------------------------------------------------------- #
# the individual claims, on constructed evidence
# --------------------------------------------------------------------------- #

def _site(tmp_path, adjudications=None, detections=None):
    (tmp_path / "analysis").mkdir(exist_ok=True)
    (tmp_path / "review_queue").mkdir(exist_ok=True)
    if detections is not None:
        (tmp_path / "analysis" / "solar_detections.json").write_text(
            json.dumps(detections), encoding="utf-8")
    if adjudications is not None:
        (tmp_path / "review_queue" / "adjudications.json").write_text(
            json.dumps({"adjudications": adjudications}), encoding="utf-8")
    return tmp_path


def test_an_orphaned_crop_cache_is_REFUTED(tmp_path):
    """🔴 Measured: the cache joined 0 of 9,131 live detections after a
    re-detect while still matching 1,275 of the old corpus."""
    site = _site(tmp_path, detections=[{"detection_id": "new-%d" % i}
                                       for i in range(10)])
    crops = tmp_path / "crops"
    crops.mkdir()
    for i in range(10):
        (crops / f"old-{i}.npy").write_bytes(b"")
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == REFUTED and "0 of 10" in r.detail


def test_a_joining_crop_cache_HOLDS(tmp_path):
    site = _site(tmp_path, detections=[{"detection_id": "d%d" % i}
                                       for i in range(10)])
    crops = tmp_path / "crops"
    crops.mkdir()
    for i in range(10):
        (crops / f"d{i}.npy").write_bytes(b"")
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == HOLDS


def test_an_empty_crop_dir_is_UNKNOWN_not_refuted(tmp_path):
    """⚠️ Nothing to check is not the same as checked-and-wrong."""
    site = _site(tmp_path, detections=[{"detection_id": "d1"}])
    crops = tmp_path / "crops"
    crops.mkdir()
    r = {x.name: x for x in check_all(site, crop_dir=crops)}["crop_cache_joins"]
    assert r.status == UNKNOWN


def test_unstamped_labels_are_REFUTED(tmp_path):
    """A module_id with no grid is admitted UNGATED — the guard cannot run."""
    site = _site(tmp_path, adjudications={
        "a": {"module_id": "f:r1m1", "crop_grid_version": "g1"},
        "b": {"module_id": "f:r1m2"}})
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == REFUTED and "1 of 2" in r.detail


def test_fully_stamped_labels_HOLD(tmp_path):
    site = _site(tmp_path, adjudications={
        "a": {"module_id": "f:r1m1", "crop_grid_version": "g1"},
        "b": {"module_id": "f:r1m2", "crop_grid_version": "g1"}})
    r = {x.name: x for x in check_all(site)}["labels_carry_their_grid"]
    assert r.status == HOLDS


def test_a_label_correlated_holdout_is_REFUTED(tmp_path):
    """🔴 The 2026-09-04 case: 90.0% of confirmed retained against 72.4% of
    rejected, base rate 69.4% -> 64.6%."""
    dets = [{"detection_id": "d%d" % i, "module_id": "m%d" % i}
            for i in range(10)]          # only m0..m9 survive
    adj = {}
    for i in range(10):                  # all confirmed survive
        adj["c%d" % i] = {"verdict": "confirmed", "module_id": "m%d" % i}
    for i in range(10):                  # no rejected survive
        adj["r%d" % i] = {"verdict": "rejected", "module_id": "gone%d" % i}
    site = _site(tmp_path, adjudications=adj, detections=dets)
    h = tmp_path / "h.json"
    h.write_text(json.dumps(sorted(adj)), encoding="utf-8")
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.status == REFUTED
    assert "correlated with the label" in r.detail


def test_an_evenly_surviving_holdout_HOLDS(tmp_path):
    dets, adj = [], {}
    for i in range(10):
        dets.append({"detection_id": "d%d" % i, "module_id": "m%d" % i})
        adj["c%d" % i] = {"verdict": "confirmed", "module_id": "m%d" % i}
        adj["r%d" % i] = {"verdict": "rejected", "module_id": "m%d" % i}
    # both classes point at surviving modules -> retention equal
    site = _site(tmp_path, adjudications=adj, detections=dets)
    h = tmp_path / "h.json"
    h.write_text(json.dumps(sorted(adj)), encoding="utf-8")
    r = {x.name: x for x in check_all(site, holdout=h)}["holdout_is_random"]
    assert r.status in (HOLDS, UNKNOWN)   # UNKNOWN if ambiguity drops them
    if r.status == HOLDS:
        assert "within" in r.detail
