"""The three customer tiers are DERIVED from the class config, never stored.

The rule (tnv/screening_tiers.py): severity High OR danger_rank <= 2 ->
Remediation Recommended; Medium-High / Medium -> Monitor and Remediate;
Low -> Long-term Monitoring; anything unranked fails CLOSED to Monitor and
Remediate. A stored tier could drift from the two axes it summarises; a
derived one cannot.
"""
from pathlib import Path

import pytest

from tnv.screening_tiers import (LONG_TERM_MONITORING, MONITOR_AND_REMEDIATE,
                                 REMEDIATION_RECOMMENDED, load_class_cards,
                                 tier_for)

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("entry,expected", [
    ({"severity": "High", "danger_rank": 5}, REMEDIATION_RECOMMENDED),   # outage: total loss, no fire
    ({"severity": "Medium", "danger_rank": 2}, REMEDIATION_RECOMMENDED), # multi-cell: promoted on fire
    ({"severity": "Medium-High", "danger_rank": 1}, REMEDIATION_RECOMMENDED),
    ({"severity": "Medium-High", "danger_rank": 3}, MONITOR_AND_REMEDIATE),
    ({"severity": "Medium", "danger_rank": 5}, MONITOR_AND_REMEDIATE),
    ({"severity": "Low", "danger_rank": 4}, LONG_TERM_MONITORING),        # warm cell: danger 4 does NOT lift it
    ({"severity": "Low", "danger_rank": 5}, LONG_TERM_MONITORING),
])
def test_the_rule_is_the_union_of_the_two_axes(entry, expected):
    assert tier_for(entry) is expected


@pytest.mark.parametrize("entry", [
    {}, {"severity": ""}, {"severity": "Weird"}, {"severity": None, "danger_rank": "x"},
])
def test_an_unranked_class_fails_closed_to_plan_a_repair(entry):
    """Never to 'not a work order': a class the config forgot to rank must not
    read as harmless."""
    assert tier_for(entry) is MONITOR_AND_REMEDIATE


def test_a_low_severity_class_with_a_high_danger_rank_is_still_urgent():
    # A guard against the rule being 'simplified' to severity only.
    assert tier_for({"severity": "Low", "danger_rank": 1}) is REMEDIATION_RECOMMENDED


def test_every_deliverable_class_has_a_card_and_the_loss_is_the_derate():
    """The customer copy covers every class the thresholds define (except the
    Reject class), and the printed loss is production_derate * 100 — computed,
    so it cannot drift from the number production_loss.py multiplies by."""
    import tomllib
    live = tomllib.loads((REPO / "config" / "iec_thresholds.toml")
                         .read_text(encoding="utf-8"))["anomaly_classes"]
    cards = load_class_cards()
    expected = {s for s, e in live.items()
                if str(e.get("severity", "")).lower() != "reject"}
    assert set(cards) == expected
    for slug, card in cards.items():
        derate = live[slug].get("production_derate")
        assert card.loss_per_module_pct == pytest.approx(float(derate) * 100, abs=0.05)
        assert card.display_name and card.description and card.remediation
        assert "_" not in card.display_name          # no slug wearing a name
    assert "reflection_artifact" not in cards


def test_a_class_without_customer_copy_is_refused_not_skipped(tmp_path):
    """Skipping would let the report count a class it never defines."""
    thresholds = tmp_path / "t.toml"
    thresholds.write_text(
        '[anomaly_classes.foo]\nseverity = "High"\ndanger_rank = 5\n'
        'production_derate = 1.0\n'
        '[anomaly_classes.bar]\nseverity = "Low"\ndanger_rank = 5\n'
        'production_derate = 0.0\n', encoding="utf-8")
    cards = tmp_path / "c.toml"
    cards.write_text(
        '[anomaly_classes.foo]\ndisplay_name = "Foo"\ndescription = "d"\n'
        'remediation = "r"\n', encoding="utf-8")
    with pytest.raises(KeyError, match="bar"):
        load_class_cards(thresholds, cards)


def test_the_loss_text_says_typical_not_measured_and_zero_claims_nothing():
    cards = load_class_cards()
    assert "not a measurement" in cards["multi_cell_hotspot"].loss_text
    assert cards["multi_cell_hotspot"].loss_text.startswith("10 %")
    assert cards["bypass_diode"].loss_text.startswith("33.3 %")
    assert "no production loss is claimed" in cards["warm_cell_monitor"].loss_text
