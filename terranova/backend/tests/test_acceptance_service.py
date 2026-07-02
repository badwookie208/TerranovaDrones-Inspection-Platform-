"""Post-commissioning acceptance grading — pure evaluator + DB-backed compute."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.db.models import (
    Defect, DefectStatus, DefectType, Inspection, InspectionStatus,
    Organization, Site, VerticalType,
)
from app.services import acceptance_service
from app.services.acceptance_service import AcceptanceGrade, evaluate_acceptance


# --- pure evaluate_acceptance -------------------------------------------------

def test_pass_low_density_no_critical():
    r = evaluate_acceptance(total_defects=1, critical_defects=0, capacity_mw=10)
    assert r.grade is AcceptanceGrade.PASS


def test_conditional_mid_density():
    r = evaluate_acceptance(total_defects=20, critical_defects=0, capacity_mw=10)  # 2.0/MW
    assert r.grade is AcceptanceGrade.CONDITIONAL


def test_fail_high_density():
    r = evaluate_acceptance(total_defects=40, critical_defects=0, capacity_mw=10)  # 4.0/MW
    assert r.grade is AcceptanceGrade.FAIL


def test_any_critical_fails_regardless_of_density():
    # 5 defects over 100 MW = 0.05/MW (well inside pass band) but one is critical.
    r = evaluate_acceptance(total_defects=5, critical_defects=1, capacity_mw=100)
    assert r.grade is AcceptanceGrade.FAIL
    assert r.critical_defects == 1


def test_unknown_capacity_is_conditional():
    r = evaluate_acceptance(total_defects=5, critical_defects=0, capacity_mw=None)
    assert r.grade is AcceptanceGrade.CONDITIONAL
    assert r.defect_density_per_mw is None


def test_zero_capacity_treated_as_unknown():
    r = evaluate_acceptance(total_defects=5, critical_defects=0, capacity_mw=0)
    assert r.grade is AcceptanceGrade.CONDITIONAL
    assert r.defect_density_per_mw is None


def test_density_pass_boundary_inclusive():
    r = evaluate_acceptance(total_defects=10, critical_defects=0, capacity_mw=10)  # exactly 1.0/MW
    assert r.grade is AcceptanceGrade.PASS


def test_density_conditional_boundary_inclusive():
    r = evaluate_acceptance(total_defects=30, critical_defects=0, capacity_mw=10)  # exactly 3.0/MW
    assert r.grade is AcceptanceGrade.CONDITIONAL


def test_to_dict_rounds_density():
    r = evaluate_acceptance(total_defects=1, critical_defects=0, capacity_mw=3)  # 0.333.../MW
    d = r.to_dict()
    assert d["grade"] == "pass"
    assert d["defect_density_per_mw"] == 0.33
    assert isinstance(d["reasons"], list) and d["reasons"]


# --- DB-backed compute_inspection_acceptance ---------------------------------

async def _seed(db, *, capacity_mw):
    org = Organization(name="Acc Org", slug="acc-org")
    db.add(org)
    await db.flush()
    site = Site(
        id=uuid4(), organization_id=org.id, name="Acc Site",
        vertical=VerticalType.SOLAR, capacity_mw=capacity_mw,
    )
    db.add(site)
    insp = Inspection(
        id=uuid4(), site_id=site.id,
        inspection_date=datetime(2026, 7, 1, tzinfo=timezone.utc),
        status=InspectionStatus.PROCESSED,
    )
    db.add(insp)
    dt = DefectType(
        id=uuid4(), vertical=VerticalType.SOLAR, code="x", display_name="X",
    )
    db.add(dt)
    await db.commit()
    return org, insp, dt


async def _add_defects(db, insp_id, dt_id, severities):
    for s in severities:
        db.add(Defect(
            id=uuid4(), inspection_id=insp_id, defect_type_id=dt_id,
            severity=s, status=DefectStatus.NEW,
        ))
    await db.commit()


async def test_compute_acceptance_pass(db):
    org, insp, dt = await _seed(db, capacity_mw=10)
    await _add_defects(db, insp.id, dt.id, [2, 3])  # 2 defects, 0 critical → 0.2/MW
    r = await acceptance_service.compute_inspection_acceptance(
        db, org_id=org.id, inspection_id=insp.id
    )
    assert r.grade is AcceptanceGrade.PASS
    assert r.total_defects == 2
    assert r.critical_defects == 0


async def test_compute_acceptance_fail_on_critical(db):
    org, insp, dt = await _seed(db, capacity_mw=100)
    await _add_defects(db, insp.id, dt.id, [5, 2])  # one severity-5 critical
    r = await acceptance_service.compute_inspection_acceptance(
        db, org_id=org.id, inspection_id=insp.id
    )
    assert r.grade is AcceptanceGrade.FAIL
    assert r.critical_defects == 1


async def test_compute_acceptance_cross_org_404(db):
    _, insp, _ = await _seed(db, capacity_mw=10)
    with pytest.raises(HTTPException) as exc:
        await acceptance_service.compute_inspection_acceptance(
            db, org_id=uuid4(), inspection_id=insp.id
        )
    assert exc.value.status_code == 404
