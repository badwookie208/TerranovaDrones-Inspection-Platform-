"""Post-commissioning acceptance grading (IEC 62446-1).

Grades a newly-commissioned PV site pass / conditional / fail against
acceptance thresholds, for the post-commissioning inspection arc
(docs/scoping/post-commissioning-inspection-arc-2026-07-02.md).

`evaluate_acceptance` is a PURE function over defect counts + capacity — easy to
test and reused by the report view model (β.3) and any acceptance endpoint (γ).
`compute_inspection_acceptance` is the DB-backed convenience that loads an
inspection's defect counts + site capacity, org-scoped.

Thresholds (D-sub-1 in the scoping memo) are FOUNDER-TUNABLE DEFAULTS pending
real numbers — same posture as the deferred substation pricing formula. The
grading shape is stable; only the constants below should move.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Defect, Inspection, Site


# --- Tunable thresholds (placeholder defaults — confirm with founder) ---
# A critical defect (severity >= _CRITICAL_SEVERITY) is a construction fault
# that must be remediated before acceptance regardless of density.
_CRITICAL_SEVERITY = 4  # 4=HIGH, 5=CRITICAL (see Defect.severity)
# Density is graded on ACTIONABLE defects (severity >= _ACTIONABLE_SEVERITY),
# not all defects — soiling / low-severity findings shouldn't push a
# well-built site toward conditional. Thresholds set with the founder
# 2026-07-02 (D-sub-1); still tune against real commissioning data.
_ACTIONABLE_SEVERITY = 3
_DENSITY_PASS_MAX = 1.0          # actionable defects/MW <= this → pass
_DENSITY_CONDITIONAL_MAX = 3.0   # <= this → conditional; above → fail


class AcceptanceGrade(str, Enum):
    PASS = "pass"
    CONDITIONAL = "conditional"
    FAIL = "fail"


_GRADE_ORDER = {
    AcceptanceGrade.PASS: 0,
    AcceptanceGrade.CONDITIONAL: 1,
    AcceptanceGrade.FAIL: 2,
}


@dataclass
class AcceptanceResult:
    grade: AcceptanceGrade
    total_defects: int
    critical_defects: int
    defect_density_per_mw: float | None  # None when capacity is unknown
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "grade": self.grade.value,
            "total_defects": self.total_defects,
            "critical_defects": self.critical_defects,
            "defect_density_per_mw": (
                round(self.defect_density_per_mw, 2)
                if self.defect_density_per_mw is not None
                else None
            ),
            "reasons": list(self.reasons),
        }


def evaluate_acceptance(
    *,
    total_defects: int,
    actionable_defects: int,
    critical_defects: int,
    capacity_mw: float | None,
) -> AcceptanceResult:
    """Grade a post-commissioning inspection. Pure — no I/O.

    Two independent signals; the final grade is the WORSE of the two:
      - Critical policy: any critical defect (severity >= _CRITICAL_SEVERITY)
        → at least CONDITIONAL. Criticals must be remediated before acceptance,
        but do NOT hard-fail on their own — density is what fails a site.
      - Density: ACTIONABLE-defect (severity >= _ACTIONABLE_SEVERITY) density
        per MW against the bands (<= pass_max → PASS; <= conditional_max →
        CONDITIONAL; above → FAIL). Unknown capacity → CONDITIONAL (manual
        review). Low-severity findings (soiling, sev < 3) are excluded so they
        can't push a well-built site toward conditional.
    """
    density = (
        actionable_defects / capacity_mw
        if capacity_mw and capacity_mw > 0
        else None
    )
    reasons: list[str] = []

    # Critical policy → at most CONDITIONAL.
    if critical_defects > 0:
        critical_grade = AcceptanceGrade.CONDITIONAL
        reasons.append(
            f"{critical_defects} critical defect(s) (severity ≥ "
            f"{_CRITICAL_SEVERITY}) require remediation before acceptance"
        )
    else:
        critical_grade = AcceptanceGrade.PASS

    # Density grade (on actionable defects).
    if density is None:
        density_grade = AcceptanceGrade.CONDITIONAL
        reasons.append(
            "site capacity unknown — cannot grade defect density; manual review"
        )
    elif density <= _DENSITY_PASS_MAX:
        density_grade = AcceptanceGrade.PASS
        reasons.append(
            f"actionable defect density {density:.2f}/MW within the pass band "
            f"(≤ {_DENSITY_PASS_MAX}/MW)"
        )
    elif density <= _DENSITY_CONDITIONAL_MAX:
        density_grade = AcceptanceGrade.CONDITIONAL
        reasons.append(
            f"actionable defect density {density:.2f}/MW in the conditional band "
            f"({_DENSITY_PASS_MAX}–{_DENSITY_CONDITIONAL_MAX}/MW)"
        )
    else:
        density_grade = AcceptanceGrade.FAIL
        reasons.append(
            f"actionable defect density {density:.2f}/MW exceeds the acceptance "
            f"limit ({_DENSITY_CONDITIONAL_MAX}/MW)"
        )

    grade = max((critical_grade, density_grade), key=lambda g: _GRADE_ORDER[g])
    return AcceptanceResult(
        grade, total_defects, critical_defects, density, reasons
    )


async def compute_inspection_acceptance(
    session: AsyncSession,
    *,
    org_ids: set[UUID],
    inspection_id: UUID,
    visible_sites: set[UUID] | None = None,
) -> AcceptanceResult:
    """Load an inspection's defect counts + site capacity (org-subtree-scoped)
    and grade it. Raises 404 if the inspection isn't in the caller's accessible
    orgs — or, for a field_tech (`visible_sites` not None), not on an assigned
    site."""
    stmt = (
        select(Site.capacity_mw)
        .join(Inspection, Inspection.site_id == Site.id)
        .where(Inspection.id == inspection_id, Site.organization_id.in_(org_ids))
    )
    if visible_sites is not None:
        stmt = stmt.where(Site.id.in_(visible_sites))
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inspection not found")
    capacity_mw = row[0]

    counts = (
        await session.execute(
            select(
                func.count(Defect.id),
                func.count(Defect.id).filter(Defect.severity >= _ACTIONABLE_SEVERITY),
                func.count(Defect.id).filter(Defect.severity >= _CRITICAL_SEVERITY),
            ).where(
                Defect.inspection_id == inspection_id,
                # Customer-visibility gate (PR 5): the acceptance grade the
                # customer sees is computed over visible defects only.
                Defect.visible_to_customer.is_(True),
            )
        )
    ).one()
    total_defects = int(counts[0])
    actionable_defects = int(counts[1])
    critical_defects = int(counts[2])

    return evaluate_acceptance(
        total_defects=total_defects,
        actionable_defects=actionable_defects,
        critical_defects=critical_defects,
        capacity_mw=capacity_mw,
    )
