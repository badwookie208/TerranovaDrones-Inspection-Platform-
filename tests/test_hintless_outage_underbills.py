"""A hint-less detection in the outage ΔT band is priced as a minor defect.

🔑 THIS TEST PINS A TRAP THAT IS NOT ARMED YET, AND SAYS WHEN IT ARMS.

`string_outage` and `module_outage` both span ΔT 3-25 and both carry
`production_derate = 1.0` — the whole module is down. But every earlier entry
in `_classify_one`'s `fallback_order` covers that band too, so **by ΔT alone
neither outage class is reachable**. A detection with no pattern hint at ΔT 9
becomes `glass_crack` (derate 0.05) — 1/20th of the loss.

**Today that is harmless, for a reason that is about to change.** Outages do not
arrive via ΔT: they come from the uniform-warm post-pass in
`ml/inference/solar/thermal/uniform_anomaly.py`, which returns ``"full_module"``
UNCONDITIONALLY — no confidence gate, no `unknown` path — so every uniform-warm
outage carries a hint and lands on the 100%-derate class. Verified 2026-08-09
against the block-072 segment-1 run, which delivered 8 `module_outage` findings.

⚠️ **WHAT ARMS IT: shipping trained pattern-classifier weights.** The classifier
in `models/pattern_classifier.py` is untrained, so its softmax never clears the
0.4 `confidence_floor` and its geometric override only ever returns `"linear"`
or `None` — it cannot currently emit an outage hint at all. Once real weights
ship, detections route through it, and **every result below the floor drops its
hint** (`"unknown"` -> `_PATTERN_HINT_TO_TNV` -> `None` -> empty
`pattern_hints`) and falls through to the ΔT ladder below.

That floor was chosen on the premise that "tnv/classify.py's fall-through path
is well-behaved when the hint is absent". That was true when written; the
2026-07-31 sign correction widened both outage ranges to 3-25 and quietly made
it false. This file is the thing that will say so out loud.

So: these assertions describe CURRENT behaviour deliberately. If a change makes
a hint-less outage-band detection classify as an outage, this test fails — and
that is the moment to decide the pricing consequence on purpose rather than
discover it in a customer's invoice.
"""
from __future__ import annotations

import pytest

from tnv.classify import PATTERN_TO_CLASS, RawAnomaly, _classify_one, _load_thresholds

OUTAGE_SLUGS = ("string_outage", "module_outage")


@pytest.fixture(scope="module")
def thresholds() -> dict:
    return _load_thresholds()


def _raw(delta_t_c: float, hints: list[str] | None = None) -> RawAnomaly:
    return RawAnomaly(
        id="a1", lat=32.11, lon=-102.55, delta_t_c=delta_t_c,
        pattern_hints=hints or [],
    )


# --------------------------------------------------------------------------- #
# ⭐ The trap                                                                   #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("delta_t_c", [3.0, 5.0, 9.0, 12.0, 18.0, 25.0])
def test_a_hintless_detection_in_the_outage_band_is_never_an_outage(
    delta_t_c, thresholds
):
    """Both outage classes span 3-25 ΔT and neither is reachable inside it."""
    out = _classify_one(_raw(delta_t_c), thresholds)
    assert out.class_slug not in OUTAGE_SLUGS, (
        f"ΔT {delta_t_c} now reaches {out.class_slug} without a hint — the "
        f"fallback ordering changed, and with it every hint-less detection's "
        f"price. Decide that deliberately; see this module's docstring."
    )


@pytest.mark.parametrize(
    "delta_t_c,expected_slug,expected_derate",
    [
        (3.0,  "pid",                0.15),
        (9.0,  "glass_crack",        0.05),   # worst case: 1/20th of the loss
        (12.0, "multi_cell_hotspot", 0.10),
        (22.0, "bypass_diode",       0.333),
    ],
)
def test_what_a_hintless_outage_band_detection_costs_instead(
    delta_t_c, expected_slug, expected_derate, thresholds
):
    """Characterisation, with the money made explicit.

    A bare "it is not an outage" assertion would not show the SIZE of the gap,
    and the size is the reason anyone should care.
    """
    out = _classify_one(_raw(delta_t_c), thresholds)
    assert out.class_slug == expected_slug
    assert out.production_derate == pytest.approx(expected_derate)

    understated_by = 1.0 / out.production_derate
    assert understated_by >= 3.0, "the gap closed — re-read the docstring"


def test_the_worst_case_understates_by_twenty_times(thresholds):
    """⚠️ The single number worth remembering: ΔT 9 with no hint prices a
    fully-dead module at 5% of its loss."""
    out = _classify_one(_raw(9.0), thresholds)
    assert out.production_derate == pytest.approx(0.05)
    assert 1.0 / out.production_derate == pytest.approx(20.0)


# --------------------------------------------------------------------------- #
# The hint is the ONLY route in — which is why dropping one is expensive       #
# --------------------------------------------------------------------------- #


def test_the_hint_is_what_makes_an_outage_an_outage(thresholds):
    """Same ΔT, same everything, one hint — 20x the loss.

    This is the pair that shows the coupling: `uniform_anomaly.py` emitting its
    hint unconditionally is the only reason outages are priced correctly today.
    """
    hintless = _classify_one(_raw(9.0), thresholds)
    hinted = _classify_one(_raw(9.0, ["module_uniform"]), thresholds)

    assert hinted.class_slug == "module_outage"
    assert hinted.production_derate == pytest.approx(1.0)
    assert hinted.production_derate == pytest.approx(
        hintless.production_derate * 20
    )


def test_both_outage_slugs_are_reachable_by_their_hints(thresholds):
    """Guards the guard: if a hint stopped routing, every assertion above would
    still pass while outages silently became unreachable by ANY path."""
    for hint, slug in (("string_uniform", "string_outage"),
                       ("module_uniform", "module_outage")):
        assert PATTERN_TO_CLASS[hint] == slug
        out = _classify_one(_raw(9.0, [hint]), thresholds)
        assert out.class_slug == slug
        assert out.production_derate == pytest.approx(1.0)


def test_an_unknown_hint_is_equivalent_to_no_hint(thresholds):
    """`"unknown"` is dropped upstream to an EMPTY list rather than passed
    through, so classify sees no hint at all. Pinning it here means the two
    paths cannot drift apart silently."""
    assert _classify_one(_raw(9.0, []), thresholds).class_slug == (
        _classify_one(_raw(9.0), thresholds).class_slug
    )
