# RACI Matrix — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.1 — Platform owner (governance); per-deployment instance at compliance/runbooks/owner_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.5.2 ("Information security roles and responsibilities") + A.5.4 ("Management responsibilities") — closed from **Partial** to **Implemented (basic)** by this matrix; twenty-fifth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The twenty-fourth follow-up's "Highest-leverage remaining compliance gap" section identified A.5.2 + A.5.4 as the next twofer closure candidate. |
| Companion artefacts | `compliance/frameworks/access_control_policy.md` §2 (6-role taxonomy — the platform-internal role rows in this matrix); `.claude/agents/*.md` (9 agent personas — the agent-persona role rows in this matrix); every framework + runbook + agreement template authored to date (each is a row source for the activity catalog in Section 3). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new platform-internal role added (6-role taxonomy → 7 roles); a new agent persona added to `.claude/agents/`; a new framework / runbook authored introducing a new activity not yet in Section 3; the operator's executive sponsor changes; an external audit firm engagement begins. |
| Standards referenced | ISO/IEC 27001:2022 A.5.2 (Information security roles and responsibilities); ISO/IEC 27001:2022 A.5.4 (Management responsibilities); ISO/IEC 27001:2013 A.6.1.1 (the 2013 predecessor for A.5.2 — Information security roles and responsibilities); ISO/IEC 27001:2013 A.7.2.1 (the 2013 predecessor for A.5.4 — Management responsibilities); RACI methodology — Responsible / Accountable / Consulted / Informed (no formal standards body; the RACI convention is a project-management practice consolidated from PMBOK Guide 7th edition + various ITIL 4 publications, used here for compliance-control mapping rather than project-management role allocation). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this matrix in a customer-facing
attestation. Role separation documented herein is procedural;
technological enforcement is per-role-not-per-person — the platform's
audit log captures actor IDs (per `tnv/audit_log.py`), not role IDs.**

This document is the platform's unified RACI matrix — a single
navigation hub mapping every activity-class in the platform's
operational, incident, periodic-compliance, per-change, per-tenant
lifecycle, and platform-governance surfaces to the role(s) that are
**R**esponsible (does the work), **A**ccountable (owns the outcome),
**C**onsulted (input solicited), and **I**nformed (kept in the loop).
It is the contract-level anchor a tenant auditor will reach for when
a CAIQ GRC-01 / GRC-02 / GRC-03 / GRC-06 question, a SIG Lite
Section G governance question, or a customer-RFP "show me your
responsibility matrix" RFP item names "RACI", "roles and
responsibilities", or "management responsibilities" by file type.

**Honest opening — small-team deployments collapse roles onto one
human.** A single Operator may concurrently hold the Operator role,
the Reviewer role (default per `compliance/frameworks/access_control_policy.md`
§2), AND the Operator IT lead role on the same Windows laptop. This
matrix documents the **conceptual separation** that an auditor needs
to see; the **technological enforcement** is per-role-not-per-person
(the audit log captures the actor's Windows `$env:USERNAME` and the
operator's declared `actor_principal`, regardless of which role
that person is performing in that moment). When the same person holds
multiple roles, the separation collapses to procedural-only — that
is the platform's permanent posture under the single-laptop shape,
and Section 7 makes the constraint explicit.

The matrix closes ISO/IEC 27001:2022 A.5.2 + A.5.4 from **Partial**
to **Implemented (basic)** as the matrix's primary anchor. The
"basic" definition: documented role taxonomy + activity catalog +
per-activity RACI mapping + management-commitments inventory +
honest scope statement. **Advanced** (not implemented, not on
roadmap) would mean automated workflow enforcement (e.g., approval
gates routed via ServiceNow / Jira; signed-off PR templates that
REQUIRE approval-matrix evidence before merge) — see Section 7.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines the platform's RACI (Responsible / Accountable /
Consulted / Informed) matrix at three levels:

- **Role taxonomy** — every role recognised by the platform's
  governance posture, grouped into platform-internal roles, governance
  / accountability roles, and agent personas (Section 2).
- **Activity catalog** — every activity the platform's framework +
  runbook + template corpus authors a procedure for, grouped by
  activity-class (Section 3).
- **Per-activity RACI** — the actual RACI tables, split by
  activity-class for readability (Section 4).

It also documents:

- **Management-responsibilities commitments** specific to A.5.4 (the
  platform-owner's seven enumerated commitments — Section 5).
- **Per-role descriptions + key-role designations** specific to A.5.2
  (Section 6).
- **Honest scope statement + document control** (Section 7).

### 1.2 RACI methodology — the four letters

- **R — Responsible**: the role that **does the work**. Multiple
  roles can be Responsible for the same activity (e.g., paired
  authoring). The R column is the role doing the typing / clicking /
  signing.
- **A — Accountable**: the role that **owns the outcome**. There
  should be **exactly ONE** Accountable role per activity (the
  classical RACI rule). In platform practice, the platform owner is
  Accountable for most platform-side activities (the legal entity
  offering the platform owns ultimate compliance posture); the
  operator is Accountable for operator-side execution activities; the
  tenant is Accountable for tenant-side decisions (e.g., per-tenant
  DPA acceptance).
- **C — Consulted**: the role whose **input is solicited** before the
  activity is completed. Consulted roles provide expertise but do not
  do the work or own the outcome.
- **I — Informed**: the role that is **kept in the loop** after the
  activity is completed. Informed roles are read-only stakeholders.

A blank cell means the role has no defined role in the activity.

### 1.3 In scope

- **Every framework + runbook + agreement + agent persona authored
  to date.** The matrix maps the activity catalog (Section 3) to the
  role taxonomy (Section 2); the activity catalog is sourced from
  the authored corpus, NOT invented for this matrix.
- **The 6 platform-internal roles per access-control policy §2**
  (Operator / Reviewer / Operator IT lead / Sales engineering /
  Tenant / Vendor sub-processor — Section 2.1).
- **The 4 governance / accountability roles** (Platform owner /
  Operator's executive sponsor / Counsel / External audit firm —
  Section 2.2).
- **The 9 agent personas in `.claude/agents/`** (architect /
  flight-ops / thermography / cv-ml / geospatial / backend /
  frontend / compliance / reviewer — Section 2.3).

### 1.4 Out of scope

- **The operator's own internal HR / HR-org-chart specifics.** Which
  human holds which platform role (which Windows user is the Operator,
  which one is the IT lead, which one is the executive sponsor) is
  operator-IT-team scope; the matrix maps to ROLES, not PERSONS.
- **Tenant-internal role assignments.** The tenant has its own
  RACI / responsibility matrix for its own operations; the platform
  does not interpret it. The "Tenant" row in this matrix is the
  contractual counter-party to the platform, not a per-tenant-employee
  decomposition.
- **Vendor-internal role assignments.** The "Vendor sub-processor"
  row is the contractual counter-party; vendor-internal staffing is
  the vendor's own scope.
- **Per-incident-instance assignment.** This matrix is the static
  template — the per-incident assignment (which specific person is
  paged at 02:00 for a specific P1) is recorded in the incident's
  postmortem per `compliance/runbooks/postmortem_template.md`, not
  here.

### 1.5 Honest scope — RACI matrix is a documentation deliverable

The matrix does NOT introduce:

- No new audit-log event types (the existing 21 `KNOWN_EVENT_TYPES`
  cover the activity surface; the matrix maps to existing audit
  events where applicable).
- No automated workflow enforcement (no ticketing-system routing; no
  approval-gate code; no required-approver checks in pre-merge).
- No new tooling.

What the matrix DOES introduce:

- A single document a tenant auditor can cite for "show me the role
  taxonomy + responsibility map", closing A.5.2 + A.5.4 in one
  artefact ("the twofer").
- A clear navigation hub from any activity-class (Section 3) to the
  role(s) responsible / accountable / consulted / informed
  (Section 4).
- An honest single-place statement of the small-team-deployment
  role-collapse posture (Section 7), so a tenant auditor expecting
  technological role separation gets the same answer as
  access-control policy §6 + change-management procedure §5.2 + this
  matrix's §7.2 in one place.

---

## Section 2 — Role taxonomy

The platform recognises **19 roles total**: 6 platform-internal +
4 governance / accountability + 9 agent personas. Each is one row
below with scope, identity source, and pre-existing-artefact density
(where applicable).

### 2.1 Platform-internal roles (6 — per access-control policy §2)

The 6 rows below mirror `compliance/frameworks/access_control_policy.md`
§2 verbatim in role name + identity-source columns. The "Primary
RACI footprint" column is this matrix's contribution.

| # | Role | Scope (paraphrased from access-control policy §2) | Identity source | Primary RACI footprint |
|---|---|---|---|---|
| 1 | **Operator** (flight crew + analyst) | Runs `tnv/*` pipelines; uses Streamlit review UI; emits audit-log events as `actor = "operator:<name>"` or system actor `actor = "tnv.<domain>.run"`; daily operations baseline. | Windows user account (`$env:USERNAME`). | Responsible for daily operations (Section 4.1) + most per-change operations (4.4) + most per-tenant-lifecycle execution steps (4.5). |
| 2 | **Reviewer** (default = Operator) | Approves / rejects detections via Streamlit UI; writes review-state sidecars; emits `review.state_changed` audit events. The reviewer-name is overridable per Streamlit sidebar for review-meeting workflows. | Same Windows account by default; Streamlit sidebar override for review-meeting workflows. | Responsible for detection review (Section 4.1 row 4) — the only activity where Reviewer is a distinct R column from Operator. |
| 3 | **Operator IT lead** (privileged) | Laptop admin; secrets-manager config; backup operations; PAM-broker administration; vendor API-key rotation; BitLocker recovery; pen-test engagement contract signing per access-control policy §6.5.1 inventory. | Operator IT team-issued elevated account (or same account in single-person teams). | Responsible for periodic compliance (Section 4.3) + per-change High-risk approvals (4.4 IT-lead-required rows) + per-tenant offboarding (4.5 last row); Consulted on most operational decisions. |
| 4 | **Sales engineering** (read-only) | Reads `compliance/*` + redacted audit logs to draft customer-facing artifacts (CAIQ / SIG / destruction-certificate copies); does NOT execute pipelines / approve detections / issue destruction certificates. Bound by NDA template per Section 2 recital 4. | Operator IT team-issued read-only account or git read-only token. | Responsible for per-tenant onboarding (Section 4.5 row 1) + per-tenant trigger-surface audit (4.5 row 3); Consulted on most tenant-facing artefact drafts. |
| 5 | **Tenant** (customer) | Read-only access to delivered artifacts via operator-chosen channel (email / SFTP / customer portal); NOT a platform identity; the tenant never authenticates to the platform. | Operator-chosen delivery channel; not a platform identity. | Accountable for tenant-side decisions (DPA execution, sub-processor list acceptance, deliverable receipt); Informed on most operational activities; Consulted on per-tenant change of channel / sub-processor / authorised-personnel list. |
| 6 | **Vendor sub-processor** (W&B, Databricks, etc.) | Read / write to cfg-flag-gated cloud sub-service data per `compliance/frameworks/cloud_service_governance.md` §4.1; bounded by per-tenant DPA + the NDA template per recital 1. | Vendor-issued API key (operator-managed; held in operator's chosen secrets manager). | Responsible for vendor-internal data handling; Informed on operator-side opt-in / disable; Consulted on attestation refresh (annual). |

### 2.2 Governance / accountability roles (4)

These four roles are the **accountability layer** that the
platform-internal roles execute under. They are not platform
identities — they are governance positions held by humans in the
operator IT team's broader organisation.

| # | Role | Scope | Identity source | Primary RACI footprint |
|---|---|---|---|---|
| 7 | **Platform owner** | The legal entity offering the platform. Signs supplier contracts (pen-test, audit firm engagements, insurance). Holds ultimate accountability for the platform's compliance posture. Per `compliance/runbooks/business_continuity_plan.md` §2 "Owner" column for compliance documentation + platform source code. | Corporate governance — typically a board / executive / sole proprietor. | **Accountable** for most platform-governance activities (Section 4.6) + every framework / runbook authoring (Section 4.6 row 1) + supplier-relationship contracts (4.3 row 3). Informed on operational activities. |
| 8 | **Operator's executive sponsor** | Per `compliance/runbooks/incident_response.md` §1.3 and §4.1 — the P1 escalation point and external-communication approver. May be the same human as the platform owner in small-team deployments. | Operator's corporate org chart. | **Accountable** on P1 incidents (Section 4.2 row 1) + IR-runbook external communication (4.2 row 3). Consulted on P2 incidents. Informed on P3 incidents. |
| 9 | **Counsel** (operator + platform owner + per-tenant) | Legal review for DPA / NDA / breach notifications / regulator inquiry. The roster is "operator's external counsel + platform owner's counsel + per-tenant counsel" per `compliance/runbooks/incident_response.md` §3 D.1 notification chain and §D.3 (litigation hold). | Operator's / platform owner's / tenant's chosen law firm or in-house counsel. | **Accountable** for DPA execution (Section 4.5 row 2), NDA execution (4.5 row 4), breach notifications above state-AG threshold (4.2 row 3 — Consulted-becomes-Accountable for legal review), regulator response (4.2 row 3). Consulted on most per-tenant lifecycle decisions. |
| 10 | **External audit firm** | SOC 2 / ISO 27001 auditor. **Not yet engaged** as of 2026-05-23 per `compliance/frameworks/independent_security_review_roadmap.md` §2 "Status summary" (0 / 6 review dimensions completed). Documented here as the placeholder accountability row for when an engagement begins. | Operator-platform-owner-engaged external firm; not on roster today. | **Accountable** for the audit itself when engaged (Section 4.3 row 3 — Consulted-becomes-Accountable). Informed on platform changes during an active audit engagement. **Currently a placeholder row** — the platform's audit-firm footprint is documented intent, not execution. |

### 2.3 Agent personas (9 — per `.claude/agents/*.md`)

The 9 agent personas in `.claude/agents/` are the **technical-domain
specialists** the platform's authoring workflow consults. They are
NOT human identities — they are Claude Code agent definitions that
the operator invokes when authoring code, ADRs, frameworks, runbooks,
or pre-merge review. Each persona's pre-existing-artefact density is
the number of files in `.claude/agents/`, ADRs, framework documents,
runbook documents, or model cards that the persona authored or is
documented as owning.

| # | Persona | Scope (one sentence) | Pre-existing artefact density (paraphrased) | Primary RACI footprint |
|---|---|---|---|---|
| 11 | **architect** | System-level design decisions; ADRs under `docs/adr/`; the cross-cutting data-flow diagrams; the build-vs-buy decision record. | Heavy — every non-trivial implementation is preceded by an ADR; the working agreements in `CLAUDE.md` are the persona's hard rules. | Responsible for ADR authoring (Section 4.6 row 4) + working-agreement updates (4.6 row 4). Consulted on most platform governance. |
| 12 | **flight-ops** | Mission planning; drone SDK integration (DJI MSDK/PSDK, MAVLink/PX4, Skydio); geofencing; RTK/PPK; per-domain flight patterns. | Per-domain mission patterns documented in `.claude/agents/flight-ops.md`; mission files under `missions/<site>/`. | Responsible for mission planning (NOT a row in §4 — out of compliance-RACI scope; the activity is operational not compliance-control); Consulted on pre-flight regulatory check. |
| 13 | **thermography** | Radiometric extraction; emissivity / Trefl compensation; ΔT severity per NETA / IEC / ASTM / ISO; per-camera-family modules under `thermography/extract/`. | Heavy — `thermography/{extract,classify,render,standards,calibration}/` is the persona's home directory; per-camera modules + per-domain severity classifiers + calibration logs. | Responsible for thermal-pipeline code (Section 4.4 row 1 sub-case). Consulted on cv-ml handoff. |
| 14 | **cv-ml** | Inspection models; training; inference; per-domain detection tasks (solar hotspot / substation corona / methane plume / agriculture NDVI). | Heavy — `ml/{training,inference,eval,cards}/<domain>/` is the persona's home directory; per-domain model cards under `ml/cards/<domain>/`. | Responsible for ML-pipeline code (Section 4.4 row 1 sub-case) + model_version promotion authoring (4.4 row 3). Consulted on thermography handoff. |
| 15 | **geospatial** | Orthos; photogrammetry; CRS; GIS exports; tile serving; STAC catalog. | Medium — `geo/pipelines/<domain>/` is the persona's home directory; sample exports under `geo/samples/`. | Responsible for geo-pipeline code (Section 4.4 row 1 sub-case). Consulted on photogrammetry-vendor decisions. |
| 16 | **backend** | APIs; queues; schemas; PostGIS migrations; integration glue; multi-tenancy enforcement at the schema layer. | Light today — the platform is single-laptop; the persona's API/queue/schema artefacts are mostly speculative / future-roadmap. | Responsible for backend code (Section 4.4 row 1 sub-case — future); Consulted on cross-domain integration. |
| 17 | **frontend** | Review UI; map views; mission planner UI; HTML report generation. | Medium — `frontend/` is the persona's home directory; Streamlit review UI + per-domain report templates. | Responsible for frontend code (Section 4.4 row 1 sub-case) + HTML report templates. Consulted on report layout. |
| 18 | **compliance** | Part 107 / NERC CIP / BVLOS / data classification frameworks + runbooks. The compliance agent persona authored every file under `compliance/frameworks/` + `compliance/runbooks/` + `compliance/agreements/` + `compliance/audit/` + `compliance/jurisdictions/` + `compliance/questionnaires/`. | Heaviest — the persona's home directory is the entire `compliance/` tree (30+ documents authored in the 2026-05-22 → 2026-05-23 follow-up cycle). | Responsible for framework / runbook authoring (Section 4.6 row 1) + customer-questionnaire response drafting. Accountable to the platform owner. |
| 19 | **reviewer** | Pre-merge security + correctness review per `.claude/agents/reviewer.md` rubric; the heart of the platform's change-management approval matrix per `compliance/runbooks/change_management_procedure.md` §5. | Light source surface (one persona file), but heavy enforcement surface (every PR routes through the persona's rubric). | Responsible for pre-merge review (Section 4.4 row 1 — every code change); the **only required reviewer** for Routine changes per change-management §5 approval matrix. Consulted on every High-risk change. |

### 2.4 Role-count verdict

**19 roles total** — 6 platform-internal + 4 governance + 9 agent
personas. The role counts are exact (verified against
access-control policy §2 for the 6; against `.claude/agents/*.md`
for the 9 — `architect`, `flight-ops`, `thermography`, `cv-ml`,
`geospatial`, `backend`, `frontend`, `compliance`, `reviewer`).

### 2.5 Honest framing — small-team role collapse

The matrix below documents the **conceptual separation** between roles.
A single human in a small-team deployment may hold:

- **Operator + Reviewer** simultaneously (default — same Windows
  account; the Streamlit sidebar override is the procedural
  separation when a review meeting brings a different reviewer
  to the keyboard).
- **Operator + Operator IT lead** simultaneously (single-person
  operator team; per access-control policy §6.2 honest scope
  statement and change-management procedure §5.2 procedural-only
  separation).
- **Operator + Sales engineering** simultaneously (small team
  drafting CAIQ responses + executing pipelines).
- **Platform owner + Operator IT lead + Operator + Reviewer +
  Sales engineering** simultaneously (sole-proprietor operator —
  the human wears all hats).

When roles collapse, **the audit log captures the actor's Windows
`$env:USERNAME` — not the role.** The separation is procedural;
the auditor's evidence is the documented procedure (this matrix)
+ the audit-log actor trail + the operator's quarterly access
review per access-control policy §5.2.

---

## Section 3 — Activity catalog

The activity catalog below is **grouped by activity-class**. Each
activity is a row in the corresponding §4 sub-matrix. The grouping
mirrors the platform's framework + runbook + template corpus.

### 3.1 Daily operations (6 activities → §4.1 sub-matrix)

1. **Flight execution** — RPIC flies the mission per the mission
   file generated by the `flight-ops` agent; geofencing + RTL altitude
   per `.claude/agents/flight-ops.md` hard rules; pre-flight
   regulatory check per `.claude/agents/compliance.md` "What you
   produce" item 1.
2. **Imagery ingest** — raw R-JPEG / SEQ / RTIFF / multispectral
   ingest into `<site_dir>/raw/`; `tnv/ingest_scrub.py` 6-field EXIF
   deny-list scrub at ingest before any platform extractor sees the
   file per `compliance/frameworks/privacy_pii_protection.md` §3.5;
   `ingest.exif_scrubbed` audit event emitted.
3. **Pipeline run** — `tnv/<domain>.py` orchestrator invocation
   per-domain (methane / solar / substation / agriculture);
   `pipeline.run_started` / `pipeline.run_completed` /
   `pipeline.run_failed` audit events; the publishability gate +
   NERC CIP gate + masking policy fire per the domain-specific
   pipeline.
4. **Detection review** — operator (as Reviewer) opens the Streamlit
   UI per `frontend/app.py`; accepts / rejects detections via the
   review-state sidecar at `<site_dir>/analysis/<domain>_review.json`;
   `review.state_changed` audit events emitted.
5. **Deliverable generation** — HTML report + XLSX / KML / GeoJSON
   per the per-domain punchlist; `deliverable.written` audit event;
   the publishability gate refuses non-`-prod` rows from `deliverable/`
   (publishable copy) and routes to `deliverable_unpublishable/`
   instead.
6. **Egress to tenant** — operator-mediated transmission to the
   tenant per the per-tenant DPA §11 fill-in (approved channels +
   recipient list); 8-item pre-flight egress checklist per
   `compliance/frameworks/data_leakage_prevention.md` §4.1;
   `deliverable.egressed` audit event.

### 3.2 Per-incident operations (4 activities → §4.2 sub-matrix)

1. **Incident detection** — operator notices the alert (file-tail
   agent forwarded a high-severity event into the operator IT
   team's monitoring backend per `compliance/frameworks/monitoring_activities.md`
   §5 alert-rule library) OR a threat-intel feed flagged a vendor
   breach affecting an active sub-processor OR a tenant POC notified
   the operator of a missed defect.
2. **IR runbook execution** — operator executes the appropriate
   sub-section of `compliance/runbooks/incident_response.md` §3 (per
   incident — A / B / C / D / E categories); 9-row per-incident
   structure (detection signal / severity / containment /
   investigation / notification chain / regulatory reporting /
   recovery actions / audit-trail preservation / postmortem
   trigger).
3. **Customer / regulator notification** — per the IR runbook §4
   notification matrix; ALWAYS operator-mediated; the platform
   produces draft language per the compliance agent persona's
   "draft report to operator" hard rule but NEVER auto-submits to
   any regulator.
4. **Postmortem** — operator + IT lead author the postmortem within
   the IR runbook's per-tier window (P1 = always required; P2 =
   conditional; P3 = optional) using `compliance/runbooks/postmortem_template.md`.

### 3.3 Periodic compliance (6 activities → §4.3 sub-matrix)

1. **Quarterly tenant access review** — Windows user account audit +
   git access audit + vendor sub-service opt-in audit + audit-log
   review for `review.state_changed` + `cloud_service.enabled` /
   `cloud_service.disabled` events per
   `compliance/frameworks/access_control_policy.md` §5.2.
2. **Annual attestation refresh for vendors** — per
   `compliance/frameworks/supplier_relationships.md` §4.2 annual
   attestation-refresh with 60-day expiry flag; affects W&B +
   Databricks Managed MLflow (Category 1) + secrets-manager (Cat 2)
   + PAM-tool (Cat 3) + SCA-tool (Cat 4) + monitoring backend
   (Cat 5) + cloud storage (Cat 6) + pen-test vendor (Cat 7) +
   audit firm (Cat 14) + insurance carrier (Cat 13) per the
   supplier register at `compliance/audit/supplier_register.md`.
3. **Pen-test engagement** — per
   `compliance/frameworks/independent_security_review_roadmap.md`
   §3 + §4; ANNUAL target frequency; 0 / 6 conducted to date;
   per Section 4 vendor-selection + Section 5 findings management;
   `external_review.finding_remediated` audit event when a finding
   is closed.
4. **SCA scan** — `bin/tnv-sca-scan.ps1` weekly per
   `compliance/frameworks/vulnerability_management.md` §3A;
   `dependency.cve_found` audit event with `status=open` /
   `status=remediated` / `status=suppressed`; CVSS v4 triage
   rubric Critical 48h / High 30d / Medium 90d / Low quarterly.
5. **Threat-intel feed review** — per
   `compliance/runbooks/threat_intelligence_consumption.md` §3.2
   (daily review business hours; 15-30 minutes) + §3.4 (weekly
   digest) + §3.5 (quarterly review) + §3.6 (annual review).
6. **Audit-log archival** — per `compliance/audit_log_retention.md`
   retention matrix (10-year base + lifecycle-bound life-of-platform
   for the 7 lifecycle-bound events); operator IT team executes
   the archival to write-once / object-lock storage per
   `compliance/frameworks/monitoring_activities.md` §3.6.

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
The six periodic-compliance activities above (plus IR + BCP drills
from §3.2 + privacy + DPA review surfaces) are consolidated into a
single unified procedure at
`compliance/runbooks/quarterly_self_assessment.md` (v1.0,
2026-05-23). The runbook is the platform-side procedure that the
§4.3 sub-matrix rows execute on a Q1 / Q2 / Q3 / Q4 schedule with
deadlines on the 15th of the month following quarter-end; Q4
doubles as the annual-cycle handoff with Platform owner co-lead.

### 3.4 Per-change operations (6 activities → §4.4 sub-matrix)

1. **Source-code change** — first-party `tnv/`, `frontend/`, `ml/`,
   `thermography/`, `geo/`, `backend/`, `tests/`, `scripts/`, `bin/`;
   per change-management procedure §6.1 (Category 1).
2. **Dependency upgrade** — `requirements.txt` line bump per
   change-management procedure §6.2 (Category 2);
   `compliance/frameworks/vulnerability_management.md` §3C patch
   workflow; risk-tier escalates to Critical if CVSS v4 ≥9.0 OR
   CISA-KEV match.
3. **Model_version promotion** — `scaffold → candidate → shadow → prod`
   per `ml/inference/<domain>/_version.py`; change-management
   procedure §6.3 (Category 3); High-risk per default; per-domain
   ADR required.
4. **Compliance doc change** — anything under `compliance/` and
   `docs/compliance/`; change-management procedure §6.4 (Category 4);
   default Routine, escalates to Standard if material wording change.
5. **ADR** — `docs/adr/NNNN-<slug>.md` per change-management
   procedure §6.6 (Category 6); `architect` agent's primary output.
6. **Vendor sub-service opt-in / disable** — per
   `compliance/frameworks/cloud_service_governance.md` §4.1
   (enablement) + §4.2 (disablement); `cloud_service.enabled` /
   `cloud_service.disabled` audit event + per-tenant counter-signed
   opt-in form at `compliance/agreements/cloud_service_opt_in_template.md`.

### 3.5 Per-tenant lifecycle (6 activities → §4.5 sub-matrix)

1. **Tenant onboarding** — sales engineering drafts the per-tenant
   onboarding artefacts per
   `compliance/audit/per_tenant_onboarding_checklist.md`; operator IT
   team provisions the per-tenant directories + git access where
   applicable; counsel reviews the DPA per the privacy framework
   §4.3 EU/UK onboarding checklist where applicable.
2. **Per-tenant DPA execution** — `compliance/agreements/data_processing_addendum_template.md`
   counter-signature; counsel reviews per-tenant per privacy
   framework §4 jurisdiction mapping; per-tenant fill-in for
   §6.2 privacy framework reference + §10 cloud sub-services +
   §11 DLP egress channels.
3. **Per-tenant trigger-surface audit** — sales engineering
   refreshes `compliance/audit/per_tenant_trigger_surface.md` at
   tenant onboarding + at every annual DPA review.
4. **Per-tenant NDA execution** — `compliance/agreements/non_disclosure_agreement_template.md`
   counter-signature per the 5 engagement forms (sub-processor /
   customer-tenant trial / pen-test / sales-engineering / advisory);
   filed at `compliance/agreements/ndas/<NDA-reference-ID>.md`.
5. **Sub-processor list delivery** — operator delivers the per-tenant
   sub-processor list from `compliance/agreements/sub_processor_list_template.md`
   filled per the supplier register at `compliance/audit/supplier_register.md`.
6. **Tenant offboarding / destruction certificate** — per
   `compliance/runbooks/operator_scheduled_deletion_procedure.md`
   (9 sections — trigger / scope / retention exceptions / execute /
   `data.destroyed` events / verify / certificate / deliver /
   audit-trail review); the destruction certificate template at
   `compliance/agreements/destruction_certificate_template.md`
   (8 sections + Annex A scope manifest).

### 3.6 Platform governance (5 activities → §4.6 sub-matrix)

1. **Framework / runbook authoring** — the compliance agent
   persona's heaviest output; the `compliance/frameworks/` +
   `compliance/runbooks/` + `compliance/agreements/` corpus.
2. **Audit-log event registry change** — `tnv/audit_log.py::KNOWN_EVENT_TYPES`
   addition / removal / schema-version bump; change-management
   procedure §6.5 (Category 5); High-risk default.
3. **pytest invariant suite maintenance** — `tests/test_invariants.py`
   140 tests covering tenant isolation (24 cases), schema lock,
   publishability gate, path resolution, review-state atomic write,
   audit-log append-only contract (section H), masking deep-walk
   coverage, the 21-event `KNOWN_EVENT_TYPES` registry expectation.
4. **Working agreement update** — `CLAUDE.md` working agreements
   1-7 (read before write; tenant isolation; geolocation mandatory;
   model version + CRS; audit log; reviewer before done — and the
   per-agent persona consistency); change-management procedure
   §6.7 (Category 7 — ADR-equivalent surface).
5. **Training smoke tests** — `tests/test_training_smoke.py` (20
   tests; 6 training scripts × 3 variants — smoke / wandb-on /
   mlflow-on — plus 2 agriculture backward-compat-bridge tests).
   Added 2026-05-23 thirty-third follow-up. The `cv-ml` agent owns
   the suite (R) because the assertions are about the training-loop
   structure, not the compliance surface; the Operator is C as the
   developer applying cfg-flag changes that the smoke tests will
   regression-catch; the Platform owner is A as for all platform-
   governance rows. Skipped cleanly when torch is absent from the
   venv (the platform's compliance-only laptop snapshots strip torch
   to keep the install minimal).

---

## Section 4 — The RACI matrices

Each sub-matrix below is **one activity-class** from Section 3. Rows
are activities; columns are roles (selected per activity-class to
keep cells ≤ 12). Cells are **R / A / C / I** or blank. After each
table is a 2-3 line interpretation note.

### 4.1 Daily operations matrix

Selected columns: Operator / Reviewer / Operator IT lead /
Sales engineering / Tenant / Platform owner / `frontend` agent /
`backend` agent.

| Activity | Operator | Reviewer | Operator IT lead | Sales engineering | Tenant | Platform owner | `frontend` agent | `backend` agent |
|---|---|---|---|---|---|---|---|---|
| 1. Flight execution | **R** | — | I (if vendor SDK breakage) | — | I (mission scope confirmed) | A | — | — |
| 2. Imagery ingest | **R** | — | I (if backup storage involved) | — | — | A | — | C (if backend ingest API path involved) |
| 3. Pipeline run (`tnv/<domain>`) | **R** | I | I (if vendor sub-service involved) | — | — | A | — | C (when modifying `tnv/`) |
| 4. Detection review (review-state sidecar) | I (if Operator = Reviewer) | **R** | — | — | I (results visible in delivered artefact) | A | C (UI hosts the review action) | — |
| 5. Deliverable generation (HTML + XLSX / KML) | **R** | I | — | C (drafts report narrative for tenant-facing artefact) | I | A | **R** (report layout owner) | C (data shape) |
| 6. Egress to tenant | **R** | — | C (if channel requires IT-team-configured DLP gate) | C (if recipient list amendment requested) | A (the tenant is the recipient — accountable for receipt) | I (post-egress notification) | — | — |

**Interpretation.** The Operator carries the R column on every daily
operation row except Detection review (where the Reviewer role is
the distinct R — typically the same person, separated procedurally
by the Streamlit sidebar override). The Platform owner is Accountable
on every row except row 6 (where the Tenant is the recipient of
record); this is the access-control policy §2 contract — the
platform-owner owns the outcome; the tenant is the contractual
counter-party for delivery. The `backend` agent appears as C on
rows 2 / 3 / 5 only when modifying the data-shape contract; daily
operations otherwise do not consult the backend persona.

### 4.2 Per-incident operations matrix

Selected columns: Operator / Operator IT lead / Compliance lead
(= `compliance` agent in proxy) / Platform owner / Executive sponsor /
Counsel / Tenant / External audit firm / `compliance` agent /
`reviewer` agent.

| Activity | Operator | Operator IT lead | Compliance lead | Platform owner | Executive sponsor | Counsel | Tenant | External audit firm | `compliance` agent | `reviewer` agent |
|---|---|---|---|---|---|---|---|---|---|---|
| 1. Incident detection | **R** | C (if cyber-class, per IR §C) | I | I | I (P1 only — within 1 hr per IR §2) | — | I (if tenant-impacting) | — | — | — |
| 2. IR runbook execution (per IR §3 A / B / C / D / E) | **R** | **R** (cyber-class incidents per IR §C) | C | A | A (P1 only — IR §2 escalation point) | C (P1 / P2 — legal review of containment options) | I (P1 / P2 if tenant-impacting) | — | C (procedure interpretation) | — |
| 3. Customer / regulator notification | C (provides incident facts) | C | **R** (drafts language per compliance agent "draft report to operator" rule) | A | A (final external-comms approver per IR §4.1 judgement calls) | **R** (regulator-facing language) | I (notified per IR §4 matrix) | — | C (regulatory-anchor language) | — |
| 4. Postmortem | **R** (per IR §3 step 9) | **R** (jointly per BCP §3 + IR §C runbooks) | C | A | I (P1 only) | I (litigation-hold-implicated postmortems only — IR §D.3) | I (if tenant-impacting; redacted summary per DPA §8) | — | C (template) | C (if change required from postmortem actions) |

**Interpretation.** P1 escalation is the only path that surfaces
the Executive sponsor as an Accountable role (per IR §2.1 on-call
posture — the platform's executive sponsor is the P1 external-comms
approver). Counsel becomes Responsible (alongside the Compliance
lead) for any regulator-facing language — a deliberate split from
the operator/owner-driven internal track. The External audit firm
column is blank across all four rows; per-incident operations do
not currently involve the audit firm (the firm engagement is a
periodic-compliance activity per §4.3 row 3).

### 4.3 Periodic compliance matrix

Selected columns: Operator / Operator IT lead / Sales engineering /
Platform owner / Counsel / External audit firm / `reviewer` agent /
`compliance` agent.

| Activity | Operator | Operator IT lead | Sales engineering | Platform owner | Counsel | External audit firm | `reviewer` agent | `compliance` agent |
|---|---|---|---|---|---|---|---|---|
| 1. Quarterly tenant access review (per access-control policy §5.2) | C (operator-side audit-log review) | **R** (Windows account + git audit + vendor sub-service opt-in audit) | I | A | — | — | — | C (procedure interpretation) |
| 2. Annual attestation refresh for vendors (per supplier-relationships §4.2) | C (Categories 8 / 9 / 10 — drone / sensor / photogrammetry) | **R** (Categories 1 / 2 / 3 / 5 / 6 — cloud / secrets / PAM / monitoring / storage) | C (Categories 7 / 14 — pen-test / audit firms — drafts comms) | A (Categories 7 / 13 / 14 — pen-test / insurance / audit firms) | C (contract terms) | I (when an active engagement is in place) | — | C (vendor risk criteria) |
| 3. Pen-test engagement (per independent-security-review-roadmap §3 + §4 + §5) | I (post-engagement findings remediation routes to operator per §5) | C (engagement logistics) | C (engagement comms drafting) | **R** + A (contract signing per access-control policy §6.5.1 row 7) | **R** (engagement contract terms + per-tenant NDA per roadmap §4.0.1) | **R** (the pen-test itself when engaged) | C (post-engagement code-review findings triage) | C (findings-management procedure per §5) |
| 4. SCA scan (`bin/tnv-sca-scan.ps1`) | **R** (weekly scan + triage) | I (Critical CVE escalation only) | — | A | — | — | C (post-scan code-review for remediation PRs) | C (cadence + triage rubric) |
| 5. Threat-intel feed review (per TI runbook §3.2 / §3.4 / §3.5 / §3.6) | **R** (daily review per §3.2; weekly digest per §3.4) | C (quarterly review per §3.5 — joint with compliance lead) | — | A (annual review per §3.6) | — | — | — | C (escalation matrix per §4) |
| 6. Audit-log archival (per audit-log-retention matrix) | I | **R** (write-once / object-lock storage per monitoring-activities §3.6) | — | A | — | — | — | C (retention class interpretation) |

**Interpretation.** The Operator IT lead is the most-active R column
in periodic compliance — quarterly access review, vendor attestation
refresh for Categories 1-6, audit-log archival, post-scan Critical
CVE escalation. The Platform owner is Accountable on every row except
row 4 (where the Operator is Accountable for weekly SCA — the
weekly cadence is operator-led, not platform-owner-led). The pen-test
engagement (row 3) is the only row where Counsel and the External
audit firm both surface as R columns — when an engagement is active,
the firm does the test and counsel anchors the engagement contract.

### 4.4 Per-change operations matrix

Selected columns: Operator / Operator IT lead / Platform owner /
Counsel / `architect` agent / `reviewer` agent / `compliance` agent /
`cv-ml` agent / `thermography` agent / Tenant.

| Activity | Operator | Operator IT lead | Platform owner | Counsel | `architect` agent | `reviewer` agent | `compliance` agent | `cv-ml` agent | `thermography` agent | Tenant |
|---|---|---|---|---|---|---|---|---|---|---|
| 1. Source-code change (Category 1) | **R** (as developer) | — | A | — | C (architectural choices) | **R** (pre-merge review per change-mgmt §5 approval matrix) | C (if compliance surface touched — masking / audit-log / NERC CIP gate / publishability) | C (if `ml/`-touching) | C (if `thermography/`-touching) | — |
| 2. Dependency upgrade (Category 2) | **R** (per vulnerability-mgmt §3C patch workflow) | C (if CVSS v4 ≥7.0 — High-risk tier escalation) | A | — | C (if architectural impact) | **R** (pre-merge review) | C (CVE + KEV interpretation) | — | — | — |
| 3. Model_version promotion (Category 3 — High-risk) | **R** | C (High-risk tier — IT lead approval per change-mgmt §5) | A | — | C (ADR required per change-mgmt §6.3) | **R** (pre-merge review) | C (NERC CIP / publishability impact) | **R** (ML pipeline owner) | C (if thermal-pipeline-bound model — substation / solar) | — |
| 4. Compliance doc change (Category 4) | **R** (drafting + commit) | I | A | C (if DPA / NDA / per-tenant artefact) | — | **R** (pre-merge review) | **R** (the compliance agent persona's home directory) | — | — | I (if customer-facing change) |
| 5. ADR (Category 6) | **R** (per architect persona "Definition of done") | — | A | — | **R** (the architect persona's primary output) | C (pre-merge review of the ADR itself) | C (if compliance-impacting ADR) | C (if ML-impacting) | C (if thermal-impacting) | — |
| 6. Vendor sub-service opt-in / disable (Category 7 / 8) | **R** (per cloud-service-governance §4.1 enablement / §4.2 disablement) | **R** (High-risk + per-tenant DPA approval surface) | A | C (per-tenant DPA §10 fill-in counter-signature) | — | **R** (pre-merge review of the cfg-flag change) | C (vendor attestation + per-tenant opt-in form review) | C (if W&B or MLflow-impacting cfg flag) | — | A (per-tenant counter-signature) |

**Interpretation.** The `reviewer` agent is the only column with R on
all six rows — every code-or-config change passes through the
reviewer-agent rubric per change-management §5 approval matrix
(Routine = reviewer agent only). The Tenant column is the **dual
Accountable** on row 6 — the per-tenant DPA counter-signature is
the tenant's accountability anchor for cloud sub-service opt-in.
Counsel surfaces as C only on tenant-or-DPA-touching changes (rows
4 and 6); routine code / dep / model changes do not consult
counsel.

### 4.5 Per-tenant lifecycle matrix

Selected columns: Operator / Operator IT lead / Sales engineering /
Platform owner / Counsel / Tenant / Vendor sub-processor /
`compliance` agent / `reviewer` agent / `architect` agent.

| Activity | Operator | Operator IT lead | Sales engineering | Platform owner | Counsel | Tenant | Vendor sub-processor | `compliance` agent | `reviewer` agent | `architect` agent |
|---|---|---|---|---|---|---|---|---|---|---|
| 1. Tenant onboarding (per per-tenant onboarding checklist) | C (operational scoping) | C (per-tenant directory + git access provisioning) | **R** (onboarding artefacts + customer-questionnaire responses) | A | C (DPA review per privacy-framework §4 jurisdiction mapping) | A (counter-signature) | I (if cloud sub-service involved) | C (onboarding-checklist interpretation) | — | — |
| 2. Per-tenant DPA execution | C (operational facts) | I | C (drafting per template) | **R** (signs on behalf of platform owner) | **R** + A (legal review + counter-signature) | A (tenant counter-signature) | — | C (DPA-template clauses) | — | — |
| 3. Per-tenant trigger-surface audit (per `compliance/audit/per_tenant_trigger_surface.md`) | C (operational scoping) | I | **R** (drafting + annual refresh) | A | C (annual DPA review) | I (annual artefact) | — | C (privacy framework §2 9-class inventory mapping) | — | — |
| 4. Per-tenant NDA execution (per NDA template) | I (operational impact) | I | C (drafts per Section 14 metadata fill-in) | **R** + A (signs the mutual NDA on behalf of platform owner) | **R** + A (legal review + per-tenant per-engagement amendment review) | A (counter-signature where tenant is counter-party) | A (counter-signature where vendor is counter-party) | C (NDA template Section 2 recital selection) | — | — |
| 5. Sub-processor list delivery (per sub-processor list template) | **R** (per-tenant delivery) | C (supplier register source of truth) | C (per-tenant fill-in drafting per onboarding checklist) | A | — | A (recipient counter-signature) | I (vendors named in the list) | C (template structure) | — | — |
| 6. Tenant offboarding / destruction certificate (per scheduled-deletion runbook + destruction-certificate template) | **R** (executes destruction per runbook Sections 2 / 3 / 4 / 5 / 6) | **R** (witness attestation per certificate template §5.2) | C (delivers certificate to recipient per certificate template §8.1 / §8.2) | A | C (statutory-retention + litigation-hold exceptions per runbook §3.1 / §3.2) | A (recipient acknowledgement per certificate template §5.3) | I (if vendor data export step required per cloud-service governance §4.2 step 3) | C (NIST SP 800-88 Rev 1 + retention class interpretation) | — | — |

**Interpretation.** Counsel is the **dual R + A** on rows 2 and 4
(per-tenant DPA + per-tenant NDA) — legal-review activities where
the legal opinion IS the work product, not a consult. The Tenant
column is Accountable on rows 1 / 2 / 4 / 5 / 6 (the counter-signature
points); the Platform owner is Accountable on every row (the
platform-side accountability anchor). The Vendor sub-processor row
only surfaces as A on row 4 (NDA execution where the vendor is the
counter-party — per supplier-relationships §4.1 step 3 universal
High-risk supplier contract terms include the NDA per the
twenty-fourth follow-up).

### 4.6 Platform governance matrix

Selected columns: Operator / Operator IT lead / Platform owner /
Counsel / `architect` agent / `compliance` agent / `reviewer` agent /
External audit firm / Tenant / Sales engineering.

| Activity | Operator | Operator IT lead | Platform owner | Counsel | `architect` agent | `compliance` agent | `reviewer` agent | External audit firm | Tenant | Sales engineering |
|---|---|---|---|---|---|---|---|---|---|---|
| 1. Framework / runbook authoring | **R** (as operator-author when invoking the compliance agent) | C (operator-IT-team scope interpretation) | A (legal-entity-of-record for the platform's commitments) | C (any DPA / NDA / breach-language-touching framework) | C (if architectural framing required) | **R** (the compliance agent's primary output) | **R** (pre-merge review of every framework / runbook commit) | — | I (annual review surface — DPA-attestable artefacts) | C (customer-questionnaire alignment) |
| 2. Audit-log event registry change (`KNOWN_EVENT_TYPES`) — High-risk per change-mgmt §6.5 | **R** (the operator-as-developer authoring the registry change) | **R** (High-risk tier — IT lead approval per change-mgmt §5) | A | — | C (if cross-cutting schema implications) | C (event-type interpretation against retention matrix + privacy framework) | **R** (pre-merge review) | — | — | — |
| 3. pytest invariant suite maintenance (`tests/test_invariants.py` — 140 tests) | **R** (the operator-as-developer authoring the test changes) | I | A | — | C (if architectural invariants added) | C (if compliance-surface invariants added — tenant isolation / publishability / classification) | **R** (pre-merge review) | I (if SOC 2 / ISO 27001 audit engagement in progress) | — | — |
| 4. Working agreement updates (`CLAUDE.md` working agreements 1-7) | I | I | A | — | **R** (the architect persona's primary output) | C (cross-reference to compliance-side hard rules) | C (if reviewer-agent rubric impacted) | — | — | — |
| 5. Training smoke tests (`tests/test_training_smoke.py` — 20 tests; thirty-third follow-up 2026-05-23) | C (operator-as-developer applying cfg-flag changes the smoke tests regression-catch) | I | A | — | — | I (Section N companion text refers to the smoke tests; no compliance-surface assertions inside the file) | **R** (pre-merge review of the smoke-test additions and any cfg-flag changes the suite gates) | — | — | — |

**Interpretation.** The Platform owner is Accountable on every
platform-governance row — this is the A.5.4 management-responsibilities
anchor (Section 5 elaborates). The `compliance` agent and the
`reviewer` agent are jointly R on row 1 (framework authoring) — the
compliance agent drafts the framework; the reviewer agent reviews
the resulting commit. The `architect` agent is R on row 4 (working
agreement updates) — this is the architect persona's primary output
per `.claude/agents/architect.md` "Definition of done". Row 5
(training smoke tests, added 2026-05-23 thirty-third follow-up) is the
only row where the `cv-ml` agent persona is the de-facto R owner; the
matrix's selected columns do not include `cv-ml` (cv-ml is not a
platform-governance persona on every other row), so the row records
the Operator as the developer-side C and notes the cv-ml ownership in
§3.6 narrative item 5.

---

## Section 5 — Management responsibilities (A.5.4-specific)

Per the ISO/IEC 27001:2022 A.5.4 control objective ("Management
shall require all personnel to apply information security in
accordance with the established information security policy, topic-
specific policies, and procedures of the organization"), the
platform owner commits to the following **seven enumerated
responsibilities**. Each is mapped to its specific platform-side
anchor; the matrix in Section 4 documents the per-activity allocation.

### 5.1 Commitment 1 — Direction and support

**Provide direction and support for information security in
accordance with business requirements.**

- **Platform-side anchor**: `CLAUDE.md` working agreements 1-7 (the
  platform-wide direction — read before write; tenant isolation;
  geolocation mandatory; model version + CRS; long jobs in queue;
  audit log everything; reviewer before declaring work done). The
  working agreements are auto-loaded into every Claude Code session
  per `CLAUDE.md` line 3 — the operator-as-developer cannot proceed
  on any platform-side activity without the direction in scope.
- **Platform-owner role**: Accountable on every Section 4 sub-matrix
  Platform-owner column (every row has Platform owner = A unless the
  Tenant is the counter-party of record per §4.5 lifecycle activities).

### 5.2 Commitment 2 — Information security policy framework

**Establish the information security policy framework.**

- **Platform-side anchor**: the **14 frameworks** authored to date
  in `compliance/frameworks/`:
  - `iso_27001_control_map.md` (the cross-walk anchor)
  - `access_control_policy.md` (A.5.15 / A.5.16 / A.5.17 / A.5.18 /
    A.8.2 / A.8.3 / A.8.5)
  - `cloud_service_governance.md` (A.5.23)
  - `data_leakage_prevention.md` (A.8.12)
  - `independent_security_review_roadmap.md` (A.5.35 / A.18.2.1)
  - `monitoring_activities.md` (A.8.16)
  - `privacy_pii_protection.md` (A.5.34 / A.18.1.4)
  - `raci_matrix.md` (A.5.2 / A.5.4 — THIS file)
  - `soc2_type_ii_scope.md` (SOC 2 sister scoping document)
  - `supplier_relationships.md` (A.5.19 / A.5.20 / A.5.21 / A.5.22)
  - `vulnerability_management.md` (A.8.8)
- **Platform-owner role**: A on every framework-authoring activity
  (§4.6 row 1) — the platform owner owns the policy-framework
  outcome.

### 5.3 Commitment 3 — Allocate resources for information security

**Allocate sufficient resources (people, time, budget) for
information security activities.**

- **Honest scope**: the platform is a small operator with a
  documentation-grade compliance posture. **Explicit-budget items
  identified to date**:
  - Pen-test engagement (per
    `compliance/frameworks/independent_security_review_roadmap.md`
    §7.3 "Budget and timeline — honest about cost"). 0 / 6 review
    dimensions conducted; budget not yet committed.
  - External audit firm engagement (SOC 2 Type II / ISO 27001
    certification). 0 / 2 conducted; budget not yet committed.
- **Implicit resourcing**: operator labour (the compliance agent
  persona's heavy authoring workload — 30+ framework / runbook /
  template documents authored in the 2026-05-22 → 2026-05-23
  follow-up cycle); operator IT team labour (Windows / IdP /
  backup / PAM / secrets-manager / monitoring backend
  configuration); platform-owner labour (contract signing,
  attestation review, executive-sponsor escalation).
- **Platform-owner role**: A on §4.3 row 3 (pen-test engagement) +
  row 2 (annual attestation refresh — vendor contract resourcing).

### 5.4 Commitment 4 — Communicate the importance of information security

**Communicate the importance of effective information security
management to personnel.**

- **Platform-side anchor**: `CLAUDE.md` working agreements 1-7
  reproduced at the top of every Claude Code session — the
  operator-as-developer reads the working agreements before every
  task. The `reviewer` agent persona + the `compliance` agent
  persona each carry hard rules that are themselves the
  importance-communication mechanism (the reviewer agent BLOCKS
  merges with critical findings; the compliance agent VETOES
  flight plans where regulatory thresholds are missed).
- **Cross-references**: the agent personas in `.claude/agents/`
  (9 personas — Section 2.3) each carry "Hard rules" sections
  enforced at the agent-invocation surface; the operator cannot
  invoke `reviewer` and ignore its verdict; the operator cannot
  invoke `compliance` and ignore its VETO.

### 5.5 Commitment 5 — Integrate information security objectives with platform processes

**Ensure information security objectives are integrated with the
organization's processes.**

- **Platform-side anchor**: the **24 pytest invariants** locking
  the platform's core security posture in `tests/test_invariants.py`:
  - **Tenant isolation** — 24 parametrised rejection cases across
    the four domains (methane / solar / substation / agriculture)
    per `_ISOLATION_CASES` and analogous lists per domain.
  - **Publishability gate** — every domain's `_is_publishable_model_version`
    refuses non-`-prod` model versions in `deliverable/` (routes
    to `deliverable_unpublishable/` instead).
  - **Classification gates** — substation BCSI / CEII +
    agriculture farmer-confidential defaults enforced at the
    dataclass `__post_init__` level.
  - **Schema lock** — the 21-event `KNOWN_EVENT_TYPES` registry
    expectation in
    `test_audit_log_known_event_types_documented`.
  - **Audit-log append-only contract** — Section H of the pytest
    suite (atomic per-line write, flush on every event,
    append-only path).
- **Honest verdict**: 140 / 140 tests passing as of 2026-05-23 —
  the information-security objectives are technologically
  enforced at the dataclass + invariant-suite level.

### 5.6 Commitment 6 — Promote continual improvement

**Promote continual improvement of the information security
management system.**

- **Platform-side anchor**: `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  — the 24 follow-up sections (the first follow-up authored
  2026-05-22; the twenty-fifth follow-up authored 2026-05-23 by
  this matrix) document the continual-improvement cycle from
  the initial 2026-05-22 audit through the
  framework-authoring sprints that closed Partial / Gap controls
  to Implemented (basic).
- **Continuous-improvement signal**: with this matrix's authoring,
  the audit document carries **25 follow-up sections**, each one
  closing a named gap (Partial → Implemented basic, or Gap →
  Implemented basic, or Operator-dependent → Implemented basic)
  per the follow-up's specific deliverable.
- **Platform-owner role**: A on every follow-up's deliverable;
  the follow-ups are the platform-owner's continual-improvement
  evidence trail.

### 5.7 Commitment 7 — Provide authority

**Provide the Operator + IT lead with sufficient authority to
execute information-security responsibilities.**

- **Platform-side anchor**: Section 4 of THIS matrix — the
  Section 4.5 (per-tenant lifecycle) sub-matrix documents the
  per-activity authority delegation from the Platform owner (A)
  to the Operator + Operator IT lead (R columns).
- **Specific delegations**:
  - The Operator IT lead is R on §4.3 rows 1 / 2 / 6 (quarterly
    access review + annual attestation refresh Categories 1-6 +
    audit-log archival) — privileged-operations authority
    delegated per access-control policy §6.5.
  - The Operator is R on §4.1 rows 1-6 (every daily operation)
    + §4.4 rows 1 / 2 / 4 / 5 / 6 (most per-change operations)
    + §4.5 rows 5 / 6 (sub-processor list delivery +
    tenant-offboarding execution) — operational authority
    delegated per access-control policy §2.
  - The `compliance` agent persona is consulted (C) on every
    compliance-surface decision — the persona's hard rules in
    `.claude/agents/compliance.md` are themselves a documented
    authority statement (the persona can VETO a flight plan;
    the operator treats the verdict as binding).

---

## Section 6 — Information security roles (A.5.2-specific)

Per the ISO/IEC 27001:2022 A.5.2 control objective ("Information
security roles and responsibilities shall be defined and
allocated according to the organization's needs"), this section
documents concrete role assignments. Each role appears with name +
reporting line + primary responsibilities (3-5 bullets) +
cross-reference. Key roles (succession-planning-relevant) are flagged.

### 6.1 Platform-internal roles (6)

#### 6.1.1 Operator (flight crew + analyst)
- **Reporting line**: Platform owner (operator's IT team in
  operationally-distinct deployments; sole proprietor in single-person
  deployments).
- **Primary responsibilities**:
  - Execute flights per the `flight-ops` agent's mission file
    + the `compliance` agent's pre-flight regulatory check.
  - Run `tnv/*` pipelines per the per-domain orchestrator.
  - Trigger publishability + masking + NERC CIP + audit-log
    events per the platform's framework corpus.
  - Coordinate with Sales engineering on customer-facing
    artefacts (CAIQ / SIG responses; per-tenant onboarding).
- **Cross-references**: `compliance/frameworks/access_control_policy.md`
  §2 Operator row; `compliance/runbooks/change_management_procedure.md`
  §5 approval matrix Operator column.
- **Succession planning**: not a key role (operator turnover is
  expected; the role is documented procedural).

#### 6.1.2 Reviewer (default = Operator)
- **Reporting line**: same as Operator (default same person).
- **Primary responsibilities**:
  - Accept / reject detections via Streamlit UI.
  - Write review-state sidecars + emit `review.state_changed` events.
  - Override reviewer-name via Streamlit sidebar for
    review-meeting workflows.
- **Cross-references**: access-control policy §2 Reviewer row;
  `frontend/review_data.py:269` reviewer parameter.
- **Succession planning**: not a key role.

#### 6.1.3 Operator IT lead (privileged) — **KEY ROLE**
- **Reporting line**: Platform owner (operator's IT team head in
  deployments with an organisational IT function).
- **Primary responsibilities**:
  - Operate the operator's chosen PAM tool per access-control
    policy §6.5.
  - Configure the secrets-manager-of-record per
    access-control policy §3.6.
  - Execute backup + restore per BCP §3.
  - Rotate vendor API keys per the supplier-relationships
    framework §4.2 annual refresh.
  - Sign witness attestations on destruction certificates per
    the destruction-certificate template §5.2.
- **Cross-references**: access-control policy §2 + §6.2 + §6.5;
  change-management procedure §5 IT lead column.
- **Succession planning**: **KEY ROLE — documented succession plan
  required**. Per access-control policy §6.5.1 inventory: the IT
  lead holds the keys (laptop admin, secrets, BitLocker recovery,
  vendor credentials, backup, PAM). Loss of the IT lead without a
  documented successor is a P1 BCP risk per BCP §8 honest scope.
  Succession plan: documented in
  `<TODO: assign>` (the BCP's "Document owner" field carries the
  named successor; refresh annually at every quarterly access
  review per access-control policy §5.2).

#### 6.1.4 Sales engineering (read-only)
- **Reporting line**: Platform owner (in small teams, may be the
  same human as the Operator).
- **Primary responsibilities**:
  - Draft customer-facing questionnaire responses (CAIQ + SIG
    + custom RFPs).
  - Coordinate per-tenant onboarding artefacts.
  - Maintain redacted audit-log exports for customer access
    requests.
  - Coordinate destruction-certificate delivery per the
    destruction-certificate template §8.
- **Cross-references**: access-control policy §2 Sales
  engineering row; NDA template Section 2 recital 4
  (sales-engineering presentation engagement form).
- **Succession planning**: not a key role.

#### 6.1.5 Tenant (customer)
- **Reporting line**: tenant's own internal authority (not the
  platform's chain of command).
- **Primary responsibilities**:
  - Counter-sign the per-tenant DPA + NDA + sub-processor list.
  - Designate authorised principals per `compliance/agreements/<tenant>.yaml`.
  - Receive deliverables per the operator-chosen channel.
- **Cross-references**: access-control policy §2 Tenant row;
  DPA template §0 (Parties) + §1 (Definitions).
- **Succession planning**: not a key role (tenant-internal
  decisions are tenant's scope).

#### 6.1.6 Vendor sub-processor
- **Reporting line**: vendor's own internal authority.
- **Primary responsibilities**:
  - Vendor-internal data handling per the per-tenant opt-in form's
    Section 4 data-scope.
  - Vendor-internal attestation maintenance (SOC 2 / ISO 27001)
    per cloud-service-governance §3 12-month refresh.
  - Vendor-internal breach notification per the supplier-relationships
    framework §4.1 step 3 (sub-processor disclosure with ≥30-day
    notification) and the NDA template Section 5 obligation 6
    (72-hour unauthorised-disclosure notification).
- **Cross-references**: access-control policy §2 Vendor row;
  cloud-service-governance §2 vendor inventory.
- **Succession planning**: not a key role (vendor turnover is the
  operator's procurement-cycle scope).

### 6.2 Governance / accountability roles (4)

#### 6.2.1 Platform owner — **KEY ROLE**
- **Reporting line**: corporate board / governing body.
- **Primary responsibilities**:
  - Sign supplier contracts (pen-test engagements per
    independent-security-review-roadmap §4; audit firm engagements;
    insurance carrier per supplier-relationships Category 13).
  - Approve every framework + runbook + template (Section 4.6
    row 1 Accountable column).
  - Escalation path for P1 incidents per IR §2.
  - Maintain the platform-side commitments in this matrix's
    Section 5.
- **Cross-references**: BCP §2 Owner column for compliance
  documentation + platform source code; change-management
  procedure §5 approval matrix.
- **Succession planning**: **KEY ROLE — documented succession plan
  required**. Loss of the platform owner is the platform-wide
  business-continuity event (the legal entity offering the
  platform). Succession plan: documented in `<TODO: assign>` (every
  authored runbook + framework's "Document owner" field carries
  the named successor); refresh annually.

#### 6.2.2 Operator's executive sponsor
- **Reporting line**: operator's corporate board / governing body
  (may be the same person as the Platform owner in small teams).
- **Primary responsibilities**:
  - P1 incident escalation point per IR §2 / §4.
  - External-communication approver for P1 incidents per IR
    §4.1 judgement calls.
  - Annual review of the IR runbook + BCP + drill cadence.
- **Cross-references**: IR §1.3 audience row 4; IR §4 notification
  matrix Executive sponsor column.
- **Succession planning**: not designated key in this matrix
  (typically holds via collapse onto the Platform owner role in
  small teams).

#### 6.2.3 Counsel — **KEY ROLE**
- **Reporting line**: external law firm (operator's external counsel
  + platform owner's counsel + per-tenant counsel) or in-house
  counsel where present.
- **Primary responsibilities**:
  - Per-tenant DPA legal review + counter-signature.
  - Per-tenant NDA per-engagement amendment review.
  - Breach-notification language for regulator-facing
    communications per IR §3 D.1.
  - Litigation hold execution per IR §3 D.3.
  - Compelled-disclosure response per NDA template Section 8.
- **Cross-references**: NDA template Section 11 (Governing law);
  IR §3 D.1 / §D.3; DPA template §6.1 / §6.2 / §6.3.
- **Succession planning**: **KEY ROLE — documented succession plan
  required**. Counsel relationships are typically firm-of-record;
  loss of the counsel relationship requires re-engagement.
  Succession plan: maintained outside this matrix (operator IT
  team's contract roster); annual refresh at quarterly review.

#### 6.2.4 External audit firm
- **Reporting line**: independent (not in the platform's chain of
  command); contracted by the platform owner.
- **Primary responsibilities**:
  - Conduct the SOC 2 Type II audit / ISO 27001 certification
    audit / pen-test when engaged.
  - Deliver findings per the engagement-specific deliverables
    contract (typically findings report + retest letter).
- **Cross-references**: independent-security-review-roadmap §2
  review-dimensions inventory; supplier-relationships §6 Category
  14 (audit firms).
- **Succession planning**: not a key role; the platform engages
  per-engagement, not per-firm-of-record.

### 6.3 Agent personas (9)

The 9 agent personas in `.claude/agents/` are technical-domain
specialists; each persona file is the persona's own primary
responsibilities artefact. Brief summary below per A.5.2 anchoring;
the per-persona file is the authoritative source.

#### 6.3.1 `architect` — design + ADRs
- See `.claude/agents/architect.md` "Definition of done" + "How you
  work" + "What you do NOT do".

#### 6.3.2 `flight-ops` — mission planning + drone SDK
- See `.claude/agents/flight-ops.md` "Per-domain flight patterns" +
  "Outputs you produce" + "Hard constraints".

#### 6.3.3 `thermography` — radiometric + severity
- See `.claude/agents/thermography.md` "Pipeline you own" +
  "Outputs you produce" + "Hard rules".

#### 6.3.4 `cv-ml` — inspection models
- See `.claude/agents/cv-ml.md` "Per-domain detection tasks" +
  "Hard rules".

#### 6.3.5 `geospatial` — orthos + CRS + exports
- See `.claude/agents/geospatial.md` "What you own" + "Hard rules".

#### 6.3.6 `backend` — APIs + queues + schemas
- See `.claude/agents/backend.md` "Core data model" + "How you work"
  + "Hard rules".

#### 6.3.7 `frontend` — review UI + report builder
- See `.claude/agents/frontend.md` "Core views you build" + "Hard
  rules".

#### 6.3.8 `compliance` — frameworks + runbooks + regulatory
- See `.claude/agents/compliance.md` "Regulatory surface" + "What
  you produce" + "Hard rules" + "Definition of done". The persona
  has VETO authority on flight plans + the methane "draft to
  operator, never to regulator" hard rule.

#### 6.3.9 `reviewer` — pre-merge correctness + security
- See `.claude/agents/reviewer.md` "Review priorities (in order)" +
  "Hard rules". The persona has BLOCK authority on every code change
  with a critical finding.

### 6.4 Key roles summary

**3 key roles require documented succession plans**:

1. **Platform owner** — legal-entity-of-record; loss is the
   platform-wide business-continuity event.
2. **Operator IT lead** — privileged-operations holder per
   access-control policy §6.5; loss is a P1 BCP risk.
3. **Counsel** — DPA / NDA / breach-notification legal review;
   loss requires re-engagement.

The other 16 roles (5 platform-internal + 1 governance + 9 agent
personas) do not require a documented succession plan in this
matrix — the platform's posture is documented procedural, and
role-holder turnover is handled at the per-deployment level.

**Cross-reference (added 2026-05-23 twenty-ninth follow-up)**: the
authored succession-plans framework at
`compliance/frameworks/succession_plans.md` (v1.0, 2026-05-23) is
the platform-template anchor for each of the three key-role
succession plans. The framework documents the per-deployment-agnostic
pattern (per-role profile in §2 with six required elements:
definition / qualifications / trigger events / designation pattern /
notification chain / transition window; universal 8-step
succession-event procedure in §3; per-deployment fill-in template
in §4) — the per-deployment named-individual instantiation lives
in three per-deployment instances at
`compliance/runbooks/owner_succession.md` +
`compliance/runbooks/itlead_succession.md` +
`compliance/runbooks/counsel_succession.md` (each remains `NOT YET
FILED` per the README §4 placeholder list; the framework is the
template, the per-deployment fill-in is the operator's
responsibility). The framework does NOT close a new ISO control;
it strengthens the per-key-role substance of the existing A.5.2 +
A.5.4 anchors already closed by this matrix. The quarterly
self-assessment per `compliance/runbooks/quarterly_self_assessment.md`
§3.1 fourth item verifies the per-deployment instances are
current.

### 6.5 Honest framing — actor IDs vs role IDs

The platform's audit log at `<site_dir>/analysis/audit_log.jsonl`
captures **actor IDs** (the operator's resolved Windows username
via `$env:USERNAME`, the operator-declared `actor_principal`, the
system-actor `tnv.<domain>.run` per `tnv/audit_log.py`), **NOT
role IDs**. The role separation in Section 4 is procedural;
the audit-log evidence is the actor name + the operator's
quarterly access review per access-control policy §5.2 +
the postmortem record per `compliance/runbooks/postmortem_template.md`
for incident-class activities.

This is consistent with:

- `compliance/frameworks/access_control_policy.md` §6.2 (Operator
  vs Operator IT lead separation — procedural-only on the
  single-laptop platform).
- `compliance/runbooks/change_management_procedure.md` §5.2 (the
  approval matrix is procedural, not technological).
- The honest-scope statement in Section 7 below.

A tenant auditor asking "show me the technological enforcement of
the role separation in your RACI matrix" gets an honest answer:
the platform does not technologically enforce the role separation;
the matrix documents the expected RACI; the audit log captures
who-did-what via the actor name; an auditor seeking to falsify
the record would need to falsify the audit log (which is
append-only with HMAC integrity per `compliance/audit_log_retention.md`).

---

## Section 7 — Honest scope statement + document control

### 7.1 What "Implemented (basic)" means for this matrix

**Basic** = unified RACI matrix documenting:

- 19 roles (6 platform-internal + 4 governance + 9 agent personas)
  with scope + identity source + primary RACI footprint per role
  (Section 2).
- Activity catalog of 32 activities grouped across 6 activity-classes
  (Section 3).
- Six RACI sub-matrices (Section 4), one per activity-class.
- Management-responsibilities commitments (Section 5 — 7 items).
- Information-security-role assignments (Section 6 — per-role
  detail + 3 key roles requiring succession plans).
- Honest scope statement (this section).

**Advanced** (NOT implemented and NOT on roadmap) would mean:

- **Automated workflow enforcement** — every code merge requires
  signed-off approval-matrix evidence (PR template enforced by a
  CI step); every per-tenant onboarding routes through a
  ticketing system (ServiceNow / Jira / Linear) with the RACI
  per-step gated by role.
- **Technological role separation** — Operator account vs Reviewer
  account vs IT lead account as DISTINCT Windows accounts on the
  same laptop, with PAM brokering enforcing role transitions
  technologically rather than procedurally.
- **Approval-matrix audit-log integration** — every PR merge emits
  a `change.merged` event with `approval_actors` cross-referenced
  to the role taxonomy (not just to the operator's Windows
  username); the audit log carries role-aware actor labels.

**None of the advanced controls is in scope** for the single-laptop
platform posture today, and none is on the platform's roadmap.
Tenants requesting "advanced"-level RACI enforcement are pointed
to this section + the access-control policy §6 + the
change-management procedure §5.2 (all three say the same thing —
the separation is procedural, not technological).

### 7.2 Honest reality — small-team role collapse

**A single Operator may concurrently hold Operator + Reviewer +
Operator IT lead + Sales engineering simultaneously in small
deployments.** The matrix in Section 4 documents the conceptual
separation. The audit log captures the actor; the role mapping is
documented procedural. This is the platform's permanent posture
under the single-laptop shape.

**Specific role-collapse scenarios**:

- **Single-person operator team** — the human is Operator +
  Reviewer + Operator IT lead + Sales engineering on the same
  Windows account. The matrix's R / C columns collapse to the
  same actor; the A column (Platform owner) may also collapse
  onto the same human (sole proprietor).
- **Two-person operator team** — typically a flight crew member
  (Operator) + a back-office staff member (IT lead + Sales
  engineering). The Reviewer role overlaps with the Operator by
  default; the Streamlit sidebar override is the procedural
  separation when the back-office staff member is keyboard-active
  during a review meeting.
- **Three-or-more-person operator team** — the roles can start
  to separate technologically (distinct Windows accounts on
  distinct laptops; the Operator IT lead can practise
  privileged-account separation per access-control policy
  §6.5.5). The matrix's per-row R / C distinction starts to
  carry technological weight.

### 7.3 Cross-reference to existing controls

- `compliance/frameworks/access_control_policy.md` §2 — the
  6-role taxonomy is sourced from here. The matrix does NOT
  duplicate; it cross-references.
- `compliance/runbooks/change_management_procedure.md` §5 — the
  4-tier approval matrix is the per-change RACI in operational
  form. The matrix's §4.4 sub-matrix is the higher-level
  documentation of the same approval surface.
- `compliance/runbooks/incident_response.md` §4 — the notification
  matrix is the per-incident RACI in operational form. The
  matrix's §4.2 sub-matrix is the higher-level documentation of
  the same notification surface.
- `compliance/runbooks/business_continuity_plan.md` §2 — the
  per-deliverable-class Owner column is the periodic-compliance
  + per-tenant-lifecycle RACI in operational form. The matrix's
  §4.3 + §4.5 sub-matrices cross-reference.
- `.claude/agents/*.md` — the 9 agent personas are the
  technical-domain-specialist columns in Section 4. The matrix
  does NOT duplicate the persona's hard rules; it cross-references.
- `CLAUDE.md` working agreements 1-7 — the platform-wide direction
  the matrix's Section 5 commitments 1 + 4 cross-reference.

### 7.4 No new audit-log event types

This control closure is **documentation-only**. The matrix
references existing audit-log event types where applicable:

- `review.state_changed` — detection review row in §4.1.
- `cloud_service.enabled` / `cloud_service.disabled` — vendor
  sub-service opt-in / disable row in §4.4.
- `data.destroyed` / `data.destruction_certificate_issued` —
  tenant offboarding row in §4.5.
- `external_review.finding_remediated` — pen-test engagement
  row in §4.3.
- `dependency.cve_found` — SCA scan row in §4.3.
- `change.merged` — every per-change operations row in §4.4.
- `deliverable.egressed` — egress to tenant row in §4.1.
- `ingest.exif_scrubbed` — imagery ingest row in §4.1.

The matrix does not register any new `KNOWN_EVENT_TYPES`; the
existing 21 events cover the RACI surface (verified against
`tnv/audit_log.py::KNOWN_EVENT_TYPES` 2026-05-23).

### 7.5 Document control

**Version**: v1.0
**Date**: 2026-05-23
**Next scheduled review**: 2027-05-23 (annual minimum)

### 7.6 Change log

| Version | Date | Author | Summary of changes |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authored matrix. Closes ISO/IEC 27001:2022 A.5.2 (Information security roles and responsibilities) + A.5.4 (Management responsibilities) from Partial to Implemented (basic) as the twenty-fifth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. 19 roles documented (6 platform-internal + 4 governance + 9 agent personas); 32 activities documented across 6 activity-classes; 6 RACI sub-matrices authored; 7 management-responsibilities commitments documented; 3 key roles flagged for documented succession plans (Platform owner + Operator IT lead + Counsel). No new audit-log event types; no code change; no new pytest test required. |

### 7.7 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| `compliance` agent | (system) | 2026-05-23 | (agent-authored) |
| Platform owner | `<TODO: assign>` | YYYY-MM-DD | _____________ |
| Operator IT lead | `<TODO: assign>` | YYYY-MM-DD | _____________ |

---

## Cross-references

- `compliance/frameworks/iso_27001_control_map.md` Section 2.4
  A.5.2 + A.5.4 — the control-map rows this matrix closes.
- `compliance/frameworks/access_control_policy.md` §2 — the
  6-role taxonomy this matrix anchors to.
- `compliance/runbooks/incident_response.md` §2.1 + §3 + §4 — the
  on-call posture + notification chain + notification matrix the
  §4.2 sub-matrix cross-references.
- `compliance/runbooks/change_management_procedure.md` §5 — the
  approval matrix the §4.4 sub-matrix cross-references.
- `compliance/runbooks/business_continuity_plan.md` §2 — the
  per-deliverable-class Owner column the §4.3 + §4.5 sub-matrices
  cross-reference.
- `compliance/runbooks/operator_scheduled_deletion_procedure.md` —
  the operator + IT lead + counsel roles in §4.5 row 6.
- `compliance/runbooks/threat_intelligence_consumption.md` §3 —
  the daily / weekly / quarterly review roles in §4.3 row 5.
- `compliance/agreements/non_disclosure_agreement_template.md` —
  the Operator + counter-party roles in §4.5 row 4.
- `compliance/agreements/destruction_certificate_template.md` —
  the operator + witness + recipient roles in §4.5 row 6.
- `compliance/agreements/data_processing_addendum_template.md` —
  the controller / processor / sub-processor roles in §4.5 row 2.
- `.claude/agents/*.md` — the 9 agent personas (Section 2.3 + §6.3).
- `CLAUDE.md` — working agreements 1-7 reproduced (Section 5
  commitments 1 + 4).
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` — the
  parent audit document; this matrix is the twenty-fifth follow-up.
