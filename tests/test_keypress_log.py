"""`review_queue/keypresses.jsonl`: every verdict keypress, appended as it
happens, read back tolerantly, never rewritten in place.

The record file keeps ONE keypress per detection; this log is where a
re-key's first pass, the C before its digit and a cleared verdict survive.
Anchored to facts the bugs cannot move: a line is appended, never
overwritten; a line without an instant or an id is refused rather than
written as a 0 s keypress; a torn or foreign line is counted and skipped,
never a traceback and never a verdict.
"""
from __future__ import annotations

import json

import pytest

from tnv.keypress_log import (
    KEYPRESS_LOG_FILENAME,
    append_keypress,
    keypress_kind,
    keypress_log_path,
    prior_of,
    read_keypress_log,
)


def _entry(**kw) -> dict:
    base = {"keyed_at_utc": "2026-10-20T15:00:06+00:00", "detection_id": "d0",
            "verdict": "confirmed", "verdict_class": None, "prior": None,
            "actor": "operator:a", "site_short_id": "s1"}
    base.update(kw)
    return base


def test_append_writes_one_newline_terminated_line_and_never_truncates(tmp_path):
    p = append_keypress(tmp_path, _entry())
    assert p == tmp_path / "review_queue" / KEYPRESS_LOG_FILENAME
    append_keypress(tmp_path, _entry(detection_id="d1"))
    raw = p.read_bytes()
    assert raw.endswith(b"\n") and raw.count(b"\n") == 2
    lines = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
    assert [line["detection_id"] for line in lines] == ["d0", "d1"]
    assert all(line["schema_version"] == 1 for line in lines)
    assert list(lines[0])[0] == "schema_version"


def test_append_refuses_a_line_without_an_instant_or_an_id(tmp_path):
    """A keypress with no instant would be a 0 s verdict in every report
    that reads it; one with no id belongs to nothing. Refused, not written."""
    with pytest.raises(ValueError):
        append_keypress(tmp_path, _entry(keyed_at_utc=""))
    with pytest.raises(ValueError):
        append_keypress(tmp_path, _entry(keyed_at_utc=None))
    with pytest.raises(ValueError):
        append_keypress(tmp_path, _entry(detection_id=None))
    assert not keypress_log_path(tmp_path).exists()


def test_append_raises_when_it_cannot_write(tmp_path):
    """The panel decides what a failed append means (count it, say so); the
    helper must not swallow it into a line that was never written."""
    (tmp_path / "review_queue").write_text("a file where the directory goes", encoding="utf-8")
    with pytest.raises(OSError):
        append_keypress(tmp_path, _entry())


def test_read_round_trips_what_append_wrote(tmp_path):
    e = _entry(shown_at_utc="2026-10-20T15:00:00+00:00", on_screen_s=6.0,
               prior={"verdict": "rejected", "verdict_class": None, "rejection_reason": "ground"})
    append_keypress(tmp_path, e)
    r = read_keypress_log(tmp_path)
    assert r["present"] and r["malformed"] == 0
    assert r["entries"] == [{"schema_version": 1, **e}]


def test_read_of_a_missing_file_is_no_keypresses_not_an_error(tmp_path):
    assert read_keypress_log(tmp_path) == {"entries": [], "malformed": 0, "present": False,
                                           "read_error": None}


def test_a_line_that_is_not_utf8_costs_one_line_not_the_file(tmp_path):
    """`append_keypress` writes `ensure_ascii=False`; a torn multibyte
    character after a power loss must not make every other keypress
    vanish (silent-failure review 2026-10-20: the whole log read as
    "never written")."""
    p = keypress_log_path(tmp_path)
    p.parent.mkdir()
    good = json.dumps(_entry(), ensure_ascii=False).encode("utf-8")
    p.write_bytes(good + b"\n" + b'{"keyed_at_utc": "t", "detection_id": "x", "actor": "\xff\xfe"}\n' + good + b"\n")
    r = read_keypress_log(tmp_path)
    assert r["present"] and r["read_error"] is None
    assert r["malformed"] == 1 and len(r["entries"]) == 2


def test_a_log_that_exists_but_cannot_be_read_says_so_instead_of_reading_as_never_written(tmp_path):
    keypress_log_path(tmp_path).mkdir(parents=True)          # a directory where the file goes
    r = read_keypress_log(tmp_path)
    assert r["present"] is True and r["entries"] == [] and r["malformed"] == 0
    assert r["read_error"] and "Error" in r["read_error"]


def test_read_skips_and_counts_malformed_lines_including_a_torn_last_line(tmp_path):
    """A crash mid-write leaves a torn last line; a hand edit leaves worse.
    Each is one malformed line, the good ones still read, nothing raises."""
    p = keypress_log_path(tmp_path)
    p.parent.mkdir()
    good = json.dumps(_entry())
    p.write_text(
        good + "\n"
        + "not json\n"
        + json.dumps(42) + "\n"
        + json.dumps({"detection_id": "x"}) + "\n"              # no instant
        + json.dumps({"keyed_at_utc": "t", "detection_id": ""}) + "\n"   # empty id
        + "\n"                                                   # blank: not a line
        + good[:20],                                             # torn
        encoding="utf-8",
    )
    r = read_keypress_log(tmp_path)
    assert r["present"] and r["malformed"] == 5
    assert [e["detection_id"] for e in r["entries"]] == ["d0"]


def test_read_keeps_file_order(tmp_path):
    for i in (3, 1, 2):
        append_keypress(tmp_path, _entry(detection_id=f"d{i}", keyed_at_utc=f"2026-10-20T15:00:0{i}+00:00"))
    assert [e["detection_id"] for e in read_keypress_log(tmp_path)["entries"]] == ["d3", "d1", "d2"]


def test_keypress_kind_names_what_the_key_did():
    assert keypress_kind(_entry(verdict=None)) == "cleared"
    assert keypress_kind(_entry(prior=None)) == "first"
    assert keypress_kind(_entry(prior={"verdict": None})) == "first"
    assert keypress_kind(_entry(prior="garbage")) == "first"
    assert keypress_kind(_entry(verdict="rejected",
                                prior={"verdict": "confirmed", "verdict_class": None})) == "changed"
    assert keypress_kind(_entry(verdict_class="hotspot",
                                prior={"verdict": "confirmed", "verdict_class": None})) == "refined"
    assert keypress_kind(_entry(verdict="rejected", rejection_reason="ground",
                                prior={"verdict": "rejected", "verdict_class": None})) == "refined"
    assert keypress_kind(_entry(prior={"verdict": "confirmed", "verdict_class": None})) == "repeat"


def test_prior_of_is_the_decision_fields_or_none():
    assert prior_of(None) is None
    assert prior_of({}) is None
    assert prior_of({"verdict": None}) is None
    assert prior_of({"verdict": "rejected", "verdict_class": None, "rejection_reason": "ground",
                     "keyed_at_utc": "2026-10-20T15:00:06+00:00", "actor": "operator:a"}) == {
        "verdict": "rejected", "verdict_class": None, "rejection_reason": "ground"}
    assert prior_of({"verdict": "confirmed", "verdict_class": None}) == {
        "verdict": "confirmed", "verdict_class": None}
