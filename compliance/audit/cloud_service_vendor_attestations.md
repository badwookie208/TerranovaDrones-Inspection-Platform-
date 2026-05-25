# Cloud Sub-Service Vendor Attestation Checklist

| Field | Value |
|---|---|
| Document version | v1.0 — 2026-05-22 |
| Document owner | `compliance` agent |
| Authoring trigger | `compliance/frameworks/cloud_service_governance.md` Section 3 "Vendor attestation review"; twelfth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |
| Review cadence | Per-vendor row reviewed at least annually OR within 30 days of a vendor publishing a new attestation, whichever is sooner. |
| Update authority | Updates to a vendor row require operator confirmation that the attestation was verified against the vendor's published trust portal OR obtained from the vendor's account team. Date-of-verification goes into the "Last review date" column. |

## Preamble — read first

**Operational reference; not legal advice.** This file is the
platform's per-vendor attestation registry. Every per-tenant opt-in
(`compliance/agreements/cloud_service_opt_in_template.md`) Section 3
"Vendor attestation references" cites a row in this file as
evidence that the vendor's attestations are current at the time of
the opt-in.

If a vendor's attestation is expired OR older than 12 months from
issuance, the operator **MAY NOT** counter-sign a new per-tenant
opt-in citing that attestation — the operator must wait for the
vendor to publish a refresh and update this file first.

---

## Section 1 — Vendor inventory (currently-supported sub-services)

The two vendors below are the only cloud sub-service organisations
the platform currently supports via an opt-in cfg flag (per
`compliance/frameworks/cloud_service_governance.md` Section 2).

### 1.1 Weights & Biases Inc.

| Field | Value |
|---|---|
| **Vendor name** | Weights & Biases Inc. |
| **Vendor jurisdiction** | San Francisco, US |
| **Parent company** | Independent (Weights & Biases Inc. is a private company; reported acquisition by CoreWeave announced 2025; subsequent attestation references may use CoreWeave's trust portal at trust.coreweave.com — operator confirms vendor identity at each refresh) |
| **Service category** | ML experiment tracking (SaaS) |
| **Cfg flag in platform code** | `cfg["use_wandb"]` (boolean — substation / solar / methane training scripts) OR `cfg["wandb_project"]` (string — agriculture training scripts); see `compliance/frameworks/cloud_service_governance.md` Section 2.1 for per-script verification |
| **Vendor trust portal URL** | https://wandb.ai/site/security (publicly visible attestation summary); detailed artifacts via https://trust.coreweave.com/ (request-gated) per the vendor's 2025 portal migration |

**Currently-on-file attestations** (verified 2026-05-22 against the
vendor's published trust portal):

| Attestation type | Status (per vendor page) | Issued date | Expiry date | Source URL |
|---|---|---|---|---|
| SOC 2 Type 2 | Published as "compliant" on vendor security page | **Operator must obtain on request** from vendor's compliance team — the public security page lists the attestation but does not publish issued/expiry dates | n/a | https://wandb.ai/site/security |
| ISO/IEC 27001:2022 | Published as a current ISO certification | **Operator must obtain certificate number + dates on request** from vendor's compliance team | n/a | https://wandb.ai/site/security |
| ISO/IEC 27017:2015 (cloud services controls) | Published as a current ISO certification | **Operator must obtain on request** | n/a | https://wandb.ai/site/security |
| ISO/IEC 27018:2019 (PII in public clouds) | Published as a current ISO certification | **Operator must obtain on request** | n/a | https://wandb.ai/site/security |
| HIPAA | Published as "compliant" | n/a (HIPAA is not a certification regime) | n/a | https://wandb.ai/site/security |
| GDPR alignment | Published as "GDPR requirements for personal information processing" | n/a (GDPR is not a certification regime) | n/a | https://wandb.ai/site/security |
| NIST 800-53 support | Published as "NIST 800-53 compliance support" | n/a (NIST 800-53 is a control catalogue, not an attestation) | n/a | https://wandb.ai/site/security |
| FedRAMP Moderate / High | **Not published** | n/a | n/a | n/a — if a tenant requires FedRAMP, escalate; W&B does not publish FedRAMP attestation as of 2026-05-22 verification |
| CCPA-specific statement | **Not separately published** | n/a | n/a | n/a — covered partially via the GDPR alignment claim; counsel review required for CA-tenant exposure |

**Last review date**: 2026-05-22

**Next review due**: 2027-05-22 (12 months from last review; sooner
if W&B publishes a refresh or migrates the trust portal hosting)

**Tenants currently opted in**: _(none — the platform has no live
tenants as of 2026-05-22)_; list of opt-in form references will be
populated as opt-ins are counter-signed.

**Known issues / waivers**:

- The W&B trust portal lists attestations as "compliant" but does
  not publish issued-date / expiry-date / report-ID metadata on the
  public-facing page. The operator MUST obtain the SOC 2 Type 2
  report (with audit period dates) and the ISO 27001:2022 certificate
  number (with issue + expiry dates) from the W&B account team / Trust
  Center via request workflow BEFORE counter-signing a per-tenant
  opt-in. Update the issued / expiry columns above on receipt of the
  artifacts.
- The 2025 corporate change (CoreWeave acquisition / Trust Center
  migration) may shift the canonical trust portal URL from
  `wandb.ai/site/security` to `trust.coreweave.com`. The operator
  confirms the URL at each refresh.
- No FedRAMP attestation. If a tenant requires FedRAMP Moderate (e.g.,
  a federal-utility customer), the per-tenant opt-in is NOT eligible
  for support without per-tenant counsel review and a documented
  waiver in this file's "Known issues / waivers" row.

### 1.2 Databricks, Inc. (Managed MLflow)

| Field | Value |
|---|---|
| **Vendor name** | Databricks, Inc. |
| **Vendor jurisdiction** | San Francisco, US |
| **Parent company** | Independent |
| **Service category** | ML lifecycle / model registry (SaaS — Managed MLflow + Unity Catalog Model Registry) |
| **Cfg flag in platform code** | `cfg["use_mlflow"]` (boolean — substation / solar / methane training scripts) OR `cfg["mlflow_uri"]` (string — agriculture training scripts); see `compliance/frameworks/cloud_service_governance.md` Section 2.1 |
| **Vendor trust portal URL** | https://www.databricks.com/trust + https://www.databricks.com/trust/compliance (overview pages); the full attestation listing is gated behind the **due-diligence package** — operator must request from the account team |

**Currently-on-file attestations** (verified 2026-05-22 — note that
Databricks gates the full attestation listing behind the due-diligence
package; rows below reflect the publicly stated certifications, with
issued/expiry to be back-filled from the package):

| Attestation type | Status (per vendor page) | Issued date | Expiry date | Source URL |
|---|---|---|---|---|
| SOC 2 Type II | Publicly stated; full report available via account team request ("Customers can reach out to your Databricks account team for copies of our Enterprise Security Guide and SOC 2 Type II report") | **Operator must obtain on request** | **Operator must obtain on request** | https://www.databricks.com/trust/compliance |
| ISO/IEC 27001 | Publicly stated as part of the vendor's "common compliance documents" set | **Operator must obtain certificate number + dates on request** | **Operator must obtain on request** | https://www.databricks.com/trust/compliance |
| HIPAA | Publicly stated as available where applicable (industry-specific configuration) | n/a (HIPAA is not a certification regime) | n/a | https://www.databricks.com/trust/compliance |
| FedRAMP Moderate / High | Databricks publishes FedRAMP-aligned offerings; **operator must confirm with account team** whether the specific Managed MLflow / Unity Catalog Model Registry SKU in the tenant's region is FedRAMP-attested | **Operator must obtain on request** | **Operator must obtain on request** | https://www.databricks.com/trust/compliance |
| PCI-DSS | Publicly stated as available where applicable | **Operator must obtain on request** | **Operator must obtain on request** | https://www.databricks.com/trust/compliance |
| GDPR | Publicly stated as a compliance commitment | n/a (GDPR is not a certification regime) | n/a | https://www.databricks.com/trust/compliance |

**Last review date**: 2026-05-22

**Next review due**: 2027-05-22 (12 months from last review; sooner
on any new attestation publication)

**Tenants currently opted in**: _(none)_

**Known issues / waivers**:

- Databricks does NOT enumerate attestations on the public-facing
  trust portal. The operator MUST request the **due-diligence package**
  from the Databricks account team. The package typically includes:
  the SOC 2 Type II report, ISO certifications, annual pen-test
  confirmation letter, sub-processor list, and Enterprise Security
  Guide. Update the issued / expiry columns above on receipt.
- Until the due-diligence package is on file, any per-tenant opt-in
  citing Databricks Managed MLflow is **NOT VALID** — the framework's
  Section 3 "Vendor attestation review" principle fails for lack of
  evidence.
- For **self-hosted MLflow** (operator runs MLflow on operator-owned
  infrastructure), the attestation review is **operator's IT scope**,
  not the vendor's. The opt-in form's Section 3 should reference the
  operator's own IT-team attestation file in that case.

---

## Section 2 — Template row for future vendors

When the platform considers supporting a new cloud sub-service, copy
the template below into Section 1, fill in, and run the vendor risk
assessment in
`compliance/frameworks/cloud_service_governance.md` Section 5 before
counter-signing the first per-tenant opt-in.

### 2.X `<vendor-name>`

| Field | Value |
|---|---|
| **Vendor name** | _____________________________________________ |
| **Vendor jurisdiction** | _____________________________________________ |
| **Parent company** | _____________________________________________ (or "Independent" if not a subsidiary) |
| **Service category** | _____________________________________________ (e.g., "ML experiment tracking", "object storage", "model serving") |
| **Cfg flag in platform code** | _____________________________________________ (the actual code-side flag name; operator confirms against `grep` of the relevant module) |
| **Vendor trust portal URL** | _____________________________________________ |

**Currently-on-file attestations**:

| Attestation type | Status | Issued date | Expiry date | Source URL |
|---|---|---|---|---|
| SOC 2 Type II | | | | |
| ISO/IEC 27001 (2013 or 2022) | | | | |
| ISO/IEC 27017 | | | | |
| ISO/IEC 27018 | | | | |
| FedRAMP Moderate / High | | | | |
| HIPAA | | | | |
| PCI-DSS | | | | |
| GDPR | | | | |
| Additional attestations | | | | |

**Last review date**: `<YYYY-MM-DD>`

**Next review due**: `<YYYY-MM-DD>` (12 months from last review)

**Tenants currently opted in**: _(empty by default)_

**Known issues / waivers**: _(empty by default)_

**Vendor risk assessment verdict** (per
`compliance/frameworks/cloud_service_governance.md` Section 5 — six
criteria; circle Pass/Fail per criterion; one Fail = NOT ELIGIBLE
without counsel review):

| Criterion | Verdict | Note |
|---|---|---|
| 1. Attestations within 12 months | Pass / Fail | |
| 2. Data residency matches strictest tenant | Pass / Fail | |
| 3. Sub-processor disclosure | Pass / Fail | |
| 4. Audit log access | Pass / Fail | |
| 5. ≤90-day termination deletion attestation | Pass / Fail | |
| 6. ≤72h breach notification commitment | Pass / Fail | |
| **Overall verdict** | Eligible / Eligible (conditional) / Not eligible | |

---

## Section 3 — Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial vendor-attestation checklist. Two vendors enumerated: Weights & Biases Inc. (W&B trust portal verified; SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 + HIPAA + GDPR + NIST 800-53 publicly stated; issued/expiry dates require operator-side request from vendor compliance team — flagged as "operator must obtain"). Databricks, Inc. (trust portal does not enumerate attestations publicly — operator must obtain due-diligence package from account team; SOC 2 Type II + ISO 27001 + HIPAA + FedRAMP + PCI-DSS + GDPR publicly stated as available). No tenants currently opted in. Template row added for future vendors. |

---

## Cross-references

- `compliance/frameworks/cloud_service_governance.md` — the
  governance framework that this checklist supports.
- `compliance/agreements/cloud_service_opt_in_template.md` Section
  3 — the per-tenant opt-in's "Vendor attestation references" rows
  cite this file as the source of truth.
- `compliance/frameworks/soc2_type_ii_scope.md` "Sub-service
  organisations" — the SOC 2 sibling reference.
- `compliance/jurisdictions/us_state_breach_notification_matrix.md` —
  per-state breach-notification clocks that inform Criterion 6
  ("≤72h breach notification commitment") in the vendor risk
  assessment.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` twelfth
  follow-up — parent audit document recording this deliverable.
