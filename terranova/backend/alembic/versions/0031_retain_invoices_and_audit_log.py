"""Invoices and the audit log must outlive the organization.

🔴 WHY. `DELETE /api/v1/organizations/{id}` cascaded to seven tables, two of
which are the records you most need after a tenant is gone:

    CASCADE    audit_log.organization_id      <- the trail explaining what happened
    CASCADE    invoices.organization_id       <- the financial record
    CASCADE    users / sites / contractors / report_jobs / managed_flight_requests
    SET NULL   quotes.organization_id
    RESTRICT   organizations.parent_org_id    <- already correct

⚠️ AND THE DELETION ERASED ITS OWN RECORD. `AuditMiddleware` writes its row
AFTER the response, with `organization_id = user.organization_id` — the org that
was just deleted. That insert violates the FK, and the middleware's handler is
`except Exception: log.warning(...)`, so it is swallowed. The single most
destructive action in the API produced no audit entry at all, by construction.

🔑 RESTRICT RATHER THAN SET NULL. Making `organization_id` nullable on these two
would let the rows survive, but a NULL tenant column is worse than the disease:
every org-scoped query would silently stop matching them, and an unscoped audit
row is a row no tenant filter can bound. RESTRICT keeps the column meaningful
and refuses the delete instead. Operational data (sites, users, report_jobs)
still cascades — it is reconstructible; invoices and audit history are not.

The service refuses first, with counts, so the ordinary case gets an answer
naming what is blocking rather than an IntegrityError; this constraint is what
makes it true regardless of the caller.

Note this migration only changes delete BEHAVIOUR — no rows are read or
rewritten, so it is fast on any table size and needs no backfill.
"""
from __future__ import annotations

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

#: (table, constraint name). Both point at organizations.id.
_FKS: tuple[tuple[str, str], ...] = (
    ("invoices", "invoices_organization_id_fkey"),
    ("audit_log", "audit_log_organization_id_fkey"),
)


def _repoint(ondelete: str) -> None:
    for table, name in _FKS:
        op.drop_constraint(name, table, type_="foreignkey")
        op.create_foreign_key(
            name, table, "organizations",
            ["organization_id"], ["id"], ondelete=ondelete,
        )


def upgrade() -> None:
    _repoint("RESTRICT")


def downgrade() -> None:
    _repoint("CASCADE")
