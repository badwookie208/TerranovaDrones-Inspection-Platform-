"""An open-circuit outage is HOTTER than its neighbours, not cooler.

`config/iec_thresholds.toml` had `string_outage` and `module_outage` at
delta_t_c -25..-5, i.e. COOLER. That is backwards: an open-circuit module exports
no power, so the ~20% of absorbed irradiance that would have left as electricity
becomes heat instead. It is why IR thermography finds disconnected strings as
WARM anomalies at all.

Measured on block 072 against four faults the operator located BEFORE any
analysis — two dead LBDs and two partial string outages — against a 2,274-module
control: +5.38, +5.31, +5.39 and +8.74 K. Not one was cooler.

The cost of the old sign was not a wrong severity (severity comes from the class
config when a hint matches, and was already High). It was CONFIDENCE: every real
outage fell outside its own class's range, so `_confidence_for` scored it 0.4 --
the lowest in the report -- while a routine single-cell hotspot scored 0.95.

These are pinned because a config value can drift back silently and nothing else
would notice.
"""
from __future__ import annotations

import pytest

from tnv.classify import PATTERN_TO_CLASS, RawAnomaly, classify
from tnv.classify import _load_thresholds

#: The four operator-confirmed outages on block 072, module-level excess in K.
MEASURED_BLOCK072_OUTAGES = (5.38, 5.31, 5.39, 8.74)


def _classify(delta_t_c: float, hints):
    return classify([RawAnomaly(id="x", lat=32.113, lon=-102.556,
                                delta_t_c=delta_t_c, pattern_hints=list(hints))])[0]


@pytest.mark.parametrize("slug", ["string_outage", "module_outage"])
def test_outage_classes_expect_a_HOTTER_module(slug):
    """The sign itself. A negative range means the class can only ever match a
    module COOLER than its neighbours, which an open circuit never is."""
    cfg = _load_thresholds()["anomaly_classes"][slug]
    assert cfg["delta_t_c_min"] > 0, (
        f"{slug} expects a COOLER module (min={cfg['delta_t_c_min']}). An "
        "open-circuit module exports no power, so it runs HOTTER."
    )
    assert cfg["delta_t_c_max"] > cfg["delta_t_c_min"]


@pytest.mark.parametrize("excess_k", MEASURED_BLOCK072_OUTAGES)
@pytest.mark.parametrize("hint", ["module_uniform", "string_uniform"])
def test_every_measured_block072_outage_is_in_range(excess_k, hint):
    """Regression against real ground truth: each confirmed fault must fall
    inside its class range, or its confidence collapses to 0.4."""
    slug = PATTERN_TO_CLASS[hint]
    cfg = _load_thresholds()["anomaly_classes"][slug]
    assert cfg["delta_t_c_min"] <= excess_k <= cfg["delta_t_c_max"], (
        f"a REAL measured outage at +{excess_k} K falls outside {slug}'s range "
        f"[{cfg['delta_t_c_min']}, {cfg['delta_t_c_max']}]"
    )


@pytest.mark.parametrize("excess_k", MEASURED_BLOCK072_OUTAGES)
def test_confirmed_outages_are_not_the_least_confident_finding(excess_k):
    """The actual damage the old sign did.

    A fault the operator physically confirmed must not be reported with LESS
    confidence than a routine hotspot the detector merely guessed at.
    """
    outage = _classify(excess_k, ["module_uniform"])
    hotspot = _classify(22.0, ["single_cell"])
    assert outage.confidence >= hotspot.confidence, (
        f"a confirmed outage at +{excess_k} K scores {outage.confidence} while a "
        f"single-cell hotspot scores {hotspot.confidence}"
    )
    assert outage.severity == "High"
    assert outage.priority == "P0"


def test_outage_outranks_a_hotspot():
    """A whole module out is a bigger production loss than one warm cell, and the
    punch list has to say so."""
    outage = _classify(5.4, ["module_uniform"])
    hotspot = _classify(22.0, ["single_cell"])
    assert outage.priority < hotspot.priority   # "P0" < "P1"
    assert outage.production_derate > hotspot.production_derate


def test_uniform_detector_output_does_not_ask_for_a_module_swap():
    """End-to-end on the hint the uniform detector actually emits.

    `sub_string` -> bypass_diode -> "Replace module; check for shorted diode" is
    the wrong work order for an open-circuit run; the fault is in the circuit.
    """
    from ml.inference.solar.thermal.record import _PATTERN_HINT_TO_TNV

    hint = _PATTERN_HINT_TO_TNV["full_module"]
    c = _classify(5.4, [hint])
    assert c.class_slug == "module_outage"
    assert "diode" not in c.recommended_action.lower()
    assert c.confidence >= 0.9


def test_a_cooler_module_is_no_longer_called_an_outage():
    """The other direction: with the sign corrected, a genuinely COOLER module
    must not be classified as an outage by the delta-T fallback."""
    c = _classify(-8.0, [])
    assert c.class_slug not in ("string_outage", "module_outage"), (
        "a module 8 K COOLER than neighbours was classified as an outage"
    )
