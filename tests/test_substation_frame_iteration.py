"""Every thermal frame must be extracted exactly once.

`_iter_thermal_files` globbed each casing separately::

    for ext in ("*.jpg", "*.JPG", "*.jpeg", "*.JPEG", "*.seq", "*.SEQ"):
        yield from path.rglob(ext)

`rglob` is case-**insensitive** on Windows, so `*.jpg` and `*.JPG` both matched
every `_T.JPG` on the card. A six-frame directory yielded twelve files. A
1,400-frame substation flight would yield 2,800: double the processing time,
every extraction duplicated, and **every detection emitted twice into the
punchlist a repair crew works from**.

⚠️ Two things kept it invisible, and both are worth remembering:

* `total_extractions` has nothing to disagree with. "12" reads as a fact rather
  than as twice a fact, and no other number in the run contradicts it.
* On Linux the globs really are case-sensitive, so CI's ubuntu shards saw the
  correct count while the Windows machine the operator actually uses did not.
  A platform-dependent bug in a suite that runs on both is a bug that only one
  shard can catch — and this one lived in a code path neither shard reached.

These tests are written to fail on **any** platform: they assert a count
against the files actually created, so the doubling shows up regardless of
whether the filesystem folds case.
"""

from pathlib import Path

import pytest

from thermography.extract.substation.thermal import _iter_thermal_files


def _make(tmp_path: Path, *names: str) -> Path:
    d = tmp_path / "thermal"
    d.mkdir()
    for n in names:
        (d / n).write_bytes(b"")
    return d


def test_uppercase_frames_are_yielded_once(tmp_path):
    """The exact shape that was doubling: DJI writes `_T.JPG`, uppercase."""
    d = _make(tmp_path, "DJI_0001_T.JPG", "DJI_0002_T.JPG", "DJI_0003_T.JPG")
    assert len(list(_iter_thermal_files(d))) == 3


def test_lowercase_frames_are_yielded_once(tmp_path):
    d = _make(tmp_path, "a.jpg", "b.jpg")
    assert len(list(_iter_thermal_files(d))) == 2


def test_mixed_casing_yields_each_file_once(tmp_path):
    """On a case-folding filesystem these are distinct names; on a
    case-sensitive one they are too. Either way the count is the count."""
    d = _make(tmp_path, "one.JPG", "two.jpg", "three.JPEG", "four.jpeg")
    got = list(_iter_thermal_files(d))
    assert len(got) == 4
    assert len({p.name for p in got}) == 4


def test_the_count_matches_what_is_on_disk(tmp_path):
    """The property that actually matters, stated directly.

    Asserting a literal (3, 4) would drift if the fixture changed; this
    compares against the directory itself, so it stays true.
    """
    d = _make(tmp_path, "a.JPG", "b.jpg", "c.jpeg", "d.SEQ", "e.seq")
    on_disk = [p for p in d.iterdir() if p.is_file()]
    assert len(list(_iter_thermal_files(d))) == len(on_disk)


def test_non_thermal_files_are_not_yielded(tmp_path):
    """The visible pair member must not be treated as a thermal frame.

    ⚠️ `_V.JPG` IS a `.jpg`, so it is yielded — that is existing behaviour and
    the extractor's vendor dispatch handles it downstream. What must not creep
    in is anything else on the card.
    """
    d = _make(tmp_path, "a_T.JPG", "notes.txt", "log.csv", "thumb.db")
    got = {p.name for p in _iter_thermal_files(d)}
    assert got == {"a_T.JPG"}


def test_a_single_file_path_yields_just_that_file(tmp_path):
    d = _make(tmp_path, "a.JPG", "b.JPG")
    assert [p.name for p in _iter_thermal_files(d / "a.JPG")] == ["a.JPG"]


def test_nested_directories_are_walked_once(tmp_path):
    """DCIM cards nest. A frame two levels down must not be double-counted."""
    d = _make(tmp_path, "top.JPG")
    (d / "sub").mkdir()
    (d / "sub" / "deep.JPG").write_bytes(b"")
    got = list(_iter_thermal_files(d))
    assert len(got) == 2
    assert {p.name for p in got} == {"top.JPG", "deep.JPG"}


def test_order_is_deterministic(tmp_path):
    """A run should be reproducible frame for frame.

    Unsorted glob order is filesystem-dependent, which makes two runs over the
    same card differ in detection ordering for no reason anyone can see.

    ⚠️ This test CANNOT fail on NTFS: directory entries come back sorted
    anyway, so removing the `sorted()` leaves it green here. It is kept
    because it can fail on ext4, where CI's ubuntu shards run. Do not read a
    local pass as evidence the sort is present — read the code.
    """
    d = _make(tmp_path, "c.JPG", "a.JPG", "b.JPG")
    first = [p.name for p in _iter_thermal_files(d)]
    second = [p.name for p in _iter_thermal_files(d)]
    assert first == second == sorted(first)


def test_an_empty_directory_yields_nothing_rather_than_raising(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    assert list(_iter_thermal_files(d)) == []
