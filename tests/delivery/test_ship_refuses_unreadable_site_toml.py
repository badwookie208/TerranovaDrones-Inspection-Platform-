from __future__ import annotations

"""Shipping refuses rather than misattributing the delivery record.

The SIBLING of the intake-side defect: `tnv/delivery/ship.py` has its own
`_read_site_toml`, and it swallowed `TOMLDecodeError` the same way. The
consequence differs, and is arguably worse.

`ship()` reads the site's declared identity to build the delivery record:

    customer_slug = site[customer].slug   or customer[identity].slug or dir name
    site_id       = site[site].short_id                              or dir name
    mission_id    = site[flight].date                                or ""

With `{}` returned on a parse error, every one of those silently falls through
to a DIRECTORY NAME. Directory names look like real identifiers, so nothing
appears wrong — the delivery to a customer is simply audited against identifiers
the site never declared. On a BCSI or CEII job that record is a compliance
artifact, not a cosmetic one.

Absent still returns `{}`: the caller has documented fallbacks for a site with
no site.toml at all, and that is a different situation from one whose site.toml
cannot be read.
"""

import tomllib
from pathlib import Path

import pytest

from tnv.delivery.ship import _read_site_toml

BROKEN = (
    '[site]\nshort_id = "permian-block086-2026-08-08"\n\n'
    '[customer]\nslug = "permian"\n\n'
    '[flight]\ndate = "2026-08-08"\n'
    'trailing = "oops\n'
)


def test_the_fixture_really_is_unparseable():
    with pytest.raises(tomllib.TOMLDecodeError):
        tomllib.loads(BROKEN)


def test_it_refuses_rather_than_falling_back_to_directory_names(tmp_path):
    """🔴 THE DEFECT. Returning {} here does not fail — it produces a delivery
    record attributed to whatever the folders happen to be called."""
    site = tmp_path / "sites" / "some-folder-name"
    site.mkdir(parents=True)
    (site / "site.toml").write_text(BROKEN, encoding="utf-8")

    with pytest.raises(ValueError) as exc:
        _read_site_toml(site)

    assert "could not be parsed" in str(exc.value)


def test_the_error_says_why_refusing_is_the_safe_choice(tmp_path):
    """An operator reading this at ship time needs to know it is about
    ATTRIBUTION, not about the file being missing — and what to fix."""
    site = tmp_path / "sites" / "s"
    site.mkdir(parents=True)
    (site / "site.toml").write_text(BROKEN, encoding="utf-8")

    with pytest.raises(ValueError) as exc:
        _read_site_toml(site)

    message = str(exc.value)
    assert "identifiers cannot be established" in message
    assert "directory names" in message
    assert "BOM" in message


def test_an_absent_site_toml_still_uses_the_documented_fallbacks(tmp_path):
    """🔑 Guards the guard. The caller deliberately falls back for a site with no
    site.toml; failing closed on absence would break shipping for those."""
    site = tmp_path / "sites" / "no-toml"
    site.mkdir(parents=True)

    assert _read_site_toml(site) == {}


def test_a_valid_site_toml_still_reads(tmp_path):
    site = tmp_path / "sites" / "ok"
    site.mkdir(parents=True)
    (site / "site.toml").write_text(
        '[site]\nshort_id = "blk-086"\n[customer]\nslug = "permian"\n',
        encoding="utf-8")

    doc = _read_site_toml(site)

    assert doc["site"]["short_id"] == "blk-086"
    assert doc["customer"]["slug"] == "permian"
