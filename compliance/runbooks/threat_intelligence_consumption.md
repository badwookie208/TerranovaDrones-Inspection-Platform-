# Threat Intelligence Consumption Runbook — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead (feed consumption + escalation); per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.7 ("Threat intelligence" — closed from **Operator-dependent** to **Implemented (basic)** by this runbook); thirteenth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. |
| Companion runbooks | `compliance/runbooks/incident_response.md` (IR runbook — this runbook ESCALATES into IR); `compliance/runbooks/business_continuity_plan.md` (BCP); `compliance/frameworks/cloud_service_governance.md` (cloud-service governance — vendor-breach intelligence cross-references the vendor-attestation checklist). |
| Review cadence | Annual minimum (Section 3.6); quarterly feed-effectiveness review (Section 3.5); sooner on any of: a new tenant domain added to the platform's footprint, a feed source publishing a name / URL / hosting change, a vendor on the platform's attestation list publishing a breach. |
| Standards referenced | ISO/IEC 27001:2022 A.5.7 (Threat intelligence); NIST SP 800-150 "Guide to Cyber Threat Information Sharing"; NIST SP 800-161 Rev 1 (supply-chain risk); NIST SP 800-53 RA-5 (vulnerability monitoring); NERC CIP-008-6 R4 (1-hour E-ISAC reporting clock — cross-referenced from IR runbook §C.1); TSA Pipeline Security Guidelines (oil & gas); USDA NASS / CIPSEA guidance (agriculture). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required for any breach-notification decision; the platform
does not interpret regulatory exposure on a tenant's behalf.**

This runbook documents how the operator team consumes external threat
intelligence (TI) — vendor, sector, and national-level security
advisories — and escalates actionable items into the platform's
incident-response process. It is **NOT** a threat-intel production
runbook (the platform does not publish CTI to others) and is **NOT** a
Security Operations Centre (SOC) playbook (the platform has no SOC).
It IS a documented operator-side consumption process so a tenant
auditor can answer "how does this platform learn about emerging
threats relevant to the data we entrust to it?".

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This runbook defines:

- The **feed inventory** the operator team subscribes to (Section 2).
- The **operator consumption procedure** — daily review, weekly
  digest, quarterly + annual review (Section 3).
- The **escalation matrix** that routes actionable items into the IR
  runbook or other compliance procedures (Section 4).
- The **honest operational constraints** of an operator-team-staffed,
  business-hours-best-effort TI function (Section 5).

The runbook closes ISO/IEC 27001:2022 A.5.7 from **Operator-dependent**
to **Implemented (basic)**. The "basic" definition: documented feed
inventory + operator consumption procedure + escalation matrix.
**Advanced** (not implemented) would mean a Security Operations Centre
with 24/7 monitoring, automated TI consumption tooling (MISP / TAXII /
STIX integration), and threat hunting on operator endpoints.

### 1.2 What "threat intelligence" means in this runbook

Three concentric scopes:

- **Vendor-level** — security advisories from vendors whose code or
  services the platform depends on (W&B / Databricks Managed MLflow
  per `compliance/audit/cloud_service_vendor_attestations.md`; DJI /
  FLIR / Pix4D SDKs; pinned Python dependencies in `requirements.txt`
  such as torch / Pillow / rasterio / numpy / GDAL).
- **Sector-level** — advisories from sector ISACs (E-ISAC for
  substation tenants; ONE-ISAC / formerly ONG-ISAC for oil & gas;
  Food and Ag-ISAC for agriculture; NERC Lessons Learned for utility-
  connected solar + substation; DOE CESER for cross-energy-sector).
- **National-level** — advisories from CISA (cross-domain
  vulnerabilities, ICS), NIST NVD (Python dependency CVEs), state
  Attorney General data-breach bulletins where applicable.

### 1.3 In scope

- Feeds documented in Section 2.
- Operator review cadence (daily / weekly / quarterly / annual).
- Escalation paths into the IR runbook and other compliance
  procedures.
- Cross-references to the vendor-attestation checklist (cloud-service
  governance framework) when a TI item concerns a vendor on the
  platform's attestation list.

### 1.4 Out of scope

- A **Security Operations Centre (SOC)** — the platform has none.
- **24/7 monitoring** — the operator team is business-hours-best-
  effort (Section 5 + IR runbook §2.1 "on-call capacity — honest
  statement").
- **Automated TI consumption tooling** — no MISP / TAXII server /
  STIX-aware integration today. Feeds are reviewed by a human via
  email subscription or RSS aggregator.
- **Threat-hunting on the operator's laptop endpoints** — the
  operator's Windows laptop OS, the operator's IdP, and the operator's
  email transport are the **operator's IT team's** scope, consistent
  with the BCP scope statement (`compliance/runbooks/business_continuity_plan.md` §1.2)
  and `compliance/frameworks/soc2_type_ii_scope.md` "Out of scope —
  the operator's underlying Windows laptop OS".
- **Threat-intel PRODUCTION** — the platform does not publish CTI to
  any external sharing community. This runbook is consumption only.

---

## Section 2 — Per-domain feed inventory

The table below enumerates the feeds the operator team subscribes to.
Each row was verified against the source's current canonical URL on
2026-05-22 (see Section 2.1 for migration / rename notes — three of
the feeds below have changed names or hosts since 2018 and the
historical names are documented honestly rather than papered over).

| Feed | Source URL | Relevance | Subscription mechanism | Cadence | Reference standard |
|---|---|---|---|---|---|
| CISA Cybersecurity Alerts & Advisories | https://www.cisa.gov/news-events/cybersecurity-advisories | Cross-domain (vendor CVEs, KEV catalogue, sector advisories) | RSS — https://www.cisa.gov/cybersecurity-advisories/all.xml — AND CISA's GovDelivery email subscription (recommended primary since the 2024 distribution-strategy shift toward email + social) at https://www.cisa.gov/about/contact-us/subscribe-updates-cisa | Daily review (business hours) | NIST SP 800-150 (Guide to Cyber Threat Information Sharing) |
| CISA ICS Advisories | https://www.cisa.gov/news-events/ics-advisories | Substation domain (BES SCADA / ICS) + oil & gas (pipeline SCADA, OT) | RSS — https://www.cisa.gov/cybersecurity-advisories/ics-advisories.xml — AND CISA GovDelivery email subscription (ICS topic) | Daily review (business hours) | NIST SP 800-150 + NIST SP 800-82 Rev 3 (Guide to OT Security) |
| CISA Known Exploited Vulnerabilities (KEV) Catalog | https://www.cisa.gov/known-exploited-vulnerabilities-catalog | Cross-domain — KEV entries are the highest-priority CVE class (BOD 22-01 driven; actively exploited) | GovDelivery email subscription (KEV topic — CISA moved KEV subscribers off RSS in 2024 per the public distribution-strategy announcement); API at https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json | Daily review (business hours) | CISA Binding Operational Directive 22-01 |
| E-ISAC (Electricity ISAC) | https://www.eisac.com/ | Substation domain — BES Cyber Systems; NERC CIP-008-6 cross-reference | Member portal (free membership; bi-directional sharing; operator must apply via MemberServices@eisac.com); the member portal carries the advisories + the All-Points Bulletins (APBs) | Per portal alert (push notifications + portal review) | NERC CIP-008-6; NERC E-ISAC Membership Agreement |
| ONE-ISAC (formerly ONG-ISAC — Oil & Natural Energy ISAC) | https://oneisac.org/ | Oil & gas (methane) domain — pipeline / E&P / refining cyber threat intel | Member portal (membership eligibility expanded 2025 to include solar / wind / hydrogen / alternative energy); operator must apply via the membership committee. | Per portal alert | TSA Pipeline Security Guidelines; CISA Energy ONG Subsector Council |
| Food and Ag-ISAC | https://www.foodandag-isac.org/ | Agriculture domain — farmer-data confidentiality; ransomware targeting agricultural operators | Member portal (founded 2023; part of IT-ISAC's Association Partner Program); weekly threat reports + alerts | Weekly digest review | CIPSEA + 7 U.S.C. § 2276 + USDA NASS guidance + American Farm Bureau Privacy and Security Principles for Farm Data |
| NERC Event Analysis Lessons Learned | https://www.nerc.com/programs/event-analysis/lessons-learned | Solar (utility-connected) + substation — operational + cyber lessons from real BES events | No public RSS feed (verified 2026-05-22); operator subscribes via the NERC Standards Newsletter / Event Analysis distribution list (operator's IT lead requests via NERC) | Monthly review | NERC EOP / PRC / CIP standards |
| DOE CESER (Cybersecurity, Energy Security & Emergency Response) | https://www.energy.gov/ceser/office-cybersecurity-energy-security-and-emergency-response | Cross-energy-sector (solar + substation + oil & gas) — DOE-issued technical advisories; CRISP analytics | CESER email alert signup (linked from the office homepage); operator's IT lead enrols | Monthly review | DOE Energy Sector Cybersecurity Framework Implementation Guidance |
| NIST National Vulnerability Database (NVD) | https://nvd.nist.gov/vuln/search | Cross-domain — Python dependency CVEs pinned in `requirements.txt`; vendor-software CVEs | NVD 2.0 REST API (preferred — NIST deprecated the RSS feeds in 2024 per the NVD Data Feeds page); operator pulls a weekly CVE-by-product query against the pinned-dependency list | Weekly review | NIST SP 800-53 RA-5 (Vulnerability Monitoring) + NIST SP 800-161 Rev 1 (supply-chain risk) |
| Vendor security bulletins (per-vendor) | Per-vendor pages: W&B at https://wandb.ai/site/security; Databricks at https://www.databricks.com/trust; DJI at https://security.dji.com/; FLIR/Teledyne at https://www.flir.com/support/security/; Pix4D at https://support.pix4d.com/ (security bulletins live in the support portal — vendor-account login required) | Vendor-CVE / supply-chain — cloud sub-service organisations + drone-SDK + camera-firmware + photogrammetry-SDK | Per-vendor — email subscription where offered; vendor account-team relationship for the SaaS vendors (W&B + Databricks per `compliance/audit/cloud_service_vendor_attestations.md`); RSS where available | Per-vendor cadence (typically weekly review across the per-vendor pages) | NIST SP 800-161 Rev 1 |
| State Attorney General data-breach bulletins | Per-state pages (e.g., California Office of the AG breach reports at https://oag.ca.gov/privacy/databreach/list; Washington at https://www.atg.wa.gov/data-breach-notifications; New York at https://ag.ny.gov/internet/data-breach) | Cross-domain — bulletins on breaches affecting vendors / sectors with current tenant exposure; cross-reference `compliance/jurisdictions/us_state_breach_notification_matrix.md` | Per-state portal subscription where offered; otherwise quarterly portal sweep | Quarterly review | State breach-notification statutes per `compliance/jurisdictions/us_state_breach_notification_matrix.md` |

**Total feeds: 11** — 3 CISA (advisories / ICS / KEV) + 3 sector
ISACs (E-ISAC / ONE-ISAC / Food and Ag-ISAC) + 2 sector-government
(NERC Lessons Learned / DOE CESER) + 1 cross-domain (NIST NVD) + 1
vendor-aggregate row (covers W&B / Databricks / DJI / FLIR / Pix4D) +
1 state-AG aggregate row.

### 2.1 Migration / rename history (honest source-of-truth log)

Three feeds in Section 2 have changed names, hosts, or distribution
mechanisms since 2018. Documenting the history so an operator reading
this runbook in 2030 understands why an older citation points to a
different URL:

- **ICS-CERT folded into CISA in 2018.** The historical "ICS-CERT
  Advisories" feed at `ics-cert.us-cert.gov` was consolidated into
  CISA's ICS Advisories at `www.cisa.gov/news-events/ics-advisories`
  when the Cybersecurity and Infrastructure Security Agency was
  established in November 2018. Older platform documents or vendor
  references that cite "ICS-CERT" should be read as "CISA ICS
  Advisories".
- **ONG-ISAC renamed to ONE-ISAC in 2024-2025.** The "Oil & Natural
  Gas ISAC" rebranded to the "Oil and Natural Energy ISAC" as part of
  expanding membership eligibility to solar, wind, hydrogen, and other
  alternative / renewable energy companies. The legacy `ongisac.org`
  domain may still resolve; the canonical URL is now
  `https://oneisac.org/`. Documents citing "ONG-ISAC" are aliases for
  ONE-ISAC.
- **Ag-ISAC superseded by Food and Ag-ISAC in 2023.** No standalone
  "Ag-ISAC" exists on the National Council of ISACs roster as of
  2026-05-22. The Food and Ag-ISAC was founded in 2023 (operated by
  IT-ISAC) and is the canonical agriculture-sector feed. The American
  Farm Bureau Federation partnered with Food and Ag-ISAC in 2024 to
  extend coverage to producers. Documents citing "Ag-ISAC"
  generically should be read as the Food and Ag-ISAC.

Additionally:

- **CISA shifted alert distribution from RSS to email + social in
  2024.** The Cybersecurity Alerts & Advisories page is still
  published, but CISA's primary distribution channel is now
  GovDelivery email subscription + the @CISACyber handle on X. RSS
  feeds remain available for the advisories page and the ICS
  advisories page; KEV subscribers must use the GovDelivery topic.
  This is why Section 2 lists email subscription as the recommended
  primary mechanism with RSS as the secondary mechanism.
- **NIST NVD deprecated legacy RSS feeds in 2024.** The NVD Data
  Feeds page indicates the 2.0 REST API is the preferred way to stay
  up to date; the legacy RSS feeds are scheduled for retirement.
  Section 2's NIST NVD row reflects the API-first approach.

### 2.2 Per-domain coverage matrix

| Platform domain | Primary feed(s) | Secondary feed(s) |
|---|---|---|
| Solar (PV thermography) | NERC Lessons Learned (utility-connected solar); DOE CESER | CISA Advisories; NIST NVD (for the per-domain Python deps); vendor bulletins (DJI / FLIR for thermal cameras) |
| Substation (NERC CIP) | E-ISAC; CISA ICS Advisories; NERC Lessons Learned | DOE CESER; CISA KEV; vendor bulletins |
| Oil & gas (methane OGI) | ONE-ISAC (formerly ONG-ISAC); CISA ICS Advisories | DOE CESER; CISA KEV; vendor bulletins (FLIR for OGI cameras) |
| Agriculture (NDVI/NDRE) | Food and Ag-ISAC | CISA Advisories; NIST NVD; vendor bulletins (DJI for multispectral) |
| Cross-domain (Python deps, cloud sub-services, state PII) | CISA KEV; NIST NVD; State AG bulletins | CISA Advisories; vendor bulletins |

---

## Section 3 — Operator consumption procedure

This section mirrors the per-step structure of
`compliance/frameworks/cloud_service_governance.md` Section 4 and
`compliance/runbooks/operator_scheduled_deletion_procedure.md` —
numbered steps the operator follows; cadence rows at the end.

### 3.1 Initial setup (one-time per operator)

1. **Shared mailbox provisioning.** The operator's IT team issues a
   shared mailbox / distribution list (e.g.,
   `threat-intel@<operator-domain>`) accessible to the designated
   reviewers — typically the operator IT lead, the compliance lead,
   and the platform owner per the `<TODO: assign>` rows in this
   runbook's document control section. The shared-mailbox alias is
   recorded in the per-tenant onboarding checklist
   (`compliance/audit/per_tenant_onboarding_checklist.md`) so a tenant
   auditor can confirm the TI subscription is in place.
2. **Per-feed enrolment.** A designated operator subscribes the
   shared mailbox to each feed in Section 2:
   - CISA: GovDelivery topics — Cybersecurity Advisories All, ICS
     Advisories, KEV Catalog (separate topics per the 2024 strategy).
   - E-ISAC: apply for membership via MemberServices@eisac.com;
     login credentials provisioned to the shared mailbox.
   - ONE-ISAC: apply for membership via the membership committee on
     `oneisac.org`; credentials provisioned similarly.
   - Food and Ag-ISAC: membership via `foodandag-isac.org/membership`;
     weekly digest delivered to the shared mailbox.
   - NERC Lessons Learned: subscribe to the Event Analysis
     distribution list via NERC.
   - DOE CESER: email alert signup from the CESER homepage.
   - NIST NVD: an operator-developer pulls the 2.0 REST API against
     the pinned-dependency list weekly (Section 3.3 step 5).
   - Vendor bulletins: subscribe per-vendor (where offered); for
     SaaS vendors with no public security feed (Databricks), the
     operator's account team relationship is the feed channel.
   - State AG bulletins: subscribe per-state portal where the state's
     AG offers email alerts; quarterly portal sweep for the rest.
3. **RSS aggregator (optional).** Where a feed publishes RSS (CISA
   advisories pages still do as of 2026-05-22), the operator may
   route the RSS into a shared aggregator (e.g., Feedly, Inoreader)
   visible to the same designated reviewers. RSS is the **secondary**
   mechanism; email subscription is primary because CISA shifted
   distribution strategy to email in 2024.
4. **Record the subscription in the audit trail.** The operator
   commits a one-line entry per feed into the per-tenant onboarding
   checklist file (`compliance/audit/per_tenant_onboarding_checklist.md`)
   noting feed name + subscription mechanism + date enrolled. No new
   audit-log event type is introduced for TI subscription (consistent
   with the hard scope constraint: "no new audit events").

### 3.2 Daily review (business hours; 15-30 minutes)

A designated operator (rotating per the operator team's chosen
cadence) reviews CISA Advisories + CISA ICS Advisories + CISA KEV
delta + the inbox for any vendor / ISAC alerts received since the
prior review. The review tags each item as one of the four
dispositions below.

For each item the operator skims, the question is: does this item
mention ANY of —

- A vendor on the platform's `compliance/audit/cloud_service_vendor_attestations.md`
  list (W&B / Databricks Managed MLflow as of 2026-05-22; future
  vendors as added)?
- A Python dependency pinned in `requirements.txt` (torch, Pillow,
  numpy, rasterio, GDAL, exifread, Flask, FastAPI, pyproj, gdal-bin,
  etc.)?
- A drone SDK / camera firmware vendor (DJI / FLIR / Teledyne / Pix4D)?
- A protocol or framework the platform uses (Python interpreter, the
  PostGIS spec referenced in `CLAUDE.md` even though no live DB
  today, COG / GeoTIFF, GeoJSON, KML, XLSX-by-openpyxl, PowerShell
  for the `bin/*.ps1` tooling)?
- A regulatory regime governing a current tenant (NERC CIP, EPA
  OOOOb, PHMSA, CIPSEA, state breach-notification statutes per the
  10-state matrix)?

If yes — proceed to Section 3.3 (tagged-item triage). If no — log
"reviewed, not applicable" in the daily-review log (a single bullet
in the shared mailbox's weekly thread).

### 3.3 Tagged-item triage

For each tagged item the operator decides one of four dispositions.

1. **No action.** Tagged but not applicable on closer review (e.g., a
   CVE in a Python package version the platform does not pin; a
   substation advisory affecting a vendor model the platform never
   uses; an ISAC alert about a sector the platform's current tenants
   are not in). File the item in the per-quarter review log
   (Section 3.5) with a one-sentence rationale.
2. **Update required (no incident).** A vendor's pinned version has a
   newly published CVE that is NOT actively exploited and has NO
   known platform exploit path; OR a new vendor security best-
   practice has been published. Open a code-change ticket; coordinate
   with the `reviewer` agent on the upgrade. The change flows through
   the existing change-management surface (per `compliance/frameworks/iso_27001_control_map.md`
   §A.14.2.2 / §A.8.32) — no IR runbook escalation.
3. **Escalation required (IR runbook).** An actively-exploited CVE in
   a platform-critical dependency (KEV catalogue match against
   `requirements.txt`); OR a credential-compromise advisory affecting
   an operator-IT-team-issued credential class; OR a vendor SDK
   update advisory that the platform's pipeline depends on. Escalate
   via Section 4 (escalation matrix) into the IR runbook section
   indicated.
4. **Customer notification required.** A vendor on the platform's
   attestation list (`compliance/audit/cloud_service_vendor_attestations.md`)
   has a published breach OR a regulator (state AG, CISA, sector
   ISAC) has published a bulletin naming a vendor or sector with
   current tenant exposure. Notify affected tenants per DPA §8
   incident-response clause; cross-reference IR runbook §C.6
   (credential compromise) for the credential-side concurrent
   actions; cross-reference the cloud-service governance framework's
   §4.2 (disablement procedure) where the vendor relationship may
   need to be paused.
5. **NIST NVD weekly pull (sub-step of daily review on the chosen
   day).** Once per week, a designated operator-developer runs an
   NVD 2.0 REST API query against the pinned-dependency list
   (`requirements.txt` versions) and pipes the result through the
   four dispositions above. The query is a small ad-hoc script — not
   committed code, not a new platform module — and is documented in
   the weekly digest thread. **Tagged CVEs in pinned deps + monitoring
   framework alert rule #2 (Critical CVE) jointly drive the escalation
   path.** The CVEs are **corroborated via `bin/tnv-sca-scan.ps1`**
   per the vulnerability-management framework §3 ("Vendor-advisory-
   triggered scan" cadence in `compliance/frameworks/vulnerability_management.md`
   Section 3A) — the SCA runner provides a machine-readable
   confirmation and emits `dependency.cve_found` audit events for the
   `<site_dir>/analysis/audit_log.jsonl` trail. The monitoring
   framework's Section 5 alert rule #2 (Critical CVE in pinned
   dependency — `compliance/frameworks/monitoring_activities.md` §5.2)
   then routes the CISA-KEV-class or CVSS-v4 ≥9.0 event to operator
   on-call within the IR runbook §E.5 escalation path. The human-feed
   TI path (this runbook §3) and the machine-event monitoring path
   (the monitoring framework §5 alert rule #2) are operationally
   complementary — the TI runbook surfaces the bulletin; the SCA
   runner emits the audit event; the monitoring framework's alert
   rule fires; the IR runbook §E.5 procedure executes.

### 3.4 Weekly digest (1-2 hours)

Once per week (typically Friday afternoon), the designated reviewer
consolidates the week's tagged items into a short brief that the
operator IT lead and the compliance lead read together. The brief is
a single email to the shared mailbox containing:

- Total items reviewed; total items tagged; total items escalated.
- One bullet per "Escalation required" or "Customer notification
  required" item: feed source, item ID (CVE / advisory number), IR
  runbook section reached, current status.
- A "no action / update required" rollup count by feed.
- Any feed-health observations (a feed went silent for the week, an
  unexpected URL redirect, a portal access issue).

The weekly digest is the artefact a tenant auditor can request as
evidence that the TI consumption process is active. The digest
thread lives in the shared mailbox for 12 months minimum (matching
the operator IT team's email retention default).

### 3.5 Quarterly review (half-day; one per quarter)

Once per quarter, the compliance lead + the operator IT lead + the
platform owner review:

- The rollup of the 12-13 weekly digests since the previous quarterly
  review.
- The quarterly portal sweep of the State AG bulletins (where the
  state's portal does not offer email subscription).
- Feed effectiveness: any feed that produced zero actionable items
  for two consecutive quarters is a candidate for rotation OUT (with
  documented rationale); any new tenant-domain change since the last
  review is the trigger to rotate a new feed IN.
- The disposition log (Section 3.3) entries closed in the quarter —
  spot-check 10% for documentation completeness, mirroring the
  destruction-procedure quarterly audit-trail review at
  `compliance/runbooks/operator_scheduled_deletion_procedure.md` §9.

The quarterly review is documented as a single appended entry in the
weekly digest thread; no separate file.

**Cross-reference (added 2026-05-23 twenty-sixth follow-up):**
Quarterly feed-effectiveness review activities (feed subscription
review for the 11 feeds; alert-rule effectiveness review against
the 6 starter rules; SIEM ingestion completeness for the 21
`KNOWN_EVENT_TYPES`; CISA KEV cross-check) are consolidated at
`compliance/runbooks/quarterly_self_assessment.md` §3.3 alongside
the seven other quarterly cadences scattered across the framework +
runbook corpus. The substance of the TI quarterly review remains
anchored in this §3.5; the quarterly self-assessment runbook is the
unifying schedule.

### 3.6 Annual review

Once per year (anniversary of this runbook's v1.0 date — first annual
review due 2027-05-22), the compliance lead re-evaluates:

- The full feed list against the platform's tenant footprint at the
  time of the review (e.g., if no agriculture tenants are active,
  Food and Ag-ISAC moves to "subscribed but low-priority" rather than
  rotated out — sector ISAC memberships are durable).
- The migration / rename history (Section 2.1) — any feed source
  changes since the prior annual review.
- The version of this runbook itself (a v1.1 / v2.0 bump if the
  changes are material; a change-log entry in Section 6 otherwise).
- Cross-reference re-walk against the IR runbook (§C.6 / §E.5
  cross-references still valid?); against the cloud-service
  governance framework (vendor list in §2 still matches the
  attestation checklist?); against the per-tenant trigger-surface
  audit (any new exposure dimension that warrants a new feed?).

---

## Section 4 — Escalation matrix

Each row pre-fills the most likely cases. The "Deadline" column is
honest about the operator team's actual capacity (business-hours
best-effort except where a regulator-set clock applies; see
Section 5 + IR runbook §2.1).

| Feed category | Tagged-item type | IR runbook section + concurrent procedure | Deadline |
|---|---|---|---|
| CISA KEV catalogue addition | Actively-exploited CVE in a `requirements.txt`-pinned dependency | `compliance/runbooks/incident_response.md` §E.5 (vendor SDK breakage — patch-evaluation track); `reviewer` agent loop for the upgrade PR | 24h to escalate within the operator team; same-day patch evaluation; out-of-cycle release if exploit path is reachable from a live tenant deliverable |
| CISA ICS Advisory | ICS / SCADA vendor named, substation OR oil & gas tenant in scope | IR §C.6 (credential compromise — if the advisory implicates operator-IT-team-issued credentials) + tenant DPA §8 notification | 24h to escalate; tenant notification within the DPA §8 clock |
| E-ISAC alert (substation tenant active) | BES Cyber Security alert affecting an in-scope tenant's facility | IR §C.1 (BCSI inadvertent disclosure) + tenant CIP-008-6 R4 1-hour E-ISAC reporting flow | NERC CIP-008-6 1-hour clock applies to the tenant; the platform's role is evidence preservation per IR §C.1 step 8. Honest gap: see Section 5. |
| ONE-ISAC alert (oil & gas tenant active) | Pipeline / E&P / refining cyber threat affecting an in-scope tenant | IR §C.6 + IR §E.5 if a vendor SDK is implicated; tenant DPA §8 notification | 24h to escalate; PHMSA 1-hour clock applies to the tenant for confirmed releases (IR §A.4 / regulatory reporting) |
| Food and Ag-ISAC alert (agriculture tenant active) | Ransomware / data-confidentiality threat affecting an in-scope tenant | IR §C.3 (farmer data confidentiality breach) + state breach-notification matrix per `compliance/jurisdictions/us_state_breach_notification_matrix.md` | 24h to escalate; per-state clock applies if a breach actually occurs |
| Vendor breach (W&B / Databricks / DJI / FLIR / Pix4D published advisory) | Cloud sub-service OR drone SDK on the platform's attestation list | IR §C.6 (credential compromise — vendor-side credentials may be implicated) + `compliance/frameworks/cloud_service_governance.md` §4.2 (disablement procedure if appropriate); update `compliance/audit/cloud_service_vendor_attestations.md` row with the breach reference | 24h to escalate; cloud-service framework's "Exit-clean" principle applies if disablement is the right call |
| State AG data-breach bulletin | A vendor on the platform's attestation list OR a sector with current tenant exposure | IR §C.6 + state matrix (per `compliance/jurisdictions/us_state_breach_notification_matrix.md` for the affected state's clock) | Per state matrix deadline (CA / CO / NY / WA / FL = 30 days; TX = 60 days to individuals; etc.) |
| NIST NVD weekly pull match | New CVE in a `requirements.txt`-pinned dependency, not yet in KEV | `compliance/frameworks/iso_27001_control_map.md` §A.8.8 / §A.12.6.1 change-management path; `reviewer` agent loop; IR §E.5 if the CVE has a known exploit path | Next sprint (no acute incident); IR §E.5 immediately if a tenant pipeline is currently consuming the affected dependency |
| NERC Lessons Learned / DOE CESER monthly review | Sector-wide lesson with operational implications for a substation OR solar tenant | IR §A.5 (unauthorized airspace entry) if the lesson concerns flight ops; IR §B.4 (model_version drift) if the lesson concerns detection methodology | Monthly cadence; not acute unless a specific tenant exposure is identified |

### 4.1 Judgement calls made authoring this matrix

- **"E-ISAC alert ≠ NERC CIP-008-6 incident."** An E-ISAC bulletin
  delivered TO the operator team is not by itself a tenant-side
  Reportable Cyber Security Incident under CIP-008-6 R4. The matrix
  routes E-ISAC alerts into IR §C.1 because §C.1 is where the
  platform's evidence-preservation obligations sit; the
  tenant-side regulator-facing notification is the tenant's
  obligation, not the platform's (consistent with IR §4.1 "Tenant-
  first vs regulator-first").
- **"Vendor breach goes to §C.6 not a new §C.7."** The hard constraint
  prohibits new audit events and new vendor verification; the matrix
  routes vendor breaches into the existing §C.6 (credential
  compromise) plus the existing cloud-service governance §4.2
  disablement procedure rather than authoring a new §C.7. A vendor
  breach is operationally a credential-compromise scenario from the
  platform's perspective (the vendor's compromised systems may have
  held the operator's API tokens, dataset metadata, etc.).
- **"NVD weekly pull is not a daily review activity."** The matrix
  intentionally separates the NIST NVD weekly pull from daily CISA
  review. Rationale: CISA Advisories + KEV cover the highest-priority
  actively-exploited subset of NVD; NVD's full firehose is too noisy
  for a daily review by an operator-team-staffed function.
- **"State AG bulletins are quarterly except where the AG offers
  email subscription."** Some states (CA, WA, NY) publish breach
  bulletins frequently; others publish quarterly summaries; a few
  have no subscription mechanism at all. The matrix routes the
  email-subscription states to weekly review and the rest to the
  quarterly portal sweep.

---

## Section 5 — Honest operational constraints

- The platform's threat-intel function is **operator-team-staffed**,
  not 24/7. Daily reviews are best-effort during business hours.
  The shared mailbox receives feeds continuously, but a human
  reviewer is on the inbox only during the operator's business
  hours.
- Critical alerts that arrive outside business hours (e.g., a CISA
  KEV catalogue addition published at 22:00 local time on a Friday;
  an E-ISAC All-Points Bulletin published over a weekend) may exceed
  the operator team's response capacity until the next business day.
  This is documented honestly in `compliance/runbooks/incident_response.md`
  §2.1 ("on-call capacity — honest statement").
- The NERC CIP-008-6 1-hour reporting clock applies to the TENANT,
  not to the platform. The platform's role is evidence preservation
  per IR §C.1 step 8 — which the audit log handles continuously,
  even when no human reviewer is awake. The human-response gap is
  the operator team's response to a tenant phone call, not the
  platform's data-preservation function.
- This runbook is the platform's threat-intel CONSUMPTION procedure;
  it is **NOT a threat-intel PRODUCTION procedure**. The platform
  does not publish CTI to any sharing community (the operator team
  may, separately, share threat intelligence into an ISAC under the
  ISAC's bi-directional sharing agreement — but that is the operator
  team's action under the ISAC's membership agreement, not a
  platform function).
- This runbook is **NOT a SOC playbook**. The platform has no
  SOC / NOC / SIEM / 24/7 monitoring rotation. A tenant requesting
  SOC-level threat-intel consumption (real-time monitoring,
  automated TI ingestion via MISP / TAXII / STIX, threat hunting on
  endpoint telemetry) should escalate to per-tenant counsel; the
  platform's posture (single-laptop, no SaaS surface) does not
  warrant a SOC today, and growing one is out of scope for this
  runbook.
- **Best-effort feed-source availability.** Several feeds in
  Section 2 depend on third-party portal availability (E-ISAC,
  ONE-ISAC, Food and Ag-ISAC portals; CISA GovDelivery; vendor
  pages). If a feed source is unreachable for a sustained period,
  the quarterly review (Section 3.5) is the surface that catches
  the gap and triggers operator-side remediation (re-enrol,
  contact MemberServices, etc.).

---

## Section 6 — Document control

### 6.1 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-22
- **Next scheduled review**: 2027-05-22 (annual minimum per
  Section 3.6); earlier on any of: a new tenant domain added to the
  platform's footprint, a feed source publishing a name / URL /
  hosting change, a vendor on the platform's attestation list
  publishing a breach.

### 6.2 Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial authored runbook. Closes ISO/IEC 27001:2022 A.5.7 from **Operator-dependent** to **Implemented (basic)**. Feed inventory: 11 feeds across 4 platform domains + cross-domain (3 CISA + 3 sector ISACs + 2 sector-government + 1 NIST NVD + 1 vendor-aggregate + 1 state-AG aggregate). Three rename / migration histories documented honestly: ICS-CERT → CISA (2018); ONG-ISAC → ONE-ISAC (2024-2025); Ag-ISAC → Food and Ag-ISAC (2023). CISA email-over-RSS distribution-strategy shift (2024) and NIST NVD RSS deprecation (2024) documented. Operator consumption procedure: initial setup + daily review + tagged-item triage + weekly digest + quarterly review + annual review. Escalation matrix: 8 pre-filled rows routing into IR runbook §C.1 / §C.3 / §C.6 / §E.5 + cloud-service governance §4.2 + change-management path. Honest operational constraints: operator-team-staffed, business-hours-best-effort, no SOC, no 24/7. Cross-references to IR runbook §2.1 on-call capacity, BCP scope statement, cloud-service governance framework, per-tenant trigger-surface audit. |

### 6.3 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Operator IT lead | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Platform owner | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/runbooks/incident_response.md` §C.6 (credential
  compromise) and §E.5 (vendor SDK breakage) — the two IR runbook
  sections the threat-intel escalation matrix routes into most
  frequently; the IR runbook itself carries one-line back-references
  to this runbook §4 at the top of those sections.
- `compliance/runbooks/incident_response.md` §C.1 (BCSI inadvertent
  disclosure) — E-ISAC alerts route here for substation tenants;
  NERC CIP-008-6 1-hour clock is the tenant's obligation.
- `compliance/runbooks/incident_response.md` §C.3 (farmer data
  confidentiality breach) — Food and Ag-ISAC alerts route here for
  agriculture tenants; state breach-notification matrix carries the
  per-state clocks.
- `compliance/runbooks/incident_response.md` §2.1 ("on-call capacity
  — honest statement") — the parent honesty statement for the
  business-hours-best-effort constraint repeated in Section 5.
- `compliance/runbooks/business_continuity_plan.md` §1.2 — scope
  statement that endpoint threat-hunting is the operator IT team's
  responsibility, not the platform's; this runbook re-states the
  same boundary.
- `compliance/frameworks/cloud_service_governance.md` Section 4.2
  (disablement procedure) — invoked from the escalation matrix when
  a vendor breach implicates a cloud sub-service on the platform's
  attestation list.
- `compliance/audit/cloud_service_vendor_attestations.md` — the
  vendor list this runbook cross-references for vendor-bulletin
  relevance tagging.
- `compliance/audit/per_tenant_trigger_surface.md` — the audit that
  drives "which sector ISACs apply per tenant"; a substation tenant
  triggers E-ISAC relevance, an oil-and-gas tenant triggers
  ONE-ISAC relevance, etc.
- `compliance/audit/per_tenant_onboarding_checklist.md` — where the
  shared-mailbox alias and the per-feed enrolment records are
  captured during tenant onboarding (Section 3.1 step 4).
- `compliance/frameworks/iso_27001_control_map.md` §2.4 A.5.7 — the
  ISO control closed by this runbook (verdict transitioned from
  **Operator-dependent** to **Implemented (basic)**).
- `compliance/frameworks/iso_27001_control_map.md` §A.8.8 / §A.12.6.1
  (Management of technical vulnerabilities) — the upstream control
  that the NIST NVD weekly pull feeds into.
- `compliance/jurisdictions/us_state_breach_notification_matrix.md`
  — the per-state clock matrix referenced from the State AG
  bulletins escalation row.
- `compliance/agreements/data_processing_addendum_template.md` §8
  (Incident response) — the per-tenant DPA clause invoked when a
  tagged item rises to "Customer notification required".
- `requirements.txt` — the pinned-dependency list against which the
  NIST NVD weekly pull and the CISA KEV daily review are run.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  thirteenth follow-up — parent audit document recording this
  deliverable.
