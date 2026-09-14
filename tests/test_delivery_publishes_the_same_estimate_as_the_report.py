"""One quantity, one answer, across every surface that publishes it.

The PDF report has published the MIDPOINT of a count bracket since #821; the
cloud envelope and the CMMS webhook published the FLOOR. Same site, same
findings, ~2.9x apart -- block 072 seg2 shipped $10,268 where the customer's own
report said $29,824. Nothing was wrong in either surface on its own, which is
why it survived: each was internally consistent, and they were never compared.

These are the comparison.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.delivery.cmms import _finding_for_tir
from tnv.delivery.saas import _finding_for_envelope
from tnv.production_loss import (
    backfill_loss_estimates,
    central_finding_estimate,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

#: A bracketed `module_outage` shaped like block 072's LBD 1, whose floor and
#: max are the real recorded values and whose midpoint (832) sits against the
#: only clamp-metered ground truth the platform has: 990 modules, measured 0 A.
BRACKETED = {
    "id": "11111111-1111-1111-1111-111111111111",
    "class_slug": "module_outage",
    "affected_module_count": 62,
    "affected_module_count_max": 1602,
    "kw_affected": 25.11,
    "kw_affected_max": 648.81,
    "annual_loss_usd": 1922.0,
    "annual_loss_usd_max": 49661.0,
}

#: A per-module class: no bracket, so the floor IS the estimate.
UNBRACKETED = {
    "id": "22222222-2222-2222-2222-222222222222",
    "class_slug": "cell_hotspot",
    "kw_affected": 0.405,
    "annual_loss_usd": 31.0,
}


# ---------------------------------------------------------------------------
# The estimate itself
# ---------------------------------------------------------------------------

def test_a_bracketed_finding_publishes_the_midpoint_not_the_floor():
    out = central_finding_estimate(BRACKETED)
    assert out["affected_module_count"] == 832, "midpoint of 62..1602"
    assert out["annual_loss_usd"] > 4 * BRACKETED["annual_loss_usd"], (
        "the whole point is that the floor understates by roughly an order of "
        "magnitude on this class")


def test_the_count_and_its_money_still_agree():
    """The #849 invariant: `kW / count` is the per-module wattage.

    Midpointing the dollars while leaving the count on its floor would rebuild
    exactly the contradiction #849 fixed -- a dead circuit shipped as 25
    modules beside the money for 712. This guard is what makes the two halves
    of the change inseparable.
    """
    before = BRACKETED["kw_affected"] / BRACKETED["affected_module_count"]
    out = central_finding_estimate(BRACKETED)
    after = out["kw_affected"] / out["affected_module_count"]
    assert after == pytest.approx(before, rel=1e-9), (
        f"per-module kW moved {before} -> {after}: the count and its money no "
        "longer describe the same fault")


def test_an_unbracketed_finding_is_returned_untouched():
    out = central_finding_estimate(UNBRACKETED)
    assert out["affected_module_count"] == 1
    assert out["kw_affected"] == UNBRACKETED["kw_affected"]
    assert out["annual_loss_usd"] == UNBRACKETED["annual_loss_usd"]


def test_a_string_scale_class_is_never_scaled():
    """`string_outage` prices at the site's `default_string_size`, NOT at
    `affected_module_count`, so a count ratio has no meaning for it. Applying
    one would multiply a customer-facing dollar figure by a number derived from
    a field the loss was never computed from."""
    a = dict(BRACKETED, class_slug="string_outage")
    out = central_finding_estimate(a)
    assert out["annual_loss_usd"] == a["annual_loss_usd"], "must not be scaled"
    assert out["kw_affected"] == a["kw_affected"]


@pytest.mark.parametrize(
    "broken",
    [
        {"affected_module_count_max": None},          # no bracket at all
        {"affected_module_count_max": 62},            # max == floor
        {"affected_module_count_max": 10},            # max < floor
        {"affected_module_count": None},              # nothing to scale from
        {"affected_module_count": 0},
        {"affected_module_count_max": "not a number"},
    ],
)
def test_it_refuses_to_scale_without_a_genuine_bracket(broken):
    """The failure available here is a SILENT MULTIPLICATION of a dollar figure
    a customer acts on, so every malformed bracket returns the floor."""
    out = central_finding_estimate(dict(BRACKETED, **broken))
    assert out["annual_loss_usd"] == BRACKETED["annual_loss_usd"]
    assert out["kw_affected"] == BRACKETED["kw_affected"]


def test_an_absent_loss_stays_absent():
    """An absent loss is not a loss of zero -- the fabricated-$0 pattern this
    repo has now found six times."""
    out = central_finding_estimate(
        dict(BRACKETED, annual_loss_usd=None, kw_affected=None))
    assert out["annual_loss_usd"] is None
    assert out["kw_affected"] is None
    assert out["affected_module_count"] == 832, "the count is still knowable"


def test_the_count_is_always_a_positive_int():
    """`DetectionFindingIngestItem.affected_module_count` is `int, ge=1`, so a
    float or a 0 here is a 422 from our own API."""
    for a in (BRACKETED, UNBRACKETED, dict(BRACKETED, affected_module_count=0)):
        n = central_finding_estimate(a)["affected_module_count"]
        assert isinstance(n, int) and not isinstance(n, bool)
        assert n >= 1


# ---------------------------------------------------------------------------
# The surfaces agree with each other
# ---------------------------------------------------------------------------

def test_the_cloud_envelope_and_the_cmms_webhook_publish_the_same_dollars():
    """Two delivery channels, one customer, one number."""
    cloud = _finding_for_envelope(BRACKETED, {}, include_thumbnails=False)
    work_order = _finding_for_tir(BRACKETED)
    assert cloud["estimated_annual_loss_usd"] == work_order["annual_loss_usd"]
    assert cloud["estimated_power_loss_kw"] == work_order["kw_affected"]


def test_the_cloud_envelope_agrees_with_the_report_midpoint():
    """THE GUARD THAT WOULD HAVE CAUGHT THE ORIGINAL DRIFT.

    `backfill_loss_estimates` is what the PDF and the customer portal render
    from. The two are allowed to differ by at most ONE module's annual loss:
    the cloud schema requires an INTEGER module count, so the count is rounded
    and the money follows it, while the report averages the dollars directly.
    Measured across every bracketed finding in the repo, the worst difference
    is $13 against figures near $25,800 -- half a module's $31/yr.

    A real regression here is a factor, not a rounding.
    """
    reported = dict(BRACKETED)
    backfill_loss_estimates({}, [reported])
    published = _finding_for_envelope(BRACKETED, {}, include_thumbnails=False)

    per_module = BRACKETED["annual_loss_usd"] / BRACKETED["affected_module_count"]
    assert published["estimated_annual_loss_usd"] == pytest.approx(
        reported["annual_loss_usd_mid"], abs=per_module), (
        "the dashboard and the customer's own PDF disagree by more than the "
        "integer-count rounding can explain")


def test_no_site_on_disk_publishes_below_its_floor():
    """Walk whatever real analysis output this machine has: the published
    estimate must never drop BELOW the floor it replaced. A sign error in the
    scale would surface here as a site that suddenly bills less.

    ⚠⚠ WHAT CI CAN SEE IS NOT WHAT A DEV BOX SEES, AND THE NUMBERS ARE VERY
    DIFFERENT. `sites/` is gitignored (#557) with a handful of fixtures
    re-admitted by exact name, because the rest are real customer directories.
    So this walks **3,390 findings across 9 sites locally and 34 across 2 in
    CI** -- and neither tracked fixture carries a count bracket, so in CI this
    exercises only the NO-OP path.

    That is stated rather than hidden: the first draft of this test asserted
    `checked > 100`, a threshold calibrated on local customer data, and it went
    red in CI for exactly the right reason. The bracketed path is covered by
    the explicit fixtures above, which travel with the test.
    """
    files = sorted(REPO_ROOT.glob("sites/*/analysis/anomalies.json"))
    seen_files = checked = 0
    for path in files:
        anomalies = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(anomalies, list):
            continue
        seen_files += 1
        for a in anomalies:
            if not isinstance(a, dict) or a.get("annual_loss_usd") is None:
                continue
            out = central_finding_estimate(a)
            assert out["annual_loss_usd"] >= a["annual_loss_usd"], (
                f"{path.parent.parent.name}: published estimate fell below the "
                f"floor for finding {a.get('id')}")
            checked += 1

    # The two re-admitted fixtures are tracked, so this floor holds everywhere.
    # It is a guard against the walk silently finding nothing -- not a claim
    # about how much data any given machine has.
    assert seen_files >= 2, (
        f"only {seen_files} anomalies.json found; the tracked fixtures under "
        "sites/ should always be present")
    assert checked >= 30, (
        f"only {checked} findings checked -- the tracked fixtures alone carry "
        "34, so this guard is not seeing them")
