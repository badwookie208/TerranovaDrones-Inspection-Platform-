# ADR-0017: Substation component_classifier Stage 2 — selection deferred (Candidate 2 first-pass yielded no corpus)

- **Status**: Proposed — but **NOT a positive selection**. Documents Candidate 2 first-pass outcome + recommends escalation paths.
- **Date**: 2026-06-16
- **Domain**: Electrical substation — `ml/inference/substation/models/component_classifier.py` + Stage 1 head (`-0.2.0-candidate`, AndrzejDD per ADR-0007).
- **Decision-makers**: Platform owner (escalation cost approval); cv-ml agent (search execution + this drafting); compliance agent (per-corpus license verification at any future selection); operator IT lead (per-corpus onboarding + per-tenant DPA execution for Candidate 6).

## Honest scope statement — read first

This ADR was requested as the substation analog of ADR-0016 (methane Stage 2 selection of EMIT V002). The framework-vs-selection discipline established by ADR-0011/0016/etc. expects a selection ADR to identify a SPECIFIC corpus, Phase-A-verified, ready for adapter authoring.

**That outcome did not materialize for substation Stage 2.** ADR-0013's recommended first-pass (Candidate 2 — HuggingFace search for substation thermal datasets) was executed via WebSearch on 2026-06-16; **no specific HuggingFace corpus was identified**. A potentially-Candidate-3-adjacent dataset (Science Data Bank entry: "Infrared Thermal Image Dataset of High Voltage Electrical Power Equipment under Different Operating Conditions"; FLIR C5; 132kV equipment; 5 categories) surfaced in the broader search but is **SPA-rendered / WebFetch-blocked** — same access-mechanism-blocker pattern as PVMD (per ADR-0012 §Decision) + Roboflow (per 61st-follow-up rejection) + Kaggle.

**This ADR therefore does NOT make a positive selection.** It is an honest discipline artifact documenting:
1. The Cand 2 first-pass search outcome (negative).
2. A potentially-Cand-3 corpus exists but is access-blocked from autonomous verification.
3. Cand 4 (EPRI) + Cand 5 (IEEE PES) require operator-side outreach (no autonomous research path).
4. Cand 6 (per-tenant utility) requires DPA execution — same as ADR-0015 framing.

**The substation `component_classifier-0.2.0-candidate` (AndrzejDD; ADR-0007) remains the canonical substation head.** Stage 2 advancement is genuinely blocked on operator/compliance-side work that this ADR cannot perform autonomously.

This is the substation analog of the 47th-follow-up Stanford honest-withdrawal pattern at the candidate-roster level: a framework candidate failed first-pass evaluation; an explicit successor path is documented; no fabricated selection.

## Context

### Source framework

ADR-0013 (substation Stage 2 framework, 2026-06-05) enumerated 7 candidates:

| # | Source | Phase A status per ADR-0013 |
|---|---|---|
| 1 | AndrzejDD (Stage 1 baseline) | Already adopted; not a Stage 2 candidate |
| 2 | HuggingFace `substation thermal` search | "⚠ NOT verified — operator IT lead must enumerate + verify" |
| 3 | Academic publication-accompanying thermal datasets | "⚠ NOT verified — typically requires per-paper outreach + supplementary download" |
| 4 | EPRI Substation Equipment Inspection Imagery | "⚠ NOT verified — operator IT lead must contact EPRI directly" |
| 5 | IEEE PES Substation Equipment Benchmarks | "⚠ NOT verified — IEEE PES committee outreach required" |
| 6 | Per-tenant operator-collected utility O&M thermal | "Per-tenant — DPA addendum + commercial NDA at deployment time" |
| 7 | Continued synthetic augmentation | Generator-bounded; fallback |

ADR-0013 §"Mitigating actions" recommended starting with Candidate 2 (HF search) as "the cheapest first-pass."

### Cand 2 first-pass — executed 2026-06-16

**Search query**: `HuggingFace dataset substation thermal infrared inspection bushing transformer`

**Outcome**: NO specific HuggingFace dataset surfaced. The search returned:
- Industry articles (Fluke / ULIRVISION) on substation thermography
- Academic papers on transformer-bushing IR detection
- A potentially-relevant Science Data Bank entry (see Cand 3 finding below)

**Honest interpretation**: Either (a) HuggingFace Datasets Hub does not currently host a permissively-licensed substation thermal corpus, OR (b) such a corpus exists but doesn't surface via standard web search. Either way, **operator IT lead direct enumeration of HuggingFace Datasets Hub is required** before Candidate 2 can be honestly accepted or rejected. The autonomous-research path is not adequate for Candidate 2.

### Cand 3 partial finding — Science Data Bank corpus identified

The broader WebSearch surfaced:

> **"Infrared Thermal Image Dataset of High Voltage Electrical Power Equipment under Different Operating Conditions"** (`scidb.cn`)
>
> Apparent characteristics (from search snippet, not source-verified):
> - Sensor: FLIR C5 Infrared camera
> - 5 equipment categories: circuit breakers, power transformers, surge arresters, disconnectors, wave trap equipment
> - Voltage level: 132kV
> - Different operating conditions

**Access verification attempt**: WebFetch to `https://www.scidb.cn/en/detail?dataSetId=e416c488169f484485ad7575dcfc43ce` returned no body — SPA-rendered. Same blocker pattern as:
- PVMD Mendeley folder traversal (per ADR-0012 §Decision deferral)
- Roboflow universe pages (per 61st-follow-up Roboflow rejection)
- Kaggle JS-rendered metadata pages (per ADR-0012 §"Rejected / deferred")

**Honest interpretation**: This corpus MAY be a strong Candidate 3 match (covers 4 of the platform's 10 component classes including 3 of the zero-coverage classes per ADR-0013's gap analysis — transformer_radiator likely; bushing implicit in the academic-paper context) BUT autonomous license verification + Phase A inspection is not possible. **Operator browser confirmation is required**. Per the platform's discipline (Roboflow precedent: license must be verbatim on host page; no autonomous workaround), this candidate is **DEFERRED, not selected**.

### Cand 4 (EPRI) + Cand 5 (IEEE PES) — operator outreach required

Per ADR-0013's framing: EPRI and IEEE PES require direct organizational outreach (member access, committee engagement) that the autonomous research path cannot execute. **No autonomous progress possible**.

### Cand 6 (per-tenant) — DPA execution gate

Per-tenant utility O&M thermal data is the long-term anchor for substation `-shadow` advancement (per ADR-0013 §"Negative consequences" + ADR-0015's identical Cand 6 framing for methane). Execution requires:
- Operator IT lead onboarding
- Per-tenant DPA addendum execution
- Per-tenant counsel review for BCSI / CEII implications

**No autonomous progress possible**.

### Cand 7 (synthetic) — available but not Stage 2 advancement

ADR-0013 §"Mitigating actions" notes Cand 7 (synthetic with the 3 zero-coverage classes added) is the immediate fallback for class-coverage extension but stays at `-candidate` because synthetic ≠ real. **Not a Stage 2 advancement candidate**; just a tactical option pending real-data adoption.

---

## Decision

**NO POSITIVE SELECTION.** This ADR records the Cand 2 first-pass outcome (negative) + the access-blocked Cand 3 partial finding + the operator-outreach requirements for Cands 4/5/6, and recommends explicit operator-side actions.

The substation `component_classifier-0.2.0-candidate` (AndrzejDD) remains the canonical substation head. Stage 2 advancement is deferred until at least one of the following lands:

### Recommended escalation paths (priority order)

**1. Cand 3 operator browser confirmation** (LOW cost; HIGH potential value).

The Science Data Bank corpus at `https://www.scidb.cn/en/detail?dataSetId=e416c488169f484485ad7575dcfc43ce` matches the platform's structural needs (5 categories likely covering 3 of the 4 zero-coverage classes; FLIR thermal data; 132kV scale). Operator IT lead opens the page in a real browser, captures the license terms verbatim, and confirms downloadability. If license is permissive (CC-BY or similar) and corpus is downloadable, a Phase A inspection follows + ADR-0017 is superseded by a positive selection ADR.

**Expected outcome paths**:
- License permissive + downloadable → Phase A inspection (per `docs/templates/phase-a-inspection-checklist.md`) → positive selection ADR.
- License unverifiable or commercial-only-by-default → rejection per Roboflow precedent; escalate to Cand 4/5.
- Form-gated / institutional-email-only → defer per PVEL-AD precedent.

**2. HuggingFace Datasets Hub direct enumeration** (LOW cost; uncertain value).

Operator IT lead browses `https://huggingface.co/datasets?search=substation+thermal` directly (JS-rendered; not autonomously verifiable) to confirm/refute the autonomous-search-yielded-nothing finding. If a specific permissively-licensed dataset is found, Phase A inspection follows.

**3. EPRI direct outreach** (MEDIUM cost; uncertain timing).

Per ADR-0013 §Candidate 4 — operator IT lead contacts EPRI's Power Delivery Inspection Imagery program directly to inquire about substation thermal subsets. EPRI typically provides member access with per-engagement licensing terms. Outcome unpredictable.

**4. IEEE PES committee outreach** (MEDIUM cost; uncertain timing).

Per ADR-0013 §Candidate 5 — operator IT lead engages IEEE PES Substation Committee or relevant subcommittee for benchmark availability inquiry.

**5. Cand 6 — per-tenant utility data** (HIGH cost; long-term anchor).

The genuinely-customer-site-grounded path. Requires a substation customer engagement + DPA execution + per-tenant counsel review. Long-term anchor for `-shadow` advancement; not a near-term substitute for Cand 2/3/4/5 public-corpus work.

**6. Cand 7 — synthetic augmentation** (LOW cost; NOT Stage 2 advancement).

If escalation paths 1-5 all stall, the synthetic generator can be extended with the 3 zero-coverage classes (bushing, transformer_radiator, conductor) to mitigate the documented model-card gap WITHOUT claiming Stage 2 advancement. Per ADR-0007's discipline + the 78th-follow-up synthetic-only-`-candidate` convention recognized in the candidate-promotion checklist on 2026-06-15, this extends the existing 0.1.0-candidate-style honesty rather than advancing to 0.2.0 Stage 2.

---

## Consequences

### Positive

- **Honest discipline pattern reinforced**: the substation Stage 2 selection-ADR slot is filled by a deferred-selection document rather than a fabricated positive selection. Mirrors the 47th-follow-up Stanford honest-withdrawal at the candidate-roster level.
- **Operator-side actions made explicit**: the escalation paths above give a future operator IT lead a concrete checklist rather than a vague "do more research."
- **No artifact pollution**: no adapter authored, no trainer authored, no `_external/` data downloaded, no `_version.py` bumped — none of those happen until at least one escalation path produces a Phase A pass.

### Negative

- **Substation Stage 2 doesn't advance in this ADR**. The 3-class coverage gap (`bushing`, `transformer_radiator`, `conductor`) + the thermal-vs-luminance gap from the 67th-follow-up remain open.
- **Framework-vs-selection symmetry is asymmetric across domains** — methane has both framework (ADR-0015) + selection (ADR-0016) ADRs; substation has framework (ADR-0013) + deferred-selection (this ADR-0017). Future operators reading the ADR series should understand the asymmetry is real, not a structural error.
- **Cand 2 (HF search) might still yield a corpus** on operator browser enumeration — the autonomous-search-empty outcome is suggestive but not conclusive. The discipline of "autonomous research path is not adequate" is preserved.

### Mitigating actions

- This ADR's escalation paths (priority 1-6) ARE the mitigating actions.
- The Cand 3 Science Data Bank lead is the lowest-cost potential breakthrough; flagged as priority 1.

---

## Alternatives considered

### A. Draft a positive selection ADR pointing at the Cand 3 Science Data Bank corpus despite SPA-block

**Rejected**. Per the platform's established discipline (Roboflow rejection at 61st-follow-up; PVMD deferral at ADR-0012 §Decision), license-verification-via-host-page is non-negotiable. Selecting a corpus without verbatim license verification would violate honesty pattern #3 (license verbatim verification on host page). The Cand 3 lead is documented as a deferred-investigation path, not a selected candidate.

### B. Author a synthetic-extension adapter + trainer for Cand 7 instead

**Rejected as Stage 2 advancement**. Cand 7 (synthetic) doesn't advance the head beyond its synthetic-only-`-candidate` lineage. Per ADR-0013 + the 78th-follow-up's synthetic-only-`-candidate` convention recognized in the candidate-promotion checklist on 2026-06-15, synthetic extension is a TACTICAL option for closing the documented class-coverage gap but is NOT a Stage 2 advancement. A separate (much lighter) work item could pursue Cand 7 if desired; it doesn't belong in a Stage 2 selection ADR.

### C. Defer authoring ADR-0017 entirely until a Cand 3/4/5 escalation path produces a candidate

**Rejected**. Authoring a deferred-selection ADR NOW captures the search outcome + the access-blocker findings + the explicit escalation paths in one place — usable by future operators. Deferring the ADR would lose the search-outcome record.

### D. Pivot Stage 2 framework — amend ADR-0013

**Rejected for this commit**. ADR-0013's roster is structurally correct; the issue is execution (Cand 2 first-pass failed; Cand 3 access-blocked; Cand 4/5/6 require operator outreach). The framework needs no amendment. A future amendment MIGHT be warranted if Cand 2 (HF search) is permanently deemed unviable — but that's a downstream decision after the Cand 2 operator-browser enumeration recommended above.

---

## Verification

This ADR has no traditional verification (no code, no checkpoint, no adapter). The honesty verification:

1. **Cand 2 search outcome accurately recorded** — the WebSearch was executed 2026-06-16; the result was honestly empty.
2. **Cand 3 access-blocker honestly recorded** — the WebFetch attempt was made; the SPA-block was documented; no fabricated "verified" claim.
3. **Cand 4/5/6 framing matches ADR-0013** — no deviation from the framework's original characterization.
4. **No spurious deliverables**: no adapter committed, no trainer committed, no `_external/` data, no `_version.py` bump, no model card change.

If any future commit cites this ADR as "supporting evidence" for a positive substation Stage 2 adoption, the cite is invalid — this ADR is explicitly NOT a positive selection.

---

## Cross-references

- ADR-0013: substation Stage 2 framework — the roster this ADR's first-pass executed against.
- ADR-0016: methane Stage 2 selection — the positive-selection template this ADR was originally requested to mirror.
- ADR-0007: substation Stage 1 adoption (AndrzejDD) — the head this ADR's deferral preserves at `0.2.0-candidate`.
- 47th-follow-up: Stanford honest-withdrawal — the canonical honest-withdrawal-at-candidate-level precedent.
- 61st-follow-up: Roboflow rejection — the license-verbatim-on-host-page discipline this ADR honors for Cand 3.
- ADR-0012 §Decision: PVMD deferral + Kaggle SPA-block — the access-mechanism-blocker precedent this ADR honors.
- 67th-follow-up: substation retroactive review documenting the 3 zero-coverage classes (`bushing`, `transformer_radiator`, `conductor`) + thermal-vs-luminance gap — the operational motivation Stage 2 was supposed to address.
- 2026-06-15 candidate-promotion checklist §Documentation (gap-#4 closure): synthetic-only-`-candidate` convention recognition — relevant to Cand 7 framing.

---

## Honest scope reminder

**This ADR is a deferred-selection document, NOT a positive selection.** Future operators MUST NOT cite this ADR as authorization for substation Stage 2 adoption. The substation `component_classifier-0.2.0-candidate` (AndrzejDD; ADR-0007) remains the canonical substation head; Stage 2 advancement requires at least one of the escalation paths above to land before a NEW positive selection ADR (ADR-0018 or later) can be drafted.

**Pattern documented for future use**: when a framework's recommended first-pass candidate yields nothing via autonomous research, a deferred-selection ADR is the honest substitute for a fabricated positive selection. This 2026-06-16 work establishes the pattern for substation; the same pattern would apply if agriculture Stage 2 (ADR-0014's roster) hits similar access blockers.

**No code changes. No registry changes. No metric shifts.** Substation head stays at `0.2.0-candidate`. Pytest 197/197 (no code touched). The ADR is the deliverable; nothing else changed.
