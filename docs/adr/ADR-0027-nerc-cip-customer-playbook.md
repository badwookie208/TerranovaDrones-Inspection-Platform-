# ADR-0027: NERC CIP customer playbook — operational framework adoption

- **Status**: Accepted (operational artifact adoption; first compliance-framework-layer commit post-strategic-pivot)
- **Date**: 2026-06-24
- **Domain**: Platform-wide compliance — substation domain primarily, with cross-cutting platform control surface implications. Serves the IN-FOCUS domain pair per ADR-0025.
- **Decision-makers**: Platform owner; compliance agent (primary; owns the framework + per-customer responses); operator IT lead (customer onboarding execution); reviewer agent (gate-review at customer-attestation moments).

## Honest scope statement — read first

**This ADR records the adoption of a customer-facing operational
artifact** — `compliance/frameworks/nerc_cip_customer_playbook.md` —
that consolidates the platform's pre-existing NERC CIP touchpoints
into a single, citable framework document. Per ADR-0025 §"Reallocated
capacity targets" Priority 2, the playbook is the first compliance-
framework-layer commit post-strategic-pivot.

**What this ADR does**:

- Records that the playbook exists + names its location.
- Documents the strategic posture decisions the playbook encodes
  (incident notification timelines, data residency default, right-to-
  audit cadence, BCSI/CEII handling stance).
- Cross-references the existing platform control surfaces the playbook
  consolidates.
- Names follow-on artifacts (audit-trail export tooling; per-tenant
  CIP-014 default-CEII enforcement; etc.) as forward work.

**What this ADR does NOT do**:

- Does NOT establish a new technical control. All controls referenced
  in the playbook (mission spec classification field; extraction
  provenance; detection record; publishability gate) ALREADY EXIST
  per ADR-0013 + ADR-0017 + ADR-0026 + the substation Stage 1
  scaffold work.
- Does NOT make per-tenant commitments. Each utility-tenant engagement
  carries its own DPA addendum (Section 5 of the playbook) that
  extends or constrains the playbook's defaults.
- Does NOT provide a NERC CIP attestation. The platform documents
  controls + provides evidence; the utility provides attestations to
  NERC.
- Does NOT alter `_version.py` or any code. The playbook is documentation
  + cross-references.

## Context

### What the playbook consolidates

The platform's NERC CIP touchpoints were already present across several
pre-existing artifacts:

| Touchpoint | Artifact | Established |
|---|---|---|
| Classification field at mission-spec time | `flight_ops/targets/substation.py::SubstationMissionSpec.nerc_cip_classification_intent` | 2026-06-22 (ADR-0026 forward work) |
| Classification at extraction provenance | `thermography/extract/substation/contract.py::SubstationExtraction.provenance["nerc_cip_classification"]` | Substation Stage 1 scaffold work (ADR-0007 era) |
| Classification at detection | `ml/inference/substation/record.py::SubstationDetection.nerc_cip_classification` | Same |
| Publishability gate enforcement | `tnv/substation.py` (refuses non-public for customer delivery) | Same |
| 1-4-24 hour incident notification | `compliance/runbooks/incident_response.md` (2nd audit follow-up) | 2026-05-22 |
| Data residency default | `compliance/frameworks/cloud_service_governance.md` §3 (12th audit follow-up) | 2026-05-22 |
| Right-to-audit framework | `compliance/frameworks/independent_security_review_roadmap.md` §4-6 (15th audit follow-up) | 2026-05-22 |
| Supplier relationships + sub-processor disclosure | `compliance/frameworks/supplier_relationships.md` (22nd audit follow-up) | 2026-05-23 |
| Per-tenant DPA template | `compliance/agreements/data_processing_addendum_template.md` (7th audit follow-up) | 2026-05-22 |
| CAIQ STA-domain response template | `compliance/questionnaires/caiq_v4_response_template.md` (1st audit follow-up) | 2026-05-22 |

Before this commit, a utility-tenant procurement / security team asking
"what's your NERC CIP posture?" would have received fragmented
references — controls present in 10+ separate documents. After this
commit, the same question resolves to a single playbook citation that
internally links to the underlying control surfaces.

### Why now (2026-06-24)

Per ADR-0025 §"Reallocated capacity targets" (2026-06-21), Priority 2
was NERC CIP customer playbook. Priority 1 (flight-ops scaffold tier)
landed across 2026-06-22 → 2026-06-24; the playbook is the natural
next deliverable. Specifically, it depends on:

- ADR-0026 + `flight_ops/targets/substation.py` (defines the
  `nerc_cip_classification_intent` field the playbook §6.1 cites).
- `tnv/flight_ops.py` publishability gate (2026-06-24; demonstrates
  the platform's discipline at gate-time, supporting the playbook's
  §6.4 claim about `tnv/substation.py`).

Authoring the playbook before flight-ops Priority 1 was complete would
have produced an artifact citing flight-ops surfaces that didn't yet
exist. Authoring it now respects the dependency.

---

## Decision

### Adopt `compliance/frameworks/nerc_cip_customer_playbook.md` v1.0

The playbook is structured as 11 sections + cross-references:

1. **Scope + applicability** — what the playbook covers + utility-tenant prerequisites
2. **Classification model** — BCSI / CEII / public / unknown semantics + flow
3. **Customer onboarding flow** — 10-step procedure from inquiry to first delivery
4. **Standard security questionnaire — canonical responses** — CIP-005 / 007 / 011 / 008 / 013 / 014 questions answered verbatim
5. **Per-tenant DPA addendum — NERC CIP fields** — 10 fields extending the base DPA
6. **Platform control surfaces** — cross-references to flight_ops + thermography + ml.inference + tnv
7. **Audit trail availability** — 7 artifact types available to utility audit
8. **Incident response coordination** — 5-step procedure per CIP-008
9. **Data residency** — US-only default for NERC CIP scope
10. **Right-to-audit** — annual minimum; scope by CIP standard
11. **Review cadence + supersession** — annual + triggered events

### Strategic posture decisions encoded

The playbook commits the platform to specific positions that prior
artifacts did not unambiguously make:

1. **Incident notification: 1 hour for BCSI / 4 hours for CEII / 24 hours for other security incidents** (Section 4.4 + Section 8). Exceeds FERC Order No. 887 minimum. Operators MAY tighten per-tenant; MAY NOT loosen below these defaults.
2. **Data residency: US-only default for any utility-tenant declaring NERC CIP scope** (Section 9). Per-tenant DPA may relax (e.g., `us_or_canada` for Canadian utilities under NERC's Canadian jurisdiction) but the default protects the utility's typical posture.
3. **CIP-014-listed substation imagery defaults to CEII classification** absent explicit utility declaration to the contrary (Section 4.6). Conservative default reflecting the heightened sensitivity of physical-security-listed critical substations.
4. **`tnv/substation.py` refuses customer delivery for any classification ≠ `"public"`** — `BCSI`, `CEII`, AND `unknown` all blocked (Section 6.4). Stricter than methane / solar gates; reflects the platform's IN-FOCUS prioritization of substation NERC CIP discipline.
5. **Right-to-audit: annual minimum; tighter on request** (Section 10). Scope explicitly covers CIP-005 + CIP-006 + CIP-008 + CIP-011 + CIP-013 controls.
6. **Refusal posture: the platform DOES NOT provide NERC CIP attestations to the utility; provides controls + evidence packages that support utility attestation.** Honest scope discipline (Preamble).

---

## Consequences

### Positive

- **Single-citation answer to utility-tenant NERC CIP posture question.** Reduces the per-onboarding documentation-discovery cost from "operator-IT-lead-assembles-references" to "operator-sends-link-to-playbook".
- **Strategic posture decisions are now binding** — future operator engagement cannot accidentally undermine the platform's commitments (e.g., promising looser incident-notification timelines than §4.4 specifies).
- **CAIQ + SIG Lite questionnaire responses can cite the playbook section by name**, simplifying the operator IT lead's per-customer questionnaire response.
- **The platform's strategic-focus pivot (ADR-0025) translates into compliance-track concrete artifacts**, not just engineering work — demonstrates that the IN-FOCUS investment covers both axes.
- **Forward-compatibility built-in**: review cadence + supersession path (Section 11) ensures the playbook stays current as NERC CIP standards evolve.

### Negative

- **Operator IT lead now MUST keep the playbook current** with NERC CIP version bumps. CIP-002 v6 (when it lands; FERC review process ongoing as of 2026) will trigger a playbook v2.0 supersession.
- **Per-tenant DPA negotiation becomes more constrained** — operators cannot make commitments that contradict the playbook's defaults without explicit operator-IT-lead + compliance-agent sign-off + a playbook supersession ADR.
- **The 1-4-24 hour incident notification commitment** is non-trivial — requires operator IT lead's incident-detection pipeline to actually deliver on those windows. Aspirational at scaffold tier; operationally binding at first customer engagement.
- **CIP-014 default-CEII enforcement** requires operator IT lead awareness of which substations are CIP-014-listed (FERC-mandated annual list, not necessarily known to the platform absent utility declaration). Documented as utility-side data input in DPA Section 5.

### Mitigating actions

- **Review cadence** (Section 11) protects against drift.
- **Per-tenant DPA addendum fields** (Section 5) make per-tenant variability explicit rather than implicit.
- **Cross-references from playbook back to platform control surfaces** make verification straightforward — auditors can trace any claim in the playbook to the actual code or framework that backs it.

---

## Alternatives considered

### A. Skip the playbook; let utility-tenants ask CAIQ questions case-by-case

**Rejected**. Per the ADR-0025 strategic-focus pivot, the platform's investment is concentrated on solar + substation. NERC CIP is the dominant compliance surface for substation; lacking a consolidated playbook would force the operator IT lead to re-derive answers on every onboarding — high friction + risk of inconsistency.

### B. Author the playbook before flight-ops Priority 1 completed

**Rejected (sequence reason)**. The playbook §6.1 cites `SubstationMissionSpec.nerc_cip_classification_intent`; that field landed 2026-06-22 (ADR-0026 forward work). The playbook §6.4 cites `tnv/flight_ops.py` publishability discipline; the gate landed 2026-06-24. Authoring the playbook earlier would have either (a) referenced non-existent surfaces or (b) required dual-author coordination of the playbook + the surfaces it cites. Sequencing the playbook after the surfaces avoids forward-references-to-vapor.

### C. Make the playbook utility-tenant-customizable from the start (per-tenant variants)

**Rejected for v1.0**. The playbook records the platform's DEFAULTS; per-tenant variants live in the DPA addendum (Section 5). Customizable-per-tenant v1.0 would dilute the platform's strategic posture; future v2.0 can introduce tenant-variant patterns IF a specific utility requires it.

### D. Defer the playbook until first utility-tenant engagement actually lands

**Rejected**. The strategic pivot ADR-0025 commits to readiness — first-customer-friction must be minimized. Authoring the playbook BEFORE first engagement is the discipline-correct sequence. The alternative ("we'll write it when a customer asks") raises customer-onboarding lead time substantially.

### E. Cover all four domains' compliance posture in one mega-playbook

**Rejected**. Methane + agriculture are in stewardship per ADR-0025; their compliance posture is not actively investing. Solar PV inspection has its own compliance surface (typically NOT NERC CIP) — IEC 62446 inspection-standards compliance + utility-PPA-specific requirements. A solar playbook is a separate artifact (forward work; not in this commit).

---

## Verification

After this commit:

1. **Playbook exists** at `compliance/frameworks/nerc_cip_customer_playbook.md`.
2. **All cross-references are valid** — each `compliance/...` + `docs/...` reference points at an existing file; each code reference (`flight_ops/...`, `tnv/...`, `ml/inference/...`) points at an existing field or function.
3. **Pytest 341/341 unchanged** — no code touched.
4. **INDEX refresh adds Phase 9 row** + cross-reference shortcut for "NERC CIP customer playbook".
5. **No `_version.py` changes** + no model registry changes.

---

## Cross-references

- ADR-0013: substation Stage 2 framework — establishes the substation-side NERC CIP gate at the ML head layer.
- ADR-0017: substation Stage 2 selection (deferred) — documents that selection-layer work is operator-side; this playbook is the operator-side onboarding artifact.
- ADR-0025: platform-focus strategic pivot — names this work as Priority 2.
- ADR-0026: flight-ops module scaffold — introduces the `nerc_cip_classification_intent` field.
- `compliance/frameworks/nerc_cip_customer_playbook.md`: the v1.0 playbook adopted by this ADR.
- `compliance/frameworks/intellectual_property.md` §4.2: training-data IP rows; per-corpus.
- `compliance/frameworks/supplier_relationships.md`: parallel onboarding framework.
- `compliance/agreements/data_processing_addendum_template.md`: per-tenant DPA template.
- `compliance/runbooks/incident_response.md`: 1-4-24 hour notification windows.
- `compliance/questionnaires/caiq_v4_response_template.md`: CAIQ response template; playbook §4 is the NERC-CIP-specific overlay.
- 1st audit-doc follow-up (`docs/compliance/regulatory-threshold-audit-2026-05-22.md:319`): customer-security-questionnaire gap closure. This playbook is the substation-specific consolidation of that work.
- `flight_ops/targets/substation.py::SubstationMissionSpec.nerc_cip_classification_intent`: the field the playbook §6.1 cites.
- `thermography/extract/substation/contract.py::SubstationExtraction.provenance["nerc_cip_classification"]`: the field the playbook §6.2 cites.
- `ml/inference/substation/record.py::SubstationDetection.nerc_cip_classification`: the field the playbook §6.3 cites.
- `tnv/substation.py`: the publishability gate the playbook §6.4 cites.

---

## Honest scope reminder

**This ADR is a documentation-layer artifact adoption.** No code touched; no model registry changes; no migration plan. The playbook becomes the binding strategic-posture artifact for the platform's NERC CIP commitments.

**Future per-customer commitments MUST cite this playbook + identify any per-tenant variations explicitly in the DPA addendum.** Operators cannot promise looser commitments than the defaults without supersession.

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0025 | Platform-focus strategic pivot | Accepted |
| 0026 | Flight-ops module scaffold + DJI MSDK first vendor adapter | Accepted |
| **0027** | **NERC CIP customer playbook (this)** | **Accepted (operational artifact adoption)** |

**Strategic-pivot translation continues**: ADR-0025 → ADR-0026 (engineering Priority 1) → ADR-0027 (compliance Priority 2). The pivot from documentation to executable code + compliance framework is now spanning two tracks in parallel.

**No code changes. No registry changes. No metric shifts.** Pytest 341/341 unchanged.
