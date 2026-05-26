# ADR-0029: Substation per-tenant DPA flow — operational runbook adoption

- **Status**: Accepted (operational runbook adoption; third compliance-track commit post-strategic-pivot; closes ADR-0025 Priority 4)
- **Date**: 2026-06-26
- **Domain**: Platform-wide compliance — substation domain primarily. Companion at the runbook layer to ADR-0027 (NERC CIP customer playbook at the framework layer). Together: the playbook tells utility-tenants WHAT; this runbook tells operator IT leads HOW.
- **Decision-makers**: Platform owner; compliance agent (primary; owns the runbook + posture-consistency review at Step 3); operator IT lead (primary executor); operator legal (DPA review at Step 4); reviewer agent (gate-review at activation moments).

## Honest scope statement — read first

**This ADR records the adoption of `compliance/runbooks/substation_per_tenant_dpa_flow.md`** — the third customer-facing operational artifact post-strategic-pivot, completing the substation-domain customer-onboarding artifact set. Together with ADR-0027 + ADR-0028, the platform now has:

- ADR-0027 + NERC CIP customer playbook — utility-tenant facing reference framework
- ADR-0028 + solar per-tenant onboarding playbook — solar-asset-owner facing reference framework
- **ADR-0029 + substation per-tenant DPA flow runbook — operator-IT-lead facing procedural runbook (this ADR)**

**What this ADR does**:

- Records that the runbook exists at `compliance/runbooks/substation_per_tenant_dpa_flow.md`.
- Documents the strategic procedural decisions encoded (9-step flow; SHARED/SILOED/NO-TRAINING Cand 6 data use patterns; compliance agent's posture-consistency review at Step 3; escalation-to-platform-owner triggers).
- Records that the runbook is operationally PROCEDURAL — it's the step-by-step companion to the NERC CIP customer playbook (which is REFERENCE).
- Names follow-on refinements (per-tenant mission-spec template tooling; multi-party DPA structure; Cand 6 training-data audit trail; solar Cand 6 DPA flow runbook) as forward work.

**What this ADR does NOT do**:

- Does NOT establish a new technical control. All controls referenced ALREADY EXIST per ADR-0013 + ADR-0017 + ADR-0026 + ADR-0027.
- Does NOT make per-tenant commitments — each utility-tenant DPA execution carries its own negotiated terms.
- Does NOT advance ADR-0017's deferred selection status — the runbook operationalizes the Cand 6 path that ADR-0017 §"Recommended escalation paths" Priority 4 named.
- Does NOT alter `_version.py` or any code. The runbook is documentation + procedure.

## Context

### What the runbook consolidates

Pre-existing procedural touchpoints that were scattered across the platform's compliance + ADR landscape:

| Touchpoint | Artifact | Established |
|---|---|---|
| Base DPA template | `compliance/agreements/data_processing_addendum_template.md` | 7th audit follow-up (2026-05-22) |
| NERC CIP-specific DPA fields (10 fields) | NERC CIP customer playbook §5 | 2026-06-24 (ADR-0027) |
| Operator IT lead onboarding | `compliance/frameworks/supplier_relationships.md` §4.1 | 22nd audit follow-up (2026-05-23) |
| Sub-processor list template | `compliance/agreements/sub_processor_list_template.md` | Same |
| Supplier register | `compliance/audit/supplier_register.md` | Same |
| Cand 6 escalation path (substation Stage 2) | ADR-0017 Priority 4 | 2026-06-16 |
| `SubstationMissionSpec.nerc_cip_classification_intent` field | `flight_ops/targets/substation.py` | 2026-06-22 (ADR-0026 forward work) |
| `tnv/substation.py` per-tenant cross-check | Substation Stage 1 scaffold work | ADR-0007 era |
| Incident response coordination | `compliance/runbooks/incident_response.md` | 2nd audit follow-up (2026-05-22) |

Before this commit, an operator IT lead engaging a new utility-tenant
would have had to:

1. Read the NERC CIP customer playbook (ADR-0027) to understand what
   to commit to.
2. Find the base DPA template independently.
3. Reconstruct the 9-step negotiation order from scratch.
4. Re-derive the SHARED/SILOED Cand 6 decision discipline per engagement.
5. Manually coordinate sign-offs from 5-7 parties.
6. Configure the platform's per-tenant defaults by reading multiple
   ADRs + framework docs.

After this commit, the same engagement follows a single citable runbook
that internally links to the underlying artifacts.

### Structural contrast: playbook vs runbook

| Dimension | NERC CIP playbook (ADR-0027) | This DPA flow runbook (ADR-0029) |
|---|---|---|
| Document type | Reference framework | Procedural runbook |
| Reader | Utility-tenant security + counsel team | Operator IT lead + operator legal + compliance agent |
| Cadence | Read once per question; referenced repeatedly | Read step-by-step per per-tenant engagement |
| Update trigger | NERC CIP standards version bump | Each utility-tenant DPA execution (lessons learned) |
| Length | 11 sections; 407 lines | 8 sections + 9-step flow; 380+ lines |
| Voice | "The platform commits to..." | "Operator IT lead does..." |

### Why now (2026-06-26)

Per ADR-0025 §"Reallocated capacity targets" (2026-06-21), Priority 4
was substation Cand 6 per-tenant DPA flow. Priorities 1-3 completed
2026-06-22 → 2026-06-25. The runbook is the natural Priority 4
deliverable.

Sequencing the playbook (ADR-0027) BEFORE this runbook was deliberate
— the runbook's Step 3 compliance posture-consistency review depends
on the playbook's §4.4 + §5 + §9 + §10 commitments existing as
citable references.

---

## Decision

### Adopt `compliance/runbooks/substation_per_tenant_dpa_flow.md` v1.0

The runbook is structured as 8 sections + 9 procedural steps + cross-references:

1. **Header** — purpose, scope, audience, out-of-scope
2. **Prerequisites** — 8 checks before initiating the flow
3. **The DPA flow** — 9 steps, each with action + artifact + SLA + decision points
4. **Per-step approvals + artifact summary** — RACI matrix
5. **Edge cases + variations** — 5 documented scenarios
6. **Post-execution: platform behavior changes** — how the platform behaves differently once activation completes
7. **Audit trail** — what records the operator IT lead maintains
8. **Review cadence + supersession** — annual + per-engagement + triggered

### Strategic procedural decisions encoded

1. **9-step flow with explicit SLAs at each step**. Total typical timeline 8-12 weeks (Step 1: 2-4 weeks; Step 5: 4-8 weeks; remaining steps: 1-2 weeks each). Predictable for utility-tenant pipeline planning.
2. **SHARED/SILOED/NO-TRAINING Cand 6 data use patterns** (Step 2). Default proposal: SILOED for utilities with ANY BCSI/CEII substations; SHARED only for fully-public-classified portfolios; NO-TRAINING available as utility's most-restrictive option. Operationalizes the per-tenant data flow that ADR-0013 + ADR-0017 + ADR-0025 named.
3. **Compliance agent posture-consistency review at Step 3** — the compliance Claude Code persona performs a structured 6-check review of every draft addendum before utility-side negotiation begins. Catches posture-drift early.
4. **Escalation-to-platform-owner triggers at Step 5** — below-default notification windows / novel sub-processor restrictions / SHARED model for BCSI/CEII portfolio — all flagged for escalation rather than operator-IT-lead unilateral acceptance.
5. **5-7 party signature ledger at Step 7** — operator legal + platform owner + utility counsel + utility NERC CIP team + (BCSI/CEII only) utility CISO. Order of signature follows the standard inside-then-outside pattern.
6. **Honest scope: platform does NOT provide NERC CIP attestations** (§5.3) — escalation if utility insists; refer to independent assessors. Carries forward the ADR-0027 Preamble discipline.

---

## Consequences

### Positive

- **First utility-tenant engagement is no longer ad-hoc**. The 9-step flow + RACI + edge-case documentation means the FIRST customer engagement can be executed by the existing operator IT lead without inventing procedure.
- **Compliance agent's review role at Step 3** institutionalizes a check the platform already implicitly does — drafting the addendum + posture-consistency-checking are now explicit + auditable.
- **Cand 6 SHARED/SILOED/NO-TRAINING pattern documentation** unblocks the per-tenant training-data discipline that ADR-0013 framework + ADR-0017 deferred selection only sketched.
- **ADR-0025 strategic-pivot Priority 4 closure** completes the 4-of-6 priorities checkpoint. Engineering Priority 1 + compliance Priorities 2, 3, 4 all delivered in 5 days post-pivot (2026-06-22 → 2026-06-26).
- **Forward-compatibility built-in**: review cadence (annual + per-engagement) + supersession path ensures the runbook stays current as utility engagements teach lessons.

### Negative

- **Operator IT lead now MUST internalize the 9-step flow**. New operator IT leads onboard against this runbook (per `compliance/runbooks/itlead_succession.md`); training overhead.
- **Compliance agent review at Step 3 is a real workload**. Each per-tenant engagement consumes compliance-agent attention; scaling beyond ~10 utility-tenants per quarter requires either delegation patterns OR operator-IT-lead training to perform the posture-consistency review without compliance-agent involvement.
- **Total timeline 8-12 weeks** is realistic but long. Utility-tenants impatient with the timeline may pressure the operator IT lead to compress steps; the runbook explicitly resists this (each SLA reflects the slowest realistic case).
- **5 documented edge cases (§5)** cover the common variations but not all. Novel scenarios will surface lessons that feed v2.0+.

### Mitigating actions

- **Per-engagement lessons-learned memo** (§8 review cadence) captures novelty + feeds v2.0+ refinements.
- **Forward refinement #1 (per-tenant mission-spec template tooling)** automates Step 6 default-classification configuration, reducing operator-IT-lead manual work.
- **Forward refinement #3 (Cand 6 training-data audit trail)** unblocks transparency on which utility-tenant data contributes to which model-version bump — useful for utility-tenant trust + audit.
- **The runbook's audit trail (§7)** makes the flow itself auditable, including by the utility's own auditors during right-to-audit exercises.

---

## Alternatives considered

### A. Skip the runbook; let operator IT lead use the playbook directly

**Rejected**. The playbook is REFERENCE; the operator IT lead needs PROCEDURE. Skipping the runbook would force re-invention of step sequence + RACI per engagement.

### B. Fold the runbook into the playbook as a single document

**Rejected**. Document audiences are different (utility-tenant vs operator IT lead); cadences are different (reference-when-asked vs step-by-step-per-engagement); voices are different ("platform commits" vs "operator does"). Single-document would dilute both.

### C. Defer the runbook until first utility-tenant engagement teaches lessons

**Rejected**. Same logic as ADR-0027 + ADR-0028's "defer until first engagement" alternative — strategic-pivot commits to readiness; first-customer-friction must be minimized.

### D. Make the SHARED/SILOED/NO-TRAINING Cand 6 decision a separate ADR

**Rejected for now**. The decision pattern lives in the runbook §3 Step 2; until a real utility-tenant exercises one of the three patterns + teaches operational lessons, a standalone ADR would be premature theory. Forward refinement #3 (training-data audit trail) is the natural moment to revisit.

### E. Author a solar Cand 6 DPA flow runbook in this same commit

**Rejected (sequence reason)**. The solar Cand 6 DPA flow is structurally analogous but procedurally different (no NERC CIP; different sub-stakeholders per ADR-0028 §1.4 — lender + insurer + warranty processor + PPA off-taker). Authoring it in the same commit would dilute the discipline of this runbook. Forward refinement #4 names it as a future commit.

---

## Verification

After this commit:

1. **Runbook exists** at `compliance/runbooks/substation_per_tenant_dpa_flow.md`.
2. **All cross-references are valid** — each `compliance/...` reference points at an existing file; each ADR reference points at an existing ADR.
3. **Pytest 341/341 unchanged** — no code touched.
4. **INDEX refresh adds Phase 9 row** + cross-reference shortcut for "Substation per-tenant DPA flow runbook".
5. **No `_version.py` changes** + no model registry changes.
6. **Companion artifact discipline preserved** — runbook §1 + §3 + §5 + cross-references all cite ADR-0027 at specific section levels; the playbook is the citable customer-facing reference + this runbook is the operator-facing procedure.

---

## Cross-references

- ADR-0013: substation Stage 2 framework — Cand 6 per-tenant path operationalized by this runbook.
- ADR-0017: substation Stage 2 selection (deferred) — Priority 4 escalation now operationalized.
- ADR-0025: platform-focus strategic pivot — Priority 4 closed by this commit.
- ADR-0026: flight-ops module scaffold — provides `SubstationMissionSpec.nerc_cip_classification_intent` field configured at Step 6.
- ADR-0027: NERC CIP customer playbook — companion at the framework layer; cited extensively throughout the runbook.
- ADR-0028: solar per-tenant onboarding playbook — solar analog; solar Cand 6 DPA flow runbook is forward work.
- `compliance/runbooks/substation_per_tenant_dpa_flow.md`: the v1.0 runbook adopted by this ADR.
- `compliance/agreements/data_processing_addendum_template.md`: base DPA template the runbook extends.
- `compliance/agreements/sub_processor_list_template.md`: per-tenant sub-processor list updated at Step 8.
- `compliance/audit/supplier_register.md`: where utility-tenant lands at Step 8.
- `compliance/frameworks/supplier_relationships.md` §4.1: parallel onboarding flow.
- `compliance/frameworks/access_control_policy.md` §3.4 + §3.6: per-tenant SSO + operator rotation.
- `compliance/frameworks/intellectual_property.md` §4.2: IP framework row added at Step 8 (training-use case).
- `compliance/frameworks/monitoring_activities.md` §4: audit log destinations.
- `compliance/runbooks/incident_response.md`: incident coordination directory updated at Step 8.
- `compliance/runbooks/itlead_succession.md`: where new operator IT leads onboard against this runbook.

---

## Honest scope reminder

**This ADR is a documentation-layer artifact adoption.** No code touched; no model registry changes. The runbook becomes the binding operator-facing procedure for executing the NERC CIP customer playbook's commitments at per-tenant onboarding time.

**Companion artifact discipline preserved**: the runbook + the playbook are paired by design. Future v2.0 of either MUST update the other if the changes affect cross-cited sections; review cadence (§8) protects against drift.

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0025 | Platform-focus strategic pivot | Accepted |
| 0026 | Flight-ops module scaffold | Accepted |
| 0027 | NERC CIP customer playbook | Accepted |
| 0028 | Solar per-tenant onboarding playbook | Accepted |
| **0029** | **Substation per-tenant DPA flow runbook (this)** | **Accepted** |

**Strategic-pivot rollup**: 4 of 6 ADR-0025 Priorities now complete (1 + 2 + 3 + 4). Priorities 5 (geo pipeline) + 6 (review UI) remain forward work.

**No code changes. No registry changes. No metric shifts.** Pytest 341/341 unchanged.
