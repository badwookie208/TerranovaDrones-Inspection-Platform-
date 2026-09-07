"""A class assigned against its own ΔT criterion must say so in the record.

`_classify_one`'s pattern-hint path computes `in_range`, feeds it to
`_confidence_for`, and **throws it away**. So a hint assigns its class whatever
the temperature says, and the only trace was a slightly lower confidence — a
number no downstream reader interprets as *"the ΔT criterion for this class was
not met"*.

Measured on block 087:

| assigned by | class | below its own ΔT floor |
|---|---|---|
| model | `single_cell_hotspot` | **3,169 / 4,125 (77%)** |
| model | `warm_cell_monitor` | **0 / 4,830** |

That second row is the control: the criterion *can* be satisfied, so the 77%
means something.

⛔ **Recording the fact is the fix, not rejecting the assignment.** A pattern
hint beating the temperature is legitimate — it is the same argument a human
thermographer makes when they call a substring-shaped warm band a diode failure
at 7.8 K. What is not legitimate is doing it silently.

The field serialises into `anomalies.json` via `asdict`, so the 77% becomes
queryable in the data rather than something a reader has to reconstruct by
joining against a config file.
"""

import pytest

from tnv.classify import RawAnomaly, _classify_one, _load_thresholds


@pytest.fixture(scope="module")
def thresholds():
    return _load_thresholds()


def _raw(delta_t_c, pattern_hints=()):
    return RawAnomaly(
        id="a1", lat=32.1, lon=-102.5, delta_t_c=delta_t_c,
        module_id="m1", crop_grid_version="cropgrid-1.2.0",
        inverter_id=None, string_id=None, pattern_hints=list(pattern_hints),
        rgb_thumbnail=None, thermal_thumbnail=None,
    )


# --------------------------------------------------------------------------
# The hint path — where the 77% comes from
# --------------------------------------------------------------------------

def test_a_hint_below_its_class_floor_is_recorded_as_out_of_range(thresholds):
    """The exact block-087 shape: single_cell hint at 12 K, floor is 20 K."""
    c = _classify_one(_raw(12.0, ["single_cell"]), thresholds)
    assert c.class_slug == "single_cell_hotspot"
    assert c.delta_t_in_class_range is False


def test_the_hint_still_wins_the_class(thresholds):
    """⛔ The assignment is NOT rejected.

    Pattern beating temperature is legitimate thermography. Rejecting it would
    discard the evidence that made the hint; the defect was silence, not the
    assignment.
    """
    c = _classify_one(_raw(12.0, ["single_cell"]), thresholds)
    assert c.class_slug == "single_cell_hotspot"
    assert c.recommended_action


def test_a_hint_inside_its_range_is_recorded_as_in_range(thresholds):
    """The control. Without it, "always False" would look like "works"."""
    c = _classify_one(_raw(30.0, ["single_cell"]), thresholds)
    assert c.class_slug == "single_cell_hotspot"
    assert c.delta_t_in_class_range is True


def test_out_of_range_still_costs_confidence(thresholds):
    """The pre-existing penalty must survive — this change adds a signal, it
    does not replace the one that was already there."""
    lo = _classify_one(_raw(12.0, ["single_cell"]), thresholds)
    hi = _classify_one(_raw(30.0, ["single_cell"]), thresholds)
    assert lo.confidence < hi.confidence


# --------------------------------------------------------------------------
# The other two paths
# --------------------------------------------------------------------------

def test_the_delta_t_fallback_is_in_range_by_construction(thresholds):
    """That branch only fires for a class whose range already contains the
    ΔT, so True is a fact about the code path, not an assumption."""
    c = _classify_one(_raw(6.0), thresholds)
    assert c.class_slug != "unclassified"
    assert c.delta_t_in_class_range is True


def test_unclassified_carries_none_not_false(thresholds):
    """`unclassified` has no ΔT range, so there is no criterion to have met
    or missed. False would assert a comparison that was never made.
    """
    c = _classify_one(_raw(0.5), thresholds)
    assert c.class_slug == "unclassified"
    assert c.delta_t_in_class_range is None


# --------------------------------------------------------------------------
# It survives into the persisted record
# --------------------------------------------------------------------------

def test_the_fact_reaches_anomalies_json(thresholds):
    """`asdict` serialisation, so the 77% is queryable in the data rather than
    reconstructable only by joining against a config file."""
    c = _classify_one(_raw(12.0, ["single_cell"]), thresholds)
    d = c.to_dict()
    assert "delta_t_in_class_range" in d
    assert d["delta_t_in_class_range"] is False


def test_json_round_trips(thresholds):
    import json

    c = _classify_one(_raw(12.0, ["single_cell"]), thresholds)
    assert json.loads(json.dumps(c.to_dict()))["delta_t_in_class_range"] is False
