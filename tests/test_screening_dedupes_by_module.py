"""The screening list is a set of MODULES a crew will visit, not observations.

The dedupe added in #811 keyed on `detection_id` — one **observation**. But
`module_id` is `sha256(frame bytes)[:12] + ":r{row}m{index}"`, so the same
physical module carries a different one in every frame that sees it, and a
module observed in four frames produced four entries that no observation-level
check could see.

⭐ MEASURED ON THE BUNDLE DELIVERED TO PERMIAN ON 2026-09-07, against
`analysis/frame_tracks.json`:

| quantity | value |
|---|---|
| entries in the document | 150 |
| **distinct physical modules** | **~102** |
| modules listed more than once | 33, covering 81 of the 150 entries |
| modules listed FOUR times | 4 |

e.g. ``trk:6c607c7f2398:r2m4`` at ranks 22, 37, 55 and 87 — frames …0691,
…0693, …0694, …0695, all `multi_cell_hotspot`, centroids within 0.43 m. One
module, four consecutive frames, four entries. A crew works that list.

⭐⭐ THE DOCUMENT DOES NOT SHRINK. Because the dedupe runs BEFORE the `top_n`
slice, freed slots refill from the eligible pool: 308 distinct confirmed tracks
exist and only 102 were shown, so the duplicates were **consuming slots real
findings would otherwise have taken**. After: 150 entries, 150 distinct
modules.

⚠️ AND THE CONTESTED CHECK NOW WORKS AT MODULE LEVEL. It caught 1 module
before; it catches 10 — cases where a human confirmed `bypass_diode` on one
observation and `multi_cell_hotspot` on another of the same module. Those were
previously shipped under whichever sorted first.
"""

import json
import logging
import pathlib

import pytest

from tnv.screening import (
    ScreeningClaimError,
    _dedupe_key,
    backfill_track_ids,
    rank_confirmed,
)

_MV = "hotspot_unet-0.4.0-candidate"
_SITE = pathlib.Path("sites/permian-block087-2026-08-11")
_needs_087 = pytest.mark.skipif(
    not (_SITE / "analysis" / "frame_tracks.json").is_file(),
    reason="block 087 not present in this checkout")


# --------------------------------------------------------------------------
# The key
# --------------------------------------------------------------------------

def test_the_track_is_the_key_when_present():
    assert _dedupe_key({"track_id": "trk:a:r0m0", "detection_id": "d1"}) \
        == "trk:a:r0m0"


def test_it_falls_back_to_the_observation():
    """⛔ A detection written before tracks were stamped must degrade to the
    OLD behaviour, not vanish."""
    assert _dedupe_key({"detection_id": "d1"}) == "d1"


def test_an_unidentifiable_detection_keys_on_nothing():
    """`rank_confirmed` fails OPEN on a falsy key: with nothing to prove two
    entries are the same, printing a duplicate beats dropping a real finding."""
    assert _dedupe_key({}) is None


# --------------------------------------------------------------------------
# One module, one entry
# --------------------------------------------------------------------------

def _world(n_obs_of_one_module: int, n_other_modules: int = 0):
    """One module seen in `n` frames, plus `m` distinct modules."""
    adj, dets = {}, {}
    for i in range(n_obs_of_one_module):
        did = "obs%d" % i
        adj[did] = {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"}
        dets[did] = {"detection_id": did, "track_id": "trk:SAME:r0m0",
                     "module_id": "frame%d:r0m0" % i,
                     "artifact_score": 0.001 * (i + 1), "model_version": _MV}
    for j in range(n_other_modules):
        did = "other%d" % j
        adj[did] = {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"}
        dets[did] = {"detection_id": did, "track_id": "trk:OTHER%d:r0m0" % j,
                     "module_id": "f%d:r1m0" % j,
                     "artifact_score": 0.5 + 0.01 * j, "model_version": _MV}
    return adj, dets


def test_one_module_seen_in_four_frames_is_one_entry():
    """🔴 THE DEFECT. Four observations, four `module_id`s, one module."""
    adj, dets = _world(4)
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert len(out) == 1


def test_the_highest_ranked_observation_is_the_one_kept():
    adj, dets = _world(4)
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert out[0].detection_id == "obs0"        # lowest artifact score


def test_distinct_modules_are_never_collapsed():
    """⛔ THE CONTROL, AND THE DANGEROUS DIRECTION. Over-merging DROPS real
    findings, which is worse than the duplication being fixed."""
    adj, dets = _world(1, n_other_modules=5)
    out = rank_confirmed(adj, dets, {}, top_n=10)
    assert len(out) == 6


def test_the_freed_slots_refill_rather_than_shortening_the_document():
    """⭐⭐ THE PROPERTY THAT MAKES THIS SAFE TO SHIP. The dedupe runs BEFORE
    the `top_n` slice, so duplicates were consuming slots real findings would
    have taken — removing them lengthens the content, not shortens it."""
    adj, dets = _world(4, n_other_modules=6)
    out = rank_confirmed(adj, dets, {}, top_n=3)
    assert len(out) == 3, "the document lost length"
    assert len({e.detection_id for e in out}) == 3
    # ...and none of them is a second observation of the repeated module.
    assert sum(1 for e in out if e.detection_id.startswith("obs")) == 1


def test_a_module_with_conflicting_human_classes_is_withheld(caplog):
    """A module confirmed as two different classes across its observations is
    not settled. Withheld and named — the same rule as a stale-grid join."""
    adj, dets = _world(2, n_other_modules=1)
    adj["obs1"]["verdict_class"] = "bypass_diode"
    with caplog.at_level(logging.WARNING, logger="tnv.screening"):
        out = rank_confirmed(adj, dets, {}, top_n=10)
    assert [e.detection_id for e in out] == ["other0"]
    assert "CONFLICTING" in caplog.text


def test_it_still_dedupes_when_no_track_is_stamped():
    """Two verdicts on one OBSERVATION — #811's original case — must still
    collapse when the record predates tracks."""
    adj = {"a": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"},
           "b": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"}}
    det = {"detection_id": "same", "module_id": "f0:r0m0",
           "artifact_score": 0.1, "model_version": _MV}
    dets = {"a": det, "b": det}
    assert len(rank_confirmed(adj, dets, {}, top_n=10)) == 1


# --------------------------------------------------------------------------
# The backfill, for every file written before the field existed
# --------------------------------------------------------------------------

@_needs_087
def test_the_backfill_fills_from_the_same_artefact_detect_wrote():
    """⭐ It recomputes nothing — `frame_tracks.json` IS what detect stamps
    from — so a backfilled record and a freshly stamped one are identical."""
    dets = {d["detection_id"]: dict(d) for d in json.loads(
        (_SITE / "analysis" / "solar_detections.json").read_text(
            encoding="utf-8"))}
    assert not any(d.get("track_id") for d in dets.values()), (
        "this corpus already carries track ids; the backfill is untested here")
    n = backfill_track_ids(dets, _SITE)
    assert n == len(dets)
    assert all(str(d["track_id"]).startswith("trk:") for d in dets.values())


def test_the_backfill_never_raises(tmp_path):
    """⛔ It runs on the read path of a delivery command. A missing tracks file
    leaves the observation-level fallback in place, which is where it was."""
    assert backfill_track_ids({"a": {}}, tmp_path) == 0


def test_the_backfill_does_not_overwrite(tmp_path):
    (tmp_path / "analysis").mkdir()
    (tmp_path / "analysis" / "frame_tracks.json").write_text(
        json.dumps({"tracks": [{"track_id": "trk:NEW",
                                "detection_ids": ["a"]}]}), encoding="utf-8")
    dets = {"a": {"track_id": "trk:ORIGINAL"}}
    assert backfill_track_ids(dets, tmp_path) == 0
    assert dets["a"]["track_id"] == "trk:ORIGINAL"


def test_the_cli_backfills_before_ranking():
    """Without this the correction degrades silently to observation level on
    exactly the sites that need it — the ones already delivered."""
    import inspect

    from tnv import screening

    src = inspect.getsource(screening.cli)
    assert "backfill_track_ids(detections, site_dir)" in src


# --------------------------------------------------------------------------
# It refuses rather than rendering a short document
# --------------------------------------------------------------------------

def test_a_wholesale_join_failure_refuses():
    """🔴 THE RE-FLIGHT CASE. `module_id` is derived from the frame's sha256,
    so a second flight of the same block joins 0% — and `crop_grid_version` is
    unchanged, so no stale-grid guard fires either. Without this the platform
    renders a near-empty report for a fully adjudicated site."""
    adj = {"gone%d" % i: {"verdict": "confirmed", "module_id": "old%d:r0m0" % i}
           for i in range(5)}
    with pytest.raises(ScreeningClaimError, match="could not be attached"):
        rank_confirmed(adj, {}, {}, top_n=10)


def test_the_refusal_names_the_cause():
    """An operator hits this after a re-flight. The message has to say why."""
    adj = {"gone": {"verdict": "confirmed", "module_id": "old:r0m0"}}
    with pytest.raises(ScreeningClaimError, match="RE-FLIGHT"):
        rank_confirmed(adj, {}, {}, top_n=10)


def test_partial_loss_still_ships():
    """⛔ THE OVER-CORRECTION GUARD. Block 087 loses 64 of 516 confirmed
    findings to this path and the export is still the right thing to build —
    the loss is WARNED about. Refusing there would delete a working product."""
    adj, dets = _world(0, n_other_modules=10)
    adj["gone"] = {"verdict": "confirmed", "module_id": "old:r0m0"}
    out = rank_confirmed(adj, dets, {}, top_n=20)
    assert len(out) == 10


def test_correct_withholding_is_not_a_join_failure():
    """⛔⛔ THE ONE A FIRST VERSION GOT WRONG. Comparing `confirmed` against
    `eligible` fired on four existing tests where a single verdict was
    CORRECTLY withheld — by the stage gate, by the reject-class gate. Those
    gates working is not a failure, and a rule that cannot tell the two apart
    is one somebody silences the first time it bites on a real site."""
    adj = {"x": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"}}
    dets = {"x": {"detection_id": "x", "module_id": "f:r0m0",
                  "artifact_score": 0.1,
                  "model_version": "hotspot_unet-0.4.0-scaffold"}}
    assert rank_confirmed(adj, dets, {}, top_n=10) == []


# --------------------------------------------------------------------------
# The real corpus
# --------------------------------------------------------------------------

@_needs_087
def test_the_delivered_bundle_regenerates_with_no_repeated_module():
    """⭐ THE MEASUREMENT, KEPT. 150 entries, 150 distinct modules — where the
    document as sent held ~102."""
    adj = json.loads((_SITE / "review_queue" / "adjudications.json")
                     .read_text(encoding="utf-8"))["adjudications"]
    dets = {d["detection_id"]: dict(d) for d in json.loads(
        (_SITE / "analysis" / "solar_detections.json").read_text(
            encoding="utf-8"))}
    anoms = {a["id"]: a for a in json.loads(
        (_SITE / "analysis" / "anomalies.json").read_text(encoding="utf-8"))}
    backfill_track_ids(dets, _SITE)

    by_module = {}
    for r in dets.values():
        m = r.get("module_id")
        if m:
            by_module[m] = None if m in by_module else r

    out = rank_confirmed(adj, dets, anoms, top_n=150)
    assert len(out) == 150, "the document lost length"
    tracks = [(by_module.get(e.module_id) or {}).get("track_id") for e in out]
    assert all(tracks), "an entry did not resolve to a track"
    assert len(set(tracks)) == 150, (
        "%d of 150 entries are repeat observations of a module already listed"
        % (150 - len(set(tracks))))
