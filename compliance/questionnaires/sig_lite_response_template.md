# SIG Lite (2024) — response template

Audit date: 2026-05-22
Owner: `compliance` agent
Status: **TEMPLATE**. Pre-baked answers below cover the platform
baseline for the ~25 most-frequently-asked SIG Lite questions. The
remaining ~175 questions are placeholder rows that a sales engineer
expands per-customer.

This is a sales-engineering deliverable, NOT a certification.

## Standard reference

- **Shared Assessments SIG 2024**. The 2024 update introduced two new
  risk domains: Supply Chain Risk Management and Artificial Intelligence.
- **SIG Lite** is the program-level variant (~126 questions in the
  Lite 2024 release; some implementations carry forward ~200 from
  the legacy SIG Lite). This template uses the 21-domain organisation
  introduced in SIG 2024, grouped under four control areas
  (Governance & Risk Management; Information Protection; IT Operations
  & Business Resilience; Security Incident & Threat Management).
- The 17 letter-coded risk domains (A-T excluding O / Q) are the
  legacy section labels; SIG 2024 reorganises but retains them.
  Where a question family overlaps with CAIQ v4.0.3, the answer
  cross-references rather than duplicates.

## Response columns

For each question:

- **Reference**: SIG section letter + question (e.g. `C.1.1`).
- **Question (paraphrased)**: short paraphrase.
- **Response**: one of `Yes` / `No` / `N/A` / `Partial`.
- **Evidence**: file path / function / cross-reference to CAIQ row.

## Quick map of platform position by SIG domain

| Section | Domain | Platform baseline position |
|---|---|---|
| A | Risk Assessment & Treatment | Partial; annual regulatory audit + per-domain punch lists. |
| B | Security Policy | Implemented (basic); the 14-framework + 7-runbook + agreement-template corpus in `compliance/` is the policy framework; the unified RACI matrix at `compliance/frameworks/raci_matrix.md` (v1.0, 2026-05-23) anchors the platform-owner's 7-commitment management-responsibilities list (Section 5) + the 19-role taxonomy (Section 2). Closes ISO/IEC 27001:2022 A.5.2 + A.5.4 ("the twofer"). The unified quarterly self-assessment runbook at `compliance/runbooks/quarterly_self_assessment.md` (v1.0, 2026-05-23) anchors B.1.5 (periodic compliance review cadence) — consolidates 8 quarterly cadences previously scattered across the framework + runbook corpus; closes ISO/IEC 27001:2022 A.5.36 from Implemented to Implemented (basic). |
| C | **Cybersecurity Incident Management** | Partial; same as CAIQ SEF-03. |
| D | **Data Privacy & Protection** | Strong; data-classification enums + DPA. |
| E | **Endpoint Security** | Operator-dependent. |
| F | Organizational Security | Operator-dependent. |
| G | Asset & Information Management | Strong; data-classification + retention matrix. |
| H | Human Resources Security | Mixed: H.1.1 (Confidentiality / NDA) Implemented (basic) per `compliance/agreements/non_disclosure_agreement_template.md` v1.0 (2026-05-23) — closes ISO/IEC 27001:2022 A.6.6 + ISO/IEC 27001:2013 A.13.2.4 (the only Annex A control that crossed themes in the 2022 restructure). H.1.2 through H.1.5 remain Operator-dependent (operator's HR / IT functions own employment agreements, background checks, training, termination). |
| I | Identity & Access Management | Partial; documented policy at `compliance/frameworks/access_control_policy.md` (6-role taxonomy + tenant isolation as primary control + §3.6 secrets-manager-of-record list added 2026-05-22 + §6.5 PAM-brokering posture for privileged access added 2026-05-23). No SSO, no MFA, no internal IAM at platform level — operator's Windows account is the authentication boundary; no platform-internal PAM broker — operator IT team's chosen PAM tool (CyberArk / BeyondTrust / Entra PIM / Boundary / Teleport / AWS IAM Identity Center / Azure AD PIM) brokers Operator IT lead privileged access per §6.5. |
| J | IT Operations Management | Implemented (basic); documented change-management procedure at `compliance/runbooks/change_management_procedure.md` (v1.0, 2026-05-23) — twelve change categories + four-tier risk classification rubric + 13-step trunk workflow + approval matrix + per-category execution detail + rollback procedures; new `change.merged` audit event (`KNOWN_EVENT_TYPES` 20 → 21); permanently capped at "basic" under no-formal-ticketing-system constraint. |
| K | Application Security | Strong on internal testing (pytest invariants + reviewer + cv-ml hard rules); external testing posture (pen test + third-party code review) documented as roadmap at `compliance/frameworks/independent_security_review_roadmap.md` — not yet conducted. |
| L | Cybersecurity Incident Management (continuation) | Partial. |
| M | Operations Management | Implemented (basic) on the monitoring + logging sub-domains; Monitoring Activities Operator Capability Framework at `compliance/frameworks/monitoring_activities.md` (v1.0, 2026-05-23) documents the operator-side monitoring posture: 21-row event-class severity + routing matrix; ingestion procedure; seven-row acceptable monitoring-tool inventory (Splunk / Datadog / Microsoft Sentinel / Elastic / Grafana Loki / Wazuh / Sumo Logic); six-rule alert-rule starter library; cadence (real-time / daily / weekly / quarterly / annual). Closes ISO/IEC 27001:2022 A.8.16 from Gap to Implemented (basic) — the LAST Gap in the A.8 Technological theme. Operator IT team owns the SIEM choice + ingestion + alerting + retention. |
| N | **Network Security** | N/A in many cases; no platform network surface. |
| P | Physical & Environmental Security | Operator-dependent. |
| R | Server Security | N/A; no servers. |
| S | Cloud Hosting Services | Operator-dependent. |
| T | Privacy | Strong for agriculture / substation. |
| U | Threat Management | Implemented (basic); SCA + TI consumption documented in `compliance/frameworks/vulnerability_management.md` (v1.0, 2026-05-23) + `compliance/runbooks/threat_intelligence_consumption.md` (v1.0, 2026-05-22). |
| V | Supply Chain Risk Management (SIG 2024 new) | Implemented (basic); 15-category supplier inventory + lifecycle procedure + supplier register + sub-processor list template per `compliance/frameworks/supplier_relationships.md` v1.0. |
| W | Artificial Intelligence (SIG 2024 new) | Strong on responsible-AI controls; cv-ml + thermography agent hard rules + model cards. |

---

## Pre-baked answers (top ~25 most-asked questions)

### Section A — Risk Assessment & Treatment

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **A.1.1** | Is there a documented risk-management framework? | Partial | Annual regulatory threshold audit at `docs/compliance/regulatory-threshold-audit-2026-05-22.md`; per-domain punch lists in `tnv/punchlist.py`, `tnv/methane_punchlist.py`, `tnv/substation_punchlist.py`, `tnv/agriculture_punchlist.py`. No formal enterprise-risk-register tool. |
| **A.1.2** | Are risks tracked through resolution? | Partial | Punch-list entries flow through ADR review and model-version stage gate; no ticketing system (see `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §1). |

### Section B — Security Policy

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **B.1.1** | Is there a documented information-security policy? | Implemented (basic) | The platform's information-security policy framework is documented across **14 frameworks** in `compliance/frameworks/` (iso_27001_control_map / access_control_policy / cloud_service_governance / data_leakage_prevention / independent_security_review_roadmap / monitoring_activities / privacy_pii_protection / **raci_matrix v1.0 2026-05-23** / soc2_type_ii_scope / supplier_relationships / vulnerability_management) + 7 runbooks under `compliance/runbooks/` indexed at `compliance/runbooks/README.md` (v1.0, 2026-05-23 — A.5.37 anchor) + templates under `compliance/agreements/`. The unified RACI matrix at `compliance/frameworks/raci_matrix.md` Section 5 anchors the platform-owner's seven enumerated commitments (cross-references each of the 14 frameworks under commitment 2). Closes ISO/IEC 27001:2022 A.5.2 + A.5.4 from Partial to Implemented (basic); the runbook index closes A.5.37 (Documented operating procedures). Cross-references CAIQ GRC-01. |
| B.1.2 | Policy reviewed annually? | Yes | Annual audit cadence; latest 2026-05-22. Continual-improvement cycle: 25 follow-up sections in `docs/compliance/regulatory-threshold-audit-2026-05-22.md` per RACI matrix §5 commitment 6. |
| **B.1.3** | Are information-security roles and responsibilities documented? | Implemented (basic) | `compliance/frameworks/raci_matrix.md` (v1.0, 2026-05-23) — 19 roles documented (6 platform-internal per access-control policy §2 + 4 governance + 9 agent personas per `.claude/agents/`); 32-activity catalog; 6 RACI sub-matrices; 3 key roles flagged for documented succession plans (Platform owner + Operator IT lead + Counsel — Section 6.4). Closes ISO/IEC 27001:2022 A.5.2 from Partial to Implemented (basic). Honest scope: small-team role collapse documented in Section 7.2; actor IDs vs role IDs framing in Section 6.5. Cross-references CAIQ GRC-03. |
| **B.1.4** | Are management responsibilities for information security documented and communicated? | Implemented (basic) | `compliance/frameworks/raci_matrix.md` Section 5 — seven enumerated platform-owner commitments: direction + support (CLAUDE.md WAs 1-7); policy framework (14 frameworks); resource allocation (honest scope; pen-test + audit-firm budget items per `compliance/frameworks/independent_security_review_roadmap.md` §7.3); communication (CLAUDE.md auto-loaded + agent personas' Hard rules sections); integration (24 pytest invariants, 140/140 passing 2026-05-23); continual improvement (25 follow-ups); authority delegation (Section 4 sub-matrices). Closes ISO/IEC 27001:2022 A.5.4 from Partial to Implemented (basic). Cross-references CAIQ GRC-06. |
| **B.1.5** | Is a periodic compliance review cadence formally documented? | Implemented (basic) | `compliance/runbooks/quarterly_self_assessment.md` (v1.0, 2026-05-23) — the platform's authored unified quarterly self-assessment runbook. Consolidates **8 quarterly cadences** previously scattered across the framework + runbook corpus (access-control §5.2 + supplier-relationships §4.2 + threat-intel §3.5 + DLP §2 + §4.3 + monitoring §6.4 + vuln-mgmt §3 + IR §5 + BCP §7) into a single procedure: 4-quarter cadence calendar (Q1 Jan-Mar / Q2 Apr-Jun / Q3 Jul-Sep / Q4 Oct-Dec; deadlines on the 15th of the month following quarter-end; Q4 doubles as annual-cycle handoff with Platform owner co-lead); unified 8-category checklist (~30 line items); new `compliance/audit/quarterly/<YYYY>-Q<N>/` evidence-collection directory pattern; sign-off document at `compliance/audit/quarterly/<YYYY>-Q<N>/sign_off.md`; 5-stage operator workflow. Annual regulatory threshold audit at `docs/compliance/regulatory-threshold-audit-2026-05-22.md` remains the strategic-drift surface (annual); the quarterly self-assessment is the mid-horizon drift surface. Closes ISO/IEC 27001:2022 A.5.36 (Compliance with policies, rules and standards) from **Implemented** (without "basic" qualifier) to **Implemented (basic)** — qualifier addition, not verdict shift. Honest scope: small-operator teams may consolidate the full checklist into a single 2-hour quarterly session; the procedure documents the SCOPE; the team scales it. Cross-references CAIQ GRC-05. |

### Section C — Cybersecurity Incident Management

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **C.1.1** | Is there an incident-response plan? | Partial | Same answer as CAIQ SEF-03 (`compliance/questionnaires/caiq_v4_response_template.md`). The `unpublishable_reasons` + review-state audit trail in `frontend/review_data.py` is the primary detection mechanism for ML-output incidents. Broader cybersecurity incidents route through the operator's IT incident-response process. CIP-008-6 alignment for substation; OOOOb-aligned for methane. The named runbook deliverable in the `compliance` agent persona is not yet authored. |
| **C.1.2** | Incidents reported to affected customers? | Partial | DPA §8 references incident notification; specific cadence is per-tenant. For NERC CIP incidents, CIP-008-6 cadence applies. |
| C.1.3 | Post-incident reviews conducted? | Partial | ADR-driven review for ML-output incidents; cybersecurity post-mortem is operator-side. |

### Section D — Data Privacy & Protection

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **D.1.1** | Is sensitive data classified? | Implemented (basic) | `compliance/frameworks/privacy_pii_protection.md` (v1.0, 2026-05-23) Section 2 — the platform's authored unified Privacy and PII Protection framework documents a 9-class PII inventory master table: operator identity / operator credential / EXIF camera metadata / GPS-geolocation / tenant identifier / farmer confidential / BCSI / CEII / audit-trail metadata. Each class is anchored to a specific regulatory authority + platform-side control + field-catalogue reference. NERC CIP classification (`{BCSI, CEII, public, unknown}`) on `SubstationDetection`; `data_classification` enum (`{farmer_confidential, aggregated_anonymized, public}`) on `AgricultureDetection`; cross-domain `{public, internal, client-confidential, BCSI}` per DPA §3. Tenant isolation (working agreement #2) enforced at dataclass `__post_init__` level + 24 pytest invariants is the platform-wide control. See also `compliance/frameworks/iso_27001_control_map.md` §A.5.34 (2022) / §A.18.1.4 (2013) and CAIQ DSP-01 / DSP-02. |
| **D.1.2** | Is there a Data Processing Addendum (DPA) template? | Yes | `compliance/agreements/data_processing_addendum_template.md` is the platform's DPA skeleton. The DPA references the unified Privacy and PII Protection framework at §6.2 ("Privacy and PII protection framework reference", added 2026-05-23 twenty-third follow-up) which routes tenants to the framework + the per-tenant fill-in for applicable privacy regime (US-federal / US-state / EU / UK / PII classes processed per privacy framework §2 / DSR-handling channel per §5 / DPO designation / counsel-review sign-off). Per-tenant binding language is counsel-drafted. |
| **D.1.3** | Data retention defined per classification? | Yes | Full retention matrix in `compliance/audit_log_retention.md` ("What gets retained, and for how long"). Per `compliance/frameworks/privacy_pii_protection.md` Section 3 each of the 9 PII classes has a documented retention floor. Cross-references CAIQ DSP-03. |
| **D.1.4** | PII handling controls in place? | Implemented (basic) | `compliance/frameworks/privacy_pii_protection.md` (v1.0, 2026-05-23) — the platform's authored unified Privacy and PII Protection framework. Compliance agent hard rule (never put PII (faces, licence plates) into training datasets without documented blurring/consent) + substation imagery containing inadvertent PII treated as BCSI by default + `tnv/ingest_scrub.py` 6-field EXIF deny-list scrub (`Author`, `Copyright`, `Artist`, `OwnerName`, `CameraOwnerName`, `BodySerialNumber`, plus `MakerNote`) at ingest before any platform extractor sees the file + `tnv/masking.py` 4-level masking at export (coordinate rounding / pseudonymisation / top-level + nested-key + path-segment redaction / audit-log + sidecar masking) + append-only audit log + per-classification × channel egress matrix per `compliance/frameworks/data_leakage_prevention.md` §3 + per-tenant trigger-surface audit at `compliance/audit/per_tenant_trigger_surface.md`. Per privacy framework §6 (privacy-by-design anchors). Closes ISO/IEC 27001:2022 A.5.34 from **Partial** to **Implemented (basic)**. |
| **D.1.5** | Privacy laws applicable (CCPA / CPRA / HB4 / GDPR / UK GDPR) covered? | Implemented (basic) | `compliance/frameworks/privacy_pii_protection.md` Section 4 — 4-jurisdiction privacy regime mapping table with verified citations. **US federal**: CIPSEA + 7 U.S.C. § 2276; NERC CIP-011-3; 18 CFR § 388.113; EPA OOOOb at 40 CFR 60.5420b; PHMSA 49 CFR 192.709. **US state**: 10-state verified matrix at `compliance/jurisdictions/us_state_breach_notification_matrix.md` (TX / CA / CO / NM / IA / IN / NY / IL / WA / FL) — Florida (FIPA geolocation trigger), Washington (broad PII + private right of action), New York (post-2024 biometric / medical amendment) outliers called out. **EU**: GDPR Articles 4 / 5 / 6 / 13-22 / 25 / 32 / 33 / 35 with SCCs / EU-US DPF adequacy (2023-07-10) framing. **UK**: UK GDPR + DPA 2018 with UK IDTA / UK Extension to EU-US DPF (2023-10-12) framing. **Honest framing**: no live EU / UK data flow as of 2026-05-23; first-tenant onboarding in any of these jurisdictions requires fresh per-tenant DPA + counsel review per privacy framework §4.3 onboarding checklist. |
| **D.1.7** | Data subject rights (DSR) handling — right of access / rectification / erasure / portability / objection / restriction / automated decision-making — supported? | Implemented (basic) | `compliance/frameworks/privacy_pii_protection.md` Section 5 — 7-row DSR-handling table mapping each DSR type to the platform's role versus the operator's role. **Right of access (GDPR Article 15 / CCPA § 1798.110)**: platform provides `tnv.audit_log.read_events()` + per-site detection JSON; operator searches per-tenant data + responds. **Right to rectification (GDPR Article 16)**: detection records are immutable (frozen dataclass + `__post_init__`); operator records correction via review-state sidecar + `review.state_changed` audit event. **Right to erasure (GDPR Article 17 / CCPA § 1798.105)**: `compliance/runbooks/operator_scheduled_deletion_procedure.md` 7-section runbook aligned with NIST SP 800-88 Rev 1; operator executes; `data.destroyed` + `data.destruction_certificate_issued` events. **Right to data portability (GDPR Article 20)**: existing punchlist export formats — JSON / XLSX / KML / GeoJSON / HTML; CAIQ IPY-01 verdict ("open standards") applies. **Right to object (GDPR Article 21 / CCPA § 1798.120)**: operator IT team handles at per-tenant level (not technologically enforced at platform layer); review-state sidecar + audit log capture. **Right to restriction (GDPR Article 18)**: `rejected` review state + publishability suppression. **Right to know automated decision-making (GDPR Article 22 / CPRA Article 14)**: model cards under `ml/cards/<domain>/` document each model's decision logic + every detection carries `model_version` per working agreement #4; human-in-the-loop review-state gate intervenes (no fully-automated decisions with legal effect on the data subject — Article 22(1) opt-out does not apply at the platform's audit position). **Honest scope**: no customer-facing DSR portal; all DSR requests are operator-mediated per privacy framework §5.2. Cross-references CAIQ DSP-06. |
| **D.1.6** | Are data-leakage-prevention (DLP) controls in place on egress channels? | Implemented (basic) | The platform's authored DLP egress-channel framework is `compliance/frameworks/data_leakage_prevention.md` (v1.0, 2026-05-23). The framework documents an eight-row egress-channel inventory (Section 2: email / SFTP / customer portal / cloud-storage shared link / physical media / cloud sub-service uploads / API or webhook / regulator submission portal), a 4 × 8 per-classification × channel matrix (Section 3 — `public` / `farmer_confidential` / `BCSI` and `CEII` / `pseudonymised` against the eight channels with Permitted / Restricted / Prohibited verdicts; controlling-regulation cross-references — NERC CIP-011-3 R1 / 18 CFR § 388.113 / CIPSEA — for every Prohibited cell), an eight-item pre-flight egress checklist (Section 4), a five-area operator-side DLP capability inventory (Section 5 — capability list, not a vendor list), and a six-row IR cross-reference matrix (Section 6 routing into IR runbook §C.1 / §C.2 / §C.3 / §C.4 / §C.5 / §C.6). One new audit-log event type `deliverable.egressed` was registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES` (18 → 19); operator-emitted once per deliverable egress. DPA template extended with §11 ("DLP and egress channels") per-tenant fill-in for approved channels + sensitivity-class default + recipient list + audit-log access. Honest scope: the platform PREPARES the deliverable (publishability gate + NERC CIP gate + masking + audit log); the OPERATOR EXECUTES the egress through the operator IT team's channel-specific controls. Cross-references CAIQ DSP-08 / IVS-09 and ISO/IEC 27001:2022 A.8.12. |

### Section E — Endpoint Security

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **E.1.1** | Are endpoints protected by anti-malware? | Operator-dependent | The platform runs on the operator's Windows laptop and inherits whatever endpoint posture the operator provides (Defender / CrowdStrike / SentinelOne / Intune-managed configuration). |
| **E.1.2** | Are endpoints encrypted? | Operator-dependent | Typically BitLocker; operator-attested. The DPA §5 specifies at-rest encryption is required for `client-confidential` / `BCSI` / `CEII` / `farmer_confidential` data; the operator's BitLocker (or equivalent) satisfies this. |
| **E.1.3** | Endpoint patching cadence? | Operator-dependent | |
| E.1.4 | USB / removable-media controls? | Operator-dependent | Important for BCSI handling — operator's group-policy / Intune scope. |

### Section G — Asset & Information Management

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **G.1.1** | Is there an asset inventory? | Yes | Model artifacts in `ml/cards/<domain>/` (13 cards across four domains); each detection record carries `model_version`. See `compliance/frameworks/iso_27001_control_map.md` §A.8.1.1 and CAIQ DSP-01. |
| G.1.2 | Data ownership defined? | Yes | DPA §0-§1 defines Controller / Processor; `tenant_id` on every record is the technical ownership signal. |

### Section H — Human Resources Security

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **H.1.1** | Are personnel and contractors bound by a confidentiality / non-disclosure agreement? | Implemented (basic) | `compliance/agreements/non_disclosure_agreement_template.md` (v1.0, 2026-05-23) — the platform's authored mutual NDA template. Fourteen sections covering header / recitals (5 enumerated engagement forms — sub-processor onboarding / customer-tenant trial / pen-test / sales-engineering / advisory) / definitions / 4 carve-outs / 6 obligations / term with perpetual extended survival for BCSI / CEII / farmer-confidential materials / return + destruction / compelled disclosure / no-license / remedies / governing law / miscellaneous / signature blocks / per-engagement metadata fill-in. Sales engineering + Vendor sub-processor roles in `compliance/frameworks/access_control_policy.md` §2 are bound per the NDA template's Section 2 engagement forms; vendor sub-processor NDAs are explicitly required by `compliance/frameworks/supplier_relationships.md` §4.1 step 3 (universal High-risk supplier contract terms, added 2026-05-23 twenty-fourth follow-up); pen-test / code-review vendors are bound per `compliance/frameworks/independent_security_review_roadmap.md` §4.0.1 (mutual NDA prerequisite). Closes ISO/IEC 27001:2022 A.6.6 + ISO/IEC 27001:2013 A.13.2.4 from **Operator-dependent** to **Implemented (basic)** — A.6.6 is the only Annex A control that crossed themes in the 2022 restructure (Communications 2013 → People 2022) per `compliance/frameworks/iso_27001_control_map.md` §2.3 cross-walk. Cross-references CAIQ HRS-04. |
| **H.1.2** | Are confidentiality / non-disclosure obligations included in employment contracts? | Operator-dependent | Operator-employed personnel (pilots, developers, sales engineering staff, IT lead) are bound by the operator IT team's standard employment-agreement confidentiality clauses, which are out of scope for this template. For non-employed counter-parties (contractors, vendor sub-processors, pen-test vendors, advisors, prospective customers on trial), the NDA template above is the platform-side anchor. Cross-references CAIQ HRS-05. |
| H.1.3 | Background checks performed on personnel handling sensitive data? | Operator-dependent | For substation BCSI-handling personnel: the tenant's CIP-004-7 authorised-personnel list (per `compliance/agreements/<tenant>.yaml` and `clearances/<site>.yaml`) gates access; background-check expectations follow the tenant's CIP-004-7 procedure. Operator's HR function handles non-CIP background checks. |
| H.1.4 | Personnel-onboarding security training? | Operator-dependent | Operator's HR / IT training programme. |
| H.1.5 | Personnel-termination secure-revocation procedure? | Operator-dependent | Operator IT team executes per `compliance/frameworks/access_control_policy.md` §5.3 (revocation paths). NDA Section 6 (survival) + Section 7 (return / destruction at termination) bind departing counter-parties post-termination. Cross-references CAIQ HRS-06. |
| **H.1.6** | Are key-personnel changes (including succession) managed via a documented plan? | Implemented (basic) | `compliance/frameworks/succession_plans.md` (v1.0, 2026-05-23) — the platform's authored succession-plans framework for the **3 key roles flagged in `compliance/frameworks/raci_matrix.md` §6.4**: Platform owner (legal-entity-of-record; loss is the platform-wide business-continuity event); Operator IT lead (privileged-operations holder per access-control policy §6.5; loss is a P1 BCP risk); Counsel (DPA / NDA / breach-notification legal review; loss requires re-engagement). Seven-section framework: purpose & scope (honest opening that the framework is per-deployment-agnostic; named-individual instantiation lives at per-deployment fill-in instances at `compliance/runbooks/<role>_succession.md`); per-role profile with six required elements per role — definition / qualifications / trigger events / designation pattern (primary + secondary + tertiary) / notification chain / time-bound transition window; universal 8-step succession-event procedure (trigger → initial notification → successor designation → knowledge transfer → credential transition (IT lead specifically) → external notification → quarterly review verification → postmortem for unplanned successions); per-deployment fill-in template (Section 4); cross-references; honest scope + ISO 27001 verdict transitions (strengthens A.5.2 + A.5.4 + A.5.24 + A.5.30 — does NOT close a new control; A.5 theme count unchanged); document control. Quarterly currency check per `compliance/runbooks/quarterly_self_assessment.md` §3.1 fourth item. Cross-references CAIQ HRS-08. |

### Section I — Identity & Access Management

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **I.1.1** | Is there a documented IAM policy? | Yes | `compliance/frameworks/access_control_policy.md` (v1.0, 2026-05-22) — seven-section authored access-control policy: purpose & scope; 6-role taxonomy (Operator / Reviewer / Operator IT lead / Sales engineering / Tenant / Vendor sub-processor); identity sources (Windows account primary, operator IdP optional, vendor API keys, per-tenant DPA contract-level); authorisation model (tenant isolation as primary control with 24 pytest cases, plus NERC CIP / publishability / masking / review-state gates); provisioning / quarterly review / revocation procedure; separation-of-duties posture; honest scope statement. Cross-references CAIQ IAM-07. |
| **I.1.2** | SSO supported? | No | Same as CAIQ IAM-04. The platform has no auth surface today — it consumes the operator's resolved Windows username via `$env:USERNAME` only; it does NOT integrate SAML / OIDC. The operator's IdP MAY federate the underlying Windows account to a SAML / OIDC provider; the platform inherits the resolved username only. Tenant isolation at the data-record level (working agreement #2; 24 pytest cases) is the substitute control. See access-control policy §3.2 + §3.5. |
| **I.1.3** | MFA required? | Operator-dependent | Same as CAIQ IAM-02. The platform does NOT enforce MFA at the platform level. The operator's Windows account / IdP enforces MFA per the operator IT team's policy. For privileged access (Operator IT lead role): MFA is enforced via the operator IT team's chosen IdP. Honest scope per access-control policy §3.5. |
| **I.1.4** | Access reviews performed regularly? | Yes | Quarterly access review per access-control policy §5.2: Windows user account audit + git access audit + vendor sub-service opt-in audit + platform-side audit-log review of `review.state_changed` actors + `cloud_service.enabled` / `cloud_service.disabled` events. The fourth quarterly review of each year doubles as the annual policy review per §7.3. Cross-references CAIQ IAM-03. |
| **I.1.5** | Privileged accounts separated from standard accounts? | Implemented (basic) | Access-control policy §2 + §6.2 documents the Operator IT lead role (privileged) separately from the Operator (standard) role; §6.5 ("Privileged access rights — PAM brokering", added 2026-05-23) documents the platform's PAM-brokering posture: eight-row privileged-operations inventory (§6.5.1), seven-step JIT access pattern (§6.5.2 — default-off → request → second-person approval → time-boxed activation typically ≤4 hours never >24 hours → operation performed → auto-revocation → audit-trail evidence), five-step break-glass procedure (§6.5.3 — self-elevation via the operator IT team's PAM-broker break-glass vault for P1 incidents / regulator-deadline emergencies / IR §C.6 credential-compromise containment → ≤2-hour mandatory disclosure → mandatory postmortem within 5 business days), seven-row acceptable PAM tooling list (§6.5.4 — CyberArk PAM / BeyondTrust Privileged Remote Access / Microsoft Entra PIM / HashiCorp Boundary / Teleport / AWS IAM Identity Center + Session Manager / Azure AD PIM with verified compliance attestations as of 2026-05-23). In operator IT teams that practise privileged-account separation (one day-to-day Windows account + one elevated account brokered via the chosen PAM tool): the separation IS technologically enforced at the operator IT team's Windows-ACL + PAM-broker layer. In single-person operator teams: the separation collapses to procedural-only. Honest scope per policy §6.5.5: the platform has NO platform-internal PAM broker; the operator IT team owns the PAM choice + JIT workflow + break-glass procedure; the platform consumes PAM-broker audit-event references where possible. Cross-references CAIQ IAM-06. |
| **I.1.6** | How is authentication-information (secrets / API keys / passwords) stored and managed? | Partial | The platform itself stores ZERO secrets in its own filesystem or repo. All authentication material — vendor API keys (W&B `WANDB_API_KEY`, Databricks Managed MLflow `MLFLOW_TRACKING_TOKEN`), `tnv/masking.py` salts, customer-portal delivery credentials, IdP refresh tokens — is held in an external secrets manager chosen by the operator's IT team per `compliance/frameworks/access_control_policy.md` §3.6. The §3.6.1 secrets-manager-of-record table documents six acceptable choices with verified compliance attestations as of 2026-05-22: **Windows DPAPI** (inherits Windows OS FIPS 140 attestations), **Azure Key Vault** (SOC 2 Type 2 + ISO 27001 + FedRAMP High), **AWS Secrets Manager** (SOC 2 + ISO 27001 + FedRAMP Moderate/High), **HashiCorp Vault** (SOC 2 Type 2 + ISO 27001:2022; Vault Enterprise FIPS 140-2), **1Password Business** (SOC 2 Type 2 since 2018 + ISO 27001:2022), **Bitwarden Business** (SOC 2 Type 2 + ISO 27001:2022). Operator IT team chooses ONE; per-tenant scoping required per §3.6.2. Honest-scope statement: the platform code reading from the secrets manager at runtime is a TODO build item — the policy documents the operator's choice; the SDK adapter code is the next-cycle work item. Cross-references CAIQ IAM-12 / IAM-13. |

### Section J — IT Operations Management

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **J.1.1** | Is there a documented change-management policy? | Implemented (basic) | `compliance/runbooks/change_management_procedure.md` (v1.0, 2026-05-23) — the platform's authored change-management procedure. Eight sections: purpose & scope; twelve change categories with audit anchors (source code / pinned dep / model version / compliance doc / audit-log event / ADR / vendor sub-service opt-in / vendor sub-service disable / pen-test remediation / emergency-IR-triggered / masking-policy update / per-tenant config); four-tier risk classification rubric (Routine / Standard / High-risk / Critical-Emergency); 13-step standard change workflow; approval matrix; per-category execution detail (cross-references vulnerability-mgmt §3C / cloud-service-governance §4 / pen-test roadmap §5 / IR runbook §E.5+§C.6 / access-control policy §6.5 break-glass / postmortem template); rollback procedures; honest scope statement. One new audit-log event type `change.merged` registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES` (20 → 21); operator-emitted once per merged PR carrying commit SHA + PR number + change category + risk tier + approval actors + ADR reference + audit-doc follow-up section + rollback flag + prior commit SHA. Closes ISO/IEC 27001:2013 A.12.1.2 + A.14.2.2 and ISO/IEC 27001:2022 A.8.32 from **Partial** to **Implemented (basic)**. **"Basic" verdict definition**: documented procedure + risk classification + approval matrix + category-specific paths + rollback procedures + audit event. **"Advanced" verdict**: formal ticketing system (JIRA / ServiceNow / Linear / Asana / GitHub Issues) + Change Advisory Board (CAB) + release-train cadence + automated deployment — permanently out of scope under the single-laptop platform shape. Cross-references CAIQ CCC-01. |
| **J.1.2** | Are changes tested before deployment? | Implemented (basic) | `tests/test_invariants.py` 140-test invariant suite runs on every change per the procedure §4 step 5; covers tenant isolation across all four domains (24 parametrised rejection cases), schema lock, publishability gate, path resolution, review-state atomic write, audit-log append-only contract, masking deep-walk coverage, the 21-event `KNOWN_EVENT_TYPES` registry expectation. Model-version stage gate enforces `scaffold -> candidate -> shadow -> prod` per the procedure §6.3 (change category 3); only `-prod` model versions pass the publishability gate. **Honest gap**: no CI integration today; operator runs pytest locally and pastes output into the PR description. Cross-references CAIQ CCC-02. |
| **J.1.3** | Are changes approved by authorized personnel? | Implemented (basic) | Per the change-management procedure §5 approval matrix: Routine = reviewer agent only; Standard = reviewer agent + operator; High-risk = reviewer agent + operator + IT lead; Critical / Emergency = break-glass per access-control policy §6.5 + reviewer agent post-fact within 5 business days; Per-tenant scope = operator + per-tenant DPA. Honest scope (procedural, not technological): the operator's Windows account is the same identity for all approvals; the audit log captures who-did-what via the `change.merged` event's `approval_actors` list. Cross-references CAIQ CCC-03. |
| **J.1.4** | Configuration baseline maintained and monitored for drift? | Implemented (basic) | Baseline = `requirements.txt` + per-domain `MODEL_VERSION_REGISTRY` + `tnv/audit_log.py::KNOWN_EVENT_TYPES` + `docs/adr/` + `compliance/`. Drift monitoring via pytest invariant suite + `bin/tnv-sca-scan.ps1` weekly scan + publishability gate + per-tenant trigger-surface audit. No automated configuration-management tool (Ansible / Puppet / Chef / SaltStack / Terraform) — the baseline IS the git-committed state of the repo + the pinned-dependency installed venv on the operator's laptop. Cross-references CAIQ CCC-04. |

### Section K — Application Security

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **K.1.1** | Are secure-coding practices followed? | Yes | Same answer as CAIQ AIS-01. Pre-merge review via the `reviewer` agent; pytest invariant suite at `tests/test_invariants.py` (101 tests); cv-ml agent hard rules. |
| **K.1.2** | Application-security testing performed? | Partial | **Internal testing**: `tests/test_invariants.py` covers tenant isolation (24 parametrised rejection cases across all four domains), schema lock, publishability gate, path resolution, review-state atomic write, audit-log append-only contract (section H), masking deep-walk coverage. No formal SAST / DAST tool today (see `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §5). **External testing**: NO external penetration test has been conducted at any point prior to 2026-05-22. **The platform's authored roadmap for external testing is `compliance/frameworks/independent_security_review_roadmap.md` (v1.0, 2026-05-22)** — Section 3 elaborates the pen-test scope (network-attack surface — Streamlit review UI at localhost:8501 default + non-loopback bindings; file-attack surface — raw imagery, `site.toml` parsing, detection JSON injection, audit-log corruption, sidecar tampering; pipeline-side surface — vendor SDK boundary DJI / FLIR / Pix4D + Python dependency CVE check; OWASP Top 10 alignment for the Streamlit UI when network-exposed). Annual target frequency per roadmap §2; methodology NIST SP 800-115 / OWASP WSTG v4.2; CVSS v4 findings scoring per Section 4 criterion 5; P1 / P2 / P3 triage routed through IR runbook severity tiers per Section 5. **Status as of 2026-05-22: not yet conducted** — the roadmap is the commitment, not the artefact. |
| **K.1.3** | Third-party libraries reviewed for vulnerabilities? | Partial | **Internal**: dependency pinning in `requirements.txt` (every Python dependency pinned by version per `compliance/frameworks/iso_27001_control_map.md` §A.14.2.4); pre-merge `reviewer` agent inspection of new dependencies; threat-intel runbook NIST NVD weekly pull per `compliance/runbooks/threat_intelligence_consumption.md` Section 2. No automated SCA tool today. **External**: third-party code review (covering security-relevant modules `tnv/` + `ml/inference/` + `thermography/extract/` + `frontend/` + `geo/` + `compliance/`, focused on tenant isolation + masking + audit-log + publishability gate) is documented as one of the six review dimensions in `compliance/frameworks/independent_security_review_roadmap.md` Section 2 — annual target frequency tied to pen-test scope; methodology OWASP Code Review Guide v2.0. **Status as of 2026-05-22: not yet conducted** — the roadmap is the commitment, not the artefact. Pen-test pipeline-side surface per roadmap Section 3.3 also includes a dependency SCA pass (e.g., `pip-audit`, OSV-Scanner, Dependabot equivalent) to surface known vulnerabilities in the pinned tree at first engagement. |

### Section M — Operations Management (Monitoring & Logging)

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **M.1.1** | Are security events logged and monitored? | Implemented (basic) | The platform writes structured events to `<site_dir>/analysis/audit_log.jsonl` (append-only, atomic-per-line, flush-on-write JSONL; per-site, per-tenant; tenant-scoped path by construction). **21 documented event types** in `tnv/audit_log.py::KNOWN_EVENT_TYPES` as of 2026-05-23: `pipeline.run_started` / `pipeline.run_completed` / `pipeline.run_failed` / `extraction.quality_gate_fired` / `detection.emitted` / `publishability.gate_fired` / `deliverable.written` / `review.state_changed` / `nerc_cip.classification_change` (severity critical) / `data_classification.default_applied` / `data.masked` / `ingest.exif_scrubbed` / `audit_log.exported_masked` / `data.destroyed` / `data.destruction_certificate_issued` / `cloud_service.enabled` / `cloud_service.disabled` / `external_review.finding_remediated` / `deliverable.egressed` / `dependency.cve_found` / `change.merged`. **Operator-side monitoring posture** at `compliance/frameworks/monitoring_activities.md` (v1.0, 2026-05-23): 21-row event-class severity + routing matrix (Section 2); operator-side ingestion procedure (Section 3); seven-row acceptable monitoring-tool inventory (Section 4 — Splunk Enterprise/Cloud / Datadog / Microsoft Sentinel / Elastic Stack / Grafana Loki / Wazuh / Sumo Logic with verified compliance attestations as of 2026-05-23); six-rule alert-rule starter library (Section 5); cadence (Section 6 — real-time / daily / weekly / quarterly / annual). Closes ISO/IEC 27001:2022 A.8.16 from **Gap** to **Implemented (basic)** as the LAST Gap in the A.8 Technological theme; with this closure, the A.8 theme reaches **zero Gap and zero Partial controls**. Cross-references CAIQ LOG-01 / LOG-02 / LOG-03. |
| **M.1.2** | Is a SIEM in place? | No (platform); Operator-dependent (deployment) | The platform does NOT bundle a SIEM. The Monitoring Activities Operator Capability Framework §7.1 honest-scope statement makes this explicit: "Basic" = documented event-class routing matrix + ingestion procedure + acceptable monitoring-tool inventory + alert-rule library + cadence; "Advanced" = a platform-internal SIEM adapter module emitting directly to a configured backend (TODO; not on roadmap). The operator IT team selects ONE of the seven tools in the framework's Section 4.1 inventory (Splunk / Datadog / Sentinel / Elastic / Loki / Wazuh / Sumo Logic) per the per-tenant onboarding checklist. The framework's Section 3 ingestion procedure documents the file-tailing agent path (Filebeat / Fluent Bit / Vector / Datadog Agent / Splunk Universal Forwarder / Microsoft Monitoring Agent / Wazuh agent) the operator IT team configures to ship events to the chosen backend. Cross-references CAIQ LOG-04 (typically asked about SIEM presence). |
| **M.1.3** | Are alert rules defined for security-relevant events? | Implemented (basic) | The Monitoring Activities Operator Capability Framework §5 documents a six-rule starter library: (1) NERC CIP classification change (Critical, 1h CIP-008-6 R4 clock — paging within 15 min; routes to IR runbook §C.1); (2) Critical CVE in pinned dependency (Critical, 24h-48h fix window — CVSS v4 ≥9.0 OR CISA-KEV match; routes to IR runbook §E.5 + vulnerability-management framework §3B); (3) Rejected detection in customer deliverable (Warning, audit-trail anomaly — joins `deliverable.egressed` with `review.state_changed` for the same deliverable; absence-of-event variant for missing `data.masked` events); (4) BCSI/CEII `deliverable.egressed` via Prohibited channel (Critical, immediate — routes to DLP framework §6 + IR runbook §C.1/§C.2); (5) Pipeline `run_failed` during active P1/P2 window (High — cascade-failure catch); (6) Cloud sub-service enabled without per-tenant DPA on file (Critical, immediate — routes to IR runbook §C.6 + cloud-service-governance §4.2). False-positive rate above 30% in the quarterly review triggers Section 5.7 alert-rule effectiveness review. |
| **M.1.4** | Log retention defined and aligned with applicable regulations? | Yes | Source-side retention per `compliance/audit_log_retention.md`: 10 years for the source audit log; ≥3 years for `data.destroyed` per NERC CIP-011-3 R2; life-of-platform for the seven lifecycle-bound events (`data.destruction_certificate_issued` / `cloud_service.enabled` / `cloud_service.disabled` / `external_review.finding_remediated` / `deliverable.egressed` / `dependency.cve_found` / `change.merged`). SIEM-side retention MUST NOT be shorter than source per `compliance/frameworks/monitoring_activities.md` §3.6 retention alignment. Cross-references CAIQ LOG-03. |

### Section N — Network Security

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **N.1.1** | Are network controls in place (firewalls, segmentation)? | N/A | The platform has no network surface today (no API, no queue, no listener). Tenant isolation is enforced at the data layer (`tenant_id` in every record) rather than the network layer. See `compliance/frameworks/iso_27001_control_map.md` §A.13. |
| **N.1.2** | Network IDS / IPS in place? | N/A | Same rationale as N.1.1. Operator's network IDS / IPS covers the laptop's network position. |
| N.1.3 | Wireless network controls? | Operator-dependent | |
| **N.1.4** | Are network egress / data-exfiltration controls in place? | Implemented (basic) — operator-side | The platform itself has no network-layer egress to monitor (no auto-transmit per ISO 27001:2022 A.8.12 in the control map; the platform writes deliverables to `<site_dir>/deliverable/` and the operator executes the egress via the operator IT team's channel-level tools). Egress-channel discipline is documented in `compliance/frameworks/data_leakage_prevention.md` (v1.0, 2026-05-23): eight-row egress-channel inventory + 4 × 8 per-classification × channel matrix + eight-item pre-flight checklist + 19th audit-log event `deliverable.egressed`. The framework's Section 5 documents the operator-side capability expectations across email DLP / SFTP audit / cloud-storage tenant settings / physical media / API egress; the platform does NOT operate these tools (Section 7 honest scope statement). Cross-references CAIQ DSP-08 / IVS-09. |

### Section P — Physical & Environmental Security

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **P.1.1** | Are physical-access controls in place? | Operator-dependent | The platform runs on the operator's Windows laptop. Physical security of that laptop, and of any storage media (USB, external drives) the operator uses to handle imagery, is the operator's scope. |

### Section S — Cloud Hosting Services

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **S.1.1** | Is data hosted in the cloud? | Operator-dependent | The platform itself runs locally. Any cloud storage destination is operator-chosen. Cross-references CAIQ DCS (all N/A) and the "Sub-service organisations" section of `compliance/frameworks/soc2_type_ii_scope.md`. |
| S.1.2 | Cloud-provider SOC 2 reports reviewed? | Operator-dependent | |

### Section T — Privacy

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **T.1.1** | Is a privacy program in place? | Partial | Agriculture: AFBF Privacy and Security Principles alignment + CIPSEA-analogue platform controls. Substation: BCSI default for unclassified; PII blurring hard rule. Solar / methane: no PII produced. See `compliance/jurisdictions/us_federal.md` "Privacy / data — federal". |

### Section U — Threat Management

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **U.1.1** | Vulnerability scanning performed? | Partial | **SCA (software composition analysis)**: `bin/tnv-sca-scan.ps1` invokes `pip-audit==2.10.0` against `requirements.txt` weekly (operator-team-staffed; no CI yet). SCA tool inventory + cadence + triage rubric documented in `compliance/frameworks/vulnerability_management.md` (v1.0, 2026-05-23). Same fuller answer as CAIQ TVM-02. Operator's endpoint-security suite covers the Windows laptop OS posture. |
| **U.1.2** | Threat intelligence subscribed? | Implemented (basic) | `compliance/runbooks/threat_intelligence_consumption.md` (v1.0, 2026-05-22) — 11 feeds across 4 platform domains: CISA (3 feeds: Advisories / ICS / KEV); sector ISACs (E-ISAC / ONE-ISAC / Food and Ag-ISAC); sector-government (NERC Lessons Learned / DOE CESER); NIST NVD; vendor bulletins; State AG bulletins. Operator-team-staffed, business-hours best-effort. No SOC / 24/7 monitoring. Cross-references `compliance/frameworks/vulnerability_management.md` §3A for the SCA corroboration step. Same as CAIQ TVM-02 cross-reference. |

### Section V — Supply Chain Risk Management (SIG 2024 new)

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **V.1.1** | Sub-service organisations identified and assessed? | Implemented (basic) | Same anchor as CAIQ STA-01. `compliance/frameworks/supplier_relationships.md` (v1.0, 2026-05-23) — unified supplier-relationships framework with 15-category master table; cross-references per-category inventory documents (Category 1 cloud sub-services per `cloud_service_governance.md` §2 + `cloud_service_vendor_attestations.md`; Categories 2 / 3 per `access_control_policy.md` §3.6 / §6.5; Category 4 SCA per `vulnerability_management.md` §2; Category 5 monitoring per `monitoring_activities.md` §4; Category 6 cloud storage egress per `data_leakage_prevention.md` §2; Categories 7 / 14 pen-test + audit firms per `independent_security_review_roadmap.md` §4). Closes ISO/IEC 27001:2022 A.5.19 + A.5.20 + A.5.21 + A.5.22 from Partial to Implemented (basic). |
| **V.1.2** | Vendor onboarding risk assessment procedure? | Implemented (basic) | Same anchor as CAIQ STA-02. `compliance/frameworks/supplier_relationships.md` §4.1 (7-step onboarding) with universal High-risk criteria: SOC 2 Type II OR ISO 27001 within 12 months of issuance; data residency matching strictest tenant; sub-processor disclosure with ≥30-day notification; contract terms (DPA / BAA / insurance / breach notification per `us_state_breach_notification_matrix.md` strictest clock). |
| **V.1.3** | Ongoing vendor monitoring + review cadence? | Implemented (basic) | Same anchor as CAIQ STA-03. `compliance/frameworks/supplier_relationships.md` §4.2 — quarterly per-category review + annual attestation refresh with 60-day expiry flag + vendor-breach monitoring via threat-intel runbook §4 escalation matrix routing to IR runbook §C.6 / §E.5. Supplier register at `compliance/audit/supplier_register.md`. |
| **V.1.4** | Vendor exit / decommissioning procedure? | Implemented (basic) | Same anchor as CAIQ STA-04. `compliance/frameworks/supplier_relationships.md` §4.3 (6-step decommissioning) + `cloud_service.disabled` audit event for Category 1 + destruction-certificate template companion for tenant-data-deletion attestation. |

### Section W — Artificial Intelligence (SIG 2024 new)

| Reference | Question (paraphrased) | Response | Evidence |
|---|---|---|---|
| **W.1.1** | Are AI / ML systems governed by a documented policy? | Yes | The `cv-ml` and `thermography` agent personas in `.claude/agents/` set the hard rules: never train on customer data without explicit authorisation; model-version stage gate enforces `scaffold -> candidate -> shadow -> prod` per `ml/inference/<domain>/_version.py`; per-domain model cards under `ml/cards/<domain>/` carry regulatory citations + intended-use bounds. |
| **W.1.2** | AI model outputs auditable? | Yes | Every detection carries `model_version` + `extraction_provenance` (working agreement #4); summary JSONs at `analysis/*_summary.json` carry the full parameter set including uncertainty bounds on methane. |
| **W.1.3** | Bias / fairness assessed in AI models? | Partial | Per-domain model cards include bias-and-limitations sections; formal fairness testing is per-domain (methane uncertainty is quantified per EPA OOOOb 40 CFR 60.5371b(b)(2); NETA severity defensibility is documented). No cross-domain fairness audit. |
| **W.1.4** | Human-in-the-loop required for high-impact decisions? | Yes | Compliance hard rule: methane detections that exceed a regulatory threshold trigger an automated "draft report to operator" — never an automated submission to a regulator. Review-state sidecar in `frontend/review_data.py` requires explicit human reviewer action before publication. |
| **W.1.5** | Customer data used for model training? | No (by default) | Compliance hard rule: the Platform does NOT train production models on Tenant Confidential Data without explicit written authorisation (DPA §4). Synthetic-data generators (`scripts/generate_*_synthetic_dataset.py`) are the test-data source. |

---

## Placeholder rows for remaining ~175 questions

For brevity, the remaining ~175 SIG Lite questions are not pre-baked.
A sales engineer expands them per-customer. The section headers above
are the SIG 2024 risk-domain labels; under each, the sales engineer
inserts the per-question response based on the customer's specific
ask.

### Sections to expand per-customer

- **A** Risk Assessment & Treatment: A.1.3 through A.2.x (~10 questions outstanding)
- **B** Security Policy: B.2.x (~3 questions outstanding; B.1.1 / B.1.2 / B.1.3 / B.1.4 / B.1.5 pre-baked above and anchored to `compliance/frameworks/raci_matrix.md` v1.0 + `compliance/runbooks/quarterly_self_assessment.md` v1.0 — B.1.1 to the 14-framework + RACI §5 commitment 2 list; B.1.3 to the 19-role taxonomy + 6 RACI sub-matrices; B.1.4 to the 7 management-responsibilities commitments in RACI §5; B.1.5 to the unified quarterly self-assessment runbook with 8-category checklist + 4-quarter cadence calendar + sign-off pattern)
- **C** Cybersecurity Incident Management: C.1.4 through C.2.x (~5 questions outstanding)
- **D** Data Privacy & Protection: D.1.6 through D.2.x (~10 questions outstanding)
- **E** Endpoint Security: E.1.5 through E.2.x (~6 questions outstanding)
- **F** Organizational Security: all rows **Operator-dependent**; link to the customer's own org-security policy.
- **G** Asset & Information Management: G.1.3 through G.2.x (~6 questions outstanding)
- **H** Human Resources Security: H.1.1 / H.1.2 / H.1.3 / H.1.4 / H.1.5 / H.1.6 pre-baked above (H.1.1 anchored to `compliance/agreements/non_disclosure_agreement_template.md` v1.0; H.1.6 anchored to `compliance/frameworks/succession_plans.md` v1.0 — twenty-ninth follow-up). H.1.7 onward remain Operator-dependent — link to customer's HR-security policy and cross-reference the NDA template for vendor / contractor / advisor counter-parties. Cross-references CAIQ HRS-04 / HRS-08.
- **I** Identity & Access Management: I.1.7 through I.2.x (~7 questions outstanding; mostly Operator-dependent. I.1.1 through I.1.6 pre-baked above and anchored to `compliance/frameworks/access_control_policy.md` v1.1 — I.1.6 specifically anchors to §3.6 secrets-manager-of-record.)
- **J** IT Operations Management: J.1.5 through J.2.x (~4 questions outstanding; J.1.1 through J.1.4 pre-baked above and anchored to `compliance/runbooks/change_management_procedure.md` v1.0)
- **K** Application Security: K.1.4 through K.2.x (~8 questions outstanding)
- **L** Cybersecurity Incident Management (continuation): L.1.x (~5 questions outstanding)
- **M** Operations Management: M.1.5 through M.2.x (~3 questions outstanding; M.1.1 through M.1.4 pre-baked above and anchored to `compliance/frameworks/monitoring_activities.md` v1.0 — M.1.1 anchors to the 21-row event-class routing matrix; M.1.2 to the §7.1 honest-scope statement on no platform SIEM; M.1.3 to the §5 alert-rule library; M.1.4 to the §3.6 retention alignment)
- **N** Network Security: N.1.4 onward — most rows **N/A** (no platform network surface). Sales engineer: mark N/A with the same rationale as N.1.1 / N.1.2.
- **P** Physical & Environmental Security: all rows **Operator-dependent**. Sales engineer: link to customer's physical-security policy.
- **R** Server Security: all rows **N/A**. The platform has no servers.
- **S** Cloud Hosting Services: most rows **Operator-dependent**. Cross-references CAIQ DCS / IVS.
- **T** Privacy: T.1.2 through T.2.x (~7 questions outstanding)
- **U** Threat Management: U.1.3 through U.2.x (~6 questions outstanding)
- **V** Supply Chain Risk Management: V.1.5 through V.2.x (~3 outstanding; V.1.1 / V.1.2 / V.1.3 / V.1.4 pre-baked above and anchored to `compliance/frameworks/supplier_relationships.md` v1.0)
- **W** Artificial Intelligence: W.1.6 through W.2.x (~5 questions outstanding)

Each placeholder row: `TODO: fill per customer`.

## Cross-references

- `compliance/questionnaires/caiq_v4_response_template.md` — sister
  template. Section D ≈ CAIQ DSP; Section I ≈ CAIQ IAM; Section K ≈
  CAIQ AIS; Section L/C ≈ CAIQ SEF; Section N/R/S ≈ CAIQ DCS/IVS;
  Section U ≈ CAIQ TVM; Section V ≈ CAIQ STA.
- `compliance/frameworks/iso_27001_control_map.md` — ISO control IDs
  cited by several SIG answers.
- `compliance/frameworks/soc2_type_ii_scope.md` — SOC 2 scoping
  document referenced for "Known gaps" cross-links.
- `compliance/audit_log_retention.md` — retention matrix referenced
  by D.1.3.
- `compliance/agreements/data_processing_addendum_template.md` — DPA
  template referenced by D.1.2 / D.1.4 / E.1.2 / W.1.5.
- `compliance/frameworks/access_control_policy.md` — access-control
  policy referenced by I.1.1 through I.1.6 (I.1.6 specifically
  anchors to §3.6 secrets-manager-of-record).
- `compliance/frameworks/independent_security_review_roadmap.md` —
  independent-security-review roadmap referenced by K.1.2 / K.1.3.
- `compliance/frameworks/monitoring_activities.md` — Monitoring
  Activities Operator Capability Framework referenced by M.1.1
  through M.1.4 (M.1.1 anchors to the 21-row event-class routing
  matrix; M.1.2 to the §7.1 honest-scope on no platform SIEM; M.1.3
  to the §5 alert-rule library; M.1.4 to the §3.6 retention
  alignment).
- `compliance/frameworks/raci_matrix.md` — unified RACI matrix
  referenced by B.1.1 / B.1.3 / B.1.4 (B.1.1 anchors to the
  14-framework + RACI §5 commitment 2 list; B.1.3 to the
  19-role taxonomy + 6 RACI sub-matrices; B.1.4 to the
  platform-owner's 7 management-responsibilities commitments).
- `compliance/runbooks/quarterly_self_assessment.md` — unified
  quarterly self-assessment runbook referenced by B.1.5 (anchors
  to the 4-quarter cadence calendar + 8-category checklist +
  `compliance/audit/quarterly/<YYYY>-Q<N>/` evidence-collection
  directory pattern + sign-off document pattern). Closes ISO/IEC
  27001:2022 A.5.36 from Implemented to Implemented (basic).
- `compliance/runbooks/README.md` — runbook index referenced by
  B.1.1 (the "7 runbooks under `compliance/runbooks/`" framing is
  unpacked in this index's Section 2 inventory + Section 3 cadence
  calendar + Section 4 placeholder list). Closes ISO/IEC 27001:2022
  A.5.37 (Documented operating procedures) from `Operator-dependent`
  (implicit) to Implemented (basic). Same anchor closes the 2013
  predecessor A.12.1.1.
