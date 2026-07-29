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


def test_save_round_trips(tmp_path: Path):
    save_adjudications(tmp_path, _FIRST, site_short_id="s")

    assert load_adjudications(tmp_path) == _FIRST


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
    assert load_adjudications(tmp_path) == _FIRST

    # Fail during the write, after the temp file has been opened.
    real_dump = json.dump

    def _boom(obj, fp, **kwargs):
        real_dump(obj, fp, **kwargs)   # partially written…
        raise OSError("No space left on device")

    monkeypatch.setattr(json, "dump", _boom)

    with pytest.raises(OSError):
        save_adjudications(tmp_path, {**_FIRST, **_SECOND}, site_short_id="s")

    # The original file is untouched — not truncated, not half-written.
    assert load_adjudications(tmp_path) == _FIRST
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
