"""The flown area is the union of frame footprints, and the block fraction
is stated only when every sibling sortie's frames were readable."""
import math
from pathlib import Path

import pytest

from tnv.flown_area import (FOOTPRINT_H_M, FOOTPRINT_REF_ALT_M, FOOTPRINT_W_M,
                            FramePose, block_coverage, flown_area, hectares,
                            sibling_sorties)

LAT0, LON0 = 32.12, -102.53
M_LAT = 111_320.0
M_LON = 111_320.0 * math.cos(math.radians(LAT0))


def _pose(name, dx=0.0, dy=0.0, alt=FOOTPRINT_REF_ALT_M, yaw=0.0):
    return FramePose(name, LAT0 + dy / M_LAT, LON0 + dx / M_LON, alt, yaw)


def test_one_frame_at_the_reference_altitude_covers_its_documented_footprint():
    fa = flown_area([_pose("a")])
    assert fa.n_frames == 1
    # A 1 m grid over-counts each edge by up to a cell: 21x17 m lands between
    # 357 and (21+1)(17+1) = 396 m2. The module says so and prints two figures.
    exact = FOOTPRINT_W_M * FOOTPRINT_H_M
    assert exact <= fa.area_m2 <= (FOOTPRINT_W_M + 1) * (FOOTPRINT_H_M + 1)


def test_the_footprint_scales_with_altitude():
    lo = flown_area([_pose("a", alt=FOOTPRINT_REF_ALT_M)]).area_m2
    hi = flown_area([_pose("a", alt=2 * FOOTPRINT_REF_ALT_M)]).area_m2
    assert hi == pytest.approx(4 * lo, rel=0.1)


def test_rotation_does_not_change_the_area_but_does_change_the_cells():
    a = flown_area([_pose("a", yaw=0.0)])
    b = flown_area([_pose("a", yaw=90.0)])
    assert b.area_m2 == pytest.approx(a.area_m2, rel=0.08)
    assert a.cells != b.cells                      # 21 x 17 is not square


def test_overlapping_frames_are_counted_once():
    one = flown_area([_pose("a")]).area_m2
    two_apart = flown_area([_pose("a"), _pose("b", dx=100.0)]).area_m2
    two_over = flown_area([_pose("a"), _pose("b", dx=5.0)]).area_m2
    assert two_apart == pytest.approx(2 * one, rel=0.05)
    assert one < two_over < 2 * one


def test_no_poses_is_none_not_zero():
    assert flown_area([]) is None


def test_hectares_formatting():
    assert hectares(2_770) == "0.3 ha"
    assert hectares(27_700) == "2.8 ha"
    assert hectares(123_456) == "12 ha"


def _site(root: Path, name: str, loc: str, frames: str, date: str = "2026-08-11") -> Path:
    d = root / name
    d.mkdir()
    (d / "site.toml").write_text(
        f'[site]\nname = "{name}"\nshort_id = "{name}"\nlocation_id = "{loc}"\n'
        f'[flight]\ndate = "{date}"\n'
        f'[detect.rjpeg_frame]\nframes_dir = "{frames}"\n', encoding="utf-8")
    return d


def test_siblings_share_a_location_id_and_a_flight_date_with_distinct_frames(tmp_path):
    """Measured on block 087: the id alone matched a recon flight from another
    date and an experiment directory pointing at sortie 1's own frames."""
    # absolute frame paths, as real site.toml files carry them (a drive letter)
    f = lambda n: (tmp_path / n).as_posix()
    a = _site(tmp_path, "blk-s1", "blk", f("frames-1"))
    _site(tmp_path, "blk-s2", "blk", f("frames-2"))
    _site(tmp_path, "blk-recon", "blk", f("frames-0"), date="2026-07-29")   # other date
    _site(tmp_path, "blk-pairing", "blk", f("frames-1"))                     # same frames as s1
    _site(tmp_path, "blk-s3-copy", "blk", f("frames-2"))                     # same frames as s2
    _site(tmp_path, "other", "elsewhere", f("frames-9"))
    import tomllib
    cfg = tomllib.loads((a / "site.toml").read_text(encoding="utf-8"))
    assert [d.name for d, _ in sibling_sorties(a, cfg)] == ["blk-s2"]


def test_block_coverage_is_none_without_this_sorties_frames(tmp_path):
    a = _site(tmp_path, "blk-s1", "blk", "missing-frames")
    import tomllib
    cfg = tomllib.loads((a / "site.toml").read_text(encoding="utf-8"))
    assert block_coverage(a, cfg) is None


def test_the_fraction_is_withheld_when_a_sibling_is_unreadable(tmp_path, monkeypatch):
    """One sortie readable, one not: the report may say what THIS sortie
    covers, never what share of the block that is."""
    import tnv.flown_area as fa
    a = _site(tmp_path, "blk-s1", "blk", "frames")
    (a / "frames").mkdir()
    b = _site(tmp_path, "blk-s2", "blk", "frames")          # no frames dir
    monkeypatch.setattr(fa, "read_frame_poses", lambda d, **k: [_pose("x")])
    import tomllib
    cfg = tomllib.loads((a / "site.toml").read_text(encoding="utf-8"))
    bc = block_coverage(a, cfg)
    assert bc.this_frames == 1 and bc.this_area_m2 > 0
    assert bc.fraction is None and bc.union_area_m2 is None
    assert bc.unreadable == ("blk-s2",)


def test_the_fraction_is_this_area_over_the_union(tmp_path, monkeypatch):
    import tnv.flown_area as fa
    a = _site(tmp_path, "blk-s1", "blk", "frames"); (a / "frames").mkdir()
    b = _site(tmp_path, "blk-s2", "blk", "frames"); (b / "frames").mkdir()
    poses = {str((a / "frames").resolve()): [_pose("a")],
             str((b / "frames").resolve()): [_pose("b", dx=100.0), _pose("c", dx=200.0)]}
    monkeypatch.setattr(fa, "read_frame_poses", lambda d, **k: poses[str(Path(d).resolve())])
    import tomllib
    cfg = tomllib.loads((a / "site.toml").read_text(encoding="utf-8"))
    bc = block_coverage(a, cfg)
    assert bc.fraction == pytest.approx(1 / 3, rel=0.06)
    assert bc.unreadable == ()
    assert [s for s, _ in bc.sorties] == ["blk-s1", "blk-s2"]
