"""`module_id` is frame-local, so it is not a module identity at all.

``module_id`` is ``sha256(frame bytes)[:12] + ":r{row}m{index}"``. That has two
consequences, and the second is larger than the first:

1. **Across flights** — different frame bytes ⇒ different hash ⇒ **0%** of
   module_ids can match, and no guard fires because ``crop_grid_version`` is
   unchanged so ``grid_join_decision`` never returns STALE.
2. **Within one flight** — the same physical module carries a **different**
   ``module_id`` in every frame that sees it.

⭐ MEASURED ON BLOCK 087 (2026-09-09), against `analysis/frame_tracks.json`:

| quantity | value |
|---|---|
| confirmed verdicts that join | 452 |
| **distinct tracks they resolve to** | **308** |
| findings delivered to Permian | 150 |
| **distinct physical modules those are** | **~102** |
| tracks appearing more than once in the delivered 150 | 33, covering 81 entries |

Four modules were listed **four times**, at scattered ranks, from four
consecutive frames — e.g. ``trk:6c607c7f2398:r2m4`` at ranks 22, 37, 55 and 87,
same class, centroids within 0.43 m. A screening list is a set of modules a
crew will visit; listing one four times sends them there four times.

⛔ THE PLATFORM ALREADY COMPUTED THE RIGHT GROUPING AND THREW IT AWAY.
``frame_match`` runs on every detect and writes 6,732 tracks to
``frame_tracks.json``; nothing was stamped onto the records, so every consumer
downstream had only the frame-local key.

⚠️ WHAT THIS DOES **NOT** DO — and the measurement that says so. A positional
join across flights is REFUTED: track-to-track nearest-neighbour separation is
p50 **0.88 m** (about one module width) with **76%** of tracks having a
neighbour within 1 m, against metre-grade non-RTK positioning. No radius
absorbs the error without being ambiguous almost everywhere. That needs RTK or
an as-built module map, not code.

🔑 ``stamp_track_ids`` — which OVERWRITES ``module_id`` — stays uncalled. The
2026-07-29 owner decision (matching REPORTED not APPLIED) forbids it because it
changes customer-facing census numbers for a 1.26x collapse whose dominant term
is detector false positives. ``track_id`` is a SEPARATE field, so the census
keeps counting observations and consumers whose unit is a module can say so.
"""

import json
import math
import pathlib

import pytest

from tnv.review_queue import (
    LOCATOR_FIELDS,
    finding_locators_by_detection,
    stamp_finding_locator,
)

_SITE = pathlib.Path("sites/permian-block087-2026-08-11")
_needs_087 = pytest.mark.skipif(
    not (_SITE / "analysis" / "frame_tracks.json").is_file(),
    reason="block 087 not present in this checkout")


# --------------------------------------------------------------------------
# The record carries the track
# --------------------------------------------------------------------------

def test_the_detection_record_has_a_track_id():
    import dataclasses

    from ml.inference.solar.thermal.record import SolarDetection

    names = {f.name for f in dataclasses.fields(SolarDetection)}
    assert "track_id" in names
    assert "module_id" in names, "module_id must remain — the census reads it"


def test_the_track_id_actually_serialises():
    """⛔ `to_dict` is an EXPLICIT field list, not `asdict`. A field added to
    the dataclass and not added there exists in memory and never reaches
    `solar_detections.json` — present, plausible, and invisible."""
    import inspect

    from ml.inference.solar.thermal import record

    src = inspect.getsource(record.SolarDetection.to_dict)
    assert '"track_id": self.track_id,' in src


def test_detect_stamps_the_track_onto_the_records():
    import inspect

    from tnv import detect

    src = inspect.getsource(detect)
    assert "_d.track_id = _t.track_id" in src, (
        "the tracks are computed, written to frame_tracks.json and discarded "
        "again")


def test_module_id_is_still_not_overwritten():
    """🔴 THE OWNER DECISION THIS CHANGE MUST NOT BREAK (2026-07-29): matching
    is REPORTED, not APPLIED. `stamp_track_ids` rewrites `module_id` and
    changes every census number; it must stay uncalled."""
    import inspect

    from tnv import detect

    src = inspect.getsource(detect)
    assert "stamp_track_ids(" not in src, (
        "detect is rewriting module_id, which changes customer-facing census "
        "counts — see docs/scoping/frame-to-frame-matching-arc-2026-07-29.md")


# --------------------------------------------------------------------------
# The verdict carries where it was
# --------------------------------------------------------------------------

def test_the_locator_fields_are_named():
    assert set(LOCATOR_FIELDS) == {"track_id", "lat", "lon", "asset_address"}


def test_a_locator_is_stamped_onto_a_verdict():
    adj = {"d1": {"verdict": "confirmed", "verdict_class": "bypass_diode"}}
    out = stamp_finding_locator(adj, {"d1": {"track_id": "trk:abc:r0m0",
                                             "lat": 32.1, "lon": -102.5}})
    assert out["d1"]["track_id"] == "trk:abc:r0m0"
    assert out["d1"]["lat"] == 32.1


def test_it_never_overwrites_what_the_operator_saw():
    """⚠️ Same rule `stamp_module_ids` follows. The stamp records where the
    operator was LOOKING; a later run that re-tracks must not rewrite that."""
    adj = {"d1": {"verdict": "confirmed", "track_id": "trk:ORIGINAL:r0m0",
                  "lat": 1.0}}
    out = stamp_finding_locator(adj, {"d1": {"track_id": "trk:NEW:r9m9",
                                             "lat": 99.0, "lon": -102.5}})
    assert out["d1"]["track_id"] == "trk:ORIGINAL:r0m0"
    assert out["d1"]["lat"] == 1.0
    # ...but a field that was genuinely absent is still filled.
    assert out["d1"]["lon"] == -102.5


def test_an_unknown_detection_is_left_alone():
    adj = {"d1": {"verdict": "confirmed"}}
    out = stamp_finding_locator(adj, {})
    assert out["d1"] == {"verdict": "confirmed"}


def test_the_verdict_itself_is_never_touched():
    """⛔ THE CONTROL. This function exists beside irreplaceable human
    judgement; a bug here that rewrote a verdict would be unrecoverable."""
    adj = {"d1": {"verdict": "rejected", "verdict_class": None,
                  "rejection_reason": "ground"}}
    out = stamp_finding_locator(adj, {"d1": {"track_id": "t", "lat": 1.0}})
    for k, v in adj["d1"].items():
        assert out["d1"][k] == v


def test_absent_values_are_not_written_as_none():
    """A key present with `None` reads as "we looked and there is none", which
    is a different claim from "this run did not carry that field"."""
    adj = {"d1": {"verdict": "confirmed"}}
    out = stamp_finding_locator(adj, {"d1": {"track_id": "t"}})
    assert "asset_address" not in out["d1"]


def test_saving_stamps_the_locator():
    import inspect

    from tnv import review_queue

    src = inspect.getsource(review_queue.save_adjudications)
    assert "stamp_finding_locator(" in src


def test_the_stamp_cannot_cost_a_save():
    """🔴 This runs on the path that persists human judgement. A raise here
    would lose labels that cost hours to produce."""
    import inspect

    from tnv import review_queue

    src = inspect.getsource(review_queue.save_adjudications)
    i = src.index("stamp_finding_locator(")
    assert "except Exception" in src[i:i + 700]


# --------------------------------------------------------------------------
# The real corpus — the measurements, kept
# --------------------------------------------------------------------------

def _load_087():
    tracks = json.loads((_SITE / "analysis" / "frame_tracks.json")
                        .read_text(encoding="utf-8"))
    dets = json.loads((_SITE / "analysis" / "solar_detections.json")
                      .read_text(encoding="utf-8"))
    return tracks, dets


@_needs_087
def test_module_id_is_not_a_module_identity():
    """🔴 THE DEFECT, in the data. If `module_id` identified a module, every
    track would hold exactly one distinct value."""
    tracks, dets = _load_087()
    by_id = {d["detection_id"]: d for d in dets}
    multi = 0
    for t in tracks["tracks"]:
        mids = {by_id[d]["module_id"] for d in t["detection_ids"]
                if d in by_id}
        if len(mids) > 1:
            multi += 1
    assert multi > 500, (
        "only %d tracks span more than one module_id — the premise of this "
        "change is that most multi-frame tracks do" % multi)


@_needs_087
def test_the_track_grouping_does_not_over_merge():
    """⛔ THE RISK IN THE OTHER DIRECTION, measured. If tracks were wider than
    a module they would merge NEIGHBOURING modules and silently drop real
    findings — worse than the duplication being fixed.

    Modules are 1.002 m wide (from `crop_grid_version`). The tracker associates
    within 0.5 m AND 2.0 s, and the time bound is what stops it chaining along
    a row.
    """
    tracks, _ = _load_087()
    ts = tracks["tracks"]
    wide = [t for t in ts if t["diameter_m"] > 1.002]
    assert len(wide) / len(ts) < 0.02, (
        "%d of %d tracks are wider than one module (%.2f%%)"
        % (len(wide), len(ts), 100 * len(wide) / len(ts)))
    mf = sorted(t["diameter_m"] for t in ts if t.get("n_frames", 1) > 1)
    p95 = mf[int(0.95 * (len(mf) - 1))]
    assert p95 < 1.002, "p95 multi-frame track diameter is %.2f m" % p95


@_needs_087
def test_a_positional_cross_flight_join_stays_refuted():
    """⚠️ NOT A WISH — A RECORD, so nobody re-scopes it. Tracks sit about one
    module apart, and non-RTK positioning is metre-grade, so any radius wide
    enough to absorb cross-flight error is ambiguous nearly everywhere.

    If this ever fails, the site has been re-flown with better positioning and
    the conclusion needs revisiting.
    """
    tracks, _ = _load_087()
    ts = tracks["tracks"]
    lat0 = sum(t["centroid_lat"] for t in ts) / len(ts)
    ml, mo = 111320.0, 111320.0 * math.cos(math.radians(lat0))
    pts = [(t["centroid_lon"] * mo, t["centroid_lat"] * ml) for t in ts]

    cell, buckets = 5.0, {}
    for i, (x, y) in enumerate(pts):
        buckets.setdefault((int(x // cell), int(y // cell)), []).append(i)
    within_1m = 0
    for i, (x, y) in enumerate(pts):
        cx, cy = int(x // cell), int(y // cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if any(j != i and math.hypot(x - pts[j][0], y - pts[j][1]) < 1.0
                       for j in buckets.get((cx + dx, cy + dy), ())):
                    within_1m += 1
                    break
            else:
                continue
            break
    frac = within_1m / len(pts)
    assert frac > 0.5, (
        "only %.0f%% of tracks have a neighbour within 1 m — a positional "
        "cross-flight join may now be viable and should be re-measured"
        % (100 * frac))
