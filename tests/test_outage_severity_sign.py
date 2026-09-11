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
    # ⚠️ P3 since 2026-09-10, and severity above is deliberately unchanged.
    # Priority now follows FIRE RISK; the owner ranks a dead module LEAST
    # dangerous (5) because it carries no current and has nothing to overheat.
    # Its cost is unchanged and rides on `production_derate` x count.
    assert outage.priority == "P3"


def test_a_hotspot_outranks_an_outage_on_FIRE_RISK():
    """⚠️ THIS TEST'S CLAIM WAS REVERSED ON 2026-09-10, DELIBERATELY.

    It read: "A whole module out is a bigger production loss than one warm
    cell, and the punch list has to say so" — and asserted
    `outage.priority < hotspot.priority`. That is a PRODUCTION argument
    driving a tier this repo has always labelled "safety / fire risk".

    The owner ranked the fire axis and ruled that priority follows it, with the
    reasoning that settles the conflict: **a fire does not stay in one module**.
    If a live hotspot ignites, the damage spreads to neighbours, so the
    expected cost of the danger exceeds the certain cost of the outage. Danger
    first IS the profit-protecting order once propagation is counted.

    ⛔ THE PRODUCTION ARGUMENT IS NOT DISCARDED, it moved to the axis that
    carries it: `production_derate` x `affected_module_count` is unchanged, the
    per-finding loss is still printed, and the report's by-class table is still
    ordered by annual loss. What changed is that one field stopped answering
    two questions.
    """
    outage = _classify(5.4, ["module_uniform"])      # danger 5 -> P3
    hotspot = _classify(22.0, ["single_cell"])       # danger 3 -> P2
    assert hotspot.priority < outage.priority, (
        "priority no longer follows fire risk: a live hotspot must outrank a "
        "dead module, which carries no current")

    # ⛔ AND THE MONEY DID NOT MOVE. The outage is still the larger loss and
    # the class config still says so — that is the whole point of two axes.
    import tomllib
    cls = tomllib.load(open("config/iec_thresholds.toml", "rb"))["anomaly_classes"]
    assert (cls["module_outage"]["production_derate"]
            > cls["single_cell_hotspot"]["production_derate"])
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
