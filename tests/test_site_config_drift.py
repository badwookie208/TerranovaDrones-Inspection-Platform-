"""Cross-site config drift must be detectable, because nothing else can see it.

`sites/` is gitignored, so site configs get no diff, no review and no CI. That
is why `module_w_dc = 400` survived in THIRTEEN Permian site.toml files while
one carried the nameplate correction to 405 -- applied weeks earlier and never
propagated. And why `capacity_mw = 3.11` is byte-identical across 14 sites
spanning 5 physically different blocks.

Two opposite shapes, both findings:
  DRIFT       -- segments of ONE block disagreeing about the same hardware.
  UNIFORMITY  -- one value across blocks the as-built shows are different.
"""
from __future__ import annotations

import io

import pytest

from scripts.check_site_config_drift import block_key, scan


def _site(root, name, **kv):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    body = "[array]\n" + "".join("%s = %r\n" % (k, v) for k, v in kv.items())
    io.open(d / "site.toml", "w", encoding="utf-8").write(body)
    return d


def test_segments_of_one_block_are_recognised_as_one_block():
    assert block_key.__module__  # imported
    from pathlib import Path
    for n in ("permian-block072-2026-07-31", "permian-block072-seg2-2026-07-31",
              "permian-block072-seg3-2026-07-31"):
        assert block_key(Path(n)) == "block072"


def test_drift_between_segments_is_reported(tmp_path):
    """🔴 The real defect: one block, two wattages."""
    _site(tmp_path, "permian-block072-2026-07-31", module_w_dc=400)
    _site(tmp_path, "permian-block072-seg2-2026-07-31", module_w_dc=405)
    r = scan(tmp_path)
    assert any(d["block"] == "block072" and d["field"] == "module_w_dc"
               for d in r["drift"])


def test_agreeing_segments_are_silent(tmp_path):
    """The check must be quiet on good data or it will be ignored."""
    _site(tmp_path, "permian-block072-2026-07-31", module_w_dc=405)
    _site(tmp_path, "permian-block072-seg2-2026-07-31", module_w_dc=405)
    assert scan(tmp_path)["drift"] == []


def test_one_capacity_across_different_blocks_is_flagged(tmp_path):
    """⚠️ A value that never varies across things that do."""
    _site(tmp_path, "permian-block072-2026-07-31", capacity_mw=3.11)
    _site(tmp_path, "permian-block087-2026-08-11", capacity_mw=3.11)
    u = scan(tmp_path)["uniform"]
    assert u and u[0]["field"] == "capacity_mw"
    assert set(u[0]["blocks"]) == {"block072", "block087"}


def test_same_capacity_within_one_block_is_not_flagged(tmp_path):
    """Segments of one block SHOULD share a capacity. Only cross-block
    uniformity is suspicious."""
    _site(tmp_path, "permian-block072-2026-07-31", capacity_mw=3.11)
    _site(tmp_path, "permian-block072-seg2-2026-07-31", capacity_mw=3.11)
    assert scan(tmp_path)["uniform"] == []


def test_different_capacities_across_blocks_are_fine(tmp_path):
    _site(tmp_path, "permian-block072-2026-07-31", capacity_mw=4.2)
    _site(tmp_path, "permian-block087-2026-08-11", capacity_mw=3.9)
    assert scan(tmp_path)["uniform"] == []


def test_an_unparseable_config_is_a_finding_not_a_skip(tmp_path):
    """⚠️ A file that cannot be read must not read as a file with nothing
    wrong -- that is the failure path producing the value that means fine."""
    d = tmp_path / "permian-block099-2026-01-01"
    d.mkdir(parents=True)
    io.open(d / "site.toml", "w", encoding="utf-8").write("[array\nbroken")
    r = scan(tmp_path)
    assert "permian-block099-2026-01-01" in r["unparseable"]


def test_a_site_with_no_block_in_its_name_does_not_crash(tmp_path):
    _site(tmp_path, "demo-review-2026-05-22", capacity_mw=0)
    scan(tmp_path)
