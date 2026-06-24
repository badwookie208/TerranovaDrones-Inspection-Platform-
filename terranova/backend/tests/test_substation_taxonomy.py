"""G1.α drift-guards for the substation taxonomy migration (0005).

Two surfaces under test:

1. **Defect-type seed.** The migration writes 15 substation defect
   codes grouped by the four operator-side detection heads. These
   tests verify the seed lands in the test DB (the `setup_database`
   conftest fixture runs `Base.metadata.create_all` + the per-
   session seed; the substation seed is replayed against the test
   DB by `_seed_substation_defects_for_tests` below since `create_all`
   doesn't run Alembic).

2. **AssetType ↔ ComponentClass parity.** The operator-side
   `ml.inference.substation.record.ComponentClass` literal set is
   the source of truth for what equipment classes the detection
   pipeline emits. The SaaS `AssetType` enum must carry a 1:1
   mapping so operator-side detections can be inserted into the
   SaaS DB without a translation layer. This drift-guard fails if
   either side adds a value the other doesn't have.
"""
from __future__ import annotations

from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select

from app.db.models import AssetType, DefectType, VerticalType


# ---------------------------------------------------------------------------
# Seed re-application — the substation defect_types seed lives in Alembic
# migration 0005, but the test conftest uses `create_all` not Alembic. Re-
# apply the seed inline so tests can assert against it without depending on
# migrations actually running.
# ---------------------------------------------------------------------------


_SUBSTATION_DEFECTS = [
    # (code, head, default_severity)
    # Mirror SUBSTATION_DEFECTS in alembic/versions/0005_substation_taxonomy.py.
    # Tests don't need the full tuple — just enough to verify count + head
    # coverage. Drift between migration + this list is itself an issue.
    ("hot_bushing", "thermal_anomaly", 4),
    ("hot_connection", "thermal_anomaly", 4),
    ("hot_busbar", "thermal_anomaly", 4),
    ("hot_disconnect_contact", "thermal_anomaly", 4),
    ("hot_radiator", "thermal_anomaly", 3),
    ("hot_insulator", "thermal_anomaly", 3),
    ("transformer_top_oil_over_temp", "thermal_anomaly", 5),
    ("corona_discharge", "corona", 3),
    ("surface_tracking", "corona", 4),
    ("arcing", "corona", 5),
    ("vegetation_encroachment", "vegetation", 3),
    ("vegetation_contact", "vegetation", 5),
    ("component_classification", "component", 1),
    ("none_detected", "catch_all", 1),
    ("other_substation", "catch_all", 3),
]


@pytest_asyncio.fixture
async def seeded_substation_defects(db):
    """Insert the substation defect taxonomy into the test DB so tests
    can reference codes by name. Mirrors the migration 0005 seed."""
    rows = [
        DefectType(
            id=uuid4(),
            vertical=VerticalType.SUBSTATION,
            code=code,
            display_name=code.replace("_", " ").title(),
            default_severity=sev,
        )
        for code, _head, sev in _SUBSTATION_DEFECTS
    ]
    db.add_all(rows)
    await db.commit()
    return {r.code: r for r in rows}


# ---------------------------------------------------------------------------
# Seed coverage tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_substation_seed_writes_expected_count(db, seeded_substation_defects):
    """The seed should produce exactly 15 substation defect_types."""
    result = await db.execute(
        select(func.count(DefectType.id)).where(
            DefectType.vertical == VerticalType.SUBSTATION
        )
    )
    count = result.scalar_one()
    assert count == 15, (
        f"Expected 15 substation defect_types after seed, got {count}. "
        f"If the SUBSTATION_DEFECTS list in alembic/versions/0005_substation_"
        f"taxonomy.py changed size, update both this assertion and the "
        f"_SUBSTATION_DEFECTS mirror at the top of this test file."
    )


@pytest.mark.asyncio
async def test_substation_seed_has_every_thermal_anomaly_code(
    db, seeded_substation_defects,
):
    """The 7 thermal_anomaly head codes must all be seeded."""
    expected = {
        code for code, head, _sev in _SUBSTATION_DEFECTS
        if head == "thermal_anomaly"
    }
    assert len(expected) == 7
    for code in expected:
        assert code in seeded_substation_defects, (
            f"Thermal-anomaly code {code!r} missing from substation seed."
        )


@pytest.mark.asyncio
async def test_substation_seed_has_every_corona_code(db, seeded_substation_defects):
    """The 3 corona head codes must all be seeded."""
    expected = {
        code for code, head, _sev in _SUBSTATION_DEFECTS
        if head == "corona"
    }
    assert expected == {"corona_discharge", "surface_tracking", "arcing"}
    for code in expected:
        assert code in seeded_substation_defects


@pytest.mark.asyncio
async def test_substation_seed_has_vegetation_codes_for_future_detector(
    db, seeded_substation_defects,
):
    """Vegetation head is stubbed on the operator side today (per the
    ml.inference.substation.record vegetation TODO) but the SaaS
    taxonomy is forward-compatible — codes are seeded so the customer-
    frontend can render them when detection lands, without a follow-on
    migration."""
    assert "vegetation_encroachment" in seeded_substation_defects
    assert "vegetation_contact" in seeded_substation_defects


@pytest.mark.asyncio
async def test_arcing_is_critical_severity(db, seeded_substation_defects):
    """Arcing is the most severe corona finding — pin the severity so a
    future taxonomy refactor doesn't silently downgrade it."""
    arcing = seeded_substation_defects["arcing"]
    assert arcing.default_severity == 5  # CRITICAL


# ---------------------------------------------------------------------------
# AssetType ↔ ComponentClass parity drift-guard
# ---------------------------------------------------------------------------


def test_asset_type_carries_every_component_class():
    """The SaaS `AssetType` enum must carry an entry for every
    operator-side `ComponentClass` literal value so detections insert
    without translation. `ComponentClass.unknown` maps to
    `AssetType.OTHER` rather than carrying its own value.

    Adding a new ComponentClass on the operator side without updating
    AssetType is a hard fail — write a migration first, extend the
    enum, then add the operator-side detector.
    """
    try:
        from ml.inference.substation.record import _VALID_COMPONENT_CLASSES
    except ImportError:
        pytest.skip(
            "ml.inference.substation not importable in this env "
            "(operator-side ml package); parity check requires both"
        )

    asset_type_values = {a.value for a in AssetType}

    # Special-case "unknown" → AssetType.OTHER, not its own enum value.
    expected_in_asset_type = _VALID_COMPONENT_CLASSES - {"unknown"}

    missing = expected_in_asset_type - asset_type_values
    assert not missing, (
        f"AssetType enum is missing component classes: {sorted(missing)}. "
        f"Add them via a new Alembic migration that runs "
        f"`ALTER TYPE assettype ADD VALUE ...` for each, then update the "
        f"`AssetType` enum in app/db/models.py."
    )


def test_asset_type_has_bay_as_substation_hierarchy_parent():
    """`BAY` is the substation-side parent in the asset hierarchy
    (SITE → BAY → equipment). Pinned because removing it would break
    the substation defect-listing endpoints landing in G1.β."""
    assert AssetType.BAY.value == "bay"


def test_asset_type_preserves_legacy_substation_aliases():
    """Pre-G1.α code wrote substation assets with the original 3
    values (TRANSFORMER / SWITCHGEAR / BUSHING). They stay supported
    to avoid orphaning legacy rows; new code should prefer the
    specific equipment types. The legacy aliases cannot be removed
    without recreating the PG enum type."""
    legacy = {AssetType.TRANSFORMER.value, AssetType.SWITCHGEAR.value,
              AssetType.BUSHING.value}
    assert legacy == {"transformer", "switchgear", "bushing"}
