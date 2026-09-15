"""A figure that was never computed must not be published as zero.

`p1_recoverable_annual_usd` landed after some inspections were analysed, so
`summary.json` on disk carries it for some sites and not others. Every reader
coerced the absence to `0.0`:

* `tnv/delivery/cmms.py` shipped `p1_recoverable_annual_usd: 0.0` on a work-order
  envelope beside `anomaly_count: 16, high_severity_count: 7` -- and that field
  is what a CMMS uses to decide whether a work order is worth raising;
* `tnv/ai/tools/dashboard.py` reported **$1,760 recoverable across acme-energy's
  fleet** when 2 of its 3 ANALYSED sites were simply unknown, and fed that to an
  LLM answering ROI questions.

Three states, and the ROW COUNT is what separates them:

=========================  ==========================  ====================
state                      example (real, in repo)     published as
=========================  ==========================  ====================
measured, and it is zero   permian-block087 2026-08-11 ``0.0``
                           (0 anomalies)
never computed             acme crescent-1             ``None``
                           (16 anomalies, 7 high)
measured, non-zero         permian-demo-block-a        ``1552.0``
=========================  ==========================  ====================

⛔ KNOWN GAP, NOT COVERED HERE. `tnv/yoy/yoy.py` reads the same field through
its own `_float_or_zero` on BOTH the current and prior summary, so a comparison
against a site that lacks it still reports a delta against a fabricated zero --
block085 as prior would read "recoverable loss down $3,918, -100%", the
failure direction that means "fine". Fixing that needs a genuine UNKNOWN state
in `DeltaMetric` plus both report templates, so it is a separate change rather
than a silent half-fix here.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.ai.tools.dashboard import compute_rollup_tool
from tnv.delivery.cmms import build_tir_payload

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Money and capacity fields in the TIR summary whose absence differs from zero.
NULLABLE_SUMMARY_FIELDS = (
    "affected_kw",
    "p1_recoverable_annual_usd",
    "annual_revenue_loss_usd",
)


def _tir(summary: dict, anomalies: list | None = None) -> dict:
    return build_tir_payload(
        {"site": {}},
        summary,
        anomalies or [],
        idempotency_key="k-1",
        shipped_at_utc="2026-09-14T00:00:00Z",
    )


# ---------------------------------------------------------------------------
# The CMMS work-order envelope
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("field", NULLABLE_SUMMARY_FIELDS)
def test_an_absent_summary_figure_ships_as_null(field):
    """The whole envelope minus one field: that field must be null, not 0.0."""
    full = {
        "anomaly_count": 16,
        "high_severity_count": 7,
        "affected_kw": 16.9,
        "p1_recoverable_annual_usd": 1552.0,
        "annual_revenue_loss_usd": 1599.0,
    }
    without = {k: v for k, v in full.items() if k != field}
    assert _tir(without)["summary"][field] is None, (
        f"{field} was never computed and shipped as a number")


@pytest.mark.parametrize("field", NULLABLE_SUMMARY_FIELDS)
def test_a_measured_zero_still_ships_as_zero(field):
    """⭐ The half that makes this a fix and not a different bug.

    A site with no findings really does have $0 of recoverable loss. If the
    repair turned every zero into null, it would destroy a measurement to
    avoid inventing one.
    """
    measured_zero = {
        "anomaly_count": 0,
        "high_severity_count": 0,
        "affected_kw": 0.0,
        "p1_recoverable_annual_usd": 0.0,
        "annual_revenue_loss_usd": 0.0,
    }
    assert _tir(measured_zero)["summary"][field] == 0.0


def test_a_finding_with_no_costed_loss_ships_null_not_zero():
    anomaly = {
        "id": "a-1",
        "class_slug": "cell_hotspot",
        "cluster_id": "a-1",
        "kw_affected": None,
        "annual_loss_usd": None,
    }
    finding = _tir({}, [anomaly])["findings"][0]
    assert finding["annual_loss_usd"] is None
    assert finding["kw_affected"] is None


def test_the_two_real_sites_that_carried_this_defect():
    """Not a synthetic fixture: these two inspections are in the repo, were
    analysed before the field existed, and are why this was worth fixing."""
    for name in ("acme-energy-crescent-1-2025-11-30",
                 "acme-energy-mojave-3-2024-10-15"):
        path = REPO_ROOT / "sites" / name / "analysis" / "summary.json"
        if not path.is_file():
            pytest.skip(f"{name} is not present on this machine")
        summary = json.loads(path.read_text(encoding="utf-8"))
        published = _tir(summary)["summary"]
        assert published["anomaly_count"] > 0, "premise: this site has findings"
        assert published["p1_recoverable_annual_usd"] is None, (
            f"{name} has {published['anomaly_count']} anomalies and no costed "
            "recoverable loss; publishing a number there is a fabrication")


# ---------------------------------------------------------------------------
# The fleet rollup the assistant reads
# ---------------------------------------------------------------------------

def _summary_on_disk(short_id: str) -> dict | None:
    """The site's own summary.json -- the GROUND TRUTH these tests compare to.

    ⛔ THE ROLLUP'S OUTPUT IS NOT EVIDENCE ABOUT THE ROLLUP. The first draft of
    the two tests below asserted `sites_missing == len(sites where value is
    None)` and `total == sum(non-None values)`. Both hold trivially when the
    code fabricates zeros -- nothing is None, so both sides move together and
    the assertions pass. Reverting the fix left all twelve tests green. A
    guard has to be anchored to something the bug cannot move.
    """
    for path in REPO_ROOT.glob("sites/*/analysis/summary.json"):
        if path.parent.parent.name == short_id:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
    return None


def test_a_site_whose_file_lacks_the_figure_is_reported_as_unknown():
    """Anchored to summary.json, not to the rollup's own output."""
    rollup = compute_rollup_tool(str(REPO_ROOT), customer_slug="acme-energy")
    if rollup["site_count"] == 0:
        pytest.skip("acme-energy fixtures are not present on this machine")

    compared = 0
    for site in rollup["sites"]:
        summary = _summary_on_disk(site["short_id"])
        if summary is None:
            continue
        compared += 1
        on_disk = summary.get("p1_recoverable_annual_usd")
        if on_disk is None:
            assert site["p1_recoverable_annual_usd"] is None, (
                f"{site['short_id']}: summary.json has no recoverable figure, "
                f"but the rollup reports {site['p1_recoverable_annual_usd']}")
        else:
            assert site["p1_recoverable_annual_usd"] == on_disk

    assert compared >= 2, (
        f"only {compared} sites compared against their summary.json -- this "
        "guard is not reaching the fixtures")


def test_the_rollup_reports_how_many_sites_it_could_not_cost():
    """⭐ WITHOUT THIS THE TOTAL IS UNREADABLE.

    The total is a sum over the sites that HAVE the figure, so it means
    something different when nothing is missing than when most of the fleet is.
    A bare total cannot express that, which is how the fabricated zero stayed
    invisible: it made every fleet look fully costed.

    Counted from the FILES, so fabricating zeros cannot satisfy it.
    """
    rollup = compute_rollup_tool(str(REPO_ROOT), customer_slug="acme-energy")
    if rollup["site_count"] == 0:
        pytest.skip("acme-energy fixtures are not present on this machine")

    # ⚠ TWO KINDS OF MISSING, AND BOTH COUNT. A site can lack the figure
    # because it was analysed before the field existed (crescent-1, mojave-3 --
    # summary.json present, key absent) or because it was never analysed at all
    # (no summary.json). The rollup reports "sites I have no figure for", which
    # is both; an earlier draft of this test counted only the first and
    # asserted 4 == 2.
    expected = 0
    for site in rollup["sites"]:
        summary = _summary_on_disk(site["short_id"])
        if summary is None or summary.get("p1_recoverable_annual_usd") is None:
            expected += 1

    assert expected > 0, (
        "premise gone: no acme-energy fixture is missing the figure any more, "
        "so this test no longer exercises the defect it was written for")
    assert rollup["sites_missing_p1_recoverable"] == expected


def test_the_rollup_total_never_counts_an_unknown_as_zero():
    """The total must equal the sum of the figures PRESENT ON DISK.

    ⚠ Subtotals carry this trap in the OPPOSITE direction from point values: a
    bare `sum()` over a column containing None RAISES rather than fabricating.
    Both failure modes are wrong; this pins the arithmetic either way.
    """
    rollup = compute_rollup_tool(str(REPO_ROOT), customer_slug="acme-energy")
    if rollup["site_count"] == 0:
        pytest.skip("acme-energy fixtures are not present on this machine")

    from_disk = []
    for site in rollup["sites"]:
        summary = _summary_on_disk(site["short_id"])
        if summary is not None:
            value = summary.get("p1_recoverable_annual_usd")
            if value is not None:
                from_disk.append(value)

    assert rollup["total_p1_recoverable_annual_usd"] == pytest.approx(
        round(sum(from_disk), 2))


def test_the_missing_count_travels_with_the_total_into_the_audit_event():
    """The audit summary is what the model and the audit log actually see. A
    total that sheds its caveat one layer down is the same defect again."""
    from tnv.ai.tools.dashboard import _summarise_rollup

    event = _summarise_rollup(
        compute_rollup_tool(str(REPO_ROOT), customer_slug="acme-energy"))
    assert "sites_missing_p1_recoverable" in event


def test_no_site_reports_a_costed_zero_while_carrying_findings():
    """Sweep every site on this machine for the contradiction itself: a
    published $0 of recoverable loss sitting beside findings.

    ⚠ `sites/` is gitignored (#557) with only a couple of fixtures re-admitted
    by name, so this sees far fewer sites in CI than on a dev box. The assert
    below is a floor against the sweep silently finding nothing, not a claim
    about how much data any machine has.
    """
    checked = 0
    for path in sorted(REPO_ROOT.glob("sites/*/analysis/summary.json")):
        summary = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(summary, dict):
            continue
        published = _tir(summary)["summary"]
        checked += 1
        if published["anomaly_count"] > 0:
            assert published["p1_recoverable_annual_usd"] != 0.0 or (
                summary.get("p1_recoverable_annual_usd") == 0.0), (
                f"{path.parent.parent.name}: publishes $0 recoverable beside "
                f"{published['anomaly_count']} anomalies without a measured 0")
    assert checked >= 2, (
        f"only {checked} summaries swept -- the tracked fixtures should always "
        "be present")
