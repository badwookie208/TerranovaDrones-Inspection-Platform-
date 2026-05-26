# Audit-doc follow-up index

Navigation aid for `docs/compliance/regulatory-threshold-audit-2026-05-22.md` (7100+ lines, 78 follow-ups) **plus** the post-78 standalone artifacts that deliberately did NOT add audit-doc follow-up entries (per the 76th-follow-up scorecard's framing of avoiding the audit-doc-as-work-product anti-pattern).

The audit-doc follow-ups span 2026-05-22 → 2026-06-09 in eight phases. Subsequent platform-evolution work (2026-06-10 onward) shipped as standalone artifacts in `docs/adr/` + `docs/compliance/` + `docs/templates/` rather than as new follow-ups; those are listed in §"Post-78 standalone artifacts" below.

This index refresh: 2026-06-30.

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

## Phase 9 — Post-78 standalone artifacts (2026-06-10 onward; NOT in audit doc)

After the 78th-follow-up (Phase A inspection checklist), the platform deliberately shifted to standalone-artifact cadence — framework ADRs, selection ADRs, and operational reports landed as their own files in `docs/adr/` + `docs/compliance/` rather than as new audit-doc follow-up entries. Rationale: the 76th-follow-up scorecard had identified "audit-doc-as-work-product" as an anti-pattern. The post-78 deliverables document themselves through their own cross-references.

**This refresh is the navigation bridge** — future operators searching for these by phrase ("Stage 2 selection", "EMIT V002", "ADR-0016") need this section because the audit doc itself contains nothing post-78.

| Date | Artifact path | Commit | Type | Cross-refs into the audit doc |
|---|---|---|---|---|
| 2026-06-10 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (this file) | `4a3ffd28` | Operational navigation aid | Indexes the 78 prior follow-ups |
| 2026-06-10 | `docs/compliance/regulatory-threshold-audit-2026-05-22.md` (header edit) | `3b1aeb04` | Discovery polish (entry-point link to INDEX + scorecard) | — |
| 2026-06-12 | `docs/compliance/phase-a-emit-v002-2026-06-12.md` | `3fd1aa98` | Phase A inspection — PASS all 4 gates | Cites 53rd · 57th · 78th |
| 2026-06-13 | `docs/adr/ADR-0016-methane-hyperspectral-emit-v002-stage-2.md` | `301944c9` | Stage 2 SELECTION ADR (Status: Proposed) | Cites 47th · 53rd · 55th · 57th · 65th · 68th · 70th · 73rd · 75th · 78th |
| 2026-06-13 | `scripts/adapt_emit_l2bch4plm_to_npz.py` | `8883add4` | EMIT V002 adapter (code) | Inherits 46th · 56th · 65th · 67th · 78th discipline lessons |
| 2026-06-13 | `scripts/train_methane_hyperspectral_emit_v002.py` | `4972cda3` | EMIT V002 trainer (code) | Inherits 65th · 67th · 68th · 70th · 73rd · 75th discipline lessons |
| 2026-06-13 | (trainer fix in same file) | `d517292e` | Tier-gate + log-message fix; surfaced by synthetic stub run | — (no follow-up entry; the fix is documented inline + in commit message) |
| 2026-06-14 | `docs/compliance/emit-v002-bulk-download-authorization-request-2026-06-14.md` | `7ae7dd77` → `102fb7c6` (simulation-recorded) | Authorization request to ADR-0016's 4 decision-makers + record of simulated grant | — |
| 2026-06-15 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 refresh) | `6b4fc7f7` | INDEX refresh — added §"Phase 9 — Post-78 standalone artifacts" + scorecard-staleness annotation | Audit-trail review gap #1 closure |
| 2026-06-15 | `docs/compliance/platform-discipline-scorecard-2026-06-15.md` | `2751769f` | THIRD scorecard snapshot — supersedes 76th; documents post-76 cadence + simulation-vs-real boundary + workstream-B framework parity (4-of-4) + methane Stage 2 procedurally-complete-operationally-not | Audit-trail review gap #3 closure |
| 2026-06-15 | `docs/templates/candidate-promotion-checklist.md` (§Code item 1 dual-path) | `6ab69313` | Permits EITHER `docs/reviews/<domain>-promotion-review-<DATE>.md` OR inline-in-audit-doc convention | Audit-trail review gap #2 closure |
| 2026-06-15 | `docs/templates/candidate-promotion-checklist.md` (§Documentation synthetic-only-candidate recognition) | `95ac144f` | Recognizes the synthetic-only-`-candidate` convention used by ogi_plume_unet + crop_stress_segmenter | Audit-trail review gap #4 closure |
| 2026-06-16 | `docs/adr/ADR-0017-substation-component-classifier-stage-2-selection.md` | `a87b4ee3` | Stage 2 deferred-selection ADR — Cand 2 HF search empty; Cand 3 SPA-blocked. NOT a positive selection. | Cites 47th · 61st · ADR-0012 §Decision + 67th gap context |
| 2026-06-17 | `docs/adr/ADR-0018-agriculture-plant-counter-stage-2-selection.md` | `493a576a` | Stage 2 deferred-selection ADR — Cand 1 license autonomously unverifiable (PDF image-based; S3-LICENSE in-bucket); Cand 6 DPA-gated. NOT a positive selection. | Cites 47th · 58th · 61st · 78th |
| 2026-06-17 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 second refresh) | `4b1504f8` | INDEX refresh — Phase 9 extended with 7 new rows (4 audit-trail-review gap closures + ADR-0017 + ADR-0018) + key-cross-reference shortcuts updated | — |
| 2026-06-18 | `docs/adr/ADR-0019-methane-tdlas-stage-1-framework.md` | `213a18df` | Stage 1 framework ADR for the TDLAS sensor type (parallel to ADR-0015 at Stage 1; addresses 75th + 77th contract-gap flags). 7 candidates + 3-option contract reconciliation (α/β/γ). 47th-follow-up Stanford withdrawal precedent reversal: METEC ground-truth-only MAY be the data for TDLAS. Framework, not selection. | Cites 47th · 75th · 77th · 78th · ADR-0008 · ADR-0009 · ADR-0010 · ADR-0011 · ADR-0015 · ADR-0016 |
| 2026-06-18 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 third refresh) | `22d7109c` | INDEX refresh — Phase 9 extended with 2 new rows (self-reference + ADR-0019) + new "Stage 1 framework ADRs" cross-reference row | — |
| 2026-06-18 | `docs/adr/ADR-0020-methane-ogi-stage-1-framework.md` | `d1ec08bb` | Stage 1 framework ADR for the OGI sensor type (same-day pair with ADR-0019). 7 candidates + explicit Route A (fine-tune synthetic candidate) vs Route B (train from scratch) decision. 47th-follow-up Stanford withdrawal precedent applied for the third time — establishes per-sensor-type verdict-differentiation pattern. OGI advances FROM `0.1.0-candidate` (synthetic-only per 2026-06-15 convention), NOT scaffold. Framework, not selection. | Cites 47th · 64th · 75th · 78th · ADR-0008 · ADR-0009 · ADR-0010 · ADR-0011 · ADR-0015 · ADR-0016 · ADR-0019 · 2026-06-15 synthetic-only-candidate convention |
| 2026-06-18 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 fourth refresh) | `77065c69` | INDEX refresh — Phase 9 +2 rows (ADR-0020 + self-reference) + Stage 1 framework parity note for methane | — |
| 2026-06-18 | `docs/adr/ADR-0021-solar-hotspot-stage-2-selection.md` | `3fba29c8` | **Solar Stage 2 selection — retrospective documentation of the 64th-follow-up architecture-revision honest-negative outcome (5th honesty pattern); establishes the THIRD Stage 2 selection ADR pattern**. Two-part: (1) architecture revision attempted → `hotspot_unet-0.3.0a-diagnostic.pt` retained per 5th honesty pattern + `_version.py` UNTOUCHED; (2) corpus adoption (Mendeley + HF + per-tenant) DEFERRED parallel to ADR-0017/0018. Status: Accepted (retrospective). Closes the four-domain Stage 2 ADR-layer parity. | Cites 59th · 61st · 63rd · 64th · ADR-0001 · ADR-0010 · ADR-0012 · ADR-0013-0018 + `honest_negative_diagnostic_retention.md` user-memory |
| 2026-06-18 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 fifth refresh) | `6d1767df` | INDEX refresh — Phase 9 +2 rows (ADR-0021 + self-reference) + Stage 2 SELECTION ADRs row updated 3 → 4 with honest-negative pattern + "5 honesty patterns" row updated to show each pattern now has ADR-layer artifact | — |
| 2026-06-19 | `docs/adr/ADR-0022-methane-ogi-stage-1-selection.md` | `e6fdc3c5` | **OGI Stage 1 selection — DEFERRED** (third deferred-selection application after ADR-0017 + ADR-0018; first Stage-1-layer deferred selection). 2026-06-19 autonomous research pass: Cand 1 METEC HTTP 403 / Cand 2 NIST not surfaced / Cand 3 MDPI QOGI Singh 2024 HTTP 403 / Cand 4 commercial EULA blocker / Cand 5 EDF MethaneSAT **structural non-fit** (gridded emission estimates ≠ temporal OGI video stacks). 47th-follow-up Stanford withdrawal precedent applied for FOURTH time across the platform. | Cites 47th · ADR-0008 · ADR-0011 · ADR-0017 · ADR-0018 · ADR-0019 · ADR-0020 · ADR-0021 · 2026-06-15 convention |
| 2026-06-19 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 sixth refresh) | `64d0a546` | INDEX refresh — Phase 9 +2 rows (ADR-0022 + self-reference) + "Stage 2 SELECTION ADRs" row generalized to "5 selection-layer ADRs across the platform" | — |
| 2026-06-19 | `docs/adr/ADR-0023-methane-tdlas-stage-1-selection.md` | `fd7cbd5e` | **TDLAS Stage 1 selection — DEFERRED** (fourth deferred-selection; **first SAME-DAY PAIR with ADR-0022** across the platform). TDLAS-specific autonomous research: Cand 3 Albertson 2015 Data.gov URL HTTP 404 (URL stale; was the most-promising autonomous lead); Cand 5 EPA Subpart W license-not-verbatim + aggregation-level concern. Cand 1/2/4 findings cost-amortized from ADR-0022. 47th-follow-up Stanford withdrawal precedent applied for FIFTH time. Option α/β/γ contract-reconciliation pick from ADR-0019 stays deferred. 77th-follow-up contract gap remains open. | Cites 47th · 75th · 77th · 78th · ADR-0008 · ADR-0011 · ADR-0017 · ADR-0018 · ADR-0019 · ADR-0020 · ADR-0022 · 2026-06-15 convention |
| 2026-06-19 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 seventh refresh) | `2e58a0c3` | INDEX refresh — Phase 9 +2 rows (ADR-0023 + self-reference) + selection-layer ADR row 5 → 6 with same-day-paired annotation | — |
| 2026-06-20 | `docs/adr/ADR-0024-methane-tdlas-contract-reconciliation-pre-design.md` | `1f55e907` | **TDLAS contract-reconciliation PRE-DESIGN ADR** — picks Option α from ADR-0019's three options (extractor produces GeoDataFrame; orchestrator forwards; head consumes unchanged). Establishes the pre-design ADR pattern; closest sibling ADR-0010. Closes 77th-follow-up at the design layer; implementation lands at Stage 1 adoption time. Documents canonical TDLAS GeoDataFrame schema + migration plan. No code changes. | Cites 75th · 77th · ADR-0008 · ADR-0010 · ADR-0019 · ADR-0023 · M2 single-source-of-truth lesson |
| 2026-06-21 | `docs/adr/ADR-0025-platform-focus-solar-substation.md` | `84c5d354` | **Platform focus pivot — solar + substation IN FOCUS; methane + agriculture STEWARDSHIP MODE**. First platform-wide prioritization ADR (all prior ADRs are domain-specific + layer-specific). Status: Accepted; binding for capacity allocation. Strategic reasoning: time-to-revenue + 70% stack overlap + utility customer overlap. Reactivation: single supersession ADR. No code changes; no `_version.py` changes; no head retirement. | Cites ADR-0001 · ADR-0005-0006 · ADR-0007-0024 · CLAUDE.md four-domain framing |
| 2026-06-21 | `ml/cards/oil_gas/methane/*.md` + `ml/cards/agriculture/*.md` (6 cards) | `0b6dc989` | Stewardship-status callout added to all 6 methane + agriculture model cards per ADR-0025. Each card carries a one-block notice + cross-references to ADR-0025 + the relevant per-card ADRs. No promotion paths invalidated. | — |
| 2026-06-21 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 eighth refresh) | `e220f8b7` | INDEX refresh — Phase 9 +5 rows (ADR-0024 + ADR-0025 + cards + 2 self-references) + 2 new cross-ref shortcuts (Strategic focus pivot + Pre-design ADR pattern) + scorecard timeline rewritten | — |
| 2026-06-21 | `docs/compliance/platform-discipline-scorecard-2026-06-21.md` | `3d76c47a` | **FOURTH platform-discipline scorecard** — documents ADR-0025 strategic focus pivot as dominant theme. New "Focus" column on the domain matrix; new column 12 (Stage 1 selection layer); new workstream E (strategic focus operationalization; closed same-day). Two new patterns documented (not promoted to Layer 2): strategic-focus-via-ADR + pre-design ADR pattern (ADR-0010 + ADR-0024 family). Supersedes 3rd on dominant-theme axis. | — |
| 2026-06-21 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 ninth refresh) | `8c92e88b` | INDEX refresh — Phase 9 +2 rows (4th scorecard explicit row + self-reference) | — |
| 2026-06-22 | `docs/adr/ADR-0026-flight-ops-module-scaffold-dji-msdk.md` + `flight_ops/*` + `tests/test_flight_ops_scaffold.py` | `e344adb7` | **First IN-FOCUS forward-engineering work post-strategic-pivot**. ADR-0026 + greenfield `flight_ops/` package (Mission + Waypoint + GimbalAction + TelemetryRecord contracts + DJI MSDK adapter SCAFFOLD raising NotImplementedError). 26 new tests pass (pytest 197 → 223). Vendor-adapter pattern mirrors ML head pattern; sibling-domain isolation preserved. Forward work: targets/ + geofence + Skydio/MAVLink adapters + DJI MSDK candidate-stage implementation (companion app OR Cloud API). | Cites ADR-0008 · ADR-0012/13 · ADR-0017/21 · ADR-0025 · CLAUDE.md flight-ops agent |
| 2026-06-22 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 tenth refresh) | `99a5274a` | INDEX refresh — Phase 9 +2 rows (ADR-0026 + flight_ops scaffold + self-reference) + new "Flight-ops layer" cross-reference shortcut | — |
| 2026-06-22 | `flight_ops/targets/solar_array.py` + `flight_ops/targets/__init__.py` + `tests/test_flight_ops_targets.py` | `1f94f64f` | **First asset → Mission planner** per ADR-0026 §"Forward work" Priority 1. `SolarArrayMissionSpec` + `build_solar_array_mission()`. Inputs: GeoJSON Polygon boundary + altitude/overlap/FOV/speed + identifiers. Implementation: parse boundary → project to local UTM (auto-pick zone via centroid lon/lat; handles north + south hemisphere) → compute swath-driven row spacing → generate boustrophedon endpoints → project back to WGS84 → emit Mission with nadir gimbal + interval_2s capture + buffered geofence. 25 new tests; pytest 223 → 248. | Inherits ADR-0026 (no separate ADR; bounded asset-planner under existing framework). Forward work documented in module docstring: sun-azimuth-aware row orientation + per-row yaw lock + hover-at-anomaly + battery-aware segmentation. |
| 2026-06-22 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 eleventh refresh) | `b0e01f8d` | INDEX refresh — Phase 9 +2 rows (solar_array target + self-reference); flight-ops cross-reference row extended | — |
| 2026-06-22 | `flight_ops/targets/substation.py` + `tests/test_flight_ops_targets_substation.py` | `93d77e9d` | **Second asset → Mission planner** — STRUCTURALLY DIFFERENT from solar_array (discrete components + hover-and-shoot + oblique gimbal + single_shot vs continuous grid + nadir + interval). `SubstationInspectionTarget` + `SubstationMissionSpec` + `build_substation_mission()`. Per-target inputs: drone position + component position + component_kind (7 kinds) + voltage_kv + bay_id. Implementation: geodesic bearing (pyproj.Geod WGS84) + 3D-derived gimbal pitch + bay polygon union → UTM-buffered geofence. NERC CIP classification intent recorded per ADR-0013. 30 new tests; pytest 248 → 278. | Inherits ADR-0026; references ADR-0013 (NERC CIP intent) + NETA MTS-2019 Table 100.18 + ISO 18434-1 §5.2 |
| 2026-06-22 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 twelfth refresh) | `37f742f2` | INDEX refresh — Phase 9 +2 rows (substation target + self-reference); flight-ops cross-reference row updated with both planners + 81-test daily total | — |
| 2026-06-23 | `flight_ops/geofence.py` + `tests/test_flight_ops_geofence.py` | `f3965f05` | **Geofence + LAANC airspace utilities** per ADR-0026 §"Forward work" Priority 1. Four capabilities: (1) `is_point_in_geofence` with optional meter-scale buffer (UTM-projected); (2) `validate_mission_against_geofence` returns waypoint-level violations; (3) `union_polygons_buffered` factors out the UTM-buffer pattern from solar/substation; (4) LAANC interface — `LaancAirspaceLookup` ABC + `StubLaancLookup` (400ft Part 107 default) + `FaaUasFacilityMapLookup` SCAFFOLD raising NotImplementedError + `validate_mission_against_laanc` ceiling check. 27 new tests; pytest 278 → 305. | Inherits ADR-0026 §"Forward work" |
| 2026-06-23 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 thirteenth refresh) | `9eda3608` | INDEX refresh — Phase 9 +2 rows (geofence + self-reference); flight-ops cross-reference row updated to span 2 days + 108-test total | — |
| 2026-06-23 | `flight_ops/adapters/skydio.py` + registry entry in `_version.py` + tests | `73dc8e6b` | **Second vendor adapter scaffold** under ADR-0026's vendor-adapter pattern. `SkydioExporter` mirrors `DjiMsdkExporter` shape (NotImplementedError on serialize + parse_telemetry). Structurally simpler than DJI (Skydio Cloud API is REST-able directly from Python; no Android/iOS shim). Candidate-stage gated on operator-side Skydio Enterprise subscription + per-tenant DPA. Registry: `skydio_exporter-0.1.0-scaffold`. 8 new tests; pytest 305 → 313. | Inherits ADR-0026 — no new ADR for incremental vendor adapter. |
| 2026-06-23 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 fourteenth refresh) | `1e58ccca` | INDEX refresh — Phase 9 +2 rows (Skydio adapter + self-reference); flight-ops cross-reference row updated for two adapters + 116-test 2-day total | — |
| 2026-06-23 | `flight_ops/adapters/mavlink.py` + registry entry in `_version.py` + tests | `01597f0d` | **Third vendor adapter scaffold** — STRUCTURALLY DISTINCT (open protocol vs single-vendor SDK). `MavlinkExporter` spans PX4 + ArduPilot + commercial autopilots. Candidate-stage gates: explicit dialect selection (PX4 vs ArduPilot — mission item semantics differ) + library choice (pymavlink BSD/LGPL vs dronekit Apache 2.0) + telemetry link (UDP/serial/TCP). Registry: `mavlink_exporter-0.1.0-scaffold`. 8 new tests; pytest 313 → 321. **Three-adapter scaffold layer complete** — covers commercial cloud-API (DJI + Skydio) + open-protocol (MAVLink) integration models. | Inherits ADR-0026 |
| 2026-06-23 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 fifteenth refresh) | `51978e65` | INDEX refresh — Phase 9 +2 rows (MAVLink adapter + self-reference); flight-ops cross-reference row updated for three adapters + 124-test 2-day total | — |
| 2026-06-24 | `tnv/flight_ops.py` + `tests/test_tnv_flight_ops.py` | `ad4ccb37` | **Flight-ops publishability gate** — integrates `flight_ops/` with the platform's `tnv/` deliverable-discipline pattern. Structurally distinct from other `tnv/` files (runs BEFORE mission upload, not after data ingestion). Three gates: (1) adapter stage — scaffold BLOCKED / candidate+shadow PUBLISHABLE with warning / prod CUSTOMER-DELIVERABLE; (2) geofence — blocks regardless of stage; (3) LAANC — blocks regardless of stage (skipped when no lookup supplied). `Exporter` Protocol + `FlightOpsPublishabilityResult` dataclass + `PublishabilityError` exception + `validate_mission_for_upload()` + `serialize_or_raise()` convenience wrapper. Real DJI MSDK adapter test verifies gate blocks it at scaffold. 20 new tests; pytest 321 → 341. | Inherits ADR-0026 + ADR-0025 |
| 2026-06-24 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 sixteenth refresh) | `4c635691` | INDEX refresh — Phase 9 +2 rows (tnv/flight_ops + self-reference); flight-ops cross-reference row updated to span 2026-06-22 → 2026-06-24 + 144-test 3-day total | — |
| 2026-06-24 | `compliance/frameworks/nerc_cip_customer_playbook.md` + `docs/adr/ADR-0027-nerc-cip-customer-playbook.md` | `8ce50bf9` | **NERC CIP customer playbook v1.0 + ADR-0027** — Priority 2 of ADR-0025's reallocated capacity targets. First compliance-framework-layer commit post-strategic-pivot. Consolidates pre-existing NERC CIP touchpoints (mission spec / extraction / detection / publishability gate) into single customer-facing artifact. 11 sections + cross-references: scope + classification model (BCSI/CEII/public/unknown) + 10-step customer onboarding flow + canonical CIP-005/007/011/008/013/014 questionnaire responses + per-tenant DPA NERC CIP fields + platform control surfaces + audit trail availability + incident response (1-4-24 hour windows; exceeds FERC Order 887 minimums) + US-only data residency default + right-to-audit (annual) + review cadence. CIP-014-listed substations default to CEII. ADR-0027 records strategic posture decisions encoded. No code touched; pytest 341/341 unchanged. | Cites ADR-0013 · 0017 · 0025 · 0026 + 1st audit-doc follow-up (CAIQ) + supplier-relationships + DPA template + incident-response runbook + control surfaces in flight_ops/thermography/ml.inference/tnv |
| 2026-06-24 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 seventeenth refresh) | `def9c389` | INDEX refresh — Phase 9 +2 rows (NERC CIP playbook + ADR-0027 + self-reference); new "NERC CIP customer playbook" cross-reference shortcut | — |
| 2026-06-25 | `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` + `docs/adr/ADR-0028-solar-per-tenant-onboarding-playbook.md` | `8b22837e` | **Solar per-tenant onboarding playbook v1.0 + ADR-0028** — Priority 3 of ADR-0025's reallocated capacity targets. Second compliance-framework-layer commit post-strategic-pivot; companion to ADR-0027's NERC CIP playbook. Together cover IN-FOCUS domain pair customer-onboarding surface. 11 sections mirroring NERC CIP playbook structure: solar utility-scale + commercial scope + NERC CIP overlay (§1.3) invocation for rare utility-scale + 3-tier classification (commercial_confidential/public/unknown) + 10-step onboarding (3-5 weeks; faster than NERC CIP's 4-8) + IEC TS 62446-3 + ASTM E2848 honest-scope caveat + per-tenant DPA 12 fields + 24/48-hour incident windows + US-only data residency default. Honest disclosure of ADR-0021's 4.07% class-semantic limitation at customer attestation time. NERC CIP overlay invocation rule: stricter control wins. No code touched; pytest 341/341 unchanged. | Cites ADR-0001 · 0012 · 0021 · 0025 · 0026 · 0027 + 59th audit-doc follow-up + IEC TS 62446-3 + ASTM E2848 + Part 107 + NDAA Section 1709 |
| 2026-06-25 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 eighteenth refresh) | `84fcc27d` | INDEX refresh — Phase 9 +2 rows (solar playbook + ADR-0028 + self-reference); new "Solar per-tenant onboarding playbook" cross-reference shortcut | — |
| 2026-06-26 | `compliance/runbooks/substation_per_tenant_dpa_flow.md` + `docs/adr/ADR-0029-substation-per-tenant-dpa-flow.md` | `90e3ff63` | **Substation per-tenant DPA flow runbook v1.0 + ADR-0029** — Priority 4 of ADR-0025's reallocated capacity targets. Third compliance-track commit post-strategic-pivot. PROCEDURAL companion to ADR-0027's NERC CIP playbook (playbook = customer-facing reference; runbook = operator-IT-lead procedure). 8 sections + 9-step flow + 7-party RACI matrix + 5 documented edge cases. Strategic procedural decisions: SHARED/SILOED/NO-TRAINING Cand 6 data use patterns (default SILOED for any BCSI/CEII portfolio); compliance agent posture-consistency review at Step 3; escalation-to-platform-owner triggers at Step 5; honest scope: platform does NOT provide NERC CIP attestations. 8-12 week total timeline. No code touched; pytest 341/341 unchanged. | Cites ADR-0013 · 0017 · 0025 · 0026 · 0027 · 0028 + 1st/2nd/7th/22nd audit-doc follow-ups |
| 2026-06-26 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 nineteenth refresh) | `a6978bd1` | INDEX refresh — Phase 9 +2 rows (substation DPA runbook + self-reference); 2 new key-cross-reference shortcuts ("Substation per-tenant DPA flow runbook" + "ADR-0025 strategic-pivot progress" 4-of-6) | — |
| 2026-06-27 | `geo/_version.py` + `geo/pipelines/contracts.py` + `geo/pipelines/<solar/substation>/orthomosaic.py` + `geo/pipelines/tile_pyramid.py` + `docs/adr/ADR-0030-geo-pipeline-scaffold.md` + tests | `90bf9ea5` | **Geo pipeline scaffold + ADR-0030** — Priority 5 of ADR-0025's reallocated capacity targets. Second engineering-track commit post-strategic-pivot. Extends pre-existing `geo/` package (transform + metrics + utm + rasterise + export stubs) with: pipeline-version registry (mirrors flight_ops/_version.py + ml/inference/<domain>/_version.py); BoundingBox + Capture + Orthomosaic + TilePyramid data contracts; SolarOrthomosaicStitchingPipeline + SubstationOrthomosaicStitchingPipeline scaffold classes (NotImplementedError pointing at vendor-tool integration gates); domain-agnostic TilePyramidPipeline scaffold. Stewardship callouts added to oil_gas + agriculture pipeline subpackages per ADR-0025. 40 new tests; pytest 341 → 381. Substation pipeline scaffold's NotImplementedError explicitly cites NERC CIP classification flow concern per ADR-0027 + ADR-0029. | Cites ADR-0025 · 0026 · 0027 · 0028 · 0029 + CLAUDE.md repo layout |
| 2026-06-27 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 twentieth refresh) | `583f7b1e` | INDEX refresh — Phase 9 +2 rows (geo pipeline scaffold + self-reference); strategic-pivot-progress row 4 → 5 of 6 | — |
| 2026-06-28 | `frontend/customer_view.py` + `frontend/auth.py` + `docs/adr/ADR-0031-customer-facing-review-ui-scaffold.md` + tests | `cb019ee1` | **Customer-facing review UI scaffold + ADR-0031** — Priority 6 of ADR-0025's reallocated capacity targets. **FINAL strategic-pivot priority — closes the 6-priority arc**. Third engineering-track commit. Extends pre-existing operator-facing `frontend/app.py` (single-tenant local-laptop) with: CustomerViewPolicy frozen dataclass (4 strict-by-default gates); pure-utility filter functions; customer_view_summary (does NOT expose model_version); AuthenticatedSession + Authenticator ABC + StubAuthenticator (warns) + OidcAuthenticator/SamlAuthenticator scaffolds. Strategic posture: exclude_scaffold + exclude_diagnostic_artifacts (preserves ADR-0021 5th honesty pattern at customer-view layer) + nerc_cip_only_public (ADR-0027 §6.4) + tenant_isolation_required (working agreement #2). 39 new tests; pytest 381 → 420. No code touched in existing frontend modules. | Cites ADR-0021 · 0025 · 0026 · 0027 · 0028 · 0029 · 0030 + working agreement #2 |
| 2026-06-28 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 twenty-first refresh) | `d4b5817d` | INDEX refresh — Phase 9 +2 rows (customer-facing UI scaffold + self-reference); strategic-pivot row renamed "ARC COMPLETE" 6 of 6 | — |
| 2026-06-29 | `docs/compliance/platform-discipline-scorecard-2026-06-29.md` | `52c896d4` | **FIFTH platform-discipline scorecard** — documents post-pivot 7-day execution arc (ADR-0025 → ADR-0026 through ADR-0031). 2 NEW patterns documented (not promoted to Layer 2): scaffold-tier-everywhere (4 platform layers; same ladder + same NotImplementedError-with-ADR-pointer discipline) + per-tenant-DPA-as-config (customer-facing behavior parameterized via DPA addendum rather than per-tenant code). New Column 11 (Customer-view ready) on the domain × discipline matrix; IN FOCUS domains ready for first customer engagement. Workstream F (Strategic-pivot 6-priority execution) marked CLOSED. Operational completeness checkpoint: READINESS, NOT REVENUE. Test trajectory: 197 → 420 across 7 days. Supersedes 4th scorecard (2026-06-21) on dominant-theme axis. | — |
| 2026-06-29 | `docs/compliance/regulatory-threshold-audit-INDEX.md` (Phase 9 twenty-second refresh) | `e853b940` | INDEX refresh — Phase 9 +2 rows (5th scorecard + self-reference); scorecard timeline rewritten | — |
| 2026-06-30 | `docs/reviews/post-pivot-7-day-arc-review-2026-06-30.md` | `9fafbfed` | **Reviewer-agent findings on the 7-day arc** (ADRs 0026-0031 + engineering code + compliance frameworks). Per working agreement #7 + 2026-06-15 candidate-promotion-checklist dual-path amendment. Verdict: APPROVE WITH NITS — arc COMPLETE declaration supported; candidate-stage promotion blocked until 3 MAJOR items addressed. 0 CRITICAL, 3 MAJOR (all same pattern: scaffold pre-validation absent before NotImplementedError — geo orthomosaic stitchers, FaaUasFacilityMapLookup, 3 vendor adapters), 5 MINOR, 3 DISCIPLINE-ARCHITECTURAL observations, 7 POSITIVE observations. Two recommended dispositions: Path A short follow-up commit fixing 3 MAJOR / Path B add scaffold-pre-validation clause to candidate-promotion-checklist + defer fixes to promotion-time. | Cites ADRs 0025-0031 · 5th scorecard · working agreements #2 + #7 · 2026-06-15 dual-path amendment |

**Critical context the audit doc does NOT capture (read this if you're auditing the Stage 2 workstream)**:

- ADR-0016 status remains **Proposed** — the simulated authorization (`102fb7c6`) was explicitly labeled as simulation; no real bulk download, adapter run, or training run occurred.
- The smoke runs documented under `d517292e` used synthetic gaussian stubs, NOT real EMIT V002 data.
- The methane head registry remains `hyperspectral_plume_detector-0.2.0-candidate` (AVIRIS-NG Stage 1) — Stage 2 was framework-then-selection-then-simulated-authorization, never adoption.
- The discipline-pattern outcome of this workstream IS valuable (full lifecycle exercised on real artifacts); the operational outcome is NOT (zero real-data Stage 2 training).

## Key cross-reference shortcuts

| What | Where |
|---|---|
| **5 honesty patterns** (each now with an ADR-layer artifact post-2026-06-18) | 52nd (withdrawal; ADR-0009→ADR-0011) · Stanford precedent (also 52nd; cited across ADR-0011/0019/0020) · 61st (Roboflow; cited in ADR-0012/0021) · 63rd (qualitative-only; cited in ADR-0021) · 64th (honest-negative; **ADR-0021**) |
| **4 meta-discipline patterns** | 66th (take-stock-after-N) · 70th (cross-domain spot check) · 71st (validate-after-fixing) · 73rd (visible-by-default) |
| **3 operational artifacts (templates + tools)** | `candidate-promotion-checklist.md` (70th + 73rd + 75th) · `phase-a-inspection-checklist.md` (78th) · `scripts/smoke_test_detect_e2e.py` (71st-75th) |
| **2 Critical inference-layer fixes** | 70th (from_pretrained wiring) · 72nd (RGB→luminance) |
| **3 scorecard snapshots** | 66th (first; 2026-05-28) · 76th (refresh; 2026-06-04; stale) · `platform-discipline-scorecard-2026-06-15.md` (third; current) |
| **4 Stage 2 framework ADRs** (one per domain) | ADR-0012 solar (62nd) · ADR-0013 substation (2026-06-05; no follow-up) · ADR-0014 agriculture (2026-06-06; no follow-up) · ADR-0015 methane hyperspectral (2026-06-07; no follow-up) |
| **6 selection-layer ADRs across the platform** (1 positive · 4 deferred · 1 honest-negative; **two same-day-paired Stage 1 deferred selections 2026-06-19**) | ADR-0016 methane-hyperspectral Stage 2 positive (Proposed; pending real auth) · ADR-0017 substation Stage 2 deferred · ADR-0018 agriculture Stage 2 deferred · ADR-0021 solar Stage 2 retrospective honest-negative · ADR-0022 methane-OGI Stage 1 deferred · **ADR-0023 methane-TDLAS Stage 1 deferred** (same-day-paired with ADR-0022 — paired-framework → paired-deferred-selection pattern) |
| **Stage 1 framework ADRs (sensor-type-specific)** | ADR-0008 methane multi-head framework (49th; broad framework covering OGI + TDLAS + hyperspectral) · ADR-0019 methane TDLAS Stage 1 framework (2026-06-18; addresses 75th + 77th contract-gap flags; first scaffold-mode head to get a Stage 1 framework ADR) · ADR-0020 methane OGI Stage 1 framework (2026-06-18; same-day pair with ADR-0019; advances FROM synthetic-only `0.1.0-candidate`; Route A vs B decision) · **methane domain reaches Stage 1 framework parity across all three sensor types post-2026-06-18** |
| **4 audit-trail review gaps from 2026-06-15** | All 4 closed same-day: #1 INDEX (`6b4fc7f7`) · #2 promotion-review-file (`6ab69313`) · #3 scorecard (`2751769f`) · #4 synthetic-only-`-candidate` convention (`95ac144f`) |
| **All four heads at `-candidate`** | unchanged across the entire post-78 work — `_version.py` registry has zero updates since 2026-05-25 |
| **Strategic focus pivot (2026-06-21)** | **ADR-0025** declares solar + substation IN FOCUS + methane + agriculture STEWARDSHIP MODE. First platform-wide prioritization ADR. 6 model cards updated with stewardship-status callout (commit `0b6dc989`). 4th scorecard at `platform-discipline-scorecard-2026-06-21.md` documents the focus annotation. Reactivation: single supersession ADR. |
| **Flight-ops layer (2026-06-22 — 2026-06-24)** | **ADR-0026** + `flight_ops/` package + `tnv/flight_ops.py` publishability gate — Priority 1 of ADR-0025's reallocated capacity targets. Mission + Telemetry contracts + **THREE vendor adapter scaffolds** (DJI MSDK + Skydio + MAVLink) + both IN-FOCUS-domain target planners + `geofence.py` (point-in-polygon + UTM buffer + LAANC stub + FAA scaffold) + **`tnv/flight_ops.py` upload-time gate** (stage policy + geofence + LAANC checks; `is_publishable` + `is_customer_deliverable` semantics). **144 new tests total across 3 days**; pytest 197 → 341. Vendor-adapter pattern mirrors `ml/inference/<domain>/_version.py`. Forward work: candidate-stage advancement for any vendor + DEM-aware LAANC ceiling + sun-azimuth-aware solar grid + cross-phase NETA pairing + companion mobile app OR DJI/Skydio Cloud API REST integration. |
| **NERC CIP customer playbook (2026-06-24)** | **ADR-0027** + `compliance/frameworks/nerc_cip_customer_playbook.md` v1.0 — Priority 2 of ADR-0025's reallocated capacity targets. First compliance-framework-layer commit post-strategic-pivot. 11 sections consolidating BCSI/CEII/public/unknown classification flow + customer onboarding (10 steps) + canonical CIP-005/007/008/011/013/014 questionnaire responses + per-tenant DPA addendum (10 NERC-CIP-specific fields) + platform control surfaces + audit trail + incident response (1-4-24 hour windows; exceeds FERC Order 887) + US-only data residency default + right-to-audit + review cadence. Strategic posture decisions encoded: CIP-014-listed defaults to CEII; tnv/substation.py refuses non-public delivery; platform does NOT provide NERC CIP attestations (provides supporting controls + evidence). No code touched. |
| **Solar per-tenant onboarding playbook (2026-06-25)** | **ADR-0028** + `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` v1.0 — Priority 3 of ADR-0025's reallocated capacity targets. Second compliance-framework-layer commit post-strategic-pivot; companion to ADR-0027's NERC CIP playbook. Together cover IN-FOCUS domain pair customer-onboarding surface. 11 sections mirroring NERC CIP structure: 3-tier classification (commercial_confidential default) + 10-step onboarding (3-5 weeks faster than NERC CIP) + IEC TS 62446-3 + ASTM E2848 honest-scope caveat + 12 per-tenant DPA solar fields + 24/48-hour incident windows + NERC CIP overlay invocation per §1.3 (stricter control wins). Strategic posture: honest disclosure of ADR-0021 4.07% class-semantic limitation; platform does NOT make ASTM E2848 attestations; does NOT replace customer compliance program. No code touched. |
| **Substation per-tenant DPA flow runbook (2026-06-26)** | **ADR-0029** + `compliance/runbooks/substation_per_tenant_dpa_flow.md` v1.0 — Priority 4 of ADR-0025's reallocated capacity targets. Third compliance-track commit post-strategic-pivot; PROCEDURAL companion to ADR-0027's NERC CIP playbook (playbook=customer-facing reference; runbook=operator-IT-lead procedure). 8 sections + 9-step flow (8-12 weeks total) + 7-party RACI + 5 edge cases. SHARED/SILOED/NO-TRAINING Cand 6 data use patterns documented (default SILOED for any BCSI/CEII portfolio). Compliance agent posture-consistency review institutionalized at Step 3. Honest scope: platform does NOT provide NERC CIP attestations. Solar Cand 6 DPA flow runbook = forward work. No code touched. |
| **ADR-0025 strategic-pivot ARC COMPLETE** | **6 of 6 Priorities complete** post-2026-06-28: P1 flight-ops (ADR-0026; 2026-06-22 → 2026-06-24) · P2 NERC CIP playbook (ADR-0027; 2026-06-24) · P3 solar onboarding playbook (ADR-0028; 2026-06-25) · P4 substation DPA flow runbook (ADR-0029; 2026-06-26) · P5 geo pipeline scaffold (ADR-0030; 2026-06-27) · **P6 customer-facing review UI scaffold (ADR-0031; 2026-06-28; 39 new tests; pytest → 420)**. 7-day arc. 3 engineering scaffolds (flight-ops + geo + frontend) + 3 compliance playbooks/runbooks (NERC CIP + solar + substation DPA) + 6 new ADRs (0026-0031) + 223+ new tests. Strategic pivot fully translated from documentation (ADR-0025) to executable scaffolds + compliance artifacts. |
| **Pre-design ADR pattern** (forward-design ahead of corpus availability) | ADR-0010 (methane head architecture; pre-corpus) · ADR-0024 (methane TDLAS contract reconciliation Option α; pre-Stage-1-adoption) — closest sibling pair; establishes forward-design ADR family |

## Notes

- This index is a navigation aid, not a substitute for reading the follow-ups. Cross-references in the framework + selection ADRs, the two checklists, the Phase A report, and the smoke test docstring all point at follow-up numbers; this index makes those references navigable.
- **Post-78 cadence shift**: from 2026-06-10 onward, platform-evolution work landed as standalone artifacts (ADRs, reports, scripts) instead of new audit-doc follow-ups. Future follow-ups (79th onward) MAY extend the table above; until then, §"Phase 9 — Post-78 standalone artifacts" is the bridge.
- **Line numbers** in Phases 1-8 reflect the audit doc state at 2026-06-10. Subsequent commits may shift line numbers; the heading text remains stable.
- **Scorecard timeline**: 1st (2026-05-28; 66th follow-up; historical) · 2nd (2026-06-04; 76th follow-up; superseded) · 3rd (2026-06-15; commit `2751769f`; superseded by 4th) · 4th (2026-06-21; commit `3d76c47a`; superseded by 5th) · **5th (2026-06-29; `platform-discipline-scorecard-2026-06-29.md`; commit `52c896d4`; current; documents the post-pivot 7-day execution arc)**. The 5th supersedes the 4th on the dominant-theme axis (execution-arc-complete vs strategic-pivot-landing); matrix entries from 4th propagate forward + extended with new Column 11 (Customer-view ready).
- For a graphical view of the discipline architecture, see `docs/compliance/platform-discipline-scorecard-2026-06-29.md` (fifth; current). Prior scorecards are preserved as historical snapshots.

## INDEX refresh history

| Date | Commit | Change |
|---|---|---|
| 2026-06-10 | `4a3ffd28` | Initial INDEX covering follow-ups 1-78 across Phases 1-8 |
| 2026-06-15 | `6b4fc7f7` | Added §"Phase 9 — Post-78 standalone artifacts" + §"INDEX refresh history" + updated key-cross-reference shortcuts (4 Stage 2 framework ADRs + 1 Stage 2 selection ADR + scorecard-staleness annotation) |
| 2026-06-17 | `4b1504f8` | Phase 9 extended with 7 new rows (4 audit-trail-review gap closures from 2026-06-15 + ADR-0017 substation deferred-selection + ADR-0018 agriculture deferred-selection). Key-cross-reference shortcuts updated: scorecard count 2 → 3; Stage 2 selection ADR count 1 → 3 (1 positive + 2 deferred); new "4 audit-trail review gaps from 2026-06-15" row. §Notes refreshed: third scorecard is now current; second scorecard is superseded (no longer "the most recent stale"). |
| 2026-06-18 | `22d7109c` | Phase 9 extended with 2 new rows (the 2026-06-17 self-reference + ADR-0019 methane TDLAS Stage 1 framework). New key-cross-reference row added: "Stage 1 framework ADRs (sensor-type-specific)" — covers ADR-0008 + ADR-0019. The Stage 2 framework count stays at 4; ADR-0019 is Stage 1, not Stage 2. Header date 2026-06-15 → 2026-06-18. |
| 2026-06-18 | `77065c69` | Phase 9 extended with 2 more rows (the 22d7109c self-reference + ADR-0020 methane OGI Stage 1 framework). "Stage 1 framework ADRs" cross-reference row extended to include ADR-0020 + methane-Stage-1-framework-parity-across-three-sensor-types note. |
| 2026-06-18 | `6d1767df` | Phase 9 extended with 2 more rows (the 77065c69 self-reference + ADR-0021 solar Stage 2 retrospective honest-negative selection). "Stage 2 SELECTION ADRs" cross-reference row updated 3 → 4 with the new honest-negative pattern noted; "5 honesty patterns" row updated to show each pattern now has an ADR-layer artifact + cross-reference. Four-domain Stage 2 ADR-layer parity reached. |
| 2026-06-19 | `64d0a546` | Phase 9 extended with 2 more rows (the 6d1767df self-reference + ADR-0022 methane OGI Stage 1 deferred selection). "Stage 2 SELECTION ADRs" cross-reference row generalized to "5 selection-layer ADRs across the platform" (4 Stage-2 + 1 Stage-1). Header date 2026-06-18 → 2026-06-19. |
| 2026-06-19 | `2e58a0c3` | Phase 9 extended with 2 more rows (the 64d0a546 self-reference + ADR-0023 methane TDLAS Stage 1 deferred selection). "Selection-layer ADRs" cross-reference row updated 5 → 6 with same-day-paired-deferred-selection annotation (ADR-0022 + ADR-0023 both 2026-06-19; paired-framework → paired-deferred-selection pattern). |
| 2026-06-21 | `e220f8b7` | Phase 9 extended with 5 new rows: ADR-0024 (TDLAS contract-reconciliation pre-design; commit `1f55e907`) + ADR-0025 (platform-focus pivot; commit `84c5d354`) + the 0b6dc989 6-card stewardship update + the 2e58a0c3 prior-INDEX-refresh self-reference + this commit's self-reference. Two new key-cross-reference rows added: "Strategic focus pivot (2026-06-21)" + "Pre-design ADR pattern" (covers ADR-0010 + ADR-0024). Scorecard timeline note rewritten to introduce the 4th scorecard (2026-06-21; current). Header date 2026-06-19 → 2026-06-21. |
| 2026-06-21 | `8c92e88b` | Phase 9 extended with 2 more rows: the e220f8b7 self-reference + the 4th scorecard row (commit `3d76c47a`). |
| 2026-06-22 | `99a5274a` | Phase 9 extended with 2 more rows: the 8c92e88b self-reference + ADR-0026 + flight_ops scaffold (commit `e344adb7`). New key-cross-reference row added: "Flight-ops layer (2026-06-22)". This is the platform's first IN-FOCUS forward-engineering work post-strategic-pivot — translates ADR-0025 from documentation into code (pytest 197 → 223). Header date 2026-06-21 → 2026-06-22. |
| 2026-06-22 | `b0e01f8d` | Phase 9 extended with 2 more rows: the 99a5274a self-reference + the solar_array target planner (commit `1f94f64f`; 25 new tests; pytest → 248). "Flight-ops layer" cross-reference row extended to note the solar_array planner landing same-day + forward-work shortcut. |
| 2026-06-22 | `37f742f2` | Phase 9 extended with 2 more rows: the b0e01f8d self-reference + the substation target planner (commit `93d77e9d`; 30 new tests; pytest → 278). "Flight-ops layer" cross-reference row updated to note BOTH target planners landed same-day + the 81-test daily total + structural-difference annotation (continuous-grid vs discrete-component patterns). |
| 2026-06-23 | `9eda3608` | Phase 9 extended with 2 more rows: the 37f742f2 self-reference + the geofence + LAANC utility (commit `f3965f05`; 27 new tests; pytest → 305). "Flight-ops layer" cross-reference row updated to include `geofence.py` + 108-test 2-day total. Header date 2026-06-22 → 2026-06-23. |
| 2026-06-23 | `1e58ccca` | Phase 9 extended with 2 more rows: the 9eda3608 self-reference + the Skydio adapter scaffold (commit `73dc8e6b`; 8 new tests; pytest → 313). "Flight-ops layer" cross-reference row updated to note TWO vendor adapter scaffolds + 116-test 2-day total. |
| 2026-06-23 | `51978e65` | Phase 9 extended with 2 more rows: the 1e58ccca self-reference + the MAVLink adapter scaffold (commit `01597f0d`; 8 new tests; pytest → 321). "Flight-ops layer" cross-reference row updated to note THREE vendor adapter scaffolds + 124-test 2-day total + the structural distinction (cloud-API vs open-protocol integration models). |
| 2026-06-24 | `4c635691` | Phase 9 extended with 2 more rows: the 51978e65 self-reference + the tnv/flight_ops publishability gate (commit `ad4ccb37`; 20 new tests; pytest → 341). "Flight-ops layer" cross-reference row updated to span 2026-06-22 → 2026-06-24 + include the tnv/flight_ops.py upload-time gate + 144-test 3-day total. Header date 2026-06-23 → 2026-06-24. |
| 2026-06-24 | `def9c389` | Phase 9 extended with 2 more rows: the 4c635691 self-reference + the NERC CIP customer playbook + ADR-0027 (commit `8ce50bf9`). New key-cross-reference row added: "NERC CIP customer playbook (2026-06-24)" — Priority 2 of ADR-0025's reallocated capacity targets; first compliance-framework-layer commit post-strategic-pivot; 407-line playbook + 218-line ADR. No code touched; pytest 341/341 unchanged. |
| 2026-06-25 | `84fcc27d` | Phase 9 extended with 2 more rows: the def9c389 self-reference + the solar per-tenant onboarding playbook + ADR-0028 (commit `8b22837e`). New key-cross-reference row added: "Solar per-tenant onboarding playbook (2026-06-25)" — Priority 3 of ADR-0025's reallocated capacity targets; second compliance-framework-layer commit; 428-line playbook + 202-line ADR. Both ADR-0025 compliance-track priorities (2 + 3) now complete; engineering Priority 1 + compliance Priorities 2 + 3 form the post-pivot work delivered to date. Header date 2026-06-24 → 2026-06-25. |
| 2026-06-26 | `a6978bd1` | Phase 9 extended with 2 more rows: the 84fcc27d self-reference + the substation per-tenant DPA flow runbook + ADR-0029 (commit `90e3ff63`). New key-cross-reference rows added: "Substation per-tenant DPA flow runbook (2026-06-26)" + "ADR-0025 strategic-pivot progress" (4 of 6 Priorities complete). Header date 2026-06-25 → 2026-06-26. |
| 2026-06-27 | `583f7b1e` | Phase 9 extended with 2 more rows: the a6978bd1 self-reference + the geo pipeline scaffold + ADR-0030 (commit `90bf9ea5`; 40 new tests; pytest → 381). "ADR-0025 strategic-pivot progress" cross-reference row updated 4 → 5 of 6 Priorities complete. Header date 2026-06-26 → 2026-06-27. |
| 2026-06-28 | `d4b5817d` | Phase 9 extended with 2 more rows: the 583f7b1e self-reference + the customer-facing review UI scaffold + ADR-0031 (commit `cb019ee1`; 39 new tests; pytest → 420). "ADR-0025 strategic-pivot progress" cross-reference row renamed "ADR-0025 strategic-pivot ARC COMPLETE" — 6 of 6 Priorities delivered in 7-day arc 2026-06-22 → 2026-06-28. Header date 2026-06-27 → 2026-06-28. |
| 2026-06-29 | `e853b940` | Phase 9 extended with 2 more rows: the d4b5817d self-reference + the 5th platform-discipline scorecard (commit `52c896d4`; 203 lines). Notes section updated — scorecard timeline rewritten with 4th → 5th supersession + Column 11 (Customer-view ready) annotation. Header date 2026-06-28 → 2026-06-29. |
| 2026-06-30 | (this commit) | Phase 9 extended with 2 more rows: the e853b940 self-reference + the reviewer-agent findings on the 7-day arc (commit `9fafbfed`). Verdict: APPROVE WITH NITS — 3 MAJOR items (scaffold pre-validation pattern), 5 MINOR, 3 DISCIPLINE-ARCHITECTURAL, 7 POSITIVE. Path A vs Path B disposition awaits platform-owner choice. Header date 2026-06-29 → 2026-06-30. |
