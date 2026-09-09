"""A loss estimate that was never computed must not render as `~$0`.

`round_significant` guarded with ``if not value: return 0.0`` -- which
collapses a genuinely costed $0, a missing field and NaN into one answer. The
report cover reads ``annual_revenue_loss_usd_mid | round_sig``, and that field
landed on 2026-09-08, after every ``summary.json`` in the repo was written. So
the cover of the census report rendered::

    ~$0
    range $9,675-$48,800

a point estimate of zero printed directly above a range that excludes it.

⭐ MEASURED ACROSS THE REPO WHEN THIS WAS WRITTEN:

| file | records carrying a bracket | records carrying a midpoint |
|---|---|---|
| 11 `summary.json` | 4 | **1** (the demo fixture) |
| 9 `anomalies.json` | 20 | **0** |

So it was live on 10 of 11 sites and on all 20 bracketed findings -- the
largest faults in the repo, the only ones wide enough to need a range.

⚠️ THIS IS #819 AND #824 THROUGH A THIRD DOOR, inside the change written to
stop them. The failure path produced the value that means "no loss".

⛔ THREE STATES, AND ONLY THE MIDDLE ONE IS NEW:

* a costed $0    -> `0.0`, a measurement, still renders `$0`
* never computed -> `None`, renders an em dash, never a number
* NaN            -> raises; there is no honest way to display it

🔑 The repair for existing files is `backfill_loss_estimates`, applied at READ
time in both renderers. A one-off migration over `sites/` would have fixed
today's files and left the next stale one to reintroduce the same cover.
"""

import json

import pytest

from tnv.production_loss import (
    backfill_loss_estimates,
    central_estimate,
    round_significant,
)

# ⛔ The fixture lives in that module; importing the NAME is what registers it.
from tests.test_report import synthetic_site  # noqa: F401


# --------------------------------------------------------------------------
# The generator: absence in, absence out
# --------------------------------------------------------------------------

def test_absence_does_not_become_zero():
    """🔴 THE DEFECT, in one line."""
    assert round_significant(None) is None


def test_a_costed_zero_is_still_zero():
    """⛔ THE OVER-CORRECTION GUARD. A site with nothing wrong has a real $0,
    and turning that into an em dash would make a clean inspection look
    unmeasured -- the mistake #819 caught on the dashboard."""
    assert round_significant(0.0) == 0.0
    assert round_significant(0) == 0.0


def test_nan_raises_rather_than_printing():
    """NaN is an arithmetic bug upstream, not an absence. Rounding it to 0.0
    published the bug as a dollar figure."""
    with pytest.raises(ValueError, match="NaN"):
        round_significant(float("nan"))


@pytest.mark.parametrize("value,expected", [
    (9675.0, 9680.0),
    (29230.0, 29200.0),
    (1541.0, 1540.0),
])
def test_real_values_still_round(value, expected):
    """⛔ THE CONTROL. Every assertion above is about edge cases; if the
    arithmetic itself broke, they would all still pass."""
    assert round_significant(value) == expected


# --------------------------------------------------------------------------
# The repair for records written before the field existed
# --------------------------------------------------------------------------

def test_a_pre_change_summary_gains_the_midpoint():
    s = {"annual_revenue_loss_usd": 9675.0,
         "annual_revenue_loss_usd_max": 48785.0,
         "has_loss_range": True,
         "annual_revenue_loss_usd_mid": None}
    backfill_loss_estimates(s)
    assert s["annual_revenue_loss_usd_mid"] == 29230.0


def test_the_backfill_matches_the_writer_exactly():
    """⭐ THE PROPERTY WORTH HAVING. A backfilled record and a freshly written
    one must render identically, or the repair drifts from the thing it
    repairs. Both go through `central_estimate`."""
    low, high = 5392.0, 26702.0
    s = {"annual_revenue_loss_usd": low, "annual_revenue_loss_usd_max": high,
         "has_loss_range": True}
    backfill_loss_estimates(s)
    assert s["annual_revenue_loss_usd_mid"] == round(central_estimate(low, high), 0)


def test_it_never_overwrites_a_real_value():
    s = {"annual_revenue_loss_usd": 100.0, "annual_revenue_loss_usd_max": 900.0,
         "has_loss_range": True, "annual_revenue_loss_usd_mid": 404.0}
    backfill_loss_estimates(s)
    assert s["annual_revenue_loss_usd_mid"] == 404.0


def test_it_is_idempotent():
    s = {"annual_revenue_loss_usd": 100.0, "annual_revenue_loss_usd_max": 900.0,
         "has_loss_range": True}
    backfill_loss_estimates(s)
    once = s["annual_revenue_loss_usd_mid"]
    backfill_loss_estimates(s)
    assert s["annual_revenue_loss_usd_mid"] == once


def test_no_floor_means_no_invented_midpoint():
    """⛔ A summary with no loss figure at all is left alone. Inventing a
    midpoint from nothing is the same bug wearing the fix's clothes."""
    s = {"anomaly_count": 3}
    backfill_loss_estimates(s)
    assert s.get("annual_revenue_loss_usd_mid") is None


def test_a_zero_loss_site_keeps_a_real_zero():
    """Block 087: floor 0, max 0, nothing reportable. That $0 is a measurement
    and must survive as one."""
    s = {"annual_revenue_loss_usd": 0.0, "annual_revenue_loss_usd_max": 0.0,
         "has_loss_range": False}
    backfill_loss_estimates(s)
    assert s["annual_revenue_loss_usd_mid"] == 0.0


def test_unbracketed_findings_get_the_floor_as_the_estimate():
    """No bracket means the count is exact, so floor == estimate. `or None` on
    the max is what stops a stored 0.0 being read as an upper bound BELOW the
    floor."""
    anomalies = [{"annual_loss_usd": 1806.0, "annual_loss_usd_max": 0.0}]
    backfill_loss_estimates({}, anomalies)
    assert anomalies[0]["annual_loss_usd_mid"] == 1806.0


def test_bracketed_findings_are_repaired_too():
    """🔴 20 findings in this repo carry a bracket and no midpoint. They are
    the LARGEST faults on each site -- the ones wide enough to need a range --
    and each rendered `~$0` beside its own range."""
    anomalies = [{"annual_loss_usd": 1806.0, "annual_loss_usd_max": 5469.0}]
    backfill_loss_estimates({}, anomalies)
    assert anomalies[0]["annual_loss_usd_mid"] == 3638.0


# --------------------------------------------------------------------------
# The rendered page -- where the defect was actually visible
# --------------------------------------------------------------------------

def _render_with(site, summary_extra, anomalies=None):
    from tnv.report import render_html

    a = site / "analysis"
    summary = json.loads((a / "summary.json").read_text(encoding="utf-8"))
    summary.update(summary_extra)
    (a / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    if anomalies is not None:
        (a / "anomalies.json").write_text(json.dumps(anomalies),
                                          encoding="utf-8")
    return render_html(site).read_text(encoding="utf-8")


def test_a_pre_change_summary_no_longer_renders_a_zero_cover(synthetic_site):
    """🔴 THE ONE WORTH HAVING. This is the exact file shape sitting in
    `sites/permian-block072-seg2-2026-07-31/` today."""
    body = _render_with(synthetic_site, {
        "annual_revenue_loss_usd": 9675.0,
        "annual_revenue_loss_usd_max": 48785.0,
        "has_loss_range": True,
        "annual_revenue_loss_usd_mid": None,
    })
    assert "~$0<" not in body, (
        "the cover is still printing a fabricated zero point estimate")
    assert "~$29,200" in body, "the midpoint is not on the page"
    assert "$9,680" in body and "$48,800" in body, "the range vanished"


def test_the_kpi_really_goes_through_the_filter(synthetic_site):
    """⛔ THE VACUITY CONTROL. Every assertion above is worthless if the KPI
    does not actually pass through `round_sig` -- it would then be immune to
    the defect and to the fix alike, and this file would be testing nothing.

    Mutating the filter to an identity must change the rendered page.
    """
    import tnv.production_loss as pl

    original = pl.round_significant
    try:
        pl.round_significant = lambda v, sig=3: v
        unrounded = _render_with(synthetic_site, {
            "annual_revenue_loss_usd": 9675.0,
            "annual_revenue_loss_usd_max": 48785.0,
            "has_loss_range": True,
            "annual_revenue_loss_usd_mid": None,
        })
    finally:
        pl.round_significant = original

    assert "~$29,230" in unrounded, (
        "mutating round_sig did not change the KPI, so the KPI is not going "
        "through it and the guards in this file are decorative")


def test_a_summary_with_no_loss_field_renders_a_dash_not_a_zero(synthetic_site):
    """The belt-and-braces path: nothing to backfill from, so the page must
    decline to state a point estimate rather than stating zero."""
    body = _render_with(synthetic_site, {
        "annual_revenue_loss_usd": None,
        "annual_revenue_loss_usd_max": None,
        "has_loss_range": False,
        "annual_revenue_loss_usd_mid": None,
    })
    assert "&mdash;" in body or "—" in body
    assert "~$0" not in body


# --------------------------------------------------------------------------
# One quantity, one number -- across all three surfaces
# --------------------------------------------------------------------------

def test_the_headline_quotes_the_midpoint_not_the_floor():
    """🔴 THREE SURFACES, THREE ANSWERS. The KPI led with the midpoint, the
    `<p class="lead">` seven lines below led with the FLOOR, and the customer
    portal led with the floor again -- all under near-identical labels. On
    block 072 seg2 that put $9,675 and ~$29,200 on one page."""
    from tnv.classify import ClassifiedAnomaly
    from tnv.production_loss import (
        LossModel,
        summarize,
        compute_per_anomaly_loss,
    )

    model = LossModel(module_w_dc=545.0, specific_yield_kwh_per_kw=1820.0,
                      tariff_usd_per_kwh=0.035)
    a = ClassifiedAnomaly(
        id="x", lat=32.1, lon=-102.5, delta_t_c=25.0,
        class_slug="module_outage", class_name="Module outage",
        severity="High", confidence=0.9, recommended_action="x",
        production_derate=1.0, address="—")
    a.affected_module_count = 10
    a.affected_module_count_max = 40
    compute_per_anomaly_loss([a], model)
    summary = summarize([a], model)

    mid = summary["annual_revenue_loss_usd_mid"]
    floor_usd = summary["annual_revenue_loss_usd"]
    assert mid > floor_usd, "fixture does not exercise a bracket"

    headline = summary["headline"]
    assert "~$%s" % format(round_significant(mid), ",.0f") in headline, (
        "the headline sentence does not lead with the same number the KPI "
        "does: %r" % headline)
    assert "loss $%s" % format(floor_usd, ",.0f") not in headline, (
        "the headline still leads with the floor: %r" % headline)


def test_the_headline_and_the_kpi_come_from_one_variable():
    """⛔ They agreed once before and drifted, because each computed its own.
    Recomputation is the mechanism; this pins that it is gone."""
    import inspect

    from tnv import production_loss

    src = inspect.getsource(production_loss.summarize)
    assert '"annual_revenue_loss_usd_mid": total_annual_usd_mid,' in src, (
        "the summary dict recomputes the midpoint instead of reading the "
        "variable the headline uses")


def test_the_portal_states_the_estimate_not_the_bare_floor():
    import pathlib

    tpl = pathlib.Path("templates/customer_portal.html.j2").read_text(
        encoding="utf-8")
    assert "annual_revenue_loss_usd_mid" in tpl, (
        "the portal still leads with the floor under a label reading like an "
        "estimate")


def test_the_portal_renders_in_the_same_environment_as_the_report():
    """🔴 THE PORTAL BUILT ITS OWN JINJA ENVIRONMENT -- with no `round_sig`
    filter. `build_report_env` was extracted because four TEST modules had
    that drift; the same drift was in production, in the artefact `ship()`
    treats as mandatory while the PDF is best-effort."""
    import inspect

    from tnv import customer_portal

    src = inspect.getsource(customer_portal)
    assert "build_report_env(repo_root)" in src
    assert "env = Environment(" not in src, (
        "the portal is constructing a renderer that is not production's")


# --------------------------------------------------------------------------
# Every renderer applies the repair
# --------------------------------------------------------------------------

@pytest.mark.parametrize("module_name", ["tnv.report", "tnv.customer_portal"])
def test_both_renderers_backfill_before_rendering(module_name):
    """⛔ Fixing the writer repaired the NEXT site and none of the existing
    ones. Both artefacts a customer receives are re-rendered from files that
    predate the field."""
    import importlib
    import inspect

    src = inspect.getsource(importlib.import_module(module_name))
    assert "backfill_loss_estimates(" in src


def test_no_site_in_the_repo_renders_a_zero_estimate():
    """⭐ THE MEASUREMENT, KEPT AS A TEST. Reads the real files rather than a
    fixture -- a summary the repair cannot handle shows up here first."""
    import pathlib

    sites = pathlib.Path("sites")
    if not sites.is_dir():
        pytest.skip("no sites/ in this checkout")

    checked = 0
    bad = []
    for sp in sorted(sites.glob("*/analysis/summary.json")):
        s = json.loads(sp.read_text(encoding="utf-8"))
        if s.get("annual_revenue_loss_usd") is None:
            continue
        checked += 1
        ap = sp.parent / "anomalies.json"
        anomalies = (json.loads(ap.read_text(encoding="utf-8"))
                     if ap.is_file() else [])
        backfill_loss_estimates(s, anomalies)
        mid = s.get("annual_revenue_loss_usd_mid")
        if mid is None:
            bad.append((sp.parts[1], "no midpoint after backfill"))
        elif mid == 0 and s["annual_revenue_loss_usd"] > 0:
            bad.append((sp.parts[1], "zero estimate above a non-zero floor"))
    # ⛔ CONTROL, AND ITS LIMIT STATED. `sites/*` is gitignored except for a
    # handful of committed fixtures, because the rest are real customer
    # flights -- so CI sees 4 summaries here and a working checkout sees 11.
    # The threshold is set to what CI can actually see; its only job is to
    # catch the glob silently matching nothing, which would make a green
    # result meaningless. The strong version of this check runs locally.
    assert checked >= 2, (
        "only %d summaries were examined, so a green result here means "
        "almost nothing" % checked)
    assert not bad, bad
