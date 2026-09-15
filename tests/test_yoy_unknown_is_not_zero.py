"""A year-over-year comparison against a figure we never computed shows no change.

`p1_recoverable_annual_usd` landed after some inspections were analysed, so a
prior run's `summary.json` may not carry it. `tnv/yoy/yoy.py` read it through
`_float_or_zero`, so the panel compared this year's real number against a
fabricated zero baseline.

Measured on the real block-087 history, `seg2-2026-08-11` vs its true prior
`2026-07-29`, whose figure was never computed:

    Annual loss recoverable ($)   $877    $0    +$877    —

The prior column stated $0 as fact and the delta claimed the entire current
figure as deterioration. All four non-first comparisons available on that
location compare against a prior with no recorded figure.

After: `$877  —  —  —`, plus a footnote saying why.

⚠ THE EXISTING SUITE NEVER CAUGHT THIS. 436 YoY-related tests passed before and
after the fix, because every one of them supplies both sides of the pair. The
fixture, not the assertion, was what was missing -- the fifth time that
generator has produced a defect in this repo.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader

from tnv.yoy.panel import yoy_template_payload
from tnv.yoy.schema import DeltaMetric

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = REPO_ROOT / "templates"

#: Both surfaces render the same panel and must not disagree.
PANEL_TEMPLATES = ("report.html.j2", "customer_portal.html.j2")

DASH = "—"


# ---------------------------------------------------------------------------
# The metric itself
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "current,prior",
    [(877.0, None), (None, 877.0), (None, None)],
)
def test_an_unknown_side_yields_no_delta_and_no_direction(current, prior):
    m = DeltaMetric.from_pair(current, prior)
    assert m.direction == "unknown"
    assert m.delta is None, "a delta against an unknown side is invented"
    assert m.pct_delta is None


def test_the_known_side_is_still_reported():
    """Unknown prior does not erase what we do know about this inspection."""
    m = DeltaMetric.from_pair(877.0, None)
    assert m.current == 877.0
    assert m.prior is None


def test_a_measured_zero_prior_is_not_unknown():
    """⭐ The half that keeps this a fix rather than a different bug.

    A prior inspection that genuinely found nothing has a real $0, and the
    comparison against it is meaningful: the delta is the whole current figure
    and the percentage is undefined, which the template already renders as
    "(vs 0)". Collapsing that into "unknown" would discard a measurement.
    """
    m = DeltaMetric.from_pair(877.0, 0.0)
    assert m.direction == "up"
    assert m.delta == 877.0
    assert m.pct_delta is None, "percent change from zero is undefined, not unknown"


def test_an_ordinary_pair_is_unchanged():
    m = DeltaMetric.from_pair(877.0, 500.0)
    assert (m.delta, m.direction) == (377.0, "up")
    assert m.pct_delta == pytest.approx(75.4)


# ---------------------------------------------------------------------------
# Both rendered surfaces
# ---------------------------------------------------------------------------

def _yoy_table_fragment(template_name: str) -> str:
    """The YoY metric table, lifted out of a template that needs a full site
    context to render whole."""
    src = (TEMPLATES / template_name).read_text(encoding="utf-8")
    marker = "<thead><tr><th>Metric</th>"
    assert marker in src, (
        f"{template_name}: the YoY metric table moved; this guard is no longer "
        "looking at it")
    start = src.index(marker)
    end = src.index("</tbody>", start) + len("</tbody>")
    fragment = src[start:end]
    for row in ("Anomaly count", "Affected capacity", "Annual loss recoverable"):
        assert row in fragment, f"{template_name}: '{row}' row not in fragment"
    return "<table>" + fragment + "</table>"


def _render(template_name: str, payload: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)))
    tmpl = env.from_string(
        "{% set acd = yoy.anomaly_count_delta %}"
        "{% set kwd = yoy.affected_kw_delta %}"
        "{% set lossd = yoy.annual_loss_recoverable_delta %}"
        + _yoy_table_fragment(template_name))
    return tmpl.render(yoy=payload)


def _payload(loss: DeltaMetric) -> dict:
    known = DeltaMetric.from_pair(3.0, 2.0)
    return {
        "anomaly_count_delta": {
            f: getattr(known, f)
            for f in ("current", "prior", "delta", "pct_delta", "direction")},
        "affected_kw_delta": {
            f: getattr(known, f)
            for f in ("current", "prior", "delta", "pct_delta", "direction")},
        "annual_loss_recoverable_delta": {
            f: getattr(loss, f)
            for f in ("current", "prior", "delta", "pct_delta", "direction")},
    }


@pytest.mark.parametrize("template_name", PANEL_TEMPLATES)
def test_an_unknown_prior_renders_a_dash_and_never_a_zero(template_name):
    """⭐ THE GUARD FOR THE ACTUAL CUSTOMER-FACING DEFECT."""
    html = _render(template_name,
                   _payload(DeltaMetric.from_pair(877.0, None)))
    loss_row = [ln for ln in html.splitlines() if "Annual loss recoverable" in ln]
    assert loss_row, "loss row did not render"
    cells = re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)
    text = " ".join(re.sub(r"<[^>]+>", "", c).strip() for c in cells)

    assert "$877" in text, "the known current figure must still be shown"
    assert "$0" not in text, (
        f"{template_name} still prints a fabricated $0 for an uncomputed "
        f"prior: {text}")
    assert DASH in text, "an unknown figure must render as an em dash"


@pytest.mark.parametrize("template_name", PANEL_TEMPLATES)
def test_an_unknown_prior_draws_no_direction_arrow(template_name):
    """A `+` or a direction colour on an unknown comparison is an invented
    claim about which way the site moved."""
    html = _render(template_name,
                   _payload(DeltaMetric.from_pair(877.0, None)))
    row = re.search(
        r"<tr>\s*<td>Annual loss recoverable.*?</tr>", html, re.S)
    assert row, "loss row not found"
    assert "+$" not in row.group(0)
    assert 'class="delta-unknown"' in row.group(0), (
        "the unknown state must reach the markup so it can be styled apart "
        "from up/down/flat")


@pytest.mark.parametrize("template_name", PANEL_TEMPLATES)
def test_a_known_pair_still_renders_its_numbers(template_name):
    """The guard must not have been satisfied by rendering dashes for
    everything."""
    html = _render(template_name,
                   _payload(DeltaMetric.from_pair(877.0, 500.0)))
    cells = re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)
    text = " ".join(re.sub(r"<[^>]+>", "", c).strip() for c in cells)
    assert "$877" in text and "$500" in text
    assert "+$377" in text


def test_the_two_surfaces_render_the_same_panel():
    """`tnv/yoy/panel.py` says these two must not drift. They are separate
    files, so only a test keeps that true."""
    payload = _payload(DeltaMetric.from_pair(877.0, None))
    rendered = []
    for name in PANEL_TEMPLATES:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", _render(name, payload), re.S)
        rendered.append([re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", c)).strip()
                         for c in cells])
    assert rendered[0] == rendered[1], (
        "report and customer portal disagree on the same YoY panel:\n"
        f"  report: {rendered[0]}\n  portal: {rendered[1]}")


# ---------------------------------------------------------------------------
# End to end, on the repo's own history
# ---------------------------------------------------------------------------

def test_the_real_block_087_pair_reports_no_change_rather_than_a_gain():
    """The case this was written for, computed from the site history on disk."""
    from tnv.site_history import list_runs_for_location
    from tnv.yoy.yoy import compute_yoy, load_run_summary

    runs = list_runs_for_location(str(REPO_ROOT), "2w-permian-block-087")
    if len(runs) < 2:
        pytest.skip("block-087 history is not present on this machine")

    current = next(
        (r for r in runs if r.short_id == "permian-block087-seg2-2026-08-11"),
        None)
    if current is None:
        pytest.skip("the seg2 run is not present on this machine")

    priors = [r for r in runs if r.flight_date < current.flight_date]
    if not priors:
        pytest.skip("no strictly-earlier prior run on this machine")

    report = compute_yoy(current, priors)
    prior_run = next(r for r in runs if r.short_id == report.prior_short_id)
    prior_summary = load_run_summary(prior_run.site_dir)
    if prior_summary.get("p1_recoverable_annual_usd") is not None:
        pytest.skip("the prior run now carries a figure; premise gone")

    loss = report.annual_loss_recoverable_delta
    assert loss.current is not None, "premise: the current run IS costed"
    assert loss.prior is None
    assert loss.delta is None, (
        "a gain was reported against a prior figure that was never computed")
    assert loss.direction == "unknown"
