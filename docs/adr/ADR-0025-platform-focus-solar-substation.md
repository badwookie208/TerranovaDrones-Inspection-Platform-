# ADR-0025: Platform focus — solar + substation; methane + agriculture enter stewardship mode

- **Status**: Accepted (strategic focus decision; binding across all subsequent platform work until superseded)
- **Date**: 2026-06-21
- **Domain**: Platform-wide — affects all four CLAUDE.md domains; binding for prioritization but does NOT invalidate any prior ADR.
- **Decision-makers**: Platform owner (primary); compliance agent (NERC CIP playbook implication); cv-ml + thermography + geospatial + backend + frontend agents (capacity reallocation); operator IT lead (per-tenant onboarding prioritization).

## Honest scope statement — read first

**This is a strategic-focus ADR.** It is structurally distinct from every prior ADR on the platform — ADR-0001 through ADR-0024 are all DOMAIN-SPECIFIC + LAYER-SPECIFIC (framework / selection / pre-design / adoption). ADR-0025 is PLATFORM-WIDE + PRIORITIZATION-LAYER.

**What ADR-0025 does**:

- Declares solar + substation as the platform's two IN-FOCUS domains.
- Declares methane + agriculture as the platform's two STEWARDSHIP-MODE domains.
- Defines what "in focus" + "stewardship mode" mean operationally (§"Decision" below).
- Names the reallocated capacity targets — concrete forward-engineering work surfaces enabled by the focus shift.
- Documents the reactivation path (single-ADR supersession).

**What ADR-0025 does NOT do**:

- Does NOT invalidate any prior ADR. ADRs 0008-0011 + 0014-0020 + 0022-0024 (methane + agriculture artifacts) remain valid + cite-able + technically correct. They are simply not actively advanced.
- Does NOT retire any model head. Methane heads stay at their current registry stages; agriculture heads same. Stewardship mode preserves the artifacts.
- Does NOT change any code. The model registries, head implementations, adapters, trainers, eval pipelines all stay in place.
- Does NOT change the discipline-architecture artifacts. The audit doc, INDEX, checklists, scorecards, honesty patterns all remain cross-domain and authoritative.
- Does NOT pre-commit to a customer pipeline. The focus decision is the platform's INVESTMENT prioritization; specific customer engagements are downstream.

## Context

### Current platform state (2026-06-21)

Four domains; all reached `-candidate` at least once for at least one head:

| Domain | Stage 1 status | Stage 2 status | Notes |
|---|---|---|---|
| **Solar** | `hotspot_unet-0.2.0-candidate` (IRSAD) | Architecture revision attempted; honest-negative diagnostic per ADR-0021 | 59th-follow-up class-semantic limitation flagged at head level |
| **Substation** | `component_classifier-0.2.0-candidate` (AndrzejDD) | ADR-0017 deferred (Cand 2 HF empty; Cand 3 SPA-blocked) | 4-head package (component + thermal_anomaly + corona + vegetation) |
| **Methane** | Hyperspectral `0.2.0-candidate` (AVIRIS-NG); OGI `0.1.0-candidate` (synthetic-only); TDLAS `0.1.0-scaffold` | ADR-0016 hyperspectral positive (pending real auth); OGI ADR-0022 deferred; TDLAS ADR-0023 deferred; ADR-0024 pre-design (Option α) | 9 methane ADRs total (0008-0011 + 0015-0016 + 0019-0020 + 0022-0024); per-sensor-type-verdict-differentiation pattern established across hyperspectral / OGI / TDLAS |
| **Agriculture** | `plant_counter-0.2.0-candidate` (GWHD) | ADR-0018 deferred (Cand 1 license unverifiable; Cand 6 DPA-gated) | 6-architecture iteration arc per Phase 4 (37th-46th) |

The discipline-architecture work is platform-wide + cross-domain. All four domains have been carrying matching documentation burden (framework ADRs / selection ADRs / model cards / Phase A checklists / scorecards / audit-doc follow-ups).

### Why the focus shift now (2026-06-21)

Three reasons:

1. **Time-to-revenue compounds with domain breadth.** Each domain you carry adds compliance surface (per-domain regulatory regime + customer security questionnaire variants + DPA addenda), validation work (per-domain held-out customer site + reviewer agent passes + per-domain promotion criteria), and per-tenant onboarding load (per-domain supplier-relationships row + per-domain IP framework §4.2 row + per-domain stewardship). Carrying 4 domains in parallel ≈ 4× the per-domain customer engagement cost. Cutting methane + agriculture from active investment frees roughly 40-50% of the platform's remaining engineering + compliance effort. Estimated impact: solar to first customer ~3-4 months → ~2-3 months; substation ~5-7 months → ~4-5 months.

2. **Solar + substation share ~70% of the stack.** Both are radiometric thermal inspection with ΔT severity classification. The thermography extract layer, severity-standards pattern (`solar_iec62446` + `neta_substation` as pluggable strategies per the platform's discipline-architecture work), review UI, report generator, and most of the geo-pipeline (orthomosaic stitching; tile pyramid generation; per-detection georeferencing) are shared. Methane (hyperspectral, OGI, TDLAS) and agriculture (RGB/multispectral, count-based) are genuinely different modalities — each one is a parallel stack, not a reuse opportunity. The 70% solar/substation shared stack means investment compounds; methane + agriculture investment does not.

3. **Customer overlap is real.** Utilities own both transmission/distribution substations AND increasingly own utility-scale solar farms. Same compliance posture (NERC CIP applies to substations; solar farms often sit adjacent to BES facilities; security questionnaires overlap substantially). Same procurement teams. Same DPA flows. **One sales conversation can cover both** — operator IT lead onboarding under `compliance/frameworks/supplier_relationships.md` §4.1 amortizes across both domains. Methane (O&G operators) and agriculture (commodity-crop operators) are largely disjoint customer bases.

### What stays vs. what changes

| Surface | Stays | Changes |
|---|---|---|
| Audit doc + INDEX + checklists + scorecards | YES — cross-domain artifacts; remain authoritative | New 2026-06-21 scorecard documents the focus annotation |
| Discipline-architecture work (honesty patterns; meta-discipline patterns; reviewer-gate; 5-layer artifacts) | YES — domain-agnostic | Continues to evolve; remains binding for in-focus domains |
| Model registries + head implementations + adapters + trainers + eval pipelines | YES — preserved unchanged | Stewardship cards add status line |
| Phase A inspection checklist + candidate-promotion checklist | YES — used by in-focus domains; available to stewarded domains if reactivated | Not changed |
| Solar + substation domain work | YES — ACTIVELY ADVANCING | Receives reallocated capacity |
| Methane + agriculture domain work | YES — preserved in stewardship | NO NEW active investment until ADR-0025 superseded |

---

## Decision

### Solar + substation are IN FOCUS

**Operationally**:

- Active investment continues. Stage 2 work for solar + substation (per ADR-0012 + ADR-0013 framework ADRs) advances when operator-side outreach lands.
- Reviewer agent passes are prioritized for solar + substation work.
- Per-tenant Cand 6 DPA flows are the primary near-term path (parallel to the existing supplier-relationships §4.1 onboarding work).
- Customer-facing deliverables (`tnv/detect.py` + `tnv/substation.py` + their punchlist exports) are the platform's customer surface.

**Reallocated capacity targets** (forward engineering work surfaces enabled by the focus shift):

1. **Flight-ops vendor SDK integration** — DJI MSDK / PSDK is the most-likely first integration (broadest hardware fleet support); secondary: Skydio + MAVLink/PX4. Owned by `flight-ops` agent.
2. **NERC CIP customer playbook** — utility-tenant security questionnaire response template + per-tenant DPA template + BCSI/CEII classification flow. Owned by `compliance` agent.
3. **Solar Cand 6 per-tenant onboarding flow** — operator IT lead playbook for engaging utility-scale solar operators; per ADR-0012 Cand 5 path + the parallel discipline established at Cand 6 across all domains.
4. **Substation Cand 6 per-tenant DPA flow** — analogous for substation utility-tenant engagement; per ADR-0013 + ADR-0017's Priority-4 escalation.
5. **Geo pipeline build-out** — orthomosaic stitching (per the photogrammetry stack referenced in CLAUDE.md `geo/pipelines/`), tile pyramid generation (COG / MBTiles per `geospatial` agent scope), per-detection georeferencing (per the `_geo.py` stub in `ml/inference/substation/`).
6. **Customer-facing review UI** — `frontend/` work; map-based detection review with thermal/visual overlay; report generation; mission planning UI per the `frontend` agent scope.

### Methane + agriculture enter STEWARDSHIP MODE

**What stewardship mode means operationally**:

- **No new Stage 1/2 selection ADRs** for methane (beyond ADR-0008-0011 + ADR-0015-0016 + ADR-0019-0020 + ADR-0022-0024 already landed) or agriculture (beyond ADR-0005-0006 + ADR-0014 + ADR-0018 already landed).
- **No new trainers, adapters, or eval pipelines** for methane or agriculture heads.
- **No autonomous research** on methane or agriculture candidate datasets. The autonomous-research-day pattern (2026-06-18 / 2026-06-19) for methane Stage 1 + Stage 2 candidates is concluded.
- **Existing heads stay at their current registry stages.** Not retired; not advanced. The synthetic-only `0.1.0-candidate` framings (OGI; crop_stress_segmenter) remain operational per the 2026-06-15 convention.
- **Discipline artifacts remain shared.** When a cross-domain discipline question arises (e.g., a 6th honesty pattern; a new meta-discipline pattern; a new operational template), the artifact applies platform-wide — including stewarded domains. The stewardship status applies to investment, not to discipline-architecture consideration.
- **Reactivation path**: a single supersession ADR can re-open active investment in either stewarded domain. The successor ADR cites ADR-0025, documents the strategic reason for reactivation (specific customer engagement; specific market shift; specific technology change), and explicitly marks ADR-0025 superseded.

**What stewardship mode does NOT mean**:

- Does NOT mean methane / agriculture artifacts are deleted, hidden, or marked as wrong.
- Does NOT mean stewarded domains are unsupported — existing operators (if any) continue to receive the platform's stewardship-grade behavior (heads at their current stages; the synthetic-only `-candidate` conventions; the 77th-follow-up TDLAS defensive guard; etc.).
- Does NOT mean future ADRs are forbidden — operational issues (security patches; dependency updates; reviewer agent re-runs on existing code) may still produce stewarded-domain ADRs. The forbidden categories are framework / selection / pre-design / adoption ADRs that advance the stewarded domain's stage.

### Model card stewardship-status annotation

Each methane + agriculture model card receives a one-line stewardship status (added as a follow-on commit; not in this ADR's commit). Format:

> **Stewardship status (2026-06-21):** Methane (or agriculture) is in platform stewardship mode per ADR-0025; this head's promotion paths remain valid + cite-able but are NOT actively advancing. Reactivation requires ADR-0025 supersession.

---

## Consequences

### Positive

- **Time-to-revenue compounds in favor of solar + substation.** Engineering + compliance + sales capacity that was spread across 4 domains concentrates on 2.
- **Customer engagement amortization**: single utility-tenant conversation covers two domains.
- **Reduced ongoing compliance surface**: 2-domain customer-security-questionnaire response is materially simpler than 4-domain.
- **Methane + agriculture discipline-architecture investment is preserved.** The 9 methane ADRs + 6 agriculture-related ADRs are valid artifacts — they prove platform breadth to enterprise buyers + provide a real reactivation path.
- **5 honesty patterns + 4 meta-discipline patterns + 4 operational artifacts remain platform-wide.** The discipline-architecture work compounds across solar + substation; doesn't depend on cross-domain breadth.
- **Reactivation is cheap.** Single supersession ADR; existing artifacts already in place; no archeology required.

### Negative

- **Customer pipeline assumption**: the focus decision assumes the platform's near-term customer engagement is utility-tenant-led. If a methane O&G or agriculture commodity-crop opportunity walks in cold, the platform reactivates from stewardship + framework ADRs, not from active state. There's a coordination cost.
- **Stewardship-mode discipline requires explicit gates.** Future agents working in stewarded domains must know to check ADR-0025 before authoring new ADRs in those domains. Mitigated by INDEX cross-references + model card status lines.
- **Optionality cost**: maintaining 4 domains kept the platform optioned across multiple market entries. Focusing concentrates the bet.
- **Discipline-architecture artifacts may slightly bias toward in-focus domains over time.** New honesty patterns may surface from solar + substation work; stewarded domains may not get those patterns exercised. Mitigated by the cross-domain spot-check meta-discipline (70th-follow-up).

### Mitigating actions

- **INDEX gets a strategic-focus row in Phase 9** + cross-reference shortcut row pointing to ADR-0025 + the 4th scorecard's strategic-focus annotation.
- **Model cards get the stewardship status line** — operators reading the cards see the status immediately, not just in ADRs.
- **4th platform-discipline scorecard documents the focus annotation** as the dominant 2026-06-21 theme — supersedes the 2026-06-15 3rd scorecard.
- **Reactivation template is implicit** in ADR-0025 §"Decision" — future supersession ADRs follow the standard ADR template + cite ADR-0025 explicitly.

---

## Alternatives considered

### A. Continue all 4 domains; carry the cost

**Rejected**. The platform's 2-month near-term horizon is dominated by customer engagement; carrying 4 domains in parallel means each domain receives roughly 25% attention. Concentrating on 2 doubles the per-in-focus-domain attention.

### B. Drop solar; focus on substation only

**Rejected**. Solar + substation share 70% of stack — dropping solar would NOT save 50% of the work; would save ~30% while losing the utility-customer-overlap benefit. The shared-stack benefit is the dominant strategic factor.

### C. Drop substation; focus on solar only

**Rejected**. Substation is the higher-margin / higher-compliance-surface domain (NERC CIP). The platform's enterprise-readiness story depends on the substation work being demonstrably mature. Dropping substation would weaken the customer pitch substantially.

### D. Focus on methane (single highest-discipline-architecture-density domain)

**Rejected**. Methane has 9 ADRs across hyperspectral / OGI / TDLAS but ZERO real-data-Stage-2-trained heads (ADR-0016 EMIT V002 is positive but pending real authorization; ADR-0017/0018/0022/0023 are all deferred). The discipline-architecture density does NOT translate to customer-ready artifacts; would not change time-to-revenue.

### E. Focus on agriculture (single highest-customer-base-size domain)

**Rejected**. Agriculture customer base is large but per-customer revenue is low + the per-tenant DPA flow is non-uniform (commercial growers vs. cooperatives vs. seed companies vs. extension services). The 6-architecture iteration arc per Phase 4 also surfaced real architectural difficulty (count-aware loss + Hungarian-matching + Bayesian density + ResNet-18 backbone all underperformed). The architectural ceiling is genuinely unclear.

### F. Don't author a focus ADR; just deprioritize methane + agriculture informally

**Rejected**. The platform's discipline architecture requires that strategic decisions land as ADRs (the binding artifact pattern). Informal deprioritization would (a) leave future agents unsure whether to author new methane/agriculture ADRs, (b) leave the model cards unannotated, (c) leave the INDEX without a strategic-focus row, (d) leave no cite-able artifact for the reactivation path. Better to land the ADR cleanly + benefit from cite-ability.

### G. Author a "platform pause" ADR (freeze all 4 domains; resume after customer engagement validates direction)

**Rejected**. Pausing solar + substation would surrender the time-to-revenue advantage. The focus shift IS the strategic action; pausing would be inaction.

---

## Verification

After this commit:

1. **ADR-0025 in `docs/adr/`** — verified via file listing.
2. **No code changes** — `git diff HEAD --stat` shows only this ADR file.
3. **`_version.py` files unchanged** across all 4 domains — verified.
4. **Pytest 197/197** unchanged.
5. **Cross-references valid**: ADR-0001 / ADR-0005 / ADR-0006 / ADR-0008-0011 / ADR-0012 / ADR-0013 / ADR-0014-0024 / Phase 9 INDEX rows.

Follow-on commits (separate; documented in the parent-message turn's plan):

6. **Model card stewardship-status lines** added to 6 cards (3 methane + 3 agriculture).
7. **INDEX refresh** adding ADR-0025 row to Phase 9 + new key-cross-reference shortcut row for "Strategic focus pivot".
8. **4th platform-discipline scorecard** at `docs/compliance/platform-discipline-scorecard-2026-06-21.md` documenting the focus annotation as the dominant theme.

---

## Cross-references

- ADR-0001 / ADR-0007 / ADR-0012 / ADR-0013: solar + substation Stage 1/2 framework + selection ADRs — IN FOCUS post-this-ADR.
- ADR-0005 / ADR-0006 / ADR-0014 / ADR-0018: agriculture Stage 1/2 ADRs — STEWARDSHIP MODE post-this-ADR.
- ADR-0008-0011 / ADR-0015-0016 / ADR-0019-0020 / ADR-0022-0024: methane Stage 1/2/pre-design ADRs — STEWARDSHIP MODE post-this-ADR.
- ADR-0021: solar Stage 2 retrospective honest-negative selection — IN FOCUS; the diagnostic_a artifact stays as a comparison point for future solar architecture work.
- `docs/compliance/regulatory-threshold-audit-INDEX.md`: Phase 9 gets a strategic-focus row.
- `docs/compliance/platform-discipline-scorecard-2026-06-21.md` (forthcoming): 4th scorecard documenting the focus annotation.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT lead onboarding flow — primary near-term path for in-focus domains.
- `compliance/frameworks/intellectual_property.md` §4.2: training-data IP rows — stewarded-domain rows preserved; in-focus rows continue to evolve.
- `CLAUDE.md` "What this platform does": four-domain framing remains technically accurate (the platform CAN serve all four); the strategic-focus decision is an investment-prioritization layer atop the capability layer.

---

## Honest scope reminder

**This ADR is binding for capacity allocation, not for capability.** The platform retains the ability to serve methane + agriculture customers (existing heads are operational; existing pipelines work). What changes is INVESTMENT: where the platform's engineering + compliance + sales effort goes.

**Reactivation is cheap.** A single supersession ADR opens active investment in a stewarded domain. The cost of focus is REVERSIBLE in days, not months — the discipline-architecture investment + the model heads + the audit-doc lineage all stay in place.

**ADR landscape post-this-commit**:

| ADR family | Status |
|---|---|
| 0001 (solar IRSAD Stage 1) | IN FOCUS |
| 0007 (substation AndrzejDD Stage 1) | IN FOCUS |
| 0012-0013 (solar + substation Stage 2 frameworks) | IN FOCUS |
| 0017 (substation Stage 2 deferred) | IN FOCUS — escalation paths active |
| 0021 (solar Stage 2 retrospective) | IN FOCUS — diagnostic_a retained for comparison |
| 0005-0006 (agriculture Stage 1 family) | STEWARDSHIP |
| 0008-0011 (methane hyperspectral family) | STEWARDSHIP |
| 0014 + 0018 (agriculture Stage 2) | STEWARDSHIP |
| 0015-0016 (methane hyperspectral Stage 2) | STEWARDSHIP |
| 0019-0020 (methane TDLAS + OGI Stage 1 frameworks) | STEWARDSHIP |
| 0022-0023 (methane TDLAS + OGI Stage 1 deferred selections) | STEWARDSHIP |
| 0024 (methane TDLAS contract pre-design Option α) | STEWARDSHIP (preserved for reactivation) |
| **0025 (this — strategic focus)** | **Accepted; binding** |

**No code changes. No registry changes. No model card changes (those land in follow-on commits).** Pytest 197/197 unchanged. The ADR is the binding strategic-focus artifact.
