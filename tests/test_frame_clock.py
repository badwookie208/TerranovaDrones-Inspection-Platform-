"""Tests for tnv.frame_clock — anchoring a flight's frames to real UTC.

⚠️ Every fixture here is SYNTHETIC. The finding behind this module came from
real frames on an SD card at D:\\DCIM, which CI cannot see and which is not in
the repo (`sites/` is gitignored, #557). A test that reads them passes on one
machine and fails everywhere else — that is exactly how test_probe_pairing first
went red. The real measurements are quoted in the module docstring; these tests
encode the BEHAVIOUR those measurements justified.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from tnv.frame_clock import (
    MAX_ANCHOR_SPREAD_S,
    ClockAnchor,
    anchor_from_frames,
    frame_offset_s,
    read_utc_at_exposure,
    read_xmp,
)

#: The real observed shape: a DJI XMP packet with UTCAtExposure among the other
#: drone-dji keys. Trimmed, but the attribute form is verbatim.
_XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
    b'<rdf:RDF><rdf:Description '
    b'drone-dji:AbsoluteAltitude="+886.83" '
    b'drone-dji:UTCAtExposure="2026-08-11T18:19:50.090003" '
    b'drone-dji:GimbalPitchDegree="-90.00"/>'
    b"</rdf:RDF></x:xmpmeta>"
)


def _jpeg(tmp_path, name="f.jpg", xmp=_XMP, local="2026:08:11 14:19:30"):
    """A file carrying an XMP packet, plus a real EXIF DateTime when asked.

    Written with PIL so the EXIF half is genuine rather than hand-assembled;
    the XMP packet is appended, which is where a real R-JPEG carries it too.
    """
    from PIL import Image

    p = tmp_path / name
    img = Image.new("L", (4, 4))
    exif = img.getexif()
    if local is not None:
        exif[306] = local
    img.save(p, exif=exif)
    if xmp is not None:
        with open(p, "ab") as fh:
            fh.write(xmp)
    return p


# --------------------------------------------------------------------------- #
# reading the tag
# --------------------------------------------------------------------------- #

def test_reads_utc_at_exposure_and_stamps_it_UTC(tmp_path):
    got = read_utc_at_exposure(_jpeg(tmp_path))
    assert got == datetime(2026, 8, 11, 18, 19, 50, 90003, tzinfo=timezone.utc)
    assert got.tzinfo is timezone.utc, "a naive datetime would be read as local"


def test_missing_tag_returns_None_not_a_default(tmp_path):
    xmp = _XMP.replace(b'drone-dji:UTCAtExposure="2026-08-11T18:19:50.090003" ', b"")
    assert read_utc_at_exposure(_jpeg(tmp_path, xmp=xmp)) is None


def test_missing_xmp_packet_returns_None(tmp_path):
    assert read_xmp(_jpeg(tmp_path, xmp=None)) is None
    assert read_utc_at_exposure(_jpeg(tmp_path, name="g.jpg", xmp=None)) is None


def test_unparseable_timestamp_returns_None_rather_than_raising(tmp_path):
    xmp = _XMP.replace(b"2026-08-11T18:19:50.090003", b"not-a-timestamp")
    assert read_utc_at_exposure(_jpeg(tmp_path, xmp=xmp)) is None


def test_a_missing_file_is_None_not_an_exception(tmp_path):
    assert read_utc_at_exposure(tmp_path / "nope.jpg") is None


# --------------------------------------------------------------------------- #
# the offset
# --------------------------------------------------------------------------- #

def test_offset_is_local_minus_utc(tmp_path):
    """The real flight measured -14420 s: the camera was on UTC-4h00m20s while
    Permian is UTC-5, i.e. configured an hour off and drifted 20 s on top."""
    off = frame_offset_s(_jpeg(tmp_path))
    assert off == pytest.approx(-14420.09, abs=0.01)


def test_offset_is_None_when_either_half_is_missing(tmp_path):
    assert frame_offset_s(_jpeg(tmp_path, name="a.jpg", local=None)) is None
    assert frame_offset_s(_jpeg(tmp_path, name="b.jpg", xmp=None)) is None


# --------------------------------------------------------------------------- #
# the anchor
# --------------------------------------------------------------------------- #

def _frames(tmp_path, seconds):
    """One frame per (utc_subsecond_offset) entry, all on the same local second."""
    out = []
    for i, sub in enumerate(seconds):
        xmp = _XMP.replace(
            b"2026-08-11T18:19:50.090003",
            f"2026-08-11T18:19:{sub:09.6f}".encode(),
        )
        out.append(_jpeg(tmp_path, name=f"f{i}.jpg", xmp=xmp))
    return out


def test_anchor_medians_the_per_frame_offsets(tmp_path):
    a = anchor_from_frames(_frames(tmp_path, [50.0, 50.5, 51.0]))
    assert a.n_frames == 3 and a.n_missing == 0
    assert a.offset_s == pytest.approx(-14420.5, abs=0.01)   # the MIDDLE one
    assert a.reliable is True


def test_the_median_resists_one_corrupt_timestamp(tmp_path):
    """A mean would be dragged; DateTime's 1 s resolution already puts up to a
    second of quantisation on every sample, so robustness is the point."""
    a = anchor_from_frames(_frames(tmp_path, [50.0, 50.0, 50.0, 50.0, 20.0]))
    assert a.offset_s == pytest.approx(-14420.0, abs=0.01)
    assert a.spread_s > MAX_ANCHOR_SPREAD_S
    assert a.reliable is False, "a 30 s spread is not one clock"


def test_any_frame_missing_the_tag_makes_the_anchor_UNRELIABLE(tmp_path):
    """🔴 Fail closed. A firmware that stops emitting UTCAtExposure would
    otherwise yield an anchor derived from whichever frames still had it — a
    degraded answer wearing the appearance of a good one."""
    frames = _frames(tmp_path, [50.0, 50.0]) + [
        _jpeg(tmp_path, name="bad.jpg", xmp=None)
    ]
    a = anchor_from_frames(frames)
    assert a.n_missing == 1
    assert a.offset_s is not None      # still measured from the good ones
    assert a.reliable is False         # but not to be trusted


def test_no_readable_frames_yields_no_offset(tmp_path):
    a = anchor_from_frames([_jpeg(tmp_path, name="x.jpg", xmp=None)])
    assert a.offset_s is None and a.spread_s is None
    assert a.reliable is False


def test_an_empty_anchor_is_not_reliable():
    assert ClockAnchor(None, None, 0, 0).reliable is False
    # And one asserting an offset with no frames behind it is not either.
    assert ClockAnchor(-14420.0, 0.0, 0, 0).reliable is False
