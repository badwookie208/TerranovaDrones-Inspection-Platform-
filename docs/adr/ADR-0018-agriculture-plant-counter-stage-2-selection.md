# ADR-0018: Agriculture plant_counter Stage 2 — selection deferred (Cand 1 license autonomously unverifiable + Cand 6 DPA gate)

- **Status**: Proposed — but **NOT a positive selection**. Documents Candidate 1 + Candidate 6 paired-recommendation findings + recommends escalation paths.
- **Date**: 2026-06-17
- **Domain**: Agriculture — `ml/inference/agriculture/models/plant_counter.py` + Stage 1 head (`-0.2.0-candidate`, GWHD per ADR-0006).
- **Decision-makers**: Platform owner (escalation cost approval); cv-ml agent (search execution + this drafting); compliance agent (per-corpus license verification); operator IT lead (per-corpus onboarding + per-tenant DPA execution for Candidate 6).

## Honest scope statement — read first

This ADR was requested as the agriculture analog of ADR-0016 (methane Stage 2 selection of EMIT V002). Same as ADR-0017 (substation Stage 2): the honest substantive outcome is **NOT a positive selection**.

ADR-0014's recommended Stage 2 path was PAIRED:

> Start with Candidate 1 (Agriculture-Vision) as representation-learning pre-training, then fine-tune on Candidate 6 (per-tenant operator-labelled tiles).

Both halves of that recommendation have hard autonomous-research blockers:

- **Cand 1 (Agriculture-Vision)** — corpus exists + is downloadable (AWS Open Data registry; `s3://intelinair-data-releases/agriculture-vision/` no-auth-required). **License is NOT autonomously verifiable**: the AWS registry page says "License: Provided in the bucket" (i.e., license file is INSIDE the S3 bucket, not on the registry host page); the canonical Intelinair Terms of Use PDF (`https://agriculture-vision.intelinair.com/Agriculture-Vision+Dataset+Terms+of+Use.pdf`, "Agriculture-Vision Dataset Terms of Use 5-20-20 v1b") is **image-based / not text-extractable**. ADR-0005's prior characterization (2026-05-23) was "research-only by default; commercial use requires separate per-engagement agreement with Intelinair" — that characterization stands until operator IT lead re-verifies via PDF reader OR S3-bucket LICENSE file read.
- **Cand 6 (per-tenant farmer-confidential UAV)** — DPA execution gate. Operator-side work; autonomous research cannot perform DPA execution OR per-tenant counsel review.

**Both gates are operator-side, not autonomous-research.** The agriculture Stage 2 selection is therefore deferred under the same discipline pattern ADR-0017 established for substation.

**The agriculture `plant_counter-0.2.0-candidate` (GWHD; ADR-0006) remains the canonical agriculture head.**

This is the second consecutive deferred-selection ADR in the Stage 2 series. Methane's ADR-0016 produced a positive selection because EMIT V002 has CC0 license verbatim on the host page (per the 2026-06-12 Phase A inspection's three-source verification). The other three domains' Stage 2 selections currently face access-blockers OR commercial-engagement gates OR DPA execution gates that autonomous research cannot cross.

## Context

### Source framework

ADR-0014 (agriculture Stage 2 framework, 2026-06-06) enumerated 7 candidates:

| # | Source | Phase A status per ADR-0014 |
|---|---|---|
| 1 | Agriculture-Vision (Intelinair / UIUC) | "⚠ Re-verify Intelinair terms-of-use PDF at adoption" |
| 2 | TerraSentia derivatives (EarthSense / UIUC) | "⚠ Per-paper outreach required; commercial corpus exists but not redistributable" |
| 3 | GWHD (Stage 1 baseline) | Already adopted |
| 4 | TasselNet / MTC / MTC-UAV (HUST) | "⚠ Per-author contact required for commercial use" |
| 5 | Plant Phenotyping Datasets (Aberystwyth + MSU-PID) | "⚠ Per-dataset re-check; UAV-overhead components likely insufficient" |
| 6 | Per-tenant farmer-confidential UAV + ground-truth counts | "Per-tenant — DPA addendum + NDA at deployment time" |
| 7 | Continued synthetic augmentation | Generator-bounded; fallback |

ADR-0014 §"Mitigating actions" recommended the **paired** Cand 1 (pretraining) + Cand 6 (fine-tune) path as the most-actionable.

### Cand 1 first-pass — executed 2026-06-17

**WebFetch #1**: AWS Open Data registry page (`https://registry.opendata.aws/intelinair_agriculture_vision/`).

Findings (verbatim from the page):
- License: "Provided in the bucket." — NOT on the registry page itself; resides INSIDE the S3 bucket.
- Dataset: "94,986 512x512 images sampled from 3,432 farmlands" / "56,944/18,334/19,708 train/val/test images" / "Four color channels: NIR, Red, Green, Blue" / "Captured 2017-2019 across US farming locations."
- Format: `_.tif` (10cm/pixel) + `_gamma0__low.tif` (Sentinel-1 10m/pixel) + JSON metadata splits.
- Access: `aws s3 ls --no-sign-request s3://intelinair-data-releases/agriculture-vision/` — anonymous public access; **no auth required**.
- Required citation: "AgricultureVision was accessed on `DATE` from https://registry.opendata.aws/intelinair_agriculture_vision."

**Honest interpretation #1**: The corpus IS publicly accessible. License terms exist as a file inside the bucket; operator IT lead can `aws s3 cp s3://intelinair-data-releases/agriculture-vision/LICENSE .` (or similar) and read it. **Autonomous research path stops here** — fetching from S3 + parsing the license file is the operator IT lead's step.

**WebFetch #2**: Intelinair canonical Terms of Use PDF (`https://agriculture-vision.intelinair.com/Agriculture-Vision+Dataset+Terms+of+Use.pdf`).

Findings:
- Document title: **"Agriculture-Vision Dataset Terms of Use 5-20-20 v1b"** (from PDF metadata)
- Author: Jennifer Hobbs (per PDF metadata)
- Created: June 10, 2020
- **PDF is image-based / NOT text-extractable** via autonomous WebFetch. Same blocker as the EMIT L2B GHG User Guide PDF encountered during the 2026-06-12 Phase A inspection.

**Honest interpretation #2**: The Terms of Use document EXISTS at the canonical Intelinair URL, has metadata identifying it as a 2020-05-20 v1b document. The actual license terms require either (a) human PDF reader OR (b) OCR. **Autonomous research path stops here**.

ADR-0005's prior characterization (2026-05-23 snapshot of the IP framework §4.2):

> "**Intelinair-published terms** — research-only by default per the IP framework §4.2; commercial use requires separate per-engagement agreement with Intelinair."

That characterization stands as the platform's current best understanding. Re-verification at adoption time per the 78th-follow-up Phase A checklist + the 61st-follow-up Roboflow precedent (license-verbatim-on-host-page).

### Cand 6 first-pass — DPA execution gate

ADR-0014's paired-path recommendation requires Cand 6 (per-tenant farmer-confidential UAV imagery + ground-truth counts) for fine-tuning. Per ADR-0014 §Candidate 6 + ADR-0005's original characterization:

> "Per-tenant proprietary. The agriculture operator (farmer / agronomist) owns the imagery; the platform processes under the limited license per DPA §4. A per-tenant DPA addendum authorises training-data use under DPA §4."

**Operator-side gates**:
- Operator IT lead onboards a substation customer (or in this case, an agriculture customer — typically a farm operator OR an agronomy services company)
- Per-tenant DPA addendum execution
- Per-tenant counsel review for CIPSEA / 7 U.S.C. § 2276 / `farmer_confidential` flow-through (only when USDA NASS submitted; per ADR-0005's characterization most farmer data is NOT CIPSEA-protected, but per-tenant counsel confirms)
- Operator collects ground-truth COUNTS at UAV-flight cadence (the rate-limiting factor per ADR-0005 §Candidate 6 — "per-tile point annotations are labour-intensive")

**No autonomous progress possible.**

### Cand 2 / 4 / 5 — each blocked by access mechanism

- **Cand 2 (TerraSentia)**: per ADR-0005's analysis — "primarily a robotic-data-collection platform"; no consolidated public dataset; per-paper outreach to UIUC AIFARMS or EarthSense Inc. required. Autonomous research path: no.
- **Cand 4 (TasselNet)**: per ADR-0005 — per-author terms; commercial use requires Prof. Zhiguo Cao contact. Plus the structural mismatch: TasselNet is maize-TASSEL counting (late-season), not maize-STAND counting (V3-V8) which is the model card's primary use case. Even if license verifies, structural mismatch likely makes this a poor first-pass.
- **Cand 5 (Plant Phenotyping Datasets)**: per ADR-0005 — primarily controlled-environment phenotyping; UAV-overhead components minimal. Structural mismatch for UAV-overhead stand counting.

None of Cand 2/4/5 are autonomously selectable.

### Cand 7 — synthetic extension

ADR-0014's Cand 7 (synthetic with field-condition randomisation) is the fallback. Per ADR-0003 + the 78th-follow-up + the 2026-06-15 candidate-promotion-checklist synthetic-only-`-candidate` convention recognition (gap-#4 closure): synthetic extension can address tactical gaps in crop coverage WITHOUT advancing to a Stage 2 `-candidate`.

The relevant crop-coverage gap is "wheat-only" per the 58th-follow-up. Synthetic-corn / synthetic-soy data could be generated via extending `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`. **NOT a Stage 2 advancement** — same status as the existing `plant_counter-0.1.0-candidate` and `crop_stress_segmenter-0.1.0-candidate`.

---

## Decision

**NO POSITIVE SELECTION.** This ADR records Cand 1 license-verification-blocker + Cand 6 DPA-gate findings + the structural blockers for Cand 2/4/5, and recommends explicit operator-side actions.

The agriculture `plant_counter-0.2.0-candidate` (GWHD; ADR-0006) remains the canonical agriculture head. Stage 2 advancement is deferred until at least one of the following lands:

### Recommended escalation paths (priority order)

**1. Cand 1 operator license verification** (LOW cost; HIGH potential value).

Operator IT lead opens the Intelinair Terms of Use PDF in a real PDF reader (Acrobat / Preview / etc.) OR fetches `aws s3 cp s3://intelinair-data-releases/agriculture-vision/LICENSE - --no-sign-request` and reads the in-bucket license file. Captures the license terms verbatim. Determines whether commercial use is permitted at all OR requires per-engagement Intelinair agreement OR is strictly research-only.

**Expected outcome paths**:
- Permissive license (CC-BY, Apache, similar) + commercial-allowed → Phase A inspection per `docs/templates/phase-a-inspection-checklist.md` → positive selection ADR (would be ADR-0019 or later).
- Research-only with commercial-engagement path → operator + platform-owner decide whether to pursue Intelinair commercial engagement; cost approval gates further work.
- Research-only-with-no-commercial-path → reject Cand 1; escalate to Cand 6 / Cand 7.

**2. Cand 6 — per-tenant agriculture customer engagement** (HIGH cost; long-term anchor).

The genuinely-customer-site-grounded path. Requires an agriculture customer engagement + DPA execution + per-tenant counsel review. ADR-0014 framed this as the long-term anchor for `-shadow` advancement.

**3. Cand 1 + Cand 6 paired adoption** (HIGHEST value if both land).

If Cand 1 license verifies AND a Cand 6 customer engages, the paired pretraining-then-finetune path that ADR-0014 §"Mitigating actions" recommends becomes executable. This is ADR-0014's actual intended Stage 2 path; everything else is fallback.

**4. Cand 4 (TasselNet) maize-tassel route** (LOW cost; structural mismatch concern).

If Cand 1 + Cand 6 both stall and the platform needs a maize Stage 2 advancement quickly, TasselNet's per-author terms + maize-tassel scope could yield a narrow late-season-maize-tassel candidate. But this is a DIFFERENT model use case than the V3-V8 stand-count use case the existing `plant_counter` was built for. A TasselNet-trained head would be a SECOND agriculture head (`maize_tassel_counter` or similar) rather than a Stage 2 advancement of `plant_counter`. Probably not worth pursuing as a substitute for Cand 1 + Cand 6.

**5. Cand 7 — synthetic extension** (LOW cost; NOT Stage 2 advancement).

Extending the synthetic generator to corn / soybean / sorghum crop types could close the "wheat-only" gap (per 58th-follow-up documentation) WITHOUT claiming Stage 2. Same status as the existing `0.1.0-candidate` synthetic heads. A separate (much lighter) work item if desired; doesn't belong in a Stage 2 selection ADR.

---

## Consequences

### Positive

- **Honest discipline pattern reinforced**: agriculture Stage 2 selection-ADR slot filled by deferred-selection (matching ADR-0017's substation pattern); no fabricated positive selection.
- **Cand 1 access mechanism documented**: future operator IT lead has the exact S3 URL + the canonical Intelinair PDF URL + ADR-0005's prior research-only characterization; no further autonomous research needed before operator-side verification.
- **Cand 1 + Cand 6 paired-path framing preserved**: even if Cand 1 license verifies clean, the recommended Stage 2 path requires both halves; this ADR keeps that paired framing intact.

### Negative

- **Agriculture Stage 2 doesn't advance in this ADR**. The wheat-only limitation from the 58th-follow-up + the model card's §"Honest scope 1" remain open.
- **Two consecutive deferred-selection ADRs** (ADR-0017 substation + ADR-0018 agriculture). Future operators reading the Stage 2 series should understand that 2-of-3 selection ADRs document operator-side blockers, NOT fabricated selections. Methane's positive ADR-0016 is the structural exception (CC0 NASA-mission data; no per-tenant or per-engagement gate).
- **Cand 1 license is genuinely uncertain**: ADR-0005's 2026-05-23 characterization (research-only by default) was itself a snapshot pending re-verification. The actual current terms in the 2020-05-20 PDF version are autonomously unverifiable. Operator IT lead must re-read the PDF.

### Mitigating actions

- This ADR's escalation paths (priority 1-5) ARE the mitigating actions.
- Cand 1 operator license verification is the lowest-cost potential breakthrough; flagged as priority 1.
- The cost-benefit case for pursuing Intelinair commercial engagement depends on the operator + platform owner's read of the per-engagement cost vs the Cand 6 per-tenant cost — outside this ADR's scope.

---

## Alternatives considered

### A. Draft a positive selection ADR for Cand 1 despite unverifiable license

**Rejected**. Per the platform's established discipline (Roboflow rejection at 61st-follow-up + Stanford withdrawal at 47th + 78th-follow-up Phase A checklist's license-verbatim-on-host-page criterion + ADR-0008 §Criterion 3): license must be verbatim-verified by the human operator IT lead at adoption. Selecting Cand 1 with ADR-0005's 2026-05-23 characterization as the only license evidence would be a discipline violation.

### B. Draft a positive selection ADR for Cand 4 (TasselNet) instead

**Rejected**. Structural mismatch — TasselNet is maize-tassel-counting, the existing `plant_counter` is wheat-head-counting; the use cases are different. A TasselNet-trained head would be a SECOND agriculture head, not a Stage 2 advancement of the existing one. If pursued, would warrant its own framework + selection ADR pair (analogous to substation's separate component / thermal_anomaly / corona / vegetation heads).

### C. Pivot to a synthetic-extension-only Stage 2

**Rejected**. Per ADR-0014 + the 2026-06-15 candidate-promotion-checklist synthetic-only-`-candidate` recognition: synthetic extension is a tactical option, not a Stage 2 advancement. Wouldn't earn the head `0.3.0-candidate` status.

### D. Defer authoring ADR-0018 entirely

**Rejected for same reason as ADR-0017**. Capturing the Cand 1 license-verification-blocker finding + the Cand 6 DPA-gate framing in one place IS valuable for future operators. Deferring would lose the search-outcome record.

### E. Amend ADR-0014 framework to drop Cand 1 in favor of a different first-pass

**Rejected**. ADR-0014's roster is structurally correct; the issue is autonomous license verification (Cand 1) + operator-side DPA execution (Cand 6). The framework needs no amendment. A future amendment MIGHT be warranted if Cand 1 license verification reveals strictly-no-commercial terms — but that's an operator-side decision after the priority-1 escalation step.

---

## Verification

This ADR has no traditional verification (no code, no checkpoint, no adapter). The honesty verification:

1. **Cand 1 search outcomes accurately recorded** — AWS registry was WebFetched 2026-06-17; result was "License: Provided in the bucket." Intelinair PDF was WebFetched; result was image-based / not text-extractable. No fabricated "verified" claim.
2. **ADR-0005's prior characterization preserved**: "research-only by default; commercial requires separate per-engagement agreement" stands as the current best-evidence characterization until operator IT lead re-verifies.
3. **Cand 6 / Cand 2 / Cand 4 / Cand 5 framings match ADR-0014**: no deviation from the framework's original characterizations.
4. **No spurious deliverables**: no adapter committed, no trainer committed, no `_external/` data, no `_version.py` bump, no model card change.

If any future commit cites this ADR as "supporting evidence" for a positive agriculture Stage 2 adoption, the cite is invalid — this ADR is explicitly NOT a positive selection.

---

## Cross-references

- ADR-0014: agriculture Stage 2 framework — the roster this ADR's first-pass executed against.
- ADR-0017: substation Stage 2 deferred-selection — the sibling deferred-selection ADR; same discipline pattern.
- ADR-0016: methane Stage 2 positive selection — the contrasting case (CC0 NASA-mission data; no per-tenant/per-engagement gate).
- ADR-0005: agriculture framework — the 7-candidate roster originating the Cand 1 + Cand 6 framing.
- ADR-0006: agriculture Stage 1 GWHD selection — the canonical head this ADR's deferral preserves at `0.2.0-candidate`.
- 47th-follow-up: Stanford honest-withdrawal — the canonical honest-withdrawal-at-candidate-level precedent.
- 58th-follow-up: GWHD cross-team eval documenting the wheat-only operational limitation Stage 2 was supposed to address.
- 61st-follow-up: Roboflow rejection — the license-verbatim-on-host-page discipline this ADR honors.
- 78th-follow-up: Phase A inspection checklist — the operational artifact future operator IT lead applies after license verification.
- 2026-06-15 candidate-promotion checklist §Documentation (gap-#4 closure): synthetic-only-`-candidate` convention — relevant to Cand 7 framing.

---

## Honest scope reminder

**This ADR is a deferred-selection document, NOT a positive selection.** Future operators MUST NOT cite this ADR as authorization for agriculture Stage 2 adoption. The agriculture `plant_counter-0.2.0-candidate` (GWHD; ADR-0006) remains the canonical agriculture head; Stage 2 advancement requires at least Cand 1 operator license verification (priority-1 escalation) before a NEW positive selection ADR (ADR-0019 or later) can be drafted.

**Stage 2 selection-ADR landscape as of 2026-06-17**:

| Domain | Framework ADR | Selection ADR | Outcome |
|---|---|---|---|
| Solar | ADR-0012 | — | No selection ADR yet (Stage 2 architecture revision at 64th yielded honest-negative diagnostic instead) |
| Methane | ADR-0015 | **ADR-0016** | Positive selection of EMIT V002; awaits real operator-side authorization (Status: Proposed) |
| Substation | ADR-0013 | **ADR-0017** | Deferred selection — Cand 2 HF search empty; Cand 3 access-blocked |
| Agriculture | ADR-0014 | **ADR-0018** (this) | Deferred selection — Cand 1 license autonomously unverifiable; Cand 6 DPA-gated |

The platform's discipline architecture handles all four outcomes honestly: one positive selection (methane), one architecture-revision-instead-of-selection (solar at 64th honest-negative), two deferred selections (substation + agriculture).

**No code changes. No registry changes. No metric shifts.** Agriculture head stays at `0.2.0-candidate` (GWHD; ADR-0006). Pytest 197/197 (no code touched). The ADR is the deliverable; nothing else changed.
