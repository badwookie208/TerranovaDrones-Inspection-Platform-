# Per-Tenant Cloud Sub-Service Opt-In Form (Template)

| Field | Value |
|---|---|
| Template version | v1.0 — 2026-05-22 |
| Template owner | `compliance` agent |
| Authoring trigger | `compliance/frameworks/cloud_service_governance.md` Section 4.1 step 3 — the counter-signed opt-in form that gates enablement of any cloud sub-service for a tenant. |
| Companion artefacts | `compliance/frameworks/cloud_service_governance.md` (framework + runbook); `compliance/audit/cloud_service_vendor_attestations.md` (vendor-attestation evidence). |
| Form lifecycle | Once counter-signed: file the form at `compliance/agreements/cloud_service_opt_ins/<form-number>.md` (`<TODO: create the directory on first issuance>`). On termination (per Section 4.2 of the governance doc), update status to `terminated` and file alongside the destruction certificates if applicable. |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before counter-signing this form.**

This form is the per-tenant authorisation that gates enablement of a
cloud sub-service for a specific tenant. Without a fully counter-
signed copy on file AND a corresponding DPA §10 line item, the
operator MAY NOT flip the cfg flag that enables the sub-service for
the tenant's training runs.

The form is **time-bounded** (12 months by default; the
"Effective date" and "Expiry date" rows control). A renewal requires
a fresh counter-signed form referencing the prior form's number.

---

## Section 1 — Header

| Field | Value |
|---|---|
| **Form number** | `OPT-IN-YYYY-MM-DD-<seq>` (operator assigns at draft time; the date is the draft date) |
| **Tenant name** | _____________________________________________ |
| **Tenant legal name (for signature)** | _____________________________________________ |
| **DPA reference** | DPA executed `<YYYY-MM-DD>`; §10 line item for this sub-service: ____________________ (the corresponding line in DPA §10 that authorises this sub-service in the tenant's specific contract) |
| **Operator entity** | TerranovaDrones, Inc. ("Operator") |
| **Date of issuance** | `<YYYY-MM-DD>` |
| **Prior form (if renewal)** | `OPT-IN-<prior-number>` (blank if this is the initial opt-in) |

---

## Section 2 — Sub-service identification

| Field | Value |
|---|---|
| **Vendor name** | _____________________________________________ (e.g., "Weights & Biases Inc." OR "Databricks, Inc." OR "Self-hosted MLflow — operator-managed") |
| **Vendor jurisdiction** | _____________________________________________ (e.g., "San Francisco, US" for both vendors above) |
| **Service category** | _____________________________________________ (one of: "ML experiment tracking" / "ML lifecycle / model registry" / "Other — describe") |
| **Cfg flag name (boolean gate)** | _____________________________________________ (one of: `use_wandb` / `use_mlflow`. The unified boolean gate consolidated across all six training scripts on 2026-05-23 — see `compliance/frameworks/cloud_service_governance.md` Section 2.1.) |
| **Cfg string config (optional under the gate)** | _____________________________________________ (one of: `wandb_project` (string — W&B project name; default `tnv-<domain>-default` if unset) / `mlflow_uri` (string — MLflow tracking URI). Leave blank to accept the per-domain fallback default for `wandb_project`. The string config is only consulted when the boolean gate above is true. **Agriculture transitional note**: agriculture cfg files that set the string without the boolean gate continue to work under the 2026-Q4 deprecation bridge; a WARNING is logged per training run and the operator is expected to migrate the cfg file to the unified pattern before bridge removal.) |
| **Scope of cfg flag** | _____________________________________________ (e.g., "all training runs for tenant X starting YYYY-MM-DD" OR "one-shot run R-12345 only") |
| **Data flowing to vendor** | (See Section 4 for the data scope checklist.) |

---

## Section 3 — Vendor attestation references

The operator confirms the vendor's attestations are currently on file
at `compliance/audit/cloud_service_vendor_attestations.md`. The
specific attestations relied upon by this opt-in:

| Attestation type | Reference (report ID / certificate number / URL) | Issued date | Expiry date | Source |
|---|---|---|---|---|
| SOC 2 Type II | _________________________ | `<YYYY-MM-DD>` | `<YYYY-MM-DD>` | Vendor trust portal URL: _____________________________________________ |
| ISO/IEC 27001 (2013 or 2022) | _________________________ | `<YYYY-MM-DD>` | `<YYYY-MM-DD>` | Vendor trust portal URL: _____________________________________________ |
| ISO/IEC 27017 (cloud-services controls, if applicable) | _________________________ | `<YYYY-MM-DD>` | `<YYYY-MM-DD>` | Vendor trust portal URL: _____________________________________________ |
| ISO/IEC 27018 (PII in clouds, if applicable) | _________________________ | `<YYYY-MM-DD>` | `<YYYY-MM-DD>` | Vendor trust portal URL: _____________________________________________ |
| FedRAMP Moderate or High (if applicable) | _________________________ | `<YYYY-MM-DD>` | `<YYYY-MM-DD>` | Vendor trust portal URL: _____________________________________________ |
| HIPAA (if applicable) | _________________________ | n/a | n/a | Vendor trust portal URL: _____________________________________________ |
| Additional attestations | _____________________________________________ | | | |

**Validity check**: every attestation row above MUST have an issued
date within the 12 months preceding the "Date of issuance" of this
form (Section 1). If any required row is older than 12 months OR
expired, this opt-in is **not valid** until the vendor refreshes the
attestation; **halt** and update the vendor-attestation-checklist
file before counter-signing.

---

## Section 4 — Data scope

Identify what data flows to the vendor under this opt-in. **CHECK
the rows that apply; explicitly mark NO for the rows that do not.**

For W&B and MLflow, the typical answer is "training metrics + config
files only; never raw imagery and never detection records".

| Data category | Flows to vendor? | Notes |
|---|---|---|
| Training **metrics** (loss curves, accuracy, learning-rate schedule, GPU utilisation, etc.) | [ ] Yes / [ ] No | Standard for W&B + MLflow opt-ins |
| Training **config files** (hyperparameters, dataset paths, model architecture summary) | [ ] Yes / [ ] No | Standard for W&B + MLflow opt-ins |
| **Model checkpoints / weights** (the trained model artefact) | [ ] Yes / [ ] No | Common for MLflow model-registry opt-ins; uncommon for W&B-only opt-ins |
| **Training-data samples / thumbnails** (representative input examples) | [ ] Yes / [ ] No | Discouraged; if Yes, tenant must confirm tenant data is not in the samples |
| **Raw imagery** (operator's mission-uploaded JPEG / TIFF / etc.) | [ ] **No** (default) — should never flow to W&B / MLflow | If Yes, **halt and escalate to counsel** — this is a contract-breaking scope |
| **Detection records** (the per-detection JSON output of `tnv/<domain>.py`) | [ ] **No** (default) — should never flow to W&B / MLflow | If Yes, **halt and escalate to counsel** |
| **Audit-log lines** (the `<site_dir>/analysis/audit_log.jsonl` content) | [ ] **No** (default) | The audit log is the platform's per-tenant evidence chain; it must not be replicated to a third-party vendor |
| Other (describe) | [ ] Yes / [ ] No — describe: _____________________________________________ | |

---

## Section 5 — Retention

| Field | Value |
|---|---|
| **Vendor's stated retention period** (per the vendor's published data-handling policy) | _____________________________________________ (e.g., "indefinite while project remains active; deleted within 90 days of project deletion request" for W&B) |
| **Tenant's mid-contract deletion right** | [ ] Tenant may request mid-contract deletion of specific runs / projects (vendor honours per their policy). [ ] Tenant deletion only at termination of the opt-in. |
| **Operator's quarterly export cadence** | [ ] Operator exports vendor-side data to local archive quarterly (recommended). [ ] No quarterly export (vendor is the system of record for this scope). |

---

## Section 6 — Exit procedure

Termination of this opt-in follows
**`compliance/frameworks/cloud_service_governance.md` Section 4.2
"Disablement"** in full. The six-step disablement procedure is
incorporated by reference and not re-printed here. Operator and
tenant acknowledge:

- The operator will export vendor-side data before disablement (step
  4.2.3 of the governance doc).
- The operator will obtain a written vendor deletion attestation
  (step 4.2.4).
- The `cloud_service.disabled` audit event (step 4.2.5) will reference
  this opt-in form's number.
- This opt-in form's status will be updated to `terminated` and the
  form filed alongside any contemporaneous destruction certificate
  (step 4.2.6).

---

## Section 7 — Authorization signatures

Both parties counter-sign below. The form is NOT valid until **both**
the Tenant Authorised Representative and the Operator have signed,
AND an independent witness has counter-signed.

### 7.1 Tenant authorisation

| Field | Value |
|---|---|
| Tenant authorised representative — printed name | _____________________________________________ |
| Tenant authorised representative — title | _____________________________________________ |
| Tenant authorised representative — signature | _____________________________________________ |
| Date signed | `<YYYY-MM-DD>` |

### 7.2 Operator authorisation

| Field | Value |
|---|---|
| Operator — printed name | _____________________________________________ |
| Operator — title | _____________________________________________ |
| Operator — signature | _____________________________________________ |
| Date signed | `<YYYY-MM-DD>` |

### 7.3 Witness counter-signature

The witness must be independent of both the Tenant authorised
representative AND the operator who flips the cfg flag (typically:
operator IT lead, compliance lead, or the tenant's external counsel).

| Field | Value |
|---|---|
| Witness — printed name | _____________________________________________ |
| Witness — title / role | _____________________________________________ |
| Witness — signature | _____________________________________________ |
| Date signed | `<YYYY-MM-DD>` |

---

## Section 8 — Effective date + expiry date

| Field | Value |
|---|---|
| **Effective date** | `<YYYY-MM-DD>` (the date from which the operator may flip the cfg flag for this tenant; must be on or after the latest of the three signature dates in Section 7) |
| **Expiry date** | `<YYYY-MM-DD>` (default: 12 months from the Effective date) |
| **Renewal procedure** | A renewal requires a fresh opt-in form referencing this form's number in Section 1's "Prior form" row. Renewal must be counter-signed BEFORE the Expiry date above; otherwise the cfg flag must be flipped off on the Expiry date until a renewal is in place. |
| **Early termination** | Either party may terminate per the master agreement; on termination, the disablement procedure in Section 6 runs immediately. |

---

## Section 9 — Status (operator updates over the form's lifecycle)

| Status | Date set | Notes |
|---|---|---|
| `draft` | `<YYYY-MM-DD>` | Initial draft prepared by operator |
| `tenant_signed` | `<YYYY-MM-DD>` | Tenant Section 7.1 signature received |
| `operator_signed` | `<YYYY-MM-DD>` | Operator Section 7.2 signature added |
| `witnessed` | `<YYYY-MM-DD>` | Witness Section 7.3 counter-signature received |
| `active` | `<YYYY-MM-DD>` | Effective date reached; cfg flag may be flipped |
| `terminated` | `<YYYY-MM-DD>` | Disablement procedure complete; form filed alongside destruction certificate if applicable |
| `voided` (rare) | `<YYYY-MM-DD>` | Form voided pre-effective-date for cause; reason: _____________________________________________ |

---

## Section 10 — Audit-log references

The audit log records two events tied to this form. The operator
back-fills these references after the events are emitted.

| Event | Emitted at | Audit-log line reference |
|---|---|---|
| `cloud_service.enabled` (governance doc §4.1 step 4) | `<YYYY-MM-DD HH:MM:SS UTC>` | `<site_dir>/analysis/audit_log.jsonl` line number or grep anchor: _____________________________________________ |
| `cloud_service.disabled` (governance doc §4.2 step 5) | `<YYYY-MM-DD HH:MM:SS UTC>` | `<site_dir>/analysis/audit_log.jsonl` line number or grep anchor: _____________________________________________ |

The two events together are the audit-trail evidence that the
sub-service was active during the period bounded by the events'
timestamps. A regulator inquiry can verify the bound by reading the
two events from the source audit log without needing access to the
data that flowed to the vendor.

---

## Cross-references

- `compliance/frameworks/cloud_service_governance.md` — the parent
  framework and runbook this form implements.
- `compliance/audit/cloud_service_vendor_attestations.md` — the
  vendor-attestation evidence backing Section 3.
- `compliance/agreements/data_processing_addendum_template.md` §10 —
  the DPA clause that authorises cloud sub-service use per-tenant.
- `tnv/audit_log.py` — `cloud_service.enabled` and
  `cloud_service.disabled` event types.
- `compliance/runbooks/operator_scheduled_deletion_procedure.md` —
  if disablement coincides with contract termination, the
  destruction-certificate procedure picks up the on-premises
  destruction track.
