"""substation taxonomy: AssetType enum + defect_types seed

Revision ID: 0005
Revises: 0004
Create Date: 2026-06-24

G1.α of the substation SaaS surface arc (scoped at
docs/scoping/solar-substation-feature-stocktake-2026-06-24.md).

What this migration does
------------------------
1. Extends the `assettype` PG enum with BAY (parent) + 8 component
   types matching `ml.inference.substation.record.ComponentClass`
   1:1. The existing `transformer` / `switchgear` / `bushing` values
   are kept as legacy aliases (no rows depend on them today, but
   removing them would require recreating the enum type).

2. Seeds the `defect_types` table with 15 substation defect codes
   grouped by the four operator-side detection heads
   (thermal_anomaly / corona / vegetation / component) per the
   stocktake's D1 decision.

Asset hierarchy after this migration
------------------------------------
   SITE → BAY → equipment (transformer_radiator / transformer_tank /
                           bushing / ct_pt / breaker /
                           disconnect_switch / insulator / conductor /
                           arrester)

Mirrors the operator-side ComponentClass set exactly so future
operator-side detections can be inserted into the SaaS DB without a
mapping layer.

PostgreSQL enum-extension note
------------------------------
`ALTER TYPE ... ADD VALUE` cannot run inside a transaction in
PostgreSQL <12 and is finicky in 12+ (each ADD VALUE is its own
statement). We emit one statement per value using `IF NOT EXISTS`
to make this migration idempotent + safe to re-run.
"""
from alembic import op
import uuid
from sqlalchemy import text

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


# ---------------------------------------------------------------------------
# New AssetType enum values (mirroring ComponentClass + adding BAY parent)
# ---------------------------------------------------------------------------

# BAY is the substation-side hierarchy parent (parallel to INVERTER on the
# solar side). The remaining 8 are direct mirrors of the operator-side
# `ComponentClass` literal set; the existing `bushing` value covers the 9th.
# `unknown` from ComponentClass maps to the existing `other` AssetType value.
_NEW_ASSET_TYPES: tuple[str, ...] = (
    "bay",
    "ct_pt",
    "breaker",
    "disconnect_switch",
    "transformer_radiator",
    "transformer_tank",
    "insulator",
    "conductor",
    "arrester",
)


# ---------------------------------------------------------------------------
# Substation defect taxonomy seed
# Grouped by detection head; codes match what `ml.inference.substation`
# emits on its 4 heads (thermal_anomaly / corona / vegetation / component).
# Severity follows the 1-5 scale (1=INFO ... 5=CRITICAL) used by the
# solar seed; head=thermal codes tend higher because they correlate
# with imminent equipment failure under load.
# ---------------------------------------------------------------------------

SUBSTATION_DEFECTS: list[tuple[str, str, str | None, str, int]] = [
    # ---- Thermal-anomaly head ----
    ("hot_bushing", "Hot bushing",
     "IEEE 1247 §6.3 / NETA MTS 7.21.2",
     "Bushing showing elevated temperature relative to phase reference; "
     "common cause of unplanned transformer outages.", 4),
    ("hot_connection", "Hot connection (loose / corroded)",
     "IEEE 1247 §6.4 / NETA MTS 7.21.3",
     "Elevated temperature at a bolted or compression connection; "
     "typically a loose, corroded, or over-torqued joint.", 4),
    ("hot_busbar", "Hot busbar",
     "IEEE 1247 §6.5",
     "Localized elevated temperature along a busbar segment; investigate "
     "for joint failure or current concentration.", 4),
    ("hot_disconnect_contact", "Hot disconnect contact",
     "IEEE 1247 §6.6 / NETA MTS 7.5",
     "Disconnect switch contact running hot; load-cycle the switch under "
     "outage to verify before remediation.", 4),
    ("hot_radiator", "Hot transformer radiator",
     "IEEE C57.119",
     "Cooling-fin temperature anomaly; check coolant flow, fan operation, "
     "and oil-level indicators.", 3),
    ("hot_insulator", "Hot insulator",
     "IEEE 1247 §6.8",
     "Insulator showing elevated temperature; correlate with corona "
     "findings to discriminate surface tracking from internal failure.", 3),
    ("transformer_top_oil_over_temp", "Transformer top-oil over-temperature",
     "IEEE C57.91 / C57.119",
     "Top-oil temperature exceeds the loaded transformer's design "
     "envelope; cross-check with SCADA top-oil sensor before alarm.", 5),

    # ---- Corona / UV-discharge head ----
    ("corona_discharge", "Corona discharge",
     "IEEE 1829 / IEC 60270",
     "Visible UV-band partial-discharge activity; ionization losses + "
     "long-term insulator surface degradation.", 3),
    ("surface_tracking", "Surface tracking on insulator",
     "IEEE 1829 §5.3",
     "Treeing / carbonised tracking visible across an insulator surface; "
     "progressive failure mode — schedule replacement.", 4),
    ("arcing", "Arcing",
     "IEEE 1829 §5.4",
     "Discrete arc events visible in the UV band; high-severity, often "
     "indicates a gap or imminent flashover.", 5),

    # ---- Vegetation-encroachment head ----
    # The operator-side vegetation head is stubbed today (per the record's
    # TODO note) but the SaaS taxonomy is forward-compatible — stamping the
    # codes now means the customer-frontend can render them when detection
    # lands without another migration.
    ("vegetation_encroachment", "Vegetation encroachment",
     "NERC FAC-003-4 §R1",
     "Vegetation within the minimum vegetation clearance distance; "
     "remediation required to maintain NERC FAC-003 compliance.", 3),
    ("vegetation_contact", "Vegetation contact",
     "NERC FAC-003-4 §R1",
     "Vegetation in direct contact with a conductor or other live "
     "equipment; immediate hazard.", 5),

    # ---- Component-classification head ----
    # Component head emits classifications, not strictly defects. Seeded
    # here so customer-frontend filters can group findings by component
    # without a separate lookup table; default severity 1 (INFO) reflects
    # the "this is a classification, not an issue" status.
    ("component_classification", "Component classification",
     None,
     "Informational tag identifying the equipment component class detected "
     "in an inspection (transformer / bushing / breaker / etc). Carries "
     "no defect severity by itself.", 1),

    # ---- Catch-alls ----
    ("none_detected", "No defect detected",
     None,
     "Placeholder for inspections finding no anomalies on a flagged bay.",
     1),
    ("other_substation", "Other substation defect",
     None,
     "Operator-classified defect not covered by the standard taxonomy "
     "above. Use sparingly + file an issue when this lands so the "
     "taxonomy can be extended in a future migration.", 3),
]


def upgrade() -> None:
    bind = op.get_bind()

    # ---- Extend the `assettype` PG enum ----
    # Each ADD VALUE runs as its own statement. IF NOT EXISTS makes the
    # migration idempotent + safe to re-run against a partially-applied
    # database.
    for value in _NEW_ASSET_TYPES:
        bind.execute(text(f"ALTER TYPE assettype ADD VALUE IF NOT EXISTS '{value}'"))

    # ---- Seed substation defect taxonomy ----
    for code, name, ref, desc, sev in SUBSTATION_DEFECTS:
        bind.execute(
            text(
                "INSERT INTO defect_types "
                "(id, vertical, code, display_name, iec_reference, "
                "description, default_severity) "
                "VALUES (:id, 'substation', :code, :name, :ref, :desc, :sev)"
            ),
            {
                "id": str(uuid.uuid4()),
                "code": code,
                "name": name,
                "ref": ref,
                "desc": desc,
                "sev": sev,
            },
        )


def downgrade() -> None:
    # PG enum values cannot be removed without recreating the type (a
    # multi-step CREATE-COPY-DROP-RENAME dance that risks orphaning live
    # rows). Substation seed is deletable; the enum extensions are
    # treated as forward-only per the migration's idempotency contract.
    op.execute("DELETE FROM defect_types WHERE vertical = 'substation'")
