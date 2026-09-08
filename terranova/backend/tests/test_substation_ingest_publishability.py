"""The substation receiver must refuse an unpublishable batch.

⛔ **IT HAD NO GATE AT ALL.** `batch_ingest_substation_defects` applied neither
of ADR-0033's hard gates, and its envelope carried nothing to gate *on* — no
`model_version` on the item, no `publishability` block on the batch. The only
thing keeping `-candidate` substation findings out of the multi-tenant cloud
database was that **no edge code called the endpoint**.

That is an absence of callers, not a control. The first sender anyone wrote
would have inherited an open door, and would have looked correct doing it.

🔴 IT MATTERS MORE HERE THAN ON THE SOLAR PATH. Substation imagery and
detection records are BCSI under NERC CIP-011, and
`compliance/frameworks/data_leakage_prevention.md` classifies BCSI reaching a
cloud sub-service as a **PROHIBITED** channel — not a restricted one.

⚠️ `model_version` and `publishability` are REQUIRED, which is only free
*today*. Adding them as optional would have forced a choice between fail-open
(a `None` publishes) and a second silent state — on the BES path. Because there
is no sender, mandatory breaks no caller.
"""

from uuid import uuid4

import pytest

from app.schemas.defect import (
    SubstationDefectBatchIngest,
    SubstationDefectIngestItem,
)

# ⚠️ Defined in another TEST MODULE, not conftest — importing the fixture
# function is what registers it here (the failure that rejected #816).
from tests.test_substation_defect_endpoints import (  # noqa: F401
    substation_setup,
)


PROD_MV = "substation_thermal-0.3.0-prod"
CANDIDATE_MV = "substation_thermal-0.3.0-candidate"



def _bay(setup) -> str:
    """The bay's real `external_id`, read from the fixture that created it."""
    return setup["bay"].external_id


def _item(bay_external_id, model_version=PROD_MV, **kw):
    base = dict(
        # ⚠️ `str()`: these dicts go out through httpx's `json=`, and a raw
        # UUID is not JSON-serialisable. CI caught it as a TypeError.
        source_detection_id=str(uuid4()),
        # ⚠️ A REAL code from migration 0005. I first invented
        # "bolted_connection" — plausible, and not in the taxonomy — so the
        # positive-control test failed with `inserted: 0`. That is the
        # #816 taxonomy-mismatch class of bug, committed in my own fixture,
        # and it was only visible because this test asserts on `inserted`
        # rather than on the status code.
        defect_type_code="corona_discharge",
        # ⛔ READ FROM THE FIXTURE, NOT INVENTED. `"BAY-01"` was my second
        # made-up identifier in this file (after `"bolted_connection"`) and
        # failed the same way: the positive control came back
        # `inserted: 0` because no Asset carries that external_id. The
        # fixture returns the bay it created; use its id.
        bay_id_text=bay_external_id,
        severity=4,
        nerc_cip_classification="public",
        model_version=model_version,
    )
    base.update(kw)
    return base


def _envelope(items, *, unpublishable=False, reasons=None):
    return {
        "publishability": {
            "unpublishable": unpublishable,
            "unpublishable_reasons": reasons or [],
            "model_versions": sorted({i["model_version"] for i in items}),
        },
        "defects": items,
    }


# --------------------------------------------------------------------------
# The schema now carries what a gate needs
# --------------------------------------------------------------------------

def test_model_version_is_required_on_every_item():
    """Optional would mean a missing value has to mean something. On a BES
    path, neither available meaning is acceptable: fail-open publishes
    unproven findings, fail-closed invents a second silent state."""
    # Pure schema validation — this never reaches the database, so literal
    # placeholders are correct here. Everything that DOES hit the DB reads its
    # identifiers from the fixture; see `_bay()`.
    with pytest.raises(Exception):
        SubstationDefectIngestItem(
            source_detection_id=str(uuid4()), defect_type_code="x",
            bay_id_text="placeholder", severity=3,
            nerc_cip_classification="public",
        )


def test_publishability_is_required_on_the_envelope():
    with pytest.raises(Exception):
        SubstationDefectBatchIngest(defects=[])


# --------------------------------------------------------------------------
# Hard gate 1 — the envelope's own verdict
# --------------------------------------------------------------------------

async def test_an_unpublishable_envelope_is_refused(
    client, substation_setup, admin_headers,
):
    s = substation_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers,
        json=_envelope([_item(_bay(s))], unpublishable=True,
                       reasons=["scaffold extractor_version: 0.1.0"]),
    )
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "UNPUBLISHABLE_BATCH"


# --------------------------------------------------------------------------
# Hard gate 2 — re-derived server-side, never trusting the flag
# --------------------------------------------------------------------------

async def test_a_candidate_model_version_is_refused_even_when_the_flag_says_ok(
    client, substation_setup, admin_headers,
):
    """🔴 THE BELT-AND-SUSPENDERS CASE. A compromised or buggy edge client can
    send `unpublishable: false` beside a `-candidate` model. The receiver
    re-derives the verdict from the payload rather than believing the
    envelope."""
    s = substation_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers,
        json=_envelope([_item(_bay(s), model_version=CANDIDATE_MV)], unpublishable=False),
    )
    assert r.status_code == 422, r.text
    body = r.json()["error"]
    assert body["code"] == "UNPUBLISHABLE_BATCH"
    assert CANDIDATE_MV in str(body["details"])


async def test_one_bad_version_refuses_the_whole_batch(
    client, substation_setup, admin_headers, db,
):
    """⛔ ALL-OR-NOTHING, unlike the per-row error path below it. A partially
    ingested BES batch is worse than none: it publishes some findings while
    reporting success."""
    from sqlalchemy import func, select

    from app.db.models import Defect

    s = substation_setup
    before = (await db.execute(select(func.count(Defect.id)))).scalar_one()
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers,
        json=_envelope([_item(_bay(s)), _item(_bay(s), model_version=CANDIDATE_MV)]),
    )
    assert r.status_code == 422
    after = (await db.execute(select(func.count(Defect.id)))).scalar_one()
    assert after == before, "a refused batch inserted rows anyway"


# --------------------------------------------------------------------------
# The control: a legitimate batch still ingests
# --------------------------------------------------------------------------

async def test_a_prod_batch_still_ingests(
    client, substation_setup, admin_headers,
):
    """⛔ WITHOUT THIS, "refuses everything" would look like a working gate —
    and the endpoint would be dead rather than guarded."""
    s = substation_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=_envelope([_item(_bay(s))]),
    )
    assert r.status_code in (200, 201), r.text
    assert r.json()["inserted"] == 1, r.json()


# --------------------------------------------------------------------------
# The two receivers must share ONE rule
# --------------------------------------------------------------------------

def test_both_receivers_use_the_same_publishability_function():
    """🔑 A second copy of a security check is a second copy that can drift.

    The substation gate calls `_is_publishable_model_version` — the same
    function the solar receiver uses and the same rule `tnv/detect.py`
    mirrors — rather than re-implementing the `-prod` suffix test.
    """
    import inspect

    from app.services import defect_service

    sub = inspect.getsource(defect_service.batch_ingest_substation_defects)
    solar = inspect.getsource(defect_service.batch_ingest_detection_findings)
    assert "_is_publishable_model_version" in sub
    assert "_is_publishable_model_version" in solar
    # Neither may open-code the suffix test beside the shared helper.
    assert '"-prod"' not in sub
    assert "endswith" not in sub


async def test_the_stored_row_records_its_model_version(
    client, substation_setup, admin_headers, db,
):
    """A value READ FOR A GATE AND THEN DISCARDED leaves the row unable to say
    what produced it. This receiver's gate reads `model_version`; the row now
    stores it, verbatim.
    """
    from sqlalchemy import select

    from app.db.models import Defect

    s = substation_setup
    r = await client.post(
        f"/api/v1/inspections/{s['inspection'].id}/substation-defects",
        headers=admin_headers, json=_envelope([_item(_bay(s))]),
    )
    assert r.status_code in (200, 201), r.text
    assert r.json()["inserted"] == 1, r.json()

    row = (await db.execute(select(Defect))).scalars().first()
    assert row is not None
    assert row.model_version == PROD_MV
