"""align the solar defect taxonomy with the slugs tnv actually emits

Revision ID: 0033
Revises: 0032
Create Date: 2026-09-08

⛔ **7 OF 12 CLASSES THE EDGE PRODUCES HAD NO ROW HERE**, so a finding carrying
one could never be ingested.

`tnv.classify` emits the slugs defined in `config/iec_thresholds.toml`;
`build_findings_envelope` passes `class_slug` straight through as
`defect_type_code` with no translation. The 0002 seed used a different
vocabulary:

    tnv emits          single_cell_hotspot  multi_cell_hotspot  glass_crack
                       vegetation_shading   module_outage       warm_cell_monitor
                       reflection_artifact
    0002 seeded        hotspot_single       hotspot_multi       cell_crack
                       vegetation           disconnected        none_detected

Only `bypass_diode`, `junction_box`, `pid`, `soiling` and `string_outage` lined
up — 5 of 12.

🔴 **AND THE FAILURE WAS SILENT.** `defect_service` looks the code up per row
and an unmatched one becomes a per-row *error*, not an exception: the request
SUCCEEDS, the batch reports fine, and the rows simply never appear. Nothing
downstream distinguishes "no defects of that class" from "that class cannot be
stored".

⚠️ Nobody caught it because each side's tests used its own vocabulary — the
backend's fixtures say `hotspot_multi`, the edge's say `hotspot` (a slug
NEITHER side defines). Both suites were green throughout.
`tests/test_taxonomy_alignment.py` now checks the two against each other.

⛔ **ADDITIVE ONLY. The 0002 codes are NOT removed or renamed.** Two ungated
paths already write `Defect` rows — the legacy DJI Terra CSV import and manual
`POST /defects` — so rows referencing `hotspot_multi` may exist in production,
and renaming a code out from under a foreign key would orphan real customer
findings to fix a bug that has never yet stored anything.

⚠️ Severities come from `config/iec_thresholds.toml`, mapped
Low=2 / Medium=3 / Medium-High=4 / High=5 / Reject=1. That mapping agrees with
the 0002 seed on all five overlapping codes, which is the only independent
check available on it.

⚠️ Note the two vocabularies also DISAGREE about severity: tnv rates
single-cell above multi-cell (Medium-High vs Medium); 0002 rated
`hotspot_single` 2 and `hotspot_multi` 4. The new rows follow the edge config,
because that is what produces the data. The old rows keep their values.
"""
import uuid

from alembic import op
from sqlalchemy import text

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


#: (code, display_name, iec_reference, description, default_severity)
#:
#: Display names and severities are copied from `config/iec_thresholds.toml`,
#: which is the edge's source of truth for these classes.
ALIGNED_SOLAR_DEFECTS = [
    ("single_cell_hotspot", "Single-cell hotspot", "62446-3 §6.2.1",
     "Localized temperature anomaly affecting a single cell within a module.",
     4),
    ("multi_cell_hotspot", "Multi-cell hotspot", "62446-3 §6.2.2",
     "Multiple adjacent cells at elevated temperature, often indicating "
     "sub-string failure.", 3),
    ("glass_crack", "Glass crack / delamination", "62446-3 §6.5",
     "Thermal or visual evidence of glass fracture or delamination.", 3),
    ("vegetation_shading", "Vegetation shading", "62446-3 §6.7",
     "Vegetation encroachment causing partial shading.", 2),
    ("module_outage", "Module outage", "62446-3 §6.9",
     "Module producing no output, distinct from a string-level outage.", 5),
    ("warm_cell_monitor", "Warm cell below IEC threshold (MONITOR)", None,
     "A warm cell whose rise is below the threshold its class is defined to "
     "begin at. Recorded for trending, not for immediate action.", 2),
    # ⚠️ A REJECT-SEVERITY CLASS, STORED ON PURPOSE. `reflection_artifact` is
    # a confirmed FALSE POSITIVE, and the screening export withholds it. It
    # gets a row here anyway because the alternative is not "it is excluded" —
    # it is "it vanishes with no record", which is the exact defect this
    # migration exists to fix. If these should never reach the cloud, they must
    # be filtered explicitly at the envelope with a recorded reason.
    ("reflection_artifact", "Reflection artifact (FALSE POSITIVE)", None,
     "A thermal feature identified as a specular reflection rather than a "
     "module defect. Not a fault; recorded so the rejection is traceable.", 1),
    # The fallback `build_findings_envelope` substitutes when a finding has no
    # class at all (`saas.py`: `or "unclassified"`). Without a row, the very
    # findings whose class is unknown are the ones that disappear.
    ("unclassified", "Unclassified thermal anomaly", None,
     "A confirmed thermal anomaly that no class could be assigned to.", 3),
]


def upgrade() -> None:
    bind = op.get_bind()
    for code, name, iec, desc, sev in ALIGNED_SOLAR_DEFECTS:
        # Idempotent: 0002 already holds five codes this list does not repeat,
        # but a re-run must not raise on the unique (vertical, code) index.
        bind.execute(
            text(
                "INSERT INTO defect_types "
                "(id, vertical, code, display_name, iec_reference, "
                " description, default_severity) "
                "VALUES (:id, 'solar', :code, :name, :iec, :desc, :sev) "
                "ON CONFLICT (vertical, code) DO NOTHING"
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
    # ⛔ Only the codes this migration added, by name. `DELETE ... WHERE
    # vertical = 'solar'` — which is what 0002's downgrade does — would take
    # the 0002 taxonomy with it and orphan any `Defect` row referencing it.
    bind = op.get_bind()
    for code, *_ in ALIGNED_SOLAR_DEFECTS:
        bind.execute(
            text("DELETE FROM defect_types "
                 "WHERE vertical = 'solar' AND code = :code"),
            {"code": code},
        )
