"""Tests for :mod:`ml.inference.solar.thermal.frame_identity`.

Two functions read the SAME provenance mapping and must never disagree about
which file a detection came from:

* ``frame_key_from_provenance`` — the content-addressed IDENTITY. Used to match
  observations across frames. DJI restarts its image counter per card, so a
  filename cannot carry this.
* ``source_frame_name_from_provenance`` — a human POINTER, so a reviewer can
  open the whole frame a 256x256 crop was cut from. Never an identity.

The distinction is the point: a test that let the pointer be used as a key would
be testing the bug.
"""
from __future__ import annotations

from ml.inference.solar.thermal.frame_identity import (
    frame_key_from_provenance,
    source_frame_name_from_provenance,
)


# --------------------------------------------------------------------------
# The content-addressed key
# --------------------------------------------------------------------------

def test_the_key_is_the_hash_not_the_filename():
    prov = {"raw_sha256": {"D:/DCIM/DJI_0001_T.JPG": "abc123def4567890"}}
    assert frame_key_from_provenance(prov) == "abc123def456"


def test_two_cards_with_the_same_filename_do_not_collide():
    """The reason the key cannot be a filename: DJI restarts its counter per
    card, so the same name recurs across a flight with different contents."""
    a = {"raw_sha256": {"D:/DCIM/DJI_0001_T.JPG": "a" * 64}}
    b = {"raw_sha256": {"E:/DCIM/DJI_0001_T.JPG": "b" * 64}}

    assert frame_key_from_provenance(a) != frame_key_from_provenance(b)
    # ...while the POINTER is identical, which is exactly why it is not an id.
    assert (source_frame_name_from_provenance(a)
            == source_frame_name_from_provenance(b) == "DJI_0001_T.JPG")


def test_no_identity_is_none_not_a_guess():
    """Callers must read None as 'cannot be matched', never 'matches anything'."""
    assert frame_key_from_provenance({}) is None


# --------------------------------------------------------------------------
# The source-frame FILENAME (2026-08-12) — a pointer, not an identity
# --------------------------------------------------------------------------

def test_the_filename_comes_from_the_same_mapping_as_the_key():
    """Pointer and identity are read from one source so they cannot disagree
    about WHICH file a detection came from."""
    prov = {"raw_sha256": {"D:/DCIM/set/DJI_20260811141930_0001_T.JPG": "abc123def4567890"}}

    assert source_frame_name_from_provenance(prov) == "DJI_20260811141930_0001_T.JPG"
    assert frame_key_from_provenance(prov) == "abc123def456"


def test_the_filename_is_a_basename_not_a_path():
    """An absolute path embeds the card's drive letter, which stops meaning
    anything once the card is ejected and re-lettered."""
    prov = {"raw_sha256": {"E:/other/card/DJI_0002_T.JPG": "f" * 64}}
    out = source_frame_name_from_provenance(prov)

    assert out == "DJI_0002_T.JPG"
    assert "/" not in out and "\\" not in out and ":" not in out


def test_multi_path_frames_pick_the_same_file_as_the_key():
    """Both sort the mapping, so on a frame carrying two raw paths the pointer
    describes the file whose hash contributed the identity first."""
    prov = {"raw_sha256": {"D:/b_second.JPG": "22", "D:/a_first.JPG": "11"}}
    assert source_frame_name_from_provenance(prov) == "a_first.JPG"


def test_falls_back_to_raw_paths_then_to_none():
    assert source_frame_name_from_provenance(
        {"raw_paths": ["D:/DCIM/DJI_0003_T.JPG"]}) == "DJI_0003_T.JPG"
    assert source_frame_name_from_provenance({}) is None
    assert source_frame_name_from_provenance({"raw_sha256": {}}) is None
    # A bare string hash carries no path, so there is no name to recover.
    assert source_frame_name_from_provenance({"raw_sha256": "abc"}) is None
