"""seed solar defect taxonomy

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-27

"""
from alembic import op
import uuid
from sqlalchemy import text

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SOLAR_DEFECTS = [
    ("hotspot_single", "Single-cell hotspot", "62446-3 §6.2.1",
     "Localized temperature anomaly affecting a single cell within a module.", 2),
    ("hotspot_multi", "Multi-cell hotspot cluster", "62446-3 §6.2.2",
     "Multiple adjacent cells exhibiting elevated temperatures, often indicating sub-string failure.", 4),
    ("bypass_diode", "Bypass diode failure", "62446-3 §6.3",
     "Thermal signature consistent with bypass diode short or open circuit.", 4),
    ("string_outage", "String outage", "62446-3 §6.4",
     "Entire string showing zero or near-zero output relative to adjacent strings.", 5),
    ("pid", "Potential induced degradation", "62446-3 Annex B",
     "Module-level thermal pattern consistent with PID effects.", 3),
    ("cell_crack", "Cell crack", "62446-3 §6.5",
     "Visible or thermal evidence of cell fracture.", 3),
    ("soiling", "Soiling", "62446-3 §6.6",
     "Surface contamination reducing irradiance reaching cells.", 2),
    ("vegetation", "Vegetation shading", "62446-3 §6.7",
     "Vegetation encroachment causing partial shading.", 3),
    ("junction_box", "Junction box failure", "62446-3 §6.8",
     "Elevated temperature at module junction box.", 4),
    ("disconnected", "Disconnected module", "62446-3 §6.9",
     "Module producing no output, distinct from string-level outage.", 5),
    ("none_detected", "No defect detected", None,
     "Placeholder for inspections finding no anomalies on a flagged asset.", 1),
]


def upgrade() -> None:
    bind = op.get_bind()
    for code, name, iec, desc, sev in SOLAR_DEFECTS:
        bind.execute(
            text(
                "INSERT INTO defect_types "
                "(id, vertical, code, display_name, iec_reference, description, default_severity) "
                "VALUES (:id, 'solar', :code, :name, :iec, :desc, :sev)"
            ),
            {
                "id": str(uuid.uuid4()),
                "code": code,
                "name": name,
                "iec": iec,
                "desc": desc,
                "sev": sev,
            },
        )


def downgrade() -> None:
    op.execute("DELETE FROM defect_types WHERE vertical = 'solar'")
