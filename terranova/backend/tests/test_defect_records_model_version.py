"""An ingested finding must record what produced it.

`batch_ingest_detection_findings` reads each finding's `model_version`, runs it
through `_is_publishable_model_version` to decide whether the batch may be
stored, and then **never passed it to the `Defect(...)` constructor**. The
column did not exist.

🔴 So for every finding already in the database — every census finding ever
ingested — the question *"which model produced this?"* had no answer. The gate
that admitted it was enforced and then forgotten.

⚠️ The column is NULL on every pre-existing row, deliberately: the value was
never stored anywhere, so there is nothing to backfill from. A server default
would invent provenance for findings whose provenance is genuinely unknown, and
a reader could not tell an invented value from a recorded one — which is the
failure this column exists to end.
"""

from uuid import uuid4

import pytest

from sqlalchemy import select

from app.db.models import Defect

# ⚠️ Defined in another TEST MODULE, not conftest — importing the fixture
# function is what registers it (the failure that rejected #816).
from tests.test_detection_findings_ingest import (  # noqa: F401
    PROD_MV,
    _MODULE_LAT,
    _MODULE_LNG,
    _envelope,
    solar_setup,
)


async def _ingest(client, headers, inspection_id, **overrides):
    item = {
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hotspot_multi",
        "severity": 4,
        "model_version": PROD_MV,
        "location": {"lat": _MODULE_LAT, "lng": _MODULE_LNG},
        "delta_temp_c": 18.4,
        "affected_module_count": 1,
        "confidence": 0.91,
    }
    item.update(overrides)
    r = await client.post(
        f"/api/v1/inspections/{inspection_id}/detection-findings",
        headers=headers, json=_envelope([item]),
    )
    assert r.status_code == 201, r.text
    # ⚠️ Assert on `inserted`, not the status code: an unknown defect_type_code
    # is a per-row error and the endpoint returns 201 with nothing stored.
    assert r.json()["inserted"] == 1, r.json()
    return item


async def test_the_model_version_is_stored(client, solar_setup, admin_headers, db):
    """🔴 THE DEFECT. It was read for the gate and dropped."""
    s = solar_setup
    await _ingest(client, admin_headers, s["inspection"].id)

    row = (await db.execute(select(Defect))).scalars().first()
    assert row is not None
    assert row.model_version == PROD_MV


async def test_it_is_stored_verbatim(client, solar_setup, admin_headers, db):
    """⛔ NOT normalised, not shortened, `-prod` not stripped for display.

    A real `model_version` is a `+`-joined composite of several components,
    each carrying its own stage. Storing a tidied form would discard exactly
    the part the publishability gate reasons about.
    """
    s = solar_setup
    composite = "hotspot_unet-0.4.0-prod+segment:module_segmenter-0.2.0-prod"
    await _ingest(client, admin_headers, s["inspection"].id,
                  model_version=composite)

    row = (await db.execute(select(Defect))).scalars().first()
    assert row.model_version == composite


async def test_a_pre_existing_row_reads_null_not_a_default(
    client, solar_setup, admin_headers, db,
):
    """⛔ THE CONTROL ON THE MIGRATION. A row created without going through
    ingest must read NULL, so "unknown provenance" stays distinguishable from
    "recorded provenance". A server default would make every historical row
    claim a model it was never checked against.
    """
    from app.db.models import DefectStatus

    s = solar_setup
    d = Defect(
        inspection_id=s["inspection"].id,
        defect_type_id=s["type_id_by_code"]["hotspot_multi"],
        severity=3, status=DefectStatus.NEW,
        source_detection_id=uuid4(),
    )
    db.add(d)
    await db.commit()

    row = (await db.execute(
        select(Defect).where(Defect.id == d.id))).scalars().one()
    assert row.model_version is None


@pytest.mark.parametrize("field", ["model_version"])
def test_the_column_exists_on_the_model(field):
    """Cheap and it runs without a database: catches the model and the
    migration drifting apart, which this repo has had before (#579, 34 ways)."""
    assert field in Defect.__table__.columns
