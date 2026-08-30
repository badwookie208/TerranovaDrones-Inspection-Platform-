"""The customer portal obeys the same two gates every other artefact obeys.

🔴 WHY. `analysis/anomalies.json` has four consumers. Three filtered withheld
findings — `tnv.report` (:664), the punch-list exports, and the YoY panel, the
last one added after the Trend page listed the exact three classes page 2 had
just said it does not report. The portal was the fourth and had no filter.

And `tnv.report` already routes an unpublishable run to
`deliverable_unpublishable/`, with a comment explaining that writing to
`deliverable/` unconditionally left "the PDF sitting in deliverable/ looking
ready to send". The portal did exactly that.

⚠️ The portal is the artefact that matters most: `tnv/delivery/ship.py` REQUIRES
the portal HTML and treats the PDF as best-effort. The fix had been applied to
the optional file and not the mandatory one.

Measured on block 087: the portal would have embedded all 5,837 records — 4,286
of them monitor-tier — in a page whose headline card, read from the same
summary.json, says "3 anomalies identified".
"""
from __future__ import annotations

import inspect

from tnv import customer_portal


def test_the_portal_filters_withheld_findings():
    src = inspect.getsource(customer_portal.render_portal)
    assert 'a.get("withheld_from_deliverable")' in src, (
        "the portal embeds every anomaly, including the ones the report says "
        "it does not report")


def test_the_portal_routes_an_unpublishable_run_to_quarantine():
    src = inspect.getsource(customer_portal.render_portal)
    assert "_read_publishability" in src, (
        "the portal decides its own output directory without consulting the "
        "publishability gate")
    assert "deliverable_unpublishable" in src


def test_the_portal_reuses_the_gate_rather_than_re_reading_it():
    """Two code paths deciding this independently is what produced the split in
    the first place; tnv.report's own comment says so."""
    src = inspect.getsource(customer_portal.render_portal)
    assert "from tnv.analyze import _read_publishability" in src


def test_every_module_that_READS_anomalies_json_filters_it():
    """⭐ The generalisable guard, and it found a second leak.

    Aimed at modules that read the FILE, not everything that handles anomalies:
    `tnv.punchlist` takes a pre-filtered `list[ClassifiedAnomaly]` from
    `tnv.analyze` and never opens the JSON, so requiring the flag there would be
    testing the wrong thing.

    Written first as "every consumer", which failed on punchlist for that
    reason — and re-aiming it at readers surfaced `tnv.delivery.ship`, whose
    CMMS webhook posts anomalies into the customer's maintenance system and had
    no filter at all.
    """
    from tnv import report, customer_portal as cp
    from tnv.delivery import ship
    from tnv.yoy import yoy

    for mod in (report, cp, ship, yoy):
        src = inspect.getsource(mod)
        assert "withheld_from_deliverable" in src, (
            f"{mod.__name__} reads anomalies.json and never mentions the "
            f"withheld flag — either it filters, or it has the portal's bug")


def test_the_cmms_webhook_does_not_post_withheld_findings():
    """It is an OUTBOUND push -- a work order per anomaly, not a file on disk."""
    from tnv.delivery import ship

    src = inspect.getsource(ship._load_cmms_anomalies)
    assert 'a.get("withheld_from_deliverable")' in src


# --------------------------------------------------------------------------
# the CMMS webhook is gated, not just filtered (owner decision 2026-08-30)
# --------------------------------------------------------------------------
def test_the_cmms_webhook_refuses_an_unpublishable_run():
    """⭐ It RAISES rather than skipping, and that is the point.

    `_publish_to_cloud` skips softly because it is best-effort and runs
    alongside the primary channel. `cmms_webhook` IS the primary channel — a
    customer-chosen path that must succeed for `ship()` to report success — so
    a silent skip would return success having delivered nothing.
    """
    from tnv.delivery import ship

    src = inspect.getsource(ship.ship)
    assert '_ds.get("unpublishable")' in src, (
        "the CMMS webhook posts work orders into the customer's maintenance "
        "system with no publishability check")
    assert "raise ValueError(" in src.split('elif channel == "cmms_webhook"')[1][:2000], (
        "the gate skips instead of refusing — ship() would report success "
        "having delivered nothing")


def test_the_refusal_names_why_the_run_was_unpublishable():
    """An operator hitting this needs the reasons, not just the refusal."""
    from tnv.delivery import ship

    src = inspect.getsource(ship.ship)
    assert "unpublishable_reasons" in src


def test_the_cloud_publish_still_SKIPS_rather_than_raising():
    """The two paths must not converge: a dashboard-sync failure must never
    block the customer's primary delivery."""
    from tnv.delivery import ship

    src = inspect.getsource(ship._publish_findings_to_cloud)
    assert 'return None, "unpublishable"' in src
