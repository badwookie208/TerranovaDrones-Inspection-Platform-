"""inspections.external_ref + uq_inspections_site_external_ref — edge->cloud
inspection handshake idempotency key (ADR-0033 PR-4b)

Revision ID: 0028
Revises: 0027
Create Date: 2026-07-26

Adds a nullable `external_ref` column to `inspections`: the edge's own
stable idempotency key for a mission (`site.toml [detect].mission_id`).
Paired with the existing `site_id` in a new unique constraint,
`uq_inspections_site_external_ref` — Postgres unique constraints treat
every NULL as distinct, so any number of NULL rows (every inspection
created before this migration, plus every inspection created through the
ordinary human `POST /inspections` flow, which has no edge-mission
concept) coexist unaffected. Only two rows sharing the *same*
(site_id, external_ref) collide, which is exactly the create-or-get
semantics `POST /inspections/resolve` needs: the edge always supplies its
mission_id, so re-running `tnv run` against the same mission resolves back
to the same cloud Inspection row instead of duplicating it.

Mirrors 0007's `uq_defects_source_detection_per_inspection` precedent for
an edge-supplied idempotency key living alongside a nullable column.
"""
from alembic import op
import sqlalchemy as sa


revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inspections",
        sa.Column("external_ref", sa.String(length=255), nullable=True),
    )
    op.create_unique_constraint(
        "uq_inspections_site_external_ref",
        "inspections",
        ["site_id", "external_ref"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_inspections_site_external_ref",
        "inspections",
        type_="unique",
    )
    op.drop_column("inspections", "external_ref")
