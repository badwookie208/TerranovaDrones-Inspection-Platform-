# Succession Plans Framework — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.1 — Platform owner; per-deployment instance at compliance/runbooks/<owner>_succession.md>` |
| Authoring trigger | `compliance/frameworks/raci_matrix.md` §6.4 ("3 key roles require documented succession plans"); twenty-eighth follow-up "Highest-leverage remaining compliance gap" — operationally-highest-impact remaining item per the twenty-fifth, twenty-sixth, twenty-seventh, and twenty-eighth follow-ups in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. Twenty-ninth follow-up. |
| Companion artefacts | `compliance/frameworks/raci_matrix.md` §6 (per-role detail + §6.4 key-role designation); `compliance/frameworks/access_control_policy.md` §2 (6-role taxonomy) + §6.5 (break-glass procedure cross-reference); `compliance/runbooks/incident_response.md` §4 (notification matrix — succession events may invoke parts); `compliance/runbooks/business_continuity_plan.md` §3 (laptop-loss procedure — intersects with IT lead succession); `compliance/runbooks/operator_scheduled_deletion_procedure.md` (Counsel role in destruction events); `compliance/runbooks/change_management_procedure.md` §5 (approval matrix — succession affects who can approve); `compliance/runbooks/quarterly_self_assessment.md` §3.1 (quarterly access review verifies role currency); `compliance/runbooks/README.md` Section 4 placeholder list — `compliance/runbooks/<role>_succession.md` is the per-deployment instance pattern. |
| Review cadence | Annual minimum (Section 7); sooner on any of: a key-role-holder departure (planned or unplanned) at a per-deployment instance; a merger/acquisition affecting the Platform owner; a counsel firm change; a documented break-glass invocation per access-control policy §6.5.3; a quarterly self-assessment per `compliance/runbooks/quarterly_self_assessment.md` §3.1 flagging a successor-designation gap. |
| Standards referenced | ISO/IEC 27001:2022 A.5.2 (Information security roles and responsibilities — already closed via the RACI matrix; this framework strengthens the key-role-specific anchor); ISO/IEC 27001:2022 A.5.4 (Management responsibilities — same); ISO/IEC 27001:2022 A.5.24 (Information security incident management planning and preparation — succession-event procedure as a planned-event anchor); ISO/IEC 27001:2022 A.5.30 (ICT readiness for business continuity — IT lead succession intersects with the BCP); ISO/IEC 27001:2013 A.6.1.1 + A.7.2.1 (the 2013 predecessors for A.5.2 + A.5.4 — closed via the same RACI matrix anchor). NIST SP 800-34 Rev 1 ("Contingency Planning Guide for Federal Information Systems") informs the planned vs. unplanned vs. temporary unavailability decomposition — no formal ISO 22301 BCMS scope (consistent with BCP §8 honest framing). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this framework in a customer-facing
attestation. This framework documents PER-DEPLOYMENT-AGNOSTIC
PATTERNS — qualifications, designation patterns, succession-event
procedure. Per-deployment instantiation (named individuals) is the
OPERATOR's responsibility and lives at the per-deployment fill-in
instances per `compliance/runbooks/<role>_succession.md` (one per
role, per deployment).**

This document is the platform's **succession-plans framework**. It is
the contract-level anchor a tenant auditor will reach for when a
CAIQ HRS question (notably HRS-08 — "Are personnel changes
managed?"), a SIG Lite Section H follow-on question on
key-personnel-continuity, or a customer-RFP "describe your
succession-planning posture" ask names a succession plan by file
type.

**Honest opening — DO NOT FABRICATE NAMES.** This framework is
per-deployment-agnostic. It documents the qualifications, the
designation pattern (primary + secondary + tertiary), and the
succession-event procedure (trigger → notification → designation →
knowledge transfer → credential transition → external notification
→ quarterly verification → postmortem). It does NOT name specific
human individuals. The per-deployment named-individual designation
lives in three per-deployment instances:

- `compliance/runbooks/owner_succession.md` — Platform owner
  per-deployment fill-in (NOT YET FILED — per-deployment instance).
- `compliance/runbooks/itlead_succession.md` — Operator IT lead
  per-deployment fill-in (NOT YET FILED — per-deployment instance).
- `compliance/runbooks/counsel_succession.md` — Counsel
  per-deployment fill-in (NOT YET FILED — per-deployment instance).

Per the `compliance/runbooks/README.md` Section 4 placeholder list:
the per-deployment fill-in pattern `compliance/runbooks/<role>_succession.md`
is the target file shape. Per-deployment operators instantiate one
file per key role they hold; the framework below is the template
the per-deployment fill-in references.

**Honest reality on small-team role collapse.** A single-operator
team in real deployment may collapse Platform owner + Operator IT
lead onto a single human (sole proprietor); a two-person team may
collapse Operator IT lead + Counsel onto operator + external counsel
(counsel only contracted per-engagement). The per-deployment
fill-in instances document this and the succession plan adapts
accordingly — the framework's three per-role profiles are read as
the conceptual separation; the per-deployment file documents the
actual human-role map.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines the platform's **succession planning** as the
platform's commitment to **documented patterns for continuity of the
3 key roles** when a role-holder becomes unavailable. Three
unavailability classes are in scope:

- **Planned departure** — the role-holder gives notice; the
  succession unfolds across a 30-90 day transition window with
  documented handover.
- **Unplanned departure** — the role-holder becomes unavailable
  abruptly (illness, accident, dismissal, firm-acquisition,
  conflict-of-interest); the succession runs at incident-response
  pace per §3 below.
- **Temporary unavailability** — the role-holder is briefly
  unavailable (vacation, medical leave, jury duty, family
  emergency); the succession is bounded by the unavailability
  window per §2.x time-bound transition guidance.

The framework is the **template/pattern**; the per-deployment
fill-in instances at `compliance/runbooks/<role>_succession.md` are
the **per-deployment specifics** (named individuals + contact info
+ start dates + handover-checklist completion status).

### 1.2 In scope

- **The 3 key roles named in RACI matrix §6.4**:
  - Platform owner (the legal entity offering the platform —
    governance / accountability role per RACI §2.2 row 7).
  - Operator IT lead (privileged platform-runtime role per RACI
    §2.1 row 3 + access-control policy §2 + §6.5).
  - Counsel (legal-review role per RACI §2.2 row 9 — DPA / NDA /
    breach-notification / regulator inquiry).
- **The succession-event procedure** (Section 3) — universal across
  the 3 roles, parameterised by the per-role specifics in Section 2.
- **The per-deployment fill-in template** (Section 4) — the shape
  every per-deployment `<role>_succession.md` file follows.

### 1.3 Out of scope

- **Succession for non-key roles** (Sales engineering / Reviewer).
  Operator turnover is expected; the Operator role is documented
  procedural per access-control policy §2 row 1; the Reviewer role
  defaults to the same Windows account as the Operator per
  access-control policy §2 row 2. These roles do NOT require a
  documented succession plan per RACI matrix §6.4 honest framing.
- **Succession for agent personas** (architect / flight-ops /
  thermography / cv-ml / geospatial / backend / frontend /
  compliance / reviewer). These are conceptual Claude Code agent
  definitions, not human individuals. The per-persona Hard rules
  in `.claude/agents/*.md` are the persona's own continuity
  artefact; if an agent persona is materially redefined that is a
  CLAUDE.md working agreement change per change-management
  procedure §6.7 (Category 7 — ADR-equivalent surface), not a
  succession event.
- **Operator turnover** (flight crew + analyst departures). The
  Operator role's identity material is the operator's Windows
  account; the operator IT team revokes the departing operator's
  account per access-control policy §5.3; the platform's audit-log
  evidence is the historical actor name. No succession plan
  required.
- **Tenant-internal succession** — tenant role-holder changes are
  tenant-scope; the platform's "Tenant" row in access-control
  policy §2 is a contract-level identity, not a platform identity.
  Tenant-internal succession is documented in the tenant's own
  governance materials.
- **Vendor sub-processor succession** — vendor-internal staffing
  is the vendor's scope. The platform's contract is with the
  vendor entity per the per-tenant DPA §6 sub-processor change
  notification clause; vendor-internal succession is the vendor's
  own continuity artefact.

### 1.4 Audience

- **Platform owner** — primary audience for §2.1 (Platform owner
  succession) and the per-deployment instance at
  `compliance/runbooks/owner_succession.md`. Accountable per RACI
  matrix §4.6 row 1 (framework / runbook authoring) and §5
  management-responsibilities commitment 7 (provide authority).
- **Operator IT lead** — primary audience for §2.2 (IT lead
  succession) and the per-deployment instance at
  `compliance/runbooks/itlead_succession.md`. Responsible for
  executing the §3 succession-event procedure when triggered.
- **Counsel** — primary audience for §2.3 (Counsel succession) and
  the per-deployment instance at
  `compliance/runbooks/counsel_succession.md`. Accountable per
  RACI matrix §4.5 row 2 (per-tenant DPA legal review) + row 4
  (per-tenant NDA legal review).
- **Compliance lead** (drafter / cross-reference maintainer) — the
  `compliance` agent persona is the framework's authoring role
  per RACI matrix §4.6 row 1; quarterly self-assessment per
  `compliance/runbooks/quarterly_self_assessment.md` §3.1 verifies
  the per-deployment instances are current.
- **Tenant auditors** — the framework is the contract-level
  anchor for CAIQ HRS-08 ("Personnel changes managed?") and SIG
  Lite Section H follow-on questions.

### 1.5 Honest scope — "Implemented (basic)" framing

**Implemented (basic)** for the succession-planning surface =
documented framework (this file) + per-deployment fill-in pattern
(Section 4) + universal succession-event procedure (Section 3) +
per-role profile with six required elements per role (definition /
qualifications / trigger events / designation pattern / notification
chain / transition window — Section 2). The 3 per-deployment
fill-in instances at `compliance/runbooks/<role>_succession.md`
remain `NOT YET FILED` placeholders per the README §4 status
column — the framework is the platform-template anchor; the
per-deployment fill-in is the operator's responsibility.

**Advanced** (not implemented; not on roadmap) would mean:

- **Automated succession-workflow tooling** — a workflow engine
  (ServiceNow / Jira Service Management / Workday) that routes the
  succession-event procedure step-by-step, with per-step gates on
  named role-holders, automated notification chain dispatch, and
  per-step audit-log emission cross-referenced to the platform's
  audit log via `change.merged` with `change_category =
  "succession"`.
- **Continuous successor-readiness verification** — automated
  checks that the named primary + secondary + tertiary successor
  for each key role remains current; auto-flag-on-expiry
  via a GRC platform (Vanta / Drata / SecureFrame).
- **Bench-strength scoring** — a quantified successor-readiness
  score per key role, tracked over time.

None of the advanced controls is in scope for the single-laptop
platform posture today, and none is on the platform's roadmap.

This framework is a **refresh** of the existing A.5.2 + A.5.4
anchors already closed via the RACI matrix (twenty-fifth follow-up
in the regulatory threshold audit). It does NOT close a new ISO
control; it strengthens the per-key-role substance of the existing
anchors. See Section 7.1 for the ISO 27001 verdict-transition
honest framing.

---

## Section 2 — Per-role profile

A sub-section per key role. Each sub-section carries **six required
elements**:

1. **Definition** — what the role is + the platform-side anchor.
2. **Qualifications / experience** — the platform-template-level
   expectation (per-deployment operators may relax or tighten per
   their own HR policies).
3. **Succession trigger events** — the specific events that invoke
   the §3 succession-event procedure.
4. **Designation pattern** — primary / secondary / tertiary
   successor convention.
5. **Notification chain on succession** — internal + external
   parties to notify.
6. **Time-bound transition window** — target timeline per
   unavailability class.

### 2.1 Platform owner

**Definition.** The legal entity offering the platform — per
`compliance/frameworks/access_control_policy.md` §2 governance row
(implicit) and `compliance/frameworks/raci_matrix.md` §2.2 row 7
(explicit). Carries ultimate accountability for the platform's
compliance posture (per RACI matrix §5 commitment 1 + §4.6 row 1),
vendor contracts (per RACI matrix §4.3 row 3 pen-test engagement +
`compliance/frameworks/supplier_relationships.md` Categories 7 /
13 / 14), the platform's IP per
`compliance/frameworks/intellectual_property.md` Section 4
(platform first-party code ownership + customer-supplied
imagery licensing terms), and the platform's external
attestations (SOC 2 Type II / ISO 27001 — both currently not yet
engaged per `compliance/frameworks/independent_security_review_roadmap.md`
§2 status summary).

**Qualifications / experience.** Bound to the legal-entity
structure (LLC / Inc / Ltd / PLC / sole proprietorship / etc.).
Typically requires:

- A **designated officer** authorised to sign external contracts
  on behalf of the entity — CEO / Managing Partner / President /
  Sole Proprietor / Managing Director, per the entity's
  formation documents.
- **Authority to commit the entity** to multi-year supplier
  contracts (pen-test engagements per
  `compliance/frameworks/independent_security_review_roadmap.md`
  §4, audit firm engagements per Section 5, insurance carrier per
  `compliance/frameworks/supplier_relationships.md` Category 13).
- **Authority to execute** per-tenant DPAs and NDAs on behalf of
  the entity (per RACI matrix §4.5 row 2 + row 4 — counter-signing
  the per-tenant DPA / NDA on behalf of the platform owner).
- **Authority to authorise** material changes to the platform's
  compliance posture (e.g., adoption of a new framework, retirement
  of an existing one, changes to the platform's
  classification-default posture per
  `compliance/frameworks/privacy_pii_protection.md` §2).

Per-deployment operators may add their own internal qualifications
(corporate-governance training, fiduciary-duty acknowledgement,
internal-audit-committee membership) — these are per-deployment
choices, not platform-template mandates.

**Succession trigger events.**

- **Change of legal entity** — the platform owner's legal-entity
  identity changes (re-incorporation in a new state / country;
  conversion from LLC to Inc or vice versa).
- **Merger or acquisition** — the platform owner is acquired by
  another entity OR merges with another entity; the surviving
  entity becomes the new platform owner.
- **Sale of platform IP** — per
  `compliance/frameworks/intellectual_property.md` Section 4, the
  platform's first-party code IP is sold; the buyer becomes the
  new platform owner.
- **Entity dissolution** — the platform owner ceases to exist as
  a legal entity (voluntary or involuntary dissolution); a
  pre-designated successor entity (per the platform owner's
  internal governance documents) becomes the new owner.
- **Designated officer change** — the entity persists but the
  CEO / Managing Partner / Sole Proprietor named in the
  per-deployment instance at
  `compliance/runbooks/owner_succession.md` changes; the new
  officer is designated.

**Designation pattern.**

- **Primary**: the current designated officer (CEO / Managing
  Partner / etc.). Identified by name + title + contact in the
  per-deployment instance.
- **Secondary**: a board-designated alternate OR co-owner OR
  authorised second officer with signing authority. Per-deployment
  specifics in the per-deployment instance.
- **Tertiary**: a counsel-designated interim — the platform's
  external counsel of record (per §2.3 below) names an interim
  authority pending a permanent secondary designation. The interim
  binds the entity for time-critical signing only (e.g., a
  per-tenant DPA counter-signature against a contractual deadline),
  not for material strategic decisions.

**Notification chain on succession.**

- **External**:
  - Every active tenant per the DPA notification clause (per
    `compliance/agreements/data_processing_addendum_template.md`
    §6 controller-change notification — typically ≥30 days
    pre-effective for planned successions; emergency notification
    for unplanned).
  - Vendor sub-processors per
    `compliance/frameworks/cloud_service_governance.md` §4 (the
    vendor account-of-record may need re-papering depending on
    the vendor's contract terms — W&B, Databricks Managed MLflow,
    and any other Category 1 vendor named in the per-deployment
    instance).
  - Pen-test / audit firm of record per
    `compliance/frameworks/independent_security_review_roadmap.md`
    §4 (when engaged) — engagement contract may need a successor
    signatory.
  - Insurance carrier per
    `compliance/frameworks/supplier_relationships.md` Category 13
    — policy holder change typically requires re-papering.
- **Internal**:
  - Operator IT lead (per §2.2 below) — operational continuity.
  - Counsel (per §2.3 below) — legal continuity.
  - Sales engineering — customer-facing-artefact continuity.

**Time-bound transition window.**

- **Planned departure / merger / acquisition / sale**: typically
  30-90 days per merger/acquisition contract terms or the
  internal-governance succession-policy timeline. The platform's
  compliance posture (frameworks + runbooks + audit log) survives
  unchanged during transition; the successor signs over within
  the window.
- **Unplanned departure** (sudden death / incapacitation of a sole
  proprietor; designated-officer dismissal): immediate invocation
  of the §3 succession-event procedure; secondary or tertiary
  successor takes interim authority within 24-72 hours of trigger;
  permanent designation within 30 days per the entity's internal
  governance.
- **Temporary unavailability** (vacation, sabbatical, medical
  leave): secondary signs only for time-critical commitments; no
  permanent designation change.

### 2.2 Operator IT lead (privileged platform-runtime role)

**Definition.** Operator-side staff with elevated permissions on
the operator's laptop, the secrets-manager-of-record (per
`compliance/frameworks/access_control_policy.md` §3.6), the
PAM-broker (per access-control policy §6.5), and the backup
system. Per access-control policy §2 row 3 + §6.5.1
privileged-operations inventory (eight rows: laptop administration
/ secrets-manager configuration / cloud sub-service opt-in or
disable / destruction-certificate execution / audit-log archival
/ vendor sub-service credential rotation / pen-test or
code-review engagement contract signing / backup or restore from
BCP procedures).

**Qualifications / experience.** Typically:

- **Operator's IT team lead or senior systems engineer** — by
  function, not by title; some operator teams collapse this onto
  a "Head of IT" or a "Director of Infrastructure" role.
- **Familiarity with Windows admin** — the platform runs on the
  operator's Windows laptop; the IT lead administers BitLocker,
  Active Directory / Microsoft Entra ID, Group Policy / Intune,
  the laptop's endpoint-security suite.
- **Familiarity with the chosen secrets-manager** — one of the
  six in access-control policy §3.6.1 (Windows DPAPI / Azure Key
  Vault / AWS Secrets Manager / HashiCorp Vault / 1Password
  Business / Bitwarden Business).
- **Familiarity with the chosen PAM broker** — one of the seven
  in access-control policy §6.5.4 (CyberArk PAM / BeyondTrust /
  Microsoft Entra PIM / HashiCorp Boundary / Teleport / AWS IAM
  Identity Center / Azure AD PIM).
- **Familiarity with the chosen backup system** — per BCP §2
  Owner column for past-deliverable artifacts + audit-log
  preservation; per-deployment operators choose the backup
  system (typically a cloud-storage backend per
  `compliance/frameworks/supplier_relationships.md` Category 6).
- **Named CIP-004-7 authorised personnel** when the per-deployment
  scope includes substation tenants per
  `compliance/agreements/<tenant>.yaml` + `clearances/<site>.yaml`
  — the IT lead's name appears on the tenant's authorised-personnel
  list with background-check + training-completion attestations
  per CIP-004-7 R2 / R3 / R4 / R5.

**Succession trigger events.**

- **Planned departure** — the IT lead resigns with notice; a
  30-90 day handover window opens.
- **Unplanned departure** — illness / accident / dismissal /
  involuntary departure; no notice; immediate triage.
- **Role redesignation** — the IT lead's job role changes
  internally to the operator IT team (promotion away from IT
  lead; lateral move; functional reorganisation).
- **Temporary unavailability >5 business days** — vacation,
  medical leave, family emergency, training engagement, military
  reserve duty; the §2.2 short-window posture below applies.

**Designation pattern.**

- **Primary**: the current IT lead. Identified by name + title +
  contact + Windows account + PAM-broker account ID in the
  per-deployment instance at
  `compliance/runbooks/itlead_succession.md`.
- **Secondary**: a backup IT-team member named per the quarterly
  access review per
  `compliance/frameworks/access_control_policy.md` §5.2; the
  secondary holds an inactive PAM-broker role profile per
  §6.5.2 JIT activation pattern (the role exists but no active
  session until the secondary is activated as primary).
- **Tertiary**: the operator's IT manager OR a contracted MSP
  (managed service provider) per the operator's IT-team
  contract. The tertiary's authority is bounded by the contract
  terms (e.g., emergency-only privileged operations under a
  documented service agreement).

For **single-person operator teams** (where the operator wears
both the Operator and Operator IT lead hats per access-control
policy §6.2 honest-scope statement), the secondary may collapse
to "the operator's external counsel + an external MSP under a
break-glass contract"; the per-deployment instance documents the
collapse honestly.

**Notification chain on succession.**

- **Internal**:
  - Operator (the day-to-day platform user) — operational
    continuity.
  - IT manager (per the operator-IT-team org chart) — supervisory
    continuity.
  - Platform owner (per §2.1) — governance continuity.
- **External**:
  - Active tenants whose work is in-flight per BCP §3 4-hour
    RTO target (the in-progress-extraction-to-inference-to-report
    row); per-deployment instances may include the in-flight
    tenant POCs.
  - Any active vendor sub-service per
    `compliance/frameworks/cloud_service_governance.md` opt-in
    records — the IT lead is the operator-side account-of-record
    for vendor API keys per access-control policy §3.3; vendor
    accounts may require account-of-record updates.
  - Pen-test engagement counter-party (when active) per
    `compliance/frameworks/independent_security_review_roadmap.md`
    §4 — engagement coordination contact may change.

**Time-bound transition window.**

- **Planned departure (designated handover)**: target ≤24 hours
  for designated handover of the privileged-operations inventory
  per access-control policy §6.5.1 (re-credentialing all
  eight rows); 30-day formal-handover window for the per-tenant
  vendor-contract account-of-record changes.
- **Unplanned absence (no documented handover)**: target ≤72
  hours for secondary-to-primary activation; >72 hours invokes
  break-glass per access-control policy §6.5.3 (self-elevation
  via the operator IT team's PAM-broker break-glass vault with
  ≤2-hour mandatory disclosure + 5-business-day postmortem).
- **Temporary unavailability >5 business days**: secondary
  activates for the unavailability window; auto-revert when the
  primary returns; no permanent designation change unless the
  window exceeds 30 days.

**Critical-state handoff checklist** (executed during the §3 step 4
knowledge-transfer step):

- **Secrets-manager re-credentialing** — every secret per the
  access-control policy §3.6.2 inventory (vendor API keys +
  `tnv/masking.py` salts + customer-portal delivery credentials +
  IdP tokens) re-issued to the new IT lead's authentication
  source.
- **PAM-broker access transition** — the departing IT lead's
  PAM-broker role profile is set to inactive per the chosen PAM
  tool's revocation procedure; the new IT lead's role profile is
  activated.
- **Backup-system credential rotation** — the backup system's
  privileged account credentials (per BCP §3 step 5 — the
  operator's IT team's backup discipline) rotated to the new IT
  lead's account.
- **SCA scan re-run after handover** — `bin/tnv-sca-scan.ps1` per
  `compliance/frameworks/vulnerability_management.md` §3A
  re-executed under the new IT lead's account to verify the
  scan-runner path works end-to-end.
- **Audit-log entry** — a `change.merged` audit event emitted per
  `tnv/audit_log.py::KNOWN_EVENT_TYPES` with `details.change_category =
  "succession"` (semantic extension of the existing `change_category`
  enum — the per-deployment usage informally adds "succession" as a
  recognised value; the platform-side registry does not add a new
  entry). Cross-reference: the audit-log event itself is the
  existing `change.merged` event; no new audit-log event type is
  registered (per the hard constraint).

### 2.3 Counsel (legal-review role)

**Definition.** Legal counsel responsible for per-tenant DPA
review, NDA review, breach-notification decisions, regulator
inquiry response, and litigation-hold execution. Per
`compliance/frameworks/access_control_policy.md` §2 (counsel is
not a platform-internal identity row but is a governance row per
RACI matrix §2.2 row 9) + `compliance/runbooks/incident_response.md`
§3 D.1 (notification chain) + §D.3 (litigation hold) +
`compliance/runbooks/operator_scheduled_deletion_procedure.md` §3
(litigation-hold exception check before any destruction event) +
`compliance/agreements/data_processing_addendum_template.md` §6
(per-tenant DPA legal review) + `compliance/agreements/non_disclosure_agreement_template.md`
Section 11 (governing law) + the NDA template's
per-engagement-amendment review surface.

**Qualifications / experience.**

- **Licensed attorney** in the operator's jurisdiction —
  admitted to the relevant state bar (US) or equivalent
  jurisdictional authority (UK / EU / Australia / Canada / etc.
  per the per-deployment scope).
- **Relevant practice area** — at minimum: privacy / data
  security / vendor contracts / IP. The platform's regulatory
  exposure spans NERC CIP (substation) + CIPSEA (agriculture) +
  EPA OOOOb (oil & gas methane) + PHMSA (pipelines) + FAA Part
  107 (aviation) + the 50-state US breach matrix per
  `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  + GDPR / UK GDPR (EU/UK tenants) — counsel does not need to be
  expert in all simultaneously but should have access to colleagues
  with sector expertise (typically via a multi-practice firm of
  record).
- **Familiarity with the platform's regulatory exposure** —
  documented anchor per `compliance/jurisdictions/`; per-tenant
  scope per the per-tenant DPA's §10 (cloud sub-services) +
  §11 (DLP egress channels).
- **No conflict of interest** with active tenants — the engaged
  counsel does not concurrently represent a tenant whose
  interests would conflict with the platform owner's interests.
  Conflict-of-interest screening is the counsel firm's own
  professional-responsibility scope; the per-deployment instance
  documents the operator's reliance on the firm's screening.

Per-deployment operators may add their own qualifications
(specific bar memberships, malpractice insurance minimums,
hourly-rate caps, retainer terms) — these are per-deployment
choices.

**Succession trigger events.**

- **Counsel resignation** — the named attorney resigns from the
  firm-of-record OR retires from practice.
- **Conflict of interest** — the firm takes on a client whose
  interests conflict with the platform owner's; per-firm
  professional-responsibility rules require either disclosure +
  consent OR withdrawal.
- **Firm change** — the named attorney moves to a different
  firm; the platform owner chooses whether to follow the
  attorney to the new firm OR retain the original firm with a
  new named attorney.
- **Firm acquisition** — the firm-of-record is acquired by
  another firm; the platform owner reassesses the engagement
  under the new firm's terms.
- **Engagement termination** — the platform owner terminates the
  engagement (cost / fit / dissatisfaction); a new counsel
  engagement is initiated.

**Designation pattern.**

- **Primary**: the engaged counsel of record. Identified by name +
  bar admission + firm + contact in the per-deployment instance
  at `compliance/runbooks/counsel_succession.md`.
- **Secondary**: a firm partner or alternate attorney at the same
  firm — the firm's standard backup-coverage convention; the
  secondary is named on the per-deployment instance.
- **Tertiary**: the operator's general counsel (if present) OR an
  external referral arranged via the platform owner's network
  (typically a referral from the primary firm's network if the
  primary firm has no alternate available; or from the operator's
  IT-team's vendor list per
  `compliance/frameworks/supplier_relationships.md`).

For **per-engagement-only counsel** (small-team deployments
where counsel is contracted per-DPA / per-NDA / per-incident
rather than on a retainer): the primary is named per-engagement
in the per-deployment instance; the secondary + tertiary
collapse to "the operator's IT team's contracted external counsel
list" — a roster maintained by the operator IT team's contract
management function.

**Notification chain on succession.**

- **Internal**:
  - Operator IT lead (per §2.2) — operational coordination on
    any pending counsel-mediated activity (DPA review queue;
    NDA queue; open IR runbook actions).
  - Platform owner (per §2.1) — governance approval of the
    counsel transition; signs the new engagement letter.
- **External**:
  - Active tenants with DPA / NDA in execution — DPA §6.1
    notification clause may require disclosure of the counsel
    change when counsel is named in the DPA's "authorised
    recipient" or "breach-notification chain" rows.
  - Any active litigation hold per IR runbook §D.3 — the
    departing counsel transfers the active-holds inventory at
    `compliance/incidents/litigation_holds/active.yaml` (per
    README §4 placeholder) to the successor counsel; the
    departing counsel signs an attestation that no active hold
    was orphaned.
  - Any open regulator inquiry — the departing counsel
    coordinates with the successor counsel on the open inquiry's
    response window per IR runbook §3 D.1 notification chain.

**Time-bound transition window.**

- **Emergency** (breach in progress; open regulator inquiry with
  pending response deadline; litigation hold execution): immediate
  alternate-counsel engagement; the §3 succession-event procedure
  runs at IR runbook §2 P1 pace (4-hour acknowledgement; 24-hour
  response; counsel succession completed within the regulatory
  response window). Tertiary counsel activates if primary +
  secondary are both unavailable.
- **Planned transition**: 30-60 days with documented handover —
  the departing counsel transfers the platform's engagement file
  (DPA queue + NDA queue + open advisory matters + litigation
  hold inventory + regulator-inquiry inventory) to the successor.
- **Temporary unavailability** (counsel vacation / out-of-office
  on a different matter): secondary attorney at the same firm
  covers; per-engagement billing continuity per the firm's standard
  practice. No succession-event invocation unless the
  unavailability exceeds 30 days.

---

## Section 3 — Succession-event procedure (universal across the 3 roles)

The §3 procedure runs identically for each of the 3 key roles,
parameterised by the per-role specifics in §2. The procedure is a
**documented sequence**, not a technologically-enforced workflow
— consistent with the access-control policy §6 separation-of-duties
posture (procedural, not technological) and the change-management
procedure §5.2 approval-matrix posture (procedural, not
technological).

### Step 1 — Trigger

A succession event is **triggered** by one of the per-role events
listed in §2.x ("Succession trigger events"). The trigger is
recognised by either:

- **The outgoing role-holder** themselves (planned departure;
  voluntary resignation; planned merger/acquisition).
- **A notifier** acting on the outgoing role-holder's behalf
  (operator / IT manager / platform owner / co-staff / counsel of
  record on legal incapacitation) when the outgoing role-holder
  is themselves unavailable to declare the trigger (unplanned
  departure; sudden incapacitation).

The trigger is **time-stamped** at the moment of recognition; the
time-stamp anchors the §2.x time-bound transition window.

### Step 2 — Initial notification

The trigger recogniser **notifies the relevant chain** per the
per-role notification chain in §2.x:

- For Platform owner: external (tenants per DPA §6 + vendor
  sub-processors + audit firm + insurer); internal (Operator IT
  lead + Counsel + Sales engineering).
- For Operator IT lead: internal (Operator + IT manager + Platform
  owner); external (active tenants per BCP §3 4-hour RTO; active
  vendor sub-services).
- For Counsel: internal (Operator IT lead + Platform owner);
  external (active DPA/NDA tenants; active litigation hold; open
  regulator inquiry).

The initial-notification step is **logged** in the per-deployment
instance at `compliance/runbooks/<role>_succession.md` —
specifically the "Last reviewed date" + a free-text "notification
log" sub-section. No platform-side audit-log emission at this step
(the notification is operator-mediated communication, not a
platform-side event).

### Step 3 — Successor designation

The successor is **designated** per the per-role designation
pattern in §2.x:

- **Primary if available** — the named primary in the
  per-deployment instance is activated.
- **Secondary if primary unavailable** — the named secondary in
  the per-deployment instance activates.
- **Tertiary if both unavailable** — the named tertiary in the
  per-deployment instance activates as interim.

The chosen path is **documented** in the platform's audit log via
a `change.merged` event with `details.change_category =
"succession"`. Per the hard constraint (no new audit-log event
types), the `change.merged` event itself is the existing event
type — the `change_category` enum is informally extended to
include `"succession"` as a recognised value at the per-deployment
usage level; the platform-side registry (`tnv/audit_log.py::KNOWN_EVENT_TYPES`)
does not add a new entry. The audit-log entry's `details`
sub-object carries:

- `change_category` = `"succession"`.
- `details.role` = `"platform_owner"` | `"operator_it_lead"` |
  `"counsel"`.
- `details.trigger_type` = `"planned_departure"` |
  `"unplanned_departure"` | `"temporary_unavailability"` |
  `"merger_acquisition"` | (per-role specifics).
- `details.successor_tier` = `"primary"` | `"secondary"` |
  `"tertiary"`.
- `details.outgoing_actor` + `details.incoming_actor` =
  pseudonymous role-holder references resolved per the
  per-deployment instance (NOT named individuals at the audit-log
  level — the platform's audit log captures actor IDs per
  RACI matrix §6.5; the role-holder name is in the per-deployment
  instance, not in the audit log).

### Step 4 — Knowledge transfer

The **outgoing role-holder + successor** walk through the
role-specific critical-state checklist. For:

- **Platform owner**: the platform's compliance posture inventory
  (14 frameworks + 7 runbooks + 4 templates + 1 NDA per the RACI
  matrix §5 commitment 2 list); the active vendor contracts per
  the supplier register; the active per-tenant DPAs + NDAs; the
  active pen-test or audit-firm engagement (if any); the open
  regulator inquiry inventory (if any).
- **Operator IT lead**: the §2.2 critical-state handoff checklist
  (secrets-manager re-credentialing + PAM-broker access transition
  + backup-system credential rotation + SCA scan re-run + audit-log
  entry).
- **Counsel**: the per-tenant DPA + NDA queue; the open advisory
  matters; the active litigation hold inventory per
  `compliance/incidents/litigation_holds/active.yaml`; the open
  regulator-inquiry inventory.

**Completion of the knowledge-transfer step is documented** in
the per-deployment instance at
`compliance/runbooks/<role>_succession.md` — specifically the
"Handover checklist completion status" sub-section per Section 4
fill-in template below.

For **unplanned successions** where the outgoing role-holder is
unavailable to participate in the knowledge-transfer step: the
successor reconstructs the role's critical-state from the
platform's documented artefacts (the framework + runbook + template
corpus; the audit log; the per-deployment instance's prior
"Handover checklist completion status" entries from past
quarterly reviews). The reconstruction is documented in the
per-deployment instance with an explicit "outgoing role-holder
unavailable for handover" note + reconstruction-source list.

### Step 5 — Credential transition (Operator IT lead specifically)

For **Operator IT lead succession only** (Platform owner +
Counsel succession does not have a credential-transition step):

- **Revocation of departing IT lead's credentials** per
  `compliance/frameworks/access_control_policy.md` §5.3
  (revocation paths — routine departure / incident-triggered /
  tenant termination / vendor disablement). The departing IT
  lead's Windows account is disabled or password-reset; the
  PAM-broker role profile is set to inactive; the secrets-manager
  access scope is revoked.
- **Activation of incoming IT lead's credentials** — the new IT
  lead's Windows account is provisioned per access-control policy
  §5.1 step 3; the PAM-broker role profile is activated; the
  secrets-manager access scope is granted with per-tenant scoping
  per access-control policy §3.6.2 step 2.
- **If break-glass is invoked** (the unplanned departure leaves
  no documented handover and the secondary cannot activate
  within the 72-hour window): per access-control policy §6.5.3
  break-glass procedure — self-elevation via the operator IT
  team's PAM-broker break-glass vault → ≤2-hour mandatory
  disclosure to platform owner + second person → mandatory
  postmortem within 5 business days → audit-trail evidence with
  PAM session ID linkage.

### Step 6 — External notification

The successor designation is **notified externally** per the
per-role notification chain in §2.x. Specifically:

- **Tenants** — DPA §6 controller-change notification language
  is sent for Platform owner changes; in-flight-work continuity
  language is sent for IT lead changes per BCP §3 4-hour RTO; DPA
  legal-review-counsel change is sent for Counsel changes.
- **Vendors** — vendor account-of-record updates are issued for
  Platform owner + Operator IT lead changes per
  `compliance/frameworks/cloud_service_governance.md` §4 (the
  per-tenant opt-in form's "Authorised personnel" sub-section may
  need re-papering).
- **Insurer** — policy-holder change is issued for Platform
  owner changes per
  `compliance/frameworks/supplier_relationships.md` Category 13.
- **Regulator** (if any open inquiry) — counsel-of-record change
  is communicated to the regulator's inquiry contact per IR
  runbook §3 D.1; the new counsel is added to the regulator's
  notification list.

### Step 7 — Quarterly review verification

The **next quarterly self-assessment** per
`compliance/runbooks/quarterly_self_assessment.md` §3.1 confirms
the new role-holder is reflected in all access-review streams:

- The Windows user account audit (§3.1 item 1) — the new IT
  lead's account is listed; the outgoing IT lead's account is
  flagged for revocation if still active.
- The git access audit (§3.1 item 2) — the new IT lead's git
  membership / tokens are listed; the outgoing IT lead's
  membership / tokens are flagged for revocation.
- The PAM-broker access review (§3.1 item 5) — the new IT lead's
  PAM-broker role profile is active; the outgoing IT lead's
  profile is inactive.
- The per-deployment `<role>_succession.md` file is current per
  the new quarterly-review item per §3.1 (added by this
  framework's authoring; see §3.1 fourth item).

If the quarterly review identifies a **successor-designation
gap** (e.g., the primary departed but no secondary is named in
the per-deployment instance; the tertiary is no longer reachable),
the gap is recorded as a quarterly finding per
`compliance/runbooks/quarterly_self_assessment.md` §5.3 with
severity per IR runbook §2 P1 / P2 / P3 framing.

### Step 8 — Postmortem (for unplanned successions only)

For **unplanned successions**, a postmortem per
`compliance/runbooks/postmortem_template.md` is filed within 5
business days of the successor's full activation (the 5-business-day
clock is consistent with the change-management procedure §6
postmortem trigger and the access-control policy §6.5.3
break-glass postmortem trigger).

The postmortem documents:

- **What triggered the unplanned succession** — root cause of the
  outgoing role-holder's unavailability.
- **What gaps the platform encountered** during the succession-event
  procedure — e.g., undocumented handover material; outdated
  per-deployment-instance contact info; missing secondary
  designation.
- **What could have made the succession smoother** — concrete
  action items (e.g., refresh the per-deployment instance
  quarterly; add a tertiary designation; document a
  critical-state inventory sub-section).
- **Cross-references** to the relevant audit-log events
  (`change.merged` with `details.change_category = "succession"`)
  + the per-deployment instance.

Postmortems for **planned successions** are optional — the
documented 30-90 day handover window is itself the
continuity-evidence trail; a postmortem is appropriate only if
the planned succession encountered specific gaps worth recording.

---

## Section 4 — Per-deployment fill-in template

A per-deployment operator instantiates this template as
`compliance/runbooks/<role>_succession.md` — one file per key role
they hold. The template is:

```
# <Role> Succession Plan — <Deployment / Tenant identifier>

| Field | Value |
|---|---|
| Version | v<N> — <YYYY-MM-DD> |
| Document owner | <Platform owner OR Operator IT lead OR Counsel — per-deployment named individual> |
| Authoring trigger | Per-deployment instance of `compliance/frameworks/succession_plans.md` §2.<X>. |
| Companion artefacts | `compliance/frameworks/succession_plans.md` (the platform-template framework); `compliance/frameworks/raci_matrix.md` §6.4 (key-role designation); `compliance/frameworks/access_control_policy.md` §2 (6-role taxonomy) + §6.5 (break-glass cross-reference if applicable); the per-role companion artefacts per §2.<X> of the framework. |
| Review cadence | Annual minimum; refreshed at every quarterly self-assessment per `compliance/runbooks/quarterly_self_assessment.md` §3.1 fourth item. |
| Standards referenced | Inherits from `compliance/frameworks/succession_plans.md` Section 0 Standards row. |

## 1 — Deployment identification

- Tenant / deployment identifier: <slug>
- Operator entity: <legal name>
- Per-deployment scope: <one-or-two-sentence summary of the
  per-tenant DPA scope, vendor sub-services in use, in-flight
  active engagements>

## 2 — Role-holder identification

- Role: <Platform owner | Operator IT lead | Counsel>
- Current role-holder:
  - Name: <full legal name>
  - Title: <CEO / IT Director / Counsel-of-record / etc.>
  - Contact: <email + phone>
  - Start date in role: <YYYY-MM-DD>
  - Identity-source reference: <Windows account ID; bar admission
    number; corporate officer designation>

## 3 — Primary successor designation

- Primary successor (= current role-holder; see §2 above).
- All references in §3 of the framework that route to "primary
  if available" route to this row.

## 4 — Secondary successor designation

- Name: <full legal name>
- Title: <board-designated alternate / firm partner / backup IT
  staff / etc.>
- Contact: <email + phone>
- Relationship to role: <board designation date / firm partnership
  date / quarterly access review named-secondary date / etc.>
- Last verified active: <YYYY-MM-DD>

## 5 — Tertiary successor designation

- Name: <full legal name>
- Title: <legal-counsel-designated interim / operator's IT manager
  / external MSP / external counsel referral / etc.>
- Contact: <email + phone>
- Relationship to role: <free-text>
- Last verified active: <YYYY-MM-DD>

## 6 — Last reviewed date + next-review date

- Last reviewed: <YYYY-MM-DD>
- Next scheduled review: <YYYY-MM-DD — typically the next
  quarterly self-assessment per `compliance/runbooks/quarterly_self_assessment.md`>
- Reviewer: <named individual per the quarterly review>

## 7 — Handover checklist completion status

| Checklist item | Status | Last verified | Notes |
|---|---|---|---|
| <Per-role checklist item 1 from framework §2.<X>> | <Complete / Partial / Not Complete> | <YYYY-MM-DD> | <free-text> |
| <Per-role checklist item 2> | ... | ... | ... |
| ... | ... | ... | ... |

For **Operator IT lead** specifically, the checklist is per
framework §2.2 "Critical-state handoff checklist" — five rows
(secrets-manager re-credentialing / PAM-broker access transition
/ backup-system credential rotation / SCA scan re-run / audit-log
entry).

For **Platform owner**, the checklist is per framework §2.1
knowledge-transfer step — compliance posture inventory + active
vendor contracts + active per-tenant DPAs + NDAs + pen-test / audit-firm
engagement + open regulator-inquiry inventory.

For **Counsel**, the checklist is per framework §2.3
knowledge-transfer step — per-tenant DPA + NDA queue + open
advisory matters + active litigation hold inventory + open
regulator-inquiry inventory.

## 8 — Cross-reference to the universal framework

- Universal succession-event procedure: `compliance/frameworks/succession_plans.md` §3.
- Per-role profile: `compliance/frameworks/succession_plans.md` §2.<X>.
- Per-deployment fill-in template (this template): `compliance/frameworks/succession_plans.md` §4.

## 9 — Change log

| Version | Date | Author | Change |
|---|---|---|---|
| v1.0 | <YYYY-MM-DD> | <named author> | Initial per-deployment instance authoring. |

## 10 — Approval log

| Approver | Role | Date | Signature |
|---|---|---|---|
| <named individual> | Platform owner | | |
| <named individual> | Operator IT lead | | |
```

The per-deployment instance is committed to git under
`compliance/runbooks/<role>_succession.md` with the standard
change-management procedure §6.4 (Category 4 — Compliance doc
change) workflow.

---

## Section 5 — Cross-references to existing controls

This framework does NOT close a new ISO control. It strengthens
the per-key-role substance of existing closures. The cross-reference
inventory:

### 5.1 RACI matrix §6.4

The framework's three §2 per-role profiles directly implement the
RACI matrix §6.4 "3 key roles require documented succession plans"
sub-section. The RACI matrix's §6.4 flagging is the upstream
trigger; this framework is the substantive closure.

### 5.2 Access-control policy §2 + §6.5

- §2 — the 6-role taxonomy includes the Operator IT lead row that
  the framework's §2.2 cross-references.
- §6.5 — the break-glass procedure is invoked when the Operator IT
  lead succession exceeds the 72-hour window per framework §2.2;
  the framework cross-references §6.5.3 specifically.

### 5.3 Incident response runbook §4

The IR runbook's §4 notification matrix is cross-referenced by
the framework's §2.x notification chain rows — succession events
may invoke parts of the IR notification matrix (e.g., a Counsel
succession during an active breach in progress invokes the IR §3
D.1 regulator-notification chain alongside the framework's §2.3
notification chain).

### 5.4 Business continuity plan §3

The BCP §3 laptop-loss procedure intersects with the Operator IT
lead succession — step 1 of the BCP §3 procedure ("Operator's IT
team issues a replacement Windows laptop") asks "what if the IT
lead is the one with the lost laptop?" — the framework's §2.2
provides the answer: invoke the framework's §3 succession-event
procedure in parallel with the BCP §3 recovery procedure; the
secondary IT lead activates per framework §2.2 designation pattern
and executes BCP §3 step 1 on the departing IT lead's behalf.

### 5.5 Operator scheduled-deletion procedure

The Counsel role appears in the scheduled-deletion procedure per
`compliance/runbooks/operator_scheduled_deletion_procedure.md` §3
(litigation-hold check before any destruction event) and §3 (per-tenant
DPA + counsel review). A Counsel succession during a pending
destruction event must transfer the litigation-hold inventory +
the per-tenant DPA-counsel-of-record before the destruction
proceeds — the framework's §2.3 + §3 step 4 (knowledge transfer)
specifically calls out the litigation-hold inventory transfer.

### 5.6 Change management procedure §5

Succession affects who can approve per the change-management §5
approval matrix:

- **Routine changes** — reviewer agent only; succession is
  irrelevant.
- **Standard changes** — reviewer agent + operator; succession
  is irrelevant.
- **High-risk changes** — reviewer agent + operator + Operator IT
  lead; the IT lead succession affects this row.
- **Critical / Emergency changes** — break-glass per
  access-control policy §6.5 + reviewer agent post-fact within 5
  business days; IT lead + Platform owner succession affects this
  row.

A succession event during an in-flight High-risk change pauses
the change-management workflow until the successor is activated
per framework §3 step 3.

### 5.7 Quarterly self-assessment §3.1

The quarterly self-assessment's §3.1 (Access reviews) is extended
by this framework's authoring to include a fourth verification
item: "Confirm `<role>_succession.md` for the 3 key roles is
current; flag any successor designation gaps." See §3 step 7
above and the quarterly self-assessment §3.1 update.

### 5.8 Runbook index README.md §4

The README.md §4 placeholder file table lists the per-deployment
fill-in pattern `compliance/runbooks/<role>_succession.md` as the
target file shape; this framework provides the authored template
(Section 4) that the per-deployment instances follow. The README.md
§4 row is refreshed to point at this framework as the pattern.

---

## Section 6 — Honest scope statement + ISO 27001 verdict transitions

### 6.1 Honest scope — what this framework does NOT introduce

- **No new audit-log event types.** Per the hard constraint, the
  existing 21 `KNOWN_EVENT_TYPES` cover the succession-event
  surface. The `change.merged` event with `details.change_category
  = "succession"` is the existing event-type extension at the
  per-deployment usage level; the platform-side registry does NOT
  add a new entry.
- **No code changes.** The framework is documentation-only.
- **No new pytest tests.** The 140-test invariant suite is
  unchanged.
- **No fabricated named individuals.** The framework documents the
  pattern; per-deployment operators instantiate.
- **No legal advice.** The framework is operational-reference
  scope per the standard preamble; per-tenant DPA + counsel review
  remain required for any customer-facing attestation.

### 6.2 ISO 27001 verdict transitions

This framework does **NOT** close any new ISO/IEC 27001:2022
controls. It refreshes the per-key-role substance of existing
closures:

| Control (revision) | Old | New | Anchor |
|---|---|---|---|
| A.5.2 (2022) Information security roles and responsibilities | Implemented (basic) — RACI matrix anchor | Implemented (basic) — RACI matrix + this framework jointly anchor | `compliance/frameworks/raci_matrix.md` + `compliance/frameworks/succession_plans.md` |
| A.5.4 (2022) Management responsibilities | Implemented (basic) — RACI matrix anchor | Implemented (basic) — RACI matrix + this framework jointly anchor | `compliance/frameworks/raci_matrix.md` + `compliance/frameworks/succession_plans.md` |
| A.7.2.1 (2013) Management responsibilities | Implemented (basic) — RACI matrix anchor | Implemented (basic) — RACI matrix + this framework jointly anchor | Same as A.5.4 |
| A.5.24 (2022) Information security incident management planning and preparation | Implemented (basic) — IR runbook anchor | Implemented (basic) — IR runbook + this framework jointly anchor | `compliance/runbooks/incident_response.md` + `compliance/frameworks/succession_plans.md` |
| A.5.30 (2022) ICT readiness for business continuity | Implemented (basic) — BCP anchor | Implemented (basic) — BCP + this framework jointly anchor | `compliance/runbooks/business_continuity_plan.md` + `compliance/frameworks/succession_plans.md` |

**A.5 theme count**: **unchanged** at `Implemented: 22 / Partial:
0 / Operator-dependent: 6 / Gap: 0 (of 28 mapped)`. The succession
framework is a refresh of existing A.5.2 + A.5.4 anchors, not a
new control closure. The zero-Partial-zero-Gap milestone
established by the twenty-third follow-up holds.

### 6.3 What "Implemented (basic)" means specifically for the succession-planning surface

**Basic** =

- Documented framework (this file).
- 6-element per-role profile for each of the 3 key roles (definition
  / qualifications / trigger events / designation pattern /
  notification chain / transition window).
- Universal succession-event procedure (§3 — 8 steps).
- Per-deployment fill-in template (§4) that operators instantiate
  as `compliance/runbooks/<role>_succession.md`.
- Quarterly-review verification item per §3 step 7 +
  `compliance/runbooks/quarterly_self_assessment.md` §3.1 fourth
  item.

**Advanced** (not implemented; not on roadmap) = as documented in
§1.5 above. The platform's posture remains documentation-grade;
the advanced controls are not in scope under the single-laptop
platform shape.

---

## Section 7 — Document control

### 7.1 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-23
- **Next scheduled review**: 2027-05-23 (annual minimum); earlier
  on any of: a per-deployment instance documenting a real
  succession event (the postmortem per §3 step 8 may identify
  framework-level improvements); a new key-role designation
  added to RACI matrix §6.4 (currently 3 — the framework's §2
  scope expands); a key-role-holder departure that exercises the
  §3 succession-event procedure at any per-deployment instance.

### 7.2 Change log

| Version | Date | Author | Summary of changes |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authored framework. Defines the per-deployment-agnostic pattern for succession planning across the 3 key roles flagged in `compliance/frameworks/raci_matrix.md` §6.4 (Platform owner + Operator IT lead + Counsel). Seven sections: purpose & scope; per-role profile (3 sub-sections, each with 6 required elements — definition / qualifications / trigger events / designation pattern / notification chain / transition window); universal 8-step succession-event procedure; per-deployment fill-in template; cross-references; honest scope + ISO 27001 verdict transitions; document control. Strengthens (but does NOT close anew) ISO/IEC 27001:2022 A.5.2 + A.5.4 + A.5.24 + A.5.30 + 2013 A.7.2.1 — the existing RACI matrix + IR runbook + BCP anchors are joint-anchored with this framework. No new audit-log event types (the existing `change.merged` event extended semantically with `details.change_category = "succession"`). No code changes; no pytest changes (140/140 unchanged). Per-deployment fill-in instances remain `NOT YET FILED` per `compliance/runbooks/README.md` §4 — the framework is the platform-template anchor. |

### 7.3 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Platform owner | `<TODO: assign>` | | |
| Operator IT lead | `<TODO: assign>` | | |
| Counsel | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |

### 7.4 Cross-references

- `compliance/frameworks/raci_matrix.md` §6.4 — the 3 key-role
  designation this framework anchors to.
- `compliance/frameworks/raci_matrix.md` §6.1.3 + §6.2.1 + §6.2.3
  — the per-role detail rows that name each of the 3 key roles
  with "succession planning: KEY ROLE — documented succession plan
  required" verbatim.
- `compliance/frameworks/access_control_policy.md` §2 — the 6-role
  taxonomy that the Operator IT lead row in §2.2 cross-references.
- `compliance/frameworks/access_control_policy.md` §6.5 — the
  break-glass procedure invoked when IT lead succession exceeds
  the 72-hour window per framework §2.2.
- `compliance/runbooks/incident_response.md` §4 — the notification
  matrix cross-referenced by framework §2.x notification chain rows.
- `compliance/runbooks/business_continuity_plan.md` §3 — the
  laptop-loss procedure intersecting with IT lead succession per
  framework §5.4.
- `compliance/runbooks/operator_scheduled_deletion_procedure.md`
  §3 — the litigation-hold check + per-tenant counsel review
  cross-referenced by Counsel succession per framework §5.5.
- `compliance/runbooks/change_management_procedure.md` §5 — the
  approval matrix affected by succession per framework §5.6.
- `compliance/runbooks/quarterly_self_assessment.md` §3.1 — the
  quarterly access review verifying role currency per framework
  §3 step 7 + §5.7.
- `compliance/runbooks/README.md` §4 — the per-deployment fill-in
  placeholder list this framework provides the template for.
- `compliance/runbooks/postmortem_template.md` — the postmortem
  template for unplanned successions per framework §3 step 8.
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.2 + A.5.4
  — the upstream control rows this framework jointly anchors with the
  RACI matrix.
- `compliance/frameworks/intellectual_property.md` Section 4 — the
  platform first-party code IP ownership cross-referenced by
  Platform owner succession per framework §2.1.
- `compliance/frameworks/supplier_relationships.md` — the vendor
  category surface cross-referenced by Platform owner + Operator IT
  lead succession per framework §2.1 + §2.2.
- `compliance/agreements/data_processing_addendum_template.md` §6
  — the controller-change notification clause cross-referenced by
  Platform owner succession per framework §2.1.
- `compliance/agreements/non_disclosure_agreement_template.md` —
  the NDA template cross-referenced by Counsel succession per
  framework §2.3.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` —
  the parent audit document; this framework is the twenty-ninth
  follow-up.
