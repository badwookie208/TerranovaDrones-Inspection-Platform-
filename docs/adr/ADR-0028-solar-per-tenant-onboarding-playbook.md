# ADR-0028: Solar per-tenant onboarding playbook — operational framework adoption

- **Status**: Accepted (operational artifact adoption; second compliance-framework-layer commit post-strategic-pivot; companion to ADR-0027 NERC CIP playbook)
- **Date**: 2026-06-25
- **Domain**: Platform-wide compliance — solar domain primarily. Serves the IN-FOCUS domain pair per ADR-0025 alongside the NERC CIP playbook from ADR-0027.
- **Decision-makers**: Platform owner; compliance agent (primary; owns the framework + per-customer responses); operator IT lead (customer onboarding execution); reviewer agent (gate-review at customer-attestation moments).

## Honest scope statement — read first

**This ADR records the adoption of `compliance/frameworks/solar_per_tenant_onboarding_playbook.md`** — the second customer-facing operational artifact post-strategic-pivot, paired with the NERC CIP customer playbook from ADR-0027. Together the two playbooks cover the IN-FOCUS domain pair (solar + substation per ADR-0025) at the customer-onboarding layer.

**What this ADR does**:

- Records that the solar playbook exists at `compliance/frameworks/solar_per_tenant_onboarding_playbook.md`.
- Documents the strategic posture decisions encoded (incident notification, data residency, right-to-audit, IEC TS 62446-3 alignment, ASTM E2848 honest-scope caveat).
- Records that the NERC CIP overlay (§1.3) is invoked for the rare case of NERC-CIP-applicable utility-scale solar.
- Names follow-on refinements (explicit confidentiality_classification field; ASTM E2848 automation; module-manufacturer warranty templates) as forward work.

**What this ADR does NOT do**:

- Does NOT establish a new technical control. All controls referenced ALREADY EXIST per ADR-0001 + ADR-0012 + ADR-0021 + ADR-0026 + the solar Stage 1 scaffold work.
- Does NOT make per-tenant commitments — DPA addendum (Section 5 of the playbook) carries per-tenant variability.
- Does NOT advance ADR-0021's honest-negative diagnostic. The `0.3.0a-diagnostic` artifact stays as documented; future architecture-revision retry is forward work.
- Does NOT alter `_version.py` or any code.

## Context

### What the playbook consolidates

Pre-existing solar-domain compliance touchpoints:

| Touchpoint | Artifact | Established |
|---|---|---|
| Tenant ID at mission-spec time | `flight_ops/targets/solar_array.py::SolarArrayMissionSpec` | 2026-06-22 (ADR-0026 forward work) |
| Tenant ID at extraction provenance | `thermography/extract/solar/` (per solar Stage 1 scaffold) | Solar Stage 1 (ADR-0001 era) |
| Tenant ID at detection | `ml/inference/solar/thermal/record.py::SolarDetection.tenant_id` | Same |
| Publishability gate | `tnv/detect.py` | Same |
| Honest-negative diagnostic retention | `hotspot_unet-0.3.0a-diagnostic.pt` + ADR-0021 | 2026-06-18 (ADR-0021) |
| 24-hour incident notification | `compliance/runbooks/incident_response.md` | 2026-05-22 (2nd audit follow-up) |
| Right-to-audit framework | `compliance/frameworks/independent_security_review_roadmap.md` §4-6 | 2026-05-22 (15th audit follow-up) |
| Supplier relationships | `compliance/frameworks/supplier_relationships.md` | 2026-05-23 (22nd audit follow-up) |
| Per-tenant DPA template | `compliance/agreements/data_processing_addendum_template.md` | 2026-05-22 (7th audit follow-up) |
| CAIQ STA-domain response template | `compliance/questionnaires/caiq_v4_response_template.md` | 2026-05-22 (1st audit follow-up) |
| Drone hardware NDAA / ASDA-2023 | `compliance/jurisdictions/us_federal.md` + supplier-relationships register | 2026-05-22-onwards |

Before this commit, a solar-asset-owner / lender / insurer asking "what's your compliance posture?" would have received fragmented references. After this commit, the same question resolves to a single playbook citation.

### Structural contrast with the NERC CIP playbook

| Dimension | NERC CIP playbook (ADR-0027) | Solar playbook (this ADR) |
|---|---|---|
| Regulatory weight | Heavy (NERC CIP standards; FERC oversight) | Light (commercial-contractual; lender + insurer + warranty processor) |
| Default classification | BCSI / CEII / public / unknown (4-tier) | commercial_confidential / public / unknown (3-tier) |
| Incident notification | 1h BCSI / 4h CEII / 24h other | 24h commercial_confidential / 48h public |
| Data residency default | US-only (strict) | US-only (default; tenant may relax) |
| Onboarding flow timing | 4-8 weeks (steps 2-7) | 3-5 weeks (steps 2-7) |
| Primary stakeholder | Utility NERC CIP compliance team | Asset owner + O&M + lender + insurer + warranty processor + PPA off-taker |
| Standards anchor | NERC CIP-002 through CIP-014 | IEC TS 62446-3 + ASTM E2848 |
| Customer-deliverable refusal logic | Any classification ≠ `public` refused | Scaffold model version + diagnostic artifact refused |

### Why now (2026-06-25)

Per ADR-0025 §"Reallocated capacity targets" (2026-06-21), Priority 3 was solar Cand 6 per-tenant onboarding. Priority 1 (flight-ops scaffold tier) completed 2026-06-22 → 2026-06-24. Priority 2 (NERC CIP playbook) completed 2026-06-24. The solar playbook is the natural Priority 3 deliverable.

Sequencing the NERC CIP playbook (ADR-0027) BEFORE this one was deliberate — the solar playbook §1.3 invokes the NERC CIP overlay for the rare utility-scale case; that overlay requires the NERC CIP playbook to exist as a citable reference.

---

## Decision

### Adopt `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` v1.0

The playbook is structured as 11 sections + cross-references, mirroring the NERC CIP playbook for symmetry:

1. **Scope + applicability** — solar utility-scale + commercial; tenant prerequisites; NERC CIP overlay invocation
2. **Classification model** — 3-tier commercial_confidential / public / unknown
3. **Customer onboarding flow** — 10 steps (3-5 weeks typical for steps 2-7)
4. **Standard questionnaire — canonical responses** — IEC TS 62446-3 alignment; ASTM E2848 honest-scope caveat; Part 107 + ASDA-2023; incident timelines; module manufacturer warranty; insurance + lender attestations
5. **Per-tenant DPA addendum — solar fields** — 12 fields (asset_owner_of_record, sites_in_scope, authorized_recipients, inspection_deliverable_purpose, etc.)
6. **Platform control surfaces** — cross-references to flight_ops + thermography + ml.inference + tnv
7. **Audit trail availability** — 7 artifact types
8. **Incident response coordination** — 5 steps; 24/48-hour windows
9. **Data residency** — US-only default; per-tenant may relax
10. **Right-to-audit** — annual minimum; tighter for lender covenant
11. **Review cadence + supersession** — annual + triggered; 4 forward refinements documented

### Strategic posture decisions encoded

The playbook commits the platform to specific positions:

1. **Honest disclosure of ADR-0021 class-semantic limitation** (Section 4.1). The 4.07% false-positive rate from the 59th audit-doc follow-up's IRSAD val finding is DISCLOSED at customer attestation time. Operators cannot present `hotspot_unet-0.2.0-candidate` as defect-detection-without-caveats.
2. **ASTM E2848 honest-scope caveat** (Section 4.2). The platform produces per-defect output; the customer's O&M team combines with SCADA / weather data for ASTM-aligned production-loss reports. The platform does NOT make ASTM E2848 attestations directly.
3. **Module manufacturer warranty claim packaging** (Section 4.5) is supported at the standard-output level; per-manufacturer custom forms require operator-IT-lead-managed mapping at onboarding time.
4. **NERC CIP overlay invocation** (Section 1.3). When a solar farm is NERC CIP-applicable, BOTH playbooks apply, and the STRICTER control wins on any contested point (e.g., NERC CIP's 1h BCSI notification overrides this playbook's 24h commercial_confidential default).
5. **Refusal posture**: platform does NOT make ASTM E2848 production-loss attestations; does NOT make NERC CIP attestations (per ADR-0027); does NOT replace customer's compliance program. Honest scope discipline (Preamble + §1.4).
6. **Operator-intent confidentiality classification** (vs explicit codified field). The 3-tier model lives in DPA addendum at v1.0; future v2.0 may codify it in the data model.

---

## Consequences

### Positive

- **Single-citation answer to solar-asset-owner / lender / insurer compliance posture question.**
- **Customer onboarding flow timing decreased** from "operator-IT-lead-assembles-references per inquiry" to "operator-sends-link" — analogous gain to the NERC CIP playbook for substation customers.
- **Strategic-pivot translation continues**: ADR-0025 → ADR-0026 (engineering) + ADR-0027 (substation compliance) + ADR-0028 (solar compliance). The pivot now spans engineering + substation-compliance + solar-compliance tracks.
- **NERC CIP overlay pattern documented**: dual-playbook coverage for the rare utility-scale-solar case is explicit; auditors / counsel can see how the two work together.
- **ADR-0021's honest-negative discipline preserved**: the diagnostic artifact is referenced + the 4.07% caveat is disclosed at customer attestation time, demonstrating that the platform's honesty patterns translate into customer-facing artifacts.

### Negative

- **Operator IT lead now MUST keep TWO playbooks current** (NERC CIP + solar) as standards evolve.
- **ADR-0021's class-semantic limitation continues to be a customer-disclosed caveat**. Until the architecture-revision retry succeeds (Section 11 forward refinement), the platform's solar deliverables carry the disclosure burden.
- **ASTM E2848 production-loss attribution is operator-side**. Customers expecting fully-automated ASTM reports must combine the platform's output with their own SCADA — friction at first engagement.
- **Per-module-manufacturer warranty form mapping is per-onboarding custom work** at v1.0. Doesn't scale beyond a handful of manufacturers without operator-IT-lead investment.

### Mitigating actions

- **Review cadence** (Section 11) protects against drift across BOTH playbooks.
- **§1.3 NERC CIP overlay** makes the dual-playbook case explicit, reducing operator-IT-lead surprise.
- **Forward refinements list** (Section 11) provides a clear path from v1.0 → v2.0 priorities.
- **Cross-references to ADR-0021** make the honest-negative caveat traceable + auditable.

---

## Alternatives considered

### A. Single mega-playbook covering both solar + substation

**Rejected**. The two domains' compliance surfaces are structurally different (regulatory NERC CIP for substation; contractual commercial-confidential for solar). Conflating them would dilute the strategic posture of each. The two-playbook + §1.3-overlay-pattern is cleaner.

### B. Defer the solar playbook until first utility-tenant engagement

**Rejected**. Same logic as ADR-0027 §"Alternatives considered" D — strategic pivot commits to readiness; first-customer-friction must be minimized.

### C. Make the solar playbook customer-customizable from the start

**Rejected for v1.0**. Customizability lives in the DPA addendum; the playbook records platform defaults.

### D. Cover the NERC CIP overlay (§1.3) by maintaining a separate "utility-scale-solar with NERC CIP" playbook

**Rejected**. The overlap is rare; a third playbook would dilute discipline. §1.3 invocation is documentary discipline + clear enough that auditors can follow the trail.

### E. Codify `confidentiality_classification` field on `SolarDetection` in this commit

**Deferred to forward refinement (§11 #1)**. v1.0 leaves the classification as operator-intent in DPA; codifying it as a data field is a separate cv-ml + compliance work item. Per ADR-0025's IN-FOCUS posture, this is a candidate for future priority work.

---

## Verification

After this commit:

1. **Playbook exists** at `compliance/frameworks/solar_per_tenant_onboarding_playbook.md`.
2. **All cross-references are valid** — each `compliance/...` + `docs/...` reference points at an existing file; each code reference points at an existing field or function.
3. **Pytest 341/341 unchanged** — no code touched.
4. **INDEX refresh adds Phase 9 row** + cross-reference shortcut for "Solar per-tenant onboarding playbook".
5. **No `_version.py` changes** + no model registry changes.
6. **NERC CIP overlay (§1.3) cross-reference works** — the solar playbook §1.3 cites the NERC CIP playbook from ADR-0027; that file exists and is current.

---

## Cross-references

- ADR-0001: solar IRSAD Stage 1 real-data adoption. The current `hotspot_unet-0.2.0-candidate` is the basis for this playbook's customer-facing claims.
- ADR-0012: solar real-data adoption framework. The Cand 5 per-tenant path is what this playbook operationalizes.
- ADR-0021: solar Stage 2 retrospective honest-negative selection. The 4.07% class-semantic caveat is disclosed per §4.1.
- ADR-0025: platform-focus strategic pivot. Names this playbook as Priority 3.
- ADR-0026: flight-ops module scaffold. Provides `flight_ops/targets/solar_array.py`.
- ADR-0027: NERC CIP customer playbook. Companion artifact; invoked by §1.3 overlay.
- `compliance/frameworks/solar_per_tenant_onboarding_playbook.md`: the v1.0 playbook adopted by this ADR.
- `compliance/frameworks/nerc_cip_customer_playbook.md`: companion playbook (substation).
- `compliance/frameworks/intellectual_property.md` §4.2.
- `compliance/frameworks/supplier_relationships.md` §4.1.
- `compliance/agreements/data_processing_addendum_template.md`.
- `compliance/runbooks/incident_response.md`.
- `compliance/questionnaires/caiq_v4_response_template.md`.
- `flight_ops/targets/solar_array.py`.
- `ml/inference/solar/thermal/record.py::SolarDetection.tenant_id`.
- `tnv/detect.py`: publishability gate.
- 59th audit-doc follow-up: solar IRSAD cross-sample held-out. The class-semantic limitation surfaced here is the basis for the §4.1 caveat.

---

## Honest scope reminder

**This ADR is a documentation-layer artifact adoption.** No code touched; no model registry changes. The playbook becomes the binding customer-facing artifact for the platform's solar compliance commitments.

**ADR-0021's honest-negative discipline is preserved.** The `0.3.0a-diagnostic` artifact stays as documented; the 4.07% class-semantic limitation is DISCLOSED at customer attestation time per §4.1. Future architecture-revision retry (Section 11 forward refinement #4) is conditional on Stage 2 corpus selection landing operator-side per ADR-0012 Cand 5.

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0025 | Platform-focus strategic pivot | Accepted |
| 0026 | Flight-ops module scaffold | Accepted |
| 0027 | NERC CIP customer playbook | Accepted |
| **0028** | **Solar per-tenant onboarding playbook (this)** | **Accepted** |

**Strategic-pivot rollup**: 3 of 6 ADR-0025 Priorities now complete (1 + 2 + 3). Priorities 4 (substation Cand 6 per-tenant DPA flow), 5 (geo pipeline), 6 (review UI) remain forward work.

**No code changes. No registry changes. No metric shifts.** Pytest 341/341 unchanged.
