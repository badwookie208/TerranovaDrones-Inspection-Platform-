"""Tests for thermography.extract._vendor_dispatch.

Coverage strategy: patch the `_read_exif_tags` helper directly so the
lazy-import seam works correctly (same pattern PR γ of the camera-cal
arc established for `tnv.exif_nuc._read_tags`). The substring-match
posture is exercised across the canonical firmware-rev variations
we've actually seen in the existing thermography contracts +
docstrings.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from thermography.extract import _vendor_dispatch
from thermography.extract._vendor_dispatch import KNOWN_VENDORS, dispatch


# --------------------------------------------------------------------------- #
# Drift guards                                                                 #
# --------------------------------------------------------------------------- #


def test_known_vendors_constant_is_documented_set():
    """Drift guard — KNOWN_VENDORS is consumed by `_sdk_availability`
    and PR β'+γ' integrations. Adding a vendor here without wiring the
    rest of the arc would silently produce dispatch results no extractor
    knows how to handle."""
    assert KNOWN_VENDORS == ("dji", "flir", "workswell")


# --------------------------------------------------------------------------- #
# Vendor-string matching matrix                                                #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "make_tag,expected",
    [
        # DJI firmware variations observed across M3T / M4T / H30T / M30T.
        ("DJI", "dji"),
        ("DJI ", "dji"),
        ("DJI Industries", "dji"),
        ("dji", "dji"),
        # FLIR firmware variations across T-series / E-series / ADAS exports.
        ("FLIR", "flir"),
        ("FLIR Systems", "flir"),
        ("FLIR Systems AB", "flir"),
        ("flir systems", "flir"),
        # Workswell — single product family today; minimal variation.
        ("Workswell", "workswell"),
        ("WORKSWELL", "workswell"),
        # Unknown vendors fall through to the catch-all.
        ("Canon", "unknown"),
        ("Hasselblad", "unknown"),
        ("Insta360", "unknown"),
        ("", "unknown"),
    ],
)
def test_dispatch_by_image_make_tag(tmp_path, monkeypatch, make_tag, expected):
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        _vendor_dispatch,
        "_read_exif_tags",
        lambda _p: {"Image Make": make_tag, "Image Model": "stub"},
    )
    assert dispatch(fake) == expected


def test_dispatch_falls_back_to_exif_make_when_image_make_absent(
    tmp_path, monkeypatch
):
    """Some exporters write the Make tag under ``EXIF Make`` instead of
    ``Image Make`` (exifread normalises the IFD0 vs SubIFD path
    differently per file). Matches the same fallback `tnv.ingest.
    _camera_model_from_exif` uses for the Model tag."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        _vendor_dispatch,
        "_read_exif_tags",
        lambda _p: {"EXIF Make": "FLIR Systems"},
    )
    assert dispatch(fake) == "flir"


def test_dispatch_image_make_wins_when_both_present(tmp_path, monkeypatch):
    """When both tags exist we trust ``Image Make`` — it's the IFD0
    tag, more authoritative than the SubIFD fallback. Drift guard so
    a future refactor that swaps the order is flagged immediately."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        _vendor_dispatch,
        "_read_exif_tags",
        lambda _p: {"Image Make": "DJI", "EXIF Make": "FLIR Systems"},
    )
    assert dispatch(fake) == "dji"


# --------------------------------------------------------------------------- #
# Best-effort contract                                                         #
# --------------------------------------------------------------------------- #


def test_dispatch_returns_unknown_when_exif_read_fails(tmp_path, monkeypatch):
    """A corrupt JPEG, an OS-level read error, or a missing tnv.ingest
    binding all surface as ``None`` from `_read_exif_tags`. Dispatch
    must NOT raise — the caller decides how to handle unknown files."""
    fake = tmp_path / "corrupt.JPG"
    fake.write_bytes(b"\xff\xd8nope")

    monkeypatch.setattr(_vendor_dispatch, "_read_exif_tags", lambda _p: None)
    assert dispatch(fake) == "unknown"


def test_dispatch_returns_unknown_for_missing_file(tmp_path):
    """No file at the path → no EXIF to read → unknown. Real
    `_read_exif_tags` short-circuits on `is_file()`; this asserts that
    contract end-to-end without a mock."""
    assert dispatch(tmp_path / "does-not-exist.JPG") == "unknown"


def test_dispatch_returns_unknown_for_empty_make_tag(tmp_path, monkeypatch):
    """A file whose EXIF parses cleanly but has an empty Make tag
    (some hand-edited fixtures end up like this) returns unknown, not
    a partial match against the empty string."""
    fake = tmp_path / "no-make.JPG"
    fake.write_bytes(b"\xff\xd8\xff\xe0placeholder")

    monkeypatch.setattr(
        _vendor_dispatch,
        "_read_exif_tags",
        lambda _p: {"Image Model": "M3T"},
    )
    assert dispatch(fake) == "unknown"


def test_dispatch_accepts_str_or_path(tmp_path, monkeypatch):
    """Caller convenience — the signature is `Path | str` so callers
    don't have to wrap. Same posture as `tnv.exif_nuc.read_nuc_last
    _done_utc`."""
    fake = tmp_path / "frame.JPG"
    fake.write_bytes(b"\xff\xd8placeholder")

    monkeypatch.setattr(
        _vendor_dispatch,
        "_read_exif_tags",
        lambda _p: {"Image Make": "DJI"},
    )
    assert dispatch(fake) == "dji"
    assert dispatch(str(fake)) == "dji"
