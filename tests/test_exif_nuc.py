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


# --------------------------------------------------------------------------- #
# Reachability — 2026-08-22
#
# 🔴 Every test above monkeypatches `_read_tags`, i.e. mocks the exact seam
# where the defect lived, so the suite could not see that TWO of the three
# lookup paths were structurally unable to fire:
#   * `details=False` parses no MakerNote, so the "MakerNote ..." candidates
#     could never match;
#   * exifread surfaces no `drone-dji:*` keys at any setting, so the XMP
#     candidates could never match either.
# These exercise the real paths instead.
# --------------------------------------------------------------------------- #

_XMP_TEMPLATE = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description '
    b'drone-dji:AbsoluteAltitude="+886.83" '
    b'%s'
    b'drone-dji:GimbalPitchDegree="-90.00"/></rdf:RDF></x:xmpmeta>'
)


def _with_xmp(tmp_path, attrs: bytes, name="f.jpg"):
    from PIL import Image

    p = tmp_path / name
    Image.new("L", (4, 4)).save(p)
    with open(p, "ab") as fh:
        fh.write(_XMP_TEMPLATE % attrs)
    return p


def test_the_XMP_path_can_actually_fire(tmp_path):
    """The reachability proof that was missing. Before this fix a file carrying
    drone-dji:LastNUC returned None, because exifread never surfaced it."""
    p = _with_xmp(tmp_path, b'drone-dji:LastNUC="2026-08-11T12:00:00" ')
    got = exif_nuc.read_nuc_last_done_utc(p)
    assert got is not None, "the XMP candidate is unreachable again"
    assert got == datetime(2026, 8, 11, 12, 0, tzinfo=timezone.utc)


def test_the_H30T_date_only_variant_fires(tmp_path):
    p = _with_xmp(tmp_path, b'drone-dji:LastNUCDate="2026-08-11" ')
    assert exif_nuc.read_nuc_last_done_utc(p) == datetime(
        2026, 8, 11, tzinfo=timezone.utc
    )


def test_the_older_M3T_variant_fires(tmp_path):
    p = _with_xmp(tmp_path, b'drone-dji:NUCDate="2026-08-11" ')
    assert exif_nuc.read_nuc_last_done_utc(p) is not None


def test_xmp_without_any_nuc_attribute_is_None(tmp_path):
    """The real M3T shape: 32 drone-dji keys, none of them NUC. None here is a
    fact about the FILE, not an artifact of how it was read."""
    p = _with_xmp(tmp_path, b"")
    assert exif_nuc.read_nuc_last_done_utc(p) is None


def test_an_unparseable_xmp_value_falls_through_rather_than_winning(tmp_path):
    p = _with_xmp(tmp_path, b'drone-dji:LastNUC="not-a-date" ')
    assert exif_nuc.read_nuc_last_done_utc(p) is None


def test_makernote_parsing_is_enabled(tmp_path, monkeypatch):
    """`details=False` disables MakerNote parsing outright, which made the two
    MakerNote candidates unreachable. Asserted at the call, since the flag is
    invisible in the returned dict."""
    seen = {}

    class _FakeExifread:
        @staticmethod
        def process_file(fh, details=False):
            seen["details"] = details
            return {}

    monkeypatch.setitem(__import__("sys").modules, "exifread", _FakeExifread)
    p = tmp_path / "x.jpg"
    p.write_bytes(b"\xff\xd8\xff\xd9")
    exif_nuc._read_tags(p)
    assert seen["details"] is True


def test_a_malformed_primary_tag_falls_through_to_a_valid_secondary(tmp_path):
    """🔴 The case that distinguishes 'reject and keep looking' from 'give up'.

    Asserting None on a single malformed tag proves nothing: a reader that
    ABANDONS the search on the first unparseable value also returns None. Only
    a file where the primary is malformed AND a later candidate is good can
    tell the two apart — and a firmware writing a bad LastNUC beside a good
    LastNUCDate is exactly the shape the candidate list exists for.
    """
    p = _with_xmp(
        tmp_path,
        b'drone-dji:LastNUC="not-a-date" drone-dji:LastNUCDate="2026-08-11" ',
    )
    assert exif_nuc.read_nuc_last_done_utc(p) == datetime(
        2026, 8, 11, tzinfo=timezone.utc
    )
