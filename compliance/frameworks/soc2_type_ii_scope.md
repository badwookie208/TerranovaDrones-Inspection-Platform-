# SOC 2 Type II — scoping document

Audit date: 2026-05-22
Owner: `compliance` agent
Status: **SCOPING DOCUMENT ONLY**. The platform does **not** have a
SOC 2 Type II audit in hand. This document defines what an audit would
cover if one were commissioned. It is a sales-engineering artifact:
something a customer's procurement or security team can review to
understand the audit boundary the platform would propose.

Anywhere a customer questionnaire asks "do you have a SOC 2 Type II
report?", the honest answer is **NO**, with a pointer to this scoping
document.

## Standard reference

Mapping below is against the **AICPA Trust Services Criteria 2017**
with the **2022 Points of Focus** revision. Reports under this version
remain valid through subsequent revisions per AICPA transition guidance.

## Trust Service Criteria (TSC) in scope

| TSC | In scope? | Justification |
|---|---|---|
| **Security (Common Criteria, CC1-CC9)** | Yes | Baseline TSC; required for any SOC 2 report. The platform's tenant-isolation contract, model-version stage gate, and audit-log specification all map under CC. |
| **Availability (A1)** | Yes | Customer-facing deliverables (`analysis/*_summary.json` + model cards) must be reproducible on demand for the warranty / regulatory horizons in `compliance/audit_log_retention.md` (5-30 years depending on domain). Availability of the **artifact** is in scope; availability of a live service is not (the platform is not a live service). |
| **Confidentiality (C1)** | Yes | The platform handles NERC CIP BCSI (substation) and `farmer_confidential` (agriculture). Confidentiality is the centre-of-mass control family. |
| **Processing Integrity (PI1)** | Yes (for the four ML detection domains) | EPA OOOOb third-party notifier requirements (40 CFR 60.5371b(b)(2)) require a defensible processing chain with uncertainty bounds. The platform's `model_version` + `extraction_provenance` + `raw_sha256` chain is the processing-integrity evidence. NETA / IEC severity assignments under the substation and solar domains are also PI-anchored. |
| **Privacy (P1-P8)** | Yes (for agriculture and substation only) | Agriculture: `farmer_confidential` data under AFBF Farm Data Principles and CIPSEA-analogue platform controls. Substation: BCSI imagery may incidentally contain operator-workforce PII (badges, faces) — privacy is in scope for the platform's blurring / classification controls. Privacy is **out of scope** for the methane and solar domains (no PII produced). |

## System scope (what the audit would cover)

**In scope** (the boundary of the platform):

- `tnv/` — the cross-domain ingest, validate, classify, detect,
  analyse, dashboard, and per-domain `methane.py` / `substation.py` /
  `agriculture.py` / `detect.py` modules.
- `ml/inference/<domain>/` — the four domain inference scaffolds and
  their `_version.py` registries.
- `ml/training/<domain>/` — the training scripts (synthetic-data only;
  no customer data).
- `ml/cards/<domain>/` — the model cards (the regulatory citation
  evidence base).
- `thermography/` — radiometric extraction, calibration, severity
  classification per NETA / IEC / ISO 18434-1.
- `frontend/` — the review UI and `review_data.py` (atomic-write
  review-state sidecar).
- `geo/` — geospatial pipelines per domain.
- `compliance/` — this directory (jurisdictions, agreements,
  questionnaires, frameworks, audit-log retention).
- `tests/test_invariants.py` — the regression-suite evidence.
- `scripts/generate_*_synthetic_dataset.py` — the synthetic-data
  generators (only test data on disk).

**Out of scope**:

- The operator's underlying Windows laptop OS — the operator IT
  department's responsibility (covered by the operator's own SOC 2
  or equivalent if applicable).
- DJI Terra / FLIR Tools / Pix4D — third-party vendor SDK boundary;
  vendor's own attestations apply.
- The customer's chosen storage destination (S3 bucket / customer
  portal / email tenant) — operator-chosen, operator-attested.
- Any cloud infrastructure — the platform runs locally on the
  operator's laptop today.

## Common Criteria mapping (CC1-CC9)

| TSC ref | Criterion (paraphrased) | Platform-internal anchor | Evidence file path |
|---|---|---|---|
| CC1 | Control environment | Working agreements in `CLAUDE.md`; per-agent personas in `.claude/agents/` set the role boundaries. | `CLAUDE.md`, `.claude/agents/*` |
| CC2 | Communication and information | This document + `compliance/jurisdictions/us_federal.md` + per-domain model cards in `ml/cards/<domain>/`. | `compliance/`, `ml/cards/` |
| CC3 | Risk assessment | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` is the latest documented risk assessment; per-domain TODO punch list (`tnv/methane_punchlist.py`, `tnv/substation_punchlist.py`, `tnv/agriculture_punchlist.py`, `tnv/punchlist.py`) tracks open risk items. | `docs/compliance/`, `tnv/*_punchlist.py` |
| CC4 | Monitoring activities | `tests/test_invariants.py` runs the regression suite; the `reviewer` agent re-runs at PR. **Audit-log continuous monitoring**: 21 structured event types written to `<site_dir>/analysis/audit_log.jsonl`. **Operator-side monitoring framework** at `compliance/frameworks/monitoring_activities.md` (v1.0, 2026-05-23) documents 21-row routing matrix + ingestion procedure + 7-row acceptable monitoring-tool inventory + 6-rule alert-rule starter library + cadence. Closes ISO/IEC 27001:2022 A.8.16 from Gap to Implemented (basic). **Honest gap**: platform does not bundle a SIEM; operator IT team owns the SIEM choice + ingestion + alerting per the framework's Section 7.1 honest-scope statement. | `tests/test_invariants.py`, `tnv/audit_log.py`, `compliance/frameworks/monitoring_activities.md` |
| CC5 | Control activities | Per-domain publishability gate (`_is_publishable_model_version`) refuses non-`-prod`; model-version stage progression (`scaffold -> candidate -> shadow -> prod`); tenant-isolation in every record. | `tnv/<domain>.py`, `ml/inference/<domain>/_version.py` |
| CC6 | Logical and physical access | Logical: tenant isolation contract (working agreement #2); pytest parametrised isolation rejection across all four domains. Physical: operator's laptop, **operator-dependent**. | `tests/test_invariants.py`, operator-dependent |
| CC7 | System operations | Audit-log specification in `compliance/audit_log_retention.md`; HMAC-signed append-only entries; daily WORM snapshot specification. **Honest gap**: durable audit-log store is operator-dependent (the spec exists; the operator must stand up Postgres + S3 Object Lock). | `compliance/audit_log_retention.md` |
| CC8 | Change management | `compliance/runbooks/change_management_procedure.md` (v1.0, 2026-05-23) — the platform's authored change-management procedure. Twelve change categories with audit anchors; four-tier risk classification rubric; 13-step standard change workflow; approval matrix; per-category execution detail; rollback procedures. One new audit event `change.merged` registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES` (20 → 21). The pre-existing operative path is preserved: git commits + PR review via the `reviewer` agent; model-version stage gate; per-promotion ADRs under `docs/adr/`. **Honest gap (permanent)**: no formal ticketing system (changes are git history + PR descriptions + reviewer-agent verdict references); see "Known gaps" §1. The "basic" verdict is permanent under the single-laptop platform shape unless the platform owner adopts ticketing. | `compliance/runbooks/change_management_procedure.md`, `docs/adr/`, `ml/inference/<domain>/_version.py`, `tnv/audit_log.py` |
| CC9 | Risk mitigation | Compliance hard rules (no automated regulator submission; PII blurring required; tenant agreements on file for BCSI); `unpublishable_reasons` carries detection-time risk signals into review. | `compliance/`, `tnv/<domain>.py` |

## Additional TSC mapping

| TSC ref | Criterion (paraphrased) | Platform-internal anchor |
|---|---|---|
| A1.2 | Environmental protections (availability) | Synthetic-data generators reproduce inputs; model cards retain training-data manifests for warranty horizon. |
| C1.1 | Confidentiality during retention | `nerc_cip_classification` enum + `data_classification` enum; DPA §5 encryption-at-rest specification. |
| C1.2 | Confidentiality during destruction | DPA §9 destruction certificate; CIP-011-3 R2 alignment. |
| PI1.1-PI1.5 | Inputs / processing / outputs accuracy and completeness | `model_version` recorded with every detection; `raw_sha256` chain in `provenance`; per-domain summary JSONs (`analysis/*_summary.json`) carry the full parameter set; uncertainty bounds on methane detections per EPA OOOOb. |
| P1-P8 | Privacy (notice, choice, collection, use, access, disclosure, quality, monitoring) | Per agriculture: `farmer_confidential` default; AFBF Privacy Principles alignment; DPA §3.3 enumerates the three-value class. Per substation: BCSI default for unclassified; PII blurring hard rule. |

## Sub-service organisations

Today: **no live inference-time cloud sub-service**. Inference runs
locally on the operator's laptop. The platform has no inference-time
dependency on a third-party cloud service. However, **two training-
time cloud sub-services are documented as opt-in, off-by-default**
under the cloud-service governance framework at
`compliance/frameworks/cloud_service_governance.md` (v1.0,
2026-05-22). These become sub-service organisations in scope ONLY if
a per-tenant opt-in is on file AND the corresponding cfg flag is
flipped:

| Sub-service | Vendor | Cfg flag | Default | Current attestation status |
|---|---|---|---|---|
| ML experiment tracking | Weights & Biases Inc. | `use_wandb` (substation / solar / methane) OR `wandb_project` (agriculture) | Off / unset | SOC 2 Type 2 + ISO 27001:2022 + ISO 27017 + ISO 27018 + HIPAA + GDPR + NIST 800-53 publicly stated; issued/expiry dates require operator-side request (see `compliance/audit/cloud_service_vendor_attestations.md` §1.1). No FedRAMP. |
| ML lifecycle / model registry | Databricks Managed MLflow (hosted) OR self-hosted MLflow | `use_mlflow` (substation / solar / methane) OR `mlflow_uri` (agriculture) | Off / unset | Hosted: SOC 2 Type II + ISO 27001 + HIPAA + FedRAMP + PCI-DSS publicly stated but full attestation listing gated behind due-diligence package — operator must obtain from Databricks account team. Self-hosted: operator's IT scope. (See `compliance/audit/cloud_service_vendor_attestations.md` §1.2.) |

Both sub-services are governed by the per-tenant opt-in form at
`compliance/agreements/cloud_service_opt_in_template.md` and emit the
two new audit-log event types `cloud_service.enabled` /
`cloud_service.disabled` registered in `tnv/audit_log.py`
(`KNOWN_EVENT_TYPES` count 17 after the twelfth follow-up).

Other operator-side considerations (not platform-side sub-service
organisations):

- **Cloud storage destination**: operator-chosen; out of scope (the
  operator is the customer-of-record for any S3 / Azure / GCS account).
- **DJI Terra / FLIR Tools / Pix4D**: vendor SDK boundary; the platform
  consumes the artifacts they emit. Vendor SOC 2 status is vendor-
  attested.

## Auditor evidence checklist

If an auditor were commissioned tomorrow, the artifacts they would
pull include:

| Evidence class | Location |
|---|---|
| Per-mission summary JSONs (proof of detection-chain completeness) | `analysis/*_summary.json` per mission directory |
| Model cards (regulatory citation evidence) | `ml/cards/<domain>/*.md` (13 cards across the four domains) |
| Architecture decision records | `docs/adr/ADR-*.md` |
| Pytest run summary (regression evidence) | `tests/test_invariants.py` invocation output |
| Compliance framework documents | the full `compliance/` directory |
| Latest regulatory threshold audit | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` |
| Audit-log retention specification | `compliance/audit_log_retention.md` |
| ISO 27001 control mapping (sister framework) | `compliance/frameworks/iso_27001_control_map.md` |
| Tenant agreements (per-tenant BCSI handling) | `compliance/agreements/<tenant>.yaml` |
| Per-site clearances (CIP-004-7 authorised personnel) | `clearances/<site>.yaml` |
| Model-version registries (proof of stage gates) | `ml/inference/<domain>/_version.py` |
| Synthetic-data generators (proof no real data in tests) | `scripts/generate_*_synthetic_dataset.py` |

## Known gaps before a real audit (honest)

These are the items a SOC 2 auditor would flag as exceptions if the
platform were audited today. Listed honestly so the customer sales
team does not over-promise:

1. **No formal change-management ticketing system.** Formal
   change-management ticketing system not adopted; the documented
   procedure at `compliance/runbooks/change_management_procedure.md`
   (v1.0, 2026-05-23) formalises the git + ADR + reviewer-agent path.
   Closed at the procedure-documentation level; permanently capped at
   "basic" under the no-ticketing-system constraint. The procedure
   documents twelve change categories with audit anchors, a four-tier
   risk classification rubric (Routine / Standard / High-risk /
   Critical-Emergency), the 13-step standard change workflow, an
   approval matrix, per-category execution detail (cross-referencing
   vulnerability-management §3C / cloud-service-governance §4 /
   pen-test roadmap §5 / IR runbook §E.5+§C.6 / access-control policy
   §6.5 break-glass / postmortem template), rollback procedures, and
   an honest scope statement that the "basic" cap is permanent unless
   the platform owner adopts ticketing. One new audit-log event type
   `change.merged` (`KNOWN_EVENT_TYPES` 20 → 21) is the unifying audit
   anchor across the twelve categories; operator-emitted (not auto-
   emitted; future TODO build item: post-commit hook OR CI job). A
   SOC 2 auditor would now see a documented procedure with explicit
   approval matrix and audit-event integration; the procedure-
   documentation level closure does NOT add JIRA / ServiceNow /
   Linear / Asana / GitHub Issues integration, no Change Advisory
   Board (CAB), no release-train cadence, and no automated deployment
   pipeline — those remain permanently out of scope under the
   single-laptop platform shape. Closes ISO/IEC 27001:2013 A.12.1.2
   + A.14.2.2 and ISO/IEC 27001:2022 A.8.32 from **Partial** to
   **Implemented (basic)**.

2. **No formal access-control system beyond per-operator Windows
   laptop auth.** No SSO, no IdP integration, no platform-internal
   user directory, no role-based access tiers, no MFA. The platform
   inherits whatever the operator's Windows laptop / Active Directory
   posture provides. For enterprise customers with mature SOC 2
   programs, this is the single largest gap.

3. **No formal incident-response runbook + no formal Business
   Continuity Plan.** ~~The `unpublishable_reasons`
   + review-state audit trail in `frontend/review_data.py` is the
   primary detection mechanism for **ML-output** incidents (a
   classification flip, a publishability-gate violation, a
   model-version mismatch). Broader cybersecurity incidents (a
   compromised operator laptop, a lost USB drive containing BCSI)
   would route through the operator's IT team's incident-response
   process. The platform-side runbook deliverable (CIP-008-6-aligned
   for substation; OOOOb-aligned for methane) is named in the
   `compliance` agent persona but not yet authored.~~ **CLOSED
   2026-05-22**:
   - The **incident-response runbook** is authored at
     `compliance/runbooks/incident_response.md` (v1.0, 2026-05-22) —
     covers 23 incident scenarios across 5 flight-ops + 4 detection-
     output + 6 data-security + 3 regulatory-inquiry + 5 software/system
     types, with notification matrix and tabletop schedule.
   - The **Business Continuity Plan** (the recovery sibling of the IR
     runbook) is authored at
     `compliance/runbooks/business_continuity_plan.md` (v1.0,
     2026-05-22) — covers six deliverable classes with explicit RTO /
     RPO, laptop-loss / vendor-SDK / network-outage contingencies, and
     a quarterly+annual drill cadence per NIST SP 800-84. This is a
     one-pager scoped to the platform's single-laptop posture, NOT a
     formal ISO/IEC 22301 BCMS (explicit in BCP §8 honest-scope
     statement). Closes ISO/IEC 27001:2022 A.5.30 from Partial to
     Implemented (basic). Customers requesting full BCMS-level
     documentation are pointed to that §8 and asked to escalate to
     per-tenant counsel.

4. **No real monitoring infrastructure.** `tnv/*` logs to stdout; the
   structured audit log at `<site_dir>/analysis/audit_log.jsonl` is
   the platform's continuous monitoring surface (21 documented event
   types as of 2026-05-23). **PARTIALLY CLOSED 2026-05-23**: the
   **Monitoring Activities Operator Capability Framework** is now
   authored at `compliance/frameworks/monitoring_activities.md` (v1.0,
   2026-05-23) — closes ISO/IEC 27001:2022 A.8.16 from **Gap** to
   **Implemented (basic)** (the LAST Gap in the A.8 Technological
   theme; the theme now stands at zero Gap and zero Partial). The
   framework documents the operator-side monitoring posture: 21-row
   event-class severity + routing matrix (one row per
   `KNOWN_EVENT_TYPES` member); operator-side ingestion procedure
   (file-tailing agent path: Filebeat / Fluent Bit / Vector / Datadog
   Agent / Splunk Universal Forwarder / Microsoft Monitoring Agent /
   Wazuh agent); seven-row acceptable monitoring-tool inventory
   (Splunk / Datadog / Microsoft Sentinel / Elastic Stack / Grafana
   Loki / Wazuh / Sumo Logic with verified compliance attestations);
   six-rule alert-rule starter library (NERC CIP classification
   change / Critical CVE / Rejected detection in deliverable / BCSI
   or CEII via Prohibited channel / Pipeline failure during P1/P2
   window / Cloud sub-service enabled without DPA); operator
   monitoring cadence (real-time / daily / weekly / quarterly /
   annual). **Operator-side monitoring posture documented at
   `compliance/frameworks/monitoring_activities.md` (v1.0,
   2026-05-23); platform emits structured events; operator IT team
   ingests + alerts + retains. Tooling remains operator-IT-team
   scope by design.** A SOC 2 Type II auditor would still see the
   platform does not bundle a SIEM, but the framework now documents
   the operator-side expectations + ingestion procedure + alert
   rules; the gap is "documented operator-side responsibility"
   rather than "no documentation exists". The platform does NOT
   intend to build a platform-internal SIEM (the "advanced" path
   per the framework's §7.1 honest-scope statement is TODO and not
   on the roadmap).

5. **Vulnerability scanning (SCA) — operator-team-staffed; no CI integration
   yet.** Python dependencies are pinned in `requirements.txt`. **PARTIALLY
   CLOSED 2026-05-23**: the **vulnerability-management framework** is now
   authored at `compliance/frameworks/vulnerability_management.md` (v1.0,
   2026-05-23) — closes ISO/IEC 27001:2013 A.12.6.1 and ISO/IEC 27001:2022
   A.8.8 from **Partial** to **Implemented (basic)**. The framework documents:
   a five-tool SCA inventory (pip-audit [recommended default] / osv-scanner /
   GitHub Dependabot / Snyk Open Source / Sonatype Nexus IQ); weekly +
   advisory-triggered cadence; CVSS v4 triage rubric (Critical 48h / High 30d /
   Medium 90d / Low quarterly / N/A suppress); a new `bin/tnv-sca-scan.ps1`
   PowerShell runner invoking `pip-audit==2.10.0` against `requirements.txt`;
   CycloneDX SBOM emission (`-EmitSBOM` flag); suppression spec
   (`.sca/suppressions.yaml`, 90-day expiry); and one new audit-log event type
   `dependency.cve_found` (KNOWN_EVENT_TYPES 19 → 20). A SOC 2 auditor would
   still flag the absence of a CI-integrated automated scan as a gap — the
   platform has no CI today, so SCA runs are operator-team-staffed per the
   weekly cadence. SAST / DAST remain unimplemented.

6. **No external penetration test on file.** The `reviewer` agent
   performs pre-merge security review (A.18.2.1 partial); an
   accredited third-party pentest has not been commissioned.
   **PARTIALLY CLOSED 2026-05-22**: the **independent-security-review
   roadmap** is now authored at
   `compliance/frameworks/independent_security_review_roadmap.md` (v1.0,
   2026-05-22) — closes ISO/IEC 27001:2013 A.18.2.1 and ISO/IEC 27001:2022
   A.5.35 from **Partial** to **Implemented (basic)**. The roadmap
   enumerates six review dimensions (external pen test; third-party code
   review; architecture review; SOC 2 Type II audit; ISO 27001
   certification audit; OT-adjacent pen test), each with a documented
   target frequency + methodology standard + HONEST status. It also
   documents the vendor-selection criteria (six criteria including
   methodology adherence, lead-consultant credential OSCP / SANS, minimum
   $1M professional indemnity, CVSS v4 findings format, reference
   customers in the energy / utility / agriculture footprint), the
   findings-management procedure (P1 / P2 / P3 triage routed through
   IR runbook severity tiers; new `external_review.finding_remediated`
   audit-log event registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES`,
   17 → 18), and the customer-facing artifact-delivery + redaction
   matrix. The roadmap's §7.1 honest scope statement preserves the
   **"documented intent"** posture: 0 / 6 dimensions completed at the
   date the roadmap is authored. **A real third-party pen test has
   NOT been commissioned**; the roadmap is the commitment, not the
   artefact. A SOC 2 Type II auditor would still flag this gap as an
   exception today, but with the roadmap now in place the gap is a
   "documented forward commitment" rather than "no plan exists".
   Closing the gap fully requires commissioning the first external
   engagement; estimated USD 25,000-75,000 per pen-test engagement
   (industry-typical for a Python / ML platform of this scale —
   roadmap §7.3 carries the honest budget estimate).

## Cross-references

- `compliance/frameworks/iso_27001_control_map.md` — the ISO 27001
  sister mapping; many of the same anchors apply.
- `compliance/audit_log_retention.md` — the retention matrix this
  document would point a SOC 2 auditor at for CC7.
- `compliance/agreements/data_processing_addendum_template.md` — the
  contractual anchor for confidentiality (C1) and privacy (P).
- `compliance/questionnaires/caiq_v4_response_template.md` and
  `compliance/questionnaires/sig_lite_response_template.md` — the
  consumer-questionnaire response templates that cite this scoping
  document when asked "do you have a SOC 2 Type II?".
