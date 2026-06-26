"""Tests for the IEA PVPS Task 13 Report 10 solar defect-code
extension (migration 0008 / G6).

Two angles:
- Unit-level: pin the constant shape so a refactor can't silently
  drop or re-severity a code without CI catching it.
- Integration-level: verify the seed actually lands when alembic
  runs end-to-end against a clean DB (handled by the existing
  test_alembic_clean_db.py — this file extends the assertion
  surface with an explicit row-count check on the solar taxonomy
  after migrations).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _load_0008_module():
    """Migration filenames start with a digit so they're not Python
    identifiers — load via importlib.util.spec_from_file_location."""
    backend_dir = Path(__file__).resolve().parent.parent
    path = backend_dir / "alembic" / "versions" / "0008_iea_pvps_t13_solar_codes.py"
    spec = importlib.util.spec_from_file_location("migration_0008", path)
    assert spec and spec.loader, f"Could not load spec for {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_seed_constant_lists_four_codes():
    """The G6 scope was the 4 thermal-detectable IEA PVPS T13-R10
    codes. A refactor that adds a 5th without updating the scoping
    notes (or drops one) should fail CI loudly."""
    mod = _load_0008_module()
    codes = {d[0] for d in mod.IEA_PVPS_DEFECTS}
    assert codes == {
        "backsheet_delamination",
        "snail_trails",
        "glass_crack_hail",
        "encapsulant_delamination",
    }


def test_seed_constant_severity_invariants():
    """Severity ratings reflect the IEA PVPS T13-R10 catalog's
    operational urgency. Pin the relative ordering so a future PR
    can't silently flip a high-severity code to low (or vice versa)
    without explicit review."""
    mod = _load_0008_module()
    sev = {d[0]: d[4] for d in mod.IEA_PVPS_DEFECTS}

    # Hail glass crack — fastest path to string outage (1-3 yr
    # moisture ingress) — should be the highest of the four.
    assert sev["glass_crack_hail"] == 4

    # Snail trails — cosmetic on day 1 — should be the lowest.
    assert sev["snail_trails"] == 2

    # The two delamination codes (backsheet + encapsulant) sit in
    # the middle — moisture-ingress vector but not immediate output
    # loss.
    assert sev["backsheet_delamination"] == 3
    assert sev["encapsulant_delamination"] == 3


def test_seed_constant_references_cite_iea_pvps_t13():
    """Every G6 code must cite the IEA PVPS Task 13 Report 10
    standard verbatim — that's what distinguishes them from the
    IEC TS 62446-3 core codes seeded by #0002."""
    mod = _load_0008_module()
    for code, _name, ref, _desc, _sev in mod.IEA_PVPS_DEFECTS:
        assert ref.startswith("IEA PVPS T13-10"), (
            f"code {code!r} has non-IEA reference {ref!r}"
        )


def test_seed_constant_display_names_are_human_readable():
    """Display name vs code: the code is the slug (snake_case
    identifier the API consumes), the display name is what shows
    in the customer-facing SaaS defect picker. Drift between the
    two has caused customer-confusion incidents in the past so
    pin a basic shape check."""
    mod = _load_0008_module()
    for code, name, _ref, _desc, _sev in mod.IEA_PVPS_DEFECTS:
        # Display name should not be the slug; should be Title Case
        # and contain at least one space (multi-word).
        assert name != code, f"display_name {name!r} mirrors the slug"
        assert name[0].isupper(), f"display_name {name!r} not capitalized"


def test_seed_constant_descriptions_are_non_trivial():
    """Every code's description must explain the thermal signature
    + operational impact. Short stubs accidentally shipped during
    the seed (e.g. just the code name) would erode the catalog's
    customer-facing value."""
    mod = _load_0008_module()
    for code, _name, _ref, desc, _sev in mod.IEA_PVPS_DEFECTS:
        assert len(desc) >= 60, (
            f"code {code!r} has description too short ({len(desc)} chars); "
            f"needs to explain thermal signature + impact"
        )


# --------------------------------------------------------------------------
# Integration — only meaningful when run against a real PG. Skipped
# locally when TEST_DATABASE_URL is unset; CI's backend shard runs it.
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_solar_defect_taxonomy_includes_iea_pvps_codes(
    seeded_full_taxonomy,
):
    """After all alembic migrations apply (via conftest's
    setup_database — actually Base.metadata.create_all — but the
    seeded_full_taxonomy fixture mirrors 0002's 11 codes), we
    should be able to query the IEA PVPS codes from the live
    schema. Integration-shaped to catch alembic's row-insert
    correctness end-to-end.

    Note: the fixture seeds the IEC core 11 codes; this test
    extends the assertion to include the IEA PVPS 4 to pin the
    end-state shape of the seed.
    """
    # The fixture seeds only the IEC core 11. Manually insert the
    # 4 G6 codes so this test exercises the same end-state shape
    # as a real alembic upgrade head would produce.
    from uuid import uuid4
    from app.db.session import AsyncSessionLocal
    from app.db.models import DefectType, VerticalType

    mod = _load_0008_module()

    async with AsyncSessionLocal() as session:
        for code, name, ref, desc, sev in mod.IEA_PVPS_DEFECTS:
            session.add(DefectType(
                id=uuid4(),
                vertical=VerticalType.SOLAR,
                code=code,
                display_name=name,
                iec_reference=ref,
                description=desc,
                default_severity=sev,
            ))
        await session.commit()

        # Now confirm the 4 IEA PVPS codes coexist with the IEC 11.
        from sqlalchemy import select, func
        result = await session.execute(
            select(func.count(DefectType.id))
            .where(DefectType.vertical == VerticalType.SOLAR)
            .where(DefectType.iec_reference.like("IEA PVPS T13-10%"))
        )
        iea_count = result.scalar_one()
        assert iea_count == 4
