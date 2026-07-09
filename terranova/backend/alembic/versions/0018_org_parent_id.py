"""organizations.parent_org_id — customer org hierarchy (parent -> sub-org)

Revision ID: 0018
Revises: 0017
Create Date: 2026-07-09

Adds a nullable self-referential parent_org_id so a customer parent org
(e.g. Orsted) can own isolated sub-orgs (Permian / Sparta / Mockingbird).
NULL = top-level / standalone org, which backfills every existing org
unchanged — they simply become standalone leaves, no behavior change.
ON DELETE RESTRICT so a parent with sub-orgs can't be deleted out from
under them.

Data-model only: no read-path change here. Subtree scoping via
accessible_org_ids lands in PR 2.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column(
            "parent_org_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "organizations.id",
                ondelete="RESTRICT",
                name="fk_organizations_parent_org_id",
            ),
            nullable=True,
        ),
    )
    op.create_index(
        "idx_organizations_parent", "organizations", ["parent_org_id"]
    )


def downgrade() -> None:
    op.drop_index("idx_organizations_parent", table_name="organizations")
    op.drop_column("organizations", "parent_org_id")
