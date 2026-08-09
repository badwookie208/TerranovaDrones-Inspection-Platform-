"""Edge ingest resolves assets in a fixed number of queries, not per finding.

🔴 THE DEFECT. `batch_ingest_detection_findings` looped over every finding and
called `match_defect_to_asset` — TWO spatial queries each (ST_Contains, then
nearest ST_DWithin) — and, for findings carrying an `asset_external_id` instead,
issued its own SELECT per finding. A utility-scale batch of ~40k findings meant
~80k round trips inside a single request.

⚠️ A BATCHED MATCHER ALREADY EXISTED and had existed since the ingestion
pipeline was written — `asset_matcher.match_defects_to_assets_batch`, same
ST_Contains → nearest → None precedence, one query per 1000 points. It was used
by `app/ingestion/pipeline.py` and by nobody else. The slow path was not a
missing capability, it was an unused one.

🔑 WHAT THESE TESTS MEASURE. Two different claims, and they need different
tests:

  - COUNT: the spatial queries no longer scale with the number of findings.
    Asserted by counting statements, because "it feels faster" is not a result
    and a timing assertion would flake.
  - EQUIVALENCE: the batched path returns exactly what the per-finding path
    returned, for contains / nearest / out-of-radius / text-id / miss. A fast
    matcher that maps defects to the WRONG module is far worse than a slow one.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import event, select

from app.db.models import (
    Asset, AssetType, Defect, DefectType, Inspection, Site, VerticalType,
)
from app.db.session import engine

PROD_MV = "hotspot_unet-0.4.0-prod"

# The seeded module sits here; findings reusing it hit ST_Contains.
_LAT = 31.90
_LNG = -102.10


@pytest_asyncio.fixture
async def solar_setup(db, seeded_org):
    org, _admin, _viewer = seeded_org
    dtype = DefectType(
        id=uuid4(), vertical=VerticalType.SOLAR, code="hotspot_multi",
        display_name="Multi-cell hotspot", default_severity=4,
    )
    db.add(dtype)
    await db.flush()

    site = Site(id=uuid4(), organization_id=org.id, name="Sunny",
                vertical=VerticalType.SOLAR)
    db.add(site)
    await db.flush()

    # A real polygon, so ST_Contains has something to contain — a bare POINT
    # can only ever be matched by the nearest-within-radius branch, which would
    # leave the contains precedence untested.
    module = Asset(
        id=uuid4(), site_id=site.id, asset_type=AssetType.MODULE,
        external_id="INV1-CB1-S1-M1", name="M1",
        geometry=(
            "SRID=4326;POLYGON(("
            f"{_LNG - 0.0001} {_LAT - 0.0001}, {_LNG + 0.0001} {_LAT - 0.0001}, "
            f"{_LNG + 0.0001} {_LAT + 0.0001}, {_LNG - 0.0001} {_LAT + 0.0001}, "
            f"{_LNG - 0.0001} {_LAT - 0.0001}))"
        ),
    )
    db.add(module)
    await db.flush()

    inspection = Inspection(id=uuid4(), site_id=site.id,
                            inspection_date=datetime.now(timezone.utc))
    db.add(inspection)
    await db.commit()
    return {"site": site, "module": module, "inspection": inspection}


def _envelope(findings):
    return {
        "schema_version": 1,
        "idempotency_key": f"key-{uuid4()}",
        "generated_at_utc": "2026-07-25T00:00:00Z",
        "publishability": {
            "unpublishable": False,
            "unpublishable_reasons": [],
            "model_versions": [PROD_MV],
        },
        "findings": findings,
    }


def _finding(**over):
    base = {
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hotspot_multi",
        "severity": 4,
        "model_version": PROD_MV,
    }
    base.update(over)
    return base


class _StatementCounter:
    """Counts emitted SQL matching a pattern.

    Hooks the engine rather than timing anything: the claim is "the number of
    spatial queries stopped scaling with the number of findings", and that is
    exactly what this measures. A wall-clock assertion would flake on CI and
    would not distinguish a batched query from a fast machine."""

    def __init__(self, pattern: str):
        self._re = re.compile(pattern, re.I)
        self.matched: list[str] = []

    def __enter__(self):
        event.listen(engine.sync_engine, "before_cursor_execute", self._on)
        return self

    def __exit__(self, *exc):
        event.remove(engine.sync_engine, "before_cursor_execute", self._on)
        return False

    def _on(self, _conn, _cur, statement, *_a, **_kw):
        if self._re.search(statement):
            self.matched.append(statement)

    def __len__(self) -> int:
        return len(self.matched)


async def _ingest(client, headers, inspection_id, findings):
    r = await client.post(
        f"/api/v1/inspections/{inspection_id}/detection-findings",
        headers=headers, json=_envelope(findings),
    )
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# ⭐ COUNT — the queries stopped scaling with the batch                        #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("n_findings", [1, 25])
async def test_spatial_matching_costs_one_query_whatever_the_batch_size(
    client, admin_headers, solar_setup, n_findings
):
    """🔴 THE DEFECT ITSELF. This used to be 2 queries per finding — 50 for the
    25-finding case. Parameterised over two sizes so the assertion is about
    INDEPENDENCE from batch size, not a magic number that happens to hold at
    one size."""
    findings = [
        _finding(location={"lat": _LAT, "lng": _LNG}) for _ in range(n_findings)
    ]
    with _StatementCounter(r"ST_Contains|ST_DWithin") as counter:
        body = await _ingest(
            client, admin_headers, solar_setup["inspection"].id, findings
        )

    assert body["inserted"] == n_findings
    assert len(counter) == 1, (
        f"{n_findings} findings issued {len(counter)} spatial queries; "
        "the batched matcher should issue one per 1000 points"
    )


@pytest.mark.parametrize("n_findings", [1, 25])
async def test_external_id_matching_costs_one_query_too(
    client, admin_headers, solar_setup, n_findings
):
    """The second N+1, which the audit did not name: findings without a
    location resolved their `asset_external_id` one SELECT at a time."""
    findings = [
        _finding(asset_external_id="INV1-CB1-S1-M1") for _ in range(n_findings)
    ]
    with _StatementCounter(r"FROM assets\b(?![\s\S]*ST_)") as counter:
        body = await _ingest(
            client, admin_headers, solar_setup["inspection"].id, findings
        )

    assert body["inserted"] == n_findings
    assert len(counter) == 1, (
        f"{n_findings} findings issued {len(counter)} asset lookups: "
        + "\n".join(counter.matched)
    )


# --------------------------------------------------------------------------- #
# ⭐ EQUIVALENCE — a fast matcher that maps to the WRONG asset is worse        #
# --------------------------------------------------------------------------- #


async def _asset_ids(db, inspection_id) -> list:
    rows = await db.execute(
        select(Defect.source_detection_id, Defect.asset_id)
        .where(Defect.inspection_id == inspection_id)
    )
    return {str(sid): aid for sid, aid in rows.all()}


async def test_contains_nearest_and_miss_all_resolve_as_before(
    client, admin_headers, solar_setup, db
):
    """The three spatial outcomes in one batch, so the precedence is exercised
    together rather than one branch at a time:

      inside the polygon      -> ST_Contains hit
      ~0.55 m outside it      -> nearest, within the 1 m default radius
      ~1.1 km away            -> no match, and NOT an error row

    ⚠️ The offsets are in DEGREES and the radius is in METRES; 0.0001° of
    latitude is ~11.1 m, so the polygon is ~±11 m and "just outside" has to be
    ~0.000005°. My first attempt used 0.00015 thinking it was centimetres — it
    was 5.5 m, five times the radius, and the test failed for a reason that had
    nothing to do with the code under test.
    """
    inside = _finding(location={"lat": _LAT, "lng": _LNG})
    near = _finding(location={"lat": _LAT + 0.000105, "lng": _LNG})
    far = _finding(location={"lat": _LAT + 0.01, "lng": _LNG})

    body = await _ingest(
        client, admin_headers, solar_setup["inspection"].id, [inside, near, far]
    )
    assert body["inserted"] == 3
    assert body["errors"] == [], "an unmatched defect is unmapped, not an error"

    by_sid = await _asset_ids(db, solar_setup["inspection"].id)
    module_id = solar_setup["module"].id
    assert by_sid[inside["source_detection_id"]] == module_id
    assert by_sid[near["source_detection_id"]] == module_id
    assert by_sid[far["source_detection_id"]] is None


async def test_external_id_hit_and_miss_resolve_as_before(
    client, admin_headers, solar_setup, db
):
    hit = _finding(asset_external_id="INV1-CB1-S1-M1")
    miss = _finding(asset_external_id="NO-SUCH-MODULE")

    body = await _ingest(
        client, admin_headers, solar_setup["inspection"].id, [hit, miss]
    )
    assert body["inserted"] == 2
    assert body["errors"] == []

    by_sid = await _asset_ids(db, solar_setup["inspection"].id)
    assert by_sid[hit["source_detection_id"]] == solar_setup["module"].id
    assert by_sid[miss["source_detection_id"]] is None


async def test_a_location_still_wins_over_an_external_id(
    client, admin_headers, solar_setup, db
):
    """⚠️ GUARDS THE PRECEDENCE. The original is `if location ... elif
    external_id`, so a finding carrying BOTH is matched spatially and its
    external id ignored — including when the location matches nothing. Resolving
    both up front makes it easy to accidentally fall back to the text id."""
    both_far = _finding(
        location={"lat": _LAT + 0.01, "lng": _LNG},
        asset_external_id="INV1-CB1-S1-M1",
    )
    body = await _ingest(
        client, admin_headers, solar_setup["inspection"].id, [both_far]
    )
    assert body["inserted"] == 1

    by_sid = await _asset_ids(db, solar_setup["inspection"].id)
    assert by_sid[both_far["source_detection_id"]] is None, (
        "the external id was used as a fallback; the original never did that"
    )


async def test_duplicates_and_unknown_types_still_behave(
    client, admin_headers, solar_setup
):
    """⚠️ Pre-resolving matches every finding, including ones the loop later
    skips. That must not change what the loop decides — the within-batch
    duplicate rule and the error rows are the fiddly parts."""
    sid = str(uuid4())
    dup_a = _finding(source_detection_id=sid, location={"lat": _LAT, "lng": _LNG})
    dup_b = _finding(source_detection_id=sid, location={"lat": _LAT, "lng": _LNG})
    bad = _finding(defect_type_code="not_in_taxonomy",
                   location={"lat": _LAT, "lng": _LNG})

    body = await _ingest(
        client, admin_headers, solar_setup["inspection"].id, [dup_a, dup_b, bad]
    )
    assert body["inserted"] == 1
    assert body["skipped_duplicate"] == 1
    assert len(body["errors"]) == 1
    assert body["errors"][0]["source_detection_id"] == bad["source_detection_id"]


async def test_a_batch_with_no_locations_at_all_issues_no_spatial_query(
    client, admin_headers, solar_setup
):
    """🔑 RECORD THE ZERO. `match_defects_to_assets_batch([])` must not be
    called with an empty point list and must not cost a round trip — otherwise
    "one query per batch" quietly becomes "one query per batch, always"."""
    findings = [_finding(asset_external_id="INV1-CB1-S1-M1") for _ in range(3)]
    with _StatementCounter(r"ST_Contains|ST_DWithin") as counter:
        await _ingest(
            client, admin_headers, solar_setup["inspection"].id, findings
        )
    assert len(counter) == 0, counter.matched


# --------------------------------------------------------------------------- #
# ⭐ ADR-0033 D5 — spatial for solar, TEXT-ID for substation                   #
# --------------------------------------------------------------------------- #


_BAY_LAT = 32.50
_BAY_LNG = -101.50


@pytest_asyncio.fixture
async def substation_setup(db, seeded_org):
    """A substation site whose BAY carries both an external id and geometry —
    so a finding reporting coordinates has something it *could* wrongly match,
    and the test distinguishes "linked by bay id" from "linked by luck"."""
    org, _admin, _viewer = seeded_org
    dtype = DefectType(
        id=uuid4(), vertical=VerticalType.SUBSTATION, code="hot_bushing",
        display_name="Hot bushing", default_severity=4,
    )
    db.add(dtype)
    await db.flush()

    site = Site(id=uuid4(), organization_id=org.id, name="Switchyard",
                vertical=VerticalType.SUBSTATION)
    db.add(site)
    await db.flush()

    bay = Asset(
        id=uuid4(), site_id=site.id, asset_type=AssetType.BAY,
        external_id="BAY-07", name="Bay 07",
        geometry=f"SRID=4326;POINT({_BAY_LNG} {_BAY_LAT})",
    )
    db.add(bay)
    await db.flush()

    inspection = Inspection(id=uuid4(), site_id=site.id,
                            inspection_date=datetime.now(timezone.utc))
    db.add(inspection)
    await db.commit()
    return {"site": site, "bay": bay, "inspection": inspection}


def _sub_finding(**over):
    base = {
        "source_detection_id": str(uuid4()),
        "defect_type_code": "hot_bushing",
        "severity": 4,
        "model_version": PROD_MV,
    }
    base.update(over)
    return base


async def test_a_substation_finding_with_coordinates_still_uses_its_bay_id(
    client, admin_headers, substation_setup, db
):
    """🔴 THE BUG. The arm used to be chosen by whether a location was present,
    and the spatial arm hardcoded `AssetType.MODULE` — which a substation does
    not have. So a finding reporting coordinates matched nothing, and because
    the arms were `if/elif` it never fell through to its `bay_id`. It landed
    UNMAPPED while carrying a perfectly good bay id: the exact field ADR-0033 D5
    says to use for this vertical."""
    f = _sub_finding(
        location={"lat": _BAY_LAT, "lng": _BAY_LNG},
        asset_external_id="BAY-07",
    )
    body = await _ingest(
        client, admin_headers, substation_setup["inspection"].id, [f]
    )
    assert body["inserted"] == 1

    by_sid = await _asset_ids(db, substation_setup["inspection"].id)
    assert by_sid[f["source_detection_id"]] == substation_setup["bay"].id, (
        "the substation finding is unmapped despite carrying its bay id"
    )


async def test_a_substation_finding_runs_no_spatial_query_at_all(
    client, admin_headers, substation_setup
):
    """🔑 D5 is a strategy choice, not a fallback chain. Spatial matching is not
    merely useless on a substation — it must not be attempted, or the batch pays
    for a query whose answer is discarded."""
    findings = [
        _sub_finding(location={"lat": _BAY_LAT, "lng": _BAY_LNG},
                     asset_external_id="BAY-07")
        for _ in range(5)
    ]
    with _StatementCounter(r"ST_Contains|ST_DWithin") as counter:
        await _ingest(
            client, admin_headers, substation_setup["inspection"].id, findings
        )
    assert len(counter) == 0, counter.matched


async def test_a_substation_bay_id_that_matches_nothing_is_unmapped(
    client, admin_headers, substation_setup, db
):
    """Guards the guard: the fix must link a REAL bay id, not link everything."""
    f = _sub_finding(
        location={"lat": _BAY_LAT, "lng": _BAY_LNG},
        asset_external_id="BAY-99",
    )
    body = await _ingest(
        client, admin_headers, substation_setup["inspection"].id, [f]
    )
    assert body["inserted"] == 1
    assert body["errors"] == []

    by_sid = await _asset_ids(db, substation_setup["inspection"].id)
    assert by_sid[f["source_detection_id"]] is None


async def test_a_substation_finding_with_no_bay_id_is_unmapped(
    client, admin_headers, substation_setup, db
):
    """⚠️ NO REGRESSION FOR THE CASE THAT ALREADY WORKED. Coordinates alone,
    no bay id: unmapped before the fix (MODULE match found nothing) and unmapped
    after (D5 does not consult geometry on this vertical). Same outcome, and
    this records that it is intended rather than incidental."""
    f = _sub_finding(location={"lat": _BAY_LAT, "lng": _BAY_LNG})
    body = await _ingest(
        client, admin_headers, substation_setup["inspection"].id, [f]
    )
    assert body["inserted"] == 1

    by_sid = await _asset_ids(db, substation_setup["inspection"].id)
    assert by_sid[f["source_detection_id"]] is None


# --------------------------------------------------------------------------- #
# The edge's claimed asset id is KEPT, so an unmapped defect is diagnosable    #
# --------------------------------------------------------------------------- #


async def _rows(db, inspection_id):
    r = await db.execute(
        select(Defect.source_detection_id, Defect.asset_id,
               Defect.asset_external_id)
        .where(Defect.inspection_id == inspection_id)
    )
    return {str(sid): (aid, ext) for sid, aid, ext in r.all()}


async def test_the_claimed_bay_id_is_kept_even_when_it_resolves(
    client, admin_headers, substation_setup, db
):
    f = _sub_finding(asset_external_id="BAY-07")
    await _ingest(client, admin_headers, substation_setup["inspection"].id, [f])

    asset_id, ext = (await _rows(db, substation_setup["inspection"].id))[
        f["source_detection_id"]
    ]
    assert asset_id == substation_setup["bay"].id
    assert ext == "BAY-07"


async def test_an_unmatched_bay_id_is_kept_so_the_gap_is_visible(
    client, admin_headers, substation_setup, db
):
    """🔴 THE WHOLE POINT. Before this, `asset_id = NULL` was all you got, and
    "the edge named a bay we do not have" looked exactly like "the edge named
    none". #588 hid inside that ambiguity, and it made a backfill impossible —
    the bay id was consumed and discarded, so there was nothing left to repair
    from."""
    f = _sub_finding(asset_external_id="BAY-99")
    await _ingest(client, admin_headers, substation_setup["inspection"].id, [f])

    asset_id, ext = (await _rows(db, substation_setup["inspection"].id))[
        f["source_detection_id"]
    ]
    assert asset_id is None
    assert ext == "BAY-99", (
        "the claimed bay id was discarded; an unmapped defect is undiagnosable "
        "again and a future backfill is impossible"
    )


async def test_naming_nothing_stays_distinguishable_from_naming_a_miss(
    client, admin_headers, substation_setup, db
):
    """⚠️ RECORD THE NULL. The column only earns its keep if "never named one"
    stays NULL — backfilling an empty string would collapse the two cases right
    back together, which is the confusion the column exists to end."""
    f = _sub_finding(location={"lat": _BAY_LAT, "lng": _BAY_LNG})
    await _ingest(client, admin_headers, substation_setup["inspection"].id, [f])

    asset_id, ext = (await _rows(db, substation_setup["inspection"].id))[
        f["source_detection_id"]
    ]
    assert asset_id is None
    assert ext is None


async def test_the_solar_module_external_id_is_kept_too(
    client, admin_headers, solar_setup, db
):
    """Not substation-specific: the solar path stores what it was given as
    well, so the same diagnosis works on either vertical."""
    hit = _finding(asset_external_id="INV1-CB1-S1-M1")
    miss = _finding(asset_external_id="NO-SUCH-MODULE")
    await _ingest(client, admin_headers, solar_setup["inspection"].id,
                  [hit, miss])

    rows = await _rows(db, solar_setup["inspection"].id)
    assert rows[hit["source_detection_id"]] == (
        solar_setup["module"].id, "INV1-CB1-S1-M1"
    )
    assert rows[miss["source_detection_id"]] == (None, "NO-SUCH-MODULE")
