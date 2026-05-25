# Sub-Processor List — Per-Tenant Template

| Field | Value |
|---|---|
| Tenant name | `<TENANT-NAME>` |
| DPA reference | `<DPA reference number / effective date>` |
| List version | `v1.0` |
| Last updated | `<YYYY-MM-DD>` |
| Issuer | TerranovaDrones, Inc. ("Platform") |
| Derived from | `compliance/audit/supplier_register.md` (master register), filtered per `compliance/frameworks/supplier_relationships.md` Section 6 procedure |

## Preamble — read first

**Operational reference; not legal advice.** This list is the
**customer-facing sub-processor list** delivered under DPA §6
(sub-processors) and §10 (cloud sub-services). It is derived from
the master supplier register at
`compliance/audit/supplier_register.md`, filtered to vendors that
touch this Tenant's data per the supplier-relationships framework
Section 6 derivation procedure.

This list is **per-tenant**. A vendor that is "enabled" for
Tenant A may be "disabled" for Tenant B — the per-tenant opt-in
status governs inclusion, not the master register alone.

The Tenant authorises continued use of the sub-processors listed
below by counter-signing this list at the foot of the document.
Counter-signature expires per the cadence stated in the DPA
(typically: annually, or on the issuance of a refreshed list,
whichever is sooner).

---

## Sub-processor rows

For each vendor active for this Tenant, the operator IT team
completes one row:

| # | Vendor name | Category (per master register) | Scope (what Tenant data the vendor touches) | Jurisdiction (vendor incorporation; data residency region) | Attestation summary (as of last review) |
|---|---|---|---|---|---|
| 1 | `<Vendor Name>` | `<1 — Cloud sub-service (ML experiment tracking)>` | `<e.g., training metrics + training config + model checkpoints; never raw imagery or detection records>` | `<e.g., US (San Francisco); data residency US-only per tenant DPA §10 fill-in>` | `<e.g., SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018; expiry per `compliance/audit/cloud_service_vendor_attestations.md`>` |
| 2 | `<Vendor Name>` | `<5 — Monitoring / SIEM>` | `<e.g., platform audit log ingestion (operator-side; no per-tenant detection records)>` | `<e.g., US; operator IT team's deployment region>` | `<attestation summary>` |
| 3 | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |

### Sub-processor scope filtering — Section 6 derivation rationale

The following supplier register rows are **excluded** from this
Tenant's list per Section 6 step 2 (vendors not touching tenant
data):

- `<e.g., pip-audit — scope is platform-pinned Python deps, not tenant data>`
- `<e.g., Microsoft Windows 11 — operator's underlying OS, not tenant data>`
- `<e.g., Microsoft Edge — operator's review UI client, not tenant data>`
- `<additional exclusions per operator IT team>`

---

## Notification of changes

The Platform notifies Tenant of any change to this list **at
least 30 days** before the change is effective (consistent with
the supplier-relationships framework Section 4.1 onboarding
criterion 3 sub-processor disclosure expectation). Tenant has a
contractual right of objection per DPA §6.

A change includes:

- A new sub-processor added to the list (a new vendor is enabled
  for Tenant's data).
- A sub-processor removed from the list (a vendor is disabled per
  the supplier-relationships framework Section 4.3 decommissioning
  procedure).
- A material change in a sub-processor's scope, jurisdiction, or
  attestation status.

---

## Counter-signature

By counter-signing below, the Tenant authorises continued use of
the sub-processors listed above under the master DPA.

**Tenant counter-signature**:

- Tenant name: `<TENANT-NAME>`
- Tenant authorised signatory: `<Name / Title>`
- Signature: ______________________________
- Date: `<YYYY-MM-DD>`

**Platform counter-signature**:

- Platform: TerranovaDrones, Inc.
- Platform authorised signatory: `<Name / Title>`
- Signature: ______________________________
- Date: `<YYYY-MM-DD>`

**Expiry**: this list is valid until `<YYYY-MM-DD>` (typically
12 months from counter-signature date) OR until the Platform
delivers a refreshed list per the "Notification of changes"
clause above, whichever is sooner.

---

## Cross-references

- `compliance/frameworks/supplier_relationships.md` Section 6 —
  the derivation procedure that filters the master supplier
  register into this per-tenant list.
- `compliance/audit/supplier_register.md` — the master register
  this list derives from.
- `compliance/agreements/data_processing_addendum_template.md`
  §6 (sub-processors) + §10 (cloud sub-services) — the master
  DPA clauses this list discharges.
- `compliance/frameworks/cloud_service_governance.md` §4 — the
  per-tenant opt-in procedure that drives the `enabled` /
  `disabled` opt-in status for Category 1 cloud sub-services.
