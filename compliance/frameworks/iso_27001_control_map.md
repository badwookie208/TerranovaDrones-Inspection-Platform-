# ISO/IEC 27001 control mapping — TerranovaDrones Inspection Platform

Audit date: 2026-05-22
Last substantive correction: 2026-10-16 (network surface — see **Scope correction** below)
Owner: `compliance` agent
Status: scaffold reference. This is the **consolidated** ISO/IEC 27001
Annex A control mapping for the platform. It supersedes the partial
mapping that previously lived inside `compliance/audit_log_retention.md`
(A.5 / A.8 / A.12 / A.16) and extends it with the four open families
(A.9 / A.13 / A.14 / A.18) called out in the 2026-05-22 regulatory
threshold audit. **As of 2026-05-22 the document also carries a Section 2
ISO/IEC 27001:2022 cross-walk** — Section 1 (the 2013 mapping) is
preserved for tenants whose MSAs still reference the 2013 revision;
Section 2 is the primary go-forward mapping target.

This document is a sales-engineering / customer-questionnaire
deliverable. It is NOT a certification. The platform has not been
audited against ISO/IEC 27001 by an accredited certification body.

## Scope correction (2026-10-16) — the platform is no longer a single-laptop tool

This mapping was written on 2026-05-22 against a platform that ran
entirely on the operator's laptop. **On 2026-06-26 the platform became a
hosted, multi-tenant SaaS** (hosting decision:
`docs/scoping/c9-hosting-target-2026-06-23.md`; go-live date:
`render-deploy.md` "Lessons from the 2026-06-26 first prod deploy";
topology: `render.yaml`): a FastAPI backend at `https://api.terranovadronesplatform.com`,
a Next.js customer web app at `https://app.terranovadronesplatform.com`,
a Render-managed Postgres, a report-render worker, two AWS S3 buckets,
Clerk for identity, Sentry for error capture, an edge→cloud publish
channel (ADR-0033), and a weekly off-site database backup run from
GitHub Actions. The operator desktop app still exists and also serves a
LAN field-tablet form. Every statement below of the form "no API / no
network service / no public-network application service / no cloud" is
therefore **false as of 2026-06-26**, and a customer questionnaire that
copied one would be a misstatement.

**Re-mapped on 2026-10-16 (first pass)**: the A.9 and A.13 scope notes;
A.9.1.2; A.13.1.1, A.13.1.2, A.13.1.3; A.14.1.2, A.14.1.3; the A.8.23
anchor; the A.5.34 summary bullet. **Second pass, same day**: A.9.2.1–6,
A.9.3.1, A.9.4.1–5, A.13.2.1, A.13.2.3, A.14.2.4, A.14.2.6, A.8.2.3,
A.12.4.2, A.18.1.5; dated correction blocks at the head of A.5.7, A.5.15,
A.5.23, A.5.30, A.5.34, A.7.4, A.8.10, A.8.32 (statuses moved to Partial
where the gap is the platform's); the A.6.6 aside; the §2.2 Physical row;
§2.5's two single-laptop sentences. Supplier register: six production
suppliers added (Categories 17–22, attestations *not recorded*). The 2022 cross-walk rows that point
at them (A.8.20, A.8.21, A.8.22, A.8.26) inherit the corrected text and
statuses (A.8.20–A.8.22 are now Partial); the A.9.1.2 cross-walk row was
corrected to A.5.15 per Annex B.

**What still blocks sending this document to a customer** — not rows in
this file any more, but the sibling documents the rows cite, which still
describe the laptop and must be re-issued: `access_control_policy.md`
(A.5.15 / A.9), `privacy_pii_protection.md` §1 (A.5.34),
`cloud_service_governance.md` §1.1 (A.5.23), `business_continuity_plan.md`
(A.5.30 — no hosted RTO/RPO), `threat_intelligence_consumption.md`
(A.5.7), the DPA template §5 ("TLS 1.3 minimum"), and the §2.2 status
counts, which are marked pending re-count. The May "Section 2.4" narrative
under each corrected heading is preserved as the record of that date.

**On the two previously unverified claims**: The API edge's TLS floor was measured externally on 2026-10-16 (Qualys SSL Labs, both Render ingress IPs): TLS 1.2 and TLS 1.3 only — no TLS 1.0 / 1.1 / SSL 3 — on both ingress IPs (216.24.57.16, 216.24.57.18), grade A; so the floor is TLS 1.2. A local `openssl` probe the same day was discarded — it terminated at the operator machine's antivirus TLS-interception proxy, not at Render's edge. The DPA
template's "TLS 1.3 minimum" therefore remains an unevidenced contractual
promise until that result is on file. And **nothing provisions the "daily
WORM snapshot to S3 Object Lock"** — it is a planned item in the retention
document, now stated as such in A.12.4.2.

**Gaps the re-map surfaced** are tracked, with dates and specifics, in the
internal annex `compliance/audit/iso_control_map_gaps_2026-10-16.md`
(not for customer distribution). Each is also reflected, phrased by
control and without operational detail, in the row it belongs to.

## Document layout

- **Section 1: ISO/IEC 27001:2013 Annex A mapping** (preserved for tenants
  still on the 2013 revision). All A.5 / A.8 / A.9 / A.12 / A.13 / A.14
  / A.16 / A.18 rows below.
- **Section 2: ISO/IEC 27001:2022 cross-walk** (added 2026-05-22). The
  2013→2022 control-number correspondence for every control in Section 1,
  plus platform mappings for the 11 new controls introduced in 2022.

---

# Section 1: ISO/IEC 27001:2013 Annex A mapping (preserved for tenants still on the 2013 revision)

## Standard version (Section 1)

Mapping in Section 1 is against **ISO/IEC 27001:2013** (the version whose
Annex A uses the A.5-A.18 numbering referenced by the 2026-05-22
audit). ISO/IEC 27001:2022 restructured Annex A into four themes
(Organizational / People / Physical / Technological) and reduced the
number of controls from 114 to 93. The 2022 cross-walk is **Section 2**
of this document; the standard's own 2013→2022 correspondence table is
ISO/IEC 27002:2022 Annex B.

## Status legend

- **Implemented** — control objective is met today by code, config,
  or a published platform document.
- **Partial** — partially met; specific gaps called out per row.
- **Operator-dependent** — control is satisfied jointly with the
  operator's IT environment (Windows laptop, IdP, storage destination)
  and the platform-side contribution is documented, but the operator
  must provide the remainder.
- **Provider-dependent** — the control is satisfied by a hosting, identity,
  storage or monitoring provider's own controls; the platform's
  contribution is the configuration it declares and the provider
  attestation it holds (none on file as of 2026-10-16). Added 2026-10-16.
- **Gap (planned)** — known gap; either a roadmap item or out of
  scope for the current platform shape (hosted SaaS + operator desktop
  app since 2026-06-26; rows written before that date may still say
  "single-laptop" — see the Scope correction).

## A.5 Information security policies

Originally documented in `compliance/audit_log_retention.md`
("Customer security questionnaire / framework alignment" table).
Reproduced here for one-page completeness.

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.5.1.1 | A set of policies for information security is defined, approved, published, and communicated. | This file + `compliance/audit_log_retention.md` + `compliance/agreements/data_processing_addendum_template.md` + the `compliance` agent persona document in `.claude/agents/`. | Implemented |
| A.5.1.2 | Policies are reviewed at planned intervals. | Audit cadence: at least annual; latest pass `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. | Implemented |

## A.8 Asset management

Originally documented in `compliance/audit_log_retention.md`. Reproduced
here for completeness.

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.8.1.1 | Asset inventory. | Each model artifact is in `ml/cards/<domain>/` with a model card; each detection record carries `model_version` (working agreement #4). Detection records are themselves inventoried via the per-domain `MODEL_VERSION_REGISTRY`. | Implemented |
| A.8.2.1 | Information classification. | `nerc_cip_classification` enum on `SubstationDetection`; `data_classification` enum on `AgricultureDetection`; cross-domain `{public, internal, client-confidential, BCSI}` per DPA §3. | Implemented |
| A.8.2.2 | Labelling of information. | The classification field is non-optional on substation and agriculture extractions; `unknown` substation values trigger the `nerc_cip_unclassified` quality flag and block publication. | Implemented |
| A.8.2.3 | Handling of assets. | DPA §5 (encryption-at-rest / TLS for in-transit — **the template says "TLS 1.3 minimum"; the edge's floor is measured externally as TLS 1.2 and TLS 1.3 only — no TLS 1.0 / 1.1 / SSL 3 — on both ingress IPs (216.24.57.16, 216.24.57.18), grade A; so the floor is TLS 1.2, see A.13.2.1**) — handling of the file-system artifacts is operator-dependent below the platform's contract boundary. No encryption-at-rest setting for S3 or the managed Postgres is recorded anywhere in the repo; state it from the providers before claiming it. Substation imagery classified BCSI / CEII would land in the shared tenant storage bucket; CIP-011-style encryption and access-logging expectations are unverified (no S3 access logging is recorded). No substation imagery has been processed yet. | **Partial** — platform-owned assets; encryption-at-rest and access logging unverified |

## A.12 Operations security

Originally documented in `compliance/audit_log_retention.md`. Reproduced
here for completeness.

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.12.1.1 | Documented operating procedures. | `compliance/runbooks/README.md` (v1.0, 2026-05-23) — the platform's authored runbook index. Three sections: Section 2 (7-runbook inventory with version + last-reviewed + one-sentence purpose + cadence + primary actor + framework anchor per row); Section 3 (8-cadence calendar mapping Continuous / Per-incident / Per-change / Per-tenant-lifecycle / Daily / Weekly / Quarterly / Annual to the primary procedure); Section 4 (5 placeholder files documented with referencing-runbook list + trigger for creation + status). Cross-references the quarterly self-assessment §3.8 sanity-check item that confirms the index reflects the current inventory. | Implemented (basic) |
| A.12.1.2 | Change management. | `compliance/runbooks/change_management_procedure.md` (v1.0, 2026-05-23) — the platform's authored change-management procedure. Eight sections: purpose & scope (in-scope = source code + pinned deps + model versions + compliance docs + audit-log event registry + ADRs + vendor sub-service opt-ins; out-of-scope = operator Windows OS + per-tenant `site.toml` + customer downstream + vendor-internal change-mgmt + counsel-led DPA clause changes); twelve change categories with documented audit anchors (git commit SHA universal anchor + category-specific events `dependency.cve_found` / `cloud_service.enabled` / `cloud_service.disabled` / `external_review.finding_remediated` / `data.masked` / `change.merged`); four-tier risk classification rubric (Routine / Standard / High-risk / Critical-Emergency) with examples and approval flows; 13-step standard change workflow (the trunk path); approval matrix; per-category execution detail (cross-references vulnerability-mgmt §3C / cloud-service-governance §4 / pen-test roadmap §5 / IR runbook §E.5+§C.6 / access-control policy §6.5 break-glass / postmortem template); rollback procedures; honest scope statement (permanent "basic" cap — no formal ticketing system; no CAB; no release-train cadence). One new audit event `change.merged` registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES` (20 → 21). The pre-existing anchors are preserved as the operative path: `model_version` stage progression (`scaffold -> candidate -> shadow -> prod`) per `ml/inference/*/_version.py`; per-domain ADRs under `docs/adr/`; PR review via the `reviewer` agent (`.claude/agents/reviewer.md` rubric); pytest invariant suite at `tests/test_invariants.py` (140 tests) as the regression catch. (Corrected 2026-10-16: merges to `main` require seven CI checks, admins enforced, history append-only since 2026-10-19; no review gate while there is one maintainer — see A.9.4.5 / A.8.32.) | **Partial** — procedure documented; review gate not enforced |
| A.12.4.1 | Event logging. | `audit_log` table contract per `compliance/audit_log_retention.md`; every access / mutate / export / classification_change event captured. | Implemented (specification); Operator-dependent (durable store) |
| A.12.4.2 | Protection of log information. | HMAC-signed entries and append-only schema for the desktop audit log (`tnv/audit_log.py`); the SaaS `audit_log` table is append-only by convention with `RESTRICT` on organisation deletion. **The "daily WORM snapshot to S3 Object Lock" is specified in `compliance/audit_log_retention.md` §"Where the records live" as *Planned* and is not provisioned** — nothing in `render.yaml` or `.github/workflows/` creates an Object Lock bucket or a snapshot. The only off-site copy of the SaaS audit rows is the weekly `pg_dump` (#873). 10-year retention is documented, not enforced (no purge job either). (Corrected 2026-10-16.) | **Partial** — protection by schema; WORM copy planned, not implemented |
| A.12.4.3 | Administrator / operator logs. | All `actor_principal` fields recorded on every audit-log entry. | Implemented |
| A.12.6.1 | Management of technical vulnerabilities. | `compliance/frameworks/vulnerability_management.md` (v1.0, 2026-05-23) — the platform's authored vulnerability-management framework. SCA tool inventory (pip-audit recommended default + osv-scanner / Dependabot / Snyk / Nexus IQ alternatives); weekly + advisory-triggered cadence; CVSS v4 triage rubric (Critical 48h / High 30d / Medium 90d / Low quarterly); `bin/tnv-sca-scan.ps1` runner (4 flags: -OutputDir / -EmitAuditEvent / -FailOnCritical / -EmitSBOM); CycloneDX SBOM emission; suppression spec (`.sca/suppressions.yaml`, 90-day expiry); `dependency.cve_found` audit event (#20 in `tnv/audit_log.py::KNOWN_EVENT_TYPES`). Cross-references threat-intel runbook §3 (human-feed path) and IR runbook §E.5 (Critical CVE escalation). `pip-audit==2.10.0` pinned in `requirements.txt`. (Corrected 2026-10-16: no automated scan runs in CI; Dependabot covers the desktop `requirements.txt` only; repository vulnerability alerts enabled 2026-10-19; Dependabot still watches only the desktop `requirements.txt` — see A.5.7 / A.14.2.4.) | **Partial** — framework documented; production dependencies unscanned |

## A.16 Information security incident management

Originally documented in `compliance/audit_log_retention.md`. Reproduced
here for completeness.

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.16.1.1 | Incident management responsibilities and procedures. | `compliance` agent persona "Incident response runbook" deliverable (lost-link, flyaway, near-miss, unauthorised access, regulatory inquiry); broader cybersecurity incidents route through operator's IT team. | Partial — runbook not yet authored |
| A.16.1.4 | Assessment of and decision on information security events. | `unpublishable_reasons` and review-state audit trail in `frontend/review_data.py` flag ML-output anomalies; `incident` event type defined in audit-log contract. | Implemented |
| A.16.1.7 | Collection of evidence. | 7-year incident-record retention per `compliance/audit_log_retention.md`. | Implemented (specification) |

---

## A.9 Access control (closes audit gap)

Honest scope note (corrected 2026-10-16): since 2026-06-26 the
platform **has** a shared authentication surface. The hosted backend
validates a Clerk-issued JWT (`CLERK_ISSUER` / `CLERK_JWKS_URL`) on every
`/api/v1` route through `get_current_user` (customer / staff) or
`get_current_pilot` (pilot portal) in `app/middleware/auth.py`, with
role-gated writes; the customer web app signs in through Clerk. The
unauthenticated API routes are `/health`, `/version`, the
Svix-signature-verified Clerk webhook, the edge-ingest endpoint (shared
secret compared in constant time), and the public lead form
`POST /api/v1/leads/free-flight-request` (rate-limited per IP,
`app/api/v1/leads.py`). Access to the
operator desktop app is still the operator's Windows user account. The
platform's data-layer contribution — tenant scoping on every record and
classification-driven publishability gating — is unchanged.

### A.9.1 Business requirements of access control

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.9.1.1 | An access-control policy is established, documented, and reviewed. | `compliance/frameworks/access_control_policy.md` (v1.0, 2026-05-22) — the platform's authored access-control policy: 6-role taxonomy (Section 2), identity sources (Section 3 — Windows / IdP / vendor API keys / per-tenant DPA), authorisation gates (Section 4 — tenant isolation + filesystem ACLs + NERC CIP classification + publishability + masking + review state), provisioning / quarterly review / revocation procedure (Section 5), separation-of-duties posture (Section 6), honest scope statement (Section 7). DPA §5 ("Security measures") + audit-log access-log requirements in `compliance/audit_log_retention.md` remain the contractual + technical anchors the policy cross-references. | Implemented (basic) |
| A.9.1.2 | Access to networks and network services. | **Corrected 2026-10-16.** Network services exposed: (1) the backend HTTPS API, `api.terranovadronesplatform.com` — TLS terminated by Render; every `/api/v1` route requires a Clerk JWT (`get_current_user` / `get_current_pilot`, `app/middleware/auth.py`) except the Svix-verified Clerk webhook, the edge-ingest endpoint (shared secret, constant-time compare) and the public lead form `POST /api/v1/leads/free-flight-request` (rate-limited per IP); `/health` and `/version` are unauthenticated and carry no customer data; SlowAPI rate limiting, a CORS allow-list, request-id and audit middleware on every request (`app/main.py`). (2) The customer web app, `app.terranovadronesplatform.com`, behind Clerk sign-in. (3) Render-managed Postgres: TLS required (`db_connect_args`, `app/core/config.py`), password auth; the public endpoint is allow-listed `0.0.0.0/0` in `render.yaml` (#872) because the GitHub-hosted backup, the rotation runbook and the restore runbook connect from outside Render and runner IPs are not pinnable. (4) S3: the backup bucket blocks all public access; app-storage objects are reached through presigned URLs (`app/core/object_urls.py`) except the `orgs/*` prefix (organisation logos), which the bucket policy makes world-readable by design (`render-deploy.md` §1d). (5) The operator desktop app's field-tablet LAN server (`terranova_operator/field_tablet/server.py`: uvicorn on `0.0.0.0`, plain HTTP, started by the operator, LAN-only; when launched from the operator GUI it requires a per-start generated auth code — `screens/intake_panels/field_tablet.py` — the library default of no code is reachable only by calling the server class directly). Access to raw imagery on the operator laptop remains file-system / Windows-account scoped. | **Partial** — API and web app: Implemented (basic). Postgres public endpoint: reachable from any source IP, gated by TLS + password only. LAN field-tablet server: plain HTTP on the operator's LAN, auth code per start. |

### A.9.2 User access management

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.9.2.1 | User registration / de-registration. | **Corrected 2026-10-16.** Customer / staff users: an org admin invites by e-mail (`POST /api/v1/users/invite`, `app/api/v1/users.py`), which creates a pending `User` row and a Clerk invitation; a Clerk `organizationMembership.created` webhook links the identity. **Self-provisioning is prevented by Clerk's restricted sign-up setting and the invite-only `/sign-up` page** (`frontend/src/app/sign-up/`), not by the backend: the `user.created` handler is link-only (an unknown identity gets `401 User not provisioned`, `app/middleware/auth.py`), but `organizationMembership.created` **creates the user — and the organisation — when Clerk reports a membership that has no row** (`app/services/clerk_webhook_service.py`), so a membership granted in the Clerk dashboard provisions access without an in-app invite. De-registration: admin deactivation (`is_active`, every request thereafter `403`) or Clerk `user.deleted` (row hard-deleted). Pilots are a separate table gated on `status = active`. `access_control_policy.md` §5 still describes the laptop-era procedure and needs re-issue. | Implemented (basic) — gate is Clerk-side; policy document stale |
| A.9.2.2 | User access provisioning. | **Corrected 2026-10-16.** Role on provisioning is derived from the Clerk org role: `admin` / `org:admin` → `admin`; `member` / `basic_member` / `org:member` → `analyst`; anything else → `viewer` (`clerk_webhook_service.py`). `field_tech` is assigned by an admin (`PATCH /api/v1/users/{id}`). Platform staff is a separate flag (`users.is_platform_staff`), not a role. Substation BCSI provisioning per the tenant's CIP-004 list remains a contract-level requirement, not a platform gate. | Implemented (basic) |
| A.9.2.3 | Management of privileged access rights. | **Corrected 2026-10-16.** Platform-side privileged roles: org `admin` (team management, site deletion) and platform staff (`require_staff`: cross-org read, org deletion, leads, quotes). Infrastructure-side privileged access — the Render dashboard (41 hand-entered `sync: false` secrets, the manual `DATABASE_URL` on both services), the AWS keys, GitHub admin, the Postgres password — **has no recorded holder list, no PAM brokering and no access review in the repo**; the rotation runbook covers the Postgres password only (90-day cadence; the one rotation on record is 2026-06-27 — 111 days ago on 2026-10-16, past the cadence). The laptop-era PAM text in `access_control_policy.md` §6.5 does not describe this. | **Partial** — platform roles implemented; infrastructure privileged access unrecorded and unreviewed |
| A.9.2.4 | Management of secret authentication information. | **Corrected 2026-10-16.** Customer passwords / MFA / sessions live in Clerk; the backend stores no password material (RS256 JWT validation only, `app/middleware/auth.py`). Platform secrets: Render env vars (hand-entered), GitHub Actions secrets (`BACKUP_*`, `AWS_*`), and on the operator machine a plaintext configuration file that holds the edge-ingest shared secret and delivery credentials (location in the internal annex). Rotation: Postgres password runbook only; Clerk / S3 / Sentry / edge-secret rotation are TODO; the AWS backup keys date from 2026-06-26. | **Partial** — one secret has a rotation procedure; the rest do not |
| A.9.2.5 | Review of user access rights. | **Corrected 2026-10-16.** No periodic access review of SaaS users is evidenced. The audit log records a role change or deactivation only as `PATCH /api/v1/users/{id}` + status code — **no before/after values** (`manage_user` does not call `route_audit`), and role changes made in Clerk arrive via the webhook, which is excluded from `AuditMiddleware`. An admin can list users (`GET /api/v1/users`) but nothing prompts a review. The quarterly review in `access_control_policy.md` §5.2 audits Windows accounts, not Clerk orgs. | **Partial** — no review procedure for SaaS users; audit trail lacks old→new role |
| A.9.2.6 | Removal or adjustment of access rights. | **Corrected 2026-10-16.** Admin deactivation takes effect on the next request (`403 Account deactivated`); a `409` guard prevents removing an organisation's last active admin; Clerk `user.deleted` hard-deletes the row (audit rows keep the e-mail in `actor_label`). Organisation deletion is staff-only and refuses while invoices or audit rows exist. **Deleting a site, defect or organisation does not delete or revoke its S3 objects** (the only `store.delete` call is a rollback path). Tenant termination per DPA §9 remains contract-level. | Implemented (basic) — S3 objects outlive the records |

### A.9.3 User responsibilities

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.9.3.1 | Use of secret authentication information. | **Corrected 2026-10-16.** Customer and pilot credentials are Clerk-managed. **Measured from the production dashboard 2026-10-19:** one user account exists (the owner's); **no MFA strategy is enabled and MFA is not required** — the account that administers every tenant is password-only. Session lifetime and password rules remain unrecorded. Operator desktop: the operator's Windows credentials. Field app: Clerk token in the device secure store (`mobile/src/lib/token-cache.ts`); the local SQLite copy of site data is not encrypted by the app. | **Partial** — delegated to Clerk; no MFA enabled on the only account |

### A.9.4 System and application access control

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.9.4.1 | Information access restriction. | Tenant isolation is enforced in the **application layer**: every record carries `tenant_id` / `organization_id`; `require_role` / `require_staff_or_role` gate each route; sub-organisation visibility via `accessible_org_ids` (own org + direct children; staff see all) in `app/services/org_access.py`; a `field_tech` sees only assigned sites and may write only `status`, `notes`, `field_assessment` and `field_assessment_reason` on a defect (`FIELD_TECH_WRITABLE_FIELDS`, `app/services/defect_service.py`); the field sync and punch-list exports apply the same site-visibility filter. **There is no Postgres row-level security** — a bug in a query is the failure mode. The original laptop-era anchors (`tests/test_invariants.py` tenant-identity rejection across four domains; publishability gate; NERC CIP classification gate) still hold for the desktop pipeline. (Corrected 2026-10-16.) | Implemented (basic) — application layer only; no RLS |
| A.9.4.2 | Secure log-on procedures. | **Corrected 2026-10-16.** Customer web app and field app: Clerk hosted sign-in; the backend validates the RS256 JWT against `CLERK_ISSUER` / `CLERK_JWKS_URL` on every request; pilots additionally need `status = active`. The `dev-<email>` bypass tokens are refused at boot in `prod` / `staging` (`app/core/config.py`). MFA: measured 2026-10-19 — no strategy enabled, not required; the only account is the owner's. Operator desktop: Windows log-on. | **Partial** — hosted sign-in works; MFA off |
| A.9.4.3 | Password management system. | **Corrected 2026-10-16.** Delegated entirely to Clerk for customers, staff and pilots; no password hashing or storage exists in the backend. Platform-side authentication material (Render secrets, GitHub secrets, `~/.tnv/delivery.toml`, vendor API keys) is held per `access_control_policy.md` §3.6's secrets-manager-of-record list on the operator side — except the operator-machine delivery configuration, which is plaintext on disk. | **Partial** — delegated to Clerk; password policy unrecorded |
| A.9.4.4 | Use of privileged utility programs. | **Corrected 2026-10-16.** Privileged utilities now exist: the Render dashboard and its shell, `psql` against the external DB URL (rotation / restore runbooks), `scripts/migrate.py` (every deploy) and `scripts/recovery_wipe.py` (a one-time escape hatch behind `ALEMBIC_RECOVERY_WIPE=1`, documented in `render.yaml` as never to sit in the deploy chain), `aws` with the backup keys, and the `tnv` CLI on the operator machine. Their use is logged only by the providers (Render events, GitHub run logs); the platform's audit log does not see them. | **Partial** — utilities identified; use not centrally logged |
| A.9.4.5 | Access control to program source code. | **Corrected 2026-10-16.** The repository is private. Branch protection on `main` (hardened 2026-10-19) requires seven CI checks (backend, operator, process_worker and tnv pytest shards; Playwright; migration drift; mobile tests), is enforced for admins, and blocks force-pushes and deletion. It does **not** require pull-request reviews, signed commits or linear history — reviews are deliberately off while there is a single maintainer (who could not approve their own PR). `secrets-rotation.md` §"does NOT defend against" and the May text claiming required reviews are therefore wrong. | Implemented (basic) — CI-gated, admin-enforced, append-only history; no review gate (solo) |

---

## A.13 Communications security (closes audit gap)

Honest scope note (corrected 2026-10-16): the platform **does**
transmit. Outbound: the edge→cloud publish of analyzed findings
(ADR-0033; HTTPS to the backend's custom domain — the client does not
enforce the scheme, the configured endpoint does; shared-secret
credential resolved from the operator's `~/.tnv/delivery.toml`), report PDFs / photos / orthomosaics to the S3
app-storage bucket, the weekly `pg_dump` to the private S3 backup bucket
(from a GitHub-hosted runner, `.github/workflows/weekly-backup.yml`),
error events to Sentry. Inbound: Clerk webhooks (Svix-signed), the
customer web app's API calls, field-app sync. An SMTP client exists in
code; the `SMTP_*` values are `sync: false` dashboard secrets, and as of
the last check (2026-09-08) none was set — the platform has never sent
an e-mail (not confirmable from the repo alone). Customer-facing deliverables still travel via
the operator's chosen channel per the master agreement, and every
packaged deliverable writes a `deliverable.egressed` audit record. The
platform's contribution to A.13 is TLS on every hosted hop (the LAN
field-tablet server speaks plain HTTP), authenticated endpoints, and
the audit trail of what travelled where.

### A.13.1 Network security management

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.13.1.1 | Network controls. | **Corrected 2026-10-16.** Hosted side: TLS terminated at Render's edge (Let's Encrypt on the custom domains); backend and worker reach Postgres over Render's private network via the internal hostname; the Postgres public endpoint requires TLS + password and is allow-listed `0.0.0.0/0` **by declaration in `render.yaml`** (#872 — an empty list there means "block all external" and silently disabled the off-site backup from a period in 2026 (internal annex); a dashboard edit of a blueprint-declared field is reverted on the next sync); S3 backup bucket blocks public access, app bucket is presigned except the public `orgs/*` logo prefix. Operator side: the laptop's network and the LAN segment the field-tablet server listens on are the operator's IT scope. | **Partial** — a database endpoint open to every source IP is a weak network control, mitigated by TLS + password rather than by the network; closing it means moving the backup, rotation and restore paths inside Render. Laptop / LAN: Operator-dependent. |
| A.13.1.2 | Security of network services. | **Corrected 2026-10-16.** Network services are supplied by Render (compute + managed Postgres), AWS S3, Clerk (identity), Sentry, GitHub (CI + backup runner). all six are now rowed in `compliance/audit/supplier_register.md` (Categories 17–22); **no attestation copy and no service-level terms are on file for any of them**. Platform-side: TLS on every hosted hop, JWT / Svix / shared-secret authentication per endpoint, rate limiting, `/version` for deploy verification; the off-site backup's health is surfaced by the `backup-failure` issue flow (#873). No SLA from the platform to customers. | **Partial** — providers registered; no attestation copies or service-level terms on file |
| A.13.1.3 | Segregation in networks. | Tenant isolation is enforced at the data layer (`tenant_id` in every record, visibility gate on every query) rather than the network layer: all tenants share one backend, one database and one bucket. Render's private network separates the services from the public internet; there is no per-tenant network segregation. | **Partial** — no network segregation between tenants; isolation is logical (data layer), evidenced under A.9.4.1 / A.8.3. |

### A.13.2 Information transfer

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.13.2.1 | Information transfer policies and procedures. | **Corrected 2026-10-16.** The API edge's TLS floor was measured externally on 2026-10-16 (Qualys SSL Labs, both Render ingress IPs): TLS 1.2 and TLS 1.3 only — no TLS 1.0 / 1.1 / SSL 3 — on both ingress IPs (216.24.57.16, 216.24.57.18), grade A; so the floor is TLS 1.2. A local `openssl` probe the same day was discarded — it terminated at the operator machine's antivirus TLS-interception proxy, not at Render's edge. The DPA template §5 promises "TLS 1.3 minimum"; do not repeat that figure to a customer until the measured floor is on file, and align the template to it. Transfer paths: edge→cloud publish (HMAC-signed body, `X-Terranova-Signature`, idempotency key; the client does not enforce `https://` — the configured endpoint does), S3 uploads from backend / worker and a separate customer bucket from the desktop (`tnv/delivery/ship.py`), presigned read-back (900 s), field-app sync, Clerk webhooks, weekly `pg_dump` to S3. Platform-internal "auto-transmit" of regulatory submissions remains forbidden (methane threshold → draft to operator). Every desktop egress writes `deliverable.egressed` with channel, sensitivity class, recipient and bucket. | **Partial** — controls in place; TLS floor and DPA wording to reconcile |
| A.13.2.2 | Agreements on information transfer. | DPA template + per-tenant annex (data residency clause). (Corrected 2026-10-16.) The template's §5 "TLS 1.3 minimum" is not evidenced (the edge's floor is measured externally as: TLS 1.2 and TLS 1.3 only — no TLS 1.0 / 1.1 / SSL 3 — on both ingress IPs (216.24.57.16, 216.24.57.18), grade A; so the floor is TLS 1.2); its encryption-at-rest and data-residency clauses are not evidenced (no at-rest setting recorded; the S3 region is recorded inconsistently; Clerk and Sentry regions are unknown). Fix the template before the next DPA is signed. | **Partial** — annex per-tenant; template clauses not evidenced |
| A.13.2.3 | Electronic messaging. | **Corrected 2026-10-16.** The backend has a mailer (lead notifications, managed-flight notices, weekly admin digest, `app/services/mailer.py`) that falls back to log-only when `SMTP_HOST` is blank; as of the last dashboard check (2026-09-08) no SMTP was configured in production, so — if that is still the case — none of these has been sent (not confirmable from the repo). Clerk sends invitation e-mails itself. The operator desktop's `email` delivery channel uses its own `TNV_SMTP_*` (STARTTLS / SMTPS). No in-app messaging, no push notifications. | **Partial** — mail paths exist but are unconfigured; delivery unproven |
| A.13.2.4 | Confidentiality / non-disclosure agreements. | `compliance/agreements/non_disclosure_agreement_template.md` (v1.0, 2026-05-23) — the platform's authored mutual NDA template. Fourteen sections (header / recitals / definitions / carve-outs / six obligations / term + survival incl. perpetual extended survival for BCSI / CEII / farmer-confidential / return + destruction with retention carve-outs / compelled disclosure / no-license / remedies / governing law / miscellaneous / signature blocks / per-engagement metadata fill-in). Five enumerated engagement forms (sub-processor onboarding / customer-tenant trial / pen-test engagement / sales-engineering presentation / advisory consultation). Cross-references DPA §6.3 (confidentiality obligations incorporated by reference), destruction certificate template (return/destruction), sub-processor list (sub-processor disclosure), cloud-service opt-in (cloud sub-service governance), and IR runbook §D.3 (litigation hold). | Implemented (basic) |

---

## A.14 System acquisition, development and maintenance (closes audit gap)

This is the family where the platform has the most platform-coded
controls. The pytest invariant suite, the `reviewer` agent, the
model-version stage progression, the per-domain ADRs, and the
synthetic-data generators all live here.

### A.14.1 Security requirements of information systems

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.14.1.1 | Information security requirements analysis and specification. | Per-domain ADRs in `docs/adr/`; the working agreements in `CLAUDE.md`; the compliance agent persona's hard rules (tenant isolation, geolocation mandatory, model version + CRS recorded, audit log everything). | Implemented |
| A.14.1.2 | Securing application services on public networks. | **Corrected 2026-10-16.** The API and the customer web app are public-network application services. Controls in place: TLS (Render-terminated), Clerk JWT on every `/api/v1` route except the four public ones named in A.9.1.2, Svix signature on the Clerk webhook, constant-time shared-secret check on edge ingest, per-IP rate limit on the public lead form, SlowAPI rate limiting keyed on the forwarded client address (#174), CORS allow-list, request-id + audit middleware; dependency updates via Dependabot (no scheduled vulnerability scan exists — A.8.8). Gaps: no WAF, no external penetration test on record. | Implemented (basic) |
| A.14.1.3 | Protecting application services transactions. | **Corrected 2026-10-16.** The control asks that transactions be protected from incomplete transmission, misrouting, alteration, disclosure and replay. API-side transactions are the customer web app's calls and the field app's traffic (`GET /api/v1/field/sites/{id}/sync` to pull, `PATCH /api/v1/defects/{id}` to write a `field_assessment`): JWT-authenticated, role-gated, TLS in transit, written to the audit log by `AuditMiddleware` with a request id. Adjudication verdicts and deliverable packaging / egress are **desktop** operations (operator GUI, `tnv/delivery/ship.py`, `tnv/screening.py`), not API transactions; egress writes an append-only `deliverable.egressed` record locally. Not evidenced here: duplicate / replay protection on field-app sync. No payment transactions exist (invoices carry no payment mechanism). | **Partial** — transit confidentiality/integrity and audit are in place; replay / duplicate handling of field sync not evidenced. |

### A.14.2 Security in development and support processes

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.14.2.1 | Secure development policy. | Working agreements in `CLAUDE.md` (read before write; tenant isolation; geolocation mandatory; model version + CRS; audit log; reviewer-before-done); `cv-ml` and `compliance` agent hard rules. | Implemented |
| A.14.2.2 | System change control procedures. | Same anchor as A.12.1.2 above — `compliance/runbooks/change_management_procedure.md` (v1.0, 2026-05-23) is the platform's authored change-management procedure. The procedure documents twelve change categories with audit anchors; four-tier risk classification rubric; 13-step standard change workflow; approval matrix; per-category execution detail; rollback procedures. Closes A.14.2.2 and A.12.1.2 (2013) from Partial to Implemented (basic) under the same anchor — the 2013 standard split change management across A.12 (operations security) and A.14 (system acquisition / development) but the platform's procedure covers both contexts in one document. Model-version stage progression (`scaffold -> candidate -> shadow -> prod`) is documented as change category 3 in the procedure §6.3. The publishability gate in `tnv/<domain>.py` refuses to publish non-`-prod` rows — this remains the technological enforcement. Per-promotion ADRs remain the architectural-decision record. Honest-scope statement preserved in procedure §8.1: changes are git commits + PR reviews via the `reviewer` agent + pytest invariant suite — NO formal ticketing system; the "basic" verdict reflects exactly this posture, with no roadmap to "advanced". (Corrected 2026-10-16: same posture as A.12.1.2 — CI-gated and admin-enforced since 2026-10-19; no review gate while there is one maintainer.) | **Partial** — procedure documented; review gate not enforced |
| A.14.2.3 | Technical review of applications after operating-platform changes. | The pytest invariant suite at `tests/test_invariants.py` (101 tests covering tenant isolation, schema lock, publishability gate, path resolution, review-state atomic write) is the regression gate. | Implemented |
| A.14.2.4 | Restrictions on changes to software packages. | **Corrected 2026-10-16.** Dependencies are pinned (`requirements.txt`, backend `constraints.txt`); Dependabot opens weekly PRs for `pip` and `github-actions` (not `npm`); CI must pass before a pin changes on `main`. No scheduled SCA / `pip-audit` run exists in CI — the scan is a manual script (`bin/tnv-sca-scan.ps1`). Repository Dependabot alerts were enabled 2026-10-19; secret scanning is not available on this repository tier. | Partial — pinned + Dependabot; no automated SCA, no npm coverage |
| A.14.2.5 | Secure system engineering principles. | Documented as the working agreements in `CLAUDE.md`; reinforced per-agent in `.claude/agents/`. | Implemented |
| A.14.2.6 | Secure development environment. | **Corrected 2026-10-16.** Three environments: the developer laptop, GitHub-hosted CI runners (Windows + Ubuntu shards, ephemeral), and one Render production. **No staging environment exists** (`Settings.env` accepts `staging` but `render.yaml` defines none). Production refuses to boot with the auth dev-bypass on or the webhook secret blank, and hides the OpenAPI docs unless explicitly enabled. All production secrets are entered by hand in the Render dashboard. The developer laptop is also the operator's production desktop machine and holds real customer data (`sites/`, `customers/`), so development and production are not separated on that side. | **Partial** — no staging tier; developer and desktop-production machine are the same |
| A.14.2.7 | Outsourced development. | N/A — no outsourced development. | N/A |
| A.14.2.8 | System security testing. | `tests/test_invariants.py` runs on every change; the `reviewer` agent re-runs at PR time. | Implemented |
| A.14.2.9 | System acceptance testing. | The model-version stage gate `candidate -> shadow -> prod` is the acceptance gate; promotion requires the per-domain ADR. | Implemented |

### A.14.3 Test data

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.14.3.1 | Protection of test data. | The synthetic-data generators (`scripts/generate_solar_hotspot_synthetic_dataset.py`, `scripts/generate_methane_ogi_synthetic_dataset.py`, `scripts/generate_substation_component_synthetic_dataset.py`, `scripts/generate_agriculture_crop_stress_synthetic_dataset.py`) are the **only** test data on disk. No real customer data is used in the platform's automated test suite. Pytest does not load tenant data; the `_make_*` helpers in `tests/test_invariants.py` construct synthetic records inline. | Implemented |

---

## A.18 Compliance (closes audit gap)

### A.18.1 Compliance with legal and contractual requirements

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.18.1.1 | Identification of applicable legislation and contractual requirements. | `compliance/jurisdictions/us_federal.md` (Part 107, NERC CIP, FERC CEII, EPA OOOOb, PHMSA, CIPSEA); `compliance/jurisdictions/us_state_examples.md` (CO, NM, TX, CA examples). Each per-domain model card under `ml/cards/<domain>/` cites the regulatory anchors (EPA OOOOb / PHMSA / IEC TS 62446-3 / NETA MTS-2019 / NERC CIP / CIPSEA). | Implemented |
| A.18.1.2 | Intellectual property rights. | `compliance/frameworks/intellectual_property.md` (v1.0, 2026-05-23) — the platform's authored unified IP rights framework. Seven sections: purpose & scope (honest opening that the platform consumes OSS Python deps + commercial vendor SDKs + customer-supplied tenant data + cv-ml-produced model checkpoints; each carries distinct IP posture); 9-class IP inventory master table (Section 2 — platform first-party code / pinned Python deps (OSS) / drone SDK + camera firmware / model checkpoints / training data / customer-supplied imagery + metadata / derived deliverables / audit logs / documentation — each with regulatory authority + platform-side control + cross-reference); per-package license inventory for all 22 `requirements.txt` pins (Section 3) verified against PyPI metadata 2026-05-23 — 21 permissive (BSD-3-Clause / MIT / Apache-2.0 / PSF / MIT-CMU) + **1 LGPL-3.0+ (simplekml — honest finding flagged for redistribution implications, Section 3.3 + Section 5.2)**; model + training data IP (Section 4 — model checkpoint ownership + per-dataset license posture across the 13 model cards + customer-supplied imagery IP retention); 6-row cross-license interaction analysis (Section 5); IP infringement / takedown procedure (Section 6 — aligned with IR runbook §D.3 + change-management procedure §6); honest scope statement + document control (Section 7). Refreshes ISO/IEC 27001:2013 A.18.1.2 + ISO/IEC 27001:2022 A.5.32 from **Implemented** (without "basic" qualifier) to **Implemented (basic)**. Standard references cited in model cards remain paywalled-standard names + section references, not reproductions; CAIQ v4.0.3 question text remains paraphrased (CSA license is CC-BY) — both preserved as platform-side practices that the new framework cross-references. | Implemented (basic) |
| A.18.1.3 | Protection of records. | `compliance/audit_log_retention.md` defines the full per-record retention matrix (3 years to 25-30 years to 10 years per record class). | Implemented |
| A.18.1.4 | Privacy and protection of personally identifiable information. | `compliance/frameworks/privacy_pii_protection.md` (v1.0, 2026-05-23) — the platform's authored unified Privacy and PII Protection framework. Seven sections: purpose & scope (honest opening — the platform's PII surface is narrower than typical SaaS because there are no end-user accounts and no customer-facing identity surface); 9-class PII inventory master table (operator identity / operator credential / EXIF camera metadata / GPS-geolocation / tenant identifier / farmer confidential / BCSI / CEII / audit-trail metadata — each with regulatory anchor + platform-side control + field-catalogue reference); per-class lifecycle (collection / processing / retention / deletion for 5 representative classes plus 4 cross-referenced); 4-jurisdiction privacy regime mapping (US federal / US state / EU / UK with verified citations); 7-row DSR-handling table (right of access / rectification / erasure / portability / objection / restriction / automated decision-making — each mapped to platform tooling + operator role); privacy-by-design anchors (cross-reference inventory); honest scope statement. Closes ISO/IEC 27001:2013 A.18.1.4 + ISO/IEC 27001:2022 A.5.34 from **Partial** to **Implemented (basic)** under the same anchor. The compliance agent hard rule (never put PII into training datasets without documented blurring/consent) + the substation BCSI default + the agriculture farmer-confidential default are preserved as platform-side technical anchors that the framework cross-references. | Implemented (basic) |
| A.18.1.5 | Regulation of cryptographic controls. | Uses only publicly available standard cryptographic libraries (TLS via the hosting providers, HMAC-SHA256 for the edge contract, SCRAM in Postgres); no proprietary cryptography; export classification not formally assessed. (Corrected 2026-10-16.) | Implemented (basic) — classification unassessed |

### A.18.2 Information security reviews

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.18.2.1 | Independent review of information security. | `compliance/frameworks/independent_security_review_roadmap.md` (v1.0, 2026-05-22) — the platform's authored independent-security-review roadmap. Six review dimensions documented (external pen test; third-party code review; architecture review; SOC 2 Type II audit; ISO 27001 certification audit; OT-adjacent pen test). Vendor-selection criteria, findings-management procedure (P1 / P2 / P3 triage routed through IR runbook severity tiers), and customer-facing artifact delivery + redaction matrix. New `external_review.finding_remediated` audit event registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES` (17 → 18). Honest-scope sentence: "basic = roadmap + commitment + findings procedure + vendor-selection criteria + redaction matrix + annual review cadence + audit-log integration; 'advanced' = a completed pen test + retest with redacted summary on file, a SOC 2 Type II report, AND an ISO 27001 certificate". The `reviewer` agent remains the pre-merge internal review surface. | Implemented (basic) |
| A.18.2.2 | Compliance with security policies and standards. | Per-domain publishability gates in `tnv/<domain>.py` (`_is_publishable_model_version`) prevent non-`-prod` records from being delivered. Latest compliance audit: `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. **As of 2026-05-23 the formal quarterly cadence is anchored at `compliance/runbooks/quarterly_self_assessment.md` (v1.0, 2026-05-23) — the platform's authored unified quarterly self-assessment runbook** consolidating 8 quarterly cadences (access-control §5.2 + supplier-relationships §4.2 + threat-intel §3.5 + DLP §4.3 + monitoring §6.4 + vuln-mgmt §3 + IR §5 + BCP §7) into a single procedure. Verdict refreshed from **Implemented** (without "basic" qualifier) to **Implemented (basic)** per the twenty-sixth follow-up. | Implemented (basic) |
| A.18.2.3 | Technical compliance review. | `tests/test_invariants.py` is the automated review surface. The annual regulatory threshold audit (latest: 2026-05-22) is the manual review surface. Quarterly technical-compliance-review elements (audit-log integrity check on 100 random events; SIEM ingestion completeness for the 21 `KNOWN_EVENT_TYPES`; SCA scan execution; alert-rule false-positive review) consolidated at `compliance/runbooks/quarterly_self_assessment.md` §3.3 / §3.4 / §3.7. | Implemented (basic) |

---

## A.15 Supplier relationships (closes audit gap)

Added 2026-05-23 (twenty-second follow-up). The 2013 A.15 family
consolidates into the 2022 A.5.19-A.5.22 cluster (see §2.3 cross-walk
below). The platform-side anchor for both revisions is the unified
supplier-relationships framework at
`compliance/frameworks/supplier_relationships.md` (v1.0, 2026-05-23).

### A.15.1 Information security in supplier relationships

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.15.1.1 | Information security policy for supplier relationships. | `compliance/frameworks/supplier_relationships.md` (v1.0, 2026-05-23) — the platform's authored unified supplier-relationships framework. Seven sections: purpose & scope (honest-opening platform-role-is-documentation-plus-cross-reference; operator IT team is the contract-holder for most categories); 15-category supplier inventory master table (Section 2 — cloud sub-services / secrets managers / PAM tools / SCA / monitoring / cloud storage / pen-test / drone hardware / camera + thermal sensor / photogrammetry / Python deps / OS / insurance / audit firms / web browser); three newly-documented categories (drone hardware + SDK; camera + thermal sensor hardware; photogrammetry / processing software — Section 3 sub-sections); supplier lifecycle (Section 4 — 7-step onboarding / quarterly + annual + vendor-breach review / 6-step decommissioning); supplier register format (Section 5); customer-facing sub-processor list derivation (Section 6); honest scope statement (Section 7). Companion artefacts: `compliance/audit/supplier_register.md` (NEW — active supplier register); `compliance/agreements/sub_processor_list_template.md` (NEW — per-tenant fill-in). | Implemented (basic) |
| A.15.1.2 | Addressing security within supplier agreements. | Same anchor — `compliance/frameworks/supplier_relationships.md` §4.1 onboarding criterion 3 (universal criteria for High-risk suppliers — SOC 2 Type II OR ISO 27001 within 12 months; data residency confirmation; sub-processor disclosure; contract terms incl. DPA / BAA / insurance / breach notification per strictest state-law clock per `compliance/jurisdictions/us_state_breach_notification_matrix.md`). Cross-references DPA template §6 (sub-processors) + §10 (cloud sub-services) + §11 (DLP egress). | Implemented (basic) |
| A.15.1.3 | ICT supply chain. | Same anchor — `compliance/frameworks/supplier_relationships.md` Section 2 master table covers the full ICT supply chain (Categories 1-15); Section 3 newly-documented drone hardware (Category 8 — NDAA Section 1709 sensitivity flagged for DJI / Autel) + photogrammetry software (Category 10 — OFAC-screening sensitivity flagged for Agisoft, Russian-incorporated). Cross-references `compliance/frameworks/vulnerability_management.md` §2 (SCA tools — Category 4) for ICT-supply-chain CVE governance; `compliance/runbooks/threat_intelligence_consumption.md` §4 (vendor security bulletins — Section 4.2 vendor-breach-monitoring step). | Implemented (basic) |

### A.15.2 Supplier service delivery management

| Control | Objective (paraphrased) | Mapping | Status |
|---|---|---|---|
| A.15.2.1 | Monitoring and review of supplier services. | `compliance/frameworks/supplier_relationships.md` §4.2 (ongoing review): quarterly per-category review with category leads (Categories 1/2/3/5/6 → operator IT lead; Category 4 → reviewer agent + operator; Categories 7/14 → platform owner; Categories 8/9/10 → operator); annual attestation refresh with 60-day expiry flag; vendor-breach monitoring via the threat-intel runbook §4 escalation matrix routing to IR runbook §C.6 / §E.5. Supplier register (`compliance/audit/supplier_register.md`) is the system of record for review dates. | Implemented (basic) |
| A.15.2.2 | Managing changes to supplier services. | `compliance/frameworks/supplier_relationships.md` §4.1 onboarding + §4.3 decommissioning together govern supplier-service changes. For Category 1 cloud sub-services: per `compliance/frameworks/cloud_service_governance.md` §4.1 / §4.2 (per-tenant opt-in + disablement) — `cloud_service.enabled` / `cloud_service.disabled` audit events bound the window. For other categories: the supplier register row update + the existing `dependency.cve_found` / `external_review.finding_remediated` / `change.merged` audit events cover the lifecycle (per supplier-relationships §7.3 — no new audit-log event types). Sub-processor change notification ≥30 days per onboarding criterion 3. | Implemented (basic) |

---

## Cross-references (Section 1)

- `compliance/audit_log_retention.md` — original home of the A.5 / A.8
  / A.12 / A.16 partial mapping; that file's "Customer security
  questionnaire / framework alignment" table still stands and is
  reproduced above for completeness.
- `compliance/agreements/data_processing_addendum_template.md` — the
  contractual anchor for A.13.2 and A.18.1.
- `compliance/frameworks/soc2_type_ii_scope.md` — sister scoping
  document for SOC 2 Type II.
- `compliance/questionnaires/caiq_v4_response_template.md` and
  `compliance/questionnaires/sig_lite_response_template.md` —
  consumer-side questionnaire response templates that reference the
  control rows above.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — the
  audit that explicitly called out the four families closed here.

---

# Section 2: ISO/IEC 27001:2022 cross-walk

Added 2026-05-22. This section is the **primary go-forward mapping
target** for the platform. Section 1 (the 2013 mapping) is retained
because some tenants still reference the 2013 Annex A numbering in
their MSAs; new tenant questionnaires should be answered against
Section 2.

## 2.1 Restructure summary

ISO/IEC 27001:2022 restructured Annex A from the 2013 revision's
**14 control families (A.5-A.18, 114 controls)** into **4 themes with
93 controls**:

- **A.5 Organizational controls** (37 controls)
- **A.6 People controls** (8 controls)
- **A.7 Physical controls** (14 controls)
- **A.8 Technological controls** (34 controls)

The standard's official 2013→2022 correspondence is published in
**ISO/IEC 27002:2022 Annex B** (the implementation-guidance companion
standard). This cross-walk uses Annex B as the source of truth for the
mapping of every control already in Section 1, and provides the
platform's own verdict for the **11 new** controls that have no 2013
predecessor.

Many 2013 controls have been **merged** in 2022 (e.g. the four-row
A.9.4 access-control family collapses into a smaller number of 2022
controls); a handful have been **split** (one 2013 control corresponds
to two 2022 controls); some are **renumbered without semantic change**.
None of the controls in Section 1 are **dropped** in 2022 — the 2013
intent survives in every case, just under a new number and theme.

The platform's primary mapping target going forward is the 2022
revision. The 2013 mapping in Section 1 is preserved only because some
tenants still reference the older revision in their MSAs; once those
MSAs cycle through their next renewal the Section 1 content can be
retired.

## 2.2 Theme-level summary

| Theme | Code | # controls (2022) | Platform mapping density | One-sentence description |
|---|---|---|---|---|
| Organizational | A.5 | 37 | **Counts withdrawn 2026-10-16 pending re-count** — after the SaaS re-map A.5.7, A.5.15, A.5.17, A.5.19, A.5.21, A.5.23, A.5.30 and A.5.34 are Partial. May 2026 figures were: Implemented: 22 / Partial: 0 / Operator-dependent: 6 / Gap: 0 (of 28 mapped — A.5.37 Documented operating procedures added by the 2026-05-23 twenty-seventh follow-up transitioning from `Operator-dependent` (implicit) → Implemented (basic) via the new runbook index at `compliance/runbooks/README.md`; A.5.2 Information security roles and responsibilities + A.5.4 Management responsibilities added by the 2026-05-23 twenty-fifth follow-up transitioning from Partial → Implemented (basic) via the new unified RACI matrix at `compliance/frameworks/raci_matrix.md`; A.5.34 Privacy and protection of PII added by the 2026-05-23 twenty-third follow-up via `compliance/frameworks/privacy_pii_protection.md`; supplier-relationships A.5.19/A.5.20/A.5.21/A.5.22 added by the 2026-05-23 twenty-second follow-up; access-rights / authentication-info / privileged-access / supplier-relationships transitions documented across §2.4) | Policies, roles, agreements, cloud-service governance, threat intel, supplier relationships, access control, authentication information, independent review, privacy and protection of PII, management responsibilities + information security roles and responsibilities, documented operating procedures. |
| People | A.6 | 8 | Implemented: 1 / Partial: 0 / Operator-dependent: 0 / Gap: 0 (of 1 mapped — A.6.6 closed 2026-05-23 twenty-fourth follow-up via the new mutual NDA template at `compliance/agreements/non_disclosure_agreement_template.md`; the A.6 People theme joins A.5 Organizational + A.8 Technological at the **zero-Partial-zero-Gap** milestone within the cross-walk-mapped subset) | HR-lifecycle, training, NDA, remote-work — almost entirely operator-IT-team scope; the platform has no employee directory. A.6.6 (Confidentiality / NDA) is the **only mapped A.6 control** and is now platform-coded via the NDA template. |
| Physical | A.7 | 14 | Operator-dependent / Provider-dependent: 1 (of 1 mapped) | Premises, equipment, monitoring — production runs in Render's and AWS's data centres (no provider attestation on file); the operator's laptop, drones and SD cards remain operator-IT-team scope. (Corrected 2026-10-16.) |
| Technological | A.8 | 34 | **Counts withdrawn 2026-10-16 pending re-count** — after the SaaS re-map A.8.2, A.8.8, A.8.10, A.8.20–A.8.22 and A.8.32 are Partial. May 2026 figures were: Implemented: 17 / Partial: 0 / Operator-dependent: 5 / Gap: 0 / N/A: 2 (of 24 mapped) | Logging, access enforcement, change control, secure coding, monitoring, DLP, masking, configuration management, information deletion, privileged access rights, vulnerability management, change management — the platform's centre-of-mass theme. With A.8.16 Monitoring activities closed to Implemented (basic) by the 2026-05-23 twenty-first follow-up via the new `compliance/frameworks/monitoring_activities.md` framework, **the A.8 Technological theme has ZERO Gap AND ZERO Partial controls** — every mapped control is now Implemented (17), legitimately Operator-dependent (5), or N/A (2). This is the **first ISO/IEC 27001:2022 theme** to reach this milestone on the platform. |

Counts are over the controls **referenced in this cross-walk** (i.e.
the controls referenced in Section 1 plus the 11 new 2022 controls).
They are not a coverage claim against the full 93-control Annex A.

## 2.3 2013 → 2022 control-number cross-walk

This table maps every control referenced in Section 1 to its 2022
equivalent per ISO/IEC 27002:2022 Annex B. Mappings are paraphrased
from the standard's published correspondence; the standard text itself
is paywalled and is not quoted here.

### A.5 Information security policies (2013) → A.5 Organizational controls (2022)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.5.1.1 | Policies for information security | A.5.1 | Merged with A.5.1.2 into a single 2022 control (policy set + its review). |
| A.5.1.2 | Review of the policies for information security | A.5.1 | Merged into A.5.1 (review cadence is part of the same control in 2022). |

### A.8 Asset management (2013) → A.5 Organizational + A.7 Physical (2022)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.8.1.1 | Inventory of assets | A.5.9 | Renumbered into the 2022 Organizational theme. |
| A.8.2.1 | Classification of information | A.5.12 | Renumbered; objective unchanged. |
| A.8.2.2 | Labelling of information | A.5.13 | Renumbered; objective unchanged. |
| A.8.2.3 | Handling of assets | A.5.10 | Renumbered as "Acceptable use of information and other associated assets"; broader scope in 2022 (covers acceptable use, not only handling). |

### A.9 Access control (2013) → A.5 Organizational + A.8 Technological (2022) (substantial merge)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.9.1.1 | Access-control policy | A.5.15 | Renumbered to a single Access-control control in 2022 Organizational theme. |
| A.9.1.2 | Access to networks and network services | A.5.15 | Annex B of ISO/IEC 27002:2022 merges it into A.5.15 Access control; the network-service content is also evidenced under A.8.20 / A.8.21 (corrected 2026-10-16 — previously listed as A.8.20 + A.8.21). |
| A.9.2.1 | User registration / de-registration | A.5.16 | Renumbered as Identity management; 2022 wording broader (covers full identity lifecycle). |
| A.9.2.2 | User access provisioning | A.5.18 | Renumbered as Access rights. |
| A.9.2.3 | Management of privileged access rights | A.8.2 | Renumbered as Privileged access rights, moved to Technological theme. |
| A.9.2.4 | Management of secret authentication information | A.5.17 | Renumbered as Authentication information. |
| A.9.2.5 | Review of user access rights | A.5.18 | Merged into A.5.18 Access rights (review is part of the lifecycle). |
| A.9.2.6 | Removal or adjustment of access rights | A.5.18 | Merged into A.5.18 Access rights (removal/adjustment is part of the lifecycle). |
| A.9.3.1 | Use of secret authentication information | A.5.17 | Merged into A.5.17 Authentication information. |
| A.9.4.1 | Information access restriction | A.8.3 | Renumbered as Information access restriction, Technological theme. |
| A.9.4.2 | Secure log-on procedures | A.8.5 | Renumbered as Secure authentication. |
| A.9.4.3 | Password management system | A.5.17 | Merged into A.5.17 Authentication information. |
| A.9.4.4 | Use of privileged utility programs | A.8.18 | Renumbered as Use of privileged utility programs. |
| A.9.4.5 | Access control to program source code | A.8.4 | Renumbered as Access to source code. |

### A.12 Operations security (2013) → A.8 Technological (2022) (mostly renumbered)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.12.1.2 | Change management | A.8.32 | Renumbered as Change management, Technological theme. |
| A.12.4.1 | Event logging | A.8.15 | Renumbered as Logging. |
| A.12.4.2 | Protection of log information | A.8.15 | Merged into A.8.15 Logging (protection of log data is part of the same 2022 control). |
| A.12.4.3 | Administrator and operator logs | A.8.15 | Merged into A.8.15 Logging. |
| A.12.6.1 | Management of technical vulnerabilities | A.8.8 | Renumbered as Management of technical vulnerabilities. |

### A.13 Communications security (2013) → A.5 Organizational + A.8 Technological (2022)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.13.1.1 | Network controls | A.8.20 | Renumbered as Networks security. |
| A.13.1.2 | Security of network services | A.8.21 | Renumbered as Security of network services. |
| A.13.1.3 | Segregation in networks | A.8.22 | Renumbered as Segregation of networks. |
| A.13.2.1 | Information transfer policies and procedures | A.5.14 | Renumbered as Information transfer, Organizational theme. |
| A.13.2.2 | Agreements on information transfer | A.5.14 | Merged into A.5.14 Information transfer. |
| A.13.2.3 | Electronic messaging | A.5.14 | Merged into A.5.14 Information transfer. |
| A.13.2.4 | Confidentiality / non-disclosure agreements | A.6.6 | Renumbered as Confidentiality or non-disclosure agreements, People theme. |

### A.14 System acquisition, development and maintenance (2013) → A.5 + A.8 (2022) (mostly renumbered with merges)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.14.1.1 | Information security requirements analysis and specification | A.5.8 | Renumbered as Information security in project management. |
| A.14.1.2 | Securing application services on public networks | A.8.26 | Renumbered as Application security requirements. |
| A.14.1.3 | Protecting application services transactions | A.8.26 | Merged into A.8.26. |
| A.14.2.1 | Secure development policy | A.8.25 | Renumbered as Secure development lifecycle. |
| A.14.2.2 | System change control procedures | A.8.32 | Merged with A.12.1.2 into A.8.32 Change management. |
| A.14.2.3 | Technical review of applications after operating-platform changes | A.8.32 | Merged into A.8.32 Change management. |
| A.14.2.4 | Restrictions on changes to software packages | A.8.32 | Merged into A.8.32 Change management. |
| A.14.2.5 | Secure system engineering principles | A.8.27 | Renumbered as Secure system architecture and engineering principles. |
| A.14.2.6 | Secure development environment | A.8.31 | Renumbered as Separation of development, test and production environments. |
| A.14.2.7 | Outsourced development | A.8.30 | Renumbered as Outsourced development. |
| A.14.2.8 | System security testing | A.8.29 | Renumbered as Security testing in development and acceptance. |
| A.14.2.9 | System acceptance testing | A.8.29 | Merged into A.8.29. |
| A.14.3.1 | Protection of test data | A.8.33 | Renumbered as Test information. |

### A.16 Information security incident management (2013) → A.5 Organizational (2022)

The 2013 A.16 family is **fully consolidated** into the 2022
A.5.24-A.5.28 incident-management family. The 2022 family is **broader**
in stated scope (it explicitly adds incident planning, response, and
learning as distinct sub-controls rather than as sub-elements of a
single control as in 2013).

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.16.1.1 | Incident management responsibilities and procedures | A.5.24 | Renumbered as Information security incident management planning and preparation. The platform's `compliance/runbooks/incident_response.md` (authored 2026-05-22) anchors this control. |
| A.16.1.4 | Assessment of and decision on information security events | A.5.25 | Renumbered as Assessment and decision on information security events. |
| A.16.1.7 | Collection of evidence | A.5.28 | Renumbered as Collection of evidence. |

### A.15 Supplier relationships (2013) → A.5 Organizational (2022) (cluster consolidation)

The 2013 A.15 family **fully consolidates** into the 2022
A.5.19-A.5.22 supplier-relationships cluster. The 2022 cluster
preserves the 2013 intent but reorganises the controls so that
A.5.19 covers the policy / framework, A.5.20 covers the agreement-
specific provisions, A.5.21 covers the ICT supply chain
specifically, and A.5.22 covers ongoing monitoring and change
management.

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.15.1.1 | Information security policy for supplier relationships | A.5.19 | Renumbered as Information security in supplier relationships. |
| A.15.1.2 | Addressing security within supplier agreements | A.5.20 | Renumbered as Addressing information security within supplier agreements. |
| A.15.1.3 | ICT supply chain | A.5.21 | Renumbered as Managing information security in the ICT supply chain. |
| A.15.2.1 | Monitoring and review of supplier services | A.5.22 | Merged with A.15.2.2 into A.5.22 Monitoring, review and change management of supplier services. |
| A.15.2.2 | Managing changes to supplier services | A.5.22 | Merged into A.5.22 (change management is part of the same 2022 control). |

### A.18 Compliance (2013) → A.5 Organizational (2022)

| 2013 control | 2013 name (paraphrased) | 2022 equivalent | Notes |
|---|---|---|---|
| A.18.1.1 | Identification of applicable legislation and contractual requirements | A.5.31 | Renumbered as Legal, statutory, regulatory and contractual requirements. |
| A.18.1.2 | Intellectual property rights | A.5.32 | Renumbered as Intellectual property rights. |
| A.18.1.3 | Protection of records | A.5.33 | Renumbered as Protection of records. |
| A.18.1.4 | Privacy and protection of personally identifiable information | A.5.34 | Renumbered as Privacy and protection of PII. |
| A.18.1.5 | Regulation of cryptographic controls | A.5.31 | Merged into A.5.31 (cryptography regulation is treated as a sub-element of the legal-requirements control in 2022). |
| A.18.2.1 | Independent review of information security | A.5.35 | Renumbered as Independent review of information security. |
| A.18.2.2 | Compliance with security policies and standards | A.5.36 | Renumbered as Compliance with policies, rules and standards. |
| A.18.2.3 | Technical compliance review | A.5.36 | Merged into A.5.36. |

## 2.4 Platform mapping for the 11 new 2022 controls

These controls have **no 2013 predecessor**. Each entry below states the
platform's mapping verdict, the specific anchor (file path / convention
/ agent), and — where the verdict is "Gap" — a one-line "what's needed"
to close the gap.

### A.5.15 Access control — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** The policy this control cites
> (`access_control_policy.md` v1.0, 2026-05-22) describes a single-laptop
> tool with "no MFA, no SSO, no session management". Since 2026-06-26 the
> platform authenticates customers, staff and pilots through **Clerk**
> (hosted sign-in, RS256 JWT verified on every API call), with a 4-role
> model (`admin` / `analyst` / `viewer` / `field_tech`) plus a platform-staff
> flag, admin-only invitation (no self-provisioning), soft deactivation
> with a last-admin guard, and sub-organisation visibility scoping — see
> the corrected A.9.1–A.9.4 rows in Section 1 for file references. Measured
> 2026-10-19: the production Clerk application holds exactly one user (the
> owner) and **no MFA strategy is enabled**; session policy remains unrecorded; there is no
> Postgres row-level security; infrastructure privileged access has no
> holder list. **The policy document must be re-issued (v1.1) against the
> SaaS before this control can return to Implemented.** The text below is
> preserved as the May 2026 record.


Note: A.5.15 has a 2013 predecessor (A.9.1.1) and would normally be
covered by the 2013→2022 cross-walk in §2.3 alone. It is broken out
here because the 2022 restructure consolidated the entire A.9 family
(15 controls in 2013) into a much smaller cluster (primarily A.5.15
+ A.5.16 + A.5.17 + A.5.18 + A.8.2 + A.8.3 + A.8.5) and the platform-
side anchor for all of them is now the single authored access-control
policy document.

- **Control objective (paraphrased)**: Rules for physical and logical
  access to information and other associated assets are established
  and implemented based on business and information-security
  requirements.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-22 (was **Partial** in the pre-2026-05-22 cross-walk).
- **Specific anchor**: `compliance/frameworks/access_control_policy.md`
  (v1.0, 2026-05-22) — the platform's authored access-control policy.
  Seven sections: Section 1 (purpose / scope — in-scope = platform
  software + data artifacts + cfg-flag-gated cloud sub-services;
  out-of-scope = operator's underlying Windows OS, customer downstream
  systems, operator's chosen cloud-backup destination, operator's
  email / SFTP / customer-portal transport); Section 2 (6-role
  taxonomy: Operator / Reviewer / Operator IT lead / Sales engineering
  / Tenant / Vendor sub-processor — each with scope, identity source,
  provisioned-by, reviewed cadence, revoked-by columns); Section 3
  (identity sources — Windows account primary, operator IdP optional,
  vendor API keys for cfg-flag-gated sub-services, per-tenant DPA
  contract-level; honest scope statement that the platform has no MFA,
  no SSO, no session management); Section 4 (authorisation model —
  tenant isolation as the primary control with 24 pytest cases,
  filesystem ACLs, NERC CIP classification gate, publishability gate,
  masking policy gate, review-state gate); Section 5 (provisioning
  per role, quarterly access review with Windows account audit + git
  access audit + vendor sub-service opt-in audit + audit-log review
  for `review.state_changed` + `cloud_service.enabled/disabled`,
  revocation paths); Section 6 (separation of duties — operator vs
  reviewer, operator vs IT lead, operator vs sales engineering —
  honestly documented as procedural-only, not technologically
  enforced); Section 7 (honest scope statement + document control).
- **Companion 2022 controls covered by the same anchor** (closure
  transitions per §2.3 cross-walk):
  - **A.5.16 Identity management** (Partial → Implemented basic):
    same anchor §5.1 (provisioning) + §3 (identity sources).
  - **A.5.17 Authentication information** (Operator-dependent →
    Partial → **Implemented (basic)** as of the 2026-05-22
    sixteenth follow-up): same anchor §3.3 (vendor API-key identity
    material) + §3.6 (secrets-manager-of-record list — Windows
    DPAPI / Azure Key Vault / AWS Secrets Manager / HashiCorp
    Vault / 1Password Business / Bitwarden Business with verified
    attestations; operator workflow; honest-scope statement that
    the platform-side SDK consumption is a TODO build item).
    Operator's Windows credentials remain out of scope (covered
    by §3.1 Windows authentication inheritance) — the "basic"
    verdict refers to the platform-side authentication-information
    storage, not the operator's Windows password authority. See
    also §2.4 dedicated A.5.17 row below.
  - **A.5.18 Access rights** (Operator-dependent → Implemented
    basic): same anchor §5 (full provisioning / quarterly review /
    revocation lifecycle across the 6 roles).
  - **A.8.2 Privileged access rights** (Operator-dependent →
    Partial → **Implemented (basic)** as of the 2026-05-23
    seventeenth follow-up): same anchor §2 (Operator IT lead
    role) + §6.2 (Operator vs IT lead separation) + §6.5
    (Privileged access rights — PAM brokering: privileged
    operations inventory + JIT access pattern + break-glass
    procedure + acceptable PAM tooling list + honest-scope
    statement). See also §2.4 dedicated A.8.2 row below.
    Honest-scope statement preserves the no-platform-internal-PAM
    posture; "basic" verdict reflects the platform's commitment
    to consume PAM-broker audit-event references where possible,
    NOT to operate its own PAM broker.
  - **A.8.3 Information access restriction** (Implemented — no
    change): same anchor §4.1 (tenant isolation — primary platform
    control) + §4.3 (NERC CIP gate) + §4.4 (publishability) + §4.5
    (masking) + §4.6 (review state). The platform's primary
    access-restriction surface remains the data-layer + content-
    classification enforcement.
  - **A.8.5 Secure authentication** (Operator-dependent — no
    change): the platform itself has no authentication; Section 3.5
    honest-scope statement makes this explicit. Operator's Windows
    account authentication IS the platform's authentication
    boundary.
- **Honest scope — "basic" definition**: **basic** = documented
  policy + roles + identity sources + authorisation gates + review
  procedure + audit-log integration. **Advanced** = technological
  role separation (operator account vs reviewer account vs IT-lead
  account on the same laptop), MFA enforcement at the platform
  level, an internal IAM for sales engineering, PAM brokering for
  IT-lead actions, tenant-side platform identity. **None of the
  advanced controls is in scope** for the platform as mapped in May 2026 (superseded — see the correction at the head of this block)
  posture today, and none is on the platform's roadmap. Tenants
  requesting "advanced"-level access control are pointed to the
  policy's Section 7 (honest scope statement) and asked to escalate
  to per-tenant counsel.
- **Tenant isolation IS a real access control** — locked at the
  dataclass `__post_init__` layer for every detection record across
  the four domains (`ml/inference/oil_gas/methane/record.py`,
  `ml/inference/substation/record.py`,
  `ml/inference/agriculture/record.py`,
  `ml/inference/solar/thermal/record.py`); enforced by 24
  parametrised rejection cases in `tests/test_invariants.py`; the
  audit log at `<site_dir>/analysis/audit_log.jsonl` is itself
  tenant-scoped. This is the platform's strongest access-control
  surface and the policy's §4.1 names it explicitly as the
  platform's primary control.
- **Cross-references to existing controls**:
  - `compliance/runbooks/incident_response.md` §C.6 (credential
    compromise) — incident-triggered revocation; IR runbook carries
    a one-line back-reference at the top of §C.6.
  - `compliance/frameworks/cloud_service_governance.md` §4.1 / §4.2
    — vendor sub-processor provisioning + disablement (Section 2
    vendor row + Section 5.3 item 4 of the policy).
  - `compliance/runbooks/business_continuity_plan.md` §3 — laptop-
    loss procedure (Section 6.2 of the policy cross-references for
    IT-lead privileged operations).
  - `compliance/agreements/data_processing_addendum_template.md`
    §6.1 / §9 / §10 — per-tenant authorisation flow (Section 3.4 of
    the policy cross-references).
- **No new code, no new audit events, no new vendor verification**:
  this control closure is documentation-only. The policy references
  existing audit-log event types (`review.state_changed`,
  `cloud_service.enabled` / `cloud_service.disabled`); does not
  register any new `KNOWN_EVENT_TYPES`; does not require any code
  change; does not introduce any new vendor-attestation verification
  beyond what the cloud-service-governance work (twelfth follow-up)
  already locked in.
- **Gap status change**: was **Partial** in the pre-2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  fourteenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.17 Authentication information — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** Customer authentication information is Clerk-managed and its policy values are not recorded (A.9.3.1); platform secrets have one rotation procedure (Postgres) and the edge-ingest secret is stored in plaintext on the operator machine (A.9.2.4). The May text below describes the laptop-era secrets-manager list.

Note: A.5.17 has three 2013 predecessors (A.9.2.4 "Management of
secret authentication information"; A.9.3.1 "Use of secret
authentication information"; A.9.4.3 "Password management system")
that all merge into the single 2022 A.5.17. It is broken out here
because the 2026-05-22 sixteenth follow-up extended the access-
control policy with a documented secrets-manager-of-record list
that closes A.5.17 from **Partial** to **Implemented (basic)** —
the same closure trail applies to all three 2013 predecessors.

- **Control objective (paraphrased)**: Allocation and management of
  authentication information are controlled by a management process,
  including advising personnel on appropriate handling of
  authentication information.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-22 (was **Partial** in the post-fourteenth-follow-up
  cross-walk; was **Operator-dependent** in the pre-2026-05-22
  cross-walk).
- **Specific anchor**: `compliance/frameworks/access_control_policy.md`
  (v1.1, 2026-05-22) §3.6 ("Authentication-information storage —
  secrets-manager-of-record"). Six rows in the §3.6.1
  secrets-manager-of-record table — Windows DPAPI / Azure Key
  Vault / AWS Secrets Manager / HashiCorp Vault / 1Password
  Business / Bitwarden Business — each with vendor + best-fit +
  authentication-into + rotation-cadence + audit-log + compliance-
  attestations (verified 2026-05-22). §3.6.2 operator workflow
  (selection → per-tenant scoping → what is stored → platform-side
  consumption [TODO build item] → audit logging). §3.6.3
  honest-scope statement (the platform code reading from the
  secrets manager at runtime is a TODO build item; today no
  production-secret consumption path exists; "basic" = list +
  workflow + honest scope; "advanced" = platform-internal SDK
  adapter modules + documented unit-tested code path).
- **Companion 2013 controls covered by the same anchor** (closure
  transition):
  - **A.9.2.4 (2013) Management of secret authentication
    information** (Partial → **Implemented (basic)**): same
    anchor. Section 1 row in §A.9.2 carries the same verdict
    transition; the policy §3.3 (identity material) + §3.6
    (storage) together close the control.
  - **A.9.3.1 (2013) Use of secret authentication information**:
    same anchor §3.6.2 operator workflow.
  - **A.9.4.3 (2013) Password management system**: same anchor;
    operator's Windows account / IdP remains the password authority
    for operator-side credentials (Operator-dependent on the
    Windows / IdP layer), but platform-side authentication
    material storage is closed via §3.6.
- **Honest scope — "basic" definition**: **basic** = documented
  secrets-manager-of-record list + operator workflow +
  cross-references + honest-scope statement that the platform code
  reading from the secrets manager at runtime is a TODO build
  item. **Advanced** = platform-internal secrets-manager SDK
  adapter modules (`tnv/secrets/dpapi.py`,
  `tnv/secrets/azure_key_vault.py`,
  `tnv/secrets/aws_secrets_manager.py`,
  `tnv/secrets/hashicorp_vault.py`,
  `tnv/secrets/onepassword.py`,
  `tnv/secrets/bitwarden.py`) plus a documented unit-tested code
  path consuming each. None of the advanced controls is in scope
  for the 2026-05-22 closure; the platform's commitment is
  documentation-grade today, with the SDK adapter code as the
  next-cycle work item.
- **Six secrets-manager-of-record verdict (verification trail)**:
  - **Windows DPAPI**: Microsoft built-in; inherits Windows OS
    attestations (Windows cryptographic stack is FIPS 140-validated;
    no DPAPI-specific SOC 2 / ISO 27001 — the OS-level attestation
    is the anchor).
  - **Azure Key Vault**: SOC 1 + SOC 2 Type 2 + SOC 3 + ISO 27001
    + ISO 27017 + ISO 27018 + FedRAMP High + HIPAA + HITRUST
    (publicly confirmable via `https://learn.microsoft.com/en-us/azure/compliance/`).
  - **AWS Secrets Manager**: SOC 1 + SOC 2 + SOC 3 + ISO 27001 +
    ISO 27017 + ISO 27018 + FedRAMP Moderate (Commercial) +
    FedRAMP High (GovCloud) + HIPAA + PCI DSS (reports via AWS
    Artifact under NDA).
  - **HashiCorp Vault**: SOC 2 Type 2 + ISO 27001:2022 + ISO 27017
    + ISO 27018; Vault Enterprise has FIPS 140-2 evaluation (full
    reports under NDA via `customertrust@hashicorp.com`).
  - **1Password Business**: SOC 2 Type 2 (since 2018) + ISO
    27001:2022 + ISO 27017 + ISO 27018 + ISO 27701 + HIPAA + GDPR
    + DORA (Trust Center: `https://trust.1password.io/`).
  - **Bitwarden Business**: SOC 2 Type 2 + SOC 3 + ISO 27001:2022
    (achieved 2025-03) + GDPR + CCPA + HIPAA (reports under NDA;
    compliance page: `https://bitwarden.com/compliance/`).
- **Cross-references to existing controls**:
  - `compliance/runbooks/incident_response.md` §C.6 (credential
    compromise) — the IR procedure invoked when a secret stored
    in the chosen secrets manager is compromised; cross-references
    this section.
  - `compliance/frameworks/cloud_service_governance.md` §2 — the
    vendor sub-service inventory (W&B + Databricks Managed
    MLflow) whose API keys are stored per access-control policy
    §3.6; §5 — vendor-risk assessment criteria a proposed
    alternative secrets manager must pass.
  - `compliance/questionnaires/caiq_v4_response_template.md`
    IAM-12 / IAM-13 (key management) — pre-baked answers anchor
    to access-control policy §3.6.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section I (Identity & Access Management) — I.1.6 (secrets
    management) pre-baked answer anchors to access-control policy
    §3.6.
- **No new code, no new audit events**: this control closure is
  documentation-only. The policy §3.6.2 documents that secrets
  access is NOT emitted as a platform-side audit event (the
  secrets-manager-side audit logs are the system of record); does
  not register any new `KNOWN_EVENT_TYPES`; does not require any
  code change.
- **Honest scope — what is NOT closed**: the platform code reading
  from the secrets manager at runtime is a TODO build item (no
  production-secret consumption path exists today; cfg flags
  `use_wandb` / `use_mlflow` / `wandb_project` / `mlflow_uri` are
  off by default; salts default to documentation strings in test
  scenarios). The list of acceptable secrets managers IS the
  operator-facing policy decision; the implementation is the
  next-cycle work item. A tenant auditor asking "show me the
  code path that reads from {AWS Secrets Manager | Azure Key
  Vault | ...}" gets an honest answer: "the platform does not
  yet have an SDK adapter — the policy documents the operator's
  choice; the platform's commitment is to consume from one of
  the listed secrets managers via SDK, never to write secrets
  to its own scope."
- **Gap status change**: was **Partial** in the post-fourteenth-
  follow-up cross-walk (anchored at the time only to §3.3 vendor
  API-key storage); closed to **Implemented (basic)** by the
  2026-05-22 sixteenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.8.2 Privileged access rights — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** Infrastructure privileged access (Render dashboard and its hand-entered secrets, AWS keys, GitHub admin, the production database password) has no recorded holder list, no brokering and no review — see A.9.2.3. The May text below describes PAM for a laptop.

Note: A.8.2 has a 2013 predecessor (A.9.2.3 "Management of
privileged access rights") and would normally be covered by the
2013→2022 cross-walk in §2.3 alone. It is broken out here because
the 2026-05-23 seventeenth follow-up extended the access-control
policy with a documented PAM-brokering posture (§6.5) that closes
A.8.2 from **Partial** to **Implemented (basic)** — the same
closure trail applies to the 2013 predecessor A.9.2.3.

- **Control objective (paraphrased)**: Allocate, document, and
  manage privileged access rights such that they are restricted
  and controlled.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the post-fourteenth-follow-up
  cross-walk; was **Operator-dependent** in the pre-2026-05-22
  cross-walk).
- **Specific anchor**:
  `compliance/frameworks/access_control_policy.md` (v1.2,
  2026-05-23) §6.5 ("Privileged access rights — PAM brokering").
  Five sub-sections: §6.5.1 eight-row privileged-operations
  inventory (laptop administration / secrets-manager
  configuration / cloud sub-service opt-in or disable /
  destruction-certificate execution / audit-log archival /
  vendor sub-service credential rotation / pen-test or
  code-review engagement contract signing / backup or restore
  from BCP procedures — each with privileged-because reason +
  performed-by role + audit anchor); §6.5.2 seven-step JIT
  access pattern (default-off → request → second-person approval
  → time-boxed activation typically ≤4 hours never >24 hours →
  operation performed → auto-revocation → audit-trail evidence);
  §6.5.3 five-step break-glass procedure for P1 incidents /
  regulator-deadline emergencies / IR §C.6 credential-compromise
  containment (self-elevation → ≤2-hour mandatory disclosure to
  platform owner + second person → mandatory postmortem within
  5 business days → audit-trail evidence with PAM session ID
  linkage); §6.5.4 seven-row acceptable PAM tooling list
  (CyberArk PAM / BeyondTrust Privileged Remote Access /
  Microsoft Entra PIM / HashiCorp Boundary / Teleport / AWS IAM
  Identity Center + Session Manager / Azure AD PIM as
  legacy-naming alias) with verified compliance attestations as
  of 2026-05-23; §6.5.5 honest-scope statement (the platform has
  NO platform-internal PAM broker; operator IT team owns the PAM
  choice + JIT workflow + break-glass procedure).
- **Companion 2013 control covered by the same anchor** (closure
  transition):
  - **A.9.2.3 (2013) Management of privileged access rights**
    (Partial → **Implemented (basic)**): same anchor. Section 1
    row in §A.9.2 carries the same verdict transition; the
    policy §2 (Operator IT lead role) + §6.2 (separation) +
    §6.5 (PAM brokering posture) together close the control.
- **Honest scope — "basic" definition**: **basic** = JIT pattern
  documented + break-glass procedure documented + acceptable
  PAM-tool list + privileged-operations inventory + honest-scope
  statement. **Advanced** = platform-internal PAM-broker
  integration via SDK (e.g., a `tnv/pam/cyberark.py`,
  `tnv/pam/entra_pim.py`, `tnv/pam/boundary.py`,
  `tnv/pam/teleport.py` adapter set that consumes the broker's
  audit-event stream and emits platform-side correlating events
  with the PAM session ID) — TODO; not on the current roadmap.
  None of the advanced controls is in scope for the 2026-05-23
  closure; the platform's commitment is documentation-grade
  today and consume-PAM-broker-audit-event-references at most.
- **Seven acceptable-PAM-tooling verdict (verification trail)**:
  - **CyberArk PAM**: SOC 2 Type 2 (Privilege Cloud + Endpoint
    Privilege Manager); FedRAMP High (Endpoint Privilege Manager
    + Workforce Identity); Common Criteria (Dutch NSCIB +
    American NIAP) for Vault / PSM / PSMP / CPM / PVWA. ISO
    27001 not in vendor's public trust statements — operator
    must obtain on request from `https://www.cyberark.com/trust/compliance/`.
  - **BeyondTrust Privileged Remote Access**: SOC 2 Type 2
    (cloud products portfolio); ISO/IEC 27001 + ISO/IEC 27701.
    Compliance page: `https://www.beyondtrust.com/trust-center/industry-certifications`.
    Full reports under NDA.
  - **Microsoft Entra PIM**: SOC 1 + SOC 2 Type 2 + SOC 3; ISO
    27001 + ISO 27017 + ISO 27018; FedRAMP High; HIPAA; HITRUST
    (in scope of Microsoft Entra ID's compliance program; reports
    via Service Trust Portal under NDA).
  - **HashiCorp Boundary**: included in scope of HashiCorp's
    ISO/IEC 27001:2022 certificate (`https://www.hashicorp.com/assets/1706552209-iso-27001_2022-compliance-certificate-hashicorp-2024-final.pdf`);
    ISO 27017 + ISO 27018 in scope; SOC 2 Type 2 covers HCP
    managed services. Boundary-specific SOC 2 attestation under
    NDA via `customertrust@hashicorp.com`.
  - **Teleport**: SOC 2 Type 2 (cloud + self-hosted); ISO/IEC
    27001; HIPAA. Trust portal: `https://trust.goteleport.com/`.
    Reports under NDA.
  - **AWS IAM Identity Center + Session Manager**: SOC 1 + SOC 2
    + SOC 3; ISO 27001 + ISO 27017 + ISO 27018; FedRAMP High
    (AWS GovCloud US-East + US-West); HIPAA; PCI DSS (reports
    via AWS Artifact under NDA).
  - **Azure AD PIM**: same as Microsoft Entra PIM (legacy-naming
    alias for the same product; attestations identical).
- **Cross-references to existing controls**:
  - `compliance/runbooks/incident_response.md` §C.6 (credential
    compromise) — privileged-account incidents enter through
    §C.6; the break-glass procedure in §6.5.3 routes
    credential-compromise-triggered self-elevation back into
    the IR runbook; §C.6 cross-references this section.
  - `compliance/runbooks/business_continuity_plan.md` §3
    (laptop-loss contingency) — IT lead operates the §3
    procedure under the JIT / break-glass procedure documented
    in access-control policy §6.5; BCP §3 cross-references this
    section.
  - `compliance/frameworks/cloud_service_governance.md` §4 —
    cloud sub-service opt-in / disable is the third row in the
    §6.5.1 privileged-operations inventory.
  - `compliance/frameworks/independent_security_review_roadmap.md`
    §4 — pen-test / code-review engagement contract signing is
    the seventh row in the §6.5.1 privileged-operations
    inventory.
  - `compliance/questionnaires/caiq_v4_response_template.md`
    IAM-06 (privileged-account separation) — pre-baked answer
    refreshed from Partial to Implemented (basic) anchored to
    access-control policy §6.5.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section I (I.1.5) — pre-baked answer refreshed to
    Implemented (basic) anchored to access-control policy §6.5.
- **No new code, no new audit events**: this control closure is
  documentation-only. The policy §6.5.1 inventory references
  existing audit-log event types (`cloud_service.enabled` /
  `cloud_service.disabled`, `data.destroyed` /
  `data.destruction_certificate_issued`,
  `external_review.finding_remediated`); does not register any
  new `KNOWN_EVENT_TYPES`; does not require any code change.
- **Honest scope — what is NOT closed**: the platform has NO
  standing approval-workflow integration with any PAM broker.
  Steps 2-6 of the JIT pattern (§6.5.2) happen entirely in the
  operator IT team's PAM tooling; step 7 (audit-trail evidence
  cross-referencing) is best-effort — the platform-side audit
  event MAY carry a free-form `details.pam_session_id` value if
  the operator records it, but the platform does not validate
  the session ID against any broker API. A tenant auditor asking
  "show me the code path that consumes the PAM-broker audit
  stream" gets an honest answer: "the platform does not yet
  have an SDK adapter — the policy documents the operator's
  PAM choice; the broker's audit-event stream is the system of
  record; the platform's commitment is best-effort PAM session
  ID cross-referencing in the platform-side audit events that
  correlate to the operator-side privileged operation."
- **Gap status change**: was **Partial** in the post-fourteenth-
  follow-up cross-walk (anchored at the time to policy §2 +
  §6.2); closed to **Implemented (basic)** by the 2026-05-23
  seventeenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.35 Independent review of information security — Implemented (basic)

Note: A.5.35 has a 2013 predecessor (A.18.2.1) and would normally
be covered by the 2013→2022 cross-walk in §2.3 alone. It is broken
out here because the 2026-05-22 fifteenth follow-up authored a
dedicated roadmap document
(`compliance/frameworks/independent_security_review_roadmap.md`)
that closes the control from **Partial** to **Implemented (basic)**
across BOTH the 2013 and 2022 revisions.

- **Control objective (paraphrased)**: Approach to managing
  information security and its implementation (i.e., policies,
  controls, processes, procedures) is reviewed independently at
  planned intervals or when significant changes occur.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-22 (was **Partial** in the pre-2026-05-22 cross-walk).
- **Specific anchor**:
  `compliance/frameworks/independent_security_review_roadmap.md`
  (v1.0, 2026-05-22) — the platform's authored independent-
  security-review roadmap. Seven sections: Section 1 (purpose &
  scope — in-scope = external pen test + third-party code review +
  architecture review + SOC 2 Type II commissioning + ISO 27001
  certification + OT-adjacent pen test; out-of-scope = bug-bounty
  program, red-team exercises, customer-led tenant pen tests,
  vendor sub-processor reviews handled by cloud-service-governance,
  operator's underlying Windows OS pen test); Section 2 (review-
  dimensions inventory — six rows, each with scope, target
  frequency, methodology standard, and HONEST status — 0/6
  completed as of 2026-05-22, 2/6 scoped, 4/6 documented intent
  only); Section 3 (penetration-test scope — most-discussed first
  engagement; sub-sections on network-attack surface, file-attack
  surface, pipeline-side surface, OWASP Top 10 alignment); Section
  4 (vendor-selection criteria — six criteria covering experience,
  lead consultant credential, methodology adherence, insurance,
  findings format, reference customers + explicit "what the
  platform does NOT require"); Section 5 (findings-management
  procedure — vendor delivery, platform-owner triage with P1 / P2
  / P3 routing through IR runbook severity tiers, fix-and-retest
  windows of 30 / 90 days / next release, new audit-log event
  type, vendor retest, redacted report version + quarterly review
  cadence); Section 6 (public artifacts for customer requests +
  redaction matrix + DPA clause cross-reference); Section 7
  (honest scope statement — "documented intent" posture preserved
  until the first external review is conducted; honest about
  cost / timeline — annual TARGET frequency, not CURRENT
  frequency; budget not yet committed).
- **Companion 2013 control covered by the same anchor** (closure
  transition):
  - **A.18.2.1 (2013) Independent review of information security**
    (Partial → Implemented basic): same anchor. The 2013 row in
    §A.18.2 carries the same verdict transition; the roadmap
    document is the single platform-side anchor for both the
    2013 and 2022 revisions.
- **Honest scope — "basic" definition**: **basic** = documented
  roadmap + commitment + findings management procedure + vendor-
  selection criteria + redaction matrix + annual review cadence +
  audit-log integration for the `external_review.finding_remediated`
  event. **Advanced** = at minimum, one completed external pen
  test + clean retest letter on file + redacted executive summary
  in the customer-questionnaire pool; beyond "Advanced" = SOC 2
  Type II + ISO 27001 certificate. **None of the "Advanced"
  artefacts is in scope today** — no external review of any
  dimension has been conducted at the date this row is updated.
  Customers requesting "Advanced"-level external-review
  attestations are pointed to the roadmap's Section 7 honest scope
  statement and asked to either accept the "documented intent"
  posture, underwrite the cost of the first engagement, or
  escalate to per-tenant counsel.
- **One new code change**: `external_review.finding_remediated`
  added to `tnv/audit_log.py::KNOWN_EVENT_TYPES` (17 → 18).
  Severity = `notice`. Details payload carries `finding_id`,
  `cvss_v4_score`, `severity_tier` (P1/P2/P3),
  `remediation_commit_sha`, `retest_letter_reference`,
  `effective_date`. Retention class: life-of-platform per
  regulator-audit-trail floor. The test at
  `tests/test_invariants.py::test_audit_log_known_event_types_documented`
  is updated to expect 18.
- **Cross-references to existing controls**:
  - `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §6
    ("No external penetration test on file") — the gap this
    roadmap closes; the scoping document is also the in-scope
    artefact for the SOC 2 Type II row in the roadmap's Section 2.
  - `compliance/runbooks/incident_response.md` §2 (P1 / P2 / P3
    severity tiers) — the severity-tier routing the findings-
    management procedure cross-references; §D.1 (regulator
    records request) carries a one-line back-reference to the
    roadmap's Section 6.1 redaction matrix for pen-test artifacts
    bundled into regulator response packages.
  - `compliance/frameworks/access_control_policy.md` §5.2
    (quarterly access review cadence) — the cadence the roadmap's
    §5.1 quarterly findings review aligns with.
  - `compliance/runbooks/threat_intelligence_consumption.md` §3.5
    (quarterly review cadence) — same.
  - `compliance/audit_log_retention.md` — extended with a section
    for the new `external_review.finding_remediated` event type.
  - `compliance/agreements/data_processing_addendum_template.md`
    §5 — extended with a per-tenant fill-in block specifying which
    external-review attestations the tenant requires the platform
    to maintain.
  - `compliance/questionnaires/caiq_v4_response_template.md` A&A
    domain — A&A-01 / A&A-02 pre-baked answers reference this
    roadmap.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section K (Application Security) — K.1.2 / K.1.3 pre-baked
    answers reference this roadmap.
- **Honest-scope statement preserved in the roadmap §7.1**: until
  at least one of {completed external pen test with clean retest;
  completed SOC 2 Type II audit; ISO 27001 certificate granted;
  completed third-party code review} is true, the platform's
  external-review status is "documented intent" — NOT a fabricated
  audit history. The "Implemented (basic)" verdict reflects
  exactly the platform's posture: a roadmap + commitment +
  procedure, not an artifact list of past audits.
- **Gap status change**: was **Partial** in the pre-2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  fifteenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.36 Compliance with policies, rules and standards — Implemented (basic)

Note: A.5.36 has TWO 2013 predecessors (A.18.2.2 "Compliance with
security policies and standards" and A.18.2.3 "Technical compliance
review") that both merge into the single 2022 A.5.36. It is broken
out here because the 2026-05-23 twenty-sixth follow-up authored a
dedicated quarterly self-assessment runbook
(`compliance/runbooks/quarterly_self_assessment.md`) that refreshes
A.5.36 from **Implemented** (without "basic" qualifier) to
**Implemented (basic)** — the same refresh applies to both 2013
predecessors.

- **Control objective (paraphrased)**: Compliance with the
  organisation's information security policy, topic-specific
  policies, rules and standards is regularly reviewed.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Implemented** without "basic" qualifier in the
  pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/runbooks/quarterly_self_assessment.md` (v1.0,
  2026-05-23) — the platform's authored unified quarterly
  self-assessment runbook. Seven sections: Section 1 (purpose &
  scope — honest opening that the runbook does NOT introduce new
  compliance obligations but consolidates 8 quarterly cadences
  scattered across the framework + runbook corpus; in-scope = the
  8 activity categories drawn from 8+ authoring documents;
  out-of-scope = annual obligations, independent external
  reviews, per-incident reviews, operator's broader business
  compliance reviews); Section 2 (4-quarter cadence calendar —
  Q1 Jan-Mar / Q2 Apr-Jun / Q3 Jul-Sep / Q4 Oct-Dec; deadlines
  April 15 / July 15 / October 15 / January 15 of following
  year; Q4 doubles as annual-cycle handoff with Platform owner
  co-lead); Section 3 (unified 8-category checklist — Access
  reviews / Vendor + supplier review / Threat intelligence +
  monitoring effectiveness / Vulnerability management / Privacy +
  data classification / IR + BCP drills / Change management +
  audit log / Compliance documentation — each with cross-reference
  to the authoring framework + RACI matrix §4.3 owner); Section 4
  (evidence-collection convention — new
  `compliance/audit/quarterly/<YYYY>-Q<N>/` directory pattern; 8-row
  category × evidence × storage-location table); Section 5
  (sign-off pattern at
  `compliance/audit/quarterly/<YYYY>-Q<N>/sign_off.md` — header
  block + checklist execution + findings + actions-for-next-quarter +
  required signatures); Section 6 (5-stage operator workflow —
  2-weeks-before preparation, 1-week-before evidence collection,
  deadline-week review meeting, within-5-business-days sign-off
  commit, within-30-days post-sign-off remediation); Section 7
  (honest scope statement — "basic" = procedural cadence + unified
  checklist + sign-off pattern; "advanced" = continuous-compliance
  automation via GRC platform integration, not on roadmap).
- **Companion 2013 controls covered by the same anchor** (verdict
  refresh):
  - **A.18.2.2 (2013) Compliance with security policies and
    standards** (Implemented → **Implemented (basic)**): same
    anchor. Section 1 row in §A.18.2 carries the same verdict
    refresh; the runbook formalises the quarterly cadence that
    supplements the annual regulatory threshold audit (previously
    the sole anchor) + the per-domain publishability gates
    (preserved as the technological enforcement).
  - **A.18.2.3 (2013) Technical compliance review** (Implemented →
    **Implemented (basic)**): same anchor. The pytest invariant
    suite + annual regulatory threshold audit remain the existing
    technical-review surfaces; the runbook formalises the
    quarterly technical-compliance-review elements (audit-log
    integrity check on 100 random events; SIEM ingestion
    completeness for 21 `KNOWN_EVENT_TYPES`; SCA scan execution;
    alert-rule false-positive review).
- **Honest scope — "basic" definition**: **basic** = documented
  quarterly cadence calendar + unified 8-category checklist +
  evidence-collection convention + sign-off document pattern +
  5-stage operator workflow. **Advanced** = continuous-compliance
  automation via a GRC platform (Vanta / Drata / SecureFrame /
  OneTrust / Whistic) that tracks attestation expiries
  automatically, monitors sub-processor change notifications via
  vendor API webhooks, maintains real-time control-coverage
  dashboards, automates evidence collection via direct
  integrations, and produces automated quarterly reports — **none
  of which is on the roadmap**. The "basic" verdict reflects the
  small-operator-team posture (a single 2-hour session may
  consolidate the full checklist; the procedure documents the
  scope, the team scales it).
- **Cross-references to existing controls**:
  - `compliance/frameworks/access_control_policy.md` §5.2 — the
    authoring quarterly access-review cadence; consolidated in
    runbook §3.1.
  - `compliance/frameworks/supplier_relationships.md` §4.2 — the
    authoring quarterly supplier-review cadence; consolidated in
    runbook §3.2.
  - `compliance/runbooks/threat_intelligence_consumption.md`
    §3.5 — the authoring quarterly feed-effectiveness review;
    consolidated in runbook §3.3.
  - `compliance/frameworks/data_leakage_prevention.md` §2
    (DPA-approval column) + §4.3 — the implied quarterly
    DPA-approval audit; consolidated in runbook §3.5.
  - `compliance/frameworks/monitoring_activities.md` §6.4 — the
    authoring quarterly monitoring + alert-rule effectiveness
    review; consolidated in runbook §3.3.
  - `compliance/frameworks/vulnerability_management.md` §3A /
    §3B — the authoring quarterly SCA + suppression review +
    dependency rotation; consolidated in runbook §3.4.
  - `compliance/runbooks/business_continuity_plan.md` §7 — the
    authoring quarterly BCP tabletop; consolidated in runbook §3.6.
  - `compliance/runbooks/incident_response.md` §5 — the authoring
    quarterly IR drill; consolidated in runbook §3.6.
  - `compliance/frameworks/raci_matrix.md` §3.3 + §4.3 — the
    periodic-compliance category sub-matrix; the quarterly
    self-assessment IS the platform-side procedure the RACI
    matrix §4.3 sub-matrix rows execute.
  - `compliance/runbooks/change_management_procedure.md` §6.4
    (compliance-doc category) — the change-management path
    through which the sign-off document is committed.
  - `compliance/questionnaires/caiq_v4_response_template.md` GRC
    domain — GRC-05 pre-baked answer anchored to this runbook.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section B — B.1.5 pre-baked answer anchored to this runbook.
- **No new code, no new audit events**: this verdict refresh is
  documentation-only. The runbook references existing audit-log
  event types (all 21 `KNOWN_EVENT_TYPES` cover the review
  surface); does NOT register any new `KNOWN_EVENT_TYPES` (a
  future TODO `compliance.quarterly_review_signed_off` event is
  flagged in runbook §5.6 but explicitly out of scope for the
  initial closure); does not require any code change; does not
  require any new pytest test.
- **Verdict status change**: was **Implemented** (without "basic"
  qualifier) in the pre-2026-05-23 cross-walk; refreshed to
  **Implemented (basic)** by the 2026-05-23 twenty-sixth follow-up
  deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The
  refresh is a **qualifier addition**, not a verdict shift — the
  control was already "Implemented" via the annual regulatory
  threshold audit + per-domain publishability gates; the
  quarterly cadence formalisation upgrades the qualifier to match
  the rest of the A.5 + A.8 themes' "Implemented (basic)" pattern.

### A.5.37 Documented operating procedures — Implemented (basic)

Note: A.5.37 has a 2013 predecessor (A.12.1.1 "Documented operating
procedures") that survives unchanged in name + intent in the 2022
restructure. The 2013 predecessor moves from the A.12 Operations
security family into the 2022 A.5 Organizational theme. The 2026-05-23
twenty-seventh follow-up closes BOTH revisions via the same anchor.

- **Control objective (paraphrased)**: Operating procedures for
  information processing facilities are documented and made available
  to personnel who need them.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23.
- **Specific anchor**: `compliance/runbooks/README.md` (v1.0,
  2026-05-23) — the platform's authored runbook index. Five sections:
  Section 1 (purpose — single-paragraph statement that the index
  documents the operating-procedure inventory; substance remains in
  each runbook; navigation hub only); Section 2 (7-runbook inventory
  table with version + last-reviewed date + one-sentence purpose +
  cadence + primary actor per RACI §4 + framework anchor per row;
  enumerated in dependency order — IR / BCP / TI consumption /
  change-mgmt / scheduled deletion / quarterly self-assessment /
  postmortem template; honest count verdict explicitly notes 7
  authored runbooks + 1 documented placeholder rather than the "8" in
  the twenty-sixth follow-up's gap-section framing); Section 3
  (8-cadence calendar — Continuous / Per-incident / Per-change /
  Per-tenant-lifecycle / Daily / Weekly / Quarterly / Annual — mapped
  to the primary procedure for each); Section 4 (5 placeholder files
  with referencing-runbook list + trigger for creation + status:
  `drill_log.md` referenced from 4 documents, per-incident directory,
  litigation_holds/active.yaml, destruction certificates directory,
  per-role succession plans); Section 5 (honest scope statement
  separating "basic" indexing from "advanced" doc-management tooling
  not on roadmap; maintenance commitment requiring every follow-up
  that introduces a runbook to add a row; cross-references to A.5.7 /
  A.5.24-A.5.28 / A.5.30 / A.5.36 / A.8.10 / A.8.32; document control
  with change log + approval log).
- **Companion 2013 control covered by the same anchor** (verdict
  refresh):
  - **A.12.1.1 (2013) Documented operating procedures** (was
    `Operator-dependent` implicitly — runbooks individually
    discoverable via the `compliance/runbooks/` directory but not
    indexed) → **Implemented (basic)**: same anchor. Section 1 row in
    §A.12 carries the same verdict (a new row was added in §A.12
    because A.12.1.1 was not previously enumerated there).
- **Honest scope — "basic" definition**: **basic** = documented
  runbook inventory + cross-cadence calendar + placeholder list +
  maintenance commitment. **Advanced** = a documentation-management
  system (Confluence / Notion / Document360 / GitBook / ReadMe.io)
  with revision-history tooling, per-runbook approval workflows,
  automated review-cadence reminders, and full-text search — **none
  of which is on the roadmap**. The "basic" verdict reflects the
  small-operator-team posture: a single Markdown file in the repo,
  navigable by a tenant auditor or new operator without dedicated GRC
  tooling.
- **Cross-references to existing controls**:
  - `compliance/runbooks/incident_response.md` (v1.0, 2026-05-22) —
    indexed in §2 row 1; anchors A.5.24-A.5.28.
  - `compliance/runbooks/business_continuity_plan.md` (v1.0,
    2026-05-22) — indexed in §2 row 2; anchors A.5.30.
  - `compliance/runbooks/threat_intelligence_consumption.md` (v1.0,
    2026-05-22) — indexed in §2 row 3; anchors A.5.7.
  - `compliance/runbooks/change_management_procedure.md` (v1.0,
    2026-05-23) — indexed in §2 row 4; anchors A.8.32.
  - `compliance/runbooks/operator_scheduled_deletion_procedure.md`
    (v1.0, 2026-05-22) — indexed in §2 row 5; anchors A.8.10.
  - `compliance/runbooks/quarterly_self_assessment.md` (v1.0,
    2026-05-23) — indexed in §2 row 6; anchors A.5.36 + the §3.8
    sanity-check item confirming this index reflects the current
    inventory.
  - `compliance/runbooks/postmortem_template.md` (v1.0, 2026-05-22) —
    indexed in §2 row 7; anchors A.5.27.
- **No new code, no new audit events**: this control closure is
  documentation-only. The runbook index references existing runbooks +
  the existing 21 `KNOWN_EVENT_TYPES`; it does not register any new
  event type, does not require any code change, and does not introduce
  any new pytest test.
- **Gap status change**: was implicitly **Operator-dependent** in the
  pre-2026-05-23 cross-walk (runbooks were individually discoverable
  via the `compliance/runbooks/` directory but the inventory was not
  unified into an indexed navigation hub); closed to **Implemented
  (basic)** by the 2026-05-23 twenty-seventh follow-up deliverable
  documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.7 Threat intelligence — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16 (updated 2026-10-19).** The runbook's vendor feeds cover the laptop-era tooling (W&B, Databricks, DJI, FLIR, Pix4D) and none of the production stack (Render, AWS, Clerk, Sentry, GitHub, FastAPI, Next.js); repository Dependabot alerts were enabled 2026-10-19; Dependabot still covers the desktop `requirements.txt` only. The inline note under "Advanced" below has the detail.

- **Control objective (paraphrased)**: Collect, analyse, and act on
  information about emerging threats relevant to the organisation's
  information assets.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-22.
- **Specific anchor**: `compliance/runbooks/threat_intelligence_consumption.md`
  (v1.0, 2026-05-22) — the platform's authored threat-intel
  consumption runbook. Six sections: Section 1 (purpose / scope /
  in-scope feeds / out-of-scope SOC + 24/7 + automated TI tooling +
  endpoint threat-hunting); Section 2 (feed inventory — 11 feeds
  across 4 platform domains + cross-domain: 3 CISA + 3 sector ISACs +
  2 sector-government + 1 NIST NVD + 1 vendor-aggregate + 1 state-AG
  aggregate; per-feed source URL, relevance, subscription mechanism,
  cadence, reference standard; §2.1 migration / rename history for
  ICS-CERT → CISA / ONG-ISAC → ONE-ISAC / Ag-ISAC → Food and Ag-ISAC;
  §2.2 per-domain coverage matrix); Section 3 (operator consumption
  procedure — initial setup + daily review + tagged-item triage +
  weekly digest + quarterly review + annual review; mirrors the
  cloud-service governance §4 + scheduled-deletion procedure step
  shape); Section 4 (escalation matrix — 8 pre-filled rows routing
  into IR runbook §C.1 / §C.3 / §C.6 / §E.5 + cloud-service
  governance §4.2 disablement + change-management path); Section 5
  (honest operational constraints — operator-team-staffed, business-
  hours-best-effort, no SOC, no 24/7); Section 6 (document control +
  change log + approval log).
- **Honest scope — "basic" definition**: **basic** = documented feed
  inventory + operator consumption procedure + escalation matrix.
  **Advanced** = a Security Operations Centre (SOC) with 24/7
  monitoring, automated TI consumption tooling (MISP / TAXII server
  / STIX-aware integration), threat hunting on operator endpoints —
  none of which the platform has. (Corrected 2026-10-16: the platform
  is a hosted SaaS, not a single laptop. What exists today: Dependabot
  weekly PRs for `pip` at the repo root — **the desktop tool's
  `requirements.txt`, not the production backend's `pyproject.toml` nor
  the frontend's npm packages** — and for `github-actions`; Sentry error
  capture; the `backup-failure` issue flow; a manual `pip-audit` script.
  GitHub's Dependabot alerts were **enabled 2026-10-19**; secret scanning is
  **not available** on this repository tier (422); there is no scheduled
  vulnerability scan, no SOC, and the threat-intel runbook's vendor feeds list W&B,
  Databricks, DJI, FLIR and Pix4D but none of Render, AWS, Clerk, Sentry,
  GitHub, FastAPI or Next.js.) The runbook's Section 5 makes
  this distinction explicit; tenants requesting SOC-level threat-
  intel consumption are pointed there and asked to escalate to per-
  tenant counsel.
- **Cross-references to existing controls**:
  - `compliance/runbooks/incident_response.md` §C.6 (credential
    compromise) and §E.5 (vendor SDK breakage) — the two IR runbook
    sections the threat-intel escalation matrix routes into most
    frequently; the IR runbook carries one-line back-references at
    the top of those sections.
  - `compliance/frameworks/cloud_service_governance.md` §4.2
    (disablement procedure) — invoked from the escalation matrix when
    a vendor breach implicates a cloud sub-service on the platform's
    attestation list.
  - `compliance/audit/cloud_service_vendor_attestations.md` — the
    vendor list the runbook cross-references for vendor-bulletin
    relevance tagging.
  - `compliance/frameworks/iso_27001_control_map.md` §A.8.8 /
    §A.12.6.1 (Management of technical vulnerabilities) — the
    upstream control the NIST NVD weekly pull feeds into.
- **No new code, no new audit events**: this control closure is
  documentation-only. The runbook references existing audit-log
  event types and existing IR runbook sections; it does not register
  any new `KNOWN_EVENT_TYPES`, does not require any code change, and
  does not introduce any new vendor-attestation verification beyond
  what the cloud-service-governance work (twelfth follow-up) already
  locked in.
- **Gap status change**: was **Operator-dependent** in the 2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  thirteenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.19 Information security in supplier relationships — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** Six production suppliers (Render, AWS S3, Clerk, Sentry, GitHub, Mapbox) process every tenant's data; none has a contract copy, DPA or attestation on file (`supplier_register.md` Categories 17–22). The framework's own High-risk onboarding criterion is therefore unmet for all of them.

Note: A.5.19 has a 2013 predecessor (A.15.1.1 "Information security
policy for supplier relationships") and would normally be covered
by the 2013→2022 cross-walk in §2.3 alone. It is broken out here
(along with A.5.20 / A.5.21 / A.5.22) because the 2026-05-23
twenty-second follow-up authored a dedicated unified framework
(`compliance/frameworks/supplier_relationships.md`) that closes the
control from **Partial** to **Implemented (basic)** across BOTH the
2013 and 2022 revisions.

- **Control objective (paraphrased)**: A process is established
  and implemented to manage information security risks associated
  with the use of supplier products and services.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/frameworks/supplier_relationships.md` (v1.0,
  2026-05-23) — the platform's authored unified supplier-
  relationships framework. Seven sections: Section 1 (purpose &
  scope — honest-opening that the platform's role is
  documentation + cross-reference and the operator IT team is the
  contract-holder for most categories; in-scope = all 15 supplier
  categories; out-of-scope = operator's employee relationships,
  operator's broader business contracts, per-tenant authorised-
  recipient relationships, customer downstream consumers, vendor-
  internal supply chains); Section 2 (15-category master table —
  cloud sub-services / secrets managers / PAM tools / SCA /
  monitoring / cloud storage / pen-test / drone hardware / camera +
  thermal sensor / photogrammetry / Python deps / OS / insurance /
  audit firms / web browser); Section 3 (three newly-documented
  categories with vendor tables + sensitivity flags); Section 4
  (supplier lifecycle — 7-step onboarding / quarterly + annual +
  vendor-breach review / 6-step decommissioning); Section 5
  (supplier register format); Section 6 (customer-facing sub-
  processor list derivation); Section 7 (honest scope statement).
- **Companion 2013 control covered by the same anchor** (closure
  transition):
  - **A.15.1.1 (2013) Information security policy for supplier
    relationships** (Partial → **Implemented (basic)**): same
    anchor. Section 1 row in §A.15.1 carries the same verdict
    transition; the framework document is the single platform-side
    anchor for both 2013 and 2022 revisions.
- **Honest scope — "basic" definition**: **basic** = unified
  15-category framework + supplier register format + per-tenant
  sub-processor list template + lifecycle procedure + cross-
  references to per-category inventory documents. **Advanced** =
  automated TPRM platform (Vanta / Drata / SecureFrame / OneTrust /
  Whistic) integration that automates attestation expiry tracking,
  sub-processor change monitoring, and vendor-questionnaire
  workflow — **none of which is on the roadmap**.
- **No new code, no new audit events**: this control closure is
  documentation-only. The framework's Section 7.3 documents that
  the existing 21 `KNOWN_EVENT_TYPES` cover the supplier lifecycle
  via `cloud_service.enabled` / `cloud_service.disabled` /
  `dependency.cve_found` / `external_review.finding_remediated` /
  `data.destroyed` / `data.destruction_certificate_issued` /
  `change.merged` / `ingest.exif_scrubbed` / `deliverable.egressed`;
  no new event is registered.
- **Cross-references to existing controls**:
  - `compliance/frameworks/cloud_service_governance.md` §2 +
    `compliance/audit/cloud_service_vendor_attestations.md` —
    Category 1 (cloud sub-services).
  - `compliance/frameworks/access_control_policy.md` §3.6 +
    §6.5 — Categories 2 / 3 (secrets managers + PAM tooling).
  - `compliance/frameworks/vulnerability_management.md` §2 —
    Category 4 (SCA tools) + Category 11 (Python deps).
  - `compliance/frameworks/monitoring_activities.md` §4 — Category
    5 (monitoring backends).
  - `compliance/frameworks/data_leakage_prevention.md` §2 channel
    4 — Category 6 (cloud storage egress).
  - `compliance/frameworks/independent_security_review_roadmap.md`
    §4 — Categories 7 (pen-test / code review) + 14 (audit firms).
  - `compliance/runbooks/threat_intelligence_consumption.md` §4 —
    vendor-breach trigger (Section 4.2 vendor-breach-monitoring
    step).
  - `compliance/runbooks/incident_response.md` §C.6 + §E.5 — IR
    routing for vendor breaches.
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  twenty-second follow-up.

### A.5.20 Addressing information security within supplier agreements — Implemented (basic)

- **Control objective (paraphrased)**: Relevant information-
  security requirements are established and agreed with each
  supplier based on the type of supplier relationship.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/frameworks/supplier_relationships.md` §4.1
  (onboarding criterion 3 — universal criteria for High-risk
  suppliers: SOC 2 Type II OR ISO 27001 within 12 months of
  issuance; data residency confirmation matching the strictest
  tenant's domicile; sub-processor disclosure with ≥30-day
  notification; contract terms including DPA / BAA / equivalent +
  insurance minimums + breach-notification commitment per the
  strictest state-law clock per
  `compliance/jurisdictions/us_state_breach_notification_matrix.md`).
  Cross-references `compliance/agreements/data_processing_addendum_template.md`
  §6 (sub-processors) + §10 (cloud sub-services) + §11 (DLP
  egress) + companion sub-processor list template at
  `compliance/agreements/sub_processor_list_template.md` (NEW).
- **Companion 2013 control covered by the same anchor**:
  - **A.15.1.2 (2013) Addressing security within supplier
    agreements** (Partial → **Implemented (basic)**): same anchor.
- **Honest scope — "basic" definition**: **basic** = documented
  per-category onboarding criteria + per-tenant DPA fill-in
  template covering sub-processors / cloud sub-services / DLP
  egress + customer-facing sub-processor list template.
  **Advanced** = a contract-management system holding the
  per-supplier agreements; not on roadmap.
- **Gap status change**: was **Partial**; closed to **Implemented
  (basic)** by the twenty-second follow-up.

### A.5.21 Managing information security in the ICT supply chain — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** The ICT supply chain now includes the hosting, identity, storage and monitoring providers above, with no attestation on file; production dependency scanning does not cover the backend or frontend (A.8.8).

- **Control objective (paraphrased)**: Processes and procedures
  are established and implemented to manage the information
  security risks associated with the ICT products and services
  supply chain.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/frameworks/supplier_relationships.md` Section 2
  master table (15-category ICT-supply-chain inventory) + Section
  3 (three newly-documented categories: drone hardware + SDK
  including NDAA Section 1709 sensitivity for DJI / Autel
  federal-procurement-restricted as of 2025-12-22; camera +
  thermal sensor hardware; photogrammetry software including
  OFAC-screening sensitivity for Agisoft Metashape, Russian-
  incorporated). Cross-references:
  - `compliance/frameworks/vulnerability_management.md` §2 (SCA
    tools — Category 4) — the upstream control for ICT-supply-chain
    CVE governance.
  - `compliance/runbooks/threat_intelligence_consumption.md` §2
    + §4 — the upstream control for vendor security bulletins
    affecting the ICT supply chain.
- **Companion 2013 control covered by the same anchor**:
  - **A.15.1.3 (2013) ICT supply chain** (Partial → **Implemented
    (basic)**): same anchor.
- **Honest scope — "basic" definition**: **basic** = documented
  ICT-supply-chain category inventory + sensitivity flags (NDAA /
  OFAC) honestly documented + cross-references to upstream
  controls. **Advanced** = automated NDAA / OFAC screening + supply-
  chain provenance tracking via SBOM-based attestation; not on
  roadmap. The platform's role on NDAA / OFAC is to flag the
  sensitivity; the per-tenant determination is operator IT team +
  tenant counsel scope.
- **Gap status change**: was **Partial**; closed to **Implemented
  (basic)** by the twenty-second follow-up.

### A.5.22 Monitoring, review and change management of supplier services — Implemented (basic)

- **Control objective (paraphrased)**: Changes in the provision of
  services by suppliers, including maintaining and improving
  existing information security policies, procedures and controls,
  are regularly monitored, reviewed, evaluated and managed.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/frameworks/supplier_relationships.md` §4.2 (ongoing
  review) — quarterly per-category review with category leads
  (Categories 1 / 2 / 3 / 5 / 6 → operator IT lead; Category 4 →
  reviewer agent + operator; Categories 7 / 14 → platform owner;
  Categories 8 / 9 / 10 → operator); annual attestation refresh
  with 60-day expiry flag; vendor-breach monitoring via the
  threat-intel runbook §4 escalation matrix. Supplier register
  (`compliance/audit/supplier_register.md`) is the system of
  record for review dates + opt-in status. §4.3 (decommissioning)
  covers the change-management surface for supplier-service
  termination.
- **Companion 2013 controls covered by the same anchor**:
  - **A.15.2.1 (2013) Monitoring and review of supplier services**
    (Partial → **Implemented (basic)**): same anchor §4.2.
  - **A.15.2.2 (2013) Managing changes to supplier services**
    (Partial → **Implemented (basic)**): same anchor §4.1 + §4.3.
- **Honest scope — "basic" definition**: **basic** = quarterly
  per-category review cadence + supplier register format +
  vendor-breach monitoring via threat-intel runbook. **Advanced**
  = automated supplier-attestation expiry alerting + sub-processor-
  list-change RSS / API polling; not on roadmap.
- **Gap status change**: was **Partial**; closed to **Implemented
  (basic)** by the twenty-second follow-up.

### A.5.2 Information security roles and responsibilities — Implemented (basic)

Note: A.5.2 has a 2013 predecessor (A.6.1.1 "Information security
roles and responsibilities") that maps cleanly under ISO/IEC
27002:2022 Annex B. It is broken out here because the 2026-05-23
twenty-fifth follow-up authored a dedicated unified RACI matrix
(`compliance/frameworks/raci_matrix.md`) that closes the control
from **Partial** to **Implemented (basic)** across BOTH the 2013
and 2022 revisions in a single anchor (the "twofer" with A.5.4
below).

- **Control objective (paraphrased)**: Information security roles
  and responsibilities shall be defined and allocated according to
  the organization's needs.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk —
  anchored to the scattered per-framework "Document owner" rows +
  the access-control policy §2 6-role taxonomy + the 9 agent
  personas in `.claude/agents/` but lacking a unified RACI
  document).
- **Specific anchor**: `compliance/frameworks/raci_matrix.md`
  (v1.0, 2026-05-23) — the platform's authored unified RACI
  matrix. Seven sections: Section 1 (purpose & scope — honest
  opening on small-team role collapse; RACI methodology); Section 2
  (role taxonomy — 6 platform-internal + 4 governance + 9 agent
  personas = 19 roles total with scope, identity source, primary
  RACI footprint per role); Section 3 (activity catalog of 32
  activities grouped across 6 activity-classes — daily operations
  / per-incident / periodic compliance / per-change / per-tenant
  lifecycle / platform governance); Section 4 (six RACI
  sub-matrices, one per activity-class, with per-table
  interpretation notes); Section 5 (management responsibilities —
  the A.5.4-specific commitment list, see the dedicated A.5.4
  row below); Section 6 (information security roles — the
  A.5.2-specific per-role detail with 3 key roles flagged for
  documented succession plans: Platform owner + Operator IT lead +
  Counsel); Section 7 (honest scope statement + document control).
- **Companion 2013 control covered by the same anchor**:
  - **A.6.1.1 (2013) Information security roles and
    responsibilities** (Partial → **Implemented (basic)**): same
    anchor; the platform's authored RACI matrix is the single
    platform-side anchor for both 2013 and 2022 revisions.
- **Honest scope — "basic" definition**: **basic** = unified RACI
  matrix + 19-role taxonomy + 32-activity catalog + 6 RACI
  sub-matrices + per-role detail + key-role succession-plan
  flagging + honest small-team role-collapse statement.
  **Advanced** = automated workflow enforcement (e.g., approval
  gates routed via ServiceNow / Jira; signed-off PR templates
  enforcing approval-matrix evidence at merge time; PAM-brokered
  role transitions enforcing technological role separation) —
  none on roadmap; the matrix's §7.1 honest-scope statement
  preserves the no-automated-workflow constraint.
- **Cross-references to existing controls**:
  - `compliance/frameworks/access_control_policy.md` §2 — the
    6-role taxonomy this matrix anchors to; cross-reference at
    the top of the role-table.
  - `compliance/runbooks/change_management_procedure.md` §5 —
    the approval matrix that is the per-change RACI in
    operational form; the matrix's §4.4 sub-matrix is the
    higher-level documentation.
  - `compliance/runbooks/incident_response.md` §4 — the
    notification matrix that is the per-incident RACI in
    operational form; the matrix's §4.2 sub-matrix is the
    higher-level documentation.
  - `compliance/runbooks/business_continuity_plan.md` §2 — the
    per-deliverable-class Owner column the matrix's §4.3 + §4.5
    sub-matrices cross-reference.
  - `.claude/agents/*.md` — the 9 agent personas (matrix's
    Section 2.3 + §6.3).
  - `compliance/questionnaires/caiq_v4_response_template.md` GRC
    domain — GRC-01 / GRC-02 / GRC-03 / GRC-06 pre-baked answers
    refreshed to anchor to the RACI matrix.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section G — corresponding governance pre-bake refreshed.
- **No new code, no new audit events**: this control closure is
  documentation-only. The matrix references existing audit-log
  event types (`review.state_changed`, `cloud_service.enabled` /
  `cloud_service.disabled`, `data.destroyed` /
  `data.destruction_certificate_issued`, `external_review.finding_remediated`,
  `dependency.cve_found`, `change.merged`, `deliverable.egressed`,
  `ingest.exif_scrubbed`); does not register any new
  `KNOWN_EVENT_TYPES`; does not require any code change.
- **Honest framing — actor IDs vs role IDs**: the platform's audit
  log at `<site_dir>/analysis/audit_log.jsonl` captures **actor
  IDs** (the operator's resolved Windows username via
  `$env:USERNAME`, the system-actor `tnv.<domain>.run` per
  `tnv/audit_log.py`), **NOT role IDs**. The role separation in
  the matrix is procedural; the audit-log evidence is the actor
  name + the operator's quarterly access review per
  access-control policy §5.2. This is the load-bearing honest
  framing the matrix's §6.5 elaborates.
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  twenty-fifth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.4 Management responsibilities — Implemented (basic)

Note: A.5.4 has a 2013 predecessor (A.7.2.1 "Management
responsibilities") that maps cleanly under ISO/IEC 27002:2022
Annex B. It is broken out here because the 2026-05-23 twenty-fifth
follow-up authored the same unified RACI matrix that closes A.5.2
above — the matrix is the **shared anchor** for both A.5.2 and
A.5.4 ("the twofer" the twenty-fourth follow-up's "Highest-leverage
remaining compliance gap" section recommended).

- **Control objective (paraphrased)**: Management shall require all
  personnel to apply information security in accordance with the
  established information security policy, topic-specific policies,
  and procedures of the organization.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk —
  anchored to the working agreements in `CLAUDE.md` + the
  compliance agent persona's hard rules + the reviewer agent
  persona's BLOCK authority but lacking a unified commitment
  list).
- **Specific anchor**: `compliance/frameworks/raci_matrix.md`
  (v1.0, 2026-05-23) Section 5 — the platform-owner's seven
  enumerated commitments:
  1. **Provide direction and support** for information security —
     anchored to `CLAUDE.md` working agreements 1-7.
  2. **Establish the policy framework** — anchored to the 14
     frameworks authored to date in `compliance/frameworks/`.
  3. **Allocate resources** — honest scope: small operator;
     explicit-budget items = pen-test engagement + audit-firm
     engagement per `compliance/frameworks/independent_security_review_roadmap.md`
     §7.3.
  4. **Communicate the importance** of information security —
     anchored to `CLAUDE.md` reproduced at the top of every
     Claude Code session + the agent personas' Hard rules
     sections enforced at the agent-invocation surface.
  5. **Integrate security objectives with platform processes** —
     anchored to the 24 pytest invariants locking tenant
     isolation + the publishability gate + classification
     gates + schema lock + audit-log append-only contract
     (140 / 140 tests passing as of 2026-05-23).
  6. **Promote continual improvement** — anchored to the 24
     follow-up sections in
     `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
     documenting the 2026-05-22 → 2026-05-23 continual-improvement
     cycle (this matrix's authoring is the twenty-fifth follow-up).
  7. **Provide authority** to the Operator + IT lead — anchored
     to the matrix's Section 4 sub-matrices documenting the
     per-activity authority delegation from the Platform owner
     (A) to the Operator + Operator IT lead (R columns).
- **Companion 2013 control covered by the same anchor**:
  - **A.7.2.1 (2013) Management responsibilities** (Partial →
    **Implemented (basic)**): same anchor; the matrix's Section 5
    is the platform-owner's commitment list for both 2013 and
    2022 revisions. **Strengthened (2026-05-23 twenty-ninth
    follow-up)** via the authored succession-plans framework at
    `compliance/frameworks/succession_plans.md` (v1.0,
    2026-05-23) — succession planning is part of the
    management-responsibilities surface (commitment 7 "provide
    authority" specifically anchors to the authority-delegation
    chain that the succession framework documents continuity for).
    The framework does NOT close a new control; it strengthens the
    per-key-role substance of this anchor.
- **Honest scope — "basic" definition**: **basic** = documented
  seven-commitment list + per-commitment platform-side anchor +
  cross-reference to the framework / runbook corpus.
  **Advanced** = a separate platform-owner-signed attestation
  document refreshed annually capturing each commitment with
  named successor + named accountable role for each commitment +
  per-quarter management-review meeting cadence — not on roadmap
  (the platform's posture is documentation-grade; management
  review is implicit via the annual regulatory threshold audit +
  the annual review cadence on every framework / runbook).
- **Cross-references**: same as A.5.2 above (the matrix is the
  shared anchor); plus `CLAUDE.md` working agreements 1-7 for
  commitments 1 + 4; the 14 frameworks for commitment 2;
  `compliance/frameworks/independent_security_review_roadmap.md`
  §7.3 for commitment 3; the 24 follow-up sections in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md` for
  commitment 6.
- **No new code, no new audit events**: same as A.5.2 above —
  this control closure is documentation-only.
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  twenty-fifth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.34 Privacy and protection of PII — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** The privacy framework this control cites
> opens with "no end-user accounts; no customer-facing identity surface;
> no public-network application services". All three are false since
> 2026-06-26. PII now also lives in: `users` (e-mail, full name — Clerk
> holds the primary copy), the **public lead form** (`POST
> /api/v1/leads/free-flight-request`: name, e-mail, location, description;
> readable by staff only; notification to `LEAD_NOTIFICATION_EMAIL`),
> `contractors` (name, e-mail, phone), `pilots` (name, e-mail,
> credentials), quotes / invoices (`customer_email`), the audit log
> (`actor_label` = e-mail, retained after the user row is deleted), and the
> field app's unencrypted SQLite copy of site data. Sentry runs with
> `send_default_pii = False`; PostHog `identify(email, …)` is on with
> autocapture off — **the user's e-mail is the PostHog distinct id, so PII
> leaves to PostHog whenever the key is set** (`frontend/src/components/providers.tsx`); field photos are stored as uploaded (no EXIF/GPS
> stripping found). Regions: Render Oregon, S3 per env (default
> `us-east-1`); no encryption-at-rest statement exists in the repo. **The
> framework document must be re-issued against the SaaS.** The text below
> is preserved as the May 2026 record.


Note: A.5.34 has a 2013 predecessor (A.18.1.4) and would normally be
covered by the 2013→2022 cross-walk in §2.3 alone. It is broken out
here because the 2026-05-23 twenty-third follow-up authored a
dedicated unified framework
(`compliance/frameworks/privacy_pii_protection.md`) that closes the
control from **Partial** to **Implemented (basic)** across BOTH the
2013 and 2022 revisions, and the framework is the single platform-
side anchor for both.

- **Control objective (paraphrased)**: Identify and meet the
  requirements regarding the preservation of privacy and protection
  of PII according to applicable laws, regulations, and contractual
  requirements.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk —
  anchored to the compliance agent persona hard rule + the
  substation BCSI default + the agriculture farmer-confidential
  default + the masking module + the ingest scrub + the per-tenant
  trigger-surface audit but lacking a unified framework document).
- **Specific anchor**:
  `compliance/frameworks/privacy_pii_protection.md` (v1.0,
  2026-05-23) — the platform's authored unified Privacy and PII
  Protection framework. Seven sections:
  - Section 1 (purpose & scope) — honest opening that the
    platform's PII surface is narrower than typical SaaS (no
    end-user accounts; no customer-facing identity surface; no
    public-network application services — **all three stale since
    2026-06-26: customer accounts, Clerk identity and the hosted API
    exist; the framework document is pending re-issue, see the Scope
    correction** — PII enters via 4 paths
    only: raw imagery EXIF / per-tenant `site.toml` /
    operator review-state metadata / farmer-utility identifiers
    in the per-tenant data context). In-scope = all 9 PII /
    sensitivity classes documented in Section 2; out-of-scope =
    operator's employee HR data + customer's downstream
    consumer PII + generic privacy-program organisational
    obligations + operator's choice of secrets manager /
    PAM tool / monitoring backend + ISO 27701 PIMS
    certification + operator's corporate privacy notices.
  - Section 2 (PII class inventory) — **9-class master table**
    spanning Operator identity / Operator credential / EXIF
    camera metadata / GPS-geolocation / Tenant identifier /
    Farmer confidential / BCSI / CEII / Audit-trail metadata.
    Each class anchored to a specific regulatory authority
    (Fla. Stat. § 501.171(1)(g) for GPS; CIPSEA + 7 U.S.C.
    § 2276 for farmer-confidential; NERC CIP-011-3 R1 + R2 for
    BCSI; 18 CFR § 388.113 for CEII; state breach matrix for
    operator identity / credential / EXIF / tenant identifier;
    ISO 27001:2022 A.5.33 for audit-trail metadata) AND a
    specific platform-side control (masking module function /
    ingest-scrub deny-list / data_classification enum /
    nerc_cip_classification enum / DLP framework §3 matrix
    cell). Section 2.1 maps the 9 classes to the 6 PII-bearing
    surfaces documented in `per_tenant_trigger_surface.md` §2.
  - Section 3 (PII lifecycle per class) — collection /
    processing / retention / deletion for 5 representative
    classes (Operator identity / GPS-geolocation / Farmer
    confidential / BCSI / EXIF camera metadata) plus 4
    cross-referenced classes (Operator credential / Tenant
    identifier / CEII / Audit-trail metadata) in a §3.6
    summary table.
  - Section 4 (per-jurisdiction privacy regime mapping) —
    **4-jurisdiction table** (US federal / US state / EU / UK).
    US-federal anchored to CIPSEA / 7 U.S.C. § 2276 / NERC
    CIP-011-3 / 18 CFR § 388.113 / EPA OOOOb / PHMSA / Part 107.
    US-state anchored to the 10-state verified matrix at
    `compliance/jurisdictions/us_state_breach_notification_matrix.md`
    with Florida (FIPA geolocation) + Washington (broad PII +
    private right of action) + New York (post-2024 biometric /
    medical) outliers called out. EU anchored to GDPR Articles
    4 / 5 / 6 / 13 / 14 / 15-22 / 25 / 32 / 33 / 35. UK anchored
    to UK GDPR + Data Protection Act 2018 with UK Extension to
    EU-US DPF adequacy (2023-10-12). Platform's processor stance
    documented per jurisdiction with honest framing on no live
    EU / UK data flow as of 2026-05-23 + first-tenant counsel
    review gating control. Section 4.1 cross-jurisdiction
    consolidation; Section 4.2 Florida outlier operational
    implications; Section 4.3 EU / UK new-tenant onboarding
    checklist.
  - Section 5 (data subject rights handling) — **7-row DSR
    table** mapping each DSR type (right of access / right to
    rectification / right to erasure / right to data portability
    / right to object / right to restriction of processing /
    right to know automated decision-making) to the platform's
    role versus the operator's role. Each row anchors to a
    specific platform mechanism (`tnv.audit_log.read_events`
    for access; review-state sidecar for rectification +
    restriction + objection; `operator_scheduled_deletion_procedure.md`
    for erasure; punchlist export formats for portability;
    model cards under `ml/cards/<domain>/` for automated
    decision-making). Honest framing: no customer-facing DSR
    portal; all DSR requests are operator-mediated; no
    automated DSR-fulfilment workflow. Section 5.1 DSR
    fulfilment workflow; Section 5.2 DSR fulfilment honest scope.
  - Section 6 (privacy-by-design anchors) — cross-reference
    inventory of existing controls: default-deny tenant
    isolation (working agreement #2 + 24 pytest invariants);
    default-confidential data classification; 4-level masking
    at export; ingest-time EXIF deny-list scrub; append-only
    audit log; per-classification × channel egress matrix; salt
    rotation per delivery; atomic write semantics; no automatic
    cross-jurisdiction data transfer; per-tenant trigger-surface
    audit as DPIA-equivalent input.
  - Section 7 (honest scope statement + document control) —
    "basic" vs "advanced" matrix; what is NOT closed
    (platform-internal DPO / customer-facing DSR portal /
    automated DPIA workflow / ISO 27701 PIMS certification /
    continuous PII discovery tooling / automated consent
    management / automated cross-border transfer monitoring /
    privacy training programme); no new audit-log event types
    (existing 21 `KNOWN_EVENT_TYPES` cover the lifecycle via
    `data.masked` / `ingest.exif_scrubbed` /
    `audit_log.exported_masked` / `data.destroyed` /
    `data.destruction_certificate_issued` /
    `nerc_cip.classification_change` /
    `data_classification.default_applied` /
    `deliverable.egressed` / `review.state_changed` /
    `cloud_service.enabled` / `cloud_service.disabled` /
    `external_review.finding_remediated`); version + change
    log + approval log.
- **Companion 2013 control covered by the same anchor** (closure
  transition):
  - **A.18.1.4 (2013) Privacy and protection of personally
    identifiable information** (Partial → **Implemented (basic)**):
    same anchor. The 2013 row in §A.18.1 carries the same
    verdict transition; the framework document is the single
    platform-side anchor for both 2013 and 2022 revisions.
- **Companion ISO 27001:2022 controls cross-referenced by the
  same anchor** (no verdict change — these are A.5.34's
  natural neighbours in the privacy-control surface):
  - **A.5.12 (2022) Classification of information** — the
    framework Section 2 nine-class inventory operationalises
    the 2022 classification objective for PII specifically;
    no change to A.5.12's existing Implemented verdict.
  - **A.5.13 (2022) Labelling of information** — `data_classification`
    + `nerc_cip_classification` enums are the labelling surface;
    no change to A.5.13's existing Implemented verdict.
  - **A.5.14 (2022) Information transfer** — the framework
    Section 4 jurisdiction-mapping operationalises the
    transfer-policy objective; no change to A.5.14's existing
    Implemented verdict.
  - **A.5.31 (2022) Legal, statutory, regulatory and contractual
    requirements** — the framework Section 4 jurisdiction
    mapping is the PII-specific application of A.5.31;
    no change to A.5.31's existing Implemented verdict.
  - **A.5.33 (2022) Protection of records** — the framework
    Section 3 retention sub-sections cross-reference
    `compliance/audit_log_retention.md`; no change to
    A.5.33's existing Implemented verdict.
  - **A.8.10 (2022) Information deletion** — the framework
    Section 3 deletion sub-sections cross-reference
    `compliance/runbooks/operator_scheduled_deletion_procedure.md`;
    no change to A.8.10's existing Implemented (basic) verdict.
  - **A.8.11 (2022) Data masking** — the framework Section 6
    cross-references `tnv/masking.py`; no change to A.8.11's
    existing Implemented (basic) verdict.
  - **A.8.12 (2022) Data leakage prevention** — the framework
    Section 6 cross-references
    `compliance/frameworks/data_leakage_prevention.md` §3
    per-classification × channel matrix; no change to A.8.12's
    existing Implemented (basic) verdict.
- **Companion artefacts referenced by the framework**:
  - `compliance/audit/per_tenant_trigger_surface.md` — the
    46-field PII inventory at field-level resolution; the
    framework's Section 2 anchors per-class to specific rows
    in this catalogue; cross-reference at the top of that file
    points to Section 2 of the framework for the 9-class
    inventory.
  - `compliance/jurisdictions/us_state_breach_notification_matrix.md`
    — the 10-state verified matrix; the framework's Section 4
    row 2 anchors to it.
  - `compliance/jurisdictions/us_federal.md` — federal regime;
    framework Section 4 row 1 anchors.
  - `compliance/audit_log_retention.md` — per-class retention
    floor; framework Section 3 retention sub-sections anchor.
  - `compliance/agreements/data_processing_addendum_template.md`
    — DPA cross-references the framework + the new per-tenant
    fill-in for applicable privacy regime (US-federal / US-state
    / EU / UK).
  - `compliance/agreements/destruction_certificate_template.md`
    — destruction certificate; framework Section 3 deletion
    sub-sections anchor.
  - `compliance/agreements/sub_processor_list_template.md` —
    per-tenant sub-processor disclosure; framework Section 4.3
    EU / UK onboarding checklist references.
  - `compliance/frameworks/data_leakage_prevention.md` §3 —
    per-classification × channel matrix; framework Section 6
    cross-references.
  - `compliance/frameworks/supplier_relationships.md` — vendor
    categories; framework Section 4.3 EU / UK sub-processor
    disclosure pathway.
  - `compliance/runbooks/incident_response.md` §C.1-§C.5 —
    data security incidents per PII class.
  - `compliance/runbooks/operator_scheduled_deletion_procedure.md`
    — operator-side deletion runbook.
  - `tnv/masking.py` — masking module.
  - `tnv/ingest_scrub.py` — EXIF deny-list scrub.
  - `tnv/audit_log.py` — 21 audit-log event types (no new
    events registered by this framework).
  - `ml/inference/agriculture/record.py` — `data_classification`
    enum.
  - `ml/inference/substation/record.py` —
    `nerc_cip_classification` enum.
- **Honest scope — "basic" definition**: **basic** = documented
  PII classification (9-class master table) + per-class
  lifecycle + jurisdiction mapping + DSR-handling role table +
  privacy-by-design anchor inventory + audit-log integration
  via existing 21 events. **Advanced** = dedicated platform-
  internal DPO role + automated DSR-fulfilment portal + customer-
  facing self-service interface + continuous GDPR DPIA workflow
  integration with a TPRM-style assessment platform (BigID /
  OneTrust / Securiti) + ISO/IEC 27701:2019 PIMS certification +
  automated consent management + automated cross-border
  transfer monitoring. **None of the advanced controls is in
  scope** for the platform as mapped in May 2026 (superseded — see the correction at the head of this block) posture today, and
  none is on the platform's roadmap. Tenants requesting
  "advanced"-level privacy controls are pointed to the
  framework's Section 7 (honest scope statement) and asked to
  escalate to per-tenant counsel.
- **Customer-side questionnaire mapping**:
  - `compliance/questionnaires/caiq_v4_response_template.md`
    DSP-01 (data classification standards) — pre-baked answer
    refreshed with the framework anchor; DSP-02 (sensitive
    data identified + labelled) — same; DSP-09 (privacy
    policy / programme established) — pre-baked answer added;
    DSP-11 (data subject rights handling) — pre-baked answer
    added.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section D (Data Privacy & Protection): D.1.1 / D.1.2 /
    D.1.7 pre-baked answers refreshed with the framework
    anchor.
- **Why "basic" and not "Implemented" (no qualifier)**: the
  platform has no platform-internal DPO function; no
  customer-facing DSR portal; no automated DPIA workflow; no
  PIMS certification; no continuous PII-discovery tooling. The
  "basic" qualifier reflects exactly the platform's posture: a
  unified framework + class inventory + lifecycle documentation
  + jurisdiction mapping + DSR-role table + privacy-by-design
  anchors — NOT an automated PII management surface. The
  honest-scope statement preserves this posture explicitly in
  the framework's Section 7.
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  twenty-third follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.6.6 Confidentiality or non-disclosure agreements — Implemented (basic)

Note: A.6.6 has a 2013 predecessor (A.13.2.4 "Confidentiality /
non-disclosure agreements"). It is broken out here because the
2026-05-23 twenty-fourth follow-up authored a dedicated mutual NDA
template (`compliance/agreements/non_disclosure_agreement_template.md`)
that closes the control from **Operator-dependent** to **Implemented
(basic)** across BOTH the 2013 and 2022 revisions, AND because A.6.6
is the **only Annex A control that crossed themes** in the 2022
restructure (Communications 2013 A.13.2.4 → People 2022 A.6.6 —
flagged explicitly in the §2.3 cross-walk as the unique theme-crossing
case). The closure of A.6.6 transitions the A.6 People theme from
**0 / 0 / 1 / 0** (Implemented / Partial / Operator-dependent / Gap)
to **1 / 0 / 0 / 0** within the cross-walk-mapped subset — the third
ISO/IEC 27001:2022 theme to reach **zero Partial AND zero Gap (as of 2026-05-23; no longer holds after the 2026-10-16 re-map)** on
the platform (after A.8 Technological at the twenty-first follow-up
and A.5 Organizational at the twenty-third follow-up).

- **Control objective (paraphrased)**: Confidentiality or non-
  disclosure agreements reflecting the organisation's needs for the
  protection of information are identified, documented, regularly
  reviewed, and signed by personnel and other interested parties.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Operator-dependent** in the pre-2026-05-23
  cross-walk — anchored only to the DPA + master agreement carrying
  the confidentiality clauses).
- **Specific anchor**:
  `compliance/agreements/non_disclosure_agreement_template.md`
  (v1.0, 2026-05-23) — the platform's authored mutual NDA
  template. Fourteen sections:
  - Section 1 (header — NDA reference ID `NDA-YYYY-MM-DD-<seq>`,
    parties, effective date, master-agreement cross-reference).
  - Section 2 (recitals — five enumerated engagement forms: sub-
    processor onboarding, customer-tenant trial, pen-test
    engagement, sales-engineering presentation, advisory
    consultation).
  - Section 3 (definitions — Confidential Information including
    source code / model checkpoints / model cards / detection
    records / audit logs / customer-tenant identifiers / GPS
    coordinates / BCSI / CEII / farmer-confidential / pen-test
    findings / security architecture / vendor sub-processor lists /
    business roadmaps / pricing; Disclosing Party / Receiving Party;
    Permitted Purpose; Affiliate; Representatives).
  - Section 4 (four standard carve-outs — already publicly known /
    becomes publicly known / already known to Receiving Party /
    independently developed).
  - Section 5 (six obligations — use only for Permitted Purpose;
    same degree of care + reasonable care floor; need-to-know
    Representative access; no reverse engineering + no training on
    Disclosing Party's models; audit trail where reasonably
    feasible; 72-hour unauthorised-disclosure notification aligned
    with strictest state-law floor per
    `compliance/jurisdictions/us_state_breach_notification_matrix.md`).
  - Section 6 (term — default 3-year Initial Term + 5-year
    confidentiality survival; **perpetual extended survival** for
    BCSI / CEII / farmer-confidential materials under NERC
    CIP-011-3 / 18 CFR § 388.113 / CIPSEA-7 U.S.C. § 2276; trade-
    secret survival = longer of 10 years or until publicly known).
  - Section 7 (return / destruction at termination — destruction
    via the destruction-certificate template per NIST SP 800-88
    Rev 1 + Rev 2 + CycloneDX SBOM retention per A.8.10; audit-log
    `data.destroyed` + `data.destruction_certificate_issued`
    events; three retention carve-outs — litigation hold per IR
    §D.3, statutory retention per CIP-011-3 R2 / CIPSEA / PHMSA /
    EPA OOOOb, audit-log entries about the data).
  - Section 8 (compelled disclosure — 24-hour notification where
    legally permissible; cooperation with protective-order
    motions; disclose only legally required portion; IR runbook
    §D cross-reference).
  - Section 9 (no license / IP grants — including no training on
    Confidential Information; cloud sub-service authorisation is
    the cloud-service opt-in form, NOT this NDA).
  - Section 10 (remedies — injunctive relief without bond;
    reasonable attorney fees to prevailing party; CIPSEA criminal
    penalty $250K + 5 years per 7 U.S.C. § 2276(c); state-law
    overlays per the state matrix).
  - Section 11 (governing law + jurisdiction — default operator's
    state of incorporation; per-tenant override via master
    agreement).
  - Section 12 (miscellaneous — entire agreement / amendments /
    severability / no waiver / survival of §§6 / 7 / 8 / 10 / 11 /
    assignment / counterparts + electronic signature).
  - Section 13 (signature blocks — operator + counter-party +
    optional witness for BCSI / CEII / farmer-confidential
    engagements per IR §D.3).
  - Section 14 (per-engagement metadata fill-in — engagement
    type, master agreement reference, sensitivity classes covered
    per privacy framework §2 9-class inventory, expected duration,
    counter-party Representatives need-to-know list, per-engagement
    amendments, cross-references to destruction-certificate ID +
    sub-processor list ID + cloud-service opt-in ID + pen-test
    findings reference, counsel sign-off).
- **Companion 2013 control covered by the same anchor** (closure
  transition):
  - **A.13.2.4 (2013) Confidentiality / non-disclosure agreements**
    (Operator-dependent → **Implemented (basic)**): same anchor.
    The 2013 row in §A.13.2 carries the same verdict transition;
    the NDA template document is the single platform-side anchor
    for both 2013 and 2022 revisions, AND it documents the only
    cross-theme migration in the 2022 restructure (Communications
    2013 → People 2022).
- **Honest scope — "basic" definition**: **basic** = documented
  standard-form NDA + four carve-outs + six obligations + term +
  return/destruction + compelled disclosure + remedies + signature
  + per-engagement metadata. **Advanced** = a contract-management
  system holding the per-engagement NDA inventory with attestation-
  expiry alerting, automated counter-signature workflow (DocuSign
  / Adobe Sign / Ironclad / LinkSquares integration), and
  automated counter-party Representative need-to-know-list lifecycle
  tracking — none of which is on the platform's roadmap. Counter-
  party-supplied NDAs follow the operator IT team's contract
  review process and are **out of scope** for this template.
- **Mutual, not unilateral**: the template is structured as a
  mutual NDA — both parties may disclose and both parties carry
  Section 5 obligations. Where the engagement is structurally one-
  way the mutual structure still applies symmetrically; the unused
  direction simply remains dormant.
- **Cross-references to existing controls**:
  - `compliance/agreements/data_processing_addendum_template.md`
    §6.3 (Confidentiality obligations — incorporated by reference
    per the twenty-fourth follow-up).
  - `compliance/agreements/destruction_certificate_template.md` —
    return / destruction at termination per NDA §7.
  - `compliance/agreements/sub_processor_list_template.md` — per-
    tenant sub-processor disclosure; the NDA covers the underlying
    vendor onboarding step.
  - `compliance/agreements/cloud_service_opt_in_template.md` —
    cloud sub-service authorisation; the NDA's Section 9 obligation
    4 (no training on Confidential Information / no implicit cloud
    sub-service grant) cross-references the opt-in form as the
    separate authorisation surface.
  - `compliance/frameworks/access_control_policy.md` §2 — six-role
    taxonomy; the NDA covers the Sales engineering + Vendor sub-
    processor roles (and the prospective Tenant role pre-DPA).
    Section 2 Sales engineering row + Vendor sub-processor row
    extended with NDA cross-reference per the twenty-fourth
    follow-up.
  - `compliance/frameworks/supplier_relationships.md` §4.1 step 4
    (per-tenant approval / contract terms) — NDA is now an
    explicit required contract term for High-risk supplier
    onboarding.
  - `compliance/frameworks/independent_security_review_roadmap.md`
    §4 — pen-test / code-review vendor selection criteria; the
    NDA is a required contract term for any such engagement.
  - `compliance/runbooks/incident_response.md` §D.3 (litigation
    hold) — NDA Section 8 (compelled disclosure) + Section 7
    retention carve-out 1 (litigation hold) bind to the IR
    runbook's §D.3 procedure.
  - `compliance/jurisdictions/us_state_breach_notification_matrix.md`
    — strictest state-law clock floor; NDA Section 5 obligation 6
    72-hour notification aligns.
  - `compliance/frameworks/privacy_pii_protection.md` §2 — 9-class
    PII inventory; NDA Section 14 metadata block "Sensitivity
    classes covered" references this inventory.
- **No new code, no new audit events, no new pytest tests**: this
  control closure is documentation-only. The NDA template
  references existing audit-log event types (`data.destroyed` /
  `data.destruction_certificate_issued`); does NOT register any
  new `KNOWN_EVENT_TYPES` (the existing 21 cover the NDA-lifecycle
  events at the destruction surface); does NOT require any code
  change; does NOT require any new pytest test.
- **Honest scope — what is NOT closed**: the platform does not
  operate a contract-management system; per-engagement NDAs are
  filed in `compliance/agreements/ndas/<NDA-reference-ID>.md`
  (directory created on first issuance per Section 14 instruction)
  and tracked via the operator IT team's existing document-
  management discipline. There is no automated counter-signature
  workflow, no attestation-expiry alerting, no automated
  Representative-list lifecycle tracking. The "basic" verdict
  reflects exactly this posture; "advanced" tooling is out of scope
  under the current platform shape (consistent
  with the supplier-relationships framework Section 7 honest-
  scope statement). Counter-party-supplied NDAs follow the
  operator IT team's contract review process and are out of scope
  for this template.
- **Customer-side questionnaire mapping**:
  - `compliance/questionnaires/caiq_v4_response_template.md` HRS
    domain — HRS-04 (Confidentiality / non-disclosure agreement)
    pre-baked answer added with the NDA template anchor; HRS-05
    (Employment-agreement security clause) noted as Operator-
    dependent with NDA cross-reference for vendor / contractor
    counter-parties.
  - `compliance/questionnaires/sig_lite_response_template.md`
    Section H (Human Resources Security) — HR Security
    confidentiality row pre-baked answer added with NDA template
    anchor; remaining H rows preserved as Operator-dependent.
- **Gap status change**: was **Operator-dependent** in the
  pre-2026-05-23 cross-walk; closed to **Implemented (basic)** by
  the 2026-05-23 twenty-fourth follow-up deliverable documented
  in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.23 Information security for use of cloud services — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** The text below says the platform's baseline
> is "single-laptop, no cloud, unless a per-tenant opt-in is on file".
> Since 2026-06-26 the platform **runs on cloud services for every
> tenant, with no opt-in**: Render (two web services, a worker and the
> managed Postgres — `render.yaml`), AWS S3 (a private backup bucket and
> the storage bucket), Clerk (all identities and sessions), Sentry
> (backend and frontend error payloads, source-map upload), GitHub
> (private source, CI, Dependabot, and the Actions runner that holds the
> backup database URL and AWS keys), Mapbox (public browser token),
> optionally PostHog, a TiTiler tile service whose host is not recorded
> in the repo, an SMTP relay if ever configured, and a Slack webhook.
> **None of these has a contract, DPA, sub-processor entry or security
> attestation recorded in `compliance/`** — `cloud_service_vendor_
> attestations.md` covers W&B and Databricks only, and until today the
> supplier register listed none of them. The register now carries rows
> for the six production suppliers (Categories 17–22) with attestation
> fields marked *not recorded — obtain*; `cloud_service_governance.md`
> §1.1 still states the no-cloud baseline and must be re-issued. The
> per-tenant opt-in mechanism below remains correct for the ML
> sub-services it was written for.


- **Control objective (paraphrased)**: Establish, manage, and review
  the information-security requirements for the acquisition, use, and
  exit from cloud services.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-22.
- **Specific anchor**: Three artefacts close this control:
  - `compliance/frameworks/cloud_service_governance.md` (v1.0,
    2026-05-22) — the platform's governance framework + policy
    document. Section 1 (purpose + scope), Section 2 (current
    cloud sub-service inventory: W&B + Managed/self-hosted MLflow
    via opt-in cfg flags `use_wandb` / `use_mlflow` /
    `wandb_project` / `mlflow_uri` — verified against actual code
    in all six training scripts), Section 3 (five governance
    principles: default off, per-tenant authorization, vendor
    attestation review within 12 months, audit-log corroboration,
    exit-clean), Section 4 (operator runbook for enablement +
    disablement), Section 5 (six vendor risk-assessment criteria),
    Section 6 (honest-scope statement), Section 7 (document control).
  - `compliance/agreements/cloud_service_opt_in_template.md` (v1.0,
    2026-05-22) — per-tenant counter-signable opt-in form (10
    sections: header, sub-service identification, vendor attestation
    references, data scope, retention, exit procedure, authorization
    signatures, effective/expiry dates, status lifecycle, audit-log
    references). The form is time-bounded (12 months default,
    renewable) and gates the cfg-flag flip.
  - `compliance/audit/cloud_service_vendor_attestations.md` (v1.0,
    2026-05-22) — vendor-attestation checklist. Pre-filled with W&B
    + Databricks Managed MLflow as worked examples (W&B attestations
    verified against https://wandb.ai/site/security on 2026-05-22 —
    SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 + HIPAA +
    GDPR + NIST 800-53 publicly stated; Databricks attestations
    require operator to obtain due-diligence package from the
    account team — not publicly enumerated). Template row provided
    for future vendors.
  - Two new audit-log event types registered in
    `tnv/audit_log.py::KNOWN_EVENT_TYPES` (extended 15 → 17):
    `cloud_service.enabled` (per-tenant enablement, severity=notice,
    details carry `cfg_flag_name`, `vendor`, `opt_in_form_reference`,
    `vendor_attestation_summary`, `effective_date`) and
    `cloud_service.disabled` (per-tenant disablement,
    severity=notice, details carry `disablement_trigger` —
    contract_terminated / attestation_expired / vendor_breach /
    tenant_request, `vendor_deletion_attestation_reference`,
    `effective_disable_date`). Retention class: life-of-platform
    per regulator-audit-trail floor (matching
    `data.destruction_certificate_issued`) — the enable/disable pair
    bounds the window during which data flowed to the vendor.
- **Honest scope — "basic" definition**: **basic** = governance
  framework + per-tenant opt-in form + vendor checklist + audit
  events. **Advanced** = automated cloud-service monitoring tooling
  (e.g., CASB integration, automated vendor-attestation expiry
  alerts, per-API-call DLP inspection on outbound traffic to the
  sub-service). The platform does not have CASB / automated monitoring
  today. Customers requesting "advanced"-level cloud-service governance are
  pointed to the framework's Section 6 (honest scope statement) and
  asked to escalate to per-tenant counsel.
- **Platform BASELINE (as of 2026-05-22; superseded)**: the May
  closure assumed no cloud surface without a per-tenant opt-in. That
  holds only for the ML sub-services (W&B / Databricks); the hosting,
  storage, identity and monitoring providers above are in use for every
  tenant since 2026-06-26 — see the correction at the top of this block.
- **Gap status change**: was **Partial** in the 2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  twelfth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.5.30 ICT readiness for business continuity — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** The BCP this control cites
> (`compliance/runbooks/business_continuity_plan.md`) defines RTO / RPO
> for a single laptop with "no server, no SaaS". For the hosted platform:
> **no RTO or RPO has been defined.** What exists: Render's daily Postgres
> backup (a 7-day window per Render's plan documentation, not verified in
> the dashboard); the weekly off-site `pg_dump` to S3
> (`.github/workflows/weekly-backup.yml`, with a failure issue and a size
> guard since #873 — it was silently dead from a period in 2026 (internal annex));
> `docs/operator/runbooks/restore-from-backup.md` (Layer 1 / Layer 2
> procedure, quarterly drill required); `docs/operator/runbooks/
> incident-response.md` (playbooks A–F). What does not: **no restore from
> a production backup has ever been drilled** (the only drill on record
> was local, pre-go-live, on a three-row seed); no point-in-time recovery;
> a single Render region with no failover; off-site dump retention
> undefined beyond an optional Glacier transition; the incident-response
> drill log is empty; no uptime SLA is promised to customers (none should
> be until the above exist). Implied, unverified figures: RPO up to 24 h
> per the Render plan, or 7 days for the S3 dump; RTO unmeasured.


- **Control objective (paraphrased)**: Plan, implement, and test the
  ICT continuity capability so that information and information-
  processing facilities remain available at agreed levels during a
  disruption.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-22.
- **Specific anchor**: `compliance/runbooks/business_continuity_plan.md`
  (v1.0, 2026-05-22) — authored BCP one-pager covering six deliverable
  classes (active flight, in-progress pipeline run, past deliverable
  artifacts, audit log, compliance docs, source code) with explicit
  **Recovery Time Objective** and **Recovery Point Objective** per
  class; laptop-loss / vendor-SDK / network-outage contingencies;
  quarterly tabletop + annual real-drill cadence per NIST SP 800-84;
  audit-log preservation referenced from the append-only contract in
  `tnv/audit_log.py`; pin-versions in `requirements.txt` as the
  frozen-state anchor. Cross-references the IR runbook
  (`compliance/runbooks/incident_response.md`) §3 C.5 (lost laptop)
  and §3 E.5 (vendor SDK breakage) — the IR runbook handles the
  breach-notification track, the BCP picks up the recovery track.
- **Honest scope — "basic" definition**: **basic** = one-pager BCP
  scoped to the platform's posture when written (single laptop, no SLA,
  operator-IT-team-owned backups for the data-class rows) — superseded
  for the hosted platform, see the correction above.
  **Advanced** = formal Business Continuity Management System under
  **ISO/IEC 22301** — documented Business Impact Analysis,
  per-business-process-layer RTOs, Emergency Response Plan, Crisis
  Communication Plan, formal management review, external testing by an
  accredited body. The BCP §8 ("Honest scope statement") makes this
  distinction explicit; customers requesting BCMS-level documentation
  are pointed there. This BCP is **not** a BCMS.
- **Gap status change**: was **Partial** in the 2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  tenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.7.4 Physical security monitoring — Operator-dependent / Provider-dependent (corrected 2026-10-16)

> **Correction 2026-10-16.** The platform no longer runs only on the
> operator's laptop. Physical security of production is **Render's and
> AWS's data centres** (Oregon for Render — inferred from the database
> host, no `region:` key in `render.yaml`; the S3 region is not recorded
> consistently anywhere in the repo), covered by those providers'
> attestations, **none of which is on file** (see A.5.23). The
> operator-side physical assets — the laptop, the drones, SD cards and
> the imagery on them before ingest — remain the operator's scope; the
> custody procedure for them exists only in the single-laptop BCP §3.


- **Control objective (paraphrased)**: Continuously monitor premises
  for unauthorised physical access.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Operator-dependent**.
- **Specific anchor (May 2026 text)**: The platform runs on the operator's Windows
  laptop; physical security is the operator IT team's scope (consistent
  with `compliance/frameworks/soc2_type_ii_scope.md` "Out of scope —
  the operator's underlying Windows laptop OS"). The platform's only
  physical asset is the laptop itself; physical premises monitoring
  is wholly the operator's responsibility. The IR runbook C.5
  (lost/stolen laptop) is the platform-side recovery procedure, not a
  monitoring control.

### A.8.8 Management of technical vulnerabilities — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16 (updated 2026-10-19).** No automated scan runs in CI; Dependabot watches only the desktop `requirements.txt` (not the production backend or the frontend); repository Dependabot alerts were enabled 2026-10-19 — see A.5.7 and A.12.6.1. The manual `pip-audit` procedure below remains the only scan.

- **Control objective (paraphrased)**: Timely identification, evaluation,
  and remediation of technical vulnerabilities in information systems,
  with assessment of the organisation's exposure to those vulnerabilities
  and appropriate action to address the associated risk.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of 2026-05-23
  (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**: `compliance/frameworks/vulnerability_management.md`
  (v1.0, 2026-05-23) — the platform's authored vulnerability-management
  framework. Seven sections: Section 1 (purpose & scope — honest
  opening: no automated CI / continuous scanning; SCA runs are operator-
  team-staffed; TI runbook §3 covers the human-feed path; this framework
  adds the tool-driven SCA path via pip-audit); Section 2 (SCA tool
  inventory — five tools: pip-audit [recommended default] / osv-scanner /
  GitHub Dependabot / Snyk Open Source / Sonatype Nexus IQ — each with
  vendor, scope, vulnerability database, cadence, output format, cost,
  and "when to pick it" guidance); Section 3 (cadence + triage — four-
  cadence table: weekly / per-PR / vendor-advisory-triggered / annual;
  five-tier CVSS v4 triage rubric: Critical 48h / High 30d / Medium 90d /
  Low quarterly / N/A suppress + rationale; six-step patching workflow
  ending in `dependency.cve_found status=remediated` audit event);
  Section 4 (`bin/tnv-sca-scan.ps1` runner interface — four flags:
  `-OutputDir` / `-EmitAuditEvent` / `-FailOnCritical` / `-EmitSBOM`);
  Section 5 (SBOM emission — CycloneDX v1.5 JSON via pip-audit; EO 14028
  cross-reference); Section 6 (suppression spec — `.sca/suppressions.yaml`
  schema with CVE ID + package + rationale + suppressed-by + dates +
  90-day expiry + status; suppression lifecycle); Section 7 (honest scope
  + document control: Basic vs Advanced dimension table).
- **Companion 2013 control covered by the same anchor** (closure
  transition):
  - **A.12.6.1 (2013) Management of technical vulnerabilities**
    (Partial → **Implemented (basic)**): same anchor. The 2013 row in
    §A.12 carries the same verdict transition; the framework document +
    runner + pip-audit pin in `requirements.txt` + `dependency.cve_found`
    audit event together close the 2013 control.
- **Code changes made**:
  - `bin/tnv-sca-scan.ps1` — new PowerShell runner (mirrors the
    `bin/tnv-*.ps1` style: walk up to platform root, locate venv python,
    verify pip-audit, run `python -m pip_audit --format json -r
    requirements.txt`, write dated JSON to `.sca/`, optional `-EmitAuditEvent`
    / `-FailOnCritical` / `-EmitSBOM` flags).
  - `requirements.txt` — `pip-audit==2.10.0` added under
    `# Vulnerability scanning` header. pip-audit 2.10.0 confirmed as
    latest stable on PyPI (released 2025-12-01); version verified via
    `pip index versions pip-audit` on operator's Python 3.13.7 / Windows
    11 environment (2026-05-23).
  - `tnv/audit_log.py::KNOWN_EVENT_TYPES` — `dependency.cve_found`
    added (19 → 20). Severity = `warning` for open findings. Details:
    `cve_id`, `package_name`, `vulnerable_version`, `fix_version`,
    `cvss_v4_score`, `severity_tier`, `osv_id`, `status`, `scan_id`.
    Audit event fires on real CVE findings only (NOT on every scan run).
    Retention class: life-of-platform per regulator-audit-trail floor.
  - `tests/test_invariants.py::test_audit_log_known_event_types_documented`
    — updated to expect 20 events; verified passing.
- **Honest scope — "basic" definition**: **basic** = documented tool
  inventory + weekly operator-run SCA + CVSS v4 triage rubric + runner
  script + SBOM flag + suppression spec + audit event. **Advanced** =
  CI-pipeline-integrated automated per-PR scan with automated triage
  and issue-tracker integration. The platform has no CI today; CI
  integration is a future roadmap item.
- **pip-audit scan result as of 2026-05-23**: Two honest blockers
  prevented a live scan against `requirements.txt` at the time of
  framework authoring. (1) pip-audit's fresh-venv installation mode
  encounters a dependency resolution conflict in the current
  `requirements.txt` (torch==2.12.0 + pandas==3.0.3 have conflicting
  transitive dependencies under pip's resolver). This is a known
  limitation of pip-audit's `--strict` / fresh-venv mode against
  requirement files with bleeding-edge pins — it does not indicate that
  any installed package has a CVE; it means pip-audit cannot construct
  an isolated venv from the file to audit. The recommended workaround
  is `pip-audit` against the INSTALLED venv (`python -m pip_audit`
  without `-r requirements.txt`) once the venv is built. (2) The
  system-wide Python environment has an SSL certificate verification
  failure against pypi.org (CERTIFICATE_VERIFY_FAILED — local issuer
  not trusted), which prevents pip-audit from querying the OSV
  vulnerability service. Both blockers are documented honestly here;
  the platform's posture is that a successful venv-mode scan with
  network access will be the first real scan artefact. The operator
  should resolve the SSL cert issue (install a trusted CA bundle or
  use `pip install --trusted-host pypi.org pip-audit`) before the first
  weekly scan run.
- **Cross-references to existing controls**:
  - `compliance/runbooks/threat_intelligence_consumption.md` §3
    (NIST NVD weekly pull + CISA KEV match against `requirements.txt`)
    — the human-feed path; the TI runbook §3 now strengthened with
    a cross-reference to `bin/tnv-sca-scan.ps1`.
  - `compliance/runbooks/incident_response.md` §E.5 (vendor SDK /
    dependency breakage) — the escalation target for Critical CVEs.
    §E.5 now strengthened: "Critical CVEs in pinned deps escalate per
    vulnerability-management framework §3B."
  - `compliance/frameworks/independent_security_review_roadmap.md` —
    the annual pen test complements the weekly SCA run; both are in
    scope for A.8.8 "Implemented (basic)".
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  nineteenth follow-up documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.8.9 Configuration management — Implemented

- **Control objective (paraphrased)**: Establish, document, implement,
  monitor, and review configurations of information systems including
  security configurations of hardware, software, services, and networks.
- **Platform mapping verdict**: **Implemented**.
- **Specific anchor**: This is a **strong area** for the platform.
  - Dependency pinning in `requirements.txt` (every Python dependency
    pinned by version).
  - Per-domain `MODEL_VERSION_REGISTRY` in
    `ml/inference/<domain>/_version.py` with the four-stage progression
    (`scaffold -> candidate -> shadow -> prod`) as the configuration
    state machine for model artifacts.
  - Architecture decision records in `docs/adr/` document every
    configuration decision.
  - The `reviewer` agent (defined in `.claude/agents/reviewer.md`)
    enforces pre-merge configuration review for every code change.
  - Working agreement #1 in `CLAUDE.md` ("Read before write") is the
    cultural anchor for inspecting existing configuration before
    changing it.

### A.8.10 Information deletion — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** The SaaS adds deletion paths the May text
> does not know: hard deletes for sites (admin), defects (with a tombstone
> for the field app), inspections, assets, contractors and organisations
> (staff only; refused while invoices or audit rows exist); Clerk
> `user.deleted` hard-deletes the user row. **Deleting a site, defect or
> organisation leaves its S3 objects in place** — the only `store.delete`
> call is a report-upload rollback. There is no purge job for the 10-year
> audit retention and no lifecycle rule on the storage bucket (only an
> optional Glacier transition on the backup bucket); weekly dumps are never
> deleted. The desktop `tnv/destroy.py` procedure below still applies to
> operator-side media.


- **Control objective (paraphrased)**: Delete information stored in
  information systems, devices, or storage media when no longer
  required.
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-22.
- **Specific anchor**: Three artefacts close this control:
  - `compliance/agreements/destruction_certificate_template.md`
    (v1.0, 2026-05-22) — fill-in template a sales engineer issues
    per destruction event. Eight sections + Annex A scope manifest:
    certificate header (issuer, recipient, DPA reference); scope of
    destruction (data categories + tenant/mission/site/date range);
    destruction methods per medium (NIST SP 800-88 Rev 1 Section 2
    Clear / Purge / Destroy + Appendix A Tables A-5 / A-7 / A-8);
    standards & frameworks (NIST SP 800-88 Rev 1, ISO/IEC 27040:2024,
    IEEE 2883-2022; per-jurisdiction destruction clocks for GDPR
    Article 17, CCPA § 1798.105 / § 1798.130, CIPSEA / 7 U.S.C. §
    2276, CIP-011-3 R2, state-breach matrix); witness + recipient
    counter-signature; retention exceptions (audit-log preserved
    beyond destruction; legal hold; statutory retention); audit-log
    reference (certificate INVALID until corresponding events
    appear); certificate lifecycle (storage, voiding).
  - `compliance/runbooks/operator_scheduled_deletion_procedure.md`
    (v1.0, 2026-05-22) — nine-step operator procedure mirroring the
    IR runbook structure: trigger → identify scope → plan retention
    exceptions → execute destruction → emit `data.destroyed` events
    → verify → issue certificate → deliver → quarterly audit-trail
    review (10% sample).
  - Two new audit-log event types registered in
    `tnv/audit_log.py::KNOWN_EVENT_TYPES` (extended 13 → 15):
    `data.destroyed` (per-artefact, severity=notice) and
    `data.destruction_certificate_issued` (per-certificate,
    severity=notice). Retention class: ≥3 years per CIP-011-3 R2
    floor for `data.destroyed`; life-of-platform per regulator-audit-
    trail floor for `data.destruction_certificate_issued` (see
    `compliance/audit_log_retention.md`).
- **Honest scope — "basic" definition**: **basic** = template +
  operator procedure + audit-log integration. The platform RECORDS
  the destruction via the append-only audit log; the operator
  EXECUTES the sanitization on the underlying media; the sales
  engineer ISSUES the certificate from the template after audit-log
  corroboration. **Advanced** = automated platform-driven destruction
  with NIST 800-88-aligned tooling baked into `tnv/` (e.g., a
  `tnv/destroy.py` module that walks the destruction-scope manifest,
  invokes per-medium sanitization commands, emits the audit events,
  and renders a pre-filled certificate). The "advanced" path requires
  per-tenant counsel review of the auto-invoked commands and is not
  in scope for the platform as mapped in May 2026 (superseded — see the correction at the head of this block) posture today.
- `compliance/audit_log_retention.md` is preserved as the
  per-record-type retention matrix anchor (3-year mission records;
  6-year BCSI access logs; 7-year detection / incident records;
  10-year audit log + classification-change events; 25-30-year solar
  warranty horizon). The
  `compliance/agreements/data_processing_addendum_template.md` §9
  (Termination) defines the destroy / return clause for end-of-tenancy
  deletion and now references the certificate template directly. The
  IR runbook §D.3 (litigation hold) correctly suspends deletion; §D.1
  (regulator records request) now cross-references the certificate
  template so destruction certificates within the requested time
  window are included in the regulator response bundle.
- **Gap status change**: was **Partial** in the 2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  eleventh follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.8.11 Data masking — Implemented (basic)

- **Control objective (paraphrased)**: Apply data masking,
  pseudonymisation, or anonymisation to sensitive data per the
  organisation's access-control policy and applicable legislation.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-22 (strengthened 2026-05-22 by EXIF ingest scrub + masking
  deep-walk gap closure).
- **Specific anchor**: `tnv/masking.py` — a single masking module
  owning the platform's entire masking surface. Wired into all four
  per-domain punchlist exporters (`tnv/methane_punchlist.py`,
  `tnv/substation_punchlist.py`, `tnv/agriculture_punchlist.py`) and
  the HTML report generator (`frontend/report.py` +
  `frontend/app.py`). Opt-in via a `[masking]` block in `site.toml`;
  default behaviour is unchanged when the block is absent.
  - **Coordinate-precision reduction**: rounds `centroid_lat` /
    `centroid_lon` (and GeoJSON geometry vertices) to a configurable
    precision in metres (e.g. 100 m). Uses the constant-degrees-per-
    metre approximation (1° lat ≈ 111,320 m; 1° lon ≈ 111,320 ×
    cos(lat) m) — no `pyproj` dependency.
  - **Identifier pseudonymisation**: replaces `tenant_id` with a
    SHA-256-prefix hash (`px-<12 hex chars>`, stable per delivery
    salt). Reviewer pseudonymisation applies to `<domain>_review.json`
    sidecar copies in the deliverable directory.
  - **Top-level metadata redaction**: replaces any listed key with
    `"<redacted>"` (e.g. `bay_id`, `bay_name` for substation BCSI /
    CEII deliverables; `field_name` for agriculture; `module_id` /
    `inverter_id` / `string_id` for solar).
  - **EXIF ingest scrub** (added 2026-05-22): `tnv/ingest_scrub.py`
    strips the 6 deny-list EXIF fields (`Author`, `Copyright`,
    `Artist`, `OwnerName`, `CameraOwnerName`, `BodySerialNumber`) plus
    `MakerNote` from raw JPEG frames at ingest time, BEFORE any
    platform extractor sees the file. Source files are never modified;
    scrubbed copies are written to a separate output directory. One
    `ingest.exif_scrubbed` audit event is emitted per file.
  - **Deep-walk of extraction_provenance** (added 2026-05-22):
    `MaskingPolicy.redact_extraction_provenance_keys` walks one level
    into the `extraction_provenance` sub-dict and redacts matching
    keys (including list-of-strings values such as `raw_paths`).
    `MaskingPolicy.redact_path_segments` applies a literal
    find-and-replace across all string-valued fields in the record
    (including nested lists) to remove operator-name path segments.
  - **Review-sidecar history pseudonymisation** (added 2026-05-22):
    `apply_to_sidecar()` (new function) pseudonymises
    `history[*].reviewer` and optionally redacts `history[*].notes`
    in addition to the active reviewer field. Wired into
    `frontend/app.py::_do_generate_report` for deliverable sidecar
    copies.
  - **Audit trail**: every export call that applies a non-noop policy
    emits a `data.masked` audit-log event (added to `KNOWN_EVENT_TYPES`
    in `tnv/audit_log.py`) with the deliverable path, policy summary,
    record count, and a witness hash of the salt (salt itself is never
    logged).
  - **Pytest invariants**: 131 tests in `tests/test_invariants.py`
    (sections I + I-ext + J — total suite: 131 tests, all passing
    in < 2 s).
- **Honest scope — what IS covered**: EXIF ingest scrub of 6
  deny-list fields; top-level + `extraction_provenance` +
  path-segment metadata redaction at export; review-sidecar history
  pseudonymisation; AND audit-log export masking of `actor` +
  `details.reviewer` + `details.notes` + path segments
  (`mask_audit_log_file()` added 2026-05-22, wired into
  `frontend/app.py::_do_generate_report`). Per-site, per-export opt-in
  via `site.toml [masking]`.
- **Honest scope — what is NOT covered**: format-preserving
  encryption (FPE); tokenisation with a key-vault (A.10 Cryptography
  territory; operator-dependent); automated masking-policy enforcement
  (masking is opt-in and cannot be enforced without an operator-side
  policy engine).
- **Gap status change**: was **Gap (planned)** in the 2026-05-22
  cross-walk; closed to **Implemented (basic)** by the 2026-05-22
  fifth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`;
  further strengthened by the 2026-05-22 eighth follow-up (EXIF
  ingest scrub + masking deep-walk + sidecar history
  pseudonymisation).

### A.8.12 Data leakage prevention — Implemented (basic)

- **Control objective (paraphrased)**: Apply measures to prevent the
  unauthorised disclosure or extraction of information.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/frameworks/data_leakage_prevention.md` (v1.0,
  2026-05-23) — the platform's authored DLP egress-channel framework.
  Seven sections: Section 1 (purpose & scope — in-scope = operator-
  side egress channels for prepared deliverables + audit-log egress;
  out-of-scope = customer-side downstream handling, operator's
  underlying Windows OS data-handling, inbound data flows, vendor-
  internal egress); Section 2 (egress-channel inventory — eight rows:
  email / SFTP / customer portal / cloud storage shared link /
  physical media / cloud sub-service uploads / API or webhook /
  regulator submission portal — each with data-sensitivity supported
  + operator-side DLP enforcement + audit trail + per-tenant DPA
  approval requirement); Section 3 (per-classification egress matrix
  — 4 sensitivity classes × 8 channels = 32 cells with Permitted /
  Restricted / Prohibited verdicts; controlling-regulation cross-
  references for each Prohibited cell — CIP-011-3 R1 for BCSI /
  CEII via email / cloud-storage-link / cloud-sub-service; CIPSEA /
  7 U.S.C. § 2276 mirror for farmer data to cloud sub-services);
  Section 4 (pre-flight egress checklist — eight items: publishability
  gate confirmed + masking policy applied + NERC CIP gate confirmed
  + egress channel approved + tenant DPA approval on file + audit log
  captured + audit-log mask applied + recipient list verified — each
  linking to a controlling artefact); Section 5 (operator-side DLP
  controls capability inventory — five capability families: email
  DLP / SFTP audit / cloud-storage tenant settings / physical media /
  API egress; documented as a capability list, NOT a vendor list);
  Section 6 (incident-response cross-references — six-row matrix
  routing DLP-violation types into IR runbook §C.1 / §C.2 / §C.3 /
  §C.4 / §C.5 / §C.6); Section 7 (honest scope statement + document
  control).
- **Two platform-internal preventative controls preserved** (pre-2026-
  05-23 anchors retained):
  - The **publishability gate** (`tnv/<domain>.py::
    _is_publishable_model_version`) refuses non-`-prod` model versions
    from being included in customer-facing deliverables; this prevents
    leakage of `scaffold` / `candidate` / `shadow` records to customers.
  - The **NERC CIP gate** in the substation domain prevents records
    with `nerc_cip_classification != "public"` from being included in
    non-BCSI deliverables.
  - The pytest invariant suite at `tests/test_invariants.py` locks
    both gates — tenant-isolation cases parametrise the rejection
    across all four domains.
- **One new audit-log event type registered**: `deliverable.egressed`
  added to `tnv/audit_log.py::KNOWN_EVENT_TYPES` (18 → 19). Severity
  = `notice`. Details carry `deliverable_path`, `channel` (one of the
  eight enumerated in DLP framework Section 2), `sensitivity_class`
  (one of: `public` / `farmer_confidential` / `BCSI` / `CEII` /
  `pseudonymised`), `recipient_id`, `masking_policy_summary` (witness),
  `egress_timestamp_utc`, `pre_flight_checklist_completed` (bool).
  Operator-emitted (not auto-emitted by the platform). Retention
  class: life-of-platform per regulator-audit-trail floor. The test
  at `tests/test_invariants.py::test_audit_log_known_event_types_documented`
  is updated to expect 19.
- **Honest scope — "basic" definition**: **basic** = documented
  egress-channel inventory + per-classification × channel matrix +
  pre-flight checklist + audit event + IR cross-references. The
  platform PREPARES the deliverable (publishability gate + NERC CIP
  gate + masking + audit log); the OPERATOR EXECUTES the egress
  through the operator IT team's channel-specific controls.
  **Advanced** = platform-internal egress wrapper (operator runs
  `tnv send <deliverable> --channel email --recipient <id>` instead
  of using their own tooling, with platform-side enforcement of the
  matrix and automatic emission of the audit event); not on the
  roadmap.
- **Cross-references to existing controls**:
  - `compliance/runbooks/incident_response.md` §C.1 (BCSI) / §C.2
    (CEII) / §C.3 (farmer data) — preventative-control notes
    strengthened to cross-reference the new DLP framework as the
    controlling preventative artefact for egress incidents.
  - `compliance/frameworks/access_control_policy.md` §2 (Tenant row)
    + §3.6 (secrets-manager-of-record list) — per-tenant authorised-
    recipient list + secrets-manager scope for egress credentials.
  - `compliance/frameworks/cloud_service_governance.md` Section 2 row
    — cloud sub-service egress is row 6 in the DLP framework's
    Section 2; cross-references bidirectionally.
  - `compliance/agreements/data_processing_addendum_template.md` §11
    ("DLP and egress channels") — per-tenant fill-in for approved
    channels, sensitivity-class default, recipient list, audit-log
    access; added by this framework.
  - `compliance/audit/per_tenant_trigger_surface.md` §4 (per-state
    pseudonymisation safe-harbour analysis) — controls the
    Pseudonymised sensitivity-class row in the DLP framework's
    Section 3 matrix.
  - `compliance/runbooks/threat_intelligence_consumption.md` §4
    (escalation matrix) — vendor-breach bulletins affecting an
    enumerated egress channel trigger a fresh review of the DLP
    framework per §6.4.
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  eighteenth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

### A.8.16 Monitoring activities — Implemented (basic)

- **Control objective (paraphrased)**: Monitor networks, systems, and
  applications for anomalous behaviour and take appropriate action to
  evaluate potential information-security incidents.
- **Platform mapping verdict**: **Implemented (basic)** as of
  2026-05-23 (was **Gap** in the pre-2026-05-23 cross-walk — the LAST
  Gap in the A.8 Technological theme; this closure brings the theme to
  **zero Gap AND zero Partial (as of 2026-05-23; no longer holds after the 2026-10-16 re-map) controls** as of 2026-05-23).
- **Specific anchor**: Two artefacts together close this control:
  - `tnv/audit_log.py` — a structured JSONL audit logger that
    captures every pipeline event to `<site_dir>/analysis/audit_log.jsonl`.
    Every `tnv/<domain>.py::run()` call emits `pipeline.run_started`,
    `pipeline.run_completed` (or `pipeline.run_failed`),
    `extraction.quality_gate_fired` (when blocking quality flags
    fire), `detection.emitted` (count + model_versions per run),
    `publishability.gate_fired` (severity=warning), and
    `deliverable.written` (per output file). The review UI wires
    `review.state_changed` via
    `frontend/review_data.update_review_state`. Substation-specific:
    `nerc_cip.classification_change` (severity=critical). Agriculture-
    specific: `data_classification.default_applied`. The event
    registry has **21** compliance-approved dotted event types in
    `KNOWN_EVENT_TYPES` as of 2026-05-23. The append-only, atomic-
    per-line, flush-on-write contract is locked by pytest invariants
    in `tests/test_invariants.py` (140 total tests).
  - `compliance/frameworks/monitoring_activities.md` (v1.0, 2026-05-23)
    — the platform's authored Monitoring Activities Operator
    Capability Framework. Seven sections: Section 1 (purpose & scope
    — honest opening that the platform EMITS structured events but
    does NOT operate a SIEM); Section 2 (21-row event-class severity
    + routing matrix — one row per `KNOWN_EVENT_TYPES` member with
    severity tier + default routing + escalation target + retention
    class); Section 3 (operator-side ingestion procedure —
    file-tailing agent path: Filebeat / Fluent Bit / Vector / Datadog
    Agent / Splunk Universal Forwarder / Microsoft Monitoring Agent /
    Wazuh agent + per-event parsing + tenant scoping + alert routing
    + retention alignment); Section 4 (seven-row acceptable
    monitoring-tool inventory — Splunk Enterprise/Cloud / Datadog /
    Microsoft Sentinel / Elastic Stack / Grafana Loki / Wazuh / Sumo
    Logic with verified compliance attestations as of 2026-05-23);
    Section 5 (six-rule alert-rule starter library — NERC CIP
    classification change (Critical, 1h CIP-008-6 clock) / Critical
    CVE in pinned dep (Critical, 24h-48h) / Rejected detection in
    deliverable (Warning) / BCSI/CEII via Prohibited channel
    (Critical, immediate) / Pipeline failure during P1/P2 window
    (High) / Cloud sub-service enabled without DPA (Critical,
    immediate)); Section 6 (operator monitoring cadence — real-time /
    daily / weekly / quarterly / annual); Section 7 (honest scope
    statement + document control + A.8 Technological theme zero-Gap-
    zero-Partial milestone (2026-05-23; superseded 2026-10-16)). Operator tool: `bin/tnv-audit-tail.ps1`
    tails the JSONL file with optional `-EventType` filter.
- **Honest scope — "basic" definition**: **basic** = documented
  event-class routing matrix (21 rows; one per `KNOWN_EVENT_TYPES`
  member) + ingestion procedure + acceptable monitoring-tool inventory
  + alert-rule starter library + operator cadence + retention
  alignment. **Advanced** = a platform-internal SIEM adapter module
  (`tnv/monitoring/splunk.py`, `tnv/monitoring/datadog.py`,
  `tnv/monitoring/sentinel.py`, etc.) emitting each audit event
  directly to a configured backend via the vendor's SDK in addition
  to the local JSONL file. The "advanced" path requires the platform
  to take on SIEM-adapter surface area that is currently outside
  scope; TODO build item, not on the roadmap. This mirrors the
  honest-scope posture of the access-control policy §3.6
  secrets-manager-of-record (SDK adapter is a TODO; the policy
  documents the operator's choice; the platform's commitment is
  documentation-grade today).
- **What IS covered**: structured event capture per site, per
  tenant, per domain. Every pipeline run, quality decision,
  publishability gate, deliverable write, review-state change, NERC
  CIP classification change, cloud sub-service enablement /
  disablement, external-review finding remediation, CVE finding,
  deliverable egress, and change merge is recorded (21 event types).
  Incident-timeline reconstruction from the log is documented in
  `compliance/runbooks/incident_response.md` §2.1.
- **What is NOT covered**: no platform-internal SIEM, no
  platform-internal real-time alerting, no platform-internal
  anomaly detection on volume / latency / classification drift, no
  platform-internal cross-site log aggregation. The JSONL file is
  per-site and per-operator-laptop. The OPERATOR IT TEAM's chosen
  monitoring backend (per the framework Section 4 inventory: Splunk
  / Datadog / Sentinel / Elastic / Loki / Wazuh / Sumo Logic)
  ingests the JSONL via a documented file-tailing agent path
  (framework Section 3), routes alerts per the documented matrix
  (framework Section 2), and retains per the documented schedule
  (framework Section 6). Centralised log aggregation tooling is the
  operator-side responsibility per the SOC 2 "Known gaps" §4 row,
  which is now refreshed to point to this framework.
- **Cross-references to existing controls**:
  - `compliance/frameworks/data_leakage_prevention.md` — sibling
    framework; the monitoring framework mirrors its 7-section
    authoring shape and table style; cross-references the DLP §6
    matrix for the `deliverable.egressed` alert rule (Section 5
    rule #4).
  - `compliance/frameworks/access_control_policy.md` §5.2 — the
    quarterly access review cadence the monitoring framework's
    §6.4 quarterly review aligns with; §3.6 (secrets-manager-of-
    record list pattern the monitoring framework's Section 4
    follows).
  - `compliance/frameworks/cloud_service_governance.md` — the
    vendor-attestation pattern the monitoring framework's Section 4
    follows; §4.2 disablement procedure — escalation target for
    alert rule #6.
  - `compliance/audit_log_retention.md` — the per-event retention
    class anchor for the framework's Section 2 routing matrix;
    extended with a cross-reference at the top to the new
    framework.
  - `compliance/runbooks/incident_response.md` §C.1 / §C.2 / §C.6 /
    §E.5 — the IR runbook sections the alert rules route into;
    §2 carries a one-line cross-reference at the top to the new
    framework's §5 alert-rule library.
  - `compliance/runbooks/threat_intelligence_consumption.md` §3 —
    the human-feed monitoring path; this framework documents the
    machine-event monitoring path; cross-reference, no duplication.
  - `compliance/frameworks/vulnerability_management.md` §3B —
    Critical 48h fix window; alert rule #2 escalation target.
  - `compliance/frameworks/independent_security_review_roadmap.md`
    §5 — P1/P2/P3 severity tiers; `external_review.finding_remediated`
    routing per `details.severity_tier`.
- **No new code, no new audit events**: this control closure is
  documentation-only. The framework documents how to monitor the
  EXISTING 21 events; it does NOT register a 22nd `KNOWN_EVENT_TYPES`
  member; does not require any code change; does not introduce any
  new vendor-attestation verification beyond what cloud-service
  governance (twelfth follow-up) + access-control policy §3.6
  (sixteenth follow-up) + §6.5 (seventeenth follow-up) already
  locked in for the Section 4 vendor-row pattern.
- **Gap status change**: was **Gap** in the pre-2026-05-23
  cross-walk (the LAST Gap in the A.8 Technological theme); closed
  to **Implemented (basic)** by the 2026-05-23 twenty-first
  follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. With
  this closure, **the A.8 Technological theme has ZERO Gap AND
  ZERO Partial controls** — every mapped control is now either
  Implemented, legitimately Operator-dependent, or N/A. This is the
  first ISO/IEC 27001:2022 theme to reach this milestone on the
  platform.

### A.8.23 Web filtering — N/A

- **Control objective (paraphrased)**: Manage access to external
  websites to reduce exposure to malicious content.
- **Platform mapping verdict**: **N/A**.
- **Specific anchor**: The platform has **no outbound web-browsing
  surface**. The `tnv/*` modules do not browse the web; the inference
  pipeline consumes raw imagery from local storage. (Corrected
  2026-10-16: the hosted customer web app and API are *served* by the
  platform — that is A.14.1.2's scope, not web filtering.) The
  operator's laptop browser is operator-IT-team scope. There is nothing
  on the platform side for this control to attach to.

### A.8.28 Secure coding — Implemented

- **Control objective (paraphrased)**: Apply secure coding principles
  to software development.
- **Platform mapping verdict**: **Implemented**.
- **Specific anchor**: This is a **strong area** for the platform.
  - The `reviewer` agent (`.claude/agents/reviewer.md`) performs
    pre-merge security and correctness review on every code change;
    working agreement #7 ("Run `reviewer` before declaring work done.
    Critical findings block") is the enforcement anchor.
  - The pytest invariant suite at `tests/test_invariants.py` (101
    tests) locks: tenant isolation across all four domains, schema
    lock on every detection record, publishability gate, path
    resolution, atomic-write contract on the review-state sidecar.
  - The `cv-ml` agent persona enforces hard rules at the dataclass
    boundary: "no PLACEHOLDER fallback values"; working agreement #2
    ("Tenant isolation is non-negotiable") is enforced at the schema
    level rather than via runtime checks.
  - Per-domain ADRs under `docs/adr/` document every secure-coding
    decision (e.g. atomic-write rationale; HMAC-signed audit-log
    rationale).

### A.8.32 Change management — Partial (corrected 2026-10-16; was Implemented (basic))

> **Correction 2026-10-16.** Part of what the May text calls "advanced"
> and "permanently out of scope" now exists: an automated deployment
> pipeline (`autoDeploy: true` on all three Render services on push to
> `main`), a fail-loud pre-deploy migration gate (`scripts/migrate.py`),
> `/version` with `built_commit` on backend and frontend to verify what is
> live, CI checks required by branch protection, and a migration-drift
> guard in CI. Hardened 2026-10-19: protection enforced for admins, force-push and
> deletion blocked, seven required checks. What is still missing:
> **required pull-request reviews (deliberately off with one maintainer)
> and a staging environment (none).** Rollback is documented: Render's
> "Rollback to this deploy" in `docs/operator/runbooks/incident-response.md`
> (playbook A), never drilled.


Note: A.8.32 has TWO 2013 predecessors (A.12.1.2 "Change management"
under Operations security; A.14.2.2 "System change control
procedures" under System acquisition, development and maintenance)
that both merge into the single 2022 A.8.32. Additional 2013 controls
that consolidate into A.8.32 per the §2.3 cross-walk: A.14.2.3
(Technical review after operating-platform changes) and A.14.2.4
(Restrictions on changes to software packages). It is broken out here
because the 2026-05-23 twentieth follow-up authored a dedicated
change-management procedure (`compliance/runbooks/change_management_procedure.md`)
that closes A.8.32 from **Partial** to **Implemented (basic)** across
BOTH the 2013 and 2022 revisions — the same closure trail applies to
all four 2013 predecessors (A.12.1.2 + A.14.2.2 + A.14.2.3 + A.14.2.4).

- **Control objective (paraphrased)**: Changes to information
  processing facilities and information systems are subject to change-
  management procedures (proposing, reviewing, approving, executing,
  rolling back).
- **Platform mapping verdict (May 2026 — superseded; see the heading and correction above)**: **Implemented (basic)** as of
  2026-05-23 (was **Partial** in the pre-2026-05-23 cross-walk).
- **Specific anchor**:
  `compliance/runbooks/change_management_procedure.md` (v1.0,
  2026-05-23) — the platform's authored change-management procedure.
  Eight sections: Section 1 (purpose & scope — in-scope = first-party
  source + pinned deps + model versions + compliance docs + audit-log
  event registry + ADRs + vendor sub-service opt-ins; out-of-scope =
  operator Windows OS + per-tenant `site.toml` + customer downstream
  + vendor-internal change-mgmt + counsel-led DPA clause changes;
  honest opening on NO formal ticketing / NO CAB / NO release-train
  cadence / NO automated deployment); Section 2 (twelve change
  categories: source code / pinned dep / model version / compliance
  doc / audit-log event / ADR / vendor sub-service opt-in / vendor
  sub-service disable / pen-test remediation / emergency-IR-triggered
  / masking-policy update / per-tenant config — each with locus +
  risk default + approval default + audit anchor); Section 3 (four-
  tier risk classification rubric: Routine / Standard / High-risk /
  Critical-Emergency — with examples and approval flows); Section 4
  (13-step standard change workflow — the trunk path: identify need
  → branch → make changes → reviewer-agent pre-check → pytest →
  ADR-if-architectural → open PR → reviewer-agent review → approval
  per matrix → merge → emit `change.merged` → post-merge follow-up
  → rollback-if-needed); Section 5 (approval matrix per risk tier);
  Section 6 (per-category execution detail in twelve sub-sections —
  cross-references to vulnerability-management framework §3C / cloud-
  service-governance §4 / pen-test roadmap §5 / IR runbook §E.5 + §C.6
  / access-control policy §6.5 break-glass / postmortem template);
  Section 7 (rollback procedures per category — git revert / dep
  restore / model demotion / append-only correction / schema-version
  increment for audit-log event removal); Section 8 (honest scope
  statement + document control).
- **Companion 2013 controls covered by the same anchor** (closure
  transition):
  - **A.12.1.2 (2013) Change management** (Partial → **Implemented
    (basic)**): same anchor. Section 1 row in §A.12 carries the same
    verdict transition.
  - **A.14.2.2 (2013) System change control procedures** (Partial →
    **Implemented (basic)**): same anchor. Section 1 row in §A.14.2
    carries the same verdict transition.
  - **A.14.2.3 (2013) Technical review of applications after
    operating-platform changes** (Implemented → Implemented (basic)):
    same anchor §6 cross-references pytest invariant suite
    (`tests/test_invariants.py` — 140 tests) as the regression
    catch; the prior verdict (Implemented) is preserved because the
    technical review was already in place, but the procedure now
    formalises the surrounding workflow.
  - **A.14.2.4 (2013) Restrictions on changes to software packages**
    (Partial → Implemented (basic)): same anchor §6.2 cross-references
    `compliance/frameworks/vulnerability_management.md` §3C as the
    dep-bump workflow.
- **One new code change**: `change.merged` added to
  `tnv/audit_log.py::KNOWN_EVENT_TYPES` (20 → 21). Severity =
  `notice`. **Operator-emitted, NOT auto-emitted** (the platform has
  no post-commit hook today; future TODO build item). Details payload
  carries `commit_sha`, `pr_number` (nullable for local-only repos),
  `change_category` (one of the twelve documented categories),
  `risk_tier` (one of: routine / standard / high_risk /
  critical_emergency / per_tenant), `approval_actors` (list — at
  minimum the reviewer-agent + the operator's `$env:USERNAME`-derived
  actor), `adr_reference` (nullable), `audit_doc_follow_up_section`
  (nullable), `rollback` (bool), `prior_commit_sha` (nullable; set
  when `rollback=True`). Retention class: life-of-platform per
  regulator-audit-trail floor (matching `external_review.finding_remediated`
  / `cloud_service.enabled` / `cloud_service.disabled` /
  `dependency.cve_found`). The test at
  `tests/test_invariants.py::test_audit_log_known_event_types_documented`
  is updated to expect 21.
- **Honest scope — "basic" definition**: **basic** = documented
  procedure with risk classification + approval matrix + category-
  specific paths + rollback procedures + new `change.merged` audit
  event. **Advanced** = formal ticketing system + CAB + release-
  train cadence + automated deployment pipeline + per-environment
  promotion gates — **permanently out of scope** under the current
  platform as mapped in May 2026 (superseded — see the correction at the head of this block) shape. The ceiling is permanently "basic"
  unless the platform owner adopts ticketing. The procedure §8.1
  makes this permanent ceiling explicit.
- **Cross-references to existing controls**:
  - `compliance/frameworks/vulnerability_management.md` §3C — the
    patch workflow IS the change-management procedure for category 2
    (pinned dependency).
  - `compliance/frameworks/cloud_service_governance.md` §4 — the
    opt-in / disable IS the change procedure for categories 7 and 8
    (vendor sub-service opt-in / disable).
  - `compliance/frameworks/independent_security_review_roadmap.md`
    §5 — the findings-management procedure IS the change procedure
    for category 9 (pen-test remediation).
  - `compliance/frameworks/access_control_policy.md` §6.5 — the
    break-glass procedure for category 10 (Emergency / IR-triggered).
  - `compliance/runbooks/incident_response.md` §E.5 — vendor-SDK
    breakage; IR-triggered changes. §E.5 carries a one-line back-
    reference at the top: "Emergency-triggered changes follow the
    break-glass path in `compliance/runbooks/change_management_procedure.md`
    §6 Emergency category."
  - `compliance/runbooks/business_continuity_plan.md` — laptop-loss
    is an environment-level change; the BCP picks up the recovery
    track, the change-management procedure picks up any code or
    config change required to rebuild the laptop's tooling.
  - `compliance/runbooks/postmortem_template.md` — emergency-
    triggered changes require a postmortem within 5 business days.
    The template carries a cross-reference noting this.
  - `.claude/agents/reviewer.md` — the reviewer-agent pre-merge
    rubric; the heart of the approval matrix.
  - `tests/test_invariants.py` — the 140-test invariant suite; the
    regression catch.
  - `docs/adr/` — the ADR directory; ADRs are the architectural-
    decision record.
- **Gap status change**: was **Partial** in the pre-2026-05-23
  cross-walk; closed to **Implemented (basic)** by the 2026-05-23
  twentieth follow-up deliverable documented in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`.

## 2.5 Themes the platform is strongest in, and themes with the largest gaps

> **2026-10-16.** The narrative below was written on 2026-05-23 for the
> single-laptop tool. Its "zero Partial / zero Gap" statements no longer
> hold: after the SaaS re-map the A.5 and A.8 themes carry Partial on the
> controls listed in §2.2, and the theme counts are withdrawn pending a
> re-count. Read the corrected rows, not this summary, when answering a
> questionnaire.

**Strongest in: Technological theme (A.8).** Two of the 11 new
controls in this theme — A.8.9 Configuration management and A.8.28
Secure coding — are **Implemented** with specific code anchors
(`MODEL_VERSION_REGISTRY` stage gate; pytest invariant suite at 101
tests; `reviewer` agent at PR-merge; per-promotion ADRs under
`docs/adr/`). A.8.12 Data leakage prevention was further closed from
**Partial** to **Implemented (basic)** on 2026-05-23 by the eighteenth
follow-up via the authored DLP egress-channel framework at
`compliance/frameworks/data_leakage_prevention.md` (eight-row egress-
channel inventory + 4 × 8 per-classification × channel matrix +
eight-item pre-flight checklist + new `deliverable.egressed` audit
event + IR runbook §C.1 / §C.2 / §C.3 / §C.4 / §C.5 / §C.6 cross-
references); the platform-internal publishability gate + NERC CIP
gate + masking + audit log remain the platform-side preventative
anchors, supplemented by the framework's operator-side egress channel
discipline. The Organizational theme (A.5) is the
platform's second-strongest area, mainly because the
`compliance/` directory itself sits in this theme — policies,
agreements, jurisdictions, frameworks, audit-log retention, incident-
response runbook, and questionnaire templates all collectively
anchor a large fraction of A.5 controls.

**Technological theme (A.8) — zero Gap AND zero Partial (as of 2026-05-23; no longer holds after the 2026-10-16 re-map) as of
2026-05-23.** This is the **first ISO/IEC 27001:2022 theme** on the
platform to reach this milestone. The trail of closures across the
2026-05-22 → 2026-05-23 follow-up cycle: A.8.11 Data masking (Gap →
Implemented basic, fifth + eighth follow-ups, `tnv/masking.py` + EXIF
ingest scrub); A.8.12 Data leakage prevention (Partial → Implemented
basic, eighteenth follow-up, `compliance/frameworks/data_leakage_prevention.md`);
A.8.32 Change management (Partial → Implemented basic, twentieth
follow-up, `compliance/runbooks/change_management_procedure.md`);
A.8.16 Monitoring activities (Gap → Implemented basic, twenty-first
follow-up, `compliance/frameworks/monitoring_activities.md` — THIS
update). Every mapped Technological control is now either Implemented
(17 controls), legitimately Operator-dependent (5 controls), or N/A
(2 controls). **Organizational theme (A.5) — supplier-relationships cluster closed
2026-05-23.** The 2026-05-23 twenty-second follow-up closed the
A.5.19 / A.5.20 / A.5.21 / A.5.22 cluster (Supplier relationships)
from **Partial** to **Implemented (basic)** via the authored unified
framework `compliance/frameworks/supplier_relationships.md`. The
framework's 15-category Section 2 master table is the navigation hub
cross-referencing per-category inventories already documented in
sibling frameworks (cloud sub-services / secrets managers / PAM
tools / SCA / monitoring / cloud storage / pen-test / Python deps);
three newly-documented categories (drone hardware + SDK; camera +
thermal sensor hardware; photogrammetry software) carry the NDAA
Section 1709 sensitivity flag for DJI / Autel and the OFAC-screening
sensitivity flag for Agisoft Metashape. The supplier register at
`compliance/audit/supplier_register.md` (NEW) and the per-tenant sub-
processor list template at `compliance/agreements/sub_processor_list_template.md`
(NEW) are the companion artefacts. No new audit-log event types
(the existing 21 `KNOWN_EVENT_TYPES` cover the lifecycle).

**Organizational theme (A.5) — A.5.37 Documented operating procedures
closed 2026-05-23 twenty-seventh follow-up.** The 2026-05-23
twenty-seventh follow-up closed **A.5.37 (Documented operating
procedures)** from implicit `Operator-dependent` (runbooks
individually discoverable via the `compliance/runbooks/` directory
but not indexed) to **Implemented (basic)** via the new runbook index
at `compliance/runbooks/README.md`. The index is a navigation hub
documenting a 7-runbook inventory + an 8-cadence calendar + a
5-placeholder-file gap list; substance remains in each authored
runbook. The companion 2013 predecessor (A.12.1.1, same control name)
closes via the same anchor; a new row was added in Section 1 §A.12
to make the verdict explicit. With this closure the A.5
Organizational theme stands at **22 Implemented / 0 Partial / 6
Operator-dependent / 0 Gap of 28 mapped**; the zero-Partial-zero-Gap
milestone established by the twenty-third follow-up holds. No new
audit-log event types (the existing 21 `KNOWN_EVENT_TYPES` cover the
runbook-index surface — the index references existing runbooks and
their existing event-emission patterns).

**Organizational theme (A.5) — A.5.36 verdict refreshed from
Implemented to Implemented (basic) on 2026-05-23 twenty-sixth
follow-up.** The 2026-05-23 twenty-sixth follow-up authored a
unified quarterly self-assessment runbook at
`compliance/runbooks/quarterly_self_assessment.md` that refreshes
**A.5.36 (Compliance with policies, rules and standards)** from
**Implemented** (without "basic" qualifier) to **Implemented
(basic)** — the runbook consolidates **8 quarterly cadences**
previously scattered across `compliance/frameworks/access_control_policy.md`
§5.2 + `compliance/frameworks/supplier_relationships.md` §4.2 +
`compliance/runbooks/threat_intelligence_consumption.md` §3.5 +
`compliance/frameworks/data_leakage_prevention.md` §2 + §4.3 +
`compliance/frameworks/monitoring_activities.md` §6.4 +
`compliance/frameworks/vulnerability_management.md` §3 +
`compliance/runbooks/incident_response.md` §5 +
`compliance/runbooks/business_continuity_plan.md` §7 into a single
procedure: a 4-quarter cadence calendar (Q1 / Q2 / Q3 / Q4 with
deadlines on the 15th of the month following quarter-end; Q4
doubles as the annual-cycle handoff with Platform owner co-lead);
a unified 8-category checklist (~30 line items); a new
`compliance/audit/quarterly/<YYYY>-Q<N>/` evidence-collection
directory convention; a sign-off document pattern; and a 5-stage
operator workflow. The companion 2013 predecessors (A.18.2.2 +
A.18.2.3) close via the same anchor with the same verdict refresh.
The refresh is a **qualifier addition** (the control was already
"Implemented" via the annual regulatory threshold audit + per-domain
publishability gates) rather than a verdict shift; the A.5
Organizational theme count remains at **21 Implemented / 0 Partial /
6 Operator-dependent / 0 Gap of 27 mapped** (A.5.36 was already in
the Implemented column; the qualifier change does NOT change the
count). No new audit-log event types (the existing 21
`KNOWN_EVENT_TYPES` cover the review surface).

**Organizational theme (A.5) — RACI matrix closes A.5.2 + A.5.4
on 2026-05-23 twenty-fifth follow-up.** The 2026-05-23 twenty-fifth
follow-up authored a unified RACI matrix at
`compliance/frameworks/raci_matrix.md` that closes **two ISO/IEC
27001:2022 controls at once** — **A.5.2 (Information security roles
and responsibilities)** and **A.5.4 (Management responsibilities)**
— from **Partial** to **Implemented (basic)** in a single anchor
("the twofer" recommended in the twenty-fourth follow-up's
"Highest-leverage remaining compliance gap" section). The matrix
documents **19 roles total** (6 platform-internal from access-control
policy §2 + 4 governance + 9 agent personas from `.claude/agents/`),
a **32-activity catalog** grouped across 6 activity-classes, **6
RACI sub-matrices** (one per activity-class), the **seven A.5.4
management-responsibilities commitments** (Section 5), per-role
detail with **3 key roles flagged for documented succession plans**
(Platform owner + Operator IT lead + Counsel — Section 6.4), and an
honest scope statement on small-team role-collapse (Section 7.2).
The companion 2013 predecessors (A.6.1.1 + A.7.2.1) close via the
same anchor. With this closure the A.5 Organizational theme stands
at **21 Implemented / 0 Partial / 6 Operator-dependent / 0 Gap of
27 mapped**; the zero-Partial-zero-Gap milestone (2026-05-23; superseded 2026-10-16) established by the
twenty-third follow-up holds. No new audit-log event types (the
existing 21 `KNOWN_EVENT_TYPES` cover the activity surface).

**Succession-plans framework strengthening (added 2026-05-23
twenty-ninth follow-up).** The authored succession-plans framework
at `compliance/frameworks/succession_plans.md` (v1.0, 2026-05-23)
strengthens (does NOT close anew) the existing A.5.2 + A.5.4 + 2013
A.6.1.1 + A.7.2.1 anchors documented above by adding the per-key-role
substance (three per-role profiles per RACI matrix §6.4 — Platform
owner / Operator IT lead / Counsel — each with six required
elements: definition / qualifications / trigger events / designation
pattern / notification chain / transition window; universal 8-step
succession-event procedure; per-deployment fill-in template).
**A.5 theme count UNCHANGED**: the succession framework is a refresh
of existing A.5 anchors, not a new control closure. The
zero-Partial-zero-Gap milestone (2026-05-23; superseded 2026-10-16) holds.

**People theme (A.6) — zero Partial AND zero Gap (as of 2026-05-23; no longer holds after the 2026-10-16 re-map) as of
2026-05-23 twenty-fourth follow-up.** The 2026-05-23 twenty-fourth
follow-up closed **A.6.6 Confidentiality or non-disclosure
agreements** from **Operator-dependent** to **Implemented (basic)**
via the new authored mutual NDA template at
`compliance/agreements/non_disclosure_agreement_template.md`. A.6.6
is the **ONLY Annex A control that crossed themes** in the 2022
restructure (Communications 2013 A.13.2.4 → People 2022 A.6.6) per
the §2.3 cross-walk; the platform-side anchor closes both the 2013
and 2022 versions in one document. With this closure the A.6 People
theme stands at **1 Implemented / 0 Partial / 0 Operator-dependent /
0 Gap of 1 mapped** — joining the A.8 Technological theme (closed
2026-05-23 twenty-first follow-up) and the A.5 Organizational theme
(closed 2026-05-23 twenty-third follow-up) as the **third ISO/IEC
27001:2022 theme** on the platform to reach the zero-Partial-zero-
Gap milestone (within the cross-walk-mapped subset). A.7 Physical
is Operator-dependent + provider-dependent (production in Render / AWS
data centres since 2026-06-26, operator premises for the field assets;
corrected 2026-10-16); its cross-walk-mapped subset is one control. **Organizational theme (A.5) — zero Partial AND zero Gap (as of 2026-05-23; no longer holds after the 2026-10-16 re-map) as of
2026-05-23 twenty-third follow-up.** The 2026-05-23 twenty-third
follow-up closed **A.5.34 Privacy and protection of PII** from
**Partial** to **Implemented (basic)** via the new authored
framework `compliance/frameworks/privacy_pii_protection.md`. The
framework's seven sections (purpose & scope + 9-class PII inventory
master table + per-class lifecycle + 4-jurisdiction privacy regime
mapping + 7-row DSR-handling role table + privacy-by-design anchor
inventory + honest scope statement) consolidate the previously-
scattered per-domain privacy / PII / data-classification controls
(compliance agent hard rule + substation BCSI default + agriculture
farmer-confidential default + masking module + ingest scrub +
per-tenant trigger-surface audit + state breach matrix + DPA + DLP
matrix + scheduled-deletion runbook + destruction certificate +
sub-processor list template) into one unified navigation hub. The
companion 2013 control A.18.1.4 closes via the same anchor. With
this closure the A.5 Organizational theme stands at **19
Implemented / 0 Partial / 6 Operator-dependent / 0 Gap of 25
mapped** — joining the A.8 Technological theme (closed 2026-05-23
twenty-first follow-up) as the second ISO/IEC 27001:2022 theme on
the platform to reach the zero-Partial-zero-Gap milestone (2026-05-23; superseded 2026-10-16) (within
the cross-walk-mapped subset). **Second largest gap area: Organizational theme** —
A.5.23 Cloud-service governance was closed to **Implemented (basic)**
on 2026-05-22 by the twelfth follow-up (see the A.5.23 row in §2.4); A.5.7 Threat
intelligence was closed to **Implemented (basic)** on 2026-05-22 by
the thirteenth follow-up via the authored threat-intel consumption
runbook at `compliance/runbooks/threat_intelligence_consumption.md`;
and the entire access-control cluster (A.5.15 + A.5.16 + A.5.18 with
companion partial closures on A.5.17 + A.8.2; A.8.3 + A.8.5 unchanged)
was closed by the fourteenth follow-up via the authored access-control
policy at `compliance/frameworks/access_control_policy.md`. The
"basic" verdict on A.5.15 reflects exactly the platform's posture: a
documented 6-role taxonomy + identity sources + authorisation gates
(with tenant isolation as the primary control, 24 pytest cases) +
provisioning / quarterly review / revocation procedure + honest
separation-of-duties statement. (Corrected 2026-10-16: that policy
predates the SaaS. The platform now has Clerk-based sign-in for
customers, staff and pilots and a 4-role model with a staff flag; MFA
policy is a Clerk setting not recorded in the repo; there is still no
platform-internal PAM brokering, and A.5.15 is Partial until the policy
is re-issued.) **A.5.17 (Authentication information)** was further closed
from Partial to Implemented (basic) on 2026-05-22 by the sixteenth
follow-up — the access-control policy was extended with a documented
secrets-manager-of-record list (§3.6: Windows DPAPI / Azure Key
Vault / AWS Secrets Manager / HashiCorp Vault / 1Password Business /
Bitwarden Business with verified attestations); the platform-side
SDK adapter consuming from the chosen secrets manager remains a TODO
build item (honest-scope statement preserved). **A.8.2 (Privileged
access rights)** was further closed from Partial to Implemented
(basic) on 2026-05-23 by the seventeenth follow-up — the
access-control policy was extended with a documented PAM-brokering
posture (§6.5: eight-row privileged-operations inventory + seven-step
JIT access pattern + five-step break-glass procedure + seven-row
acceptable PAM tooling list — CyberArk PAM / BeyondTrust Privileged
Remote Access / Microsoft Entra PIM / HashiCorp Boundary / Teleport
/ AWS IAM Identity Center + Session Manager / Azure AD PIM — with
verified attestations as of 2026-05-23); the platform-internal
PAM-broker integration via SDK remains a TODO build item
(honest-scope statement preserved — the operator IT team owns the
PAM choice + JIT workflow + break-glass procedure; the platform
consumes PAM-broker audit-event references where possible).

**Honest note**: this cross-walk is a **paper exercise**. Achieving
formal ISO/IEC 27001:2022 certification still requires a real ISMS
scope statement, a documented risk assessment under the 2022 standard,
a Statement of Applicability (SoA) listing every Annex A control and
the platform's verdict for each, an internal-audit programme, and a
management-review cadence — **none of which exist on the platform
today**. This is consistent with the SOC 2 scoping document's stance
("the platform does **not** have a SOC 2 Type II audit in hand" — and
ISO 27001 is in the same posture). What this cross-walk does
accomplish: a tenant auditor reviewing either the 2013 or the 2022
revision can navigate from a control number in their own questionnaire
to the platform's specific anchor (file path, function, agent, or
working agreement) in one step.

## Cross-references (Section 2)

- `compliance/audit_log_retention.md` — anchor for A.8.10 (Information
  deletion) and A.8.15 (Logging, renumbered from 2013 A.12.4).
- `compliance/runbooks/incident_response.md` — anchor for the 2022
  A.5.24-A.5.28 incident-management family (renumbered from 2013 A.16).
- `compliance/frameworks/soc2_type_ii_scope.md` — sister scoping
  document for SOC 2; CC4 / Known-gaps §4 (monitoring) and §3
  (incident response) align with A.8.16 and A.5.24 in this cross-walk.
- `compliance/agreements/data_processing_addendum_template.md` — the
  contractual anchor for A.5.14 (Information transfer, renumbered from
  2013 A.13.2) and A.6.6 (Confidentiality / NDA, renumbered from 2013
  A.13.2.4).
- `.claude/agents/reviewer.md` — the agent persona anchoring A.8.28
  (Secure coding).
- `.claude/agents/cv-ml.md` — the agent persona anchoring secure-coding
  hard rules at the dataclass boundary.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — the
  parent audit document; this cross-walk is appended as the audit's
  third follow-up.
