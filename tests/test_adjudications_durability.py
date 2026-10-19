"""Durability of `review_queue/adjudications.json` — the human verdicts.

This file exists separately from `queue.json` precisely because it holds
irreplaceable human judgement: `detection_id`s churn across pipeline re-runs,
so verdicts have to survive independently of whatever queue is loaded.

Two ways that promise was being broken, both fixed together:

1. `save_adjudications` wrote with a plain `write_text`, which truncates the
   target before writing. A failure mid-write (disk full, process killed)
   destroyed every PREVIOUSLY saved verdict, not just the new ones — the
   opposite of what a durable record is for.
2. The panel called it with no error handling, so a failed save escaped the Qt
   slot: no dialog, no status change, an hour of adjudication silently gone.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.review_queue import (
    ADJUDICATIONS_FILENAME,
    REVIEW_QUEUE_DIRNAME,
    load_adjudications,
    save_adjudications,
)

_FIRST = {"det-1": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"}}
_SECOND = {"det-2": {"verdict": "rejected", "verdict_class": ""}}


def _adjudications_path(site_dir: Path) -> Path:
    return site_dir / REVIEW_QUEUE_DIRNAME / ADJUDICATIONS_FILENAME


def _verdicts(loaded: dict) -> dict:
    """The decision content, ignoring bookkeeping the save layer adds.

    Compared field-by-field rather than by whole-dict equality: `save_adjudications`
    stamps `decided_at_utc`, and an exact-equality assertion would break on that and
    on every future additive field, while testing nothing extra. What these tests
    care about is that the HUMAN JUDGEMENT survived.
    """
    return {
        did: {k: v for k, v in entry.items() if k != "decided_at_utc"}
        for did, entry in loaded.items()
    }


def test_save_round_trips(tmp_path: Path):
    save_adjudications(tmp_path, _FIRST, site_short_id="s")

    assert _verdicts(load_adjudications(tmp_path)) == _FIRST


def test_save_is_atomic_no_temp_file_left(tmp_path: Path):
    save_adjudications(tmp_path, _FIRST, site_short_id="s")

    leftovers = list((tmp_path / REVIEW_QUEUE_DIRNAME).glob("*.tmp"))
    assert leftovers == []


def test_a_failed_save_does_not_destroy_earlier_verdicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    """THE point of this file. An hour of adjudication already on disk must
    survive a save that fails partway."""
    save_adjudications(tmp_path, _FIRST, site_short_id="s")
    assert _verdicts(load_adjudications(tmp_path)) == _FIRST

    # Fail during the write, after the temp file has been opened.
    real_dump = json.dump

    def _boom(obj, fp, **kwargs):
        real_dump(obj, fp, **kwargs)   # partially written…
        raise OSError("No space left on device")

    monkeypatch.setattr(json, "dump", _boom)

    with pytest.raises(OSError):
        save_adjudications(tmp_path, {**_FIRST, **_SECOND}, site_short_id="s")

    # The original file is untouched — not truncated, not half-written.
    assert _verdicts(load_adjudications(tmp_path)) == _FIRST
    assert json.loads(_adjudications_path(tmp_path).read_text(encoding="utf-8"))


def test_a_failed_save_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    save_adjudications(tmp_path, _FIRST, site_short_id="s")

    def _boom(obj, fp, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(json, "dump", _boom)
    with pytest.raises(OSError):
        save_adjudications(tmp_path, _SECOND, site_short_id="s")

    leftovers = list((tmp_path / REVIEW_QUEUE_DIRNAME).glob("*.tmp"))
    assert leftovers == [], "a failed save must not litter temp files"


def test_save_raises_rather_than_reporting_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
):
    """Unlike the read path (best-effort by design), the write path must raise.
    A save that did not happen must never look like one that did."""
    def _boom(obj, fp, **kwargs):
        raise OSError("nope")

    monkeypatch.setattr(json, "dump", _boom)

    with pytest.raises(OSError):
        save_adjudications(tmp_path, _FIRST, site_short_id="s")


# --------------------------------------------------------------------------- #
# Per-verdict decision times (2026-08-22)
#
# Added because "how long does adjudication take" was an ASSUMPTION in every
# unit-economics discussion: the file carried one file-level updated_at_utc and
# no per-item times, so the central cost question was unmeasurable.
# --------------------------------------------------------------------------- #

from tnv.review_queue import (  # noqa: E402
    decision_intervals_s,
    stamp_decision_times,
)


def test_a_new_verdict_is_stamped():
    out = stamp_decision_times({}, {"d1": {"verdict": "confirmed"}}, "2026-08-22T10:00:00+00:00")
    assert out["d1"]["decided_at_utc"] == "2026-08-22T10:00:00+00:00"


def test_an_unchanged_verdict_keeps_its_ORIGINAL_stamp():
    """Otherwise every timestamp collapses to the last save and the field
    measures nothing at all."""
    prior = {"d1": {"verdict": "confirmed", "decided_at_utc": "2026-08-20T09:00:00+00:00"}}
    out = stamp_decision_times(prior, {"d1": {"verdict": "confirmed"}}, "2026-08-22T10:00:00+00:00")
    assert out["d1"]["decided_at_utc"] == "2026-08-20T09:00:00+00:00"


def test_a_verdict_that_CHANGED_is_re_stamped():
    prior = {"d1": {"verdict": "confirmed", "decided_at_utc": "2026-08-20T09:00:00+00:00"}}
    out = stamp_decision_times(prior, {"d1": {"verdict": "rejected"}}, "2026-08-22T10:00:00+00:00")
    assert out["d1"]["decided_at_utc"] == "2026-08-22T10:00:00+00:00"


def test_a_class_change_counts_as_a_new_decision():
    prior = {"d1": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot",
                    "decided_at_utc": "2026-08-20T09:00:00+00:00"}}
    out = stamp_decision_times(
        prior, {"d1": {"verdict": "confirmed", "verdict_class": "bypass_diode"}},
        "2026-08-22T10:00:00+00:00",
    )
    assert out["d1"]["decided_at_utc"] == "2026-08-22T10:00:00+00:00"


def test_a_PRE_EXISTING_unstamped_verdict_is_NOT_invented_a_time():
    """🔴 The 1,275 verdicts adjudicated before this shipped were decided on days
    nobody recorded. Stamping them on the next save would put a confident wrong
    time on irreplaceable human judgement — landing in the exact field someone
    will later use to measure how long adjudication takes."""
    prior = {"d1": {"verdict": "confirmed"}}          # no decided_at_utc
    out = stamp_decision_times(prior, {"d1": {"verdict": "confirmed"}},
                               "2026-08-22T10:00:00+00:00")
    assert "decided_at_utc" not in out["d1"]


def test_a_caller_supplied_time_is_respected():
    out = stamp_decision_times(
        {}, {"d1": {"verdict": "confirmed", "decided_at_utc": "2026-01-01T00:00:00+00:00"}},
        "2026-08-22T10:00:00+00:00",
    )
    assert out["d1"]["decided_at_utc"] == "2026-01-01T00:00:00+00:00"


def test_keyed_at_is_carried_for_an_unchanged_decision_and_dropped_for_a_new_one():
    """`keyed_at_utc` is the panel's keypress instant (2026-10-19). A later save
    that decides nothing new (a reload, a flush) must keep it; a changed
    decision without a fresh keypress must not keep a stale one."""
    prior = {"d1": {"verdict": "confirmed", "keyed_at_utc": "2026-10-19T15:00:00+00:00",
                    "decided_at_utc": "2026-10-19T15:30:00+00:00"}}
    same = stamp_decision_times(prior, {"d1": {"verdict": "confirmed"}}, "2026-10-19T16:00:00+00:00")
    assert same["d1"]["keyed_at_utc"] == "2026-10-19T15:00:00+00:00"
    assert same["d1"]["decided_at_utc"] == "2026-10-19T15:30:00+00:00"
    changed = stamp_decision_times(prior, {"d1": {"verdict": "rejected"}}, "2026-10-19T16:00:00+00:00")
    assert "keyed_at_utc" not in changed["d1"]
    fresh = stamp_decision_times(
        prior, {"d1": {"verdict": "rejected", "keyed_at_utc": "2026-10-19T15:59:50+00:00"}},
        "2026-10-19T16:00:00+00:00")
    assert fresh["d1"]["keyed_at_utc"] == "2026-10-19T15:59:50+00:00"


def test_a_stamp_passed_back_unchanged_on_a_changed_decision_is_not_a_keypress():
    """Code review: `resolve_contested_module` edits full disk records in place
    and re-saves them, so the OLD `keyed_at_utc` comes back with a CHANGED
    class. That instant timed a different verdict; it must not survive."""
    prior = {"d1": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot",
                    "keyed_at_utc": "2026-10-19T15:00:00+00:00"}}
    out = stamp_decision_times(
        prior, {"d1": {"verdict": "confirmed", "verdict_class": "bypass_diode",
                       "keyed_at_utc": "2026-10-19T15:00:00+00:00"}},
        "2026-10-19T16:00:00+00:00")
    assert "keyed_at_utc" not in out["d1"]


def test_a_re_keyed_verdict_does_not_inherit_the_old_records_keypress(tmp_path):
    """Test review: `_merge_onto_existing_module_records` overlays the new
    record onto the module's existing one AFTER stamping, so a changed verdict
    under a NEW detection_id used to pick up the old keypress instant."""
    from tnv.review_queue import load_adjudications, save_adjudications

    site = tmp_path / "s"
    save_adjudications(site, {"old": {"verdict": "confirmed", "module_id": "M",
                                      "keyed_at_utc": "2026-10-19T15:00:00+00:00"}})
    save_adjudications(site, {"new": {"verdict": "rejected", "module_id": "M"}})
    saved = load_adjudications(site)
    assert list(saved) == ["old"]                 # merged onto the existing key
    assert saved["old"]["verdict"] == "rejected"
    assert "keyed_at_utc" not in saved["old"]
    # ...while an UNCHANGED re-key keeps it.
    save_adjudications(site, {"old": {"verdict": "rejected", "module_id": "M",
                                      "keyed_at_utc": "2026-10-19T15:10:00+00:00"}})
    save_adjudications(site, {"newer": {"verdict": "rejected", "module_id": "M"}})
    assert load_adjudications(site)["old"]["keyed_at_utc"] == "2026-10-19T15:10:00+00:00"


def test_keyed_at_is_never_invented():
    out = stamp_decision_times({}, {"d1": {"verdict": "confirmed"}}, "2026-10-19T16:00:00+00:00")
    assert "keyed_at_utc" not in out["d1"]


def test_intervals_are_gaps_between_consecutive_decisions():
    adj = {
        "a": {"decided_at_utc": "2026-08-22T10:00:00+00:00"},
        "b": {"decided_at_utc": "2026-08-22T10:00:30+00:00"},
        "c": {"decided_at_utc": "2026-08-22T10:01:10+00:00"},
    }
    assert decision_intervals_s(adj) == [30.0, 40.0]


def test_untimestamped_verdicts_are_EXCLUDED_not_treated_as_zero():
    """A run predating stamping must yield an empty list, not a 0 s median that
    would read as instantaneous adjudication."""
    assert decision_intervals_s({"a": {"verdict": "confirmed"}}) == []
    mixed = {"a": {"decided_at_utc": "2026-08-22T10:00:00+00:00"},
             "b": {"verdict": "confirmed"},
             "c": {"decided_at_utc": "2026-08-22T10:00:20+00:00"}}
    assert decision_intervals_s(mixed) == [20.0]


def test_save_then_reload_carries_the_stamp(tmp_path):
    from tnv.review_queue import load_adjudications, save_adjudications

    (tmp_path / "site.toml").write_text('[site]\nshort_id = "s"\n', encoding="utf-8")
    save_adjudications(tmp_path, {"d1": {"verdict": "confirmed"}},
                       updated_at_utc="2026-08-22T10:00:00+00:00")
    first = load_adjudications(tmp_path)["d1"]["decided_at_utc"]
    assert first == "2026-08-22T10:00:00+00:00"

    # A later save of the SAME verdict must not re-date it.
    save_adjudications(tmp_path, {"d1": {"verdict": "confirmed"}},
                       updated_at_utc="2026-08-23T10:00:00+00:00")
    assert load_adjudications(tmp_path)["d1"]["decided_at_utc"] == first
