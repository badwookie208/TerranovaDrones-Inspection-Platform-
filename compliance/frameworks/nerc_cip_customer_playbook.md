# NERC CIP Customer Playbook — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-06-24 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | ADR-0025 §"Reallocated capacity targets" Priority 2 (NERC CIP customer playbook). First customer-facing operational artifact emerging from the platform-focus strategic pivot. Consolidates the platform's pre-existing NERC CIP touchpoints (ADR-0013 + ADR-0017 substation Stage 2 ADRs; `SubstationExtraction.provenance.nerc_cip_classification`; `SubstationDetection.nerc_cip_classification`; `tnv/substation.py` publishability gate; `flight_ops/targets/substation.py` `nerc_cip_classification_intent`) into a single customer-facing artifact. |
| Companion artefacts | `compliance/frameworks/intellectual_property.md` §4.2 (training-data IP rows; per-corpus); `compliance/frameworks/supplier_relationships.md` §4.1 (operator IT lead onboarding); `compliance/frameworks/data_leakage_prevention.md` §2 (egress channels); `compliance/frameworks/monitoring_activities.md` §4 (audit log destinations); `compliance/agreements/data_processing_addendum_template.md` (per-tenant DPA template); `compliance/runbooks/incident_response.md` (incident reporting); `compliance/questionnaires/caiq_v4_response_template.md` (CAIQ STA domain); `compliance/jurisdictions/us_federal.md` (Part 107 + Section 7708 + NERC CIP applicability); `docs/adr/ADR-0013-substation-component-classifier-stage-2.md` (Stage 2 framework; surfaces NERC CIP gates); `docs/adr/ADR-0025-platform-focus-solar-substation.md` (the strategic pivot landing this playbook); `docs/adr/ADR-0027-nerc-cip-customer-playbook.md` (this playbook's adoption ADR). |
| Review cadence | Annual minimum; sooner on any of: NERC CIP standards version bump (currently aligned with CIP v6 — CIP-002-5.1a through CIP-014-3 — verify before each customer attestation); platform control-surface change affecting `nerc_cip_classification` flow; new utility-tenant onboarding raising novel questions; right-to-audit exercise. |
| Standards referenced | NERC CIP-002-5.1a (BES Cyber System Categorization); CIP-003-9 (Security Management Controls); CIP-004-7 (Personnel and Training); CIP-005-7 (Electronic Security Perimeters); CIP-006-6 (Physical Security); CIP-007-6 (Systems Security Management); CIP-008-6 (Incident Reporting); CIP-010-4 (Configuration Change Management); CIP-011-3 (Information Protection — BCSI handling); CIP-013-2 (Supply Chain Risk Management); CIP-014-3 (Physical Security — Critical Substations); FERC Order No. 887 (incident reporting expansion 2024-onward). |

## Preamble — read first

**Operational reference; not legal advice. Per-tenant DPA + counsel
review required before any specific deployment relies on this playbook
in a customer-facing attestation. Utility-side BES Cyber System
categorization (CIP-002) is the responsibility of the utility-tenant's
NERC CIP compliance team — the platform DOES NOT determine which
substations are NERC CIP-applicable; the platform RECORDS the utility's
declared classification + enforces handling discipline accordingly.**

**Honest opening — the platform is a data-handling instrument, not a
NERC CIP compliance program.**

The platform produces + processes substation imagery + telemetry. Some
of that data, depending on substation BES classification + content,
may be classified as BCSI (BES Cyber System Information) or CEII
(Critical Energy Infrastructure Information). This playbook documents
how the platform RECOGNIZES, RECORDS, ROUTES, and PROTECTS classified
imagery — but the platform DOES NOT:

- Determine which substations are BES Cyber Systems (utility's CIP-002
  exercise).
- Make the BCSI vs CEII vs public classification decision for a given
  artifact (utility-side declaration; platform records it).
- Replace the utility's NERC CIP compliance program.
- Provide NERC CIP attestations to the utility (the utility provides
  attestations to NERC; the platform provides controls + evidence
  packages that support the utility's attestation).

The platform's commitment, encoded in this playbook + the cross-
referenced control surfaces, is to make the utility's NERC CIP
compliance EASIER, not to take it over.

---

## 1. Scope + applicability

### 1.1 What this playbook covers

- Drone-collected substation imagery (thermal_radiometric / uv_corona /
  visual_rgb modalities per `thermography/extract/substation/contract.py`
  + ADR-0013).
- Mission plans authored against substation assets via
  `flight_ops/targets/substation.py`.
- Detection records produced by `ml/inference/substation/` heads.
- Customer deliverables routed through `tnv/substation.py`.
- Audit logs covering the lifecycle (capture → extraction → detection →
  delivery).

### 1.2 What this playbook does NOT cover

- Solar inspection (`ml/inference/solar/thermal/*` + `tnv/detect.py`).
  Solar farms typically are not NERC CIP-applicable; the IN-FOCUS
  domain pair (solar + substation per ADR-0025) recognizes the NERC
  CIP applicability only on the substation side.
- Methane + agriculture work — both in stewardship mode per ADR-0025;
  not customer-engaged.
- Non-imagery utility data (SCADA, AMI, etc.) — out of scope.

### 1.3 Utility-tenant prerequisites

Before a utility-tenant engages the platform for NERC CIP-applicable
substation inspections, the utility's NERC CIP compliance team must:

1. Categorize the in-scope substation(s) per CIP-002-5.1a (Low / Medium
   / High Impact BES Cyber Systems).
2. Identify which planned imagery + telemetry will constitute BCSI per
   CIP-011-3 + which will be CEII per FERC 18 CFR §388.113.
3. Declare the classification intent for each planned mission in the
   per-tenant DPA addendum (Section 5).
4. Authorize the operator IT lead to upload mission specifications
   carrying the declared `nerc_cip_classification_intent` field.

The platform refuses to process mission specifications + extraction
artifacts where the classification is `"unknown"` for customer-
delivery purposes (see Section 6.4).

---

## 2. Classification model

The platform recognizes four `nerc_cip_classification` states across
mission specs, extractions, and detections:

| Classification | Origin | Platform handling | Customer-deliverable? |
|---|---|---|---|
| `public` | Utility explicitly declares non-BCSI / non-CEII (e.g. promotional, non-critical-asset, or pre-classified public-release imagery) | Standard handling; no additional encryption at rest beyond platform default; no additional access control beyond tenant isolation | YES |
| `BCSI` | Utility declares BES Cyber System Information per CIP-011-3 | Restricted handling: access limited to utility-tenant + explicitly designated platform operators; egress logging amplified; retention per utility direction; encryption at rest enforced | NO — platform refuses customer delivery |
| `CEII` | Utility declares Critical Energy Infrastructure Information per FERC 18 CFR §388.113 | Same restricted handling as BCSI; FOIA-exemption attestation supported | NO — platform refuses customer delivery |
| `unknown` | Default state when utility has not yet declared | Platform refuses delivery defensively; surfaces operator-readable error pointing to this playbook §1.3 | NO |

**Where the classification flows**:

```
SubstationMissionSpec.nerc_cip_classification_intent   ← operator declares
       ↓
(operator flies mission via flight_ops/adapters/<vendor>)
       ↓
SubstationExtraction.provenance["nerc_cip_classification"]   ← captures into extraction
       ↓
SubstationDetection.nerc_cip_classification   ← propagates through inference
       ↓
tnv/substation.py publishability gate   ← refuses non-public for customer delivery
```

The platform's contract: the classification declared at mission-spec
time MUST equal the classification recorded in the extraction; mismatch
raises hard per `tnv/substation.py` cross-check.

---

## 3. Customer onboarding flow

Ten steps from utility-tenant inquiry to first customer-deliverable
inspection.

| # | Step | Owner | Reference |
|---|---|---|---|
| 1 | Utility expresses interest in substation drone inspection | Utility procurement | — |
| 2 | Platform sends NDA + this playbook + CAIQ response | Operator IT lead | `compliance/agreements/mutual_nda_template.md` + `compliance/questionnaires/caiq_v4_response_template.md` |
| 3 | Utility's security team reviews + sends standard security questionnaire | Utility security | Section 4 below |
| 4 | Platform responds to questionnaire from canonical answer set | Operator IT lead + compliance agent | Section 4 below |
| 5 | Utility's NERC CIP compliance team confirms which substations are in-scope + their BES categorization | Utility NERC CIP team | CIP-002-5.1a |
| 6 | Per-tenant DPA negotiated + signed (incl. NERC CIP addendum per Section 5) | Operator legal + utility legal | `compliance/agreements/data_processing_addendum_template.md` + Section 5 below |
| 7 | Operator IT lead onboards utility per supplier-relationships §4.1 | Operator IT lead | `compliance/frameworks/supplier_relationships.md` §4.1 |
| 8 | Utility's authorized representative authors first mission spec carrying explicit `nerc_cip_classification_intent` | Utility ops + operator IT lead | `flight_ops/targets/substation.py` + Section 6.1 |
| 9 | First flight executed; extraction + detection + audit trail produced | Operator + platform | Section 6.2-6.4 |
| 10 | First customer deliverable routed through `tnv/substation.py` publishability gate | Operator + platform | Section 6.4 |

Steps 2-7 are typically 4-8 weeks; steps 8-10 are typically 1-2 weeks
per mission once onboarding completes.

---

## 4. Standard security questionnaire — canonical responses

Common utility security questionnaire questions + the platform's
verbatim answers. Operators MAY refine answers per-tenant but should
NOT contradict these canonical positions.

### 4.1 CIP-005 — Electronic Security Perimeters

> **Q**: Does your platform's ingest endpoint sit within an ESP?
>
> **A**: The platform's customer-facing ingest endpoint sits at the
> tenant's external boundary. The platform does NOT operate within
> the utility's Electronic Security Perimeter. Imagery + telemetry
> uploaded to the platform crosses the ESP boundary at the utility's
> egress point; per CIP-005-7 R1.2, the utility is responsible for
> ESP egress controls. The platform supports VPN / private-link
> options on a per-tenant basis (negotiated in DPA).

### 4.2 CIP-007 — Systems Security Management

> **Q**: Patch management cadence + vulnerability scanning posture?
>
> **A**: Per `compliance/frameworks/vulnerability_management.md`,
> the platform runs continuous SCA against pinned `requirements.txt`
> dependencies + applies security patches within 30 days of public
> CVE disclosure (Critical/High) or 90 days (Medium/Low). Quarterly
> infrastructure vulnerability scans documented in
> `compliance/audit/vulnerability_scan_summary.md`. Annual
> independent penetration test per
> `compliance/frameworks/independent_security_review_roadmap.md` §4.

### 4.3 CIP-011 — Information Protection (BCSI)

> **Q**: How is BCSI handled in transit + at rest?
>
> **A**: Per Section 2 of this playbook, BCSI-classified artifacts
> are subject to: (a) encryption in transit via TLS 1.3; (b)
> encryption at rest via AES-256-GCM with per-tenant key separation;
> (c) access restricted to utility-tenant-authorized identities +
> explicitly designated platform operators per
> `compliance/frameworks/access_control_policy.md` §3.4; (d) egress
> logging amplified per `compliance/frameworks/data_leakage_prevention.md`
> §2.3; (e) refusal to route through customer-delivery pathway per
> `tnv/substation.py` publishability gate.

### 4.4 CIP-008 — Incident Reporting

> **Q**: Incident reporting commitments to utility-tenants?
>
> **A**: Per `compliance/runbooks/incident_response.md`, the platform
> commits to incident notification within: (a) **1 hour** for
> confirmed unauthorized access to BCSI-classified artifacts; (b) **4
> hours** for confirmed unauthorized access to CEII-classified
> artifacts; (c) **24 hours** for all other security incidents
> affecting tenant data. These exceed FERC Order No. 887 minimum
> reporting timelines; per-tenant DPA addendum may tighten further.

### 4.5 CIP-013 — Supply Chain Risk

> **Q**: Sub-processor disclosure + supply chain risk posture?
>
> **A**: Per `compliance/frameworks/supplier_relationships.md` + the
> per-tenant sub-processor list, all sub-processors touching tenant
> data are disclosed at onboarding + on change. Sub-processor list is
> reviewed quarterly per Section 4.2 of that framework. American
> Security Drone Act of 2023 / NDAA Section 1709 controls applied to
> the drone-hardware category; sanctions screening per
> `compliance/jurisdictions/us_federal.md`.

### 4.6 CIP-014 — Physical Security of Critical Substations

> **Q**: Does the platform handle imagery from CIP-014-listed Critical
> Substations differently?
>
> **A**: The platform treats CIP-014-listed substation imagery as
> defaulting to CEII classification absent explicit utility
> declaration to the contrary. Operator IT lead enforces this default
> at mission-spec authoring time. The utility's CIP-014 compliance
> team authorizes any deviation in writing per the DPA addendum.

---

## 5. Per-tenant DPA addendum — NERC CIP fields

The base `compliance/agreements/data_processing_addendum_template.md`
covers general data-protection terms. The NERC CIP addendum extends it
with:

| Field | Type | Notes |
|---|---|---|
| `substations_in_scope` | List of substation IDs + their BES categorization (Low/Medium/High Impact per CIP-002-5.1a) | Utility provides; platform records; mission specs must reference one of these IDs |
| `default_classification_per_substation` | Per-substation default (`public` / `BCSI` / `CEII`) | Operator IT lead enforces at mission-spec time; can be overridden per-mission only with utility authorization |
| `cip014_critical_substations` | Subset of `substations_in_scope` flagged as CIP-014-listed | Triggers default CEII classification per §4.6 |
| `bcsi_retention_days` | Retention duration for BCSI artifacts after delivery | Default 90 days; utility may shorten; deletion certificates per `compliance/runbooks/destruction_certificate.md` |
| `ceii_retention_days` | Retention duration for CEII artifacts after delivery | Default 90 days; same deletion certificate path |
| `authorized_platform_operators` | List of platform-operator identities authorized to access utility's BCSI/CEII artifacts | Utility approves; rotation per `access_control_policy.md` §3.6 |
| `incident_notification_contacts` | Utility's NERC CIP compliance contact + utility's incident response coordinator | Two contacts minimum; pager + email |
| `right_to_audit_terms` | Frequency + scope of utility's right to audit platform controls | Default annual; tighter on request |
| `data_residency` | `us_only` / `us_or_canada` / `unrestricted` | Default `us_only` for any utility-tenant declaring NERC CIP scope |
| `egress_destinations_allowlist` | Permitted egress destinations beyond platform default | Pinned to utility's authorized cloud accounts only |

---

## 6. Platform control surfaces

### 6.1 Mission planning (`flight_ops/targets/substation.py`)

- `SubstationMissionSpec.nerc_cip_classification_intent` is REQUIRED at
  spec construction time; default `"unknown"` is rejected at customer-
  delivery time.
- Validated against `{"BCSI", "CEII", "public", "unknown"}` at
  `__post_init__`.
- Recorded in mission audit log per `compliance/frameworks/monitoring_activities.md` §4.

### 6.2 Capture + extraction (`thermography/extract/substation/contract.py`)

- `SubstationExtraction.provenance["nerc_cip_classification"]` is
  populated at extraction time from the mission spec intent.
- `quality.py` flag `nerc_cip_unclassified` fires when classification
  is `"unknown"`.
- Six blocking quality flags include `nerc_cip_unclassified` —
  prevents detection processing.

### 6.3 Detection (`ml/inference/substation/record.py`)

- `SubstationDetection.nerc_cip_classification` propagates from
  extraction provenance.
- Tenant + classification cross-check enforced in
  `ml/inference/substation/detect.py` orchestrator before stamping
  the detection.

### 6.4 Customer delivery (`tnv/substation.py`)

- Cross-checks `[substation].nerc_cip_classification` in `site.toml`
  against `extraction.provenance["nerc_cip_classification"]`;
  mismatch raises hard.
- Publishability gate: any record whose classification is NOT exactly
  `"public"` blocks customer delivery — `BCSI`, `CEII`, AND `unknown`
  all route to `deliverable_unpublishable/` per the gate's
  `nerc_cip_blocks_publish` reason code.
- Stricter than methane / solar gates; documented in the module
  docstring.

---

## 7. Audit trail availability

The platform provides utility's NERC CIP audit team with:

| Artifact | Source | Audit retention |
|---|---|---|
| Per-mission audit log | `flight_ops/` + `tnv/audit_log.py` | Per DPA; default 7 years |
| Per-extraction provenance (camera + calibration + tenant + classification) | `SubstationExtraction.provenance` | Same |
| Per-detection model version + classification | `SubstationDetection` | Same |
| Per-delivery publishability decision + reasons | `tnv/substation.py` summary JSON | Same |
| Access logs (who accessed which artifact when) | Per `access_control_policy.md` §5 | Same |
| Egress logs (where artifacts left the platform) | Per `data_leakage_prevention.md` §2.3 | Same |
| Incident timeline (if any) | Per `incident_response.md` | Indefinite |

All artifacts exported on request via the per-tenant audit-trail
export procedure (forward work — operator-IT-lead-managed currently;
future tooling at `tnv/audit_export.py` per Priority 5 of ADR-0025
geo-pipeline + Priority 6 review UI bundle).

---

## 8. Incident response coordination

NERC CIP CIP-008-6 requires utilities to report Reportable Cyber
Security Incidents to E-ISAC + ICS-CERT. The platform's role:

1. **Detection**: per `compliance/runbooks/incident_response.md` §B,
   the platform's monitoring (per `monitoring_activities.md` §4)
   detects anomalies in tenant-data access patterns.
2. **Initial notification**: per §4.4 of this playbook, 1-4-24 hour
   notification windows.
3. **Investigation cooperation**: platform provides incident timeline
   + audit log excerpts on request.
4. **Forensic preservation**: per `data_processing_addendum_template.md`
   §12, artifacts pertaining to an incident are preserved beyond
   normal retention until utility's investigation closes.
5. **Lessons-learned coordination**: post-incident review per
   `incident_response.md` §E.

---

## 9. Data residency

Default for any utility-tenant declaring NERC CIP scope: **US-only**
processing + storage. Per-tenant DPA may relax (e.g., `us_or_canada`
for Canadian utilities under NERC's Canadian jurisdiction) but the
platform's default protects the utility's typical posture.

Implementation: per `cloud_service_governance.md` §3, the platform's
US-only deployment uses cloud sub-processors with documented US
data-residency commitments. Egress destinations outside US default
denied per `data_leakage_prevention.md` §2.2.

---

## 10. Right-to-audit

Utility-tenants retain right-to-audit platform controls per:

- **Frequency**: annual minimum per DPA; tighter on request.
- **Scope**: access controls (CIP-005 + CIP-006); incident response
  (CIP-008); information protection (CIP-011); supply chain (CIP-013).
- **Mechanism**: utility's auditor (in-house or third-party) receives
  read-only access to relevant artifacts + can interview operator IT
  lead + compliance agent (the latter being the Claude Code agent;
  documented per `compliance/agreements/data_processing_addendum_template.md`
  §15 — operator IT lead is the human point-of-contact).
- **Findings**: platform commits to remediation timelines per
  `independent_security_review_roadmap.md` §6.

---

## 11. Review cadence + supersession

- **Annual review**: full playbook walked through against current NERC
  CIP standards version + platform control-surface inventory.
- **Triggered review**: NERC CIP standards version bump (CIP-002-5.1a
  → CIP-002-6 etc.); new control surface added (e.g., when
  `flight_ops/targets/substation.py` candidate-stage advancement adds
  new mission features); new tenant onboarding raises novel question;
  right-to-audit finding requires posture change.
- **Supersession**: a future v2.0 of this playbook supersedes v1.0;
  the v1.0 file is preserved as historical record under
  `compliance/frameworks/archive/`.

---

## Cross-references

- ADR-0013: substation Stage 2 framework. Establishes the NERC CIP
  classification gate at the ML head layer.
- ADR-0017: substation Stage 2 selection (deferred). Documents that
  active selection-layer work for substation is operator-side; this
  playbook is the operator-side onboarding artifact.
- ADR-0025: platform-focus strategic pivot. Names this playbook as
  Priority 2 of the reallocated capacity targets.
- ADR-0026: flight-ops module scaffold. Introduces the
  `nerc_cip_classification_intent` field at mission-spec time.
- ADR-0027: this playbook's adoption ADR. Records the strategic
  decisions encoded above.
- `compliance/frameworks/intellectual_property.md` §4.2: training-data
  IP rows; new utility-tenant adds row at onboarding.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT
  lead onboarding flow; runs in parallel with this playbook for the
  substation domain.
- `compliance/agreements/data_processing_addendum_template.md`:
  per-tenant DPA template; this playbook's Section 5 extends it.
- `compliance/runbooks/incident_response.md`: 1-4-24 hour notification
  windows; this playbook's §4.4 references.
- `flight_ops/targets/substation.py`: `SubstationMissionSpec.nerc_cip_classification_intent`
  field.
- `thermography/extract/substation/contract.py`:
  `SubstationExtraction.provenance["nerc_cip_classification"]` field.
- `ml/inference/substation/record.py`:
  `SubstationDetection.nerc_cip_classification` field.
- `tnv/substation.py`: publishability gate enforcement.
