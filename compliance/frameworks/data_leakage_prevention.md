# Data Leakage Prevention (DLP) — Egress-Channel Framework

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.8.12 ("Data leakage prevention" — closed from **Partial** to **Implemented (basic)** by this framework); eighteenth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The A.8.12 verdict was flagged at the close of the seventeenth follow-up (PAM-brokering posture) as the next-most-tenant-questionnaire-visible Partial verdict; this framework closes it. |
| Companion artefacts | `compliance/frameworks/access_control_policy.md` (per-tenant authorised-recipient list — Section 2 Tenant row); `compliance/frameworks/cloud_service_governance.md` (cloud sub-service egress — Section 2 row 6); `compliance/agreements/data_processing_addendum_template.md` §11 (per-tenant fill-in for approved channels, sensitivity-class default, recipient list, audit-log access — added by this framework); `compliance/agreements/destruction_certificate_template.md` (post-physical-media sanitisation procedure); `compliance/audit/per_tenant_trigger_surface.md` §4 (pseudonymisation safe-harbour eligibility for the Pseudonymised sensitivity class); `compliance/runbooks/incident_response.md` §C.1 / §C.2 / §C.3 / §C.5 (DLP-violation incident playbooks); `compliance/runbooks/threat_intelligence_consumption.md` §4 (vendor-breach trigger that routes to this framework). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new tenant requesting a new egress channel beyond the eight enumerated in Section 2, a new sensitivity class added beyond the four enumerated in Section 3, a vendor-breach bulletin (per threat-intelligence runbook §4) that implicates an enumerated channel, a regulator-customer DPA amendment requiring channel-specific DLP attestations, a P1 or P2 DLP-violation incident under IR runbook §C.1-§C.5. |
| Standards referenced | ISO/IEC 27001:2013 A.13.2 (Information transfer — preserved in the 2013 cross-walk); ISO/IEC 27001:2022 A.8.12 (Data leakage prevention — primary anchor); ISO/IEC 27001:2022 A.5.14 (Information transfer — cross-reference); ISO/IEC 27001:2022 A.5.10 (Acceptable use of information and other associated assets — cross-reference); NERC CIP-011-3 R1 (BES Cyber System Information protection — controlling for the BCSI sensitivity class); NERC CIP-008-6 R4 (Reportable Cyber Security Incident notification — controlling for BCSI-egress-incident clocks via IR runbook §C.1); 18 CFR § 388.113 (Critical Energy/Electric Infrastructure Information — controlling for the CEII sensitivity class); CIPSEA / 7 U.S.C. § 2276 (controlling for the Farmer-confidential sensitivity class); NIST SP 800-88 Rev 1 Section 2 (Clear / Purge / Destroy — controlling for the physical-media-post-egress sanitisation step); NIST SP 800-53 Rev 5 SC-7 / SC-8 / AC-4 (cross-reference, not a primary anchor — boundary protection, transmission confidentiality, information flow enforcement). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this framework in a customer-facing
attestation.**

This document is the platform's framework for **operator-side egress
channels** — the email, SFTP, customer portals, cloud-storage links,
physical media, cloud sub-services, APIs / webhooks, and regulator
submission portals through which a prepared deliverable LEAVES the
operator's custody on its way to a tenant or regulator. It is the
contract-level anchor a tenant auditor will reach for when a CAIQ
IVS-09 / DSP-08 (information leakage / data leakage) question, a SIG
Lite Section D / Section N (data privacy / network) question, or a
customer-RFP DLP section names "data leakage prevention" or
"egress-channel inventory" by file type.

**Honest opening — what the platform DOES vs. what the operator DOES.**

- The **platform's role in DLP** is **preparing the deliverable**:
  applying `tnv/masking.py` per the configured masking policy; running
  the publishability gate (`tnv/<domain>.py::_is_publishable_model_version`)
  to refuse non-`-prod` records; running the NERC CIP gate to refuse
  non-`"public"` `nerc_cip_classification` records into customer-facing
  deliverables; emitting structured audit-log events; placing the
  resulting artefact in `<site_dir>/deliverable/` (or
  `<site_dir>/deliverable_unpublishable/` if the upstream gates fail).
  All of these are **platform-side** controls and are anchored in code.
- The **operator's role in DLP** is **choosing the egress channel** and
  **executing the egress** through the operator IT team's
  channel-specific controls (M365 / Workspace DLP for email; SFTP
  server audit + key management; cloud-vendor link policy; physical-
  media chain-of-custody; etc.). These are **operator-side** controls
  and are anchored in the operator IT team's tooling — NOT in the
  platform's code.

The framework closes ISO/IEC 27001:2022 A.8.12 from **Partial** to
**Implemented (basic)**. The "basic" definition: documented
egress-channel inventory + per-classification matrix + pre-flight
checklist + audit event + IR cross-references. **Advanced** (not
implemented) would mean a platform-internal egress wrapper (operator
runs `tnv send <deliverable> --channel email --recipient <id>` and
the platform enforces the matrix programmatically and auto-emits the
audit event); not on the roadmap. See Section 7.2 for the honest
scope statement.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines the platform's framework for the operator's
chosen controls to prevent confidential / classified / regulated data
from leaving the operator's custody to an unauthorised destination.
It does this at four levels:

- **Egress-channel inventory** — what channels the operator may use to
  deliver a prepared artefact, and the per-channel DLP enforcement
  expectation (Section 2).
- **Per-classification egress matrix** — which channel is permitted /
  restricted / prohibited for which sensitivity class (Section 3).
- **Pre-flight egress checklist** — the 8-item checklist the operator
  runs through BEFORE executing any egress (Section 4).
- **Operator-side DLP controls inventory** — the capability
  expectations the operator IT team should provide per major tooling
  family (Section 5).

It also documents the incident-response cross-references (Section 6)
and an explicit honest scope statement (Section 7).

### 1.2 In scope

- **Operator-side egress channels** for prepared deliverables (the
  artefacts that live under `<site_dir>/deliverable/` after
  `frontend/app.py::_do_generate_report` has run). The eight channels
  enumerated in Section 2: email, SFTP / SCP, customer portal, cloud
  storage shared link, physical media, cloud sub-service uploads,
  API / webhook, regulator submission portal.
- **Operator-side egress of the audit log** when the audit log is
  bundled into a deliverable (per `tnv/masking.py::mask_audit_log_file`
  and the `audit_log.exported_masked` event).
- **The DPA per-tenant fill-in clause** (§11 in the DPA template, added
  by this framework) that captures the tenant's approved channels,
  sensitivity-class default, recipient list, and audit-log access.

### 1.3 Out of scope

- **The customer's downstream handling** of the artefact after it has
  been received. What the customer does with a delivered file is the
  customer's responsibility per DPA §4 (processing instructions) and
  the customer's own access-control program.
- **The operator's underlying laptop OS data-handling** (e.g., what
  Windows Defender / CrowdStrike / SentinelOne reports about file
  access on the operator's laptop; the operator's BitLocker policy;
  the operator IT team's USB device policy). This is consistent with
  the access-control policy's §1.3 ("operator's underlying Windows
  laptop OS access control — out of scope") and the BCP's §1.2 scope
  statement. The platform inherits the operator IT team's endpoint
  posture; the DLP framework documents the operator-side egress
  channels that follow the laptop-side controls.
- **Inbound data flows** (raw imagery ingest, drone SDK pulls from
  DJI / FLIR / Pix4D). DLP concerns the egress side; ingest-side
  controls are in `tnv/ingest_scrub.py` (EXIF deny-list) and the
  per-domain quality gates, and are governed by the ISO 27001:2022
  A.8.11 (Data masking) row in the control map (not A.8.12).
- **Vendor-internal egress** from a cloud sub-service (e.g., what W&B
  or Databricks Managed MLflow do with project data after it has
  arrived in the vendor's environment). Governed by
  `compliance/frameworks/cloud_service_governance.md` Section 3
  (vendor attestation review within 12 months) + the per-tenant
  opt-in form Section 4 (data scope). This framework's row 6 in
  Section 2 cross-references but does not duplicate.
- **Platform-internal egress between processes on the operator's
  laptop** (e.g., the orchestrator writing to
  `<site_dir>/analysis/`). This is not "egress" in the A.8.12 sense
  — it is platform-internal data flow and is governed by the
  tenant-isolation invariants + the access-control policy §4.

---

## Section 2 — Egress-channel inventory

Per the supplier-relationships framework (added 2026-05-23), the
cloud-storage egress channel (channel 4) is Category 6 of 15
supplier categories. See
`compliance/frameworks/supplier_relationships.md` Section 2 for the
cross-category navigation hub.

The table below enumerates the **eight channels** the operator may use
to deliver a prepared artefact to a customer or regulator. Each row
documents the data-sensitivity supported (which sensitivity classes
from Section 3 may travel through this channel — full details in the
Section 3 matrix), the operator-side DLP enforcement expectation, the
audit-trail location, and whether per-tenant DPA approval is required
before the channel may be used.

| Channel | Data sensitivity supported | Operator-side DLP enforcement | Audit trail | Per-tenant DPA approval required |
|---|---|---|---|---|
| **1. Email (Microsoft 365 / Google Workspace)** | Low (no NERC CIP / no farmer-confidential / no PII) | M365 DLP / Google Workspace DLP — operator IT team configures the tenant-side DLP policy (sender-side scanning, attachment scanning, recipient-domain allow / deny lists, alert-on-policy-violation). | Email server log + DLP policy log (operator-IT-team-pullable from M365 Security & Compliance Center / Google Admin SIEM export). | Yes — typically the default channel; per-tenant DPA §11 (added by this framework) captures the approved sender domains + recipient list. |
| **2. SFTP / SCP** | Low–Medium; **high** if SFTP is on the customer's own infrastructure with an operator-uploaded key (the customer owns the server-side audit trail and access controls) | Operator IT team configures SSH keys + connection logging + per-tenant SFTP endpoint segmentation. Key material is held in the operator's chosen secrets manager per access-control policy §3.6 (Windows DPAPI / Azure Key Vault / AWS Secrets Manager / HashiCorp Vault / 1Password Business / Bitwarden Business). | SFTP server audit log (operator-side if the server is operator-hosted; customer-side if the server is customer-hosted). | Yes — per-tenant SFTP endpoint; the DPA §11 fill-in captures the SFTP host + authorised key fingerprints. |
| **3. Customer portal (customer-hosted web upload)** | Low–High; depends on the customer's portal security posture (some utility portals are CIP-004-7 authorised endpoints supporting BCSI egress; consumer-grade portals are not). | Customer's portal DLP (out of operator scope at the portal layer); operator-side credential management per access-control policy §3.6 secrets-manager-of-record. Operator IT team verifies portal TLS configuration before first upload. | Customer portal audit log (operator pulls on demand for incident-response evidence). | Yes — customer onboarding documents the portal as the per-tenant channel in DPA §11; the portal account credentials are scoped per-tenant in the secrets manager. |
| **4. Cloud storage shared link (OneDrive / SharePoint / Google Drive / Dropbox / Box)** | Low–Medium; **high** only when the link is encrypted-at-rest with an explicit recipient list AND link expiry enforced AND download-tracking enabled (and even then, NOT permitted for BCSI / CEII — see Section 3). | Cloud vendor's DLP (vendor-internal scanning of shared content) + operator IT team's tenant-settings policy (default link expiry, default recipient allow-list, default password-protected-link policy, default download-tracking). | Cloud vendor audit log (operator-side pull from the vendor's admin console or SIEM export). | Yes — DPA §11 captures the cloud vendor + tenant policy (link expiry default, recipient allow-list, download-tracking-on). |
| **5. Physical media (USB drive / DVD / removable hard drive)** | Medium–High; **preferred** for high-classification when network egress is restricted (e.g., NERC CIP BCSI to a utility under an air-gap policy where network upload is not allowed by the utility's CIP-011-3 R1 information-protection program). | Hardware encryption (FIPS 140-validated USB or full-disk encrypted external drive — per operator IT team's chosen vendor); chain-of-custody form (paper or digital) tracking the media from operator → courier → recipient; sanitisation per `compliance/agreements/destruction_certificate_template.md` (NIST SP 800-88 Rev 1 Clear / Purge / Destroy) post-use. | Chain-of-custody form (paper or digital — operator IT team-retained per the BCP / IR retention class) + post-delivery destruction certificate (NIST SP 800-88 procedure invocation logs the `data.destroyed` and `data.destruction_certificate_issued` audit events when the media is sanitised after return). | Yes — DPA §11 explicit addendum for physical media (chain-of-custody + sanitisation + courier identity). |
| **6. Cloud sub-service uploads (W&B / Databricks Managed MLflow / vendor model registry)** | Per `compliance/frameworks/cloud_service_governance.md` §3 (governance principles) — default OFF; opt-in per the per-tenant opt-in form's Section 4 data-scope checklist (training metrics + training config + model checkpoints; never raw imagery or detection records). | Per-vendor DLP (vendor-side; outside operator scope at the vendor layer) + operator-side opt-in form gating (cfg-flag-default-off; opt-in form's Section 4 data-scope checklist; vendor attestation review within 12 months). | Vendor audit log (W&B Trust Center / Databricks workspace audit log — operator pulls on demand) + platform-side `cloud_service.enabled` / `cloud_service.disabled` events bounding the window during which data flowed to the vendor. | Yes — per cloud-service-governance §4 opt-in procedure; the opt-in form is the per-tenant authorisation. |
| **7. API / webhook (customer-supplied webhook URL)** | Medium; requires TLS + signed payloads. The platform does NOT auto-transmit today; an API / webhook path is operator-implemented per-tenant on top of the platform's local deliverable. | Operator-side TLS minimum version (1.2+; 1.3 preferred) + HMAC payload signing OR signed JWT per per-tenant API contract; per-recipient API key per access-control policy §3.6 secrets-manager-of-record (vendor API key storage). Operator IT team verifies certificate validity before first transmission. | Operator-side webhook log (operator-IT-team-pullable) + customer-side endpoint log (customer-pullable). | Yes — per-tenant API contract negotiated separately; DPA §11 captures the webhook URL + signing-key fingerprint. |
| **8. Regulator submission portal (EPA SEP / PHMSA / FERC eFiling / FAA / state utility commission)** | Per regulator's published security posture (each portal has its own attestation set — EPA SEP, PHMSA OPID portal, FERC eFiling). | Per regulator's portal (vendor-side; outside operator scope at the portal layer); operator-side submission discipline per the per-domain punch-list (`tnv/methane_punchlist.py`, etc.) — the platform produces the draft, the operator submits manually (per the compliance agent persona's hard rule: "methane detections that exceed a regulatory threshold trigger a 'draft report to operator' — never an automated submission to a regulator"). | Regulator's portal audit log (operator pulls submission receipt; receipt is filed under `<site_dir>/regulator_submissions/` per IR runbook §D) + operator-side correlation events (`data.destruction_certificate_issued` / `external_review.finding_remediated`) where applicable. | Yes — regulator-specific submission procedure documented per `compliance/jurisdictions/us_federal.md` (Part 107, EPA OOOOb, PHMSA, FERC CEII, NERC CIP — per-regulator portal posture and authorised-submitter procedure). |

### 2.1 Channel selection — first-pass guidance for the operator

The operator chooses the channel based on the deliverable's sensitivity
class (Section 3 matrix) AND the tenant's per-DPA preference. When in
doubt:

- For **Public** deliverables (research-plot ortho releases; aggregated
  anonymised industry reports): channel 1 (email) is acceptable unless
  the tenant has opted out.
- For **Farmer-confidential** deliverables (per-farm NDVI / yield
  maps): channel 2 (SFTP) or channel 3 (customer portal) is preferred
  per the tenant DPA; channel 1 (email) is restricted to encrypted
  email with explicit DPA party.
- For **BCSI / CEII** deliverables (substation thermal anomaly reports
  for CIP-004-7-authorised utility recipients): channel 3 (utility's
  own portal) or channel 5 (physical media) are the only channels not
  flagged prohibited or restricted in Section 3 — and even those
  require the utility's authorised endpoint + chain-of-custody.
- For **Pseudonymised** deliverables (with `px-<hash>` IDs per
  `tnv/masking.py`, residual identifiability assessed per
  `compliance/audit/per_tenant_trigger_surface.md` §4 safe-harbour
  analysis): most channels are permitted with the residual-
  identifiability caveat.

The per-tenant fill-in in DPA §11 records the tenant's CHOSEN channel
per sensitivity class so the operator does not have to re-derive the
choice per delivery.

### 2.2 Cloud sub-service egress — cross-reference

The "Cloud sub-service uploads" row (channel 6) is the operator-side
egress dimension of the cloud-service governance framework. The two
frameworks operate together:

- **`compliance/frameworks/cloud_service_governance.md`** governs the
  per-tenant enablement / disablement procedure for cloud sub-services
  (default-off; per-tenant opt-in form; vendor attestation review
  within 12 months; audit-log corroboration).
- **This DLP framework's Section 2 row 6** governs the per-deliverable
  egress decision once a cloud sub-service has been enabled — the
  channel is documented in the egress inventory so a tenant auditor
  walking the egress matrix can see the cloud sub-service alongside
  the other seven channels.

The cross-reference is bidirectional: cloud-service governance §2 row
1 (W&B) and row 2 (MLflow) cross-reference this DLP framework's
Section 2 row 6 for the per-deliverable egress posture; this DLP
framework's Section 2 row 6 cross-references cloud-service governance
§3 for the governance principles. There is no fundamental tension —
the two frameworks are operationally complementary — but the cross-
reference is worth noting so a tenant auditor reads both frameworks
when assessing W&B / MLflow egress.

---

## Section 3 — Per-classification egress matrix

**Per-class PII regulatory anchors**: see
`compliance/frameworks/privacy_pii_protection.md` §2 (added
2026-05-23 twenty-third follow-up) for the 9-class PII inventory.
The sensitivity classes in this section (Public / Farmer-confidential
/ BCSI / CEII / Pseudonymised) map to PII classes in the framework's
Section 2 master table: Farmer-confidential = class 6 (CIPSEA + 7
U.S.C. § 2276 anchor); BCSI = class 7 (NERC CIP-011-3 R1 + R2 anchor);
CEII = class 8 (18 CFR § 388.113 anchor); Pseudonymised = the
masking output covering classes 1 / 4 / 5 / 9. The framework's
Section 2 column "Platform-side control" cites the controls in this
file's per-class matrix cell-by-cell; the Section 3 matrix
operationalises those controls at the egress channel.

This section is the **gating reference** for the operator's
channel-selection decision. Rows are sensitivity classes drawn from
the platform's existing classifications (DPA §3 + `nerc_cip_classification`
enum + `data_classification` enum + the platform's pseudonymisation
output from `tnv/masking.py`); columns are the eight egress channels
from Section 2.

### 3.1 Sensitivity classes (rows)

- **Public** — DPA §3 `public`; NERC CIP `"public"` (tenant has
  affirmatively certified the imagery is publishable per
  CIP-011-3 R1); agriculture `"aggregated_anonymized"` (farm
  identifiers stripped, area aggregated); non-sensitive
  cross-domain data.
- **Farmer-confidential** — agriculture domain
  `data_classification = "farmer_confidential"` (per
  `thermography/extract/agriculture/contract.py`); controlling
  regulation: CIPSEA / 7 U.S.C. § 2276 (NASS-collected data
  confidentiality, applied to private-sector farmer data by
  contractual mirror).
- **BCSI / CEII** — substation domain
  `nerc_cip_classification ∈ {"BCSI", "CEII"}` (per
  `thermography/extract/substation/contract.py`); controlling
  regulations: NERC CIP-011-3 R1 (BCSI information protection), 18
  CFR § 388.113 (CEII as defined by FERC).
- **Pseudonymised** — records carry `px-<hash>` IDs per
  `tnv/masking.py::pseudonymise()`; cross-state safe-harbour
  eligibility per `compliance/audit/per_tenant_trigger_surface.md`
  Section 4 (state-by-state pseudonymisation safe-harbour analysis;
  verdict is "Probably eligible, untested" across the 10 in-scope
  states — TX / CA / CO / NM / IA / IN / NY / IL / WA / FL).

### 3.2 The 4 × 8 matrix

| Sensitivity class | 1. Email | 2. SFTP | 3. Customer portal | 4. Cloud storage link | 5. Physical media | 6. Cloud sub-service | 7. API / webhook | 8. Regulator portal |
|---|---|---|---|---|---|---|---|---|
| **Public** | Permitted | Permitted | Permitted | Permitted | Permitted | Permitted (per opt-in) | Permitted | Permitted |
| **Farmer-confidential** | Restricted (encrypted email only; recipient explicit DPA party; never to a list larger than the DPA-named recipient set) | Permitted (per-tenant SFTP endpoint; key fingerprints in the per-tenant DPA §11 fill-in) | Permitted (per-tenant; customer portal must be the tenant's own portal, not a third-party file-share) | Restricted (encrypted link + recipient list explicit; link expiry ≤7 days; password-protected link; download-tracking on — `aggregated_anonymized` data only, never the per-farm raw) | Permitted (encrypted hardware; chain-of-custody form; courier identity in the DPA §11) | **Prohibited** (no farmer data to W&B / Databricks Managed MLflow without explicit DPA + counsel review — controlling: CIPSEA / 7 U.S.C. § 2276 mirror; cloud-service governance §2 row indicates the per-tenant opt-in form's Section 4 data-scope checklist must explicitly check NO for "raw farmer data" — this matrix codifies that as a flat Prohibited) | Restricted (TLS 1.3 + signed payloads + recipient endpoint counter-signed in DPA §11) | Permitted (USDA NASS portal — operator submits per CIPSEA-mirror procedure; no auto-submit per compliance hard rule) |
| **BCSI / CEII** | **Prohibited** (controlling: NERC CIP-011-3 R1 — BCSI information-protection program REQUIRES tracked-recipient + audit-trail egress; standard email lacks both. Egress of BCSI via email triggers IR runbook §C.1 — preventative control: this matrix's Prohibited verdict + the masking-policy gate in `tnv/masking.py`) | Permitted (CIP-004-7-authorised endpoint only; utility-side approval required; key material per access-control policy §3.6) | Permitted (utility's OWN portal — tenant's CIP-004-7-authorised endpoint; per-site `clearances/<site>.yaml` documents the authorised personnel list per CIP-004-7 R6) | **Prohibited** (controlling: NERC CIP-011-3 R1 audit-trail requirements + the cloud-vendor-link audit trail is not under utility control; cloud-storage shared links — including OneDrive / SharePoint / Google Drive / Dropbox / Box — are not appropriate for BCSI under the standard utility CIP-011-3 information-protection program. Egress of BCSI via cloud-storage shared link triggers IR runbook §C.1) | Permitted (utility's approved chain-of-custody; CIP-011-3 R2 sanitisation procedure post-return per `compliance/agreements/destruction_certificate_template.md`; `data.destroyed` audit event corroborates) | **Prohibited** (no BCSI / CEII to any cloud sub-service — controlling: CIP-011-3 R1 + the cloud-service governance §2 row indicating the per-tenant opt-in form's Section 4 data-scope checklist EXPLICITLY excludes raw imagery and detection records; BCSI / CEII is one form of detection record and is categorically excluded) | Restricted (TLS 1.3 + signed payloads + recipient endpoint counter-signed in DPA §11 AND endpoint personnel must be CIP-004-7-authorised per the tenant's `compliance/agreements/<tenant>.yaml`) | Permitted (FERC eFiling for CEII-marked submissions per 18 CFR § 388.113; NERC E-ISAC for CIP-008-6 Reportable Cyber Security Incident submissions per IR runbook §C.1) |
| **Pseudonymised** | Permitted (depending on residual identifiability per `compliance/audit/per_tenant_trigger_surface.md` §4 — if the salt is stored separately from the pseudonymised data, the SHA-256 prefix construction qualifies as "probably encryption-equivalent" across the 10 in-scope states; restrictions apply per the underlying class — pseudonymised BCSI is still BCSI per CIP-011-3 R1) | Permitted | Permitted | Permitted (residual identifiability per §4; link expiry + recipient-list discipline still required) | Permitted | Permitted (per cloud-service-governance §3 vendor attestation review; pseudonymisation safe-harbour does NOT relax the cloud-service governance default-off posture) | Permitted | Permitted |

### 3.3 Matrix reading rules

- **Permitted** — the operator may use the channel for this
  sensitivity class subject to the per-channel operator-side DLP
  enforcement in Section 2 + the pre-flight checklist in Section 4.
- **Restricted** — the operator may use the channel ONLY when the
  cell-specific conditions are met (e.g., encrypted email + explicit
  recipient list). If the conditions cannot be met, treat the cell as
  Prohibited.
- **Prohibited** — the operator MUST NOT use this channel for this
  sensitivity class. Each Prohibited cell cross-references the
  controlling regulation or platform artefact. Egress through a
  Prohibited channel is a P1 / P2 incident under IR runbook §C.1
  (BCSI), §C.2 (CEII), §C.3 (farmer data), or §C.4 (cross-tenant leak)
  depending on the affected data class — see Section 6 of this
  framework.

### 3.4 Pseudonymised class — residual-identifiability caveat

The Pseudonymised row above is permissive across most channels, BUT
the pseudonymisation safe-harbour eligibility is **per-state and
untested** per `compliance/audit/per_tenant_trigger_surface.md` §4.
The platform's pseudonymisation is SHA-256 prefix with a per-delivery
salt; if the salt is co-located with the breached pseudonymised data,
the safe-harbour collapses. The operator must keep the salt in the
operator's chosen secrets manager (per access-control policy §3.6),
separate from the egressed deliverable. For Florida-exposed
deliveries (FIPA geolocation trigger per
`compliance/audit/per_tenant_trigger_surface.md` Section 1), counsel
sign-off is required even when the deliverable is pseudonymised — the
matrix's Permitted verdict does not substitute for counsel review of
FIPA exposure.

---

## Section 4 — Pre-flight egress checklist

The 8-item checklist below is the standard pre-flight the operator
runs BEFORE executing any egress, regardless of channel. The platform
DOES NOT automatically enforce these gates at egress time (the
platform's role ends at deliverable preparation under
`frontend/app.py::_do_generate_report`); the operator's documented
procedure ensures each item is verified before the artefact leaves
the operator's custody.

Each item cites the **controlling artefact** so a tenant auditor can
verify the operator's pre-flight discipline against existing platform
documents.

### 4.1 The 8-item checklist

1. **[ ] Publishability gate confirmed** — the deliverable is in
   `<site_dir>/deliverable/`, not `<site_dir>/deliverable_unpublishable/`.
   Controlling artefact: `frontend/app.py::_do_generate_report`
   (writes to `deliverable_unpublishable/` if `site_is_unpublishable`
   is True; line 292 in `frontend/app.py`). If the deliverable is in
   `deliverable_unpublishable/`, halt and address upstream issues per
   the per-domain `tnv/<domain>.py` summary's `unpublishable_reasons`.

2. **[ ] Masking policy applied** — `tnv.masking.MaskingPolicy.is_noop`
   is verified false for any sensitivity ≥ Farmer-confidential. The
   `data.masked` audit event is present in
   `<site_dir>/analysis/audit_log.jsonl` for every deliverable file
   that should have been masked at write time. Controlling artefact:
   `tnv/masking.py` (`apply_to`, `apply_to_sidecar`,
   `mask_audit_log_file`) + the `data.masked` event registered in
   `tnv/audit_log.py::KNOWN_EVENT_TYPES`. Read events via
   `audit_log.read_events(site_dir, event_type="data.masked")`.

3. **[ ] NERC CIP gate confirmed** — for substation tenants, every
   record in the deliverable carries
   `nerc_cip_classification = "public"`. Records with
   `nerc_cip_classification ∈ {"BCSI", "CEII"}` MUST NOT be in
   `deliverable/` for an egress to a non-CIP-004-7-authorised
   recipient. Controlling artefact: the per-domain publishability
   gate in `tnv/substation.py::_is_publishable_model_version`
   (refuses non-`-prod` records) + the NERC CIP gate (refuses
   non-`"public"` records); for BCSI / CEII deliveries to
   CIP-004-7-authorised recipients, the gate is operator-procedural
   (channels 3 / 5 in Section 2 are the only permitted paths per
   Section 3 matrix).

4. **[ ] Egress channel approved** — the chosen channel is listed in
   Section 2 (one of the eight enumerated channels) AND permitted in
   Section 3 (the cell for the deliverable's sensitivity class shows
   Permitted or Restricted-with-conditions-met, NOT Prohibited).
   Controlling artefact: Sections 2 and 3 of this framework + the
   DPA §11 per-tenant fill-in capturing the tenant's approved
   channels per sensitivity class.

5. **[ ] Tenant DPA approval on file** — per the per-tenant DPA + DPA
   template §11 (added by this framework). Controlling artefact:
   `compliance/agreements/data_processing_addendum_template.md` §11
   ("DLP and egress channels") per-tenant fill-in for: approved
   channels, sensitivity-class default, recipient list, audit-log
   access for the tenant; counter-signed and on file at
   `compliance/agreements/<tenant>.yaml`. If the DPA §11 is blank or
   does not include the chosen channel + recipient, **halt and
   escalate** to sales engineering before proceeding.

6. **[ ] Audit log captured** — operator emits the
   `deliverable.egressed` event (registered in
   `tnv/audit_log.py::KNOWN_EVENT_TYPES` 19th event) with `channel`
   (one of the 8 enumerated in Section 2),
   `sensitivity_class` (one of: `public` / `farmer_confidential` /
   `BCSI` / `CEII` / `pseudonymised`), `recipient_id` (per-tenant
   authorised-recipient list reference), `masking_policy_summary`
   (witness; same shape as existing `data.masked` events),
   `egress_timestamp_utc`, `pre_flight_checklist_completed` (bool).
   Controlling artefact: `tnv/audit_log.py::KNOWN_EVENT_TYPES`
   (19th event added by this framework's eighteenth follow-up). The
   platform DOES NOT auto-emit this event; the operator triggers
   the emit via tooling per the per-tenant onboarding checklist.

7. **[ ] Audit-log mask applied** — if the audit log itself is part
   of the egress bundle (per `tnv.masking.mask_audit_log_file`),
   confirm `audit_log.exported_masked` event is present in the
   source audit log. Controlling artefact: `tnv/masking.py::mask_audit_log_file`
   + the `audit_log.exported_masked` event registered in
   `tnv/audit_log.py::KNOWN_EVENT_TYPES`. Read events via
   `audit_log.read_events(site_dir, event_type="audit_log.exported_masked")`.

8. **[ ] Recipient list verified** — destination email address / SFTP
   key fingerprint / portal account / cloud-storage recipient
   matches the per-tenant authorised-recipient list per
   access-control policy §2 (Tenant row). Controlling artefact:
   `compliance/frameworks/access_control_policy.md` §2 Tenant row +
   `compliance/agreements/<tenant>.yaml` (authorised principals
   list); for substation tenants, additional cross-reference to
   `clearances/<site>.yaml` (CIP-004-7 authorised-personnel list).

### 4.2 Checklist failure → halt

A failed item halts the egress; the operator does NOT proceed and does
NOT execute the egress until remediation. A failure on any of items 1
/ 3 / 4 (gate confirmations) is a structural fault and routes through
IR runbook §C.1 / §C.2 / §C.3 (data-security incidents) immediately —
the deliverable should not have reached the egress decision point
with those gates unsatisfied.

A failure on items 2 / 5 / 6 / 7 / 8 (procedural items) is a process
fault; the operator stops, fixes the gap (apply the masking policy and
regenerate the deliverable; obtain the DPA §11 fill-in; emit the
audit event; verify the recipient identity), and re-runs the
checklist. The operator does NOT egress with a checklist failure on
file.

### 4.3 Checklist as evidence

The completed checklist (with item-by-item ticks) is the evidence
required for the `pre_flight_checklist_completed = true` field in
the `deliverable.egressed` event payload. A tenant auditor or
regulator under IR runbook §D.1 (regulator records request) can pull
the audit log and verify that the operator emitted the event with
the field set to true; the underlying checklist (paper or digital)
is retained per the IR runbook §D.1 retention class.

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
The implied quarterly DPA-approval audit — every Section 2
channel-matrix row whose "Per-tenant DPA approval required" column
carries "Yes" needs a current DPA on file with a per-tenant §11
fill-in — is consolidated at
`compliance/runbooks/quarterly_self_assessment.md` §3.5 alongside
the seven other quarterly cadences scattered across the framework +
runbook corpus. The substance of the per-tenant DPA refresh remains
anchored in this framework's Section 2 channel matrix and DPA
template §11; the quarterly self-assessment runbook is the unifying
schedule + sign-off pattern.

---

## Section 5 — Operator-side DLP controls inventory

This section enumerates the **capability expectations** the operator
IT team should configure across the major tooling families that
implement the egress channels in Section 2. It is **NOT a vendor
list** — the platform does NOT operate any of these tools — but a
documented capability inventory that lets the operator IT team's
chosen tooling be evaluated against an explicit expectation set.

Honest scope statement: **the platform DOES NOT operate any of these
tools.** The framework documents what the operator IT team is
expected to provide; per-deployment audit reviews (per
`compliance/frameworks/independent_security_review_roadmap.md`)
verify the operator's stack against this capability inventory.

### 5.1 Email DLP

The operator IT team's email DLP capability should provide:

- **Sender-side scanning** — outbound email content is scanned against
  a DLP policy before transmission (M365 DLP / Google Workspace DLP /
  Mimecast / Proofpoint or equivalent).
- **Attachment scanning** — attachments are scanned for sensitive
  content patterns (regex / keyword / fingerprint matching) per the
  operator IT team's policy.
- **Recipient-domain allow / deny lists** — outbound mail to
  unrecognised recipient domains triggers an additional approval
  step or block.
- **Alert on policy violation** — DLP policy violations trigger an
  alert to the operator IT team's security mailbox; the alert is
  retained per the operator IT team's retention class.

### 5.2 SFTP audit

The operator IT team's SFTP capability should provide:

- **Connection logging** — every SFTP session is logged with
  connecting IP, key fingerprint, authentication outcome, and
  duration.
- **Key-fingerprint per-session log** — the key used for each session
  is recorded; key rotation events (per access-control policy §3.6
  rotation cadence) are logged separately.
- **Transferred-file manifest with SHA-256** — every file transferred
  is recorded with its SHA-256 hash, byte count, and transfer
  timestamp; the manifest is retained per the operator IT team's
  log-retention class.

### 5.3 Cloud-storage tenant settings

The operator IT team's cloud-storage capability (OneDrive / SharePoint
/ Google Drive / Dropbox / Box) should provide:

- **Link expiry defaults** — default link expiry ≤7 days for
  Farmer-confidential and ≤24 hours for any other sensitive content
  (overridable per delivery up to a documented maximum).
- **Recipient-allow-list defaults** — default link recipient scope is
  "specific people" rather than "anyone with the link"; the recipient
  list is verified per Section 4 checklist item 8.
- **Download-tracking** — link access (who, when, from where) is
  recorded and pullable from the cloud vendor's admin console.
- **Password-protected-link policy** — sensitive content (Farmer-
  confidential and above) requires a password-protected link; the
  password is transmitted via a separate channel (typically SMS or a
  separate email thread).

### 5.4 Physical media

The operator IT team's physical-media capability should provide:

- **Hardware encryption with documented passphrase escrow** — the
  drive's encryption passphrase is escrowed in the operator's chosen
  secrets manager (per access-control policy §3.6) so the operator IT
  lead can decrypt the drive in a chain-of-custody recovery scenario
  per BCP §3 (laptop-loss procedure analogue).
- **Tamper-evident packaging** — the drive ships in a tamper-evident
  envelope or hard-shell case; the recipient inspects the seal before
  opening.
- **Chain-of-custody form per movement** — every transfer (operator →
  courier → recipient; recipient → courier → operator on return) is
  recorded; the form is retained per the IR runbook §D.1 retention
  class.
- **Post-delivery sanitisation** — returned drives are sanitised per
  `compliance/agreements/destruction_certificate_template.md` (NIST
  SP 800-88 Rev 1 Clear / Purge / Destroy per medium); the
  `data.destroyed` and `data.destruction_certificate_issued` audit
  events corroborate.

### 5.5 API egress

The operator IT team's API-egress capability should provide:

- **TLS minimum version** — TLS 1.2 minimum; TLS 1.3 strongly
  preferred. Inbound connection rejection for TLS < 1.2.
- **HMAC payload signing** — outbound API payloads are HMAC-signed
  with a per-recipient secret; the recipient verifies the signature
  before processing.
- **Per-recipient API key** — each tenant's API endpoint uses a
  distinct API key stored per access-control policy §3.6 secrets-
  manager-of-record; key rotation cadence is documented per tenant.

### 5.6 What the platform does NOT operate

To preserve honest scope: the platform does NOT operate any of the
capabilities in §5.1-§5.5. The platform's contribution to DLP is:

- **Deliverable preparation** (publishability gate, NERC CIP gate,
  masking module — all platform-side).
- **Audit-log emission** (the 19 event types in
  `tnv/audit_log.py::KNOWN_EVENT_TYPES`, including the
  `deliverable.egressed` event added by this framework — operator-
  emitted, not auto-emitted).
- **Documentation of the per-channel capability expectations** (this
  Section 5 + the Section 2 inventory).

The operator IT team's tooling provides the operator-side capabilities;
this framework documents what the operator IT team SHOULD provide;
the per-deployment audit review verifies what the operator IT team
DOES provide. A tenant auditor expecting the platform to operate an
email DLP / SFTP audit / cloud-storage policy / physical-media
chain-of-custody / API egress wrapper is referred to this Section 5.6
and to Section 7 honest scope statement.

---

## Section 6 — Incident response for DLP violations

A DLP violation is any egress of a deliverable through a Prohibited
channel (per Section 3 matrix) or any egress that fails the pre-flight
checklist (per Section 4) and is nonetheless executed. The IR runbook
sections below handle the post-event response; THIS framework is the
controlling **preventative** artefact, and the cross-references go
both ways.

### 6.1 Cross-reference matrix (DLP-violation → IR runbook section)

| DLP-violation type | IR runbook section | Controlling regulation / framework |
|---|---|---|
| **Egress of BCSI / CEII via Prohibited channel** (email channel 1; cloud-storage shared link channel 4; cloud sub-service channel 6) | `compliance/runbooks/incident_response.md` §C.1 (BCSI inadvertent disclosure) | NERC CIP-008-6 R4 (Reportable Cyber Security Incident — 1-hour E-ISAC notification by tenant) + CIP-011-3 R1 (information protection) |
| **Egress of CEII via Prohibited channel** (same channels as above) | `compliance/runbooks/incident_response.md` §C.2 (CEII inadvertent disclosure) | 18 CFR § 388.113 (FERC CEII definition + FOIA exemption defense); tenant-side FERC notification per `compliance/jurisdictions/us_federal.md` |
| **Egress of Farmer-confidential via Prohibited channel** (cloud sub-service channel 6) OR Restricted channel with conditions unmet (email channel 1 without encryption + DPA party; cloud-storage channel 4 without link expiry + recipient list) | `compliance/runbooks/incident_response.md` §C.3 (Farmer data confidentiality breach) | CIPSEA / 7 U.S.C. § 2276 (NASS-collected data mirror); state breach-notification clocks per `compliance/jurisdictions/us_state_breach_notification_matrix.md` (per-state matrix verified for the 10 in-scope states) |
| **Cross-tenant leak via egress** (Tenant A's data egressed to Tenant B's recipient) | `compliance/runbooks/incident_response.md` §C.4 (Cross-tenant data leak) | Working agreement #2 (tenant isolation is non-negotiable); state breach-notification clocks per the affected residency |
| **Egress credentials compromised** (lost / stolen laptop with saved recipient lists, SFTP keys, cloud-portal credentials, API keys) | `compliance/runbooks/incident_response.md` §C.5 (Lost/stolen operator laptop) + §C.6 (Credential compromise) | Per IR runbook — covers BitLocker confirmation, MDM remote-wipe, credential rotation; access-control policy §3.6 covers the secrets-manager scope of the compromised credentials |

### 6.2 IR runbook strengthening

The IR runbook sections referenced above carry one-line back-references
to this DLP framework as the controlling **preventative** artefact for
egress incidents. The IR runbook handles the post-event response track
(notification clocks, regulator reporting, audit-trail preservation);
this DLP framework provides the pre-event control (the channel
selection + matrix + pre-flight checklist) that should have prevented
the incident.

Adding to existing IR runbook strengthening:
- §C.1 (BCSI) — preventative-control note already references the
  masking-policy gate (`tnv/masking.py`); this framework adds the
  egress-channel-inventory + per-classification-matrix cross-reference
  as a second preventative-control layer.
- §C.2 (CEII) — same shape as §C.1.
- §C.3 (Farmer data) — preventative-control note references this
  framework's Section 3 matrix as the gating reference.
- §C.5 (Lost / stolen laptop) — IF the laptop's saved recipient
  lists, SFTP keys, or cloud-portal credentials are exposed, treat as
  a credential compromise (§C.6); the access-control policy §3.6
  secrets-manager-of-record list documents where these credentials
  SHOULD have been stored (off-disk; in the operator's chosen
  secrets manager).

### 6.3 Pre-flight checklist failure → halt; do not egress

To restate Section 4.2: a checklist failure halts the egress. A
discovered post-egress checklist failure (item 5 missed DPA approval;
item 6 missed audit event; item 8 wrong recipient) is itself a
process incident under IR runbook §C.4 (cross-tenant leak if a wrong
recipient received the data) or §C.1 / §C.2 / §C.3 (depending on the
sensitivity class). The framework's contribution to incident
prevention is the explicit checklist gate; the IR runbook's
contribution is the documented procedure when the gate fails.

### 6.4 Threat-intel-triggered framework review

Per `compliance/runbooks/threat_intelligence_consumption.md` §4
(escalation matrix), a vendor-breach bulletin affecting an enumerated
egress channel (e.g., a published breach of Microsoft 365 affecting
email egress channel 1; a published breach of OneDrive / SharePoint
affecting cloud-storage channel 4; a published breach of W&B /
Databricks affecting cloud sub-service channel 6) triggers a fresh
review of THIS framework. The review cadence in the document control
section makes the trigger explicit: a vendor breach is a sooner-
than-annual review trigger; the threat-intel runbook §4 escalation
matrix routes the bulletin through this framework's owner for
disposition (channel suspension; per-tenant DPA §11 amendment; egress-
matrix cell flip from Permitted to Prohibited pending vendor remediation).

---

## Section 7 — Honest scope statement + document control

### 7.1 Honest scope statement

The platform's DLP is **the publishability gate + the NERC CIP gate +
the masking module + the structured audit log + this framework**. The
**operator's DLP is the channel-level controls** documented in Section
2 inventory + Section 5 capability expectations. The platform DOES
NOT operate any operator-side DLP tooling (no platform-internal email
DLP wrapper; no platform-internal SFTP server; no platform-internal
cloud-storage policy engine; no platform-internal physical-media
chain-of-custody system; no platform-internal API egress wrapper).

**"Basic" verdict definition**: documented egress-channel inventory
(8 rows) + per-classification × channel matrix (4 × 8 = 32 cells) +
pre-flight checklist (8 items) + audit-log event registration
(`deliverable.egressed` — 19th event in
`tnv/audit_log.py::KNOWN_EVENT_TYPES`) + IR runbook cross-references
(§C.1 / §C.2 / §C.3 / §C.4 / §C.5 / §C.6) + DPA per-tenant fill-in
clause (§11).

**"Advanced" verdict (not implemented; not on roadmap)**: a platform-
internal egress wrapper — operator runs `tnv send <deliverable>
--channel email --recipient <id>` instead of using their own tooling;
the platform-side wrapper enforces the matrix programmatically
(refuses Prohibited cells; verifies Restricted-cell conditions are
met); the wrapper invokes the operator IT team's chosen tooling via
documented SDK adapters (e.g., `tnv/egress/microsoft365.py`,
`tnv/egress/sftp.py`, `tnv/egress/sharepoint.py`,
`tnv/egress/webhook.py`); the wrapper auto-emits the
`deliverable.egressed` audit event with the channel + recipient +
masking policy summary fields populated from the operator's
invocation. The "Advanced" path requires the platform to take on
DLP-engine surface area that is currently outside scope and would
materially expand the platform's responsibility from "single-laptop
deliverable-preparation tool" to "single-laptop egress orchestration
tool"; this is not on the platform's roadmap.

Customer questionnaires asking "do you have a DLP egress wrapper that
enforces channel policy programmatically?" must be answered honestly:
"No; the operator IT team's channel-level controls implement the
egress, and the platform's documented framework (this file) +
per-tenant DPA §11 + pre-flight checklist govern the operator
discipline."

### 7.2 What is NOT in scope for this framework

- **Operator-side network-layer DLP** (egress monitoring on the
  operator's laptop network interface; exfiltration detection on the
  operator's outbound TCP flows). This is the operator IT team's
  endpoint-security scope (Defender / CrowdStrike / SentinelOne /
  Intune-managed configuration per CAIQ UEM domain) and is referenced
  by the access-control policy §1.3 ("operator's underlying Windows
  laptop OS access control — out of scope").
- **Automated content-inspection of outbound exports** at the
  platform layer. The platform does NOT run automated content
  inspection on `<site_dir>/deliverable/` files before they are
  egressed; the masking module is the platform's content
  transformation, and the publishability gate + NERC CIP gate are the
  platform's content refusal mechanisms. Content inspection at the
  channel layer (e.g., M365 DLP scanning email attachments) is the
  operator IT team's scope per Section 5.1.
- **The operator's chosen cloud-backup destination for raw imagery**
  (e.g., the operator's S3 / Azure Blob / GCS bucket where mission
  archives live). Out of scope per the cloud-service governance
  framework §1.3 ("the operator's chosen cloud storage destination
  for raw imagery") and the access-control policy §1.3.
- **The customer's downstream consumer systems** (per §1.3).

### 7.3 Document control

| Field | Value |
|---|---|
| Current version | v1.0 — 2026-05-23 |
| Last reviewed | 2026-05-23 |
| Next scheduled review | 2027-05-23 (annual minimum); sooner per the trigger conditions in the header table |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Sign-off | Compliance lead + Platform owner + Sales engineering lead (the framework is referenced from the per-tenant onboarding checklist; sales engineering must counter-sign before first delivery to a new tenant) |

### 7.4 Change log

| Version | Date | Author | Change |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authoring. Eight-row egress-channel inventory (Section 2); four-row × eight-column per-classification egress matrix (Section 3); eight-item pre-flight egress checklist (Section 4); five-area operator-side DLP capability inventory (Section 5); six-row IR cross-reference matrix (Section 6.1); honest scope statement (Section 7.1). Closes ISO/IEC 27001:2022 A.8.12 from Partial to Implemented (basic). Registers `deliverable.egressed` as the 19th event in `tnv/audit_log.py::KNOWN_EVENT_TYPES`. |

### 7.5 Approval log

| Approver | Role | Date | Signature |
|---|---|---|---|
| `<TODO: assign>` | Compliance lead | TODO | TODO |
| `<TODO: assign>` | Platform owner | TODO | TODO |
| `<TODO: assign>` | Sales engineering lead | TODO | TODO |

### 7.6 Cross-references

- `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.8.12 —
  the control verdict transition (Partial → Implemented basic)
  anchored by this framework.
- `compliance/frameworks/access_control_policy.md` §2 (Tenant row) +
  §3.6 (secrets-manager-of-record list) — the per-tenant authorised-
  recipient list + the secrets-manager scope for egress credentials.
- `compliance/frameworks/cloud_service_governance.md` Section 2 (cloud
  sub-service inventory — row 6 in this framework's Section 2 cross-
  references) + §3 (governance principles).
- `compliance/agreements/data_processing_addendum_template.md` §11
  (per-tenant fill-in for approved channels, sensitivity-class
  default, recipient list, audit-log access — added by this framework).
- `compliance/agreements/destruction_certificate_template.md` — the
  post-physical-media sanitisation procedure invoked from Section 2
  row 5 + Section 5.4.
- `compliance/audit/per_tenant_trigger_surface.md` §4 (pseudonymisation
  safe-harbour analysis per state) — controls the Pseudonymised
  sensitivity-class row in Section 3.
- `compliance/runbooks/incident_response.md` §C.1 / §C.2 / §C.3 /
  §C.4 / §C.5 / §C.6 — the DLP-violation IR sections cross-referenced
  in Section 6.1.
- `compliance/runbooks/threat_intelligence_consumption.md` §4
  (escalation matrix) — the vendor-breach trigger that routes a
  bulletin to this framework's owner for disposition per §6.4.
- `compliance/questionnaires/caiq_v4_response_template.md` IVS-09
  (Information leakage) + DSP-08 (Data leakage) — pre-baked answers
  anchored to this framework.
- `compliance/questionnaires/sig_lite_response_template.md` Section D
  (Data Privacy & Protection) + Section N (Network Security) — pre-
  baked answers anchored to this framework.
- `tnv/audit_log.py::KNOWN_EVENT_TYPES` — the 19th event
  (`deliverable.egressed`) registered by this framework.
- `tnv/masking.py` — the platform-side masking module whose output
  travels through the egress channels enumerated in Section 2.
- `frontend/app.py::_do_generate_report` — the platform-side
  deliverable-preparation step whose output is the artefact under
  `<site_dir>/deliverable/` that this framework's egress channels
  carry to the customer.

---

*End of `compliance/frameworks/data_leakage_prevention.md`.*
