"""A finding must be locatable without a coordinate.

The market leader's report for this very site carries NO GPS at all — location
is electrical (inverter / combiner / row / module offset) and "a crew navigates
by asset address" (`competitor-deliverable-benchmark-2026-08-12.md`). The
customer's own 2021 Heliolytics book agrees: its legend reads "Every 5th row has
an orange module border", a row-counting aid on a coordinate-free deliverable.

Competitors do not have better absolute positions. They never leave the array's
frame, so GPS error is irrelevant to their address form.

⛔ Resolution stops at the CIRCUIT, deliberately. The ~12 m frame bias is 2.5x
the 4.77 m tracker pitch, so "tracker 3" would be wrong by two or three rows
while reading as precise. A crew sent to the wrong row with a confident number
is worse off than one sent to the right box.
"""
from __future__ import annotations

import pytest

from tnv.lbd_zones import (KNOWN_EAST_BIAS_M, TRACKER_PITCH_M, asset_address,
                           load_zones)

SITE = "sites/permian-block072-2026-07-31"


def _zones():
    z = load_zones(SITE)
    if not z:
        pytest.skip("as-built topology not on this machine (sites/ is gitignored)")
    return z


def test_a_finding_gets_a_named_circuit_not_a_coordinate():
    a = asset_address(32.113356, -102.556144, _zones())
    assert a is not None
    assert a.block == "12A072" and a.circuit == "LBD06"
    assert "32.11" not in a.format(), "a coordinate leaked into the address"


def test_the_address_carries_what_a_crew_needs_to_act():
    """Strings, modules, landing and trench — the box has a decal reading
    `#XXXX.LBD.XX` (as-built p.10), so this maps to physical hardware."""
    a = asset_address(32.113148, -102.557027, _zones())
    assert a.strings == 21 and a.modules == 588
    assert a.landing == 18 and a.trench.endswith("T2")
    for token in ("21 strings", "588 modules", "landing 18"):
        assert token in a.format()


def test_an_unconfident_assignment_says_so_in_the_text():
    """🔴 Not just in a field a renderer might drop — in the line itself."""
    a = asset_address(32.113356, -102.556144, _zones())
    assert a.resolution == "circuit?"
    assert "adjacent circuit" in a.format()


def test_no_topology_gives_NO_address_not_a_blank_one():
    """⚠️ None means no address. A caller rendering that as 'unknown circuit'
    would be inventing a circuit."""
    assert asset_address(32.0, -102.0, []) is None


def test_off_plan_gives_no_address():
    assert asset_address(33.0, -103.0, _zones()) is None


def test_resolution_never_claims_finer_than_circuit():
    """The bias is 2.5x the tracker pitch. Nothing may advertise a row."""
    assert KNOWN_EAST_BIAS_M > 2 * TRACKER_PITCH_M
    for lat, lon in ((32.113356, -102.556144), (32.113148, -102.557027)):
        a = asset_address(lat, lon, _zones())
        assert a.resolution in ("circuit", "circuit?")
        low = a.format().lower()
        assert "row" not in low and "tracker" not in low
