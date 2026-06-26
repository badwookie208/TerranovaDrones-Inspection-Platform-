"""seed IEA PVPS Task 13 Report 10 solar defect codes (G6)

Revision ID: 0008
Revises: 0007
Create Date: 2026-06-26

Extends the solar defect taxonomy from the IEC TS 62446-3 core
catalog (#0002) with four thermal-detectable codes from the
IEA PVPS Task 13 Report 10 catalog: backsheet delamination, snail
trails, glass crack (hail-induced), and encapsulant delamination.
All four have a clear thermal signature so they're operationally
useful for drone thermography customers when manually flagged.

**Scope-conscious choice** (per the 2026-06-26 G6 stocktake): this
PR ships the taxonomy ROWS only. It does NOT update the operator-
side `tnv.classify` ML classifier to auto-tag these codes —
auto-classification needs labeled training data and a separate
arc. Customers can manually classify findings against the new
codes via the defect-edit UI; the SaaS frontend's defect-type
picker reads from `defect_types` and will surface them
automatically.

Per-code rationale + severity:

- `backsheet_delamination` (sev 3): mid-life PV module degradation.
  Visible delamination produces uneven heat dissipation; thermal
  pattern shows localized warm regions adjacent to delaminated
  areas. Severity 3 because it accelerates module failure but
  doesn't immediately impair output.

- `snail_trails` (sev 2): silver paste oxidation along microcrack
  boundaries. Cosmetic on day one but a leading indicator of cell
  cracking. Severity 2 because no immediate output impact.

- `glass_crack_hail` (sev 4): hail-induced glass fracture. Often
  invisible at distance; thermal signature appears as a linear
  warm region tracking the crack path. Severity 4 because moisture
  ingress will progress to string-level outage within 1-3 years.

- `encapsulant_delamination` (sev 3): EVA encapsulant separation
  from glass. Visible as cloudy regions; thermal signature from
  uneven heat coupling. Severity 3 because moisture ingress
  shortens module lifetime but output stays close to nameplate
  initially.
"""
from __future__ import annotations

import uuid

from alembic import op
from sqlalchemy import text


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


# (code, display_name, iec_or_iea_reference, description, default_severity)
IEA_PVPS_DEFECTS = [
    (
        "backsheet_delamination",
        "Backsheet delamination",
        "IEA PVPS T13-10 §4.3",
        "Polymer backsheet separating from cells; thermal signature "
        "from uneven heat dissipation. Accelerates module failure.",
        3,
    ),
    (
        "snail_trails",
        "Snail trails",
        "IEA PVPS T13-10 §4.5",
        "Silver paste oxidation along microcrack boundaries; "
        "leading indicator of cell cracking even when no thermal "
        "signature is present yet.",
        2,
    ),
    (
        "glass_crack_hail",
        "Glass crack (hail-induced)",
        "IEA PVPS T13-10 §4.2",
        "Hail-fractured glass; linear thermal signature tracking "
        "the crack path. Moisture ingress progresses to string "
        "outage within 1-3 years.",
        4,
    ),
    (
        "encapsulant_delamination",
        "Encapsulant delamination",
        "IEA PVPS T13-10 §4.4",
        "EVA encapsulant separating from glass; cloudy visible "
        "appearance + uneven thermal coupling. Moisture ingress "
        "shortens module lifetime.",
        3,
    ),
]


def upgrade() -> None:
    bind = op.get_bind()
    for code, name, ref, desc, sev in IEA_PVPS_DEFECTS:
        bind.execute(
            text(
                "INSERT INTO defect_types "
                "(id, vertical, code, display_name, iec_reference, "
                "description, default_severity) "
                "VALUES (:id, 'solar', :code, :name, :ref, :desc, :sev)"
            ),
            {
                "id": uuid.uuid4(),
                "code": code,
                "name": name,
                "ref": ref,
                "desc": desc,
                "sev": sev,
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    codes = [d[0] for d in IEA_PVPS_DEFECTS]
    bind.execute(
        text(
            "DELETE FROM defect_types "
            "WHERE vertical = 'solar' AND code = ANY(:codes)"
        ),
        {"codes": codes},
    )
