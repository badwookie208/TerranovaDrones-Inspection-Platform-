"""Keep the asset id the edge claimed, next to the one we resolved.

🔴 WHY. `asset_external_id` (substation `bay_id_text`, solar module external id)
was consumed to resolve `Defect.asset_id` and then thrown away. When #588
revealed that every substation finding reporting coordinates had been linked to
NOTHING — the arm was chosen by whether a location was present rather than by
the vertical, and the spatial arm hardcoded MODULE, which a substation has none
of — the obvious repair was a backfill. It was impossible. The bay id each of
those defects had named existed nowhere: not on the row, not in a retained
request (the route keeps none), not in the audit log (`extra` is `{}`). The only
"repair" available would have been to invent links by spatially matching bay
polygons, which is exactly the rule ADR-0033 D5 declined for that vertical.

Storing it does NOT recover the existing rows — nothing can. It stops the next
such bug being unrecoverable, and it makes an unmapped defect diagnosable
instead of merely blank:

    asset_id NULL + asset_external_id set   -> named a bay/module we do not have
    asset_id NULL + asset_external_id NULL  -> never named one

Two very different problems that were indistinguishable before.

Nullable with no backfill, deliberately: every pre-existing row genuinely has no
known value, and inventing one — even an empty string — would make "we never
knew" indistinguishable from "the edge sent nothing", which is the precise
confusion this column exists to end.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "defects",
        sa.Column("asset_external_id", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("defects", "asset_external_id")
