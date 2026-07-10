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
    r = evaluate_acceptance(
        total_defects=1, actionable_defects=1, critical_defects=0, capacity_mw=10,
    )
    assert r.grade is AcceptanceGrade.PASS


def test_conditional_mid_density():
    r = evaluate_acceptance(
        total_defects=20, actionable_defects=20, critical_defects=0, capacity_mw=10,
    )  # 2.0/MW
    assert r.grade is AcceptanceGrade.CONDITIONAL


def test_fail_high_density():
    r = evaluate_acceptance(
        total_defects=40, actionable_defects=40, critical_defects=0, capacity_mw=10,
    )  # 4.0/MW
    assert r.grade is AcceptanceGrade.FAIL


def test_any_critical_is_conditional_not_fail():
    # 5 actionable over 100 MW = 0.05/MW (pass band) but one is critical →
    # CONDITIONAL, not fail (criticals must be remediated but don't hard-fail).
    r = evaluate_acceptance(
        total_defects=5, actionable_defects=5, critical_defects=1, capacity_mw=100,
    )
    assert r.grade is AcceptanceGrade.CONDITIONAL
    assert r.critical_defects == 1


def test_critical_plus_high_density_fails():
    # Density drives the fail even though the critical alone is only conditional.
    r = evaluate_acceptance(
        total_defects=40, actionable_defects=40, critical_defects=1, capacity_mw=10,
    )  # 4.0/MW
    assert r.grade is AcceptanceGrade.FAIL


def test_low_severity_excluded_from_density():
    # 100 defects but 0 actionable (all soiling / sev < 3) → density 0 → PASS.
    r = evaluate_acceptance(
        total_defects=100, actionable_defects=0, critical_defects=0, capacity_mw=10,
    )
    assert r.grade is AcceptanceGrade.PASS
    assert r.defect_density_per_mw == 0.0


def test_unknown_capacity_is_conditional():
    r = evaluate_acceptance(
        total_defects=5, actionable_defects=5, critical_defects=0, capacity_mw=None,
    )
    assert r.grade is AcceptanceGrade.CONDITIONAL
    assert r.defect_density_per_mw is None


def test_zero_capacity_treated_as_unknown():
    r = evaluate_acceptance(
        total_defects=5, actionable_defects=5, critical_defects=0, capacity_mw=0,
    )
    assert r.grade is AcceptanceGrade.CONDITIONAL
    assert r.defect_density_per_mw is None


def test_density_pass_boundary_inclusive():
    r = evaluate_acceptance(
        total_defects=10, actionable_defects=10, critical_defects=0, capacity_mw=10,
    )  # exactly 1.0/MW
    assert r.grade is AcceptanceGrade.PASS


def test_density_conditional_boundary_inclusive():
    r = evaluate_acceptance(
        total_defects=30, actionable_defects=30, critical_defects=0, capacity_mw=10,
    )  # exactly 3.0/MW
    assert r.grade is AcceptanceGrade.CONDITIONAL


def test_to_dict_rounds_density():
    r = evaluate_acceptance(
        total_defects=1, actionable_defects=1, critical_defects=0, capacity_mw=3,
    )  # 0.333.../MW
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
        db, org_ids={org.id}, inspection_id=insp.id
    )
    assert r.grade is AcceptanceGrade.PASS
    assert r.total_defects == 2
    assert r.critical_defects == 0


async def test_compute_acceptance_conditional_on_critical(db):
    # One critical on a 100 MW site (density 0.01/MW, pass band) → CONDITIONAL,
    # not fail: criticals must be remediated but don't hard-fail.
    org, insp, dt = await _seed(db, capacity_mw=100)
    await _add_defects(db, insp.id, dt.id, [5, 2])  # one severity-5 critical
    r = await acceptance_service.compute_inspection_acceptance(
        db, org_ids={org.id}, inspection_id=insp.id
    )
    assert r.grade is AcceptanceGrade.CONDITIONAL
    assert r.critical_defects == 1


async def test_compute_acceptance_fail_on_actionable_density(db):
    # 40 actionable defects (sev 3) on a 10 MW site = 4.0/MW → FAIL on density,
    # with no criticals.
    org, insp, dt = await _seed(db, capacity_mw=10)
    await _add_defects(db, insp.id, dt.id, [3] * 40)
    r = await acceptance_service.compute_inspection_acceptance(
        db, org_ids={org.id}, inspection_id=insp.id
    )
    assert r.grade is AcceptanceGrade.FAIL
    assert r.critical_defects == 0


async def test_compute_acceptance_soiling_excluded(db):
    # 30 low-severity (sev 2) defects on a 10 MW site: 0 actionable → PASS
    # (soiling doesn't count toward density).
    org, insp, dt = await _seed(db, capacity_mw=10)
    await _add_defects(db, insp.id, dt.id, [2] * 30)
    r = await acceptance_service.compute_inspection_acceptance(
        db, org_ids={org.id}, inspection_id=insp.id
    )
    assert r.grade is AcceptanceGrade.PASS
    assert r.total_defects == 30
    assert r.defect_density_per_mw == 0.0


async def test_compute_acceptance_cross_org_404(db):
    _, insp, _ = await _seed(db, capacity_mw=10)
    with pytest.raises(HTTPException) as exc:
        await acceptance_service.compute_inspection_acceptance(
            db, org_ids={uuid4()}, inspection_id=insp.id
        )
    assert exc.value.status_code == 404
