# Quarterly Self-Assessment Runbook — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (lead per Q1-Q3) + §2.1 Platform owner (co-lead per Q4); per-deployment instances at compliance/runbooks/itlead_succession.md + compliance/runbooks/owner_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.3 A.5.36 (Compliance with policies, rules and standards) — refresh from **Implemented** (without "basic" qualifier) to **Implemented (basic)** by formalising the quarterly cadence. Twenty-sixth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. Identified as the most operationally-useful next candidate in the twenty-fifth follow-up's "Highest-leverage remaining compliance gap" section. |
| Companion artefacts | `compliance/runbooks/incident_response.md` §5 (quarterly drill cadence — incident-response surface); `compliance/runbooks/business_continuity_plan.md` §7 (quarterly tabletop — BCP surface); `compliance/runbooks/threat_intelligence_consumption.md` §3.5 (quarterly feed review — TI surface); `compliance/frameworks/access_control_policy.md` §5.2 (quarterly access review — access surface); `compliance/frameworks/supplier_relationships.md` §4.2 (quarterly supplier review — vendor surface); `compliance/frameworks/vulnerability_management.md` §3 (quarterly dependency rotation — vuln surface); `compliance/frameworks/monitoring_activities.md` §6 (quarterly monitoring review — observability surface); `compliance/frameworks/raci_matrix.md` §3.3 / §4.3 (periodic compliance category — role allocation). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new framework / runbook added that introduces its own quarterly cadence (the unified checklist in Section 3 needs the new line item); a new tenant requesting quarterly-evidence packages; an operator IT team capacity change that materially shifts the procedure's scope; a regulator inquiry under IR runbook §D.1 requesting historical quarterly-review evidence. |
| Standards referenced | ISO/IEC 27001:2022 A.5.36 (Compliance with policies, rules and standards) — primary anchor. Companion: ISO/IEC 27001:2013 A.18.2.2 + A.18.2.3 (Compliance with security policies + Technical compliance review) merged into 2022 A.5.36 per §2.3 cross-walk. Cross-reference: ISO/IEC 27001:2022 A.5.35 (Independent review of information security) — the annual external-review surface this runbook does NOT cover; ISO/IEC 27001:2022 A.5.1 (Policies for information security) — the periodic-policy-review surface this runbook intersects with. |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this runbook in a customer-facing
attestation. This runbook documents the SCOPE of the quarterly
self-assessment — the small-operator team scales the procedure (a
single 2-hour session may consolidate the full checklist); the
checklist line items themselves remain the substantive deliverable.**

This document is the platform's **quarterly self-assessment
runbook**. It is the platform-side anchor a tenant auditor reaches
for when a CAIQ GRC question (typically GRC-05 in CSA CCM v4), a
SIG Lite Section B follow-on question on compliance-review cadence,
or a customer-RFP "describe your periodic compliance review process"
ask names a quarterly self-assessment by cadence + scope.

**Honest opening — what this runbook IS and IS NOT.** This runbook
does **NOT** introduce new compliance obligations. The eight
quarterly cadences consolidated here already exist, each in its own
authoring framework. What this runbook DOES is unify the scattered
references into a single procedure with one calendar, one
checklist, one evidence-collection convention, and one sign-off
pattern. The substance of each review activity remains anchored in
the framework that defined it; this runbook is the unifying
schedule.

The runbook closes ISO/IEC 27001:2022 A.5.36 from **Implemented**
(without "basic" qualifier) to **Implemented (basic)** — the
verdict refresh reflects exactly the formalisation: a documented
quarterly cadence + unified checklist + evidence-collection
convention + sign-off pattern, in addition to the annual regulatory
threshold audit that previously anchored the control.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This runbook defines the platform's **quarterly self-assessment**
as the formal cadence at which the **operator + operator IT lead +
platform owner + compliance lead** review the platform's compliance
posture against its documented policies, rules, and standards. The
quarterly self-assessment sits between:

- The **daily / weekly** operational reviews (per
  `compliance/frameworks/monitoring_activities.md` §6.1 / §6.2 /
  §6.3 and `compliance/runbooks/threat_intelligence_consumption.md`
  §3.2 / §3.4), which catch immediate operational anomalies; and
- The **annual** regulatory threshold audit (per
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`) and
  the annual review surfaces of every framework / runbook
  (Section 7 of every authored framework), which catches strategic
  drift and resets the framework's authoring posture.

The quarterly self-assessment catches the **mid-horizon** drift:
attestations expiring within the next 90 days; dependency
suppressions expiring within 90 days; tenants whose
trigger-surfaces have changed since the prior quarter; vendor
breaches that the daily threat-intel feed has flagged but that
have not yet escalated to a P1 incident; access-rights changes
that the operator IT team has made without surfacing through the
audit log.

### 1.2 In scope

The quarterly self-assessment scope is the union of every quarterly
cadence already referenced in the platform's framework + runbook
corpus. As of v1.0 (2026-05-23) the scope covers **8 activity
categories** drawn from **8+ authoring documents** (see Section 3
for the unified inventory):

1. **Access reviews** (per `compliance/frameworks/access_control_policy.md`
   §5.2).
2. **Vendor + supplier review** (per
   `compliance/frameworks/supplier_relationships.md` §4.2).
3. **Threat intelligence + monitoring effectiveness** (per
   `compliance/runbooks/threat_intelligence_consumption.md` §3.5
   + `compliance/frameworks/monitoring_activities.md` §6.4).
4. **Vulnerability management** (per
   `compliance/frameworks/vulnerability_management.md` §3).
5. **Privacy + data classification** (per
   `compliance/frameworks/privacy_pii_protection.md` §3 +
   `compliance/audit/per_tenant_trigger_surface.md` + DLP
   framework §4.3 / §6.4).
6. **Incident + business continuity drills** (per
   `compliance/runbooks/incident_response.md` §5 +
   `compliance/runbooks/business_continuity_plan.md` §7).
7. **Change management + audit log** (per
   `compliance/runbooks/change_management_procedure.md` §6 +
   `compliance/audit_log_retention.md`).
8. **Compliance documentation** (per
   `compliance/frameworks/iso_27001_control_map.md` Section 2 +
   the audit document follow-up cycle).

### 1.3 Out of scope

- **Annual obligations** — the annual review surfaces of every
  framework / runbook (each framework's Section 7 + the
  regulatory threshold audit cycle) are a **separate annual
  review cycle** anchored at `compliance/frameworks/iso_27001_control_map.md`
  Section 2.5 narrative + the annual increment of
  `docs/compliance/regulatory-threshold-audit-YYYY-MM-DD.md`. This
  runbook cross-references the annual cycle but does NOT execute
  it. **Q4 quarterly review specifically dovetails with the annual
  handoff** (Section 2).
- **Operator's broader business compliance reviews** — the
  operator IT team's tax / payroll / corporate-governance review
  cycles are out of scope. This runbook covers ONLY the platform's
  information-security + data-protection compliance review.
- **Independent (external) reviews** — pen-test engagements,
  third-party code reviews, SOC 2 Type II audits, and ISO 27001
  certification audits are anchored at
  `compliance/frameworks/independent_security_review_roadmap.md`
  §5 (annual cadence). This runbook cross-references the
  independent-review surface but does NOT execute pen-test
  retests or certification-body engagements.
- **Per-incident reviews** — incident postmortems are anchored at
  `compliance/runbooks/postmortem_template.md` + IR runbook §6.
  The quarterly review references postmortem outputs (Section
  3.6) but does NOT replace them.
- **Real-time alerting** — `compliance/frameworks/monitoring_activities.md`
  §5 alert-rule library covers immediate-routing alerts; this
  runbook covers the effectiveness review of those rules, not the
  rules themselves.

### 1.4 Audience

- **Operator IT lead** — primary lead for Q1 / Q2 / Q3 / Q4 (see
  Section 2 cadence table); responsible for evidence collection
  per Section 4; chairs the review meeting per Section 6.
- **Platform owner** — co-lead on Q4 (handoff to annual cycle);
  approves the sign-off document per Section 5; named successor
  per RACI matrix §6.4.
- **Compliance lead** — drafts the sign-off document; tracks
  rollover findings; named successor per RACI matrix §6.4
  (compliance-lead function collapses onto operator + sales
  engineering in small teams per RACI matrix §2 footnote).
- **Operator (RPIC + ML engineer)** — provides operational
  evidence for the access-log review (§3.1 item 4), the
  trigger-surface refresh (§3.5 item 1), and the change-log
  review (§3.7 item 1).
- **Sales engineering** — provides CAIQ / SIG fill-in trend data
  for §3.8 item 2.

---

## Section 2 — Quarterly cadence calendar

The platform's quarterly review cycle follows **calendar fiscal
quarters** (Q1 = Jan-Mar; Q2 = Apr-Jun; Q3 = Jul-Sep; Q4 = Oct-Dec).
Each quarter's review deadline is the **15th of the month
following quarter-end** — a two-week buffer for evidence collection
+ meeting + sign-off documentation.

| Quarter | Window | Deadline | Primary lead | Secondary lead | Annual-cycle handoff? |
|---|---|---|---|---|---|
| **Q1** | Jan 1 – Mar 31 | **April 15** | Operator IT lead | Compliance lead | No |
| **Q2** | Apr 1 – Jun 30 | **July 15** | Operator IT lead | Compliance lead | No |
| **Q3** | Jul 1 – Sep 30 | **October 15** | Operator IT lead | Compliance lead | No |
| **Q4** | Oct 1 – Dec 31 | **January 15** (following year) | Operator IT lead **+ Platform owner** | Compliance lead | **Yes** — Q4 review doubles as the annual-cycle handoff (see §2.1) |

### 2.1 Q4 annual-cycle handoff

The Q4 quarterly review additionally:

- Initiates the annual regulatory threshold audit cycle
  (`docs/compliance/regulatory-threshold-audit-<YYYY>-<MM>-<DD>.md`).
- Triggers the annual review of every framework's Section 7
  document-control block (`compliance/frameworks/*.md` Section 7
  +  `compliance/runbooks/*.md` document-control sections).
- Triggers the annual policy review per A.5.1 (Policies for
  information security) — the Q4 sign-off document records the
  policy-review verdict per framework.
- Aligns with the access-control policy §5.2 sentence: "**The
  fourth quarterly review of each year doubles as the annual
  review of this policy itself per §7**" — same pattern, now
  formalised across the full framework corpus.

The Q4 deadline (January 15 of the following year) is later in
absolute terms than the other quarters because the annual handoff
requires Platform owner co-leadership and the Q4 evidence window
spans the year-end holiday period.

### 2.2 Buffer + slippage

The 15-day buffer between quarter-end and deadline is the
deliberate evidence-collection window. If the deadline is missed
for documented reasons (operator IT lead leave; P1 incident under
IR runbook §3 absorbing operator capacity; tenant-engagement
emergency), the slip is itself a finding in the eventual sign-off
document (Section 5 "Findings" subsection) and the next quarter's
review explicitly tracks the rollover.

**Honest framing**: small-operator teams may consolidate the full
checklist into a single 2-hour meeting on a single day; the
procedure documents the SCOPE (Section 3) and EVIDENCE (Section 4),
not a multi-day workshop. The team scales it.

---

## Section 3 — Activity inventory (unified checklist)

This is the unified checklist — every quarterly activity referenced
in the platform's framework + runbook corpus, consolidated here as
line items. Each item cross-references the **authoring document**
(which remains the substance authority) and the **owner role** per
RACI matrix §4.3.

### 3.1 Access reviews (per `compliance/frameworks/access_control_policy.md` §5.2)

- [ ] **Windows user account audit** — operator IT team-led. List
  active operator + reviewer + IT-lead + sales-engineering Windows
  accounts; cross-check against current operator-team roster (HR
  records); flag inactive accounts (no logon in 90+ days) for
  revocation. RACI matrix §4.3 row 1 R = Operator IT lead.
- [ ] **Git access audit** — forge-side, operator IT team-led.
  Pull the active member list for each repository (GitHub /
  GitLab organisation membership); pull the active token list
  (per-user PATs / deploy tokens); verify each token is scoped to
  minimum required repository / read-only scope; flag tokens
  unused in 90+ days for revocation. RACI matrix §4.3 row 1.
- [ ] **Vendor sub-service opt-in audit** — per
  `compliance/frameworks/cloud_service_governance.md` §4. Pull
  every active per-tenant opt-in form; verify effective + expiry
  dates current; flag forms within 90 days of expiry for renewal;
  verify each vendor's attestation is within 12 months of
  issuance (cross-reference
  `compliance/audit/cloud_service_vendor_attestations.md`); flag
  any vendor whose attestation has expired or whose breach
  bulletin has appeared on the threat-intel feed.
- [ ] **Audit-log review for `review.state_changed` actors +
  `cloud_service.enabled` / `cloud_service.disabled` events** —
  platform-side, sales engineering or compliance lead. Pull every
  `review.state_changed` event for the quarter
  (`tnv/audit_log.read_events(..., event_type="review.state_changed")`);
  list distinct actor values; flag any actor name that does not
  match the current operator-team roster. Pull every
  `cloud_service.enabled` / `cloud_service.disabled` event for
  the quarter; cross-check against the opt-in form inventory.
- [ ] **PAM-broker access review** — operator IT lead, per
  `compliance/frameworks/access_control_policy.md` §6.5. Pull
  PAM-broker session inventory for the quarter; verify every JIT
  activation matches the §6.5.1 privileged-operations inventory;
  flag any break-glass usage (per §6.5.3) and confirm the
  required postmortem within 5 business days is on file.
- [ ] **Key-role succession-plan currency** — added 2026-05-23
  twenty-ninth follow-up. Confirm `compliance/runbooks/owner_succession.md`
  + `compliance/runbooks/itlead_succession.md` +
  `compliance/runbooks/counsel_succession.md` for the 3 key roles
  flagged in `compliance/frameworks/raci_matrix.md` §6.4 are
  current per `compliance/frameworks/succession_plans.md` §3
  step 7 (quarterly-review verification step): the named primary
  is still in role; the named secondary is still verified-active;
  the named tertiary is still reachable. Flag any
  successor-designation gap (per-deployment instance missing; a
  successor tier is unnamed; a contact is stale) as a quarterly
  finding per Section 5.3 with severity per IR runbook §2 P1 / P2
  / P3 framing. For per-deployment instances that remain `NOT
  YET FILED` at this quarter's review, flag the gap and route to
  the next per-deployment instantiation cycle.

### 3.2 Vendor + supplier review (per `compliance/frameworks/supplier_relationships.md` §4.2)

- [ ] **Supplier register refresh** —
  `compliance/audit/supplier_register.md` row-by-row review for
  the 15 categories. Update `last_review_date`; verify
  contract / attestation / data-residency rows current; document
  any new vendor added since prior quarter. RACI matrix §4.3 row
  2 R = category lead per supplier-relationships §4.2 (Categories
  1/2/3/5/6 → operator IT lead; Category 4 → reviewer agent +
  operator; Categories 7/14 → platform owner; Categories 8/9/10 →
  operator; Category 11 → reviewer agent + operator; Category 13
  → platform owner + broker).
- [ ] **Annual attestation refresh per vendor** — for any vendor
  whose attestation expires within next 90 days, flag for renewal
  outreach; document expected refresh date; if vendor cannot
  provide refresh, escalate to disablement consideration per
  cloud-service-governance §4.2 (for Category 1) or
  decommissioning per supplier-relationships §4.3 (other
  categories).
- [ ] **Sub-processor list refresh per active tenant** — per
  `compliance/frameworks/supplier_relationships.md` §6 + template
  at `compliance/agreements/sub_processor_list_template.md`. For
  every active tenant: refresh the per-tenant sub-processor
  fill-in; flag tenants whose authorised-recipient list has
  changed since prior quarter; trigger DPA §6 sub-processor
  change notification per the ≥30-day clock if needed.
- [ ] **Vendor breach monitoring summary** — pull threat-intel
  feed tagged items per
  `compliance/runbooks/threat_intelligence_consumption.md` §3.4
  weekly digest; aggregate vendor-breach items for the quarter;
  for each: confirm escalation path was followed (per TI runbook
  §4 escalation matrix) and the relevant IR runbook section
  (§C.6 / §E.5) was invoked or formally declined.

### 3.3 Threat intelligence + monitoring effectiveness (per TI runbook §3.5 + monitoring framework §6.4)

- [ ] **Feed subscription review** — confirm subscriptions to the
  **11 feeds** documented in
  `compliance/runbooks/threat_intelligence_consumption.md` §2 are
  active: 3 CISA + 3 sector ISACs + 2 sector-government + 1 NIST
  NVD + 1 vendor-aggregate + 1 state-AG aggregate. Document any
  feed rename / migration per TI runbook §2.1. RACI matrix §4.3
  row 5 = Compliance lead quarterly (joint with operator weekly).
- [ ] **Alert-rule effectiveness review** — false-positive rate
  against the **6 starter rules** in
  `compliance/frameworks/monitoring_activities.md` §5. Per
  monitoring framework §6.4 + Section 5 footnote, false-positive
  rates **above 30%** in any quarterly review trigger an
  alert-rule revision under the change-management procedure.
- [ ] **SIEM ingestion completeness** — confirm all **21
  `KNOWN_EVENT_TYPES`** events (per `tnv/audit_log.py`) appear as
  expected in the operator's monitoring backend (Splunk /
  Datadog / Sentinel / Elastic / Loki / Wazuh / Sumo Logic per
  monitoring framework §4). Per the framework's §6.4 quarterly
  review item 3: "verification surface" check that no event type
  is silently dropped at the parsing layer.
- [ ] **CISA KEV cross-check** — flagged CVEs from the NIST NVD
  weekly feed against pinned `requirements.txt`; cross-reference
  against the CISA KEV catalogue; confirm any KEV-class match
  has a `dependency.cve_found` audit event with the appropriate
  triage per `compliance/frameworks/vulnerability_management.md`
  §3B.

### 3.4 Vulnerability management (per `compliance/frameworks/vulnerability_management.md` §3)

- [ ] **SCA scan execution** — invoke `bin/tnv-sca-scan.ps1`
  against the current `requirements.txt`; emit
  `dependency.cve_found` audit events for any new findings; emit
  CycloneDX SBOM artefact. Per framework §3A weekly cadence; the
  quarterly review confirms the weekly cadence has been
  maintained.
- [ ] **Suppression review** — `.sca/suppressions.yaml` entries
  expiring within 90 days; per framework Section 3 "suppression
  spec" — entries default to 90-day expiry from `suppressed_at`.
  Renew, remediate, or document removal per the quarterly review
  cycle. RACI matrix §4.3 row 6 R = reviewer agent + operator.
- [ ] **Dependency rotation candidates** — outdated pins beyond
  **12 months**; per framework §3 "operator's quarterly rotation
  cycle is the scope addition" — the quarterly review identifies
  which pinned dependencies are candidates for the next rotation
  branch; rotation itself executes via the change-management
  procedure §6.2 pinned-dependency category workflow.
- [ ] **Fresh-resolution check** — invoke
  `bin/tnv-sca-scan.ps1 -CheckFreshResolution` against the current
  `requirements.txt` to confirm the pinned set resolves cleanly on
  a fresh laptop (per vulnerability-management §4.1a and BCP §3
  step 3). Any `RESOLUTION-DRIFT-*` finding from this quarter MUST
  be reviewed and closed: either the conflicting pins are resolved
  in a `requirements.txt` update (per §3C patching workflow), or
  the conflict is documented as a suppression with an explicit
  unreachability rationale. The fresh-resolution check complements
  the SCA scan above — pip-audit catches published CVEs; the
  resolution check catches transitive-dependency conflicts that
  would block laptop-loss recovery.

### 3.5 Privacy + data classification (per privacy framework §3 + per-tenant trigger surface)

- [ ] **Per-tenant trigger-surface audit refresh** — for tenants
  with changes since prior quarter (added jurisdictions, changed
  EXIF / site.toml fields, new sites), refresh the per-tenant
  audit per `compliance/audit/per_tenant_trigger_surface.md`
  framework. The framework's Section 0 / item 8 review-cadence
  row anchors the quarterly trigger.
- [ ] **Active per-tenant DPA review** — DPAs nearing renewal
  (typically annual term per DPA template §12); for each: confirm
  the per-tenant §11 fill-in (DPA-approved egress channels) is
  current; confirm the §10 fill-in (cloud sub-service opt-in
  references) matches the active opt-in inventory from §3.1 item
  3; flag DPAs whose renewal date is within next 90 days. This
  is the quarterly DPA-approval audit implied by
  `compliance/frameworks/data_leakage_prevention.md` §2 channel
  matrix "Per-tenant DPA approval required" column — every
  channel whose row carries "Yes" needs a current DPA on file.
- [ ] **Masking-policy coverage review** — confirm `[masking]`
  blocks active in `site.toml` for every tenant with non-Public
  sensitivity classes per the privacy framework's 9-class
  inventory (`compliance/frameworks/privacy_pii_protection.md`
  Section 2). Pull `data.masked` events for the quarter; sample
  10% verifying salt rotation + masking-context configuration
  per cloud-service-governance §3.

### 3.6 Incident + business continuity drills (per IR §5 + BCP §7)

- [ ] **Quarterly IR tabletop exercise** — per
  `compliance/runbooks/incident_response.md` §5.1: P1 scenarios
  minimum quarterly. Pick one IR scenario from §5.4 (e.g.,
  EPA notifies us of a third-party-flagged super-emitter our
  survey did not detect; operator laptop stolen at trade
  conference; customer disputes a critical-tier substation
  detection; cross-tenant data leak from malformed
  `summary.json`; NERC FERC subpoena for substation mission
  records); walk through the runbook; debrief.
- [ ] **Quarterly BCP tabletop** — per
  `compliance/runbooks/business_continuity_plan.md` §7: quarterly
  tabletop walk-through of the laptop-loss procedure. Per BCP §7
  footnote: a real-incident debrief replaces the quarterly
  tabletop for that quarter.
- [ ] **Drill debrief logged** at
  `compliance/runbooks/drill_log.md` (currently a `<TODO: create
  on first drill>` placeholder per both IR §5.3 and BCP §7) with:
  date / scenario / attendees / runbook sections exercised /
  time-to-each-step / gaps observed / action items. **The
  quarterly self-assessment is the natural surface that creates
  this file** if it does not yet exist; the first quarterly
  review that runs a drill is responsible for creating
  `drill_log.md`.

### 3.7 Change management + audit log (per change-mgmt §6 + audit-log retention)

- [ ] **git log review** — commit-SHA list for the quarter;
  cross-check against `change.merged` events per the
  change-management procedure §4 step 11 (every merged PR emits
  one `change.merged` event). Per `compliance/frameworks/monitoring_activities.md`
  §2 row 21: "Operator audit-trail; quarterly compliance review
  (the universal change-management audit anchor — every merged
  PR emits one of these per the change-management procedure §4
  step 11)". Mismatches (commits with no matching audit event;
  audit events with no matching commit) are documented findings.
- [ ] **ADR review** — new ADRs added under `docs/adr/` this
  quarter; confirm each architectural-change ADR has a
  corresponding `change.merged` event with
  `details.change_category == "model_version_promotion"` or
  similar per change-mgmt §6.
- [ ] **Audit-log integrity check** — sample 100 random events
  across the quarter's audit logs (`<site_dir>/analysis/audit_log.jsonl`);
  verify `schema_version == 1` + every event parseable as JSON +
  every event carries non-empty `tenant_id` + `event_type` in
  `KNOWN_EVENT_TYPES`. Per `compliance/audit_log_retention.md`
  HMAC-signed entries + append-only schema requirements.
- [ ] **`external_review.finding_remediated` events** — confirm
  pen-test / SCA / third-party-code-review findings closed within
  their CVSS-keyed deadlines per
  `compliance/frameworks/independent_security_review_roadmap.md`
  §5 (P1 30 days; P2 90 days; P3 next release). Pull all
  `external_review.finding_remediated` events for the quarter;
  cross-check against the findings register (when present;
  currently 0/6 review dimensions completed per roadmap §2).

### 3.8 Compliance documentation

- [ ] **ISO 27001 control map review** — any controls reclassified
  this quarter per `compliance/frameworks/iso_27001_control_map.md`
  Section 2.2 theme counts; re-tally if any framework's
  Section 7 review changed the verdict. The Q4 review folds the
  full re-tally into the annual handoff.
- [ ] **CAIQ / SIG template refresh** — placeholder count + per-
  tenant fill-ins requested this quarter; track which CAIQ /
  SIG questions were the most-asked in the quarter's tenant
  questionnaires per
  `compliance/questionnaires/caiq_v4_response_template.md`
  "Placeholder rows for remaining ~230 questions" + SIG Lite
  template "Placeholder rows for remaining ~175 questions".
- [ ] **Audit doc follow-up review** — new follow-up sections
  added to `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  this quarter (currently **27 as of 2026-05-23** including the
  twenty-sixth follow-up that introduces this runbook and the
  twenty-seventh follow-up that introduces the runbook index).
  Continual-improvement cycle per RACI matrix §5 commitment 6 is
  the metric.
- [ ] **Runbook index sanity check** — confirm
  `compliance/runbooks/README.md` reflects the current runbook
  inventory and any new runbooks added this quarter have their row
  in Section 2; new placeholder files referenced by runbooks have
  their row in Section 4. Per the index's §5.2 maintenance
  commitment, every follow-up that introduces a runbook MUST add a
  row — the quarterly review is the verification step. Anchors
  A.5.37 (Documented operating procedures).
- [ ] **Training smoke-test count reflects the actual number of
  `train(cfg)` entry points** (added 2026-05-23 thirty-third
  follow-up) — `tests/test_training_smoke.py` carries one
  smoke / wandb-on / mlflow-on triple per `ml/training/<domain>/<script>.py`
  that exposes a `train(cfg)` entry point (currently 6 scripts → 18
  tests + 2 agriculture backward-compat-bridge tests = 20 total).
  If a new training script lands without a matching smoke triple,
  the quarterly review flags the gap to the `cv-ml` agent for
  same-quarter closure. If an existing training script's `train(cfg)`
  signature changes (e.g., a required cfg key added), the existing
  smoke triple must be updated in lockstep — the per-script test
  helper functions `_<script>_cfg(tiny_cfg, tmp_path)` are the
  surface to keep in sync.

---

## Section 4 — Evidence collection

Per checklist item, this section documents **what evidence to
collect + where to file it**. The convention is a new directory
under `compliance/audit/quarterly/<YYYY>-Q<N>/` (with `<YYYY>` =
4-digit year and `<N>` = 1 / 2 / 3 / 4). Each quarter's directory
holds the per-category evidence files plus the sign-off document
(Section 5).

| Category | Evidence | Storage location |
|---|---|---|
| **Access reviews** (§3.1) | Windows account list + git access list snapshot (JSON or CSV); PAM-broker session export for the quarter | `compliance/audit/quarterly/<YYYY>-Q<N>/access_snapshot.json` |
| **Vendor + supplier review** (§3.2) | Supplier register diff vs. prior quarter (markdown); attestation-expiry list + 90-day flag set | `compliance/audit/quarterly/<YYYY>-Q<N>/supplier_diff.md` |
| **Threat-intel + monitoring effectiveness** (§3.3) | Feed-tagged items summary (rollup of 12-13 weekly digests per TI runbook §3.5); alert-rule false-positive count per rule per monitoring framework §5 | `compliance/audit/quarterly/<YYYY>-Q<N>/threat_intel_summary.md` |
| **Vulnerability management** (§3.4) | `bin/tnv-sca-scan.ps1` output JSON for the quarter's final-week scan + suppression-expiry list within 90 days + dependency-rotation candidate list | `compliance/audit/quarterly/<YYYY>-Q<N>/sca_summary.json` |
| **Privacy + data classification** (§3.5) | Per-tenant trigger-surface refresh diff (markdown) + masking-policy coverage table (which tenants have `[masking]` blocks active, which sensitivity classes are covered, sampled `data.masked` events) | `compliance/audit/quarterly/<YYYY>-Q<N>/privacy_summary.md` |
| **IR + BCP drills** (§3.6) | Drill debrief one-pager (date / scenario / attendees / runbook sections exercised / gaps / action items) | `compliance/runbooks/drill_log.md` (consolidated single file; one entry per drill) |
| **Change management + audit log** (§3.7) | `git log --since=<quarter-start> --until=<quarter-end>` output + cross-check against `change.merged` events + audit-log integrity sample (100 random events) + `external_review.finding_remediated` cross-check | `compliance/audit/quarterly/<YYYY>-Q<N>/git_log.txt` (+ inline notes in `sign_off.md` for the cross-check matrices) |
| **Compliance documentation** (§3.8) | ISO control map count diff vs. prior quarter + CAIQ / SIG placeholder count delta + audit doc follow-up count delta | `compliance/audit/quarterly/<YYYY>-Q<N>/iso_count_diff.md` |

### 4.1 Directory naming convention

`compliance/audit/quarterly/<YYYY>-Q<N>/` examples:

- `compliance/audit/quarterly/2026-Q3/` — Q3 2026, deadline October
  15, 2026.
- `compliance/audit/quarterly/2026-Q4/` — Q4 2026, deadline
  January 15, 2027 (the cross-year deadline; the directory uses
  the quarter year, not the deadline year).
- `compliance/audit/quarterly/2027-Q1/` — Q1 2027, deadline April
  15, 2027.

The directory itself is created at the start of the quarter (Day
1 of Jan / Apr / Jul / Oct); the evidence files accumulate
through the quarter; the sign-off document is committed within
5 business days of the review meeting (Section 6 step 4).

### 4.2 Honest framing — evidence is best-effort where the tooling is best-effort

The platform's audit log is the authoritative system of record for
the audit-log-anchored evidence rows (access events, change
events, vendor opt-in events, SCA findings, deliverable egress,
destruction). Evidence for these rows is straightforward to pull
via `tnv/audit_log.read_events(...)` per
`compliance/audit_log_retention.md`.

Evidence for the operator-IT-team-side rows (Windows account list,
git membership, PAM-broker session export, monitoring backend
ingestion check) is **operator-side best-effort**. Where the
operator IT team's tooling exports a list directly (Active
Directory PowerShell cmdlets; GitHub / GitLab API; the chosen PAM
broker's audit-event API; the chosen SIEM's query API), evidence
is a structured export. Where it does not, evidence is a manual
notes file. The runbook does NOT require the operator to build
new tooling; the evidence files document what the operator IT
team's existing tooling produces.

---

## Section 5 — Sign-off pattern

Each quarterly review produces a single sign-off document at
`compliance/audit/quarterly/<YYYY>-Q<N>/sign_off.md`. The
structure below is the standard template.

### 5.1 Header block

```
# Q<N> <YYYY> quarterly self-assessment sign-off

| Field | Value |
|---|---|
| Quarter | Q<N> <YYYY> |
| Window | <Jan 1 – Mar 31 | Apr 1 – Jun 30 | Jul 1 – Sep 30 | Oct 1 – Dec 31>
| Deadline | <April 15 | July 15 | October 15 | January 15>
| Actual completion date | <YYYY-MM-DD>
| Primary lead | <Operator IT lead name>
| Secondary lead | <Compliance lead name>
| Annual-cycle handoff | Yes (Q4 only) | No
```

### 5.2 Checklist execution

A reproduction of the Section 3 checklist with **per-item
checkboxes** (`[x]` for complete; `[ ]` for not complete; `[~]`
for partial); each completed item references the corresponding
evidence file from Section 4. Example:

```
### Access reviews (§3.1)
- [x] Windows user account audit — see access_snapshot.json (operator IT lead)
- [x] Git access audit — see access_snapshot.json (operator IT lead)
- [~] Vendor sub-service opt-in audit — 2 of 4 vendor attestations expired; flagged for §3.2 follow-up
- [x] Audit-log review for `review.state_changed` actors — see sign_off §findings below
- [x] PAM-broker access review — see access_snapshot.json
```

### 5.3 Findings

Any items that did NOT complete on schedule (`[~]` or `[ ]` from
the checklist), one row per finding:

| Finding | Category | Severity | Owner | Remediation plan | Target close date |
|---|---|---|---|---|---|
| <Description> | <§3.1 / §3.2 / ... / §3.8> | <P1 / P2 / P3> | <Role> | <Plan> | <YYYY-MM-DD> |

Severity tiers align with the IR runbook §2 P1 / P2 / P3 tiers (a
quarterly finding is not an incident, but the severity language is
shared for consistency).

### 5.4 Actions for next quarter

Items flagged this quarter that roll forward, one row per action:

| Action | Owner | Target completion |
|---|---|---|

Per RACI matrix §4.3 row interpretation note: "Periodic compliance
activities feed forward into the next quarter's checklist". The
"Actions for next quarter" section IS the feed-forward; the next
quarter's review opens by reading the prior quarter's
forward-actions and prepending them to its own checklist.

### 5.5 Sign-off signatures

```
| Role | Name | Date | Signature |
|---|---|---|---|
| Operator IT lead (primary lead) | <name> | <YYYY-MM-DD> | <wet-signature or e-sign reference> |
| Platform owner (Q4 co-lead) | <name> | <YYYY-MM-DD> | <wet-signature or e-sign reference> |
| Compliance lead (drafter) | <name> | <YYYY-MM-DD> | <wet-signature or e-sign reference> |
| (Optional) Counsel | <name> | <YYYY-MM-DD> | <wet-signature or e-sign reference> |
```

The Operator IT lead + Platform owner signatures are **required**
for Q4 (annual handoff). For Q1 / Q2 / Q3, only the Operator IT
lead signature is required; Platform owner co-signature is
optional but recommended when the findings list includes any P1
or P2 row.

The Counsel signature is optional and indicated only when the
quarter's findings include any item touching DPA / NDA / breach
notification / regulator inquiry per IR runbook §4.

### 5.6 No audit-log event for sign-off

The sign-off document itself is **NOT** emitted as a platform-side
audit-log event. Per the hard constraint (no new audit-log event
types), the existing **21 `KNOWN_EVENT_TYPES`** cover the
quarterly-review surface via the events referenced in §3.1–§3.7;
the sign-off document is the **paper artefact** that ties the
events together. Future TODO: if a 22nd event type
(`compliance.quarterly_review_signed_off` or similar) is added in
a later revision, the sign-off document would emit it via the
change-management procedure §6.5 audit-log-event-registry category.

---

## Section 6 — Operator workflow (the runbook itself)

The runbook prescribes a four-stage workflow per quarter. Times
below are wall-clock relative to the deadline (April 15 / July 15
/ October 15 / January 15).

### 6.1 Stage 1 — 2 weeks before deadline (preparation)

- Operator IT lead schedules the review meeting (target a 2-3
  hour block; small-operator teams may use a single 2-hour
  block).
- Operator IT lead creates the quarter's directory
  `compliance/audit/quarterly/<YYYY>-Q<N>/` (if not already
  created at quarter-start).
- Compliance lead circulates the Section 3 checklist via the
  operator's standard communication channel; tags each item with
  the assigned owner per RACI matrix §4.3.
- Each owner confirms receipt + acknowledges evidence-collection
  task per Section 4.

### 6.2 Stage 2 — 1 week before deadline (evidence collection)

Evidence-collection tasks (per Section 4 assignments) complete:

- Operator IT lead pulls Windows + git + PAM evidence
  (`access_snapshot.json`).
- Category leads pull supplier-register diff
  (`supplier_diff.md`).
- Compliance lead pulls TI + monitoring effectiveness summary
  (`threat_intel_summary.md`).
- Reviewer agent + operator pulls SCA summary
  (`sca_summary.json`).
- Operator pulls per-tenant trigger-surface diff + masking
  coverage (`privacy_summary.md`).
- Operator pulls git-log + change-event cross-check
  (`git_log.txt` + inline notes).
- Compliance lead pulls ISO count diff (`iso_count_diff.md`).

All evidence files committed to the quarter's directory by **end
of week before deadline**.

### 6.3 Stage 3 — Deadline week (review meeting)

The review meeting (target 2-3 hours; can be compressed to 2 hours
in small-operator teams):

1. Walk through the checklist (Section 3.1 through §3.8).
2. For each section, the responsible owner reports out:
   evidence file references, items complete vs. not complete,
   anomalies flagged.
3. Discuss any "did not complete" items + assign severity per
   the IR runbook §2 P1 / P2 / P3 framing.
4. Identify items for next quarter; document in the sign-off
   document's "Actions for next quarter" section.
5. For Q4 only: explicitly execute the annual-cycle handoff per
   §2.1.
6. Designate the sign-off drafter (default = Compliance lead).

### 6.4 Stage 4 — Within 5 business days (sign-off committed)

- Sign-off drafter completes the sign-off document
  (`compliance/audit/quarterly/<YYYY>-Q<N>/sign_off.md`)
  following Section 5 template.
- Sign-off document is committed to git as a `change.merged`
  event per change-management procedure §6.4 (compliance-doc
  category), with the change-merged event's
  `details.change_category` set to
  `"compliance_doc"` and `details.audit_doc_follow_up_section`
  null (the quarterly sign-off is not a regulatory-audit
  follow-up).
- Signatures collected from required signers (Section 5.5).
- Cross-reference added in
  `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  next follow-up section if any P1 finding requires escalation
  per the regulatory threshold audit cycle.

### 6.5 Stage 5 — Within 30 days (post-sign-off remediation)

- Any P1 findings escalated per IR runbook severity tier (P1 =
  4-hour acknowledgement; 24-hour response; 5-business-day
  postmortem). The P1 finding triggers an IR runbook section
  invocation (most commonly §C.6 for access-control findings,
  §E.5 for vendor / dependency findings, §D for regulatory
  findings).
- Any P2 findings remediated within 30-day window per IR
  runbook §2.
- P3 findings rolled into the next quarter's "Actions for next
  quarter" tracker.

---

## Section 7 — Honest scope statement + document control

### 7.1 Honest scope statement

**"Implemented (basic)" framing.** The platform's posture on ISO
A.5.36 is now:

- **Implemented**: the original verdict (anchored to the annual
  regulatory threshold audit + per-domain publishability gates
  in `tnv/<domain>.py` + the `tests/test_invariants.py`
  invariant suite).
- **Implemented (basic)** (new): the documented quarterly cadence
  + unified checklist (Section 3) + evidence-collection
  convention (Section 4) + sign-off pattern (Section 5) +
  operator workflow (Section 6).

The "basic" qualifier is honest: this runbook documents the
**procedural cadence + unified checklist + sign-off pattern**, not
a continuous-compliance automation platform.

**"Advanced" (not implemented; not on roadmap)** would mean:
continuous-compliance automation via a GRC platform (Vanta /
Drata / SecureFrame / OneTrust / Whistic) that:

- Tracks attestation expiries automatically with alert-on-expiry.
- Monitors sub-processor change notifications via vendor API
  webhooks.
- Maintains real-time control-coverage dashboards mapped to ISO
  27001 / SOC 2 / CAIQ / SIG controls.
- Automates evidence collection via direct integrations with
  Windows AD / GitHub / PAM brokers / SCA tools / SIEM /
  cloud-storage backends.
- Produces automated quarterly reports without operator
  intervention.

None of the advanced controls is in scope for the single-laptop
platform posture today, and none is on the platform's roadmap. A
tenant requesting "advanced"-grade GRC tooling is pointed to this
Section 7.1 and asked to escalate to per-tenant counsel; if the
tenant requires a specific GRC platform integration, the operator
IT team selects + configures the platform side at their own
expense, and this runbook becomes the **input** to the GRC
platform's quarterly-review workflow (not a replacement).

**Honest reality on small-operator scope.** A small-operator team
(single-person operator + part-time IT lead + part-time platform
owner) may consolidate the full Section 3 checklist into a
**single 2-hour session** per quarter, with the same operator
preparing most evidence files and the IT lead + platform owner
reviewing them in the meeting. This runbook documents the
procedure's SCOPE; it does NOT mandate a multi-day workshop or a
multi-person review committee. The procedure scales to the team.

### 7.2 What is NOT in scope for this runbook

- **Annual obligations** — the annual review cycle is separate;
  cross-references at §1.3.
- **Independent (external) reviews** — pen-test / code-review /
  SOC 2 / ISO 27001 certification are anchored at
  `compliance/frameworks/independent_security_review_roadmap.md`
  §5 (annual cadence). The quarterly self-assessment references
  external-review findings via the
  `external_review.finding_remediated` audit-event check (§3.7
  item 4) but does not execute external reviews.
- **Per-incident reviews** — incident postmortems are anchored at
  `compliance/runbooks/postmortem_template.md` + IR runbook §6.
- **Operator's broader business compliance reviews** — operator
  IT scope.
- **Per-tenant compliance attestation** — the per-tenant DPA +
  audit-doc + per-tenant trigger-surface artefacts collectively
  serve the per-tenant attestation surface; the quarterly review
  is platform-wide, not per-tenant.

### 7.3 Document control

- **Current version**: v1.0
- **Last reviewed**: 2026-05-23
- **Next scheduled review**: 2027-05-23 (annual minimum); earlier
  if any of the cross-referenced framework / runbook documents
  introduces a new quarterly cadence (the Section 3 inventory
  needs the new item) or removes an existing one (the Section 3
  item is retired with cross-reference to the removing change).
- **Document owner**: `compliance` agent.
- **No new audit-log event types**: the existing **21
  `KNOWN_EVENT_TYPES`** in `tnv/audit_log.py` cover the
  quarterly-review surface via the events referenced in §3.1
  through §3.7. The runbook is documentation-only; no code
  change.

### 7.4 Change log

| Version | Date | Author | Summary of changes |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authored runbook. Consolidates **8 quarterly cadences** previously scattered across access-control policy §5.2 + supplier-relationships §4.2 + threat-intel runbook §3.5 + DLP framework §4.3 / §6.4 + monitoring framework §6.4 + vulnerability-management framework §3 + IR runbook §5 + BCP §7 into a single procedure. Defines: 4-quarter cadence calendar (Section 2); unified 8-category checklist with ~30 line items (Section 3); evidence-collection convention with new `compliance/audit/quarterly/<YYYY>-Q<N>/` directory pattern (Section 4); sign-off document pattern (Section 5); 5-stage operator workflow (Section 6); honest-scope statement on "basic" vs. "advanced" (Section 7.1). Closes ISO/IEC 27001:2022 A.5.36 from **Implemented** (without "basic" qualifier) to **Implemented (basic)** as the formal quarterly-cadence anchor. No new audit-log event types (existing 21 cover the surface). No code changes; no pytest changes (140/140 unchanged). |

### 7.5 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Operator IT lead | `<TODO: assign>` | | |
| Platform owner | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Counsel (optional) | `<TODO: assign>` | | |

### 7.6 Cross-references

- `compliance/frameworks/iso_27001_control_map.md` Section 2.3 +
  §2.4 — A.5.36 control row (refreshed 2026-05-23 to
  **Implemented (basic)** with this runbook as the anchor).
- `compliance/frameworks/access_control_policy.md` §5.2 — the
  authoring quarterly access-review cadence; cross-referenced
  in §3.1.
- `compliance/frameworks/supplier_relationships.md` §4.2 — the
  authoring quarterly supplier-review cadence; cross-referenced
  in §3.2.
- `compliance/runbooks/threat_intelligence_consumption.md` §3.5
  — the authoring quarterly feed-effectiveness review;
  cross-referenced in §3.3.
- `compliance/frameworks/data_leakage_prevention.md` §2 channel
  matrix (DPA-approval column) + §4.3 (checklist as evidence) —
  the implied quarterly DPA-approval audit; cross-referenced in
  §3.5.
- `compliance/frameworks/monitoring_activities.md` §6.4 — the
  authoring quarterly monitoring + alert-rule effectiveness
  review; cross-referenced in §3.3.
- `compliance/frameworks/vulnerability_management.md` §3A / §3B
  — the authoring quarterly SCA + suppression review +
  dependency rotation; cross-referenced in §3.4.
- `compliance/frameworks/raci_matrix.md` §3.3 + §4.3 — the
  periodic-compliance category sub-matrix; the quarterly
  self-assessment IS the platform-side procedure that the
  RACI matrix §4.3 sub-matrix's rows execute.
- `compliance/runbooks/business_continuity_plan.md` §7 — the
  authoring quarterly BCP tabletop; cross-referenced in §3.6.
- `compliance/runbooks/incident_response.md` §5 — the authoring
  quarterly IR drill; cross-referenced in §3.6.
- `compliance/frameworks/independent_security_review_roadmap.md`
  §5 — the **annual** independent-review cadence; the
  quarterly review intersects via the
  `external_review.finding_remediated` audit-event check (§3.7
  item 4) but does NOT execute external reviews.
- `compliance/runbooks/change_management_procedure.md` §6.4
  (compliance-doc category) — the change-management path
  through which the sign-off document itself is committed.
- `compliance/audit_log_retention.md` — the per-event retention
  class anchor for the audit-log integrity check (§3.7 item 3).
- `compliance/questionnaires/caiq_v4_response_template.md` GRC
  domain — GRC-05 pre-baked answer anchored to this runbook.
- `compliance/questionnaires/sig_lite_response_template.md`
  Section B — B.1.5 pre-baked answer anchored to this runbook.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md` —
  parent audit document; the twenty-sixth follow-up section
  documents this runbook's authoring.
