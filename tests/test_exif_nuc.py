"""Tests for tnv.exif_nuc.

The reader is a best-effort spike — these tests cover the parse +
precedence + never-raises contract. Real-DJI-image validation is a
follow-up and is intentionally NOT tested here (would require committing
real M3T R-JPEGs into the repo).
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from tnv import exif_nuc
from tnv.exif_nuc import (
    _CANDIDATE_NUC_TAGS,
    _coerce_iso_datetime_utc,
    read_nuc_last_done_utc,
)


# --------------------------------------------------------------------------- #
# _coerce_iso_datetime_utc                                                     #
# --------------------------------------------------------------------------- #


def test_coerce_accepts_date_only_string():
    """PR α writes 'YYYY-MM-DD' from the intake form; the EXIF reader
    has to accept the same shape so the two precedence sources can
    agree on a single datetime contract."""
    out = _coerce_iso_datetime_utc("2026-05-31")
    assert out == datetime(2026, 5, 31, tzinfo=timezone.utc)


def test_coerce_accepts_full_iso_timestamp():
    out = _coerce_iso_datetime_utc("2026-05-31T12:34:56+00:00")
    assert out == datetime(2026, 5, 31, 12, 34, 56, tzinfo=timezone.utc)


def test_coerce_stamps_naive_as_utc():
    out = _coerce_iso_datetime_utc("2026-05-31T12:34:56")
    assert out is not None
    assert out.tzinfo == timezone.utc


def test_coerce_returns_none_on_garbage():
    assert _coerce_iso_datetime_utc("not a date") is None
    assert _coerce_iso_datetime_utc("") is None
    assert _coerce_iso_datetime_utc("   ") is None


# --------------------------------------------------------------------------- #
# read_nuc_last_done_utc — file-level contracts                                #
# --------------------------------------------------------------------------- #


def test_returns_none_for_missing_file(tmp_path):
    assert read_nuc_last_done_utc(tmp_path / "does-not-exist.JPG") is None


def test_returns_none_when_exif_has_no_candidate_tags(tmp_path, monkeypatch):
    """A file whose EXIF block parses cleanly but has none of the
    candidate NUC tags returns None — the caller falls back to the
    next precedence source."""
    fake_path = tmp_path / "no-nuc.JPG"
    fake_path.write_bytes(b"\xff\xd8\xff\xe0placeholder")

    monkeypatch.setattr(
        exif_nuc,
        "_read_tags",
        lambda _path: {
            "Image Model": "M3T",
            "EXIF DateTimeOriginal": "2026:05:31 12:34:56",
        },
    )
    assert read_nuc_last_done_utc(fake_path) is None


def test_returns_none_when_read_tags_returns_none(tmp_path, monkeypatch):
    """``_read_tags`` returns None for any EXIF-read failure (corrupt
    JPEG, missing exifread, OS error). The walk must short-circuit."""
    fake_path = tmp_path / "corrupt.JPG"
    fake_path.write_bytes(b"\xff\xd8not-a-real-jpeg")

    monkeypatch.setattr(exif_nuc, "_read_tags", lambda _path: None)
    assert read_nuc_last_done_utc(fake_path) is None


# --------------------------------------------------------------------------- #
# read_nuc_last_done_utc — tag-walk precedence                                 #
# --------------------------------------------------------------------------- #


def test_first_matching_candidate_tag_wins(tmp_path, monkeypatch):
    """The candidate list is order-sensitive — if both a primary and
    a fallback tag are set, the primary value is what gets returned.
    This locks the documented walk order against accidental
    reshuffling."""
    fake_path = tmp_path / "two-tags.JPG"
    fake_path.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        exif_nuc,
        "_read_tags",
        lambda _path: {
            _CANDIDATE_NUC_TAGS[0]: "2026-05-31",
            _CANDIDATE_NUC_TAGS[1]: "2024-01-01",
        },
    )
    assert read_nuc_last_done_utc(fake_path) == datetime(
        2026, 5, 31, tzinfo=timezone.utc
    )


def test_falls_through_malformed_to_next_candidate(tmp_path, monkeypatch):
    """A first-place tag with an unparseable value falls through to
    the next candidate rather than returning None — important because
    DJI firmware revisions have been observed to write into the
    'wrong' tag with a different format."""
    fake_path = tmp_path / "malformed-then-good.JPG"
    fake_path.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        exif_nuc,
        "_read_tags",
        lambda _path: {
            _CANDIDATE_NUC_TAGS[0]: "garbage",
            _CANDIDATE_NUC_TAGS[2]: "2026-05-31",
        },
    )
    assert read_nuc_last_done_utc(fake_path) == datetime(
        2026, 5, 31, tzinfo=timezone.utc
    )


def test_candidate_tag_list_is_documented_order():
    """Order-sensitivity above is meaningful only if the list is
    written in priority order. Drift guard: any future addition that
    inserts at the front must be a deliberate priority change, and
    this test makes that change explicit at review time."""
    assert _CANDIDATE_NUC_TAGS[0] == "drone-dji:LastNUC"
    # MakerNote-form is the lowest-priority fallback because older
    # firmwares stored the value there.
    assert "MakerNote LastNUC" in _CANDIDATE_NUC_TAGS
    assert _CANDIDATE_NUC_TAGS[-1].startswith("MakerNote")
