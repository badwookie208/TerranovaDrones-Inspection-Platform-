"""Tests for scripts/quarantine_evaluation_labels.py.

An evaluation-sample label answers "is this crop ground?" -- a question about a
GATE. An inspector verdict answers "is this detection a real defect?" -- a
question about the ARRAY. Both were living in adjudications.json, and 17 of the
former collided with real detections by module_id.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import quarantine_evaluation_labels as Q  # noqa: E402

SYNTH = "detection_id -> crop identity for the X sample; these ids are uuid5, not real records"


def _site(tmp_path, adjs, dets, maps):
    (tmp_path / "analysis").mkdir(parents=True, exist_ok=True)
    rq = tmp_path / "review_queue"
    rq.mkdir(parents=True, exist_ok=True)
    (tmp_path / "analysis" / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    (rq / "adjudications.json").write_text(
        json.dumps({"schema_version": 1, "site_short_id": "s",
                    "adjudications": adjs}), encoding="utf-8")
    for name, doc in maps.items():
        (rq / name).write_text(json.dumps(doc), encoding="utf-8")
    return tmp_path


def _read(site, name="adjudications.json"):
    return json.loads(
        (site / "review_queue" / name).read_text("utf-8"))["adjudications"]


# --------------------------------------------------------------------------- #
# evaluation_sample_ids
# --------------------------------------------------------------------------- #

def test_a_map_that_declares_its_ids_synthetic_is_picked_up(tmp_path):
    site = _site(tmp_path, {}, [], {"queue.g.map.json":
                                    {"purpose": SYNTH, "map": {"a": 1, "b": 2}}})
    ids, sources = Q.evaluation_sample_ids(site)
    assert ids == {"a", "b"}
    assert sources == [("queue.g.map.json", 2)]


def test_a_map_that_does_NOT_declare_them_synthetic_is_IGNORED(tmp_path):
    """Matching on a filename would have swept up real queues. The file has to
    say so itself."""
    site = _site(tmp_path, {}, [], {"queue.g.map.json":
                                    {"purpose": "the ranked review queue",
                                     "map": {"a": 1}}})
    assert Q.evaluation_sample_ids(site)[0] == set()


def test_no_map_at_all_yields_an_empty_set(tmp_path):
    """Empty means 'no map said so'. The CALLER must not read it as 'this
    corpus is clean' -- see the stderr line in main()."""
    assert Q.evaluation_sample_ids(_site(tmp_path, {}, [], {}))[0] == set()


def test_a_malformed_map_does_not_take_the_run_down(tmp_path):
    site = _site(tmp_path, {}, [], {"queue.g.map.json":
                                    {"purpose": SYNTH, "map": {"a": 1}}})
    (site / "review_queue" / "queue.bad.map.json").write_text("{ not json",
                                                              encoding="utf-8")
    assert Q.evaluation_sample_ids(site)[0] == {"a"}


# --------------------------------------------------------------------------- #
# main()
# --------------------------------------------------------------------------- #

_MAPS = {"queue.g.map.json": {"purpose": SYNTH, "map": {"synthetic-1": 1,
                                                        "synthetic-2": 2}}}


def _corpus():
    return {"real-1": {"verdict": "confirmed", "verdict_class": "hotspot"},
            "synthetic-1": {"verdict": "rejected", "rejection_reason": "ground"},
            "synthetic-2": {"verdict": "confirmed"}}


def test_the_synthetic_records_are_moved_out_and_preserved_intact(tmp_path):
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], _MAPS)
    assert Q.main([str(site), "--apply"]) == 0
    kept = _read(site)
    moved = _read(site, Q.QUARANTINE_FILENAME)
    assert set(kept) == {"real-1"}
    assert set(moved) == {"synthetic-1", "synthetic-2"}
    assert moved["synthetic-1"]["rejection_reason"] == "ground"   # intact


def test_a_synthetic_id_that_IS_a_real_detection_refuses_the_whole_run(tmp_path):
    """If a supposedly-synthetic id resolves to a real detection, the map file's
    claim is wrong and moving it would delete a genuine verdict."""
    site = _site(tmp_path, _corpus(),
                 [{"detection_id": "real-1"}, {"detection_id": "synthetic-1"}],
                 _MAPS)
    assert Q.main([str(site), "--apply"]) == 2
    assert set(_read(site)) == set(_corpus())            # nothing moved
    assert not (site / "review_queue" / Q.QUARANTINE_FILENAME).exists()


def test_no_map_declaring_synthetic_ids_is_refused_not_treated_as_clean(tmp_path):
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], {})
    assert Q.main([str(site), "--apply"]) == 1
    assert set(_read(site)) == set(_corpus())


def test_a_dry_run_writes_nothing(tmp_path):
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], _MAPS)
    assert Q.main([str(site)]) == 0
    assert set(_read(site)) == set(_corpus())
    assert not (site / "review_queue" / Q.QUARANTINE_FILENAME).exists()


def test_it_is_idempotent(tmp_path):
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], _MAPS)
    Q.main([str(site), "--apply"])
    first = _read(site)
    assert Q.main([str(site), "--apply"]) == 0
    assert _read(site) == first


@pytest.mark.parametrize("field,value", [
    ("verdict", "rejected"), ("verdict_class", "bypass_diode"),
    ("rejection_reason", "reflection"), ("module_id", "F1:r1m3"),
])
def test_no_verdict_field_on_a_SURVIVING_record_is_altered(tmp_path, field, value):
    adjs = _corpus()
    adjs["real-1"][field] = value
    site = _site(tmp_path, adjs, [{"detection_id": "real-1"}], _MAPS)
    Q.main([str(site), "--apply"])
    assert _read(site)["real-1"][field] == value


# Three post-write nets check three DIFFERENT properties: the surviving key set,
# the fields on surviving records, and the moved records. Tampering everything at
# once lets each net mask the next, so each test below trips exactly ONE.

def _tamper(monkeypatch, fn):
    monkeypatch.setattr(Q.copy, "deepcopy", lambda d: fn({k: dict(v) for k, v in d.items()}))


def test_a_lost_or_extra_SURVIVING_record_aborts(tmp_path, monkeypatch):
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], _MAPS)
    _tamper(monkeypatch, lambda d: {**d, "ghost": {"verdict": "confirmed"}})
    assert Q.main([str(site), "--apply"]) == 3


def test_an_altered_field_on_a_SURVIVING_record_aborts(tmp_path, monkeypatch):
    """Trips only the field loop: same key set, and the moved records are clean."""
    def only_survivor(d):
        d["real-1"]["verdict"] = "TAMPERED"
        return d
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], _MAPS)
    _tamper(monkeypatch, only_survivor)
    assert Q.main([str(site), "--apply"]) == 3


def test_a_MOVED_record_that_was_not_preserved_aborts(tmp_path, monkeypatch):
    """Trips only the moved-record loop: the survivors are untouched."""
    def only_moved(d):
        d["synthetic-1"]["verdict"] = "TAMPERED"
        return d
    site = _site(tmp_path, _corpus(), [{"detection_id": "real-1"}], _MAPS)
    _tamper(monkeypatch, only_moved)
    assert Q.main([str(site), "--apply"]) == 3
