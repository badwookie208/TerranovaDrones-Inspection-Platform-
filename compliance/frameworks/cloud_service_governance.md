# Cloud-Service Governance Framework

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (operational); per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.23 ("Information security for use of cloud services" — closed from **Partial** to **Implemented (basic)** by this framework); twelfth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |
| Companion artefacts | `compliance/agreements/cloud_service_opt_in_template.md` (per-tenant opt-in form); `compliance/audit/cloud_service_vendor_attestations.md` (vendor-attestation checklist). |
| Review cadence | Annual minimum; sooner on any of: vendor publishes a new SOC 2 / ISO 27001 attestation, a tenant requests a sub-service enablement, a tenant terminates an enablement, a vendor breach is identified. |
| Standards referenced | ISO/IEC 27001:2022 A.5.23 (cloud-service governance); ISO/IEC 27001:2022 A.5.19-A.5.22 (supplier relationships, cross-reference); ISO/IEC 27017:2015 (information security for cloud services); ISO/IEC 27018:2019 (PII in public clouds, cross-reference); NIST SP 800-161 Rev 1 (supply-chain risk, cross-reference). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before enabling a cloud sub-service.**

This document is the platform's governance framework for ANY cloud
sub-service organisation that the operator may invoke via the
training-time or inference-time configuration flags documented in
`compliance/frameworks/soc2_type_ii_scope.md` "Sub-service
organisations". It is **NOT** a vendor selection guide and **NOT** a
contractual document; the latter live in
`compliance/agreements/cloud_service_opt_in_template.md` (per-tenant)
and the master agreement / DPA respectively.

---

## Section 1 — Purpose & scope

Per the supplier-relationships framework (added 2026-05-23),
cloud sub-services are one of 15 supplier categories (Category 1).
See `compliance/frameworks/supplier_relationships.md` Section 2 for
the cross-category navigation hub and Section 4 for the
cross-category supplier lifecycle.

### 1.1 Purpose

This document defines the platform's policy for any cloud sub-service
organisation that may be invoked by the operator's training or
inference workflows. The platform's BASELINE posture is **single-
laptop, no cloud surface**; cloud sub-services are **exclusively
opt-in** via documented configuration flags. Without an active
per-tenant opt-in form on file and a corresponding cfg flag set to
true, no platform code path transmits data to any cloud sub-service.

The framework closes ISO/IEC 27001:2022 A.5.23 from **Partial** to
**Implemented (basic)**. The "basic" definition: governance framework
+ per-tenant opt-in form + vendor-attestation checklist + audit-log
integration. **Advanced** (not implemented) would mean automated
cloud-service monitoring tooling (e.g., CASB integration, automated
vendor-attestation expiry alerts).

### 1.2 In scope

- The two cloud sub-services the platform currently supports via an
  opt-in cfg flag (Section 2): Weights & Biases (W&B) experiment
  tracking and MLflow lifecycle / model registry (in its Databricks-
  hosted Managed MLflow form OR self-hosted).
- The per-tenant enablement and disablement procedure (Section 4).
- The vendor risk-assessment criteria applied before the platform
  supports any new cloud sub-service (Section 5).

### 1.3 Out of scope

- **The operator's chosen cloud storage destination for raw imagery**
  (e.g., the operator's S3 / Azure Blob / GCS bucket where mission
  archives live). This is the operator's IT-team scope, not the
  platform's. The platform does not write to that bucket; the
  operator's separate workflow does.
- **The customer's downstream consumer systems** (e.g., a tenant's
  asset-management portal that ingests platform deliverables). The
  platform delivers the artefact; what the customer does with it is
  governed by their own program.
- **Vendor SDKs that consume local artefacts** (DJI Terra, FLIR
  Tools, Pix4D). These are documented in
  `compliance/frameworks/soc2_type_ii_scope.md` "Out of scope" — they
  are not cloud sub-services in the A.5.23 sense.

---

## Section 2 — Current cloud sub-service inventory

The table below enumerates every cloud sub-service the platform
**currently** supports via an opt-in cfg flag. The flag names were
verified against the actual training scripts in `ml/training/` on
2026-05-22 (see Section 2.1 for the per-script verification).

| Sub-service | Vendor | Category | Opt-in flag | Default | Vendor attestations | Data residency | Audit-log integration |
|---|---|---|---|---|---|---|---|
| ML experiment tracking | Weights & Biases Inc. (San Francisco, US) | SaaS | `cfg["use_wandb"]` (boolean gate) + optional `cfg["wandb_project"]` (string; per-domain fallback when unset) — pattern unified across all six training scripts on 2026-05-23 (thirty-second follow-up) | False / unset | SOC 2 Type 2; ISO/IEC 27001:2022; ISO/IEC 27017:2015; ISO/IEC 27018:2019; HIPAA; GDPR alignment; NIST 800-53 support (per the W&B trust portal — `compliance/audit/cloud_service_vendor_attestations.md` for current issued / expiry dates per attestation) | US (multi-region available per vendor; operator must specify in per-tenant opt-in form) | Vendor dashboard logs (operator-pullable from W&B Trust Center); platform records `cloud_service.enabled` / `cloud_service.disabled` events in the per-tenant audit log |
| ML lifecycle / model registry | Databricks Managed MLflow (Databricks, Inc., San Francisco, US) **OR** self-hosted MLflow | SaaS (hosted variant) or self-hosted | `cfg["use_mlflow"]` (boolean gate) + optional `cfg["mlflow_uri"]` (string; MLflow tracking URI when set) — pattern unified across all six training scripts on 2026-05-23 (thirty-second follow-up) | False / unset | Hosted (Databricks): operator must obtain current SOC 2 Type II + ISO 27001 + due-diligence package from the vendor's account team (Databricks does not publish full attestation listings on the public trust portal — `compliance/audit/cloud_service_vendor_attestations.md` for the operator-side request log). Self-hosted: out of scope (operator's IT scope). | Hosted: per Databricks region selected at workspace creation; self-hosted: operator's scope. | Vendor logs (Databricks workspace audit log if hosted); platform records `cloud_service.enabled` / `cloud_service.disabled` events |
| Cloud-stored backups (raw imagery) | Operator-chosen (e.g., AWS S3 / Azure Blob / GCS) | IaaS / SaaS | Operator-side; **outside platform config** (the platform does not write to operator backup buckets) | n/a | Operator's responsibility | Operator-chosen | Operator IT logs — out of scope of platform audit log |

### 2.1 Code-side verification of cfg flag names (2026-05-23 — unified pattern)

The cfg flag names in Section 2 were verified against actual training
scripts. All six training scripts now follow a single unified pattern:
a **boolean gate** (`use_wandb` / `use_mlflow`) is the opt-in switch,
with an **optional string config** (`wandb_project` / `mlflow_uri`)
that takes effect when the gate is on. The string-only implicit-opt-in
pattern that the two agriculture scripts previously used was
consolidated on 2026-05-23 (thirty-second follow-up).

| Training script | Unified cfg keys read (verified by `tests/test_invariants.py` Section N) |
|---|---|
| `ml/training/solar/thermal/hotspot_train.py` | `cfg.get("use_wandb")` + `cfg.get("wandb_project")` (optional) + `cfg.get("use_mlflow")` + `cfg.get("mlflow_uri")` (optional) |
| `ml/training/oil_gas/methane/ogi_train.py` | same unified pattern |
| `ml/training/substation/component_classifier_train.py` | same unified pattern |
| `ml/training/substation/thermal_anomaly_train.py` | same unified pattern |
| `ml/training/agriculture/crop_stress_train.py` | same unified pattern **+ backward-compat bridge** (see below) |
| `ml/training/agriculture/plant_counter_train.py` | same unified pattern **+ backward-compat bridge** (see below) |

**Per-domain default `wandb_project` fallback** (when
`cfg["wandb_project"]` is unset under an active `use_wandb=True` gate):

| Domain | Fallback project name |
|---|---|
| Solar | `tnv-solar-default` |
| Methane | `tnv-methane-default` |
| Substation (both heads) | `tnv-substation-default` |
| Agriculture (both heads) | `tnv-agriculture-default` |

The fallback names are platform-internal defaults; operators are
expected to set an explicit `wandb_project` per-tenant under the
opt-in form (Section 4) before training runs.

**Agriculture backward-compatibility bridge (deprecation; remove after
2026-Q4)**: the two agriculture training scripts include a transitional
shim that preserves the legacy implicit-opt-in pattern. Operator cfg
files that set `mlflow_uri` (or `wandb_project`) without the
corresponding boolean gate continue to work — the bridge treats the
non-empty string as an implicit opt-in and logs a deprecation warning
at WARNING level on every affected training run:

```text
WARNING ml.training.agriculture.crop_stress_train: [deprecated] cfg
has 'mlflow_uri' but not 'use_mlflow'. Implicit MLflow opt-in via
'mlflow_uri' is deprecated; set use_mlflow=True explicitly. Continuing
with implicit opt-in for backward compatibility.
```

The bridge is scheduled for removal after 2026-Q4. Operator IT team
should migrate per-tenant agriculture cfg files to the unified pattern
(add explicit `use_mlflow=True` / `use_wandb=True` alongside the
existing string) before the bridge is removed. The
`compliance/agreements/cloud_service_opt_in_template.md` Section 2
"Cfg flag name" row reflects the unified pattern; the per-tenant
opt-in form no longer captures a "string-vs-boolean" disjunction.

**Test coverage honest scope**: training-script runtime coverage is
zero today because training requires torch + compute, and the platform's
pytest suite is single-laptop pure-Python. The
`tests/test_invariants.py` Section N tests are **static cfg-pattern
checks** (read the source text; assert the four unified cfg keys appear
plus the bridge text in agriculture). They run in well under one
second and do not exercise the training loop itself. The runtime
behaviour was confirmed by a one-shot operator simulation on
2026-05-23 (see `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
thirty-second follow-up "End-to-end exercise" section for the
captured stdout).

### 2.1.1 Cross-reference to DLP egress-channel framework (added 2026-05-23)

The cloud sub-services in the Section 2 inventory are also enumerated
as **channel 6** in the egress-channel inventory of
`compliance/frameworks/data_leakage_prevention.md` (v1.0, 2026-05-23,
Section 2). The two frameworks operate together:

- **This framework** governs the per-tenant enablement / disablement
  procedure for cloud sub-services (default-off; per-tenant opt-in
  form; vendor attestation review within 12 months; audit-log
  corroboration via `cloud_service.enabled` / `cloud_service.disabled`
  events).
- **The DLP framework's Section 2 row 6** governs the per-deliverable
  egress decision once a cloud sub-service has been enabled — the
  channel is documented in the egress inventory so a tenant auditor
  walking the egress matrix can see the cloud sub-service alongside
  the other seven channels.
- **The DLP framework's Section 3 matrix** marks cloud sub-service
  egress as **Prohibited** for `farmer_confidential` (controlling:
  CIPSEA / 7 U.S.C. § 2276 mirror) AND for `BCSI` / `CEII`
  (controlling: NERC CIP-011-3 R1 — BCSI / CEII are categorically
  excluded from the per-tenant opt-in form's Section 4 data-scope
  checklist). This is consistent with the existing rule that "raw
  imagery and detection records MUST NOT flow" to W&B / MLflow
  (per-tenant opt-in form Section 4 explicitly checks NO for both
  rows) — the DLP framework codifies that as the Prohibited verdict
  in the Section 3 matrix.

### 2.2 Vendor API-key handling (added 2026-05-22)

Vendor API keys (W&B `WANDB_API_KEY`, Databricks Managed MLflow
`MLFLOW_TRACKING_TOKEN`) are **stored in the operator's chosen
secrets manager** per `compliance/frameworks/access_control_policy.md`
§3.6 ("Authentication-information storage —
secrets-manager-of-record"). The access-control policy §3.6.1
documents six acceptable secrets managers — Windows DPAPI, Azure
Key Vault, AWS Secrets Manager, HashiCorp Vault, 1Password
Business, Bitwarden Business — each with verified compliance
attestations as of 2026-05-22 and the operator-side selection +
per-tenant scoping workflow at §3.6.2. The platform code reading
from the chosen secrets manager at runtime is a TODO build item
per the §3.6.3 honest-scope statement; today the cfg flags are
off-by-default and no production-secret consumption path exists.
The vendor-API-key rotation cadence remains as documented at
access-control policy §3.3 (typically 90 days for W&B; per
Databricks workspace policy for Managed MLflow).

### 2.3 Vendor IP terms (added 2026-05-23)

The cloud sub-services in the Section 2 inventory each carry
distinct intellectual-property terms that the operator MUST
review per vendor before enabling per-tenant opt-in:

- **W&B (Weights & Biases)**: per its published Enterprise
  Agreement + Terms of Service. The platform-owner retains full
  rights to model checkpoints, experiment metadata, and
  hyperparameter records uploaded to W&B; W&B is granted only the
  limited license needed to provide the service. Training data is
  NEVER uploaded per the per-tenant opt-in form Section 4
  data-scope checklist + the rule reproduced in §2.1.1.
- **Databricks Managed MLflow**: per the Databricks Master Cloud
  Services Agreement + the workspace-specific terms. Same
  posture: platform-owner retains rights to logged artefacts;
  Databricks gets a limited service-delivery license.
- **Cross-reference**: per-vendor IP terms are catalogued in
  `compliance/frameworks/intellectual_property.md` Section 2
  (Class 3 — Drone SDK + camera firmware applies to drone vendors;
  Class 4 — Model checkpoints (cv-ml-produced) applies to anything
  cv-ml-produced that flows to a cloud sub-service). The
  framework's Section 5 cross-license interaction analysis
  documents what changes if the operator later decides to
  redistribute platform-derived artefacts that touched a cloud
  sub-service.

Operator IT lead confirms vendor IP terms during the per-tenant
opt-in flow (Section 4); counsel review required for any IP-
relevant deviation from the vendor's published default terms.

---

## Section 3 — Governance principles

These are the five non-negotiable rules that govern the platform's
cloud-service surface. Each is one sentence.

- **Default off.** Every cloud sub-service is disabled by default;
  explicit per-tenant opt-in required before any data leaves the
  operator's laptop.
- **Per-tenant authorization.** Each enablement requires a counter-
  signed opt-in form (Section 4 below) before the operator may flip
  the cfg flag for that tenant's training run.
- **Vendor attestation review.** Vendor's published SOC 2 / ISO 27001
  / FedRAMP / equivalent attestations must be on file at
  `compliance/audit/cloud_service_vendor_attestations.md` and within
  12 months of issuance before the per-tenant opt-in is valid.
- **Audit-log corroboration.** Every enablement and disablement event
  must emit a `cloud_service.enabled` / `cloud_service.disabled`
  audit-log event with the cfg flag name, tenant_id, vendor, and
  per-tenant opt-in reference.
- **Exit-clean.** Disabling a cloud sub-service must include vendor
  data export + deletion confirmation (vendor-supplied attestation
  that the data has been removed); operator must obtain the
  confirmation and reference it in the disablement event details.

---

## Section 4 — Operator runbook (enablement + disablement)

This section is the step-by-step procedure the operator follows to
enable or disable a cloud sub-service for a specific tenant. It
mirrors the per-incident sub-section structure of
`compliance/runbooks/incident_response.md` §3 and the per-step
structure of `compliance/runbooks/operator_scheduled_deletion_procedure.md`.

### 4.1 Enablement

1. **Tenant authorization check.** Operator confirms the tenant's
   contract or DPA permits cloud sub-service use. The applicable
   clause is **DPA §10 "Cloud sub-services"** (added 2026-05-22 by
   the twelfth follow-up). DPA §10 explicitly enumerates the
   tenant's authorisation: "Tenant authorises platform to use the
   following cloud sub-services: ____ (see opt-in forms ____)". If
   DPA §10 is blank or names a different sub-service, **halt and
   escalate to counsel** before proceeding.

2. **Vendor attestation refresh.** Operator obtains current vendor
   attestations from the vendor's trust portal:
   - W&B: https://wandb.ai/site/security (publicly visible attestation
     summary); Trust Center artifact requests via the vendor's
     enterprise account team.
   - Databricks (Managed MLflow): no full public attestation listing
     — operator must obtain the SOC 2 Type II report + Enterprise
     Security Guide from the Databricks account team.

   Update `compliance/audit/cloud_service_vendor_attestations.md` row
   for the vendor with attestation issued-date and expiry-date. If
   any attestation is older than 12 months OR has expired, **halt and
   escalate to counsel** — the per-tenant opt-in is not valid against
   an expired attestation.

3. **Counter-signed opt-in form.** Operator + tenant counter-sign the
   per-tenant opt-in form at
   `compliance/agreements/cloud_service_opt_in_template.md`. The
   form's number (`OPT-IN-YYYY-MM-DD-<seq>`) is the reference that
   the audit-log event (step 4) and the DPA §10 fill-in both cite.

4. **Emit `cloud_service.enabled` audit event.** Before flipping the
   cfg flag, the operator emits the enablement audit event from a
   Python REPL or short script:

   ```python
   from pathlib import Path
   from tnv.audit_log import emit

   site_dir = Path("sites/<tenant-slug>-<date>")

   emit(
       site_dir,
       event_type="cloud_service.enabled",
       severity="notice",
       tenant_id="<tenant-id>",
       site_id="<site-id-or-aggregate>",
       mission_id="<mission-id-or-aggregate>",
       domain="platform",
       actor="operator:<name>",
       details={
           "cfg_flag_name": "<one of: use_wandb | use_mlflow | wandb_project | mlflow_uri>",
           "vendor": "<one of: weights_and_biases | databricks_managed_mlflow | self_hosted_mlflow>",
           "opt_in_form_reference": "OPT-IN-YYYY-MM-DD-<seq>",
           "vendor_attestation_summary": "<witness statement — e.g. 'SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 on file per vendor trust portal 2026-05-22; full report on request from vendor account team'>",
           "effective_date": "<YYYY-MM-DD>",
           "training_run_scope": "<e.g. 'all training runs for tenant X starting YYYY-MM-DD' OR 'one-shot run R-12345'>",
       },
   )
   ```

5. **Flip the cfg flag.** Operator sets the cfg flag in the per-tenant
   training config to `True` (for boolean flags) OR to the appropriate
   string (for the agriculture-style flags). The training run from
   step 4's `training_run_scope` is the first run permitted to emit
   to the sub-service.

### 4.2 Disablement

1. **Trigger.** One of:
   - **Contract termination** — the tenant terminates the master
     agreement / DPA. (Cross-reference DPA §9 termination clause
     and the destruction-certificate procedure at
     `compliance/runbooks/operator_scheduled_deletion_procedure.md`.)
   - **Attestation expiry** — the vendor's SOC 2 / ISO 27001 expires
     and the vendor has not yet published a renewal. (Cross-reference
     Section 3 "Vendor attestation review" — the per-tenant opt-in is
     invalid against an expired attestation; the operator must disable
     until the attestation is renewed.)
   - **Vendor breach** — the vendor discloses a material security
     incident. (Cross-reference `compliance/runbooks/incident_response.md`
     §E "Software / system" — vendor-side incidents are routed through
     the IR runbook.)
   - **Tenant request** — the tenant requests disablement (whether or
     not the contract continues).

2. **Flip the cfg flag off.** Operator sets the cfg flag in the
   per-tenant training config to `False` (boolean) OR removes the
   string (agriculture-style). Operator verifies no training run is
   **currently** consuming the sub-service before proceeding to step 3.

3. **Vendor data export.** Operator initiates vendor data export:
   - W&B: project export via `wandb.Api().runs(...)` or the UI "Export
     to CSV / JSON" controls; download the project artefacts to the
     operator's local archive.
   - Managed MLflow / self-hosted MLflow: registry export via the
     MLflow `mlflow.MlflowClient().search_runs(...)` API + bulk
     download of model artefacts.

   Verify receipt: SHA-256 the exported archive and record it for the
   disablement event details.

4. **Vendor deletion request + attestation.** Operator submits a
   deletion request to the vendor:
   - W&B: via the W&B Trust Center "Delete my data" workflow OR via
     direct email to the vendor's privacy contact (typically
     `privacy@wandb.com`).
   - Managed MLflow: via the Databricks account team; cite the
     workspace ID + the tenant scope.

   Obtain a written attestation of deletion from the vendor. Reference
   number, recipient, and date go into the disablement event details.

5. **Emit `cloud_service.disabled` audit event.**

   ```python
   emit(
       site_dir,
       event_type="cloud_service.disabled",
       severity="notice",
       tenant_id="<tenant-id>",
       site_id="<site-id-or-aggregate>",
       mission_id="<mission-id-or-aggregate>",
       domain="platform",
       actor="operator:<name>",
       details={
           "cfg_flag_name": "<one of: use_wandb | use_mlflow | wandb_project | mlflow_uri>",
           "vendor": "<one of: weights_and_biases | databricks_managed_mlflow | self_hosted_mlflow>",
           "tenant_id": "<tenant-id>",
           "disablement_trigger": "<one of: contract_terminated | attestation_expired | vendor_breach | tenant_request>",
           "vendor_deletion_attestation_reference": "<vendor's reference number or email-thread ID>",
           "effective_disable_date": "<YYYY-MM-DD>",
           "opt_in_form_reference": "OPT-IN-YYYY-MM-DD-<seq>",
           "data_export_sha256": "<hex>",
       },
   )
   ```

6. **Update opt-in form status.** Operator updates the per-tenant
   opt-in form status to `terminated` and files a copy alongside the
   destruction certificates at
   `compliance/agreements/destruction_certificates/issued/`
   (`<TODO: create the directory on first issuance>`).

   If the cloud sub-service's data export becomes part of the
   destruction-certificate evidence chain (i.e., the tenant is also
   terminating the master agreement and a destruction certificate is
   being issued for the on-premises data), reference the cloud-export
   archive's SHA-256 in the certificate's Annex A scope manifest.

---

## Section 5 — Vendor risk assessment criteria

A checklist for ANY new cloud sub-service the platform may consider
supporting. **If a candidate vendor fails any one criterion, the
sub-service is NOT eligible for platform support without per-tenant
counsel review.**

| # | Category | Acceptance criterion |
|---|---|---|
| 1 | Vendor attestations | SOC 2 Type II **or** ISO/IEC 27001 (2013 or 2022) attestation issued within the preceding 12 months; FedRAMP Moderate if any in-scope tenant operates in federal-adjacent space (e.g., a federal-utility customer, a DOE program). |
| 2 | Data residency | Vendor publishes the region in which customer data is stored and processed; the region must match the strictest tenant's domicile (e.g., for an EU tenant, the vendor must offer an EU region). |
| 3 | Sub-processor disclosure | Vendor publishes a sub-processor list and commits in writing to notify the operator ≥30 days before any change. |
| 4 | Audit log access | Vendor exposes access / activity logs (workspace audit log, API call log, deletion log) that the operator can pull on demand, ideally via an API. |
| 5 | Termination clause | ≤90-day data deletion after contract termination, with written attestation. |
| 6 | Breach notification | Vendor commits in writing to notify the operator within the strictest applicable state-law clock — typically ≤72 hours (cross-reference `compliance/jurisdictions/us_state_breach_notification_matrix.md` per-state clocks). |

### 5.1 Pass/fail verdict for the two currently-supported sub-services

| Sub-service | Vendor | Criterion 1 (attestations) | Criterion 2 (residency) | Criterion 3 (sub-processor) | Criterion 4 (audit log) | Criterion 5 (termination) | Criterion 6 (breach notice) | Verdict |
|---|---|---|---|---|---|---|---|---|
| W&B | Weights & Biases Inc. | **Pass** — SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 published on https://wandb.ai/site/security | Pass (multi-region; US default; operator must specify in opt-in form) | Pass (vendor maintains sub-processor list; notice in customer terms) | Pass (W&B Trust Center exposes activity logs) | Operator must confirm per Enterprise Agreement | Operator must confirm per Enterprise Agreement | **Eligible** for platform support; per-tenant opt-in required |
| Databricks Managed MLflow | Databricks, Inc. | **Conditional** — Databricks publishes SOC 2 Type II + ISO 27001 + HIPAA + FedRAMP per the trust portal narrative but the full attestation listing is gated behind the due-diligence package; operator must obtain on request from the vendor's account team and update the vendor-attestation-checklist file | Pass (per Databricks region selected at workspace creation) | Conditional (sub-processor list available in due-diligence package) | Pass (workspace audit log + Unity Catalog audit log) | Operator must confirm per Enterprise Agreement | Operator must confirm per Enterprise Agreement | **Eligible (conditional)** for platform support; per-tenant opt-in requires the operator to have obtained the due-diligence package |

The "Conditional" verdict for Databricks is honest: most of the
attestations exist (publicly stated by the vendor) but the **issued-
date / expiry-date evidence** is gated behind the account-team
due-diligence-package request. Operator must complete that request
before the per-tenant opt-in is valid.

---

## Section 6 — Honest scope statement

- This document is a sales-engineering reference; **not legal advice**.
  Per-tenant DPA + counsel review required before enabling a cloud
  sub-service.
- **"Implemented (basic)"** means: framework + per-tenant opt-in
  template + vendor-attestation checklist + audit-log integration.
  **"Advanced"** would mean automated cloud-service monitoring tooling
  (e.g., CASB integration, automated vendor-attestation expiry alerts,
  per-API-call DLP inspection on outbound traffic to the sub-service),
  which the platform does not have today and is not in scope for the
  single-laptop platform posture.
- The platform's BASELINE posture (no cloud surface) is **preserved**
  unless and until a per-tenant opt-in is on file AND the cfg flag is
  flipped for the corresponding training run. Neither condition alone
  enables the surface.
- The platform does NOT auto-route any data to W&B or MLflow. The
  `cfg.get("use_wandb")` / `cfg.get("use_mlflow")` boolean gates are
  the unified opt-in switches consulted at the top of every training
  script; `cfg.get("wandb_project")` / `cfg.get("mlflow_uri")` are
  optional string config that takes effect only when the corresponding
  gate is on. The agriculture backward-compat bridge (Section 2.1)
  preserves the legacy implicit-opt-in path under a logged deprecation
  warning until the bridge is removed after 2026-Q4. In all cases, if
  the gate is unset or falsy AND no legacy string is present the
  sub-service is not touched.
- The framework documents the **gating posture**, not an active
  integration. The platform's primary code paths (inference, ingest,
  detection, deliverable generation) do not touch the cloud at all.

---

## Section 7 — Document control

### 7.1 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-22
- **Next scheduled review**: 2027-05-22 (annual minimum); earlier on
  any of: a new attestation publication by W&B or Databricks; a new
  candidate cloud sub-service for platform support; a vendor breach
  affecting either currently-supported sub-service; a per-tenant
  opt-in or disablement event.

### 7.2 Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial framework. Closes ISO/IEC 27001:2022 A.5.23 from **Partial** to **Implemented (basic)**. Inventory of 2 currently-supported cloud sub-services (W&B + Managed MLflow / self-hosted MLflow). Vendor risk assessment criteria with 6 acceptance criteria. Per-tenant opt-in template + vendor-attestation checklist as companion artefacts. Two new audit-log event types: `cloud_service.enabled` and `cloud_service.disabled`. Verified cfg-flag names across all six training scripts; documented the agriculture-vs-rest flag-style divergence (`use_wandb` boolean vs `wandb_project` string). W&B attestations verified against https://wandb.ai/site/security on 2026-05-22; Databricks attestations require operator to obtain due-diligence package from account team (not publicly enumerated). |
| v1.1 | 2026-05-23 | `cv-ml` agent | Thirty-second follow-up — cfg-flag pattern consolidation. The agriculture-vs-rest flag-style divergence documented in v1.0 was closed: all six training scripts now follow a single unified pattern (boolean gate `use_wandb` / `use_mlflow` + optional string config `wandb_project` / `mlflow_uri`). Section 2.1 verification table rewritten to read identically per row; per-domain `wandb_project` fallback names added (`tnv-{solar,methane,substation,agriculture}-default`). Agriculture scripts carry a transitional backward-compatibility bridge that logs a deprecation warning when an operator cfg file uses the legacy implicit-opt-in pattern (`mlflow_uri` / `wandb_project` without the boolean gate); bridge removed after 2026-Q4. Static cfg-pattern coverage added in `tests/test_invariants.py` Section N (8 new tests; 166 → 174 total, all passing in < 1 s). No new audit-log event types; no removal of W&B / MLflow integration. Per-tenant opt-in form Section 2 "Cfg flag name" row refreshed to drop the boolean-vs-string disjunction. |

### 7.3 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Platform owner | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Operator IT lead | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/agreements/cloud_service_opt_in_template.md` — the
  per-tenant fill-in form this framework gates on.
- `compliance/frameworks/access_control_policy.md` §3.3 (vendor
  API-key identity material) + §3.6 (secrets-manager-of-record
  list) — the storage anchor for the vendor API keys this
  framework references in Section 2.2.
- `compliance/audit/cloud_service_vendor_attestations.md` — the
  vendor-attestation checklist this framework maintains.
- `compliance/agreements/data_processing_addendum_template.md` §10 —
  the DPA clause authorising cloud sub-service use per-tenant.
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.23 — the
  ISO control closed by this framework.
- `compliance/frameworks/soc2_type_ii_scope.md` "Sub-service
  organisations" — the SOC 2 sibling reference; updated 2026-05-22 to
  reference this framework.
- `compliance/audit_log_retention.md` — retention class for the two
  new `cloud_service.*` event types.
- `compliance/audit/per_tenant_trigger_surface.md` — per-tenant audit
  framework; "cloud sub-service exposure" added as a new dimension by
  the twelfth follow-up.
- `compliance/runbooks/operator_scheduled_deletion_procedure.md` —
  the destruction-certificate procedure that the disablement step 6
  cross-references when the cloud-export archive becomes part of the
  evidence chain.
- `tnv/audit_log.py` — `KNOWN_EVENT_TYPES` registers the two new
  event types (extended from 15 to 17 by the twelfth follow-up).
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` twelfth
  follow-up — parent audit document recording this deliverable.
