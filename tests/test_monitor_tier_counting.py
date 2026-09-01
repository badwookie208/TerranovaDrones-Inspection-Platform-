from __future__ import annotations

"""The MONITOR tier must never be counted as an anomaly.

`summary["anomaly_count"]` is not only a headline number. It feeds:

* the **year-over-year delta** (``tnv/yoy/yoy.py`` compares current vs prior
  ``anomaly_count``),
* the **portfolio dashboard** rollup (``tnv/dashboard.py`` sums it across sites),
* the **CMMS delivery payload**.

Every inspection delivered before 2026-08-05 was scored without this tier. On a real
block-072 run the tier was **289 of 370 records — 78%** — so counting it would make a
site's first post-monitor inspection show a large YoY increase that reads as *"the
array got much worse"* when nothing changed but the reporting.

So the split is asserted at the source, where all three consumers read it.
"""

import pytest

from tnv.classify import MONITOR_CLASS_SLUG, ClassifiedAnomaly
from tnv.production_loss import LossModel, summarize

MODEL = LossModel(module_w_dc=400, specific_yield_kwh_per_kw=1820,
                  tariff_usd_per_kwh=0.035, performance_ratio=0.83)


def _anom(idx, class_slug, class_name, severity, priority, kw, derate=0.1):
    return ClassifiedAnomaly(
        id=f"a{idx}", lat=32.11, lon=-102.55, delta_t_c=12.0,
        class_slug=class_slug, class_name=class_name, severity=severity,
        confidence=0.9, recommended_action="x", production_derate=derate,
        address="—", priority=priority, kw_affected=kw,
    )


def _monitor(idx):
    return _anom(idx, MONITOR_CLASS_SLUG, "Warm cell below IEC threshold (MONITOR)",
                 "Low", "P3", 0.0, derate=0.0)


def _outage(idx):
    return _anom(idx, "module_outage", "Module outage", "High", "P0", 6.7)


def test_anomaly_count_excludes_the_monitor_tier():
    """The proportions from the real block-072 run: 2 reportable, 5 monitor."""
    s = summarize([_outage(1), _outage(2)] + [_monitor(i) for i in range(5)], MODEL)

    assert s["anomaly_count"] == 2
    assert s["monitor_count"] == 5


def test_a_monitor_only_run_reports_zero_anomalies_not_a_clean_bill():
    """🔴 Both halves matter: the count is 0, AND the operator still learns the warm
    cells exist. Silently reporting 'no anomalies' would hide what was found."""
    # `inspection_complete=True` because this test is about the MONITOR tier,
    # not about head execution. The default is None, which now (correctly)
    # refuses the clean bill -- see tests/test_clean_bill_requires_evidence.py.
    s = summarize([_monitor(i) for i in range(3)], MODEL,
                  inspection_complete=True,
                  # Explicit: this fixture asserts nothing was held back and no
                  # class went unscreened. It was relying on a permissive
                  # default before 2026-09-01, which is exactly the assumption
                  # a clean-bill test should have to state out loud.
                  coverage={'withheld_count': 0, 'not_screened_classes': []})

    assert s["anomaly_count"] == 0
    assert s["monitor_count"] == 3
    assert "No anomalies found" in s["headline"]
    assert "3 sub-threshold warm cells recorded for monitoring" in s["headline"]


def test_headline_states_both_numbers_separately():
    s = summarize([_outage(1)] + [_monitor(i) for i in range(289)], MODEL)

    assert s["headline"].startswith("1 anomalies identified")
    assert "289 sub-threshold warm cells recorded for monitoring" in s["headline"]
    # The count a customer quotes must not be the total.
    assert "370" not in s["headline"] and "290" not in s["headline"]


def test_monitor_contributes_nothing_to_capacity_or_money():
    with_monitor = summarize([_outage(1)] + [_monitor(i) for i in range(50)], MODEL)
    without = summarize([_outage(1)], MODEL)

    assert with_monitor["affected_kw"] == without["affected_kw"]
    assert with_monitor["annual_revenue_loss_usd"] == without["annual_revenue_loss_usd"]
    assert with_monitor["high_severity_count"] == without["high_severity_count"]


def test_a_run_with_no_monitor_items_is_unchanged():
    """Backward compatibility: pre-monitor runs must score exactly as before."""
    s = summarize([_outage(1), _outage(2)], MODEL)

    assert s["anomaly_count"] == 2
    assert s["monitor_count"] == 0
    assert "recorded for monitoring" not in s["headline"]


def test_monitor_still_appears_in_the_by_class_table():
    """Excluded from the COUNT, not from the report — the operator asked to see them,
    and a class that vanishes from the table cannot be clicked into."""
    s = summarize([_outage(1)] + [_monitor(i) for i in range(4)], MODEL)

    slugs = {r["class_slug"]: r for r in s["by_class"]}
    assert MONITOR_CLASS_SLUG in slugs
    assert slugs[MONITOR_CLASS_SLUG]["count"] == 4
    assert slugs[MONITOR_CLASS_SLUG]["priority"] == "P3"


def test_the_yoy_failure_mode_this_prevents():
    """A site re-flown after the tier shipped must not look worse than last year.

    Prior run: 2 real anomalies, scored before the tier existed. Current run: the
    same 2, plus 289 warm cells the detector now reports. The delta YoY reads must
    be 0 — not +289.
    """
    prior = summarize([_outage(1), _outage(2)], MODEL)
    current = summarize([_outage(1), _outage(2)]
                        + [_monitor(i) for i in range(289)], MODEL)

    assert current["anomaly_count"] - prior["anomaly_count"] == 0
