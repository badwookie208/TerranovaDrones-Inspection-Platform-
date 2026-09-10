"""An agriculture egress must be labelled `agriculture`, not `solar`.

`tnv.delivery.ship.ship` derives the audit record's `domain` from
`infer_vertical_from_structure`, which covered only `substation` and `methane`.
An agriculture site — which carries an `[agriculture]` block and, like every
GUI-written site.toml, no `[identity].vertical` — fell through to the `"solar"`
default and was stamped **`domain: solar`**.

That is the #810 defect one vertical over, minus the regulatory consequence:
the sensitivity CLASS was right either way, so nothing was mis-handled. Only
the record was wrong.

⭐ THE ARGUMENT FOR ADDING THIS MARKER AND NOT OTHERS IS NARROW, and these
tests are what hold it:

* `VERTICAL_SENSITIVITY_DEFAULT["agriculture"]` **is**
  `DEFAULT_SENSITIVITY_CLASS`, so the marker cannot move any site into a
  different class — provably, not by inspection.
* `solar` is still deliberately absent: it is already the default and a wrong
  `solar` inference is the one that matters.
* The sensitive verticals stay first in the dict, so a site carrying two blocks
  resolves to the stricter one.
"""

import pytest

# ⭐ ADR-0025 stewardship marker. This file is NOT agriculture capability work —
# it is a delivery-label fix whose tests span substation, methane and solar as
# well. But the marker discipline exists so that ANYTHING touching the parked
# agriculture path is visible for review, and renaming the file to fall outside
# `test_agriculture*.py` would slip past a tripwire the owner set on purpose.
# Complying costs one line; setting a precedent for renaming around guards costs
# more.
pytestmark = pytest.mark.stewardship

from tnv.delivery.sensitivity import (  # noqa: E402
    DEFAULT_SENSITIVITY_CLASS,
    VERTICAL_SENSITIVITY_DEFAULT,
    _STRUCTURAL_VERTICAL_MARKERS,
    infer_vertical_from_structure,
    resolve_sensitivity_class_for_site,
)


# --------------------------------------------------------------------------
# The premise the whole change rests on
# --------------------------------------------------------------------------

def test_agriculture_default_equals_the_global_default():
    """🔴 THE LOAD-BEARING PREMISE.

    Adding a structural marker is only safe because agriculture's class is the
    same value a site would get with no marker at all. If these ever diverge,
    the marker starts CHANGING classes rather than only labels, and this test
    fails loudly instead of the reasoning silently becoming wrong.
    """
    assert VERTICAL_SENSITIVITY_DEFAULT["agriculture"] == DEFAULT_SENSITIVITY_CLASS


def test_solar_is_still_not_a_marker():
    """The original rule survives: solar is the default and needs no help, and
    a wrong `solar` inference is the one direction that matters."""
    assert "solar" not in _STRUCTURAL_VERTICAL_MARKERS


def test_the_sensitive_verticals_are_checked_first():
    """⛔ ORDER IS THE SAFETY PROPERTY. Iteration follows insertion order, so
    appending agriculture is safe and inserting it above substation/methane
    would not be."""
    keys = list(_STRUCTURAL_VERTICAL_MARKERS)
    assert keys.index("substation") < keys.index("agriculture")
    assert keys.index("methane") < keys.index("agriculture")


# --------------------------------------------------------------------------
# The fix
# --------------------------------------------------------------------------

def test_an_agriculture_block_infers_agriculture():
    """The real shape: an `[agriculture]` block, no `[identity].vertical`."""
    cfg = {"site": {"short_id": "north80"}, "agriculture": {"crop": "corn"}}
    assert infer_vertical_from_structure(cfg) == "agriculture"


def test_the_class_is_unchanged_by_the_new_marker():
    """⛔ THE CONTROL. The point of this change is that it moves a LABEL and
    nothing else. If the class changed, the fix would have side effects on
    what may route to the cloud."""
    cfg = {"agriculture": {"crop": "corn"}}
    assert resolve_sensitivity_class_for_site(cfg) == "farmer_confidential"


def test_a_solar_site_is_still_uninferred():
    """No marker matches, so the caller keeps its own default — which is what
    `ship()` wants for the 20-odd real solar sites that carry no vertical."""
    assert infer_vertical_from_structure({"site": {"short_id": "b087"}}) is None


# --------------------------------------------------------------------------
# The sensitive verticals must not be weakened
# --------------------------------------------------------------------------

@pytest.mark.parametrize("block,vertical,cls", [
    ("substation", "substation", "BCSI"),
    ("methane", "methane", "CEII"),
])
def test_the_sensitive_verticals_are_unaffected(block, vertical, cls):
    cfg = {block: {}}
    assert infer_vertical_from_structure(cfg) == vertical
    assert resolve_sensitivity_class_for_site(cfg) == cls


def test_a_site_with_both_blocks_resolves_to_the_stricter_one():
    """🔴 THE CASE THAT MAKES ORDER MATTER. A substation site that also carries
    an `[agriculture]` block must not become cloud-eligible because a second
    marker was added below the first."""
    cfg = {"agriculture": {"crop": "corn"}, "substation": {"bays": 4}}
    assert infer_vertical_from_structure(cfg) == "substation"
    assert resolve_sensitivity_class_for_site(cfg) == "BCSI"


def test_an_explicit_vertical_still_wins():
    """Structural inference is a fallback for files written before
    `[identity].vertical` was persisted, not an override of it."""
    cfg = {"identity": {"vertical": "substation"}, "agriculture": {}}
    assert resolve_sensitivity_class_for_site(cfg) == "BCSI"


# --------------------------------------------------------------------------
# It reaches the audit record
# --------------------------------------------------------------------------

def test_ship_uses_the_shared_resolver_for_its_domain_label():
    """Source-level correctness is not the deliverable: `ship()` has to be the
    thing that calls it, or the audit record keeps saying `solar`.

    ⚠️ REWRITTEN 2026-09-10. This asserted `"domain=vertical" in src`, an
    inline expression that `tnv screening --package` then grew its own subtly
    different copy of — dropping the `or "solar"` tail and stamping
    `domain: "platform"` on a solar site. The expression is now one shared
    function, so this checks the CALL and the behaviour instead of the text.
    """
    import inspect

    from tnv.delivery import ship as ship_mod
    from tnv.delivery.sensitivity import resolve_domain_for_site

    assert "domain=resolve_domain_for_site(site)" in inspect.getsource(
        ship_mod.ship)

    # ...and the resolver answers correctly for every vertical it may see.
    assert resolve_domain_for_site({"agriculture": {}}) == "agriculture"
    assert resolve_domain_for_site({"substation": {}}) == "substation"
    assert resolve_domain_for_site({"methane": {}}) == "methane"
    # ⛔ The default, and the reason it is not `platform`: solar is the
    # overwhelming majority and `_STRUCTURAL_VERTICAL_MARKERS` deliberately
    # declines to infer it.
    assert resolve_domain_for_site({"loss_model": {}}) == "solar"
    # An explicit vertical outranks the structure.
    assert resolve_domain_for_site(
        {"identity": {"vertical": "substation"}, "loss_model": {}}) == "substation"
    # An unrecognised vertical is `platform`, never passed through.
    assert resolve_domain_for_site({"identity": {"vertical": "wind"}}) == "platform"
