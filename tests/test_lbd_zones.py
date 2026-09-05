"""A detection must resolve to a named circuit — or to an honest refusal.

`n_distinct_modules` is capped at what one frame resolves (~50-60 modules), and
on block 072 the two electrically-confirmed dead circuits flag 54/54 and 58/61
in their best frames: the count reports "the frame was full", not the fault. A
circuit lookup replaces it with the as-built's own figure — LBD06 -> 588.

⚠️ The thing this module must NOT do is guess. The frame bias between drone GNSS
and the as-built frame is ~12 m (measured n=2), against zones only 33-39 m wide.
A confident wrong circuit is worse than no circuit: it sends a crew to the wrong
cabinet with a number attached.
"""
from __future__ import annotations

import json
import math

import pytest

from tnv.lbd_zones import (AMBIGUITY_BAND_M, Assignment, LbdZone, assign,
                           load_zones)

SITE = "sites/permian-block072-2026-07-31"


def _zones():
    z = load_zones(SITE)
    if not z:
        pytest.skip("as-built topology not on this machine (sites/ is gitignored)")
    return z


def _zone(**kw):
    base = dict(name="Z", strings=21, modules=588, trackers=7, landing=17,
                trench="T2", lat_c=32.0, lon_c=-102.0,
                lat_south=31.9995, lat_north=32.0005,
                lon_west=-102.0005, lon_east=-101.9995)
    base.update(kw)
    return LbdZone(**base)


# --------------------------------------------------------------------------- #
# the real block, against the two circuits a clamp meter confirmed dead
# --------------------------------------------------------------------------- #

def test_the_confirmed_circuits_resolve_to_LBD06_and_LBD08():
    z = _zones()
    a = assign(32.113356, -102.556144, z)      # region 1, east
    b = assign(32.113148, -102.557027, z)      # region 2, west
    assert a.zone and a.zone.name == "12A072_LBD06"
    assert b.zone and b.zone.name == "12A072_LBD08"


def test_the_confirmed_circuits_carry_the_as_built_module_count():
    """🔴 The point of the whole module: 588, not the ~50 a frame resolves."""
    z = _zones()
    a = assign(32.113356, -102.556144, z)
    assert a.zone.modules == 588 and a.zone.strings == 21
    assert a.zone.landing == 17 and a.zone.trench.endswith("T2")


def test_they_are_reported_as_ambiguous_not_certain():
    """⚠️ Both sit within the ~12 m frame bias of a boundary. The lookup must
    say so — asserting `inside` here would be the confident wrong answer."""
    z = _zones()
    for lat, lon in ((32.113356, -102.556144), (32.113148, -102.557027)):
        a = assign(lat, lon, z)
        assert a.basis == "ambiguous"
        assert not a.confident


def test_the_zone_totals_reconcile_with_the_as_built_header():
    """15/15 module counts reconstructed = 340 strings, 9520 modules. A
    mis-chunked lattice fails this loudly, which is why it is the gate."""
    z = _zones()
    assert len(z) == 15
    assert sum(x.strings for x in z) == 340
    assert sum(x.modules for x in z) == 9520


# --------------------------------------------------------------------------- #
# refusal behaviour
# --------------------------------------------------------------------------- #

def test_no_topology_is_unknown_not_absence_of_hardware():
    a = assign(32.0, -102.0, [])
    assert a.zone is None and a.basis == "no_data" and not a.confident


def test_deep_inside_a_zone_is_confident():
    z = _zone(lat_south=31.99, lat_north=32.01, lon_west=-102.01,
              lon_east=-101.99)
    a = assign(32.0, -102.0, [z])
    assert a.basis == "inside" and a.confident
    assert a.margin_m > AMBIGUITY_BAND_M


def test_near_a_boundary_refuses_confidence():
    z = _zone(lat_south=31.99, lat_north=32.01, lon_west=-102.01,
              lon_east=-101.99)
    # ~5 m inside the northern edge
    a = assign(32.01 - 5.0 / 111320.0, -102.0, [z])
    assert a.basis == "ambiguous" and not a.confident
    assert "boundary" in a.reason


def test_just_outside_reports_nearest_but_not_confident():
    z = _zone(lat_south=31.99, lat_north=32.01, lon_west=-102.01,
              lon_east=-101.99)
    a = assign(32.01 + 8.0 / 111320.0, -102.0, [z])
    assert a.basis == "nearest" and a.zone is not None and not a.confident
    assert a.margin_m < 0


def test_far_off_plan_returns_no_zone_at_all():
    z = _zone()
    a = assign(33.0, -103.0, [z])
    assert a.zone is None and a.basis == "outside" and not a.confident


def test_confident_is_true_for_exactly_one_basis():
    """A caller that checks `confident` must not be able to get a guess."""
    for basis in ("inside", "nearest", "ambiguous", "outside", "no_data"):
        assert Assignment(None, basis).confident is (basis == "inside")


def test_the_loader_does_not_mistake_provenance_keys_for_zones():
    """The shipped file wraps `zones` in a document with `_source` /
    `_validation` / `_caveat`. A loader that iterates values() blindly picks up
    those STRINGS and fails deep in the constructor."""
    raw = json.loads(open(SITE + "/lbd_zones.json", encoding="utf-8").read()) \
        if load_zones(SITE) else None
    if raw is None:
        pytest.skip("as-built topology not on this machine")
    assert any(k.startswith("_") for k in raw), "fixture lost its provenance keys"
    assert len(load_zones(SITE)) == 15
