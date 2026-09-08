"""The suggested action must be the action for the class in the heading.

`recommended_action` came off the anomaly record, which carries the class the
**classifier** assigned. `verdict_class` — the heading a customer reads — comes
off the human adjudication. Those agree on 150 of 150 findings in the delivered
bundle, so nothing showed... right up until an inspector re-classes something.

⚠️ Observed the moment one was re-adjudicated (2026-09-07):

    ### 94. multi_cell_hotspot
    * Suggested action: Replace module; check for shorted diode and
      substring damage

A technician reads the action, not the slug. That finding would have sent
someone to check a diode on a module the inspector had just decided was **not**
a diode fault — and the two lines contradict each other in the one document
whose whole claim is that a human stood behind every line.

⛔ This is why "0 mismatches today" was not evidence of correctness. The two
fields are only equal while nobody exercises the disagreement.
"""

import pytest

from tnv.screening import _action_for, _load_class_config


@pytest.fixture(scope="module")
def classes():
    return _load_class_config()


# --------------------------------------------------------------------------
# The action comes from the verdict class
# --------------------------------------------------------------------------

def test_the_action_follows_the_adjudicated_class(classes):
    """The real case: re-classed to multi_cell_hotspot, so the O&M-window
    action must replace the diode instruction."""
    action = _action_for("multi_cell_hotspot", classes,
                         "Replace module; check for shorted diode and "
                         "substring damage")
    assert action == "Replace module within next O&M window"


def test_the_config_is_the_source_not_a_duplicated_string(classes):
    """Read from config/iec_thresholds.toml, so the report and the classifier
    cannot drift onto different instructions for one class."""
    assert (_action_for("bypass_diode", classes, None)
            == classes["bypass_diode"]["default_action"])


def test_an_agreeing_finding_is_unchanged(classes):
    """⛔ THE CONTROL, and the reason this change is safe to ship.

    149 of the 150 findings already carried the action for their own class.
    If this returned something new for them it would rewrite instructions on
    findings nobody re-adjudicated.
    """
    own = classes["bypass_diode"]["default_action"]
    assert _action_for("bypass_diode", classes, own) == own


# --------------------------------------------------------------------------
# Absence
# --------------------------------------------------------------------------

def test_an_unknown_class_keeps_the_anomaly_action(classes):
    """An unknown class is a reason to keep what is there, not to print
    nothing. A finding with a blank action is worse than one with a stale
    action: it reads as 'no action needed'."""
    assert _action_for("not_a_real_class", classes, "Inspect on site") \
        == "Inspect on site"


def test_no_verdict_class_keeps_the_anomaly_action(classes):
    assert _action_for(None, classes, "Inspect on site") == "Inspect on site"


def test_an_unknown_class_with_no_fallback_is_none_not_empty(classes):
    """None renders as an omitted line; "" would render as a present-but-empty
    instruction."""
    assert _action_for("not_a_real_class", classes, None) is None


def test_a_class_whose_config_has_no_action_falls_back(classes):
    """Config-shaped absence, not just a missing class."""
    assert _action_for("x", {"x": {"severity": "Low"}}, "Inspect") == "Inspect"


# --------------------------------------------------------------------------
# Every class in config can actually answer
# --------------------------------------------------------------------------

def test_every_configured_class_yields_an_action(classes):
    """If a class had no `default_action` the fallback would silently reinstate
    the anomaly's instruction for it, which is the defect this fixes."""
    for slug in classes:
        assert _action_for(slug, classes, None), slug
