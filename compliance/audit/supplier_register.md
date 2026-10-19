# Supplier Register — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Register version | v1.1 — 2026-10-16 |
| Document owner | Operator IT lead |
| Authoring trigger | `compliance/frameworks/supplier_relationships.md` Section 5; twenty-second follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |
| Update authority | Updates to any per-supplier row require operator IT lead confirmation; per-category review cadence per supplier-relationships framework Section 4.2 (quarterly). |
| Last updated | 2026-10-16 — Categories 17–22 added for the production platform suppliers in use since the 2026-06-26 go-live (attestations not yet obtained); Category 4 Dependabot row set active. |
| Total active suppliers | **Added 2026-10-16**: six core production suppliers (Categories 17–22 — Render, AWS S3, Clerk, Sentry, GitHub, Mapbox; attestation copies not on file) and Dependabot (Category 4) set active. The May 2026 counts below are otherwise unchanged: 1 active (W&B; pre-populated from `compliance/audit/cloud_service_vendor_attestations.md`); 1 adopted training-data source (GWHD authors / CC-BY 4.0 per ADR-0006); 25 recommended / per-deployment-selected (Categories 2 / 3 / 4 / 5 / 7 / 8 / 9 / 10 / 11 / 13 / 14); 1 placeholder (Databricks Managed MLflow — not yet active per tenant) |

## Preamble — read first

**Operational reference; not legal advice.** This file is the
platform's per-vendor active register. It is the **sub-processor
list** that customers will ask for under DPA §6 (sub-processors)
and §10 (cloud sub-services); the customer-facing list is derived
from this register per the supplier-relationships framework
Section 6.

The register is **maintained by the operator IT team**. The
platform's commitment is to the format (per the supplier-
relationships framework Section 5) and the per-category review
cadence (quarterly minimum); the row contents are operator-IT-team
attested per quarterly review.

Rows pre-populated with `<recommended>` are NOT active per-tenant
opt-in entries — they are the per-deployment-selected pool the
operator IT team chooses from for the corresponding category. Only
rows with `opt_in_status: enabled` (Categories 1 / 5 / 6 / 10-cloud),
`status: core (all tenants)` (Categories 17–22 — production platform
suppliers, in use for every tenant with no opt-in; added 2026-10-16)
OR `status: active` (Categories 2 / 3 / 4 / 7 / 8 / 9 / 11 / 13 /
14) flow into the customer-facing sub-processor list per the
framework Section 6 filter procedure.

---

## Category 1 — Cloud sub-services (ML / experiment tracking)

Cross-reference: `compliance/frameworks/cloud_service_governance.md`
§2 + `compliance/audit/cloud_service_vendor_attestations.md`.

| Vendor | Category | Risk level | Contract start | Attestation expiry | Last review | Next review | Opt-in status | Notes |
|---|---|---|---|---|---|---|---|---|
| Weights & Biases Inc. | 1 — Cloud sub-service (ML experiment tracking) | High when enabled | n/a (no tenant opted in yet) | Operator must obtain on request from vendor compliance team (SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 publicly stated; issued/expiry require vendor request) | 2026-05-22 | 2026-08-22 (quarterly cadence) | `disabled` (no tenants opted in as of 2026-05-23) | Per `compliance/audit/cloud_service_vendor_attestations.md` §1.1. 2025 corporate change: CoreWeave acquisition. No FedRAMP — federal-utility tenants requiring FedRAMP MUST escalate. |
| Databricks, Inc. (Managed MLflow) | 1 — Cloud sub-service (ML lifecycle / model registry) | High when enabled | n/a (no tenant opted in yet) | Operator must obtain due-diligence package from account team | 2026-05-22 | 2026-08-22 | `disabled` (placeholder — not yet active per tenant) | Per `compliance/audit/cloud_service_vendor_attestations.md` §1.2. Trust portal does NOT enumerate attestations publicly — package required. |

## Category 2 — Secrets managers

Cross-reference: `compliance/frameworks/access_control_policy.md`
§3.6 (six-vendor inventory).

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| Microsoft Windows DPAPI | 2 — Secrets manager | High | `<recommended; per-deployment selection>` | Inherits Windows OS attestations; no DPAPI-specific SOC 2 / ISO 27001 | 2026-05-22 | OS-level attestation is the anchor. |
| Microsoft Azure Key Vault | 2 — Secrets manager | High | `<recommended; per-deployment selection>` | SOC 1 + SOC 2 Type 2 + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP High + HIPAA + HITRUST | 2026-05-22 | Verified per `access_control_policy.md` §3.6.1. |
| AWS Secrets Manager | 2 — Secrets manager | High | `<recommended; per-deployment selection>` | SOC 1 + SOC 2 + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP Moderate / High + HIPAA + PCI DSS | 2026-05-22 | Reports via AWS Artifact under NDA. |
| HashiCorp Vault | 2 — Secrets manager | High | `<recommended; per-deployment selection>` | SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 | 2026-05-22 | Vault Enterprise has FIPS 140-2 evaluation. |
| 1Password Business | 2 — Secrets manager | High | `<recommended; per-deployment selection>` | SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 + ISO 27701 + HIPAA + GDPR + DORA | 2026-05-22 | Trust Center: `https://trust.1password.io/`. |
| Bitwarden Business | 2 — Secrets manager | High | `<recommended; per-deployment selection>` | SOC 2 Type 2 + SOC 3 + ISO 27001:2022 (achieved 2025-03) + GDPR + CCPA + HIPAA | 2026-05-22 | Reports under NDA via vendor. |

## Category 3 — Privileged Access Management (PAM) tools

Cross-reference: `compliance/frameworks/access_control_policy.md`
§6.5 (seven-vendor inventory).

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| CyberArk PAM | 3 — PAM tool | High | `<recommended; per-deployment selection>` | SOC 2 Type 2 + FedRAMP High (EPM + Workforce Identity); Common Criteria for Vault / PSM / PSMP / CPM / PVWA | 2026-05-23 | ISO 27001 not in vendor's public trust statements — operator must request. |
| BeyondTrust Privileged Remote Access | 3 — PAM tool | High | `<recommended; per-deployment selection>` | SOC 2 Type 2 + ISO/IEC 27001 + ISO/IEC 27701 | 2026-05-23 | Full reports under NDA. |
| Microsoft Entra PIM | 3 — PAM tool | High | `<recommended; per-deployment selection>` | SOC 1 + SOC 2 Type 2 + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP High + HIPAA + HITRUST | 2026-05-23 | Reports via Service Trust Portal under NDA. |
| HashiCorp Boundary | 3 — PAM tool | High | `<recommended; per-deployment selection>` | ISO/IEC 27001:2022 + ISO 27017 + ISO 27018 (in scope); SOC 2 Type 2 covers HCP managed services | 2026-05-23 | Boundary-specific SOC 2 attestation under NDA. |
| Teleport | 3 — PAM tool | High | `<recommended; per-deployment selection>` | SOC 2 Type 2 + ISO/IEC 27001 + HIPAA | 2026-05-23 | Trust portal: `https://trust.goteleport.com/`. |
| AWS IAM Identity Center + Session Manager | 3 — PAM tool | High | `<recommended; per-deployment selection>` | SOC 1 + SOC 2 + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP High + HIPAA + PCI DSS | 2026-05-23 | Reports via AWS Artifact under NDA. |
| Azure AD PIM | 3 — PAM tool (legacy alias of Microsoft Entra PIM) | High | `<recommended; per-deployment selection>` | Same as Microsoft Entra PIM | 2026-05-23 | Legacy naming alias for the same product. |

## Category 4 — Software Composition Analysis (SCA)

Cross-reference: `compliance/frameworks/vulnerability_management.md`
§2 (five-tool inventory).

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| pip-audit (PyPA — Python Packaging Authority) | 4 — SCA tool | Medium | **active** (pinned in `requirements.txt`) | OSS (Apache 2.0); no vendor attestations applicable (OSS-community supply-chain risk pattern) | 2026-05-23 | Recommended default. `pip-audit==2.10.0` pinned. |
| osv-scanner (Google OSS Security Team) | 4 — SCA tool | Medium | `<recommended alternative; per-deployment selection>` | OSS (Apache 2.0) | 2026-05-23 | Multi-ecosystem alternative. |
| GitHub Dependabot | 4 — SCA tool | Medium | **active since 2026-06-26** (`.github/dependabot.yml`: weekly, `pip` at repo root + `github-actions`) | Inherits GitHub's compliance program (SOC 2 + ISO 27001) — not obtained | 2026-10-16 | **Coverage gap**: watches the desktop `requirements.txt` only, not `terranova/backend/pyproject.toml` nor the frontend npm packages; GitHub Dependabot *alerts* and secret scanning are disabled on the repository (API check 2026-10-16). |
| Snyk Open Source | 4 — SCA tool | Medium | `<recommended alternative; per-deployment selection>` | SOC 2 Type 2 + ISO 27001 (Snyk Ltd) | 2026-05-23 | Commercial alternative. |
| Sonatype Nexus IQ | 4 — SCA tool | Medium | `<recommended alternative; per-deployment selection>` | SOC 2 Type 2 + ISO 27001 (Sonatype) | 2026-05-23 | Enterprise alternative. |

## Category 5 — Monitoring / SIEM backends

Cross-reference: `compliance/frameworks/monitoring_activities.md`
§4 (seven-vendor inventory).

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| Splunk Inc. (Enterprise / Cloud) | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | SOC 2 Type II + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP Moderate + HIPAA + PCI DSS | 2026-05-23 | Full reports gated behind due-diligence package. |
| Datadog Inc. | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | SOC 2 Type II + ISO 27001 + ISO 27017 + ISO 27018 + HIPAA + FedRAMP Moderate + PCI DSS | 2026-05-23 | Full reports under NDA via Trust Center. |
| Microsoft Sentinel | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | SOC 1 + SOC 2 Type II + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + ISO 27701 + FedRAMP High + HIPAA + HITRUST | 2026-05-23 | Reports under NDA via Service Trust Portal. |
| Elastic NV (Elastic Stack) | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | SOC 2 Type II + ISO 27001 | 2026-05-23 | Full reports gated. |
| Grafana Labs (Loki) | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | SOC 2 Type II + ISO 27001 | 2026-05-23 | Full reports gated. |
| Wazuh Inc. | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | Self-hosted: no vendor SOC 2 (OSS); Wazuh Cloud: operator must obtain | 2026-05-23 | Honest note per `monitoring_activities.md` §4.1 row 6. |
| Sumo Logic Inc. | 5 — Monitoring / SIEM | High | `<recommended; per-deployment selection>` | SOC 2 Type II + SOC 3 + ISO 27001 + FedRAMP Moderate + HIPAA + PCI DSS | 2026-05-23 | Full reports gated. |

## Category 6 — Cloud storage (deliverable egress)

Cross-reference: `compliance/frameworks/data_leakage_prevention.md`
§2 channel 4.

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| Microsoft OneDrive / SharePoint | 6 — Cloud storage | Medium-High | `<recommended; per-tenant DPA §11 selection>` | Per Microsoft 365 / SharePoint compliance program (SOC 1 / 2 / 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP) | 2026-05-23 | Per-tenant DPA §11 captures the vendor + tenant policy. |
| Google Drive (Workspace) | 6 — Cloud storage | Medium-High | `<recommended; per-tenant DPA §11 selection>` | SOC 2 + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP High | 2026-05-23 | Per-tenant DPA §11. |
| Dropbox Business | 6 — Cloud storage | Medium-High | `<recommended; per-tenant DPA §11 selection>` | SOC 2 Type II + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + HIPAA | 2026-05-23 | Per-tenant DPA §11. |
| Box, Inc. | 6 — Cloud storage | Medium-High | `<recommended; per-tenant DPA §11 selection>` | SOC 1 + SOC 2 + SOC 3 + ISO 27001 + ISO 27017 + ISO 27018 + FedRAMP High + HIPAA + PCI DSS | 2026-05-23 | Per-tenant DPA §11. |
| Customer-specified (tenant's own portal) | 6 — Cloud storage | Per tenant | `<per-tenant>` | Per tenant | n/a | Customer onboarding documents the portal as the per-tenant channel. |

## Category 7 — Penetration testing / code review

Cross-reference: `compliance/frameworks/independent_security_review_roadmap.md`
§4 (six selection criteria).

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| TBD | 7 — Pen-test / code review | High | `<not yet engaged>` | n/a — no engagement yet | n/a | Per `independent_security_review_roadmap.md` §2 status summary: **0/6 review dimensions completed**. |

## Category 8 — Drone hardware + SDK

Cross-reference: `compliance/frameworks/supplier_relationships.md`
§3.1 (NEW).

| Vendor | Category | Risk level | Status | NDAA / sanctions sensitivity | Last review | Notes |
|---|---|---|---|---|---|---|
| DJI (Shenzhen DJI Sciences and Technologies Ltd.) | 8 — Drone hardware + SDK | Medium | `<operator's fleet — per-tenant verification required>` | **NDAA-RESTRICTED** under ASDA 2023 + FY25 NDAA Section 1709 + DoD 1260H list; federal-procurement-restricted 2025-12-22 onward. Commercial use legal today. | 2026-05-23 | Operator IT team verifies per-tenant. |
| Skydio Inc. (X10 / X10D) | 8 — Drone hardware + SDK | Medium | `<operator's fleet — per-tenant selection>` | **NDAA-COMPLIANT**. X10D on Blue UAS Cleared List. | 2026-05-23 | FedRAMP authorisation varies by SKU — operator verifies. |
| Autel Robotics (EVO Max 4T) | 8 — Drone hardware + SDK | Medium | `<operator's fleet — per-tenant verification required>` | **AMBIGUOUS** — FY25 NDAA Section 1709 names Autel; treat as NDAA-restricted for federal-procurement-bound tenants. | 2026-05-23 | Operator IT team verifies. |
| Parrot SA (Anafi USA) | 8 — Drone hardware + SDK | Medium | `<operator's fleet — per-tenant selection>` | **NDAA-COMPLIANT** (Anafi USA variant). | 2026-05-23 | Blue UAS Cleared List for prior variants. |

## Category 9 — Camera + thermal sensor hardware

Cross-reference: `compliance/frameworks/supplier_relationships.md`
§3.2 (NEW).

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| Teledyne FLIR LLC | 9 — Camera + thermal sensor | Medium | `<operator's fleet — per-deployment selection>` | Teledyne corporate-level compliance; ITAR-controlled for higher-resolution cores | 2026-05-23 | Per supplier-relationships §3.2. |
| MicaSense / AgEagle | 9 — Camera + multispectral sensor | Medium | `<operator's fleet — per-deployment selection>` | AgEagle corporate-level compliance | 2026-05-23 | Per supplier-relationships §3.2. |
| Sentera Inc. | 9 — Camera + multispectral sensor | Medium | `<operator's fleet — per-deployment selection>` | Corporate-level compliance only | 2026-05-23 | Per supplier-relationships §3.2. |
| DJI Zenmuse thermal payloads | 9 — Camera + thermal sensor | Medium | `<operator's fleet — per-tenant verification required>` | NDAA-restricted (inherits Category 8 DJI posture) | 2026-05-23 | Operator IT team verifies. |
| Workswell s.r.o. (GIS-320 OGI) | 9 — Camera + thermal sensor (OGI) | Medium | `<operator's fleet — per-deployment selection>` | EU GDPR alignment | 2026-05-23 | Methane domain — paired with EPA OOOOb regulator-anchored 100 kg/hr super-emitter threshold. |

## Category 10 — Photogrammetry / processing software

Cross-reference: `compliance/frameworks/supplier_relationships.md`
§3.3 (NEW).

| Vendor | Category | Risk level | Status | Sanctions sensitivity | Last review | Notes |
|---|---|---|---|---|---|---|
| Pix4D SA (Switzerland) | 10 — Photogrammetry software | Medium | `<operator's fleet — per-deployment selection>` | None known | 2026-05-23 | Pix4Dcloud variant moves into Category 1 treatment. |
| DJI Terra | 10 — Photogrammetry software | Medium | `<operator's fleet — per-tenant verification required>` | NDAA-restricted (inherits Category 8 DJI posture) | 2026-05-23 | Per supplier-relationships §3.3. |
| Agisoft LLC (Metashape) | 10 — Photogrammetry software | Medium | `<operator's fleet — per-tenant verification required>` | **Russia-incorporated (St. Petersburg); OFAC-screening sensitivity for federal-utility / federal-program tenants.** | 2026-05-23 | Operator IT team + tenant counsel verify. Not on OFAC SDN list as of 2026-05-23. |
| OpenDroneMap (OSS community) | 10 — Photogrammetry software | Medium | `<recommended alternative; per-deployment selection>` | OSS — supply-chain risk via Category 11 | 2026-05-23 | Apache 2.0. |
| Bentley Systems (iTwin Capture Modeler / ContextCapture) | 10 — Photogrammetry software | Medium | `<operator's fleet — per-deployment selection>` | None known | 2026-05-23 | Cloud variant moves into Category 1 treatment. |

## Category 11 — Python runtime dependencies (pinned)

Cross-reference: `requirements.txt` +
`compliance/frameworks/vulnerability_management.md`.

| Vendor | Category | Risk level | Status | Attestation summary | Last review | Notes |
|---|---|---|---|---|---|---|
| Pinned Python deps (all of `requirements.txt`) | 11 — Python runtime deps | Medium | **active** (pinned) | OSS-community supply-chain risk (no vendor attestations applicable per-package); SCA tooling per Category 4 (pip-audit==2.10.0) is the governance surface | 2026-05-23 | Operator IT team runs weekly pip-audit per `vulnerability_management.md` §3A. |

## Category 12 — Operating system

| Vendor | Category | Risk level | Status | Notes |
|---|---|---|---|---|
| Microsoft Windows 11 | 12 — Operating system | Low | `<operator's IT-team policy>` | Out of platform scope; operator-managed patching. |

## Category 13 — Insurance carriers

| Vendor | Category | Risk level | Status | Notes |
|---|---|---|---|---|
| TBD — Cyber liability | 13 — Insurance | High | `<platform-owner + broker scope>` | Per `independent_security_review_roadmap.md` §4 criterion 4 ($1M minimum professional indemnity for pen-test engagements). |
| TBD — Errors & Omissions | 13 — Insurance | High | `<platform-owner + broker scope>` | Per-tenant DPA may require higher (e.g., NERC CIP-008-6 substation tenant $5M+). |
| TBD — Aviation / drone-operator liability | 13 — Insurance | High | `<operator + broker scope>` | Per Part 107 operator's broker. |

## Category 14 — Audit firms (SOC 2 / ISO 27001)

Cross-reference: `compliance/frameworks/independent_security_review_roadmap.md`
§2.

| Vendor | Category | Risk level | Status | Notes |
|---|---|---|---|---|
| TBD — SOC 2 Type II auditor | 14 — Audit firm | High | `<not yet engaged>` | Per `independent_security_review_roadmap.md` §2 (SOC 2 Type II row — "Scoped but not commissioned"). |
| TBD — ISO 27001 certification body | 14 — Audit firm | High | `<not yet engaged>` | Per `independent_security_review_roadmap.md` §2 (ISO 27001 row — "Mapped but not commissioned"). |

## Category 15 — Web browser

| Vendor | Category | Risk level | Status | Notes |
|---|---|---|---|---|
| Microsoft Edge / Google Chrome / Mozilla Firefox | 15 — Web browser | Low | `<operator's IT-team policy>` | Out of platform scope; for Streamlit review UI client. |

## Category 16 — Training-data sources

Cross-reference: `compliance/frameworks/intellectual_property.md`
§4.2 (per-dataset license posture); `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`
(IRSAD MIT adoption — solar precedent);
`docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md`
(agriculture candidate-enumeration framework);
`docs/adr/ADR-0006-gwhd-adoption.md` (agriculture Stage 1 GWHD
adoption). This category was implicit in the v1.0 register (per
supplier-relationships framework §7.4 review-cadence trigger "a
new supplier category added (15 → 16+)"); it is made explicit by
ADR-0006's adoption of GWHD as the first agriculture real-data
training source.

| Vendor | Category | Risk level | Status | License + NDA / DPA | Last review | Notes |
|---|---|---|---|---|---|---|
| GWHD authors (David et al. 2020; international collaboration — INRAE / NAU / University of Tokyo / University of Saskatchewan / Rothamsted Research / Arvalis Institut du Végétal + further partners per the published Plant Phenomics paper) | 16 — Training-data source | Medium | **active** (adopted per `docs/adr/ADR-0006-gwhd-adoption.md`; `Status: Accepted`, 2026-05-23) | **CC-BY 4.0** verified verbatim against `https://spj.science.org/doi/10.34133/2020/3521852` + arXiv 2005.02162 ("The dataset is released under the Attribution License (CC BY 4.0)"). **No NDA, no DPA, no per-tenant negotiation** — public-hosted CC-BY 4.0. Attribution discipline required on every derived artefact per CC-BY 4.0 §3(a)(1) — the David et al. (2020) citation MUST appear in MANIFEST.json + model card metrics + customer-facing deliverables when the head reaches `-prod`. | 2026-05-23 | Distribution channel: `http://www.global-wheat.com/` + Kaggle competition channel + Dataset Ninja mirror. **Per-deployment review TBD**: at the moment of operator IT lead onboarding for a specific deployment, re-verify the CC-BY 4.0 posture is unchanged per supplier-relationships framework §4.2 quarterly cadence + the IP framework "Triggered review" cadence (upstream license change in any dataset). Honest scope: wheat-only crop coverage; pipeline-validation first-adoption per ADR-0006 Honest scope section. |

---

## Categories 17–22 — Production platform suppliers (added 2026-10-16)

The platform has been a hosted multi-tenant SaaS since 2026-06-26
(`render.yaml`; `docs/operator/runbooks/render-deploy.md`). These
suppliers process **every tenant's data with no per-tenant opt-in** and
therefore belong on the customer-facing sub-processor list (framework
Section 6). **No contract, DPA or attestation is on file for any of
them** — the rows record what the repo shows and what must be obtained.
Nine-column format as Category 1.

**Disclosure does not wait for attestations.** A sub-processor must be
on the customer-facing list whether or not its attestation copy is on
file; the `Attestation expiry` cell records what is published and that
the copy is still to be obtained. The DPA template §6 defaults to ≥30
days' notice before enabling a sub-processor — these six have been in
use since 2026-06-26, so check whether any signed DPA carries that clause
and give notice if it does. High-risk rows with nothing on file carry a
30-day next-review date to obtain the attestation.

| Vendor | Category | Risk level | Contract start | Attestation expiry | Last review | Next review | Opt-in status | Notes |
|---|---|---|---|---|---|---|---|---|
| Render Services, Inc. | 17 — Hosting / PaaS | High | 2026-06-26 (go-live; terms accepted in-dashboard, copy not on file) | provider-published (SOC 2 Type II on request); **copy not on file — obtain** | 2026-10-16 | 2026-11-15 (30-day: obtain attestation) | core (all tenants) | Backend web, report worker, frontend web, managed Postgres 15 (`render.yaml`). Region Oregon, inferred from the database host — no `region:` key. Single region, no failover. Database public endpoint allow-listed `0.0.0.0/0` by declaration (#872), TLS + password. Holds all tenant records. |
| Amazon Web Services, Inc. (S3) | 18 — Platform storage + off-site backup | High | 2026-06-26 | provider-published via AWS Artifact (SOC 1/2/3, ISO 27001/27017/27018); **copy not on file — obtain** | 2026-10-16 | 2026-11-15 (30-day: obtain attestation) | core (all tenants) | Two buckets (`render-deploy.md` §1d): private backup bucket (weekly `pg_dump`); storage bucket for reports, photos, orthomosaics (presigned, 900 s) with the `orgs/*` logo prefix public. One IAM user with static keys serves both and the GitHub backup runner. **Region recorded inconsistently** (`us-west-2` in incident-response.md vs `us-east-1` in the restore runbook) — the truth is in the `S3_REGION` / `AWS_DEFAULT_REGION` secrets; record it. No lifecycle rule on the storage bucket; no encryption-at-rest setting recorded. |
| Clerk, Inc. | 19 — Identity provider | High | 2026-06-26 | provider-published; **copy not on file — obtain** | 2026-10-16 | 2026-11-15 (30-day: obtain attestation) | core (all tenants) | All customer, staff and pilot identities, e-mails, sessions, MFA policy and invitations (`CLERK_*` env; `@clerk/nextjs`). Webhooks Svix-signed into the backend. Password / MFA / session policy are dashboard settings not recorded in the repo. Measured 2026-10-19: Organizations feature NOT enabled on the production application; sign-up Invite-only. |
| Functional Software, Inc. (Sentry) | 20 — Error monitoring | Medium | 2026-06-26 | provider-published; **copy not on file — obtain** | 2026-10-16 | 2027-01-14 | core (all tenants) | Backend (`sentry-sdk[fastapi]`, `send_default_pii = False`, 10 % traces in prod) and frontend (`@sentry/nextjs`, source maps uploaded, hidden from the bundle). Org `terranova-drones-llc`. Error payloads may carry request context. Retention is Sentry-side, not recorded. |
| GitHub, Inc. | 21 — Source hosting / CI / backup runner | High | not recorded (repository predates go-live) | provider-published (SOC 2 / ISO 27001); **copy not on file — obtain** | 2026-10-16 | 2026-11-15 (30-day: obtain attestation) | core (all tenants) | Private repository; Actions CI; Dependabot (Category 4); the weekly-backup runner holds `BACKUP_DATABASE_URL` and the AWS keys as Actions secrets and **processes tenant data in transit** (the full `pg_dump` stream passes through the runner). Branch protection hardened 2026-10-19: seven CI checks required, enforced for admins, force-push and deletion blocked; no required reviews (single maintainer). Dependabot alerts enabled 2026-10-19; secret scanning not available on this repository tier. |
| Mapbox, Inc. | 22 — Mapping / tiles | Medium | not recorded | provider-published; **copy not on file** | 2026-10-16 | 2027-01-14 | core (all tenants) | Public browser token (`NEXT_PUBLIC_MAPBOX_TOKEN`); receives map viewport requests from customer browsers — **viewport coordinates reveal site / substation locations**, sensitive under CIP / CEII, hence Medium; no tenant records. |

**Also in use, not yet rowed (confirm, then add)**: a TiTiler tile service
(`NEXT_PUBLIC_TITILER_BASE_URL`; host not in the repo; receives
orthomosaic URLs), PostHog (optional, skipped when the key is blank;
`identify(userId, …)` when on), an SMTP relay (none configured as of
2026-09-08), the Slack webhook for feedback and lead alerts, and the DNS
registrar for `terranovadronesplatform.com`.

## Change log

| Version | Date | Change |
|---|---|---|
| v1.1 | 2026-10-16 | Categories 17–22 added for the production platform suppliers in use since the 2026-06-26 go-live (`status: core (all tenants)`, added to the Section-6 filter); Category 4 Dependabot set active with its coverage gap; preamble filter extended. Trigger: ISO control-map re-map (PRs #877 / #878). |


| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial register pre-populated per the supplier-relationships framework Section 5 format. Two Category 1 vendors (W&B — verified, opt-in disabled; Databricks Managed MLflow — placeholder). Six secrets-manager candidates (Category 2). Seven PAM-tool candidates (Category 3). One active SCA tool (pip-audit) + four alternatives (Category 4). Seven monitoring-backend candidates (Category 5). Five cloud-storage candidates (Category 6). Category 7 + 14 marked TBD per the independent-security-review roadmap. Four drone-hardware vendors (Category 8) with NDAA Section 1709 sensitivities documented. Five camera / thermal sensor vendors (Category 9). Five photogrammetry-software vendors (Category 10) with Agisoft OFAC-screening sensitivity documented. Categories 11 / 12 / 13 / 15 pre-populated with status markers. |
| v1.1 | 2026-05-23 | `compliance` agent | Category 16 (Training-data sources) added per `docs/adr/ADR-0006-gwhd-adoption.md` (Stage 1 first-adoption of GWHD as the agriculture plant-counter real-data training source). Single row: GWHD authors / CC-BY 4.0 / no NDA / public-hosted / per-deployment review TBD. Front-matter "Total active suppliers" updated to reflect the adopted training-data source. |

---

## Cross-references

- `compliance/frameworks/supplier_relationships.md` — the
  governance framework that this register supports.
- `compliance/frameworks/cloud_service_governance.md` §2 — Category
  1 sub-services + their cfg flags.
- `compliance/audit/cloud_service_vendor_attestations.md` — the
  per-vendor attestation registry the Category 1 rows above
  reference for issued / expiry dates.
- `compliance/agreements/sub_processor_list_template.md` — the
  per-tenant fill-in template derived from this register per
  the supplier-relationships framework Section 6.
- `compliance/agreements/data_processing_addendum_template.md` §6
  (sub-processors) + §10 (cloud sub-services) + §11 (DLP egress)
  — the per-tenant contractual anchors.
