# Access Control Policy — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.2 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (operational) + §2.1 Platform owner (governance); per-deployment instance at compliance/runbooks/itlead_succession.md + compliance/runbooks/owner_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 1 A.9.1.1 ("Access-control policy" — closed from **Partial** to **Implemented (basic)** by this policy) and Section 2.4 A.5.15 ("Access control" — the 2022 equivalent — same verdict transition); fourteenth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |
| Companion artefacts | `compliance/frameworks/cloud_service_governance.md` (vendor identities — Section 2 of this policy carries the row for vendor sub-processors); `compliance/runbooks/business_continuity_plan.md` (laptop-loss procedure — Section 6 of this policy cross-references for IT-lead privileged operations); `compliance/runbooks/incident_response.md` §C.6 (credential compromise — Section 5 of this policy cross-references for revocation triggered by incident); `compliance/agreements/data_processing_addendum_template.md` (per-tenant authorisation flow — Section 4 of this policy cross-references). |
| Review cadence | Annual minimum (Section 7); quarterly access review per Section 5; sooner on any of: a new role added to the platform's user surface, a new tenant requesting role-separation language, an operator IT team policy change that materially shifts the laptop-account / IdP posture, an incident under IR runbook §C.6 (credential compromise) that triggers a documented procedure revision. |
| Standards referenced | ISO/IEC 27001:2013 A.9 (Access control — full family: A.9.1 / A.9.2 / A.9.3 / A.9.4); ISO/IEC 27001:2022 A.5.15 (Access control), A.5.16 (Identity management), A.5.17 (Authentication information), A.5.18 (Access rights), A.8.2 (Privileged access rights), A.8.3 (Information access restriction), A.8.5 (Secure authentication); NIST SP 800-53 Rev 5 AC family (cross-reference, not a primary anchor); NERC CIP-004-7 (Personnel & training — cross-reference for substation tenants' authorised-personnel lists). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this policy in a customer-facing
attestation.**

This document is the platform's access-control policy. It is the
contract-level anchor a tenant auditor will reach for when a CAIQ
IAM question, a SIG Lite Section I question, or a customer-RFP
identity-and-access section names "access control policy" by file
type. It is **NOT** a technological enforcement specification (the
platform has no internal IAM, no SSO, no MFA — see Section 3); it
**IS** a documented role taxonomy + identity-source enumeration +
authorisation-gate inventory + provisioning / review / revocation
procedure + honest separation-of-duties statement.

The policy closes ISO/IEC 27001:2013 A.9.1.1 from **Partial** to
**Implemented (basic)** and the 2022 equivalent A.5.15 from
**Partial** to **Implemented (basic)** as the policy's primary
anchor. Companion controls in the A.9 family (2013) and the
A.5.16 / A.5.17 / A.5.18 / A.8.2 / A.8.3 / A.8.5 cluster (2022)
gain a documented procedural anchor through Section 5.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines the platform's access-control policy at three
levels:

- **Roles** — who can act on what platform asset (Section 2).
- **Identity sources** — what authentication boundary backs each
  role (Section 3).
- **Authorisation gates** — what data-layer + content-classification
  controls determine what an authorised role can see, modify, or
  publish (Section 4).

It also documents the procedural lifecycle (provisioning, review,
revocation — Section 5), the honest separation-of-duties posture
(Section 6), and an explicit scope statement of what this policy
does NOT do (Section 7).

The policy closes ISO/IEC 27001:2013 A.9.1.1 and ISO/IEC 27001:2022
A.5.15 from **Partial** to **Implemented (basic)**. The "basic"
definition: documented policy + roles + identity sources +
authorisation gates + review procedure + audit-log integration.
**Advanced** (not implemented) would mean technological role
separation (operator account vs reviewer account vs IT-lead
account on the same laptop), MFA enforcement at the platform
level, an internal IAM for sales engineering — none of which the
platform has.

### 1.2 In scope

- The platform's own software (the `tnv/` orchestrators, the
  `ml/` inference / training modules, the `thermography/` extractors,
  the `geo/` pipelines, the `frontend/` Streamlit review UI, the
  `bin/` PowerShell tools).
- The platform's data artifacts (detection JSON under
  `<site_dir>/analysis/`, deliverables under
  `<site_dir>/deliverables/`, append-only audit logs at
  `<site_dir>/analysis/audit_log.jsonl`, review-state sidecars at
  `<site_dir>/analysis/<domain>_review.json`, raw imagery under
  `<site_dir>/raw/`).
- The cfg-flag-gated cloud sub-services governed by
  `compliance/frameworks/cloud_service_governance.md` (vendor
  identities are a Section 2 role row here; vendor authorisation
  procedure cross-references the cloud-service governance framework).

### 1.3 Out of scope

- **The operator's underlying Windows laptop OS access control** —
  the Windows user account / Active Directory profile / Intune
  configuration / BitLocker key management is the operator's IT-team
  scope; the platform inherits whatever ACLs the laptop has
  configured. This is consistent with
  `compliance/frameworks/soc2_type_ii_scope.md` "Out of scope" and
  with the BCP scope statement
  (`compliance/runbooks/business_continuity_plan.md` §1.2).
- **The customer's downstream consumer systems** (e.g., a tenant's
  asset-management portal that ingests platform deliverables; a
  utility's GIS that consumes the geo-export). What the customer
  does with a delivered artifact is governed by their own
  access-control program.
- **The operator's chosen cloud-backup destination for raw imagery**
  (e.g., the operator's S3 / Azure Blob / GCS bucket where mission
  archives live). This is the operator's IT-team scope per the
  cloud-service governance framework §1.3.
- **The operator's chosen email / SFTP / customer-portal transport
  channel** for delivering artifacts to tenants. The platform does
  not transmit; the transport is operator-mediated.

---

## Section 2 — Roles & responsibilities

**Cross-reference (added 2026-05-23 twenty-fifth follow-up)**: the
unified platform-wide RACI matrix at
`compliance/frameworks/raci_matrix.md` (v1.0, 2026-05-23) extends
this 6-role taxonomy across 4 governance / accountability roles
(Platform owner / Operator's executive sponsor / Counsel / External
audit firm) and the 9 agent personas in `.claude/agents/` for a
unified 19-role view, plus a 32-activity catalog with 6 RACI
sub-matrices (daily operations / per-incident / periodic compliance /
per-change / per-tenant lifecycle / platform governance). The RACI
matrix closes ISO/IEC 27001:2022 A.5.2 (Information security roles
and responsibilities) + A.5.4 (Management responsibilities) from
Partial to Implemented (basic).

The platform's role surface is intentionally compact (six rows). No
role requires the platform to maintain its own user directory; every
role's identity source is either the operator's Windows account, an
operator-IT-team-issued credential, a vendor-issued API key, or a
contract-level authorisation. The "Reviewed" column references
Section 5's quarterly cadence.

| Role | Scope | Identity source | Provisioned by | Reviewed | Revoked by |
|---|---|---|---|---|---|
| **Operator** (flight crew + analyst) | Read/write to platform working files on their laptop; runs `tnv/*` orchestrators + the Streamlit review UI; emits audit-log events as `actor = "operator:<name>"` or `actor = "tnv.<domain>.run"` (system actor) | Windows user account (operator's laptop) — resolved via `$env:USERNAME` | Operator's IT team (Windows user provisioning) | Quarterly per §5 | Operator's IT team |
| **Reviewer** (default = operator) | Approves / rejects detections via the Streamlit UI (`frontend/app.py`); writes review-state sidecars (`frontend/review_data.update_review_state`); emits `review.state_changed` audit events with `actor = "reviewer:<name>"` | `$env:USERNAME` (operator's Windows account by default — see `frontend/review_data.py:269` reviewer parameter) — overridable per Streamlit sidebar reviewer-name field for review-meeting workflows | Operator's IT team (same Windows account); overrides are operator-procedural | Quarterly per §5 | Operator's IT team |
| **Operator IT lead** (privileged) | Administrative access to operator's laptop, backups, IdP (if present), BitLocker keys, certificate destruction operations, vendor API-key cycling | Operator's IT team-issued elevated account (separate from day-to-day Windows account in operator IT teams that practise privileged-account separation; same account where they don't) | Operator's IT-team escalation procedure | Quarterly per §5 | Operator's IT team (typically requires two-person sign-off internally to the operator IT team) |
| **Sales engineering** (read-only) | Reads `compliance/*` + per-site audit logs to draft customer-facing artifacts (CAIQ / SIG responses, vendor-attestation rows, destruction-certificate copies); does NOT execute pipelines, does NOT approve/reject detections, does NOT issue destruction certificates. **Confidentiality obligations**: Sales engineering personnel are bound by the mutual NDA template at `compliance/agreements/non_disclosure_agreement_template.md` (v1.0, 2026-05-23) per Section 2 recital 4 (sales-engineering presentation engagement form); per-engagement NDAs filed at `compliance/agreements/ndas/<NDA-reference-ID>.md` by NDA reference ID `NDA-YYYY-MM-DD-<seq>`. | Operator IT-team-issued account (read-only Windows account or git read-only token at the forge — e.g., GitHub / GitLab read scope) | Operator's IT team | Per-tenant onboarding cycle (re-confirmed at every new tenant onboarding event) | Operator's IT team |
| **Tenant (customer)** | **Read-only** access to delivered artifacts via operator-chosen channel (email, SFTP, customer portal); NOT a platform identity; the tenant never authenticates to the platform | Operator-chosen delivery channel; not a platform identity. The tenant's authorised-personnel list (per CIP-004-7 for substation tenants; per the master agreement for other domains) controls who within the tenant's organisation sees a delivered artifact | Per DPA + delivery channel setup (operator IT team coordinates with tenant IT) | Per DPA review cadence (typically annual or per renewal) | Per DPA termination (DPA §9 destroy / return clause; destruction-certificate procedure per `compliance/runbooks/operator_scheduled_deletion_procedure.md`) |
| **Vendor sub-processor** (W&B, Databricks Managed MLflow, etc.) | Read/write to cfg-flag-gated cloud sub-service data per the per-tenant opt-in form's Section 4 data-scope checklist (training metrics + training config + model checkpoints; never raw imagery or detection records). **Confidentiality obligations**: Vendor sub-processors are bound by the mutual NDA template at `compliance/agreements/non_disclosure_agreement_template.md` (v1.0, 2026-05-23) per Section 2 recital 1 (sub-processor onboarding engagement form); the NDA is a required contract term in the supplier-relationships framework §4.1 step 3 (High-risk supplier universal criteria); per-engagement NDA filed at `compliance/agreements/ndas/<NDA-reference-ID>.md` by NDA reference ID `NDA-YYYY-MM-DD-<seq>`. | Vendor-issued API key (operator-managed; stored in operator's chosen secrets manager — NEVER in the platform's repo or laptop filesystem in plaintext) | Per `compliance/frameworks/cloud_service_governance.md` §4.1 enablement procedure + counter-signed `compliance/agreements/cloud_service_opt_in_template.md` form | Per cloud-service-governance §3 (12-month vendor-attestation review) | Per cloud-service-governance §4.2 disablement procedure (emits `cloud_service.disabled` audit event with `disablement_trigger` of `contract_terminated` / `attestation_expired` / `vendor_breach` / `tenant_request`) |

### 2.1 Role-count verdict

The platform's documented role surface is **6 roles** (Operator,
Reviewer, Operator IT lead, Sales engineering, Tenant, Vendor
sub-processor). Of these:

- **2 roles share the same Windows account by default** (Operator
  and Reviewer; see Section 6 for the separation-of-duties posture
  and the Streamlit sidebar override).
- **1 role is a contract-level identity, not a platform identity**
  (Tenant — the tenant never authenticates to the platform).
- **1 role is a vendor-side identity, not a platform identity**
  (Vendor sub-processor — the vendor's API key is the boundary).
- **3 roles are platform-side authenticated identities** (Operator,
  Operator IT lead, Sales engineering — each with a distinct
  identity source per Section 3).

### 2.2 Roles NOT defined (honest exclusion list)

The platform does NOT define any of the following roles. A tenant
auditor expecting one of these should be referred back to Section 7
honest scope statement:

- **Tenant administrator** (no — tenants have no platform identity).
- **Platform admin / super-user** (no — the operator IT lead is as
  privileged as the platform gets; there is no separate
  super-user tier).
- **Service account** (no — no service identities other than the
  vendor API keys above; the `tnv/*` orchestrators run under the
  operator's Windows account).
- **Auditor / compliance reviewer with read-only platform access**
  (no — sales engineering doubles as the compliance-document author;
  a separate read-only auditor role is **not in scope** for the
  single-laptop platform posture).
- **Tenant-specific reviewer** (no — the reviewer field on every
  review.state_changed event is the operator's Windows account
  unless the Streamlit sidebar override is in use; tenants do not
  authenticate as reviewers).

---

## Section 3 — Identity sources & authentication

The platform's authentication boundary is **the operator's
underlying Windows account**. The platform does NOT have its own
login screen, password store, session manager, or MFA enforcement.
This section enumerates the identity sources, honestly.

### 3.1 Operator's laptop (primary)

- **Identity source**: Windows user account on the operator's
  laptop (resolved at runtime via `$env:USERNAME` — see
  `frontend/review_data.py:269` for the reviewer parameter and any
  `actor = "operator:<name>"` emit-site in the `tnv/*` modules for
  the operator-actor convention).
- **Authentication mechanism**: Windows logon (password, PIN,
  Windows Hello biometric, or smart-card per the operator's
  Windows Group Policy / Intune configuration).
- **Platform contribution**: **none** — the platform inherits
  Windows-level authentication. The platform does NOT have a login
  screen, does NOT prompt for a password, does NOT issue session
  tokens.
- **Operator's responsibility**: ensure laptop authentication is
  non-trivial. At minimum: a Windows password (operator IT team
  Group Policy enforces); recommended: Windows Hello biometric or
  smart-card; for elevated accounts (Operator IT lead role): MFA
  via the operator IT team's chosen IdP.
- **Honest scope**: the platform's authentication posture is
  **whatever the operator's Windows account posture is**. If the
  operator's laptop has BitLocker disabled, no password, and no
  screen lock, then the platform's authentication posture is
  similarly weak. Operator IT team is responsible for enforcing
  the floor.

### 3.2 Operator's IdP (optional)

- **Identity source**: when present, the operator's IT team may
  federate Windows accounts to an IdP (Azure AD / Microsoft Entra
  ID, Okta, Ping, AD FS). The IdP issues the Kerberos / SAML /
  OIDC tokens that authenticate the Windows session.
- **Platform contribution**: **none** — the platform consumes only
  the resolved Windows username via `$env:USERNAME`. The platform
  does NOT integrate SAML / OIDC; the platform does NOT process IdP
  group memberships; the platform does NOT enforce IdP-issued
  conditional-access policies.
- **Operator's responsibility**: IdP configuration, conditional
  access, MFA enforcement, group-membership review, federation
  refresh.
- **Honest scope**: a tenant questionnaire asking "do you support
  SSO?" gets a **No** answer (see Section 7); a tenant asking "do
  you support the operator's IdP being the authentication source?"
  gets a **Yes** answer with the caveat that the platform inherits
  the resolved username only.

### 3.3 Vendor API keys (for cfg-flag-gated cloud sub-services)

- **Identity source**: vendor-issued API key (W&B, Databricks).
- **Authentication mechanism**: HTTPS bearer token in the vendor
  SDK call (e.g., `wandb.login(key=...)` reads
  `WANDB_API_KEY` from the environment; `mlflow` reads
  `MLFLOW_TRACKING_TOKEN`).
- **Rotation cadence**: per vendor's recommendation (typically 90
  days for W&B; per Databricks workspace policy for MLflow).
- **Storage**: operator's chosen secrets manager (Windows DPAPI,
  Azure Key Vault, AWS Secrets Manager, HashiCorp Vault, etc.) —
  **NOT** in the platform's repo, **NOT** in the laptop filesystem
  in plaintext.
- **Provisioning + revocation**: per cloud-service governance
  framework §4.1 / §4.2 (the per-tenant opt-in / disablement
  procedure). API-key rotation emits a `cloud_service.disabled`
  followed by a `cloud_service.enabled` event pair if the rotation
  is a scheduled cycle; or just a `cloud_service.disabled` if the
  rotation is part of a vendor-breach response (per IR runbook
  §C.6).
- **Honest scope**: the vendor API key is the **only** secret the
  platform deals with directly. Everything else (Windows password,
  IdP token, BitLocker recovery key) is operator-IT-team-managed.

### 3.4 Per-tenant authorisation (contract-level, not authentication)

- **Identity source**: tenants have **no direct platform identity**.
  Tenant access is mediated via operator-chosen delivery channels
  per the DPA (`compliance/agreements/data_processing_addendum_template.md`).
- **Authorisation mechanism**: per-tenant DPA §6.1 (authorised
  recipient + breach-notification escalation chain), §10 (cloud
  sub-service authorisation), §9 (termination and destruction).
  For substation tenants: per CIP-004-7 authorised-personnel list
  in `compliance/agreements/<tenant>.yaml` + per-site
  `clearances/<site>.yaml`.
- **Provisioning + revocation**: per the DPA template's lifecycle
  (signed → effective → renewed → terminated). The trigger-surface
  audit (`compliance/audit/per_tenant_trigger_surface.md`) is the
  gating dependency for the DPA's domicile + customer-state rows.
- **Honest scope**: a tenant questionnaire asking "how is tenant
  access controlled?" gets **two** answers: (a) **data-layer**
  tenant isolation per Section 4.1 below (the platform's primary
  enforcement); (b) **contract-level** authorisation flowing
  through operator-chosen delivery channels per the DPA. There is
  **no third "platform-level" answer** — tenants do not authenticate
  to the platform.

### 3.5 Honest scope statement — authentication boundary

The platform itself has:

- **No MFA** at the platform level. MFA is **whatever the
  operator's Windows account / IdP enforces**.
- **No SSO** at the platform level. The platform consumes
  `$env:USERNAME` only; it does NOT integrate SAML / OIDC /
  Kerberos / OAuth.
- **No session management** at the platform level. The Streamlit
  review UI runs locally on the operator's laptop on localhost; it
  does not maintain login sessions; it has no logout button.
- **No password store** at the platform level. The platform stores
  no passwords (the vendor API keys per §3.3 are the only secrets,
  and they are stored in the operator's chosen secrets manager, not
  in the platform's data layer).

A tenant questionnaire response that asserts "the platform enforces
MFA" or "the platform supports SSO" would be **factually wrong**.
The honest answer is: the operator's laptop's authentication
posture (MFA, SSO, conditional access, etc.) IS the platform's
authentication boundary. See Section 7 honest scope statement.

### 3.6 Authentication-information storage (secrets-manager-of-record)

Per the supplier-relationships framework (added 2026-05-23),
secrets managers are Category 2 of 15 supplier categories. See
`compliance/frameworks/supplier_relationships.md` Section 2 for
the cross-category navigation hub.

The platform itself stores ZERO secrets in its own filesystem or
repo. All authentication material — vendor API keys (W&B,
Databricks Managed MLflow, customer-portal credentials), encryption
salts used by `tnv/masking.py`, IdP tokens — is held in an external
secrets manager chosen by the operator's IT team. This subsection
documents the operator's permissible secrets-manager choices and
closes ISO/IEC 27001:2022 A.5.17 ("Authentication information")
from **Partial** to **Implemented (basic)**.

This subsection extends Section 3.3 (vendor API keys) with the
**where** dimension: §3.3 names the identity material (the vendor
API key) and its rotation cadence; this §3.6 names the storage
medium (the secrets manager) and the operator-side selection
constraint. The two subsections are read together.

#### 3.6.1 Secrets-manager-of-record table

The operator's IT team must select ONE secrets manager from the
six rows below (or propose another via the cloud-service-governance
vendor-risk assessment in `compliance/frameworks/cloud_service_governance.md`
§5). Verification of each vendor's public compliance attestations
was performed on 2026-05-22; gated artefacts are marked "operator
must obtain from vendor's compliance team."

| Secrets manager | Vendor | Best fit for | Authentication into | Rotation cadence | Audit log | Compliance attestations (verified 2026-05-22) |
|---|---|---|---|---|---|---|
| **Windows DPAPI** | Microsoft (built-in) | Single-operator laptop; default for Windows-only deployments | Operator's Windows user account (DPAPI keys derived from the user's logon credentials) | Per-secret (no auto-rotate; operator triggers via `CryptProtectData` / `CryptUnprotectData` re-encrypt) | Windows Event Log (operator's IT-team-managed) | Inherits Windows OS attestations. Windows cryptographic stack is FIPS 140-validated; DPAPI is the per-user data-protection layer atop that stack. No DPAPI-specific SOC 2 / ISO 27001 attestation exists — the OS-level attestation is the anchor. |
| **Azure Key Vault** | Microsoft | Operator IT teams using Azure / Microsoft Entra ID | Azure RBAC + managed identity (or service principal); Microsoft Entra ID-issued tokens | Automatic (configurable per-secret expiry + auto-rotation policies via Event Grid + Function App) | Azure Monitor diagnostic logs + Microsoft Entra ID audit log | SOC 1 + SOC 2 Type 2 + SOC 3 (publicly listed on https://learn.microsoft.com/en-us/azure/compliance/offerings/offering-soc-2); ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018; FedRAMP High; HIPAA; HITRUST. Full attestation reports via Service Trust Portal (operator-pullable under NDA). |
| **AWS Secrets Manager** | Amazon | Operator IT teams using AWS | AWS IAM + KMS (envelope encryption via a KMS CMK) | Automatic via Lambda rotation function (configurable per-secret schedule) | AWS CloudTrail (every `GetSecretValue` / `PutSecretValue` / `RotateSecret` API call is logged) | SOC 1 + SOC 2 + SOC 3; ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018; ISO 9001; FedRAMP Moderate (Commercial regions) + FedRAMP High (GovCloud); HIPAA; PCI DSS. Reports via AWS Artifact (operator-pullable under NDA). |
| **HashiCorp Vault** | HashiCorp | Cross-cloud operators; complex multi-tenant orgs; operators wanting policy-as-code for secrets access | OIDC / LDAP / Kerberos / AppRole / token / cloud-IAM auth methods (Vault supports ~15) | Configurable per policy (TTL + max-TTL on every lease; dynamic secrets auto-expire) | Vault audit log (file backend OR syslog OR socket); every API call is logged with the request hash | SOC 2 Type 2 (covers HCP Vault — HashiCorp's managed offering — per `https://www.hashicorp.com/en/trust/compliance`); ISO/IEC 27001:2022 (certificate at `https://www.hashicorp.com/assets/1706552209-iso-27001_2022-compliance-certificate-hashicorp-2024-final.pdf`); ISO 27017 + ISO 27018; Vault Enterprise has FIPS 140-2 evaluation. Full reports under NDA via `customertrust@hashicorp.com`. |
| **1Password Business** | AgileBits Inc. (1Password) | Small-team operators; non-cloud IdP; operators standardising on a password-manager-style UX | 1Password account (account password + Secret Key) + optional SSO (Okta / Azure AD / Google / Duo / OneLogin / JumpCloud) | Per-secret (no auto-rotate; operator triggers; integrations available via the 1Password CLI + Connect server) | 1Password activity log (Business plan; per-item access log; exportable to SIEM via the Events API) | SOC 2 Type 2 (continuous since 2018); ISO/IEC 27001:2022 + ISO/IEC 27017:2015 + ISO/IEC 27018:2019 + ISO/IEC 27701:2019; HIPAA; GDPR + DORA. Reports via the 1Password Trust Center (`https://trust.1password.io/`). |
| **Bitwarden Business** | Bitwarden Inc. | Small-team operators; budget-conscious; operators preferring open-source clients | Bitwarden account (master password) + optional SSO (SAML 2.0 / OIDC) + optional Duo MFA | Per-secret (no auto-rotate; operator triggers; Bitwarden Secrets Manager — the developer-secrets product line — supports programmatic rotation via SDK) | Bitwarden event log (organization-level activity log; exportable via the Public API) | SOC 2 Type 2 + SOC 3 (reports under NDA); ISO/IEC 27001:2022 (achieved 2025-03; per the Bitwarden compliance page); GDPR; CCPA; HIPAA. Reports via `https://bitwarden.com/compliance/`. |

#### 3.6.2 Operator workflow

1. **Selection.** Operator IT team chooses ONE secrets manager
   from the table in §3.6.1 (or proposes another via the
   cloud-service-governance vendor-risk assessment in
   `compliance/frameworks/cloud_service_governance.md` §5; a
   proposed alternative must pass the same six acceptance criteria
   listed there).
2. **Per-tenant scoping.** Operator IT team configures the secrets
   manager with per-tenant scoping where applicable — so that
   tenant A's vendor API keys (and salts) are not visible to
   operator staff working on tenant B. For Azure Key Vault: one
   vault per tenant OR one vault with per-tenant secret prefixes +
   RBAC role assignments. For AWS Secrets Manager: per-tenant
   resource tags + IAM policies referencing those tags. For
   HashiCorp Vault: per-tenant namespace (Enterprise) OR per-tenant
   path with policy ACLs (OSS). For 1Password / Bitwarden:
   per-tenant vault / collection.
3. **What is stored.** Operator stores ALL of the following in the
   chosen secrets manager:
   - **Vendor API keys** for cfg-flag-gated cloud sub-services
     (W&B `WANDB_API_KEY`, Databricks Managed MLflow
     `MLFLOW_TRACKING_TOKEN`); per §3.3 the platform's only direct
     vendor identity material.
   - **`tnv/masking.py` salts** (one salt per delivery; rotation
     per the cloud-service-governance §3 rule for masking-context
     salts; salt itself is never logged — the audit log emits a
     witness hash only).
   - **Customer-portal delivery credentials** (SFTP private keys,
     customer-portal API tokens, email-relay SMTP credentials)
     used by the operator's chosen delivery channel.
   - **IdP tokens / refresh tokens** issued for operator accounts
     where the operator's IdP federates the underlying Windows
     account (the platform itself does not consume these — they
     live in the operator IT team's IdP integration scope per
     §3.2 — but the chosen secrets manager IS the system of
     record for the refresh-token material).
4. **Platform-side consumption (TODO build item).** The platform
   code reading from the secrets manager at runtime will consume
   secrets via the secrets manager's SDK — `subprocess` shell-out
   to `az keyvault secret show` / `aws secretsmanager get-secret-value`
   / `vault read`, OR Windows DPAPI APIs via `pywin32`
   (`win32crypt.CryptUnprotectData`). **The platform never persists
   secrets to its own filesystem or repo.** See §3.6.3 honest-scope
   statement for the current build state of this consumption path.
5. **Audit logging.** The platform emits NO platform-side audit
   event for secrets access — the secrets-manager-side audit logs
   (Azure Monitor / AWS CloudTrail / Vault audit log / 1Password
   Events API / Bitwarden event log / Windows Event Log) are the
   system of record. If a secret is compromised, the operator
   follows the credential-compromise procedure cross-referenced
   in §3.6.4 below.

#### 3.6.3 Honest-scope statement — current build state

- The platform code reading from the secrets manager at runtime
  is a **TODO build item** — today no production-secret
  consumption path exists. The cfg flags `use_wandb` / `use_mlflow`
  / `wandb_project` / `mlflow_uri` (per
  `compliance/frameworks/cloud_service_governance.md` §2) are
  **off by default**; salts default to documentation strings in
  test scenarios.
- The list of acceptable secrets managers IS the operator-facing
  policy decision; the platform's commitment is to consume from
  one of these via SDK, **never** to write secrets to its own
  scope. The commitment is documentation-grade today; the SDK
  adapter code is the next-cycle work item.
- **"Implemented (basic)"** in this context = documented list +
  operator workflow + honest scope; **"advanced"** would mean
  platform-internal secrets-manager SDK adapter modules
  (`tnv/secrets/dpapi.py`, `tnv/secrets/azure_key_vault.py`,
  `tnv/secrets/aws_secrets_manager.py`, `tnv/secrets/hashicorp_vault.py`,
  `tnv/secrets/onepassword.py`, `tnv/secrets/bitwarden.py`) plus
  a documented unit-tested code path consuming each. None of the
  advanced controls is in scope for this 2026-05-22 closure.

#### 3.6.4 Cross-references

- **§3.3** (Vendor API keys) — the identity material whose
  storage this §3.6 governs.
- **`compliance/frameworks/cloud_service_governance.md` §2** —
  the vendor sub-service inventory (W&B + Databricks Managed
  MLflow) whose API keys are stored per this §3.6; §5 — the
  vendor-risk assessment criteria a proposed alternative secrets
  manager must pass.
- **`compliance/runbooks/incident_response.md` §C.6** (credential
  compromise) — the IR procedure invoked when a secret stored in
  the chosen secrets manager is compromised. Secrets rotation
  procedure: per the chosen vendor's documentation.
- **`compliance/questionnaires/caiq_v4_response_template.md`
  IAM-12 / IAM-13** — the CAIQ key-management questions whose
  pre-baked answers anchor to this subsection.
- **`compliance/questionnaires/sig_lite_response_template.md`
  Section I / Section J** — the SIG Lite identity and operations
  questions whose pre-baked answers anchor to this subsection.

---

## Section 4 — Authorisation model

The platform's authorisation model is **data-layer enforcement +
content-classification gates**, not role-based access control.
Each sub-section below names the gate, the code anchor, and the
verdict on what it enforces.

### 4.1 Tenant isolation (working agreement #2 — the platform's primary access control)

- **Control objective**: prevent any cross-tenant access at the
  data layer.
- **Code anchor**: every detection record dataclass has
  `tenant_id` / `mission_id` / `site_id` as **non-empty required
  fields** enforced at the dataclass `__post_init__` level. See
  `ml/inference/oil_gas/methane/record.py`,
  `ml/inference/substation/record.py`,
  `ml/inference/agriculture/record.py`,
  `ml/inference/solar/thermal/record.py`. The audit-log layer at
  `tnv/audit_log.py:182-184` likewise requires `tenant_id` /
  `site_id` / `mission_id` on every emit; the path
  `<site_dir>/analysis/audit_log.jsonl` is itself tenant-scoped
  (see `tnv/audit_log.py:25-30` docstring "Tenant-scoped
  isolation").
- **Test anchor**: `tests/test_invariants.py` parametrises **24
  tenant-isolation rejection cases** across the four domains.
- **Verdict**: **Implemented** — this is the platform's strongest
  access-control surface, locked at the dataclass + audit-log
  layers and enforced by the test suite.

### 4.2 Filesystem ACLs

- **Control objective**: prevent unauthorised reads/writes to raw
  imagery and platform working artifacts.
- **Anchor**: operator's laptop file permissions (Windows NTFS
  ACLs; BitLocker volume encryption).
- **Operator's responsibility**: setting + reviewing per the
  operator IT team's policy. Recommended: raw imagery under
  `<site_dir>/raw/` is read-only after ingest; working artifacts
  under `<site_dir>/analysis/` are read-write only to the operator
  account; `<site_dir>/deliverables/` is read-only after delivery.
- **Verdict**: **Operator-dependent** — the platform's contribution
  is the directory layout convention (working agreement #3
  geolocation-mandatory; site-directory naming); enforcement is
  operator-side.

### 4.3 NERC CIP classification gate (substation domain)

- **Control objective**: prevent unauthorised disclosure of BES
  Cyber System Information (BCSI) and Critical Energy /
  Electric Infrastructure Information (CEII).
- **Code anchor**: substation detections with
  `nerc_cip_classification ∈ {"BCSI", "CEII", "unknown"}` cannot
  be delivered (the per-domain publishability gate refuses).
  `unknown` additionally triggers the `nerc_cip_unclassified`
  quality flag.
- **Test anchor**: `tests/test_invariants.py` schema-lock cases
  cover the `nerc_cip_classification` enum and the gate's refusal
  behaviour.
- **Verdict**: **Implemented** — this is a **content-based access
  control**: classification determines deliverability.

### 4.4 Publishability gate (cross-domain)

- **Control objective**: prevent non-`-prod` model-version records
  from reaching customer deliverables.
- **Code anchor**: `tnv/<domain>.py::_is_publishable_model_version`
  refuses records whose `model_version` stage is `scaffold` /
  `candidate` / `shadow`. The four-stage progression
  (`scaffold -> candidate -> shadow -> prod`) is the change-control
  state machine.
- **Test anchor**: `tests/test_invariants.py` publishability cases.
- **Verdict**: **Implemented** — compounds with the NERC CIP gate
  (a record must be both `-prod` AND non-BCSI / non-CEII /
  classified to reach a customer deliverable).

### 4.5 Masking policy gate (A.8.11)

- **Control objective**: determine what fields a tenant sees at
  delivery time per the per-site masking policy.
- **Code anchor**: `tnv/masking.py::MaskingPolicy` per the
  `[masking]` block in `site.toml`; wired into all four per-domain
  punchlist exporters and the HTML report generator. Coverage:
  coordinate-precision reduction; identifier pseudonymisation;
  top-level metadata redaction; `extraction_provenance` deep-walk;
  review-sidecar history pseudonymisation; audit-log export
  masking (`mask_audit_log_file()`).
- **Operator-configured**: per delivery context. Default behaviour
  is unchanged when the `[masking]` block is absent.
- **Verdict**: **Implemented (basic)** per the ISO control map's
  A.8.11 row.

### 4.6 Review-state gate (frontend)

- **Control objective**: control what detections a customer-
  deliverable HTML report contains.
- **Code anchor**:
  `frontend/review_data.py::update_review_state` writes the
  per-detection review status (`approved` / `rejected` / `pending`).
  `frontend/review_data.py::apply_to_sidecar` (referenced in
  `tnv/masking.py`) applies masking on export. The HTML report
  generator filters by review status: default = approved + pending;
  rejected suppressed unless `include_rejected=True`.
- **Audit anchor**: every state change emits a
  `review.state_changed` audit event with the prior + new status
  and the reviewer's identity (per `frontend/review_data.py:369-386`).
- **Verdict**: **Implemented** — the review-state gate is the
  human-in-the-loop control for detection deliverability,
  consistent with the SIG W.1.4 ("human-in-the-loop required for
  high-impact decisions") response.

### 4.7 Authorisation model — what the platform does NOT do

- **No RBAC roles** — the platform does not define platform-side
  roles like "tenant_admin", "platform_admin", "auditor_readonly".
  The 6 roles in Section 2 are **organisational** roles, not
  technologically-enforced roles. The same Windows account is
  used across Operator, Reviewer, and (in operator IT teams that
  don't practise privileged-account separation) Operator IT lead.
- **No attribute-based access control (ABAC)** — the platform does
  not evaluate user attributes against resource attributes at
  runtime. The classification gates above are **data-driven**, not
  user-driven.
- **No tenant-side access control** — tenants do not authenticate
  to the platform; the DPA + operator-chosen delivery channel IS
  the tenant-side control.

---

## Section 5 — Access provisioning / review / revocation

This section is the lifecycle procedure that closes the
provisioning / review / revocation sub-controls in ISO A.9.2
(2013) and A.5.16 / A.5.18 (2022). The procedure is **documented**,
not technologically enforced.

### 5.1 Provisioning

1. **New operator (flight crew / analyst) joining the operator
   team**:
   - Operator IT team provisions a Windows user account (or IdP
     account that federates to Windows) on the operator's laptop
     fleet.
   - Operator IT team applies the standard endpoint posture
     (BitLocker, endpoint-security agent per the operator's
     standard — Defender / CrowdStrike / SentinelOne, MFA per the
     operator's IdP, screen-lock policy).
   - Operator IT team grants filesystem read-write to the
     platform's `<site_dir>/` paths the new operator will work in.
   - The new operator's first audit-log entry will record
     `actor = "operator:<resolved-username>"` automatically on
     first pipeline run; no platform-side onboarding step.
2. **New reviewer (typically same as operator; explicit reviewer
   role for review-meeting workflows)**:
   - Same Windows account provisioning as the operator (the
     reviewer is the operator by default).
   - For a senior analyst signing off on an operator's draft via
     the Streamlit sidebar reviewer-name override: no platform-
     side provisioning step; the operator enters the senior
     analyst's name in the sidebar; the senior analyst's identity
     is captured in the `review.state_changed` event's `actor` and
     `details.reviewer` fields.
3. **New operator IT lead** (privileged-account scope):
   - Operator IT team's escalation procedure — typically a
     two-person-sign-off internal process (one IT lead + one HR /
     executive sponsor).
   - Operator IT lead is granted: Windows administrator on the
     operator's laptop; access to BitLocker recovery keys; access
     to the operator's secrets manager for vendor API-key
     rotation; access to the operator IT team's IdP admin
     console.
4. **New sales engineering** (read-only platform access):
   - Operator IT team provisions a read-only Windows account or a
     forge-side read-only token (e.g., GitHub repository read
     scope; GitLab read-only role).
   - Sales engineering can read `compliance/*` files and per-site
     audit logs but cannot execute pipelines (no write access to
     `<site_dir>/raw/`, no execution rights on `tnv/*` modules).
5. **New tenant (customer)** (contract-level identity):
   - Sales engineering drafts the DPA per
     `compliance/agreements/data_processing_addendum_template.md`.
   - Trigger-surface audit completed per
     `compliance/audit/per_tenant_trigger_surface.md` (the
     audit's per-state trigger verdict gates the DPA's domicile +
     data-subject-state rows).
   - Per-tenant onboarding checklist
     (`compliance/audit/per_tenant_onboarding_checklist.md`)
     ticked by sales engineering; for FL or WA exposure
     counter-signed by tenant counsel.
   - Operator IT team coordinates with tenant IT to establish the
     delivery channel (email, SFTP, customer portal). Tenants
     never receive platform-side credentials.
6. **New vendor sub-processor**:
   - Per `compliance/frameworks/cloud_service_governance.md` §4.1
     (enablement procedure — vendor risk-assessment criteria,
     vendor attestation refresh, counter-signed opt-in form,
     `cloud_service.enabled` audit event, cfg-flag flip).

### 5.2 Quarterly access review

Once per quarter, the operator IT lead + compliance lead +
platform owner review the access posture across all six roles.
The review is documented as an entry in the operator IT team's
ticketing system (per the operator's standard) and produces:

1. **Windows user account audit** (operator IT team-led):
   - List active operator + reviewer + IT-lead + sales-engineering
     Windows accounts.
   - Cross-check against current operator-team roster (HR records).
   - Flag inactive accounts (no logon in 90+ days) for revocation.
   - For elevated accounts (Operator IT lead role): confirm MFA is
     still enforced and the IdP conditional-access policy is
     current.
2. **Git access audit** (forge-side; operator IT team-led):
   - Pull the active member list for each repository (GitHub /
     GitLab organisation membership).
   - Pull the active token list (per-user PATs / deploy tokens) and
     verify each token is still scoped to the minimum required
     repository / read-only scope.
   - Flag tokens unused in 90+ days for revocation.
3. **Vendor sub-service opt-in audit** (per cloud-service-
   governance §4):
   - Pull every active per-tenant opt-in form
     (`compliance/agreements/cloud_service_opt_in_template.md`
     instances).
   - Verify each form's effective + expiry dates are current; flag
     forms within 90 days of expiry for renewal review.
   - Verify each vendor's attestation is within 12 months of
     issuance (cross-reference
     `compliance/audit/cloud_service_vendor_attestations.md`).
   - Flag any vendor whose attestation has expired or whose breach
     bulletin has appeared on the threat-intel feed (per
     `compliance/runbooks/threat_intelligence_consumption.md` §4
     escalation matrix); follow the cloud-service governance §4.2
     disablement procedure where appropriate.
4. **Audit-log review for access events** (platform-side; sales
   engineering or compliance lead):
   - Pull every `review.state_changed` event for the quarter from
     each tenant's audit log (`tnv/audit_log.read_events(...,
     event_type="review.state_changed")`); list distinct actor
     values; flag any actor name that does not match the current
     operator-team roster.
   - Pull every `cloud_service.enabled` / `cloud_service.disabled`
     event for the quarter; cross-check against the opt-in form
     inventory (item 3 above). Any mismatch (enable event with no
     opt-in form on file; opt-in form on file with no enable
     event; etc.) is a documented finding.
5. **Quarterly review documentation**:
   - Single document filed to the operator IT team's ticketing
     system; one-line summary entry per role; explicit
     "no findings" verdict if nothing was flagged.
   - The fourth quarterly review of each year doubles as the
     annual review of this policy itself per §7.

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
Quarterly review activities listed above (Windows account audit;
git access audit; vendor sub-service opt-in audit; audit-log
review for `review.state_changed` actors + `cloud_service.enabled`
/ `cloud_service.disabled` events; PAM-broker access review) are
consolidated at `compliance/runbooks/quarterly_self_assessment.md`
§3.1 alongside the seven other quarterly cadences scattered across
the framework + runbook corpus. The substance of the access-review
activities remains anchored in this §5.2; the quarterly
self-assessment runbook is the unifying schedule + evidence-
collection convention + sign-off pattern.

### 5.3 Revocation

Revocation is triggered by one of:

1. **Routine departure** — an operator leaves the operator team:
   - Operator IT team disables the Windows account (same-day
     close-out per operator IT team's standard).
   - Forge-side: revoke git access (organisation membership +
     active tokens).
   - Vendor side: cycle any vendor API keys the departing operator
     had access to (per cloud-service-governance §4 — emits a
     `cloud_service.disabled` event followed by a re-issued
     `cloud_service.enabled` event for the replacement key).
   - File a closure entry referencing the revocation in the
     operator IT team's ticketing system.
2. **Incident-triggered revocation** — a credential compromise
   under IR runbook §C.6:
   - Operator IT team force-rotates credentials per IR §C.6
     containment (first 15 minutes).
   - Cross-reference IR runbook §C.6: credential rotation across
     every account; revoke active sessions; enable MFA if not
     already enforced; pull every login event in the affected
     period; pull the platform's audit-log `access` events;
     identify anomalous `export` events.
   - Emit `cloud_service.disabled` events for any vendor opt-ins
     under the revoked operator (per cloud-service-governance
     §4.2 with `disablement_trigger = vendor_breach` or
     `credential_compromise`).
3. **Tenant termination** — per DPA §9 destroy / return clause:
   - Sales engineering issues a Destruction Certificate from
     `compliance/agreements/destruction_certificate_template.md`.
   - Operator executes the destruction per
     `compliance/runbooks/operator_scheduled_deletion_procedure.md`.
   - Cloud sub-services authorised under the tenant are disabled
     per cloud-service-governance §4.2 with
     `disablement_trigger = contract_terminated`.
4. **Vendor disablement** — per cloud-service-governance §4.2
   (contract termination, attestation expiry, vendor breach,
   tenant request).

---

## Section 6 — Separation of duties

The platform's separation of duties is **documented**, not
**technologically enforced**. Section 6 honestly enumerates the
soft separations that exist; Section 7 honest scope statement is
explicit that technological separation would be "Advanced", not
"Implemented (basic)".

### 6.1 Operator vs Reviewer

- **Default posture**: same Windows account. The reviewer field
  defaults from `$env:USERNAME` per the Streamlit sidebar
  convention.
- **Override mechanism**: the Streamlit sidebar reviewer-name field
  allows the operator to enter a different name (e.g., a senior
  analyst signing off on the operator's draft in a review-meeting
  workflow). The override is captured in the
  `review.state_changed` event's `actor = "reviewer:<override>"`
  and `details.reviewer` fields.
- **Honest scope**: the override is **declarative**, not
  **authenticated**. The operator could enter any name in the
  sidebar; the platform does not verify that the named reviewer
  was actually present. The control is procedural (review-meeting
  attendance records; operator's chain of custody) + audit-log
  evidentiary (the `review.state_changed` events are the
  reconstructable trail).

### 6.2 Operator vs Operator IT lead

- **Default posture**: distinct accounts in operator IT teams that
  practise privileged-account separation (one day-to-day Windows
  account + one elevated account); same account in operator IT
  teams that don't.
- **Privileged operations the IT lead alone can perform**:
  - Laptop administrator actions (install / uninstall software,
    apply Group Policy changes, restore from backup).
  - IdP changes (federation configuration, conditional-access
    policy updates).
  - Backup operations (initiate, restore, verify).
  - Certificate destruction (issue + sign Destruction
    Certificates per
    `compliance/agreements/destruction_certificate_template.md`;
    the sign-off requires the IT lead, not the day-to-day
    operator).
  - Vendor API-key rotation.
  - BitLocker recovery key access.
- **Cross-reference**: `compliance/runbooks/business_continuity_plan.md`
  §3 (laptop-loss procedure): the IT lead issues the
  replacement laptop and the IdP credentials for it. The
  day-to-day operator does NOT have this authority.
- **Honest scope**: in single-operator-team configurations (one
  person doing both day-to-day operation and IT-lead duties),
  this separation collapses. The audit log still captures the
  actor; the separation becomes procedural-only.

### 6.3 Operator vs Sales engineering

- **Default posture**: distinct Windows accounts. Sales engineering
  has **read-only** access to the platform: can read `compliance/*`
  files and per-site audit logs, **cannot** execute pipelines
  (no write to `<site_dir>/raw/`), **cannot** approve/reject
  detections (no write to `<site_dir>/analysis/<domain>_review.json`),
  **cannot** issue destruction certificates (no sign-off authority).
- **Cross-reference**: the read-only posture is the substitute for
  a separate "auditor / compliance reviewer" role per Section 2.2;
  sales engineering doubles as the compliance-document author.
- **Honest scope**: this separation IS technologically enforced
  at the operator IT team's Windows-ACL layer (sales engineering
  cannot write to the platform's executable paths) — but the
  enforcement is the operator IT team's ACL, not the platform's
  code. The platform itself does not check role.

### 6.4 Honest scope statement — separation of duties

- The audit log captures **who did what** (working agreement #6).
  Separation is by **procedure**, not by **token**.
- The platform does NOT enforce role separation at the application
  layer. The same Windows account is used across Operator,
  Reviewer, and (in single-person teams) Operator IT lead.
- The reviewer-override mechanism (Section 6.1) is **declarative**,
  not **authenticated** — the operator could enter any name. The
  audit trail captures the declared name; chain-of-custody
  evidence (review-meeting attendance records, etc.) is the
  procedural control that backs the declaration.
- "Advanced" separation of duties would require: a platform-side
  IAM that issues per-role tokens (e.g., separate operator /
  reviewer / IT-lead accounts on the same laptop, each requiring
  a distinct login); MFA enforcement at the platform level
  (independent of Windows MFA); a privileged-access-management
  (PAM) system that brokers IT-lead actions. **None of this is in
  scope** for the single-laptop platform.

### 6.5 Privileged access rights (PAM brokering)

Per the supplier-relationships framework (added 2026-05-23), PAM
tools are Category 3 of 15 supplier categories. See
`compliance/frameworks/supplier_relationships.md` Section 2 for
the cross-category navigation hub.

The platform has **NO platform-internal Privileged Access
Management (PAM) tooling**. Privileged operations on the operator's
laptop — laptop administration, secrets-manager configuration,
IdP changes, backup operations, certificate-destruction execution,
audit-log archival, vendor sub-service opt-in / disable — are
performed by the **Operator IT lead** role (defined in §2). The
Operator IT lead's account is administered by the **operator IT
team's standard PAM tooling** at the Windows / IdP layer, **NOT**
by the platform. This subsection closes ISO/IEC 27001:2022 A.8.2
("Privileged access rights") from **Partial** to **Implemented
(basic)** by documenting the platform's PAM-brokering posture
(just-in-time access pattern + break-glass procedure +
acceptable-PAM-tooling list + honest-scope statement); the
upstream A.9.2.3 (2013 "Management of privileged access rights")
inherits the same closure trail.

This subsection extends §6.2 (Operator vs Operator IT lead) with
the **how** dimension: §6.2 names which operations the IT lead
alone can perform; this §6.5 documents the JIT pattern, the
break-glass procedure, and the acceptable PAM tooling the operator
IT team may use. The two subsections are read together. §3.6
(secrets-manager-of-record) is the most privileged platform-
adjacent surface and is cross-referenced from the privileged
operations inventory below.

#### 6.5.1 Privileged operations inventory

The platform recognises eight privileged operations. Each is
performed by the Operator IT lead (sometimes with an additional
witness / counter-signature), and each has a documented audit
anchor — either a platform-side audit-log event correlate or an
operator-side (PAM-broker / secrets-manager / Windows Event Log)
audit-trail anchor.

| Operation | Privileged because | Performed by | Audit anchor |
|---|---|---|---|
| Laptop administration (install / uninstall software, OS updates, Group Policy changes) | Modifies the platform's execution environment | Operator IT lead | Windows Event Log (operator IT-team-managed) |
| Secrets-manager configuration (per-tenant scoping, rotation policies, ACL changes) | Determines who can read W&B / Databricks API keys, masking salts, customer-portal delivery credentials | Operator IT lead | Per secrets-manager audit log: Azure Monitor (Key Vault) / AWS CloudTrail (Secrets Manager) / Vault audit log / Windows Event Log (DPAPI) / 1Password Events API / Bitwarden event log — per §3.6.1 |
| Cloud sub-service opt-in / disable (cfg-flag flip per `compliance/frameworks/cloud_service_governance.md` §4) | Per cloud-service-governance §4 (default-off + per-tenant counter-signature gates the flip) | Operator IT lead + per-tenant counter-signature | `cloud_service.enabled` / `cloud_service.disabled` audit events (per `tnv/audit_log.py::KNOWN_EVENT_TYPES`) |
| Destruction certificate execution (NIST SP 800-88 Clear / Purge / Destroy on customer artefacts) | Irrecoverable per NIST 800-88; tenant-terminating action | Operator IT lead + witness signature (per `compliance/agreements/destruction_certificate_template.md`) | `data.destroyed` + `data.destruction_certificate_issued` audit events |
| Audit-log archival (move historic `<site_dir>/analysis/audit_log.jsonl` off the live filesystem per retention schedule) | Touches the platform's append-only audit-trail surface | Operator IT lead | Filesystem move logged via the destination's audit trail (e.g., S3 Object Lock + CloudTrail; Azure Blob + Monitor); platform emits no event for the archive move itself — the move's source events remain present in the archive |
| Vendor sub-service credential rotation (W&B `WANDB_API_KEY`, Databricks `MLFLOW_TRACKING_TOKEN`, customer-portal SFTP keys, IdP refresh tokens) | Touches every cfg-flag-gated cloud sub-service's identity material per §3.3 | Operator IT lead | Per secrets-manager audit log (per §3.6.1); vendor-side audit log on the rotation API call |
| Pen-test / code-review engagement contract signing (per `compliance/frameworks/independent_security_review_roadmap.md` §4) | Exposes platform source / data to a third party; legal-contract scope | Operator IT lead + platform owner | `external_review.finding_remediated` audit event after retest (per the independent-security-review-roadmap §5 procedure) |
| Backup / restore from BCP procedures (per `compliance/runbooks/business_continuity_plan.md` §3 laptop-loss contingency) | Reconstitutes the platform's execution + data state on a replacement device | Operator IT lead | Operator IT-team's backup-system audit log (Veeam / Commvault / Azure Backup / AWS Backup / Acronis — whichever the IT team operates) |

#### 6.5.2 Just-in-time (JIT) access pattern

The Operator IT lead's elevated privileges are **default-OFF**;
the account operates with standard-user permissions for routine
work and is elevated only for the specific operation being
performed. The recommended JIT procedure is the operator IT team's
standard PAM-broker workflow:

1. **Default state**: Operator IT lead's elevated permissions are
   OFF; the account operates with standard-user permissions for
   routine work.
2. **JIT activation request**: Operator IT lead requests
   elevation via the operator IT team's PAM broker (CyberArk
   PAM, BeyondTrust Privileged Remote Access, Microsoft Entra
   PIM, Azure AD PIM, HashiCorp Boundary, Teleport, AWS IAM
   Identity Center + Session Manager — whichever the IT team
   operates; see §6.5.4 for the acceptable-tooling list).
3. **Approval gate**: typically requires a second-person approval
   (per IT team's PAM policy) OR a documented standing approval
   for low-risk operations (e.g., a recurring quarterly
   secrets-rotation task).
4. **Time-boxed activation**: elevation is granted for a
   documented duration (typically ≤4 hours; SHOULD NOT exceed
   24 hours for any one operation; the upper bound is set by the
   operator IT team's PAM policy).
5. **Operation performed**: Operator IT lead performs the
   privileged operation within the elevation window.
6. **Auto-revocation**: PAM broker revokes elevation at window
   expiry; no manual deactivation required (the time-box is
   enforced by the broker, not by the operator).
7. **Audit-trail evidence**: PAM broker emits its standard audit
   event (CyberArk Vault audit log / BeyondTrust audit log /
   Microsoft Entra audit log / Boundary audit log / Teleport
   audit log / AWS CloudTrail). If the operation also has a
   platform-side audit-event correlate (per the §6.5.1
   inventory), the platform-side event SHOULD reference the PAM
   session ID where possible.

**Honest scope**: the platform has **NO standing
approval-workflow integration with any PAM broker**. Steps 2-6
happen entirely in the operator IT team's PAM tooling; step 7 is
best-effort cross-referencing (the platform-side audit event
carries a free-form `details.pam_session_id` value if the operator
chooses to record it, but the platform does not validate the
session ID against any broker API).

#### 6.5.3 Break-glass procedure

For emergencies where standard JIT approval is not possible
(e.g., active P1 incident under IR runbook §2; regulator
records-request response under a tight clock per IR runbook §D.1;
credential-compromise containment under IR runbook §C.6 first
15 minutes), the operator IT team operates a break-glass
procedure:

1. **Trigger**: documented P1 incident (per IR runbook §2) OR
   external-deadline emergency (per IR runbook §D.1 regulator
   records request OR §C.6 credential-compromise containment).
2. **Self-elevation**: Operator IT lead self-elevates without
   prior approval, using a documented break-glass credential
   held in the operator IT team's PAM broker's break-glass vault
   (CyberArk PSM break-glass account; Microsoft Entra PIM
   emergency-access account; Azure AD break-glass-account
   pattern; AWS root-account break-glass; Vault root token in
   break-glass-only sealed-shamir state).
3. **Mandatory same-day disclosure**: within ≤2 hours of
   break-glass elevation, Operator IT lead notifies platform
   owner + at least one second person on the operator IT team
   (the operator-IT-team-second-person + platform-owner pair is
   the two-person disclosure floor; tenant POC notification is
   per the IR runbook severity-tier escalation matrix).
4. **Postmortem**: a postmortem per
   `compliance/runbooks/postmortem_template.md` is mandatory
   within 5 business days of the break-glass elevation,
   regardless of whether the break-glass operation was successful
   (a "we elevated but didn't need to" event is just as much a
   postmortem trigger as a "we elevated and acted" event).
5. **Audit-trail evidence**: break-glass credentials emit
   dedicated PAM-broker audit events (with elevated severity
   flags in every broker on the §6.5.4 list); the platform-side
   incident-response audit-log events (per IR runbook §C / §D
   per-incident sub-section) link to the PAM session ID where
   possible (best-effort cross-referencing per §6.5.2 step 7).

#### 6.5.4 Acceptable PAM tooling for the Operator IT team

The operator's IT team may use any of the seven PAM products
below (or propose another via the cloud-service-governance §5
vendor-risk assessment in
`compliance/frameworks/cloud_service_governance.md`).
Verification of each vendor's publicly-published compliance
attestations was performed via WebSearch against the vendor's
trust portal on 2026-05-22; gated artefacts are marked
"operator must obtain on request".

| Product | Vendor | Best fit | Authentication into | Audit format | Compliance attestations (verified 2026-05-22) |
|---|---|---|---|---|---|
| **CyberArk PAM** (Privilege Cloud + Endpoint Privilege Manager + Self-Hosted Vault) | CyberArk Software Ltd. | Enterprise / regulated industries | SAML / OIDC + MFA | CyberArk Vault audit log + Privilege Cloud audit log | SOC 2 Type 2 (Privilege Cloud + EPM); FedRAMP High Authorization (Endpoint Privilege Manager + Workforce Identity); Common Criteria certified (Dutch NSCIB + American NIAP) for Vault / PSM / PSMP / CPM / PVWA. ISO 27001 not explicitly published in vendor's public trust statements — operator must obtain on request from CyberArk trust portal (`https://www.cyberark.com/trust/compliance/`). |
| **BeyondTrust Privileged Remote Access** (and Password Safe) | BeyondTrust Corp. | Cross-cloud + on-prem; cross-platform Windows/macOS/Linux | SAML / OIDC + MFA | BeyondTrust audit log | SOC 2 Type 2 (BeyondTrust cloud-products portfolio); ISO/IEC 27001 + ISO/IEC 27701 (PIMS); compliance page: `https://www.beyondtrust.com/trust-center/industry-certifications`. Full reports under NDA. |
| **Microsoft Entra Privileged Identity Management (PIM)** | Microsoft | Microsoft-Azure-centric operators; operators already on Microsoft Entra ID | Microsoft Entra ID + MFA | Microsoft Entra audit log + Azure Monitor + Privileged-access audit log | SOC 1 + SOC 2 Type 2 + SOC 3; ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018; FedRAMP High; HIPAA; HITRUST. PIM is in scope of Microsoft Entra ID's compliance program. Reports via Service Trust Portal (operator-pullable under NDA). |
| **HashiCorp Boundary** | HashiCorp | Cross-cloud + zero-trust; operators already on Vault | OIDC / SAML + MFA | Boundary audit log (file backend OR syslog OR socket) | Included in scope of HashiCorp's ISO/IEC 27001:2022 certificate (`https://www.hashicorp.com/assets/1706552209-iso-27001_2022-compliance-certificate-hashicorp-2024-final.pdf`); ISO 27017 + ISO 27018 in scope. SOC 2 Type 2 covers HCP managed services. Boundary-specific SOC 2 attestation under NDA via `customertrust@hashicorp.com`. |
| **Teleport** | Gravitational, Inc. (Teleport) | Modern cloud-native; SSH/Kubernetes/database broker use case | OIDC / SAML + MFA | Teleport audit log (structured event stream; exportable to SIEM) | SOC 2 Type 2 (cloud + self-hosted); ISO/IEC 27001; HIPAA. Trust portal: `https://trust.goteleport.com/`. Reports under NDA. |
| **AWS IAM Identity Center + Session Manager** | Amazon | AWS-centric operators | AWS IAM + MFA | AWS CloudTrail (every IAM Identity Center API call + every Session Manager session start / stop logged) | SOC 1 + SOC 2 + SOC 3; ISO/IEC 27001 + ISO/IEC 27017 + ISO/IEC 27018; FedRAMP High in AWS GovCloud (US-East + US-West); HIPAA; PCI DSS. Reports via AWS Artifact (operator-pullable under NDA). |
| **Azure AD PIM** (legacy naming — same product as Microsoft Entra PIM above) | Microsoft | Operators on Microsoft Entra ID who still reference the legacy product name in their PAM policy | Microsoft Entra ID + MFA | Same as Entra PIM row above | Same attestations as Entra PIM row above. Listed separately because operator IT teams running older Microsoft licensing contracts may reference "Azure AD PIM" by name in their existing PAM policy — the attestations are unchanged. |

**For each row above**: the operator IT team must verify the
specific attestations against the vendor's currently-published
trust portal at the time the PAM tool is selected. Attestation
freshness expires annually; the operator IT team's quarterly
access review per §5.2 SHOULD include a check that the chosen
PAM tool's attestations are still current. A specific attestation
that is paywalled or not published gets the honest answer
"operator must obtain on request" — never a fabricated claim.

#### 6.5.5 Honest scope statement

- The platform's commitment is to **consume PAM-broker
  audit-event references where possible**, NOT to operate its
  own PAM broker. The operator IT team owns the PAM choice + JIT
  workflow + break-glass procedure; the platform documents the
  acceptable tooling and the inventory of privileged operations
  that the chosen PAM tool brokers.
- The platform owner + operator IT lead MUST document the chosen
  PAM product in a per-deployment access-control review
  (quarterly, per §5.2); the choice goes in the operator IT
  team's ticketing system alongside the secrets-manager-of-record
  choice (per §3.6).
- **"Implemented (basic)"** in this context = JIT pattern
  documented + break-glass procedure documented + acceptable
  PAM-tool list + privileged-operations inventory + honest-scope
  statement. **"Advanced"** = platform-internal PAM-broker
  integration via SDK (e.g., a `tnv/pam/cyberark.py`,
  `tnv/pam/entra_pim.py`, `tnv/pam/boundary.py`,
  `tnv/pam/teleport.py` adapter set that consumes the broker's
  audit-event stream and emits platform-side correlating events
  with the PAM session ID) — TODO; not on the current roadmap.
- A tenant questionnaire that asserts "the platform brokers
  privileged access via PAM" would be **factually wrong**. The
  honest answer is: the operator IT team's chosen PAM broker
  (one of the seven products in §6.5.4) IS the PAM brokering
  surface; the platform documents the acceptable tooling and
  references the broker's audit-event stream from §6.5.1 step 7.
- This subsection closes ISO/IEC 27001:2022 A.8.2 from **Partial**
  to **Implemented (basic)** and refreshes the anchor for
  ISO/IEC 27001:2013 A.9.2.3 (the 2013 predecessor).

#### 6.5.6 Cross-references

- **§6.2** (Operator vs Operator IT lead) — the upstream
  separation-of-duties posture this §6.5 extends with the JIT +
  break-glass + acceptable-PAM-tooling dimensions.
- **§3.6** (Authentication-information storage — secrets-manager-
  of-record) — the most privileged platform-adjacent surface;
  secrets-manager configuration is the second row in the §6.5.1
  privileged-operations inventory; the operator IT team's PAM
  broker access into the chosen secrets manager is a JIT-gated
  operation.
- **`compliance/runbooks/incident_response.md` §C.6** (credential
  compromise) — privileged-account incidents enter the IR runbook
  through §C.6; the break-glass procedure in §6.5.3 above routes
  credential-compromise-triggered self-elevation back into the
  IR runbook for the credential-rotation + MFA-enforcement +
  audit-log access-event review.
- **`compliance/runbooks/business_continuity_plan.md` §3**
  (laptop-loss contingency) — the IT lead role intersects with
  the BCP's replacement-laptop issuance; the BCP §3 procedure
  operates under the JIT / break-glass procedure documented in
  this §6.5.
- **`compliance/frameworks/cloud_service_governance.md` §4** —
  cloud sub-service opt-in / disable is the third row in the
  §6.5.1 privileged-operations inventory; the cfg-flag flip is
  a JIT-gated operation.
- **`compliance/frameworks/independent_security_review_roadmap.md`
  §4** — pen-test / code-review engagement contract signing is
  the seventh row in the §6.5.1 privileged-operations inventory.
- **`compliance/questionnaires/caiq_v4_response_template.md`
  IAM-06** — the CAIQ privileged-access question whose pre-baked
  answer anchors to this §6.5.
- **`compliance/questionnaires/sig_lite_response_template.md`
  Section I (I.1.5)** — the SIG Lite privileged-account question
  whose pre-baked answer anchors to this §6.5.

---

## Section 7 — Honest scope statement & document control

### 7.1 Honest scope statement

This document is a **policy document**; it does NOT include any of
the following:

- **Technological enforcement of role separation.** Operator,
  Reviewer, and (in single-person teams) Operator IT lead share
  the same Windows account by default. Separation is procedural
  and audit-log-evidentiary, not token-based.
- **MFA enforcement at the platform level.** MFA is whatever the
  operator's Windows account / IdP enforces.
- **SSO integration.** The platform consumes `$env:USERNAME` only;
  it does not integrate SAML / OIDC / Kerberos.
- **Internal IAM / user directory.** The platform stores no
  passwords, issues no tokens, manages no sessions.
- **Privileged-access-management (PAM) brokering.** Operator IT
  lead actions are procedural; no platform-side PAM enforcement.
- **Tenant-side authentication.** Tenants do not authenticate to
  the platform; tenant access is contract-level + delivery-channel-
  mediated.

These remain **operator-IT-team-scope**. A tenant questionnaire
that asserts any of the above against this policy would be
factually wrong.

### 7.2 "Implemented (basic)" definition

**Implemented (basic)** means: documented policy + roles + identity
sources + authorisation gates + review procedure + audit-log
integration.

**Advanced** would mean: technological role separation (operator
account vs reviewer account vs IT-lead account on the same laptop,
each requiring a distinct login); MFA enforcement at the platform
level (independent of Windows MFA); an internal IAM for sales
engineering; PAM brokering for IT-lead actions; tenant-side
platform identity (a tenant portal with per-tenant logins). None
of the above is in scope for the single-laptop platform posture
today, and none is on the platform's roadmap.

Customers requesting "advanced"-level access control are pointed
to this section and asked to escalate to per-tenant counsel.

### 7.3 Version

- **Current version**: v1.2
- **Last reviewed**: 2026-05-23
- **Next scheduled review**: 2027-05-23 (annual minimum); earlier
  on any of: a new role added to the platform's user surface, a
  new tenant requesting role-separation language in their DPA, an
  operator IT team policy change that materially shifts the
  laptop-account / IdP posture, an incident under IR runbook
  §C.6 (credential compromise) that triggers a documented
  procedure revision.

### 7.4 Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial policy. Closes ISO/IEC 27001:2013 A.9.1.1 from **Partial** to **Implemented (basic)** and ISO/IEC 27001:2022 A.5.15 from **Partial** to **Implemented (basic)**. Six-role taxonomy: Operator, Reviewer, Operator IT lead, Sales engineering, Tenant, Vendor sub-processor. Identity sources: Windows account (primary), operator IdP (optional), vendor API keys (for cfg-flag-gated cloud sub-services), per-tenant DPA (contract-level). Authorisation gates: tenant isolation (24 pytest cases — primary control), filesystem ACLs (operator-dependent), NERC CIP classification, publishability, masking policy, review state. Provisioning / quarterly review / revocation procedure documented; cross-references cloud-service governance §4 disablement, BCP §3 laptop-loss, IR runbook §C.6 credential compromise. Honest scope statement preserves the single-laptop posture: no MFA, no SSO, no internal IAM, no PAM brokering. |
| v1.2 | 2026-05-23 | `compliance` agent | Added §6.5 ("Privileged access rights — PAM brokering") closing ISO/IEC 27001:2022 A.8.2 ("Privileged access rights") and ISO/IEC 27001:2013 A.9.2.3 ("Management of privileged access rights") from **Partial** to **Implemented (basic)**. Five sub-sections: §6.5.1 eight-row privileged-operations inventory (laptop administration / secrets-manager configuration / cloud sub-service opt-in or disable / destruction-certificate execution / audit-log archival / vendor sub-service credential rotation / pen-test or code-review engagement contract signing / backup or restore from BCP procedures — each with privileged-because reason + performed-by role + audit anchor); §6.5.2 seven-step just-in-time (JIT) access pattern (default-off → request → second-person approval → time-boxed activation typically ≤4 hours never >24 hours → operation performed → auto-revocation → audit-trail evidence with optional PAM session ID cross-reference); §6.5.3 five-step break-glass procedure for P1 incidents / regulator-deadline emergencies / IR §C.6 credential-compromise containment (self-elevation → ≤2-hour mandatory disclosure to platform owner + second person → mandatory postmortem within 5 business days → audit-trail evidence with PAM session ID linkage); §6.5.4 seven-row acceptable PAM tooling list (CyberArk PAM / BeyondTrust Privileged Remote Access / Microsoft Entra PIM / HashiCorp Boundary / Teleport / AWS IAM Identity Center + Session Manager / Azure AD PIM as legacy-naming alias) with verified compliance attestations as of 2026-05-23; §6.5.5 honest-scope statement (the platform has NO platform-internal PAM broker; operator IT team owns the PAM choice + JIT workflow + break-glass procedure); §6.5.6 cross-references to §6.2 + §3.6 + IR runbook §C.6 + BCP §3 + cloud-service governance §4 + independent-security-review-roadmap §4 + CAIQ IAM-06 + SIG I.1.5. Seventeenth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |
| v1.1 | 2026-05-22 | `compliance` agent | Added §3.6 ("Authentication-information storage — secrets-manager-of-record") closing ISO/IEC 27001:2022 A.5.17 ("Authentication information") and ISO/IEC 27001:2013 A.9.2.4 / A.9.3.1 / A.9.4.3 (all merged into 2022 A.5.17) from **Partial** to **Implemented (basic)**. Six secrets-manager-of-record rows: Windows DPAPI, Azure Key Vault, AWS Secrets Manager, HashiCorp Vault, 1Password Business, Bitwarden Business — each with verified compliance attestations as of 2026-05-22 (gated artefacts marked "operator must obtain"). Operator workflow documents selection, per-tenant scoping, what is stored (vendor API keys per §3.3 + `tnv/masking.py` salts + customer-portal delivery credentials + IdP refresh tokens), platform-side consumption (TODO build item), audit logging (secrets-manager-side is the system of record). Honest-scope statement: the platform code reading from the secrets manager at runtime is a TODO build item; today no production-secret consumption path exists; the list of acceptable secrets managers IS the operator-facing policy decision and the platform's commitment is documentation-grade. Sixteenth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |

### 7.5 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Platform owner | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Operator IT lead | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/frameworks/iso_27001_control_map.md` Section 1 A.9
  family (2013) and Section 2.4 A.5.15 / A.5.16 / A.5.17 / A.5.18 /
  A.8.2 / A.8.3 / A.8.5 (2022) — the controls closed by this
  policy.
- `compliance/frameworks/cloud_service_governance.md` §4 — vendor
  sub-processor enablement / disablement procedure (Section 2 of
  this policy carries the vendor row; Section 3.3 carries the
  vendor API-key identity source; Section 5.3 cross-references the
  disablement procedure).
- `compliance/runbooks/business_continuity_plan.md` §3 — laptop-
  loss procedure (Section 6.2 of this policy cross-references for
  IT-lead privileged operations; Section 6.5 cross-references for
  the JIT / break-glass procedure under which the IT lead operates
  the §3 procedure).
- `compliance/runbooks/incident_response.md` §C.6 — credential
  compromise (Section 5.3 of this policy cross-references for
  incident-triggered revocation; IR runbook §C.6 itself carries a
  one-line back-reference at its top).
- `compliance/agreements/data_processing_addendum_template.md` §6.1
  + §9 + §10 — per-tenant authorisation flow (Section 3.4 of this
  policy cross-references).
- `compliance/audit/per_tenant_trigger_surface.md` — the per-tenant
  trigger audit; the per-tenant authorisation flow per this policy
  Section 3.4 flows through the trigger-surface verdict.
- `compliance/audit/per_tenant_onboarding_checklist.md` — the
  short-form checklist a sales engineer ticks per Section 5.1
  item 5 (new tenant onboarding).
- `compliance/runbooks/operator_scheduled_deletion_procedure.md` —
  the destruction-certificate procedure (Section 5.3 item 3 cross-
  references for tenant-termination revocation).
- `compliance/runbooks/threat_intelligence_consumption.md` §4 —
  threat-intel escalation matrix (Section 5.2 item 3 cross-
  references for the vendor-attestation-expiry / vendor-breach
  triggers that flow into the quarterly review).
- `compliance/questionnaires/caiq_v4_response_template.md` IAM
  domain — the concrete answers in IAM-01 / IAM-02 / IAM-03 /
  IAM-04 / IAM-05 / IAM-06 / IAM-07 reference this policy as their
  anchor; IAM-12 / IAM-13 (key management) anchor specifically to
  §3.6 (secrets-manager-of-record).
- `compliance/questionnaires/sig_lite_response_template.md`
  Section I (Identity & Access Management) — I.1.1 / I.1.2 / I.1.3 /
  I.1.4 / I.1.5 reference this policy as their anchor; the new
  I.1.6 (secrets management) anchor specifically references §3.6.
- `tnv/audit_log.py::KNOWN_EVENT_TYPES` — `review.state_changed`
  (reviewer actor; Section 6.1); `cloud_service.enabled` /
  `cloud_service.disabled` (vendor sub-processor authorisation;
  Section 2 vendor row + Section 5.3 item 4).
- `frontend/review_data.py::update_review_state` — the reviewer-
  override mechanism documented in Section 6.1; the
  `$env:USERNAME` default documented in Section 3.1.
- `tests/test_invariants.py` — the 24 tenant-isolation rejection
  cases referenced in Section 4.1; the schema-lock cases
  referenced in Section 4.3.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  fourteenth follow-up — parent audit document recording this
  deliverable.
