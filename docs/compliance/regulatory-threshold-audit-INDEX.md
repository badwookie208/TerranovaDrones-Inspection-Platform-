# Audit-doc follow-up index

Navigation aid for `docs/compliance/regulatory-threshold-audit-2026-05-22.md` (7100+ lines, 78 follow-ups). Established per 79th-follow-up.

The follow-ups span 2026-05-22 → 2026-06-09 in roughly seven phases. Each row points to a line in the audit doc for direct navigation.

## Phase 1 — Initial compliance framework build-out (1st-29th)

`2026-05-22` through `2026-05-23` — security questionnaire / framework documents.

| # | Date | Line | Headline |
|---|---|---|---|
| 1 | 2026-05-22 | 319 | Customer-security-questionnaire gap closure |
| 2 | 2026-05-22 | 379 | Incident response runbook |
| 3 | 2026-05-22 | 408 | ISO/IEC 27001:2022 cross-walk |
| 4 | 2026-05-22 | 441 | Audit log / centralised monitoring |
| 5 | 2026-05-22 | 493 | Data masking |
| 6 | 2026-05-22 | 584 | State breach-notification citations verified |
| 7 | 2026-05-22 | 740 | Per-tenant trigger-surface audit |
| 8 | 2026-05-22 | 847 | EXIF ingest scrub + masking deep-walk + sidecar history pseudonymisation |
| 9 | 2026-05-22 | 882 | Audit-log export masker |
| 10 | 2026-05-22 | 920 | BCP one-pager |
| 11 | 2026-05-22 | 968 | Destruction certificate + scheduled-deletion procedure |
| 12 | 2026-05-22 | 1044 | Cloud-service governance |
| 13 | 2026-05-22 | 1110 | Threat intelligence consumption runbook |
| 14 | 2026-05-22 | 1175 | Access-control policy |
| 15 | 2026-05-22 | 1252 | Independent security review roadmap |
| 16 | 2026-05-22 | 1333 | Authentication-information storage / secrets-manager-of-record |
| 17 | 2026-05-23 | 1404 | Privileged access rights — PAM brokering posture |
| 18 | 2026-05-23 | 1486 | Data leakage prevention — egress-channel framework |
| 19 | 2026-05-23 | 1584 | Vulnerability management framework |
| 20 | 2026-05-23 | 1804 | Change management procedure |
| 21 | 2026-05-23 | 1892 | Monitoring Activities Operator Capability Framework |
| 22 | 2026-05-23 | 1995 | Supplier Relationships Framework |
| 23 | 2026-05-23 | 2091 | Privacy and PII Protection Framework |
| 24 | 2026-05-23 | 2190 | Mutual NDA Template |
| 25 | 2026-05-23 | 2270 | RACI Matrix |
| 26 | 2026-05-23 | 2359 | Quarterly Self-Assessment Runbook |
| 27 | 2026-05-23 | 2450 | Runbook Index |
| 28 | 2026-05-23 | 2526 | IP Rights Framework |
| 29 | 2026-05-23 | 2581 | Succession Plans Framework |

## Phase 2 — Tooling + process polish (30th-33rd)

`2026-05-23` — tooling for change emission, SCA, training scripts.

| # | Date | Line | Headline |
|---|---|---|---|
| 30 | 2026-05-23 | 2658 | Post-Commit Hook — change.merged Auto-Emit |
| 31 | 2026-05-23 | 2692 | Fresh-Resolution Check for SCA Runner |
| 32 | 2026-05-23 | 2787 | Training-Script cfg-Flag Consolidation |
| 33 | 2026-05-23 | 2967 | Training-Script Runtime Smoke Tests |

## Phase 3 — Real-data adoption ADRs landing (34th-36th)

`2026-05-23` — dataset-format ADRs + agriculture Stage 1 selection.

| # | Date | Line | Headline |
|---|---|---|---|
| 34 | 2026-05-23 | 3062 | Pending Dataset-Format Decisions Landed |
| 35 | 2026-05-23 | 3240 | Real-Data Adoption ADRs Landed |
| 36 | 2026-05-23 | 3439 | GWHD Stage 1 First-Adoption ADR Landed (ADR-0006) |

## Phase 4 — Agriculture architectural workstream (37th-46th)

`2026-05-24` through `2026-05-25` — the 6-architecture iteration arc; most produced negative results; established the count-aware loss fix + the final ResNet-18 architectural failure.

| # | Date | Line | Headline |
|---|---|---|---|
| 37 | 2026-05-24 | 3566 | GWHD adapter + training run — FAILED CONVERGENCE |
| 38 | 2026-05-24 | 3607 | Count-aware loss fix + GWHD re-training — CONVERGED |
| 39 | 2026-05-24 | 3659 | Full-corpus GWHD re-run — MORE DATA WAS WORSE |
| 40 | 2026-05-24 | 3704 | λ=0.05 full-corpus retry — NEW CANONICAL |
| 41 | 2026-05-24 | 3767 | Calibration step attempt — VARIANCE DOMINATES BIAS, sidecar NOT written |
| 42 | 2026-05-24 | 3814 | Hungarian-matching per-instance point head — NEGATIVE RESULT |
| 43 | 2026-05-24 | 3865 | Point head retry — bias init slowed drift but didn't fix it |
| 44 | 2026-05-25 | 3927 | Point head retry #3 — OVERSHOT, per-instance approach back-burnered |
| 45 | 2026-05-25 | 3995 | Bayesian density loss — also back-burnered |
| 46 | 2026-05-25 | 4067 | Pretrained ResNet-18 backbone — 6th and final architectural failure |

## Phase 5 — Substation + methane adoption arcs (47th-56th)

`2026-05-25` — Stage 1 selections, the Stanford honest-withdrawal precedent (52nd), ADR-0011 supersession.

| # | Date | Line | Headline |
|---|---|---|---|
| 47 | 2026-05-25 | 4164 | ADR-0007 — Stage 1 substation real-data adoption (AndrzejDD) |
| 48 | 2026-05-25 | 4223 | ADR-0007 adoption complete — component_classifier-0.2.0-candidate PROMOTED |
| 49 | 2026-05-25 | 4370 | ADR-0008 — Methane real-data adoption FRAMEWORK landed |
| 50 | 2026-05-25 | 4464 | ADR-0009 — Methane hyperspectral Stage 1 SELECTION landed |
| 51 | 2026-05-25 | 4553 | ADR-0010 — Methane hyperspectral first-neural-architecture decision |
| 52 | 2026-05-25 | 4633 | **ADR-0009 WITHDRAWN** — Stanford 2024-2025 is ground-truth-ONLY (honesty-pattern 1 trigger) |
| 53 | 2026-05-25 | 4708 | AVIRIS-NG license re-verification — ORNL DAAC distribution is CC0 |
| 54 | 2026-05-25 | 4807 | ADR-0011 drafted — AVIRIS-NG California Stage 1 selection |
| 55 | 2026-05-25 | 4895 | ADR-0011 Phase A inspection — PASS on all three criteria |
| 56 | 2026-05-25 | 4999 | ADR-0011 ADOPTION COMPLETE — hyperspectral_plume_detector-0.2.0-candidate PROMOTED |

## Phase 6 — Cross-distribution held-out evals (57th-60th)

`2026-05-25` — 4-of-4 cross-distribution evidence per domain.

| # | Date | Line | Headline |
|---|---|---|---|
| 57 | 2026-05-25 | 5095 | ADR-0011 EMIT V002 cross-instrument held-out — F1=0.6220 (cross-instrument floor; bias-toward-cores documented) |
| 58 | 2026-05-25 | 5197 | Agriculture cross-team held-out (GWHD train.csv + val.csv) — MAE 1.13 → 1.48 |
| 59 | 2026-05-25 | 5299 | Solar IRSAD cross-sample held-out — class-semantic limitation surfaced |
| 60 | 2026-05-25 | 5376 | Substation cross-split test.zip held-out |

## Phase 7 — Solar Stage 2 architecture revision (61st-65th)

`2026-05-26` through `2026-05-27` — Roboflow rejection, ADR-0012 framework, Stage 2 attempt yielding the 5th honesty pattern.

| # | Date | Line | Headline |
|---|---|---|---|
| 61 | 2026-05-26 | 5470 | Roboflow rejection — no license on host page (honesty-pattern 3 trigger) |
| 62 | 2026-05-26 | 5548 | ADR-0012 — Solar real-data adoption framework drafted |
| 63 | 2026-05-26 | 5650 | Solar Stage 2 cross-team eval — Mendeley 82vzccxb6y (qualitative-only; honesty-pattern 4 trigger) |
| 64 | 2026-05-26 | 5779 | **Solar Stage 2 architecture revision — honest negative (honesty-pattern 5 trigger; 0.3.0a-diagnostic retained)** |
| 65 | 2026-05-27 | 5900 | Reviewer-gate discipline gap + retroactive review fixes |

## Phase 8 — Discipline architecture build-out (66th-78th)

`2026-05-28` through `2026-06-09` — the 9-day arc + framework parity + operational artifacts.

| # | Date | Line | Headline |
|---|---|---|---|
| 66 | 2026-05-28 | 5988 | Platform discipline scorecard (first snapshot; surfaces systemic candidate-promotion reviewer gap) |
| 67 | 2026-05-28 | 6050 | Substation retroactive review fixes (workstream A 1-of-3) |
| 68 | 2026-05-28 | 6128 | Methane retroactive review fixes (workstream A 2-of-3) |
| 69 | 2026-05-28 | 6201 | Agriculture retroactive review fixes (workstream A 3-of-3; closes workstream A) |
| 70 | 2026-05-29 | 6305 | **Critical: detect.py wiring (from_pretrained across 4 domains) + workstream C process control** |
| 71 | 2026-05-30 | 6407 | E2E smoke test validates 70th — validate-after-fixing meta-discipline |
| 72 | 2026-05-31 | 6487 | **Critical: substation RGB→luminance dispatch fix; 4-of-4 e2e** |
| 73 | 2026-06-01 | 6585 | Visible-by-default discipline closure (orchestrator-caught exception capture) |
| 74 | 2026-06-02 | 6668 | Extended smoke-test coverage (6-of-6 multi-modality) |
| 75 | 2026-06-03 | 6779 | Stage-aware discipline refinement; 8-of-8 coverage; TDLAS gap surfaced |
| 76 | 2026-06-04 | 6885 | Platform discipline scorecard refresh (9-day arc close-out) |
| 77 | 2026-06-08 | 6961 | TDLAS defensive contract guard (75th-flagged work; defensive-typed-guard pattern) |
| 78 | 2026-06-09 | 7024 | Phase A inspection checklist (Layer 3 operational artifact) |

## Key cross-reference shortcuts

| What | Where |
|---|---|
| **5 honesty patterns** | 52nd (withdrawal) · Stanford precedent (also 52nd) · 61st (Roboflow) · 63rd (qualitative-only) · 64th (honest-negative) |
| **4 meta-discipline patterns** | 66th (take-stock-after-N) · 70th (cross-domain spot check) · 71st (validate-after-fixing) · 73rd (visible-by-default) |
| **3 operational artifacts** | candidate-promotion-checklist.md (70th + 73rd + 75th) · phase-a-inspection-checklist.md (78th) · smoke_test_detect_e2e.py (71st-75th) |
| **2 Critical inference-layer fixes** | 70th (from_pretrained wiring) · 72nd (RGB→luminance) |
| **2 scorecard snapshots** | 66th (first; 2026-05-28) · 76th (refresh; 2026-06-04) |
| **3 Stage 2 framework ADRs** | ADR-0013 substation (2026-06-05) · ADR-0014 agriculture (2026-06-06) · ADR-0015 methane hyperspectral (2026-06-07) |

## Notes

- This index is a navigation aid, not a substitute for reading the follow-ups. Cross-references in the framework ADRs + the candidate-promotion checklist + smoke test docstring all point at follow-up numbers; this index makes those references navigable.
- Future follow-ups (79th onward) extend the table; the audit doc is the canonical source.
- Line numbers reflect the state at 2026-06-10. Subsequent commits may shift line numbers; the heading text remains stable.
- For a graphical view of the discipline architecture, see `docs/compliance/platform-discipline-scorecard-2026-06-04.md`.
