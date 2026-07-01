"""report_jobs table for async PDF-render worker (stress-test / 420MW prep)

Revision ID: 0011
Revises: 0010
Create Date: 2026-06-30

Backgrounds PDF-report generation so the request path doesn't OOM or
time out on utility-scale defect counts. Stress test on the 420MW-flight
prep showed 5,000 defects → 45s render + 1.35GB RSS, well past Render
starter tier limits + the 60s request-timeout window.

Design: Postgres-only SKIP LOCKED job queue (no Redis / arq / Celery
added). Rationale in docs/scoping/... TODO memo. Zero new infra vendors.

Table shape supports:
- SKIP LOCKED atomic claim by parallel workers (partial index on
  status='pending' makes the claim query O(1))
- multi-tenant isolation (organization_id + audit trail on requested_by)
- stuck-job reclaim (claimed_at + claimed_by identify hung workers)
- retry counting for failed jobs
- populated report_id once the job completes
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "report_jobs",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "inspection_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inspections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # Status: pending -> claimed -> rendering -> completed / failed.
        # VARCHAR (not PG enum) per leads/quotes precedent so new states
        # can be added without an ALTER TYPE dance.
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column(
            "payload",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text, nullable=True),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reports.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "attempt_count",
            sa.Integer,
            nullable=False,
            server_default="0",
        ),
        # Worker-lease bookkeeping. claimed_at + claimed_by identify a
        # hung worker; reclaim_stuck_jobs sweeps rows where the lease
        # exceeded the render-timeout budget.
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_by", sa.String(128), nullable=True),
    )
    # The SKIP LOCKED claim query hits this partial index on every worker
    # tick. Partial keeps it tiny (only pending jobs) so the index is
    # hot in cache regardless of overall table size.
    op.create_index(
        "idx_report_jobs_pending",
        "report_jobs",
        ["created_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    # For the poll endpoint + org-scoped list.
    op.create_index(
        "idx_report_jobs_org_status",
        "report_jobs",
        ["organization_id", "status", sa.text("created_at DESC")],
    )
    # Stuck-job reclaim sweep: (status='claimed' OR 'rendering') AND
    # claimed_at < now() - INTERVAL '15 minutes'. Non-partial because
    # claimed_at will often be null for pending rows; index is smaller
    # than full-table anyway since it excludes completed/failed.
    op.create_index(
        "idx_report_jobs_stuck",
        "report_jobs",
        ["claimed_at"],
        postgresql_where=sa.text("status IN ('claimed', 'rendering')"),
    )


def downgrade() -> None:
    op.drop_index("idx_report_jobs_stuck", table_name="report_jobs")
    op.drop_index("idx_report_jobs_org_status", table_name="report_jobs")
    op.drop_index("idx_report_jobs_pending", table_name="report_jobs")
    op.drop_table("report_jobs")
