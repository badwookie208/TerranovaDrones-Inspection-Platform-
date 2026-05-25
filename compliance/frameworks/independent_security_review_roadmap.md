# Independent Security Review Roadmap — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-22 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.1 — Platform owner; per-deployment instance at compliance/runbooks/owner_succession.md>` |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 1 A.18.2.1 ("Independent review of information security" — closed from **Partial** to **Implemented (basic)** by this roadmap) and Section 2.4 A.5.35 ("Independent review of information security" — the 2022 equivalent — same verdict transition); fifteenth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. Closes the long-standing gap reference in `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §6 ("No external penetration test on file"). |
| Companion artefacts | `compliance/frameworks/soc2_type_ii_scope.md` (the SOC 2 Type II row in Section 2 of this roadmap cross-references the scoping document; first SOC 2 audit commissioning is one of the six review dimensions); `compliance/frameworks/iso_27001_control_map.md` (the ISO 27001 certification audit row cross-references the 2022 cross-walk in Section 2 of the control map); `compliance/runbooks/incident_response.md` (Section 5 findings management procedure routes P1 findings through IR §A-§E severity tiers); `compliance/frameworks/cloud_service_governance.md` (vendor sub-processor reviews already handled there — out of scope for this roadmap). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new tenant requesting external-pen-test attestation in their DPA, a new inspection domain added to the platform's surface, a P1 finding from a completed review, a regulatory change that materially shifts the platform's external-review obligations (e.g., a new state-utility-commission attestation requirement). |
| Standards referenced | ISO/IEC 27001:2013 A.18.2.1; ISO/IEC 27001:2022 A.5.35; NIST SP 800-115 (Technical Guide to Information Security Testing and Assessment); OWASP Web Security Testing Guide v4.2; OWASP Code Review Guide v2.0; Microsoft STRIDE; NIST SP 800-154 (Guide to Data-Centric System Threat Modeling); AICPA TSP Section 100 (2017 Trust Services Criteria with 2022 Points of Focus); ISO/IEC 27001:2022 + ISO/IEC 27006:2021 (Requirements for bodies providing audit and certification of information security management systems); NIST SP 800-82 Rev 3 (Guide to Operational Technology Security); CVSS v4.0 (Common Vulnerability Scoring System). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before relying on this roadmap in a customer-facing
attestation.**

**No external independent security review has been conducted at the
time this roadmap is written.** The `reviewer` agent provides internal
pre-merge review (per `CLAUDE.md` working agreement #7), and the
pytest invariant suite at `tests/test_invariants.py` locks
security-relevant invariants (tenant isolation, schema lock,
publishability gate, audit-log append-only contract, masking module
coverage), but neither constitutes independent third-party assessment
per ISO 27001 A.5.35 / SOC 2 CC4 / regulator-customer expectations.
This document is the platform's commitment to remediating that gap
and the cadence by which it will be done.

The roadmap closes ISO/IEC 27001:2013 A.18.2.1 from **Partial** to
**Implemented (basic)** and the 2022 equivalent A.5.35 from
**Partial** to **Implemented (basic)** as the roadmap's primary
anchor. Customers asking "have you had an external pen test?" must
be answered honestly: "Not yet; commissioning roadmap documented at
`compliance/frameworks/independent_security_review_roadmap.md`;
first engagement targeted for [TODO: target year]." See Section 7.2
for the honest scope statement.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document is the platform's roadmap for engaging external,
independent security review across multiple dimensions on a documented
cadence. It is the contract-level anchor a tenant auditor will reach
for when:

- a CAIQ A&A-01 / A&A-02 question (Audit & Assurance) names
  "independent audits" by domain,
- a SIG K.1.2 / K.1.3 question (Application Security) names
  "application-security testing" or "third-party library review",
- a customer RFP identity-and-access section names "external pen
  test" or "SOC 2 Type II report" by deliverable type,
- a regulator-customer (NERC CIP-aligned tenant; EPA OOOOb-aligned
  tenant) names "third-party security assessment" as a compliance
  prerequisite.

The roadmap is a **forward-looking commitment**, not an artifact
list of past audits. The platform has not had any independent
external review at the date of authoring. Section 2 enumerates the
six review dimensions the platform commits to engaging on a
documented cadence; Section 3 elaborates the most-discussed first
engagement (an annual external pen test); Section 4 documents
vendor-selection criteria; Section 5 documents the findings-
management procedure; Section 6 documents the artifacts customers
typically request and what the platform delivers in response;
Section 7 closes with the honest scope statement and document
control.

### 1.2 In scope

- **External penetration testing** of the platform's network +
  file + pipeline-side attack surface (Streamlit review UI when
  network-exposed; raw imagery ingest; sidecar JSON files; vendor
  SDK boundary).
- **Third-party code review** of the platform's security-relevant
  modules (`tnv/`, `ml/inference/`, `thermography/extract/`,
  `frontend/`, `geo/`, `compliance/`) focused on tenant isolation,
  masking, audit-log, and the publishability gate.
- **Architecture review** of the platform's data-flow diagram,
  threat model, and trust boundaries — Microsoft STRIDE / NIST SP
  800-154 methodology.
- **SOC 2 Type II audit commissioning** — per
  `compliance/frameworks/soc2_type_ii_scope.md`. First audit +
  annual continuation.
- **ISO 27001 certification audit** (if pursued) — per
  `compliance/frameworks/iso_27001_control_map.md` Section 2 (the
  2022 cross-walk). Stage 1 + Stage 2 + annual surveillance.
- **OT-adjacent penetration testing** of the drone SDK / ICS-
  adjacent boundary (DJI Terra / FLIR Tools / Pix4D) for tenants
  whose operational environment includes industrial control systems
  — NIST SP 800-82 Rev 3 methodology.

### 1.3 Out of scope

- **Bug-bounty program.** The platform's surface is too small (a
  single-laptop tool with no public network surface at default
  config) for a bug-bounty program to be cost-effective. Tenants
  requesting a bug-bounty posture are pointed to Section 7 honest
  scope statement and asked to escalate to per-tenant counsel.
- **Red-team exercises.** Out of scope until a pen-test baseline
  is established; engaging a red team before the platform has any
  external pen-test history would produce findings that the
  platform owner cannot meaningfully contextualise.
- **Customer-led tenant penetration tests.** Handled per per-tenant
  DPA — a tenant wishing to conduct its own pen test against the
  platform negotiates the scope and ROE (rules of engagement)
  directly with the platform owner per the master agreement; this
  is contract-level, not roadmap-level.
- **Vendor sub-processor reviews.** Already handled by
  `compliance/frameworks/cloud_service_governance.md` §3
  (governance principles — vendor attestation review within 12
  months) + §5 (vendor risk-assessment criteria); not duplicated
  here.
- **Operator's underlying Windows laptop OS pen test.** Operator IT
  team's scope; the platform inherits whatever endpoint security
  posture the operator's IT team provides.

---

## Section 2 — Review dimensions inventory

The platform commits to engaging external, independent review across
six dimensions. Each dimension has a documented scope, target
frequency, methodology standard, and **honest status** as of
2026-05-22. **No fabricated audit history** — the platform has
not been independently reviewed at any point prior to this roadmap.

| Dimension | Scope | Target frequency | Methodology standard | Status |
|---|---|---|---|---|
| **External penetration test** | Streamlit review UI (`frontend/app.py`, binding to `localhost:8501` by default; non-loopback when operator binds to an interface); file artifacts in `<site_dir>/` including raw imagery, sidecar JSON, `site.toml`, audit log; the four `tnv/<domain>` CLI tools (`tnv/methane.py`, `tnv/solar.py`, `tnv/substation.py`, `tnv/agriculture.py`). | Annual minimum; after major architectural changes (e.g., a new inspection domain, a network-exposed UI binding becoming the default, a new ingest path). | NIST SP 800-115 (Technical Guide to Information Security Testing and Assessment) / OWASP Web Security Testing Guide v4.2. | **Not yet conducted.** |
| **Third-party code review** | Security-relevant modules: `tnv/` (orchestrators, masking, audit log, ingest scrub), `ml/inference/<domain>/` (record dataclasses where tenant isolation is enforced), `thermography/extract/` (severity-bearing standards code), `frontend/` (review UI, atomic-write sidecar), `geo/` (CRS handling), `compliance/` (the framework documents themselves). Focused on tenant isolation, masking deep-walk coverage, audit-log append-only invariant, publishability gate, atomic-write contract, and the `_is_publishable_model_version` refusal logic. | Annual; tied to pen-test scope (the same vendor or a paired vendor can do both engagements for cost efficiency). | OWASP Code Review Guide v2.0. | **Not yet conducted.** |
| **Architecture review** | Data-flow diagram (the CLAUDE.md architectural-shape diagram is the starting artefact — TODO: author a separate platform-architecture-diagram document); threat model (STRIDE per-component); trust boundaries (the platform / operator-IT-team / tenant / vendor sub-processor boundaries). | Every 24 months OR after a new inspection domain is added (e.g., a fifth domain beyond solar / substation / methane / agriculture) OR after a material architecture change (e.g., a queue-based ingest replaces direct file consumption). | Microsoft STRIDE (Spoofing / Tampering / Repudiation / Information disclosure / Denial of service / Elevation of privilege) / NIST SP 800-154 (Guide to Data-Centric System Threat Modeling). | **Not yet conducted.** |
| **SOC 2 Type II audit** | Per `compliance/frameworks/soc2_type_ii_scope.md` — Security (Common Criteria CC1-CC9), Availability (A1), Confidentiality (C1), Processing Integrity (PI1 for the four ML detection domains), Privacy (P1-P8 for agriculture + substation only). System scope: `tnv/`, `ml/`, `thermography/`, `frontend/`, `geo/`, `compliance/`, `tests/`, `scripts/`. | First audit (Type I → Type II progression typical) + annual continuation under the same scope. | AICPA TSP Section 100 (2017 Trust Services Criteria with 2022 Points of Focus). | **Scoped but not commissioned.** |
| **ISO 27001 certification audit** | Per `compliance/frameworks/iso_27001_control_map.md` Section 2 (the 2022 cross-walk). Statement of Applicability would cover the 93 Annex A controls with the platform's verdict per control (Implemented / Partial / Operator-dependent / Gap / N/A). | Stage 1 (documentation review) + Stage 2 (implementation audit) + annual surveillance audits + 3-year recertification. | ISO/IEC 27001:2022 (requirements) + ISO/IEC 27006:2021 (requirements for certification bodies). | **Mapped but not commissioned.** |
| **Penetration test (drone SDK / OT-adjacent)** | The drone SDK integration boundary (DJI Terra / FLIR Tools / Pix4D); ICS-adjacent surface for any tenant whose operational environment includes industrial control systems (e.g., a substation tenant with relays / RTUs on the same network as the operator's laptop). Includes malicious-input fuzzing of raw imagery for SDK deserialisation vulnerabilities. | Per-tenant on request; not committed to an annual cadence today because no tenant has yet required it. | NIST SP 800-82 Rev 3 (Guide to Operational Technology Security). | **Not yet conducted.** |

### 2.1 Status summary

- **0 / 6 dimensions completed** as of 2026-05-22.
- **2 / 6 dimensions scoped** (SOC 2 Type II per the scoping
  document; ISO 27001 certification per the control map).
- **4 / 6 dimensions documented but not yet scoped at vendor level**
  (external pen test; third-party code review; architecture review;
  OT-adjacent pen test).

The platform's external-review status is **"documented intent"**
across all six dimensions. Customer questionnaires asking "have you
had an external pen test?" / "do you hold a SOC 2 Type II report?" /
"are you ISO 27001 certified?" must be answered **No**, with a
pointer to this roadmap and the relevant scoping / mapping
companion document.

---

## Section 3 — Penetration test scope (most-discussed externally)

This section elaborates the most likely first engagement — an
annual external pen test. The other five dimensions are scoped at
the inventory level in Section 2; this section drills into the
pen test because it is the dimension customers ask about most
frequently and the dimension the platform owner is most likely to
commission first.

### 3.1 Network-attack surface (small)

- **Streamlit review UI** (`frontend/app.py`) binds to
  `localhost:8501` by **default**. At default configuration, the
  network attack surface is zero (no network listener
  externally-routable; only the operator's own laptop can connect).
- **Non-loopback binding** is an operator-chosen configuration —
  some operator workflows expose the Streamlit UI on a non-
  loopback interface (e.g., the operator's LAN, a corporate VPN,
  a customer-side review-meeting session). When the operator
  chooses this posture, network attack surface expands.
- **Pen test SHOULD include both postures**: default
  `localhost:8501` (to confirm there is no inadvertent network
  egress) and non-loopback (to confirm Streamlit's own input-
  validation surface is the platform's only external-facing
  control).
- **No backend API**, no message queue, no inbound network surface
  at default config. Pen test should confirm this is true — i.e.,
  that no platform code path opens an inbound socket the operator
  is unaware of.

### 3.2 File-attack surface (primary)

- **Raw imagery upload directory** (operator's chosen path under
  `<site_dir>/raw/`). The platform consumes JPEG / RAW / TIFF /
  radiometric-FLIR formats. Pen test should include malicious
  imagery: malformed JPEG headers, oversized files, payloads
  designed to crash the radiometric extractor, and files designed
  to trigger path-traversal during file-walking.
- **`site.toml` parsing**. Pen test should include adversarial
  TOML: injection of unexpected keys, escaped characters, path-
  traversal payloads in `image_paths` / `frames_dir` (e.g.,
  `../../etc/passwd`-style strings under Linux semantics; UNC
  paths under Windows; junctions / symlinks).
- **Detection JSON injection**. Pen test should include malicious
  `extraction_provenance` payloads designed to survive the
  dataclass `to_dict()` round-trip (e.g., embedded dictionaries
  with reserved keys, deeply-nested objects, control-character
  payloads, JSON poisoning that confuses the masking module's
  deep-walk).
- **Audit log corruption**. Pen test should include attempts to
  corrupt `<site_dir>/analysis/audit_log.jsonl` via adversarial
  input: lines designed to look like prior events; mid-line
  newline injection that splits a single event into two; binary
  content designed to confuse the parser. The platform's
  append-only invariant (locked by `tests/test_invariants.py`
  section H) should hold under adversarial input.
- **Sidecar `<domain>_review.json` tampering**. Pen test should
  include adversarial sidecar payloads: injected `history` arrays
  designed to confuse `update_review_state`'s atomic-write
  contract; payloads designed to flip review states without
  emitting a `review.state_changed` audit event.

### 3.3 Pipeline-side surface

- **Vendor SDK boundary** (DJI Terra / FLIR Tools / Pix4D). The
  platform consumes vendor SDK output (mission XML, point clouds,
  ortho TIFFs) directly. Pen test should include malicious raw
  imagery / point cloud / mission-file payloads designed to:
  - crash the vendor SDK (denial-of-service on the platform);
  - trigger deserialisation vulnerabilities in the SDK (potential
    code execution on the operator's laptop);
  - confuse downstream consumers (e.g., a corrupted mission XML
    that survives vendor parsing but breaks `tnv/<domain>.py::run()`
    in a way that bypasses the publishability gate).
- **Python dependency tree**. CVE-checked dependencies; SCA tool
  (Software Composition Analysis) integration. The platform pins
  every dependency in `requirements.txt` (per
  `compliance/frameworks/iso_27001_control_map.md` §A.14.2.4) but
  pinning alone does not catch newly-disclosed CVEs against
  already-pinned versions. Pen test should include a dependency
  SCA pass (e.g., `pip-audit`, OSV-Scanner, Dependabot equivalent)
  to surface known vulnerabilities in the pinned tree.

### 3.4 OWASP Top 10 alignment (Streamlit UI, when network-exposed)

| OWASP Top 10 category | Platform-specific consideration |
|---|---|
| Injection | TOML injection in `site.toml`; JSON injection in detection records (per Section 3.2); SQL injection N/A (no SQL surface). |
| Broken authentication | **N/A** — the platform has no auth surface (per `compliance/frameworks/access_control_policy.md` §3.5 honest scope statement). |
| Sensitive data exposure | Per the masking module (`tnv/masking.py`); pen test should verify the masking deep-walk holds under adversarial detection-record input. |
| XXE (XML External Entities) | **N/A** — no XML parsing in `tnv/*`; vendor SDKs may parse XML internally (out of platform scope; the SDK boundary itself is in scope per Section 3.3). |
| Broken access control | Per the tenant-isolation invariants (24 pytest cases in `tests/test_invariants.py`); pen test should verify tenant-isolation rejection cases hold under adversarial dataclass construction (e.g., reflection-based attacks against `__post_init__`). |
| Security misconfiguration | Per `requirements.txt` pinning + audit log + the publishability gate; pen test should verify default config does not inadvertently expose the Streamlit UI on a non-loopback interface. |
| XSS (Cross-Site Scripting) | Streamlit's own XSS surface; pen test should verify the review UI's user-input fields (reviewer name, notes) cannot inject script into the rendered output. |
| Insecure deserialisation | Per the audit log + sidecar parsing; pen test should verify the platform does not `pickle.loads()` or `eval()` any external input. |
| Components with known vulnerabilities | Per the NVD feed in `compliance/runbooks/threat_intelligence_consumption.md`; pen test should confirm the threat-intel runbook's NVD weekly pull captures CVEs against the platform's pinned dependency tree. |
| Insufficient logging | Per the audit log + ISO A.8.16 (Monitoring activities) closure; pen test should verify every adversarial action surfaces in the audit log (or, where not, that the gap is documented). |

---

## Section 4 — Vendor selection criteria

Per the supplier-relationships framework (added 2026-05-23), pen-
test / code-review vendors are Category 7 of 15 supplier categories,
and audit firms (SOC 2 / ISO 27001) are Category 14. See
`compliance/frameworks/supplier_relationships.md` Section 2 for the
cross-category navigation hub.

The platform owner will use the following six criteria to evaluate
pen-test and code-review vendors. Each criterion is one line; the
criteria are intentionally specific to the platform's actual scale
(small, single-laptop, Python + ML, energy / utility / agriculture
customer footprint) rather than enterprise-sized boilerplate.

1. **Demonstrated experience with Python / ML platforms** (preferred);
   OT-adjacent experience (NIST SP 800-82-aligned) when an ICS tenant
   is in scope (e.g., a substation tenant with relay-network adjacency
   in the operator's flight-day environment).
2. **Lead consultant credential**: OSCP (Offensive Security Certified
   Professional), SANS GPEN / GWAPT (GIAC Penetration Tester / Web
   Application Penetration Tester), or equivalent. The platform owner
   prefers consultants who have published research (Black Hat, DEF CON,
   USENIX Security, or comparable venues) over consultants who hold
   only the certification.
3. **Methodology adherence**: NIST SP 800-115 for the pen test; OWASP
   Web Security Testing Guide v4.2 for the web surface; OWASP Code
   Review Guide v2.0 for the code review; Microsoft STRIDE / NIST
   SP 800-154 for the architecture review. Vendors must commit in
   writing to the methodology standard they will follow.
4. **Insurance**: minimum **$1M professional indemnity** (the typical
   industry floor for pen-test engagements with platforms of this
   scale). Per-tenant DPA may require higher (e.g., a substation
   tenant under NERC CIP-008-6 may require $5M+; a federal-customer
   DPA may require cyber-liability + errors-and-omissions coverage
   beyond professional indemnity).
5. **Findings format**: CVSS v4.0 scoring per finding + per-finding
   remediation guidance + an explicit retest scope. The platform
   owner refuses engagements where the vendor will deliver findings
   without CVSS scoring or without a retest commitment (a finding
   without a retest is not actionable).
6. **Reference customers in the platform's customer footprint** —
   energy / utility / agriculture preferred. A vendor whose entire
   reference list is in a different sector (e.g., fintech-only) will
   not understand the platform's regulatory anchors (NERC CIP, EPA
   OOOOb, PHMSA, CIPSEA) and will produce findings that the platform
   owner cannot meaningfully contextualise.

### 4.0.1 Mutual NDA prerequisite (added 2026-05-23 twenty-fourth follow-up)

Before any pen-test / code-review engagement begins, the platform
owner executes a mutual NDA with the selected vendor using the
template at
`compliance/agreements/non_disclosure_agreement_template.md` (v1.0,
2026-05-23) per Section 2 recital 3 (penetration-test engagement
form). The NDA is a **required contract term** alongside the six
criteria above — without an executed NDA, the engagement does not
start. The NDA Section 14 metadata block records the engagement
type as "pen-test" and cross-references this Section 4. NDA
Section 3 (Definitions — Confidential Information) explicitly
covers pen-test findings, security architecture, vendor sub-
processor lists, and source code; NDA Section 5 obligation 6
(72-hour unauthorised-disclosure notification) aligns with the
strictest state-law floor. Per-engagement amendments (e.g., a
shorter notification clock for federal-utility tenants) follow
the NDA template's Section 14 per-engagement amendment process
with counsel sign-off.

### 4.1 Vendor selection — what the platform does NOT require

- **No certification of the vendor's own organisation under ISO
  27001 / SOC 2.** A small vendor may not hold a SOC 2 report
  themselves; this is acceptable as long as the lead consultant
  credential (criterion 2) is met.
- **No tier-1 / tier-2 / tier-3 brand-name requirement.** The
  platform's scale does not require Big-Four firms; a boutique
  pen-test firm with the right lead-consultant credential and
  methodology adherence is preferred over a brand-name firm
  staffing the engagement with junior consultants.
- **No "tooling lock"** (e.g., requiring the vendor use a specific
  proprietary tooling stack). The platform owner is methodology-
  agnostic and tool-agnostic; what matters is the methodology
  adherence + findings format.

---

## Section 5 — Findings management procedure

When a vendor delivers findings, the platform owner follows the
following step-by-step procedure. Findings management is the
audit-trail anchor for the roadmap's "Implemented (basic)" verdict;
without a documented findings procedure, the roadmap would be
"documented intent" only.

1. **Vendor delivers findings report.** Required format: CVSS v4.0
   scoring per finding; per-finding remediation guidance; an explicit
   retest scope. Vendor reports that do not meet these requirements
   are returned to the vendor before the platform owner begins
   triage (per Section 4 criterion 5).
2. **Platform owner triages** within 5 business days of receipt:
   - **P1** (CVSS ≥9.0 OR auth-bypass / tenant-isolation breach /
     data-leak / RCE): route to `compliance/runbooks/incident_response.md`
     §2 **P1 (Critical)** severity tier; fix-and-retest **within 30
     days**; the IR runbook's P1 notification chain (on-call → executive
     sponsor → counsel) applies.
   - **P2** (CVSS 7.0-8.9 OR regulator-relevant finding under NERC
     CIP / EPA OOOOb / PHMSA): route to IR runbook §2 **P2 (High)**
     severity tier; fix-and-retest **within 90 days**.
   - **P3** (CVSS <7.0 OR finding not directly mappable to a
     regulator-relevant control): next scheduled release; no IR
     runbook escalation; tracked in the platform's punch-list system
     (`tnv/punchlist.py` / `tnv/<domain>_punchlist.py`).
3. **Each fix lands** as one or more git commits + reviewer-agent
   review (per `CLAUDE.md` working agreement #7) + pytest invariant
   suite passing (per `tests/test_invariants.py`). For P1 findings,
   the fix MUST include a new pytest invariant case that locks the
   security property the finding identified (e.g., a finding that
   "tenant isolation breaks under reflection-based dataclass
   construction" becomes a new parametrised pytest case in the
   tenant-isolation rejection set).
4. **Audit-log event**:
   `external_review.finding_remediated` (NEW event — registered in
   `tnv/audit_log.py::KNOWN_EVENT_TYPES`, 17 → 18). Severity =
   `notice`. Details payload carries:
   - `finding_id` — vendor-assigned finding identifier (e.g.,
     `PEN-2026-Q3-014`);
   - `cvss_v4_score` — the numeric CVSS v4 score the vendor assigned;
   - `severity_tier` — one of `P1` / `P2` / `P3` per the triage in
     step 2;
   - `remediation_commit_sha` — the git commit SHA(s) that landed
     the fix;
   - `retest_letter_reference` — the vendor's retest-letter file
     reference (per step 5);
   - `effective_date` — the date the retest letter confirmed clean
     status.
   Retention class: **life-of-platform per regulator-audit-trail
   floor** (matching `data.destruction_certificate_issued` and
   `cloud_service.enabled` / `cloud_service.disabled`). External-
   review findings and their remediation are the kind of artefact a
   regulator may ask to replay for the life of the platform.
5. **Vendor retest** confirms remediation. The retest letter is the
   clean-status attestation; without a clean retest, the finding
   remains open even if the platform owner believes the fix is
   complete. The clean retest letter is filed to
   `compliance/audit/external_reviews/<year>/` (per Section 6).
6. **Redacted report version** for the customer-questionnaire pool.
   The full vendor report is under NDA; the platform owner produces
   a **redacted 1-page executive summary** that attests:
   - vendor name + engagement date + scope (per Section 2 row);
   - finding count by severity (P1 / P2 / P3 counts);
   - remediation status per the audit-log events;
   - clean retest letter reference.
   The redacted summary is what customers receive on request per
   DPA §X (TODO: §X reference TBD when the DPA's external-review-
   attestation clause is authored — see Section 6 of this roadmap).

### 5.1 Findings management — quarterly review

The platform owner reviews open findings quarterly (aligned with
the access-control policy's §5.2 quarterly access review cadence
and the threat-intel runbook's §3.5 quarterly review cadence). The
quarterly review:

- Pulls every `external_review.finding_remediated` event for the
  quarter from each tenant's audit log;
- Cross-checks against the clean-retest-letter inventory in
  `compliance/audit/external_reviews/<year>/`;
- Flags any P1 or P2 finding within 7 days of its retest deadline
  for executive-sponsor escalation;
- Files a one-line "no findings" verdict if no external review
  delivered findings during the quarter (which will be the case
  for every quarter until the first external review is commissioned).

---

## Section 6 — Public artifacts for customer requests

Customers (tenants, prospective tenants, tenant counsel) routinely
ask for specific external-review artefacts. The table below
documents what customers typically ask for and what the platform
delivers. **At the date this roadmap is authored, every "what the
platform delivers" row is contingent on the corresponding external
review being completed** — the deliverables themselves do not yet
exist.

| Customer request | Platform delivery |
|---|---|
| "Most recent pen-test executive summary" | Redacted 1-page summary per Section 5 step 6, attesting: vendor name + engagement scope + engagement date + finding count by severity + remediation status + clean retest letter reference. **Today: not available — no pen test has been conducted.** |
| "SOC 2 Type II report" | The audit firm's full report (delivered under NDA). **Today: not available — no SOC 2 audit has been commissioned. Per `compliance/frameworks/soc2_type_ii_scope.md`.** |
| "ISO 27001 certificate" | The certification body's certificate (delivered as a PDF + a registry-lookup reference). **Today: not available — no ISO 27001 audit has been commissioned. Per `compliance/frameworks/iso_27001_control_map.md` Section 2.** |
| "Penetration test findings list" | Redacted finding count by severity (P1 / P2 / P3 counts) + remediation status per Section 5 step 4. The full finding list is under NDA. **Today: not available — see pen-test row above.** |
| "Architecture diagram + threat model" | The CLAUDE.md architectural-shape diagram as the starting artefact + the platform-architecture-diagram document (TODO — out of scope for this roadmap; estimated as a smaller, separate authoring task). **Today: starter diagram in `CLAUDE.md`; full threat-model document not yet authored.** |
| "Code-review attestation" | The third-party code-review firm's clean-status letter, redacted to remove finding-specific detail. **Today: not available — no third-party code review has been conducted.** |
| "Vendor sub-processor attestations" | Per `compliance/audit/cloud_service_vendor_attestations.md` — this is the only external-review-adjacent artifact the platform has today (the W&B + Databricks attestations are vendor-side, not platform-side). |

### 6.1 Redaction matrix

When the platform delivers an external-review artefact to a customer,
the following redaction matrix applies:

| Field class | Redaction applied to customer-facing copy |
|---|---|
| Finding-specific technical detail (CVE numbers, payload examples, exploit code) | **REDACTED** — replaced with `"<redacted>"` placeholder. |
| Finding count by severity (P1 / P2 / P3 counts) | **PRESERVED** — this is the level of detail customers need to assess risk. |
| Vendor name + engagement date + scope | **PRESERVED** — required for the customer to verify the engagement is real (the customer may cross-check with the vendor). |
| Remediation commit SHA references | **REDACTED** — replaced with a generic "remediation landed in platform release X.Y" pointer. The git history is not customer-facing. |
| Retest letter reference (filename) | **PRESERVED** — the customer may request a copy of the retest letter directly from the vendor (subject to vendor's customer-confidentiality rules). |
| Customer / tenant identifiers in the finding (if any) | **REDACTED** — pseudonymised per the masking module's salt convention (`px-<12 hex>`). |

### 6.2 DPA clause cross-reference

The DPA template at
`compliance/agreements/data_processing_addendum_template.md` carries
a compliance-attestation section (currently §5 "Security measures").
This roadmap extends that section by adding a per-tenant fill-in
block where the tenant specifies which external-review attestations
they require the platform to maintain. The fill-in block is added
in the fifteenth follow-up; see the DPA template diff in
`docs/compliance/regulatory-threshold-audit-2026-05-22.md` for the
exact language.

---

## Section 7 — Honest scope statement & document control

### 7.1 Honest scope statement

This document is a **roadmap**, NOT an artifact list of past audits.
Until at least one of the following is true, the platform's
external-review status is **"documented intent"**:

- A completed external pen test with a clean retest letter on file
  at `compliance/audit/external_reviews/<year>/`.
- A completed SOC 2 Type II audit with the audit firm's report on
  file under NDA.
- An ISO 27001 certification granted by an accredited certification
  body, with the certificate on file.
- A completed third-party code review with a clean-status letter
  on file.

**At 2026-05-22 NONE of the above is true.** The platform has had
no independent external review of any dimension. Customer
questionnaires asking "have you had an external pen test?" / "do
you hold a SOC 2 Type II report?" / "are you ISO 27001 certified?"
must be answered **No**, with a pointer to this roadmap.

The "Implemented (basic)" verdict on ISO A.18.2.1 (2013) / A.5.35
(2022) reflects exactly the platform's posture: a documented
roadmap + commitment + findings procedure + vendor-selection
criteria + redaction matrix + an annual review cadence. **Advanced**
would mean a completed pen test + retest with a redacted summary on
file, a SOC 2 Type II report, AND an ISO 27001 certificate. None of
those are in scope until the platform owner commits a budget to the
first external engagement.

### 7.2 "Implemented (basic)" definition

**Implemented (basic)** means: documented roadmap + commitment +
findings management procedure + vendor-selection criteria +
redaction matrix + annual review cadence + audit-log integration
for the `external_review.finding_remediated` event.

**Advanced** would mean: at minimum, one completed external pen
test + clean retest letter on file + redacted executive summary
in the customer-questionnaire pool. Beyond "Advanced": SOC 2 Type
II + ISO 27001 certificate.

Customers requesting "Advanced"-level external-review attestations
today are pointed to this Section 7 and asked to:

1. Accept the platform's "documented intent" posture as the
   current baseline; OR
2. Underwrite the cost of the first external engagement (a
   per-tenant DPA clause that the tenant funds the pen test on
   the tenant's required cadence); OR
3. Escalate to per-tenant counsel for an alternative attestation
   mechanism (e.g., a customer-led pen test with the platform
   owner counter-signing the ROE).

### 7.3 Budget and timeline — honest about cost

The roadmap proposes **annual** pen tests as the target frequency.
The platform owner has NOT committed a budget to this cadence
today. Industry-typical pen-test engagements for a Python / ML
platform of this scale (a single-laptop tool with a small attack
surface) are USD 25,000-75,000 per engagement; the SOC 2 Type II
audit ranges USD 30,000-100,000 for the first audit; ISO 27001
certification ranges USD 20,000-60,000 for Stage 1 + Stage 2
combined. These are budget-planning estimates, not binding cost
commitments.

The phrase **"target frequency"** is used throughout Section 2
rather than **"current frequency"** to reflect this honestly.
Customers asking "when will the first external pen test happen?"
should receive the answer "TODO: target year — the platform owner
will set the target year in the v1.1 revision of this roadmap once
the budget is committed."

### 7.4 Version

- **Current version**: v1.0
- **Last reviewed**: 2026-05-22
- **Next scheduled review**: 2027-05-22 (annual minimum); earlier
  on any of: a new tenant requesting external-pen-test attestation
  in their DPA, a new inspection domain added to the platform's
  surface, a P1 finding from a completed external review, a
  regulatory change that materially shifts the platform's external-
  review obligations.

### 7.5 Change log

| Version | Date | Author | Summary |
|---|---|---|---|
| v1.0 | 2026-05-22 | `compliance` agent | Initial roadmap. Closes ISO/IEC 27001:2013 A.18.2.1 from **Partial** to **Implemented (basic)** and ISO/IEC 27001:2022 A.5.35 from **Partial** to **Implemented (basic)**. Six review dimensions documented (external pen test; third-party code review; architecture review; SOC 2 Type II audit; ISO 27001 certification audit; OT-adjacent pen test). Pen-test scope elaborated in Section 3 (network + file + pipeline-side surface; OWASP Top 10 alignment). Vendor-selection criteria documented in Section 4 (six criteria, with explicit "what the platform does NOT require"). Findings management procedure documented in Section 5 (P1 / P2 / P3 triage routed through IR runbook severity tiers; new `external_review.finding_remediated` audit event registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES` — 17 → 18). Customer-facing artifact delivery + redaction matrix documented in Section 6. Honest scope statement preserves the "documented intent" posture: no fabricated audit history; honest about cost / timeline (annual target frequency, not annual current frequency); SOC 2 / ISO 27001 mapped but not commissioned. |

### 7.6 Approval log

| Role | Name | Date | Signature |
|---|---|---|---|
| Platform owner | `<TODO: assign>` | | |
| Compliance lead | `<TODO: assign>` | | |
| Executive sponsor | `<TODO: assign>` | | |

---

## Cross-references

- `compliance/frameworks/iso_27001_control_map.md` Section 1
  A.18.2.1 (2013) and Section 2.4 A.5.35 (2022) — the controls
  closed by this roadmap.
- `compliance/frameworks/soc2_type_ii_scope.md` "Known gaps" §6
  ("No external penetration test on file") — the gap this roadmap
  closes; the scoping document is also the in-scope artefact for
  the Section 2 SOC 2 Type II row.
- `compliance/frameworks/access_control_policy.md` §5.2 — the
  quarterly access-review cadence Section 5.1 of this roadmap
  aligns with.
- `compliance/frameworks/cloud_service_governance.md` §3 — the
  vendor-attestation review cadence Section 1.3 of this roadmap
  cross-references for out-of-scope vendor sub-processor reviews.
- `compliance/runbooks/incident_response.md` §2 (P1 / P2 / P3
  severity tiers) — the severity tier routing Section 5 step 2
  cross-references; §D.1 (regulator records request) — extended
  in the fifteenth follow-up with a one-line cross-reference to
  the redaction matrix in Section 6.1 of this roadmap.
- `compliance/runbooks/threat_intelligence_consumption.md` §3.5
  (quarterly review cadence) — the cadence Section 5.1 of this
  roadmap aligns with.
- `compliance/audit_log_retention.md` — the retention class for
  the new `external_review.finding_remediated` event (life-of-
  platform per regulator-audit-trail floor) — extended in the
  fifteenth follow-up.
- `compliance/audit/external_reviews/<year>/` — the directory
  where clean retest letters + redacted executive summaries will
  be filed once the first external review is conducted. Today:
  the directory does not yet exist (no external review
  completed); the platform owner creates it at the first
  engagement.
- `compliance/agreements/data_processing_addendum_template.md`
  §5 — extended in the fifteenth follow-up with a per-tenant
  fill-in block where the tenant specifies which external-review
  attestations they require the platform to maintain.
- `compliance/questionnaires/caiq_v4_response_template.md` A&A
  domain — A&A-01 / A&A-02 pre-baked answers reference this
  roadmap.
- `compliance/questionnaires/sig_lite_response_template.md`
  Section K (Application Security) — K.1.2 / K.1.3 pre-baked
  answers reference this roadmap.
- `tnv/audit_log.py::KNOWN_EVENT_TYPES` — extended in the
  fifteenth follow-up with the new `external_review.finding_remediated`
  event (17 → 18).
- `tests/test_invariants.py::test_audit_log_known_event_types_documented`
  — expected count bumped from 17 to 18.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`
  fifteenth follow-up — parent audit document recording this
  deliverable.
