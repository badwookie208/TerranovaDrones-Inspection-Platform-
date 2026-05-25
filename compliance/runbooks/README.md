# Runbook Index — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (runbook-corpus operational owner); per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Authoring trigger | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` twenty-sixth follow-up "Highest-leverage remaining compliance gap" section — A.5.37 closure recommendation. Twenty-seventh follow-up in the same document. |
| Companion artefacts | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.37 (control anchor); `compliance/runbooks/quarterly_self_assessment.md` (quarterly cadence); `docs/compliance/regulatory-threshold-audit-2026-05-22.md` (annual cadence) |
| Review cadence | Updated whenever a new runbook is authored (every compliance follow-up that introduces a runbook MUST add a row to Section 2); annual minimum sanity check anchored to the Q4 quarterly self-assessment per §3.8 |
| Standards referenced | ISO/IEC 27001:2022 A.5.37 (Documented operating procedures) — primary anchor. Companion 2013 predecessor: ISO/IEC 27001:2013 A.12.1.1 (Documented operating procedures). |

## Preamble — read first

**Operational reference; not legal advice. This is an index, not a substitute
for the runbooks themselves. Each runbook is authoritative for its substance;
this document is the schedule + cross-reference hub.**

---

## Section 1 — Purpose

This index documents the platform's operating-procedure inventory — the
runbooks an operator follows in specific situations. Each runbook is
authoritative for its substance; this index is the schedule + cross-reference
hub. Closes ISO/IEC 27001:2022 A.5.37 Documented operating procedures (and the
2013 predecessor A.12.1.1 of the same name).

This index is maintained alongside
`compliance/frameworks/iso_27001_control_map.md` (the cross-walk anchor) and
cross-references the quarterly cadence
(`compliance/runbooks/quarterly_self_assessment.md`) and the annual cadence
(`docs/compliance/regulatory-threshold-audit-2026-05-22.md`). Every compliance
follow-up that introduces a new runbook MUST add a row to Section 2 below.

---

## Section 2 — Runbook inventory

As of 2026-05-23 the platform has **7 runbooks** under `compliance/runbooks/`,
enumerated below in dependency order (foundational procedures first, derived
templates last). The `drill_log.md` file referenced from four of these
runbooks is a `<TODO: create on first drill>` placeholder — see Section 4.

| Runbook | Version / Last-reviewed | One-sentence purpose | Cadence | Primary actor (per RACI §4) | Framework anchor |
|---|---|---|---|---|---|
| `incident_response.md` | v1.0 — 2026-05-22 | Authoritative incident-response procedure for the four operational domains, per-tenant data, regulator-anchored thresholds, and Part 107 flight operations — what to do when something goes wrong. | Event-triggered (per IR severity P1 / P2 / P3); annual review + post-P1 + post-P2 | Operator IT lead (primary first-responder for cyber/data); Operator (RPIC for in-flight incidents); Sales engineering / compliance lead (regulator-inquiry workflow) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.24-A.5.28 (Information security incident management cluster) + §A.16 (2013 family) |
| `business_continuity_plan.md` | v1.0 — 2026-05-22 | Authored BCP stating RTO/RPO per deliverable class, laptop-loss + vendor-SDK-failure + network-outage contingencies, audit-log preservation posture, and drill cadence — recoverability of the work product on the single-laptop-per-operator posture. | Event-triggered (laptop loss / vendor-SDK failure / network outage); annual review + post-P1 + post-drill | Operator IT lead (backup/restore + replacement laptop); Platform owner (RTO/RPO acceptance) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.30 (ICT readiness for business continuity) |
| `threat_intelligence_consumption.md` | v1.0 — 2026-05-22 | Operator-side TI consumption procedure documenting the feed inventory (11 feeds across 4 domains + cross-domain), daily / weekly / quarterly / annual review cadence, and the escalation matrix routing actionable items into the IR runbook + cloud-service governance disablement path. | Periodic (daily review / weekly digest / quarterly feed-effectiveness review / annual review) | Operator IT lead (feed consumption + escalation); Operator (daily review) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.7 (Threat intelligence) |
| `change_management_procedure.md` | v1.0 — 2026-05-23 | Documented procedure for proposing, reviewing, approving, executing, and rolling back changes — twelve change categories, four-tier risk classification rubric (Routine / Standard / High-risk / Critical-Emergency), 13-step trunk workflow, approval matrix, per-category rollback. | Event-triggered (per change, per category) | Operator (proposer); Reviewer agent (PR review); Operator IT lead (high-risk approver); Platform owner (Critical-Emergency approver) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.8.32 (Change management) + §A.12.1.2 + A.14.2.2 (2013 predecessors) |
| `operator_scheduled_deletion_procedure.md` | v1.0 — 2026-05-22 | Operator-side procedure producing the audit-log events + verification evidence backing every Destruction Certificate — NIST SP 800-88 Rev 1 categories, 7 trigger types (MSA termination / CCPA verifiable request / GDPR Article 17 / statutory-retention expiry / breach-incident mitigation / litigation hold release / regulator order), per-media execution. | Event-triggered (contract termination / verifiable deletion request / retention expiry / breach mitigation / litigation hold release / regulator order) | Operator IT lead (executes destruction); Sales engineering / compliance lead (issues certificate); Counsel (per-tenant DPA + counsel review) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.8.10 (Information deletion) |
| `quarterly_self_assessment.md` | v1.0 — 2026-05-23 | Unified quarterly self-assessment runbook consolidating the 8 quarterly cadences scattered across the framework + runbook corpus — 4-quarter calendar (Q1-Q4 with deadlines on the 15th of the month following quarter-end), unified 8-category checklist, evidence-collection convention at `compliance/audit/quarterly/<YYYY>-Q<N>/`, sign-off pattern, 5-stage operator workflow. | Periodic (quarterly; Q4 doubles as annual-cycle handoff) | Operator IT lead (lead per Q1-Q3); Platform owner (co-lead per Q4) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.36 (Compliance with policies, rules and standards) |
| `postmortem_template.md` | v1.0 — 2026-05-22 | Standard postmortem template used for every P1 / P2 incident under the IR runbook (P3 optional with platform-bug root cause); blameless format with timeline + root-cause analysis + action items + audit-trail preservation; stored under `compliance/incidents/<YYYY-MM-DD>-<short-slug>/postmortem.md`. | Event-triggered (per P1 / P2 incident; recommended for P3 with platform-bug root cause; required within 5 business days for emergency-category changes per change-mgmt §6) | Operator IT lead (primary author); IR responders + Platform owner (review) | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.27 (Learning from information security incidents) |

**Honest count verdict**: 7 runbooks on disk as of 2026-05-23. The
"8-runbook inventory" framing in the twenty-sixth follow-up's
highest-leverage-gap section counts `drill_log.md` as the 8th, but
`drill_log.md` does NOT exist yet (it is a `<TODO: create on first drill>`
placeholder — see Section 4). The honest count is 7 authored runbooks +
1 documented placeholder.

---

## Section 3 — Cross-cadence calendar

The runbook inventory maps to a small number of distinct cadences. The table
below cross-references each cadence to the primary runbook + framework that
governs it.

| Cadence | Trigger | Primary procedure |
|---|---|---|
| Continuous | Threat-intel feed updates + audit-log monitoring | `compliance/runbooks/threat_intelligence_consumption.md` §2 (feed inventory) + `compliance/frameworks/monitoring_activities.md` (alert-rule library + SIEM ingestion) |
| Per-incident | IR runbook §2 severity classification (P1 / P2 / P3) | `compliance/runbooks/incident_response.md` + `compliance/runbooks/postmortem_template.md` (for P1 / P2) |
| Per-change | Source code / pinned deps / `model_version` / compliance docs / audit-log event registry / ADRs / vendor sub-service opt-ins | `compliance/runbooks/change_management_procedure.md` (12 categories + four-tier risk classification) |
| Per-tenant lifecycle event | Onboarding / DPA execution / offboarding / verifiable deletion request / regulator order | `compliance/runbooks/operator_scheduled_deletion_procedure.md` + `compliance/frameworks/supplier_relationships.md` + `compliance/frameworks/privacy_pii_protection.md` |
| Daily | TI feed review | `compliance/runbooks/threat_intelligence_consumption.md` §3.2 |
| Weekly | TI digest + SCA scan + monitoring digest | `compliance/runbooks/threat_intelligence_consumption.md` §3.4 + `compliance/frameworks/vulnerability_management.md` §3 + `compliance/frameworks/monitoring_activities.md` §6.2 |
| Quarterly | All A.5.36 review activities (access reviews + vendor review + TI + vuln-mgmt + privacy + IR/BCP drills + change-mgmt + compliance documentation) | `compliance/runbooks/quarterly_self_assessment.md` (PRIMARY consolidation point — Sections 3.1 - 3.8) |
| Annual | Regulatory threshold audit; pen-test engagement; ISMS review; full BCP drill (real-execution); supplier attestation refresh | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` + `compliance/frameworks/independent_security_review_roadmap.md` §5 + `compliance/frameworks/supplier_relationships.md` §4.2 |

---

## Section 4 — Placeholder files (TODO)

Files referenced from one or more authored runbooks but not yet created. As
of 2026-05-23 these placeholders are documented gaps; each closes on first
execution of the procedure that creates the artefact, not at runbook-authoring
time.

| Placeholder file | Referenced from | Trigger for creation | Status |
|---|---|---|---|
| `compliance/runbooks/drill_log.md` | `compliance/runbooks/incident_response.md` §5.3 (IR drill cadence); `compliance/runbooks/business_continuity_plan.md` §7 (BCP drill cadence); `compliance/runbooks/quarterly_self_assessment.md` §3.6 (quarterly IR + BCP drill consolidation); `compliance/runbooks/postmortem_template.md` §10 (drill-debrief cross-reference) | First drill executed (quarterly tabletop OR annual real-execution drill, whichever comes first) | `<TODO: create on first drill>` — referenced from **4 documents**, all of which agree on the path + filename + format (date / scenario / attendees / runbook sections exercised / time-to-each-step / gaps observed / action items) |
| `compliance/incidents/<YYYY-MM-DD>-<short-slug>/` (per-incident directory) | `compliance/runbooks/postmortem_template.md` §intro paragraph (storage location for completed postmortems) | First P1 / P2 incident | `<TODO: create the directory on first incident>` — referenced from 1 document; directory shape is unambiguous |
| `compliance/incidents/litigation_holds/active.yaml` | `compliance/runbooks/operator_scheduled_deletion_procedure.md` §3 (litigation-hold check before any destruction event) | First litigation hold issued | `<TODO: create on first hold>` — referenced from 1 document; YAML schema implied by the runbook |
| `compliance/audit/destruction_certificates/<YYYY>-<NNN>-<tenant-slug>.pdf` (per-certificate directory) | `compliance/runbooks/operator_scheduled_deletion_procedure.md` §9 (compliance-review record sampling) | First destruction certificate issued | `<TODO: create the directory on first issuance>` — referenced from 1 document; directory shape is unambiguous |
| `compliance/runbooks/<role>_succession.md` (per key role: Platform owner / Operator IT lead / Counsel) | `compliance/frameworks/raci_matrix.md` §6.4 (3 key roles flagged for documented succession plans); `compliance/frameworks/succession_plans.md` §4 (per-deployment fill-in template — added 2026-05-23 twenty-ninth follow-up); `compliance/runbooks/quarterly_self_assessment.md` §3.1 fourth item (quarterly currency check — added 2026-05-23 twenty-ninth follow-up); `compliance/runbooks/business_continuity_plan.md` §3 step 1 (IT lead edge case — added 2026-05-23 twenty-ninth follow-up) | First per-deployment instantiation cycle by the operator | NOT YET FILED — the platform-template **framework** at `compliance/frameworks/succession_plans.md` (v1.0, 2026-05-23) was authored by the twenty-ninth follow-up; per-deployment instantiation (named individuals) is the operator's responsibility per the framework's honest opening. The framework's Section 4 documents the fill-in template the per-deployment instances follow; the framework's Section 2 documents the three per-role profiles (Platform owner §2.1 / Operator IT lead §2.2 / Counsel §2.3); the framework's Section 3 documents the universal 8-step succession-event procedure. Per-deployment fill-in instance file paths: `compliance/runbooks/owner_succession.md` + `compliance/runbooks/itlead_succession.md` + `compliance/runbooks/counsel_succession.md`. |

The `<TODO: assign>` placeholders in every runbook's "Document owner" field
are NOT listed in this table — they are a single class of placeholder
(role-assignment to named individuals) tracked separately via the RACI
matrix §6.4 succession-plan TODOs and best closed in a single batched
update across all runbooks + frameworks rather than per-runbook here.

---

## Section 5 — Honest scope statement + document control

### 5.1 Honest scope — "basic" vs. "advanced"

**Implemented (basic)** for A.5.37 = this navigation hub document. The hub
documents the runbook inventory (Section 2), the cross-cadence calendar
(Section 3), and the placeholder list (Section 4). **Advanced** would mean a
documentation-management system (Confluence, Notion, Document360, GitBook,
ReadMe.io) with revision-history tooling, per-runbook approval workflows,
automated review-cadence reminders, and search across runbook content — none
of which is on the platform's roadmap under the single-laptop-per-operator
posture.

The "basic" verdict reflects exactly the small-operator-team posture: a
single Markdown file checked into the repo, updated by every compliance
follow-up that introduces a new runbook, navigable by a tenant auditor or a
new operator without dedicated GRC tooling.

### 5.2 Maintenance commitment

Every compliance follow-up that introduces a new runbook MUST add a row to
Section 2 above as part of the follow-up's "Files modified" list. The Q4
quarterly self-assessment per `compliance/runbooks/quarterly_self_assessment.md`
§3.8 includes a sanity-check item confirming this index reflects the current
runbook inventory.

### 5.3 Cross-references to existing controls

- **A.5.37 (2022) Documented operating procedures** — closed by this
  document from `Operator-dependent` (the prior implicit verdict — runbooks
  were individually discoverable via the `compliance/runbooks/` directory
  but not indexed) to **Implemented (basic)**.
- **A.12.1.1 (2013) Documented operating procedures** — same anchor; same
  verdict refresh.
- **A.5.36 (2022) Compliance with policies, rules and standards** —
  quarterly self-assessment §3.8 third bullet confirms the index reflects
  the current runbook inventory.
- **A.5.24-A.5.28 (2022) Incident management cluster** — IR runbook +
  postmortem template entries in Section 2 above.
- **A.5.30 (2022) ICT readiness for business continuity** — BCP entry in
  Section 2.
- **A.5.7 (2022) Threat intelligence** — TI consumption runbook entry in
  Section 2.
- **A.8.32 (2022) Change management** — change-mgmt procedure entry in
  Section 2.
- **A.8.10 (2022) Information deletion** — operator scheduled-deletion
  procedure entry in Section 2.

### 5.4 Document control

**Change log**:

| Version | Date | Author | Change |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authoring. 7 runbooks indexed + 5 placeholder files + 8-cadence calendar. Closes ISO/IEC 27001:2022 A.5.37 from `Operator-dependent` to `Implemented (basic)`. |

**Approval log**:

| Approver | Role | Date | Signature |
|---|---|---|---|
| `<TODO: assign>` | Platform owner | | |
| `<TODO: assign>` | Operator IT lead | | |
| `<TODO: assign>` | Compliance lead | | |
