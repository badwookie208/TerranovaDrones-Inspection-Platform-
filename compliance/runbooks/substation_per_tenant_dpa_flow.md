# Substation Per-Tenant DPA Flow Runbook — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-06-26 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.2 — Operator IT lead; per-deployment instance at compliance/runbooks/itlead_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | ADR-0025 §"Reallocated capacity targets" Priority 4 (substation Cand 6 per-tenant DPA flow). Third compliance-framework-layer commit post-strategic-pivot; companion to the NERC CIP customer playbook (ADR-0027) at the runbook layer. The playbook tells utility-tenants WHAT the platform commits to; this runbook tells the operator IT lead HOW to execute the per-tenant DPA negotiation + signing + activation flow step-by-step. |
| Companion artefacts | `compliance/frameworks/nerc_cip_customer_playbook.md` (the customer-facing framework this runbook executes; ADR-0027); `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` (solar analog at the framework layer; ADR-0028); `compliance/frameworks/supplier_relationships.md` §4.1 (operator IT lead onboarding flow); `compliance/agreements/data_processing_addendum_template.md` (base DPA template that this runbook extends per the NERC CIP playbook §5 addendum); `compliance/agreements/sub_processor_list_template.md` (per-tenant sub-processor list); `docs/adr/ADR-0013-substation-component-classifier-stage-2.md` (substation Stage 2 framework; Cand 6 per-tenant path); `docs/adr/ADR-0017-substation-component-classifier-stage-2-selection.md` (deferred selection; Cand 6 noted as Priority 4 escalation); `docs/adr/ADR-0025-platform-focus-solar-substation.md` (strategic pivot landing this runbook); `docs/adr/ADR-0027-nerc-cip-customer-playbook.md` (the playbook this runbook executes); `docs/adr/ADR-0029-substation-per-tenant-dpa-flow.md` (this runbook's adoption ADR). |
| Review cadence | Annual minimum; after each utility-tenant DPA execution (incorporate lessons learned); after NERC CIP standards version bump; after any material change to the NERC CIP customer playbook (ADR-0027). |
| Standards referenced | NERC CIP-002-5.1a (BES Cyber System Categorization); CIP-011-3 (Information Protection — BCSI handling); CIP-013-2 (Supply Chain Risk Management); FERC Order No. 887 (incident reporting); same standards referenced in the NERC CIP customer playbook. |

## 1. Header

### 1.1 Purpose

This runbook is the operator-IT-lead-facing procedure for executing the
per-tenant Data Processing Addendum (DPA) flow with a utility-tenant
engaging the platform for substation inspections. It is the
PROCEDURAL counterpart to the NERC CIP customer playbook (ADR-0027) —
the playbook documents WHAT the platform commits to; this runbook
documents HOW the operator IT lead executes those commitments at
per-tenant onboarding time.

### 1.2 Scope

- Utility-tenant counterparties engaging the platform for substation
  drone inspection (any voltage class; NERC CIP-applicable OR not).
- Per-tenant DPA execution from first contact through signed
  agreement to platform activation.
- NERC CIP-specific addendum negotiation per the playbook §5 fields.
- Cand 6 per-tenant operator-collected data flow per ADR-0013 +
  ADR-0017 — specifically, the negotiation of whether tenant data
  contributes to general model improvement (shared-model pattern) or
  is restricted to per-tenant fine-tuning only (siloed-model pattern).

### 1.3 Audience

- **Operator IT lead** — primary executor; owns the DPA flow.
- **Operator legal** — drafts + reviews per-tenant DPA addendum.
- **Operator sales engineering** — initial customer contact + technical
  scoping.
- **Compliance agent** — provides canonical answers to questionnaire
  items; reviews DPA addendum for posture-consistency with the NERC
  CIP customer playbook.

### 1.4 Out of scope

- Solar Cand 6 onboarding flow — covered separately by the solar
  per-tenant onboarding playbook (ADR-0028); a procedural runbook
  for solar Cand 6 DPA flow is forward work (not in this commit).
- Methane + agriculture per-tenant flows — both domains in stewardship
  per ADR-0025; no active customer engagement.
- Sub-processor list maintenance — covered by
  `compliance/agreements/sub_processor_list_template.md` per the
  supplier-relationships framework.

## 2. Prerequisites

Before initiating the flow below, confirm:

| # | Prerequisite | Verification |
|---|---|---|
| 1 | Utility-tenant counterparty identified | Email + counsel + procurement contact in hand |
| 2 | NDA executed (mutual or one-way per tenant preference) | Signed NDA on file per `compliance/agreements/mutual_nda_template.md` |
| 3 | NERC CIP customer playbook delivered to utility's security team | Email confirmation + acknowledgment receipt |
| 4 | CAIQ v4 response delivered (canonical from `compliance/questionnaires/caiq_v4_response_template.md`) | Same |
| 5 | Utility's NERC CIP compliance team identified (BES Cyber System owner) | Name + email + phone in hand |
| 6 | Utility's procurement / vendor management team identified | Same |
| 7 | Utility's legal counsel identified (privacy / data agreements scope) | Same |
| 8 | Platform supplier-relationships register entry drafted for utility | Per `compliance/audit/supplier_register.md` |

If any prerequisite fails, halt the flow + complete the prerequisite
before proceeding.

## 3. The DPA Flow

Nine steps from prerequisite-complete to first authorized mission upload.

### Step 1 — Utility's CIP-002 declaration request (operator IT lead)

**Action**: send a structured request to the utility's NERC CIP
compliance team asking them to declare, for each in-scope substation:

1. The BES Cyber System categorization per CIP-002-5.1a (Low / Medium
   / High Impact, or "not BES-applicable").
2. Whether the substation appears on the utility's CIP-014-listed
   Critical Substation list.
3. The expected default classification for inspection imagery captured
   at this substation (`public` / `BCSI` / `CEII`).

**Artifact produced**: utility's signed CIP-002 declaration table
(fields per the NERC CIP playbook §5 `substations_in_scope` field).

**SLA**: utility-side response typically 2-4 weeks (compliance team
calendar-dependent).

**Decision point**: if ANY substation declared `BCSI` or `CEII`, the
NERC CIP overlay applies + tightens subsequent steps (specifically
Step 6 + Step 7).

### Step 2 — Operator IT lead drafts per-tenant DPA addendum

**Action**: starting from the base
`compliance/agreements/data_processing_addendum_template.md` template,
draft the per-tenant addendum populating the NERC CIP playbook §5
fields:

1. `substations_in_scope` — from Step 1 declaration.
2. `default_classification_per_substation` — from Step 1.
3. `cip014_critical_substations` — from Step 1.
4. `bcsi_retention_days` / `ceii_retention_days` — propose 90 days
   default; defer to utility direction.
5. `authorized_platform_operators` — list specific named operators
   (not generic roles); rotate per `access_control_policy.md` §3.6.
6. `incident_notification_contacts` — pager + email for utility's
   NERC CIP team + utility's incident coordinator.
7. `right_to_audit_terms` — propose annual default; flag if utility
   requests semi-annual or quarterly.
8. `data_residency` — propose `us_only` default for NERC-CIP-applicable
   substations; defer to utility direction otherwise.
9. `egress_destinations_allowlist` — propose pinning to utility's
   authorized cloud accounts only.

**Cand-6-specific addendum** (extends the playbook §5 fields with a
SHARED-vs-SILOED model decision):

10. `cand6_data_use_pattern` — `shared_model` (utility consents to
    per-mission imagery flowing into general model improvement) OR
    `siloed_model` (per-mission imagery restricted to this utility's
    fine-tune only) OR `no_training_use` (per-mission imagery
    deliverable-only; never enters training). **Default proposal**:
    `siloed_model` for utilities with ANY BCSI/CEII substation;
    `shared_model` only for fully-public-classified portfolios.

**Artifact produced**: draft DPA addendum.

**SLA**: 1-2 weeks operator-side; gated on Step 1 completion.

### Step 3 — Compliance agent posture-consistency review

**Action**: compliance agent (this `compliance` Claude Code persona)
reviews the draft addendum against the NERC CIP customer playbook
posture commitments. Specifically verifies:

| Check | Source |
|---|---|
| Incident notification timelines ≥ playbook §4.4 (1h BCSI / 4h CEII / 24h other) | NERC CIP playbook §4.4 |
| Retention defaults are within playbook §5 ranges | Playbook §5 |
| Right-to-audit frequency ≥ annual | Playbook §10 |
| Data residency = `us_only` for NERC-CIP-applicable substations | Playbook §9 |
| `cand6_data_use_pattern` aligns with utility's BCSI/CEII declarations (no `shared_model` for BCSI/CEII-classified portfolios) | This runbook §3 Step 2 default proposal |
| Sub-processor list current per supplier-relationships §4.1 | `compliance/audit/supplier_register.md` |

**Decision point**: if ANY check fails, the addendum is returned to
the operator IT lead with specific remediation items. Re-review after
remediation.

**Artifact produced**: compliance-reviewed addendum + posture-
consistency checklist.

### Step 4 — Operator legal review

**Action**: operator legal reviews the addendum for: legal
enforceability, jurisdiction-specific compliance (per
`compliance/jurisdictions/us_federal.md` + per-state if applicable),
liability + indemnification language alignment with platform
defaults.

**Artifact produced**: legal-reviewed addendum (red-line + sign-off).

**SLA**: 1-2 weeks operator-side.

### Step 5 — Utility-side negotiation

**Action**: send the addendum to utility's counsel + NERC CIP
compliance team for review. Expect red-line revisions touching:

- **Tightening of notification windows** (e.g., utility requests 30
  minutes for BCSI vs platform's 1-hour default — platform may
  accommodate up to 30 minutes within the operator-IT-lead's pager
  SLA; below 30 minutes requires escalation to platform owner).
- **Retention shortening** (utility may request 30 or 60 days vs
  platform's 90-day default — accommodate).
- **Right-to-audit tightening** (utility may request semi-annual or
  quarterly for high-impact BES — accommodate).
- **Sub-processor list constraints** (utility may pin to specific
  cloud regions or veto specific sub-processors — accommodate per
  `compliance/frameworks/supplier_relationships.md` §4.4 swap
  procedure).
- **Cand 6 data use** (utility may downgrade `siloed_model` to
  `no_training_use` — accommodate; tightens platform restriction).

**SLA**: utility-side typically 4-8 weeks; multiple iteration rounds
common.

**Decision point**: if utility requests below-platform-default
notification windows OR requests novel sub-processor restrictions OR
requests `shared_model` for a BCSI/CEII-declared portfolio (which
the platform refuses per Step 2 default), escalate to platform owner.

**Artifact produced**: final negotiated addendum, ready for signature.

### Step 6 — Per-mission `nerc_cip_classification_intent` defaults configured

**Action**: based on the per-substation classifications from Step 1
+ the agreed `default_classification_per_substation` in the executed
addendum, configure the platform's mission-spec defaults so that
when the utility's authorized operator authors a mission spec for a
given substation, the `nerc_cip_classification_intent` field is
pre-populated with the substation's default. Override permitted only
with utility authorization per the addendum.

**Implementation**: at scaffold tier, this is operator-IT-lead-managed
configuration (manual mission-spec authoring). Future tooling (per
ADR-0025 forward priorities) will codify this as a per-tenant
mission-spec template.

**Artifact produced**: per-substation default classification table
checked into the per-tenant onboarding workspace.

### Step 7 — Signatures + execution

**Action**: collect signatures in this order:

1. Operator legal
2. Platform owner
3. Utility counsel
4. Utility's NERC CIP compliance team lead
5. (If BCSI/CEII substations in scope) utility's CISO or equivalent

**Artifact produced**: fully-executed DPA + addendum + signature
ledger.

**SLA**: 1-2 weeks once all parties aligned.

### Step 8 — Platform activation

**Action**: operator IT lead activates the utility-tenant in the
platform:

1. Create tenant_id per `compliance/frameworks/access_control_policy.md` §3.6.
2. Configure per-tenant `default_classification_per_substation` map
   (from Step 6).
3. Configure per-tenant `cand6_data_use_pattern` (from Step 2 + Step 5).
4. Add to supplier register per `compliance/audit/supplier_register.md`.
5. Add to per-tenant sub-processor list per
   `compliance/agreements/sub_processor_list_template.md`.
6. Add IP framework §4.2 row per
   `compliance/frameworks/intellectual_property.md` if Cand 6 data
   contributes to training (i.e., `cand6_data_use_pattern` ∈
   {`shared_model`, `siloed_model`}; not for `no_training_use`).
7. Add to incident-response coordination directory per
   `compliance/runbooks/incident_response.md` §C.

**Artifact produced**: activated tenant; first mission upload
authorized.

**SLA**: 1-3 business days.

### Step 9 — Acceptance verification

**Action**: utility's authorized representative authors a first
mission spec (typically a single-bay no-customer-impact "shakeout"
mission); operator executes; platform produces detection + summary;
utility's security team reviews the audit trail.

**Artifact produced**: signed acceptance memo confirming the platform
operates per the agreed DPA.

**SLA**: 1-2 weeks.

## 4. Per-step approvals + artifact summary

| Step | Operator IT Lead | Operator Legal | Platform Owner | Compliance Agent | Utility Counsel | Utility CIP Compliance | Utility CISO |
|---|---|---|---|---|---|---|---|
| 1 (CIP-002 declaration) | initiates | — | — | — | — | DECIDES | — |
| 2 (draft addendum) | DRAFTS | — | — | — | — | — | — |
| 3 (posture review) | — | — | — | REVIEWS | — | — | — |
| 4 (operator legal) | — | REVIEWS | — | — | — | — | — |
| 5 (utility negotiation) | NEGOTIATES | supports | escalation-only | supports | NEGOTIATES | NEGOTIATES | involved-on-BCSI/CEII |
| 6 (defaults config) | CONFIGURES | — | — | — | — | informs | — |
| 7 (signatures) | facilitates | SIGNS | SIGNS | — | SIGNS | SIGNS | SIGNS-on-BCSI/CEII |
| 8 (activation) | EXECUTES | — | informs | informs | — | — | — |
| 9 (acceptance) | facilitates | — | — | informs | informs | SIGNS | — |

## 5. Edge cases + variations

### 5.1 Utility has no NERC CIP-applicable substations

Step 1 returns "not BES-applicable" for all substations. The NERC CIP
overlay does NOT apply; the DPA addendum's NERC CIP fields can default
to `public` classifications; the runbook's stricter checks (Step 3's
`shared_model` refusal for BCSI/CEII) don't apply. The base DPA
template plus a lighter addendum (CIP-008 incident windows, but no
BCSI/CEII handling) suffices.

### 5.2 Utility is a transmission system operator (ISO/RTO)

ISOs (PJM, MISO, ERCOT, CAISO, NYISO, ISO-NE, SPP) have additional
NERC CIP overlay because they coordinate BES operations across many
underlying utilities. Step 1 declaration must cover BOTH the ISO's
own substations AND any participating-utility substations the
inspection touches; multi-party DPA structure may be required.
Escalate to platform owner if ISO-level engagement detected.

### 5.3 Utility requests platform's NERC CIP attestation

The platform DOES NOT provide NERC CIP attestations to utilities per
the NERC CIP customer playbook (ADR-0027) Preamble. Honest scope
discipline. If the utility insists, the operator IT lead provides:
(a) the platform's controls + evidence packages supporting their
attestation, (b) introductions to independent assessors via
`compliance/frameworks/independent_security_review_roadmap.md` §4.
The utility provides the attestation to NERC themselves.

### 5.4 Utility requests platform integration with their existing security tooling

E.g., their SIEM, their identity provider (SAML/OIDC SSO), their
egress-monitoring fabric. Accommodate per
`compliance/frameworks/monitoring_activities.md` §4 (audit log
destinations) + `compliance/frameworks/access_control_policy.md` §3.4
(per-tenant SSO).

### 5.5 Utility-tenant changes its NERC CIP categorization mid-engagement

Triggers a DPA addendum revision: re-execute Steps 1-7 for the
revised classification. Common when FERC orders or NERC RoP changes
push substations across the Low/Medium/High Impact boundaries.

## 6. Post-execution: platform behavior changes

Once Step 8 (activation) completes, the platform's behavior changes
for this utility-tenant:

| Surface | Change |
|---|---|
| Mission spec authoring | `flight_ops/targets/substation.py::SubstationMissionSpec` now accepts the utility's tenant_id; default `nerc_cip_classification_intent` pre-populated from per-substation map |
| Extraction | `SubstationExtraction.provenance` includes utility-tenant data residency tag |
| Detection | `SubstationDetection.tenant_id` propagation enforced (existing behavior; now exercised) |
| Publishability gate | `tnv/substation.py` cross-checks against per-tenant default-classification map (Step 6 config) |
| Audit trail | Per-tenant audit log destination per utility's specified target (Step 5 negotiation) |
| Training (Cand 6) | Per `cand6_data_use_pattern`: data flows into general model improvement (`shared_model`), per-tenant fine-tuning only (`siloed_model`), or never enters training (`no_training_use`) |

## 7. Audit trail

The DPA flow itself is auditable. The operator IT lead maintains:

- Per-utility-tenant DPA execution log (Step-by-step timestamps + artifact references)
- Signature ledger with full signatory list
- Compliance posture-consistency checklist results (Step 3)
- Utility-side negotiation history (Step 5 red-line iterations)
- Activation event in platform audit log per `monitoring_activities.md` §4

Retention: indefinite (commercial agreements + regulatory record).

## 8. Review cadence + supersession

- **Annual review**: full runbook walked through against current NERC
  CIP customer playbook posture + current supplier-relationships
  framework + current incident-response runbook.
- **Per-engagement review**: lessons-learned memo after each utility-
  tenant DPA execution; feeds runbook v2.0+ refinements.
- **Triggered review**: NERC CIP standards version bump; FERC Order
  affecting BCSI/CEII handling; new operator-IT-lead succession.
- **Supersession**: a future v2.0 of this runbook supersedes v1.0;
  v1.0 preserved under `compliance/runbooks/archive/`.

### Forward refinements (not in v1.0)

1. **Per-tenant mission-spec template tooling** so `default_classification_per_substation` map (Step 6) is enforced automatically by the platform, not via operator-IT-lead-managed configuration.
2. **Multi-party DPA structure documentation** for ISO/RTO engagements (Step 5.2 edge case).
3. **Cand 6 training-data audit trail** showing which utility-tenant's data contributed to which model-version bump (per the `cand6_data_use_pattern`); requires backend instrumentation per `ml/training/<domain>/` provenance refactor.
4. **Solar Cand 6 DPA flow runbook** — solar analog of this runbook; forward work referenced in §1.4.

## Cross-references

- ADR-0013: substation Stage 2 framework. Cand 6 per-tenant path is what this runbook operationalizes.
- ADR-0017: substation Stage 2 selection (deferred). Cand 6 noted as Priority 4 escalation; this runbook is the operationalization of that escalation.
- ADR-0025: platform-focus strategic pivot. Names this runbook as Priority 4.
- ADR-0027: NERC CIP customer playbook. The customer-facing framework this runbook executes.
- ADR-0028: solar per-tenant onboarding playbook. Companion at the framework layer; solar analog runbook is forward work.
- ADR-0029: this runbook's adoption ADR.
- `compliance/frameworks/nerc_cip_customer_playbook.md` §5: the 10 NERC CIP DPA fields this runbook's Step 2 + Step 5 negotiate.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT lead onboarding flow (parallel to this runbook).
- `compliance/agreements/data_processing_addendum_template.md`: base DPA template.
- `compliance/agreements/sub_processor_list_template.md`: per-tenant sub-processor list.
- `compliance/audit/supplier_register.md`: where the utility-tenant lands at Step 8.
- `compliance/runbooks/incident_response.md`: incident coordination directory updated at Step 8.
- `compliance/frameworks/intellectual_property.md` §4.2: IP framework row added at Step 8 if Cand 6 data contributes to training.
