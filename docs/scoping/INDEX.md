# Scoping memo index

⛔ **GENERATED — do not hand-edit.** `python scripts/index_scoping_memos.py`;
`tests/test_scoping_index.py` fails if this drifts from the memos.

Ordered by consequence, not date. A memo that CLOSED a line of attack is
the one worth finding before you scope anything near it — that is what this
file is for, after a fix was designed for an hour against an approach a memo
here had already refuted two weeks earlier.

124 memos · 22 closed · 1 superseded by a later memo

## ⛔ CLOSED / SUPERSEDED / REFUTED — read before scoping anything nearby

- [`frame-offset-refuted-2026-09-01.md`](frame-offset-refuted-2026-09-01.md) — **The drone-to-as-built frame offset cannot be fitted, and does not need to be**
  - 🔴 REFUTED, three ways, all the same cause. Plus a correction to the conclusion I drew from it.
- [`market-tier-lite-2026-09-01.md`](market-tier-lite-2026-09-01.md) — **The tier we can actually sell already exists, and it has a name**
  - 🟢 RESEARCHED, cited. Two claims in a prior memo REFUTED.
- [`cross-frame-phase-pooling-2026-08-30.md`](cross-frame-phase-pooling-2026-08-30.md) — **Cross-frame phase pooling — the last route to a registered crop grid**
  - ⛔ DO NOT BUILD. The §2 experiment ran on 2026-08-30 and the kill criterion FIRED. See §7 — and it redirected the arc to a different axis.
- [`ground-gate-ceiling-2026-08-13.md`](ground-gate-ceiling-2026-08-13.md) — **The ground problem cannot be fixed by a hand-tuned gate — but a LEARNED one gets most of the way**
  - MEASURED, 2026-08-13. This CLOSES the hand-tuned-gate line of attack and supersedes [registration-robust-rgb-gates-2026-08-13.md](registration-robust-rgb-gates-2026-08-13.md) (PR-3a/3b).
  - supersedes: `registration-robust-rgb-gates-2026-08-13.md`
- [`registration-robust-rgb-gates-2026-08-13.md`](registration-robust-rgb-gates-2026-08-13.md) — **Make the RGB gates stop depending on a registration they cannot have** 🪦 **superseded**
  - ⛔ SUPERSEDED SAME DAY by [ground-gate-ceiling-2026-08-13.md](ground-gate-ceiling-2026-08-13.md). Both proposed options were measured against the 500 labels and REFUTED: the border-ring test…
- [`absolute-temperature-stability-2026-08-11.md`](absolute-temperature-stability-2026-08-11.md) — **Absolute temperature stability — block 087, 2026-08-11**
  - FINDING, closed. No code behaviour changes; the extractor stays 0.1.0-candidate. What changed is the criterion for taking it off that pin, and the discovery that the reason written into the…
- [`uniform-scorer-finding-2026-08-05.md`](uniform-scorer-finding-2026-08-05.md) — **The uniform pass has a number — 92% recall, and 0 false positives on clean ground**
  - ✅ FINDING — measured, not estimated. Date: 2026-08-05. Closes the gap [stratum-a-finding-2026-08-04.md](stratum-a-finding-2026-08-04.md) named as "the largest gap in the evaluation" and [st…
- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — **Gold set on block 072 — the block that may already clear the IEC floor**
  - ✅ DELIVERED AND ANSWERED (2026-08-05). Both strata are labelled, committed and scored per accountable detector; the question this scope existed to answer is answered. Date: 2026-08-03; clos…
- [`intake-autopopulation-2026-08-03.md`](intake-autopopulation-2026-08-03.md) — **Intake auto-population — stop typing what the SD card already knows**
  - ✅ DELIVERED 2026-08-03 (PR #514, #515, #516) — plus PR #555 (2026-08-07), which closed finding 1 below and found it was structural: every GUI-created site stranded its pyranometer reading,…
- [`segmenter-held-out-site-2026-08-03.md`](segmenter-held-out-site-2026-08-03.md) — **Getting modulesegmenter its held-out site — without a second flight**
  - ⛔ P1 RUN 2026-08-03 — NO-GO. This route is CLOSED. The Mendeley corpus cannot serve as the segmenter's held-out site. See "P1 result" below before reading the plan, which is retained only f…
- [`mobile-m5-remediation-2026-07-07.md`](mobile-m5-remediation-2026-07-07.md) — **Mobile app M5 — remediation (navigate · resolve · photo) — 2026-07-07**
  - ✅ SCOPED — LBDs locked via AskUserQuestion 2026-07-07. The final milestone of the technician mobile program: it closes the field loop find → navigate → fix → mark done. Parent program: [tec…
- [`competitive-construction-commissioning-extension-2026-06-28.md`](competitive-construction-commissioning-extension-2026-06-28.md) — **Competitive Move #5 — Construction + commissioning lifecycle extension (2026-06-28)**
  - SCOPED — founder greenlit during PR #228 review. ⚠️ PHASE 1 SUPERSEDED 2026-07-12 by docs/scoping/commissioning-acceptance-phase1-2026-07-12.md — the post-commissioning-inspection-arc-2026-…
- [`competitive-managed-services-tier-2026-06-28.md`](competitive-managed-services-tier-2026-06-28.md) — **Competitive Move #4 — Curated pilot-network managed-services tier (2026-06-28)**
  - 🔨 PHASE 2 IN PROGRESS 2026-07-10 — PR δ (pilot self-service portal) picked up. Building ahead of recruitment: the portal is table-stakes to onboard pilot #2, and the dispatch email already…
- [`c9-hosting-target-2026-06-23.md`](c9-hosting-target-2026-06-23.md) — **C9 hosting-target decision — 2026-06-23**
  - closed. Decision recorded; no code in this PR. The follow-on PRs (S1 backup, A4 better-health, A5 verify-Sentry-on, rate-limit-X-Forwarded-For) scope themselves against this target.
- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md) — **Strategic direction — 2026-06-23**
  - owner-set strategic direction. Drives every priority call from now until superseded. Read this BEFORE any other scoping memo.
- [`operator-wizard-customer-arc-2026-06-08.md`](operator-wizard-customer-arc-2026-06-08.md) — **Operator-wizard customer-onboarding arc — scoping memo**
  - ✅ ARC COMPLETE. Both PRs shipped (PRs #124 + #125, 2026-06-08). PR β (#125) closed the arc. All four arc- level + four per-PR load-bearing decisions resolved 2026-06-08 via AskUserQuestion…
- [`audit-dashboard-arc-2026-06-07.md`](audit-dashboard-arc-2026-06-07.md) — **Audit-log dashboard arc — scoping memo**
  - ✅ ARC COMPLETE. All four PRs shipped (PRs #113 + #114 + #115 + #116, 2026-06-07). PR δ (#116) closed the arc. All five arc-level + four per-PR load-bearing decisions resolved 2026-06-07 via…
- [`operator-wizard-site-arc-2026-06-07.md`](operator-wizard-site-arc-2026-06-07.md) — **Operator-wizard site-bootstrap arc — scoping memo**
  - ✅ ARC COMPLETE. Both PRs shipped (PRs #118 + #119, 2026-06-07). PR β (#119) closed the arc. All four arc-level + three per-PR load-bearing decisions resolved 2026-06-07 via AskUserQuestion…
- [`operator-wizard-substation-arc-2026-06-07.md`](operator-wizard-substation-arc-2026-06-07.md) — **Operator-wizard substation-arc — scoping memo**
  - ✅ ARC COMPLETE. Both PRs shipped (PRs #121 + #122, 2026-06-07). PR β (#122) closed the arc. All three arc-level + three per-PR load-bearing decisions resolved 2026-06-07 via AskUserQuestion…
- [`operator-wizard-arc-2026-06-06.md`](operator-wizard-arc-2026-06-06.md) — **Operator wizard arc — scoping memo**
  - ✅ ARC COMPLETE. All three PRs shipped (PRs #106 + #107 + #110). PR α shipped 2026-06-06 (PR #106) + PR α.1 shipped same-day (PR #107 — KMZ auto-populate of the [flight] block + confirm-befo…
- [`sdk-shim-arc-2026-06-05.md`](sdk-shim-arc-2026-06-05.md) — **Vendor SDK-shim arc — scoping memo**
  - in flight. PRs α' + β' + γ' + γ.5 shipped (PRs #86 + #87 + #88 + #99 — substation + solar vendor matrices now both closed end-to-end via flirpy + DJI). γ.5's mission-level emit follow-up la…
- [`yoy-trend-arc-2026-06-05.md`](yoy-trend-arc-2026-06-05.md) — **YoY trend panel arc — scoping memo**
  - ✅ ARC COMPLETE. All four PRs shipped (PRs #89 + #90 + #91 + #92). PR δ (#92, 2026-06-06) closed the arc. Q1 resolved = Option A (explicit [site].locationid field). Q2 applied at PR β as rec…

## ✅ COMPLETE — shipped; open for history and gotchas

- [`gsd-per-sortie-calibration-2026-08-30.md`](gsd-per-sortie-calibration-2026-08-30.md) — **modulewidthm = 1.13 was 12.8% too big, and the GSD is per-sortie**
  - ✅ SHIPPED 2026-08-30, in two PRs — the mechanism (a strict no-op) then the values.
- [`lattice-self-check-2026-08-30.md`](lattice-self-check-2026-08-30.md) — **Make every flight check its own GSD against the module it flew**
  - ✅ SHIPPED 2026-08-30.
- [`module-catalogue-2026-08-30.md`](module-catalogue-2026-08-30.md) — **Name the module; stop inferring its size**
  - ✅ SHIPPED 2026-08-30 (data layer + site key). The lattice self-check is the follow-on PR.
- [`crop-grid-version-stamp-2026-08-28.md`](crop-grid-version-stamp-2026-08-28.md) — **Stamp the crop grid, and make the verdict join refuse across versions**
  - ✅ SHIPPED 2026-08-28 as e153d732, 9bf35ee5, 771475a9 — ⚠️ those SHAs are LOCAL-ONLY and are not on origin. They sat unpushed on a local main until 2026-08-30, when a branch cut from that lo…
- [`screening-product-2026-08-22.md`](screening-product-2026-08-22.md) — **A screening deliverable — selling precision instead of completeness**
  - BUILT and shipped (Permian 087, Issues 1–2). D-SP2 decided 2026-08-23 (outbox/, ADR-0035). D-SP1 decided 2026-10-19: screening IS the product, priced in [screening-price-2026-10-19.md](scre…
- [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) — **What a competitor's deliverable actually contains, and what it changes**
  - ANALYSIS, complete. No code proposed here; it reprioritises two arcs already scoped and supplies evidence for decisions already owed.
- [`presigned-object-urls-2026-08-12.md`](presigned-object-urls-2026-08-12.md) — **Presigned object URLs — stop serving customer deliverables from a public bucket**
  - PR-1 BUILT 2026-08-18. The backend now mints presigned GETs; see "What PR-1 shipped" below. PR-2 (frontend) turned out to need NO code — and PR-3 (scope the bucket) was already true before…
- [`equipment-catalog-arc-2026-08-09.md`](equipment-catalog-arc-2026-08-09.md) — **G8 — Equipment catalog arc (payloads + RTK base stations) — scoping memo**
  - SCOPING LOCKED 2026-08-09. Owner picked all three gaps via AskUserQuestion. No code shipped yet. PR α next.
- [`hotspot-class-finding-2026-08-05.md`](hotspot-class-finding-2026-08-05.md) — **The hotspot class: the head is not blind, the floor is doing its job**
  - ✅ FINDING + shipped behaviour change. Date: 2026-08-05. Follows [stratum-b-finding-2026-08-05.md](stratum-b-finding-2026-08-05.md), which measured 0 of 39 marked hotspots found across both…
- [`outage-sizing-and-report-fidelity-2026-08-05.md`](outage-sizing-and-report-fidelity-2026-08-05.md) — **Outage sizing + report fidelity — what a rendered report knows that CI doesn't**
  - ✅ FINDINGS + shipped changes. Date: 2026-08-05 (evening). Follows [stratum-b-finding-2026-08-05.md](stratum-b-finding-2026-08-05.md) and [hotspot-class-finding-2026-08-05.md](hotspot-class-…
- [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md) — **Replace the binary RTK gate with a count-stability gate**
  - SCOPED. Measurement SHIPPED. D-CS2 is DECIDED and shipped — option (b), exclude the monitor tier (#639, REPORTABLEPOPULATION = "reportablenonmonitor"). The threshold is still BLOCKED, now o…
- [`frame-to-frame-matching-arc-2026-07-29.md`](frame-to-frame-matching-arc-2026-07-29.md) — **Frame-to-frame detection matching — scoping**
  - ✅ ARC COMPLETE — PR-0 → PR-4 ALL MERGED (2026-07-29), validated on real frames. The matcher works, but the validation REFRAMES C5: matching alone does not fix the count (see "PR-3 real-data…
- [`crop-to-module-arc-2026-07-15.md`](crop-to-module-arc-2026-07-15.md) — **Crop-to-module → classify — the architecture the detector always needed**
  - AS-SHIPPED. The architecture landed, and as of 2026-08-02 the segmenter it depends on has been retrained, measured against real ground truth and promoted. What remains is not engineering —…
- [`terra-premise-correction-2026-07-15.md`](terra-premise-correction-2026-07-15.md) — **Correction — DJI Terra is not (and cannot be) our defect-detection source**
  - FINDING — accepted 2026-07-15. No code changed by this memo; it records a false premise that several shipped surfaces were built on, so the next session doesn't rebuild on it. Date: 2026-07…
- [`commissioning-acceptance-phase1-2026-07-12.md`](commissioning-acceptance-phase1-2026-07-12.md) — **Commissioning Acceptance — Phase 1 (Move #5, reality-reconciled)**
  - Phase 1 COMPLETE — PR 1 (ingest flag), PR 2 (list filter/badge), PR 3 (dashboard KPI) merged; PR 4 (operator wizard) open 2026-07-13.
- [`customer-notifications-hub-2026-07-12.md`](customer-notifications-hub-2026-07-12.md) — **Customer Notifications Hub**
  - Feature-complete — PR 1 (backend feed) + PR 2 (frontend page + sidebar badge) merged; PR 3 (weekly-digest opt-out) open 2026-07-12. All three locked decisions shipped as designed.
- [`documents-hub-2026-07-12.md`](documents-hub-2026-07-12.md) — **Documents Hub**
  - Feature-complete — PR 1 (backend aggregation endpoint) merged; PR 2 (frontend /documents page) open 2026-07-12.
- [`role-hardening-2026-07-12.md`](role-hardening-2026-07-12.md) — **Role Hardening — customer portal authorization**
  - Feature-complete — PR 1 (backend authz gates) + PR 2 (frontend write-control gating) merged; PR 3 (forbidden panels + dev-hint fix) open 2026-07-12. All decisions shipped as designed.
- [`team-management-2026-07-12.md`](team-management-2026-07-12.md) — **Team Management (customer self-service)**
  - Feature-complete — PR 1 (backend) merged; PR 2 (Settings Team card) open 2026-07-12.
- [`mobile-m4-map-defects-2026-07-06.md`](mobile-m4-map-defects-2026-07-06.md) — **Mobile app M4 — map + geolocated defects (offline) — 2026-07-06**
  - ✅ SCOPED — Map SDK LBD locked via AskUserQuestion 2026-07-06. PR α is this memo; β.1–β.4 implement it. Parent program: [technician-mobile-app-2026-07-02.md](technician-mobile-app-2026-07-02…
- [`post-commissioning-inspection-arc-2026-07-02.md`](post-commissioning-inspection-arc-2026-07-02.md) — **Post-commissioning inspection arc (solar) — 2026-07-02**
  - ✅ SHIPPED — arc complete (2026-07-02). α #264 (memo) · β.1 #265 (inspectiontype) · β.2 #266 (acceptance service) · β.3 #267 (commissioning report) · γ.1 #268 (acceptance endpoint) · γ.2 #26…
- [`quote-system-arc-2026-06-30.md`](quote-system-arc-2026-06-30.md) — **Quote system arc — sales-team-on-site PDF quoting (2026-06-30)**
  - ✅ SHIPPED — arc complete, and then some. PR α (this memo) + PR β (backend engine, app/services/pricing.py matching D9/D10 exactly, quoteservice.py, quotepdf.py, api/v1/quotes.py, migration…
- [`report-render-worker-arc-2026-06-30.md`](report-render-worker-arc-2026-06-30.md) — **Async report-render worker arc — 420MW-flight prep (2026-06-30 → 2026-07-02)**
  - PR α SHIPPED at #245 (2026-06-30 late evening). PR β SHIPPED at #246 (2026-07-01 morning). Cleanup at #247. Arc COMPLETE. 2026-07-02: pre-delivery checklist executed + one hardening fix — t…
- [`competitive-substation-positioning-2026-06-28.md`](competitive-substation-positioning-2026-06-28.md) — **Competitive Move #1 — Substation-first + operator-owned-data positioning (2026-06-28)**
  - SHIPPED 2026-07-09. Clerk-prod cutover long since done and the landing page (terranova/frontend/src/app/page.tsx) already existed (PR 1 of the polish bundle, Jun 29) with D2/D3/D4 baked in…
- [`aircraft-screen-newcomer-assessment-2026-06-27.md`](aircraft-screen-newcomer-assessment-2026-06-27.md) — **Aircraft screen newcomer assessment — 2026-06-27**
  - assessment complete; 3 sev-2 fixes ship in this PR;
- [`g7-aircraft-calibration-profile-arc-2026-06-27.md`](g7-aircraft-calibration-profile-arc-2026-06-27.md) — **G7 — Aircraft calibration profile arc — scoping memo**
  - SCOPING LOCKED. Four load-bearing decisions resolved via AskUserQuestion 2026-06-27 (all recommended-pick). No code shipped yet. PR α next.
- [`operator-gui-parity-arc-2026-06-14.md`](operator-gui-parity-arc-2026-06-14.md) — **Operator-GUI parity arc — scoping memo**
  - ✅ ARC COMPLETE. All three PRs shipped 2026-06-14: PR α (audit-dashboard Qt panel) as #141, PR β (customer-form §4-10 + substation block + ValidationHintWidget) as #142, PR γ (stewardship NA…
- [`stewardship-mode-arc-2026-06-08.md`](stewardship-mode-arc-2026-06-08.md) — **Stewardship-mode enforcement arc — scoping memo**
  - ✅ ARC COMPLETE (2026-06-09). PR #130 (memo) + PR #132 (α: runtime emit + pytest marker + wizard NAICS callout) + PR #133 (β: operator docs landing page + cross-links) all shipped. The strat…
- [`adaptive-assistant-arc-2026-06-05.md`](adaptive-assistant-arc-2026-06-05.md) — **Adaptive AI assistant arc — scoping memo**
  - ✅ ARC EFFECTIVELY COMPLETE. All six in-scope PRs shipped: α'' + β'' + γ'' (#93 + #94 + #95) + δ'' (split per Option B into δ''.1 + δ''.2 + δ''.3, PRs #96 + #97 + #98). PR ε'' (memory + pers…
- [`camera-calibration-arc-2026-06-04.md`](camera-calibration-arc-2026-06-04.md) — **Camera-calibration arc — scoping memo**
  - ✅ COMPLETE. All four legs shipped on 2026-06-05 in a single session (PRs #82 / #83 / #84 / #85). 21 source files touched, +2225 / -69 LOC, +80 tests, suite 1722 green. Plus four docs(scopin…

## 🔨 IN PROGRESS

- [`mobile-responsive-arc-2026-08-19.md`](mobile-responsive-arc-2026-08-19.md) — **Mobile responsive arc — the app had no navigation on a phone**
  - PR-1/2/3 MERGED and deployed. A design pass on the map controls + touch targets is in flight. Detail-route guard coverage is partial.
- [`customer-onboarding-2026-07-11.md`](customer-onboarding-2026-07-11.md) — **Customer onboarding — from disconnected primitives to a real flow (2026-07-11)**
  - 🔨 IN PROGRESS 2026-07-11. Follow-on to the proprietary- repositioning arc ([proprietary-repositioning-2026-07-11.md](proprietary-repositioning-2026-07-11.md)): now that self- serve sign-up…
- [`proprietary-repositioning-2026-07-11.md`](proprietary-repositioning-2026-07-11.md) — **Repositioning — proprietary managed service, not self-serve SaaS (2026-07-11)**
  - 🔨 IN PROGRESS 2026-07-11. Owner flagged that the web app reads as a self-serve product anyone can sign up for and operate. Reality: the software is proprietary to Terranova. Terranova flies…

## ⏸️ BLOCKED / PARKED

- [`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md) — **Scoping — a hand-labelled gold set for the in-house solar hotspot detector**
  - ✅ DONE + LANDED — PR #419 merged to main 2026-07-20. Path: SCOPED 2026-07-15 → BLOCKED same day (panel-seg gap) → UNBLOCKED by crop-to-module (#412) → BUILT, LABELLED, RUN, and MERGED as th…
- [`msa-template-arc-2026-06-30.md`](msa-template-arc-2026-06-30.md) — **MSA template arc — signed Master Services Agreement before first inspection (2026-06-30 evening)**
  - SCOPED. 4 load-bearing decisions resolved via AskUserQuestion. PR α (this memo) ready to merge. PR β.1 BLOCKED on Q1: founder needs to provide the v1 MSA legal text (attorney-reviewed) befo…
- [`competitive-pricing-transparency-2026-06-28.md`](competitive-pricing-transparency-2026-06-28.md) — **Competitive Move #2 — Public flat-fee pricing + free-first-flight pilot offer (2026-06-28)**
  - SCOPED, blocked behind Clerk-prod cutover (needs landing page exposure) + needs owner decision on actual prices + free-flight qualification criteria.
- [`competitive-wind-vertical-extension-2026-06-28.md`](competitive-wind-vertical-extension-2026-06-28.md) — **Candidate Move #6 — Wind turbine drone inspection vertical extension (2026-06-28)**
  - DEFERRED to Year-2 strategic review. NOT scoped for near-term execution. This memo exists so the analysis isn't lost + so future-us doesn't re-derive it. Picked up only when one of the 4 tr…
- [`sdk-shim-validation-data-plan.md`](sdk-shim-validation-data-plan.md) — **SDK-shim validation-data sourcing plan**
  - open. Decision deferred to platform owner.

## 📋 SCOPED — not started

- [`uniform-head-frame-offset-2026-08-31.md`](uniform-head-frame-offset-2026-08-31.md) — **The uniform head is measuring when the frame was taken**
  - 🔴 ROOT CAUSE FOUND AND VERIFIED. No code changed. Scoped below.
- [`bypass-diode-band-2026-08-25.md`](bypass-diode-band-2026-08-25.md) — **The bypass-diode band, and the 42 faults priced at zero**
  - SCOPED. Three owner decisions (D-BD1, D-BD2, D-BD3) — they are separable and only one of them is about the band.
- [`probe-coupling-problem-2026-08-25.md`](probe-coupling-problem-2026-08-25.md) — **The probe reads 10-14 K low, three attempts running**
  - SCOPED. Needs an owner decision (D-PC1) before a fourth flight.
- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — **The thermal and RGB module crops do not frame the same patch**
  - SCOPED, not started — and as of 2026-08-13 this is THE critical path, not cleanup. Marker already mitigated (thermal-only); the two RGB gates are still operating on the defect.
- [`electrical-addressing-2026-08-12.md`](electrical-addressing-2026-08-12.md) — **Locating a finding by electrical address, not by coordinate**
  - SCOPED, not started. One owner action (obtain the as-built string map) and one decision (D-ADDR1).
- [`review-queue-learning-loop-2026-08-12.md`](review-queue-learning-loop-2026-08-12.md) — **Make the review queue produce labels the platform can actually learn from**
  - SCOPED, not started. Three decisions owed (D-LOOP1..3).
- [`rgb-shadow-gate-2026-08-12.md`](rgb-shadow-gate-2026-08-12.md) — **Use the visible crop to reject shadow, not just dirt and glint**
  - SCOPED, not started. One decision owed (D-SHADOW1).
- [`site-customer-orphans-2026-08-12.md`](site-customer-orphans-2026-08-12.md) — **Sites that display a customer name but belong to no customer**
  - SCOPED, not started. Two owner decisions below (D-ORPH1, D-ORPH2) before any code or any backfill.
- [`ungate-the-deliverable-2026-08-12.md`](ungate-the-deliverable-2026-08-12.md) — **Ungating the deliverable without another flight**
  - SCOPED, not started. Two owner decisions (D-UNGATE1, D-UNGATE2). No measurement is missing; both gates key on the wrong thing.
- [`uniform-count-fallback-2026-08-10.md`](uniform-count-fallback-2026-08-10.md) — **Scoping — the uniform-anomaly module count fails open in the expensive direction (2026-08-10)**
  - SCOPED, not built. Needs an owner decision (D1) because every option changes a customer-facing dollar figure.
- [`rtk-tier-2026-08-03.md`](rtk-tier-2026-08-03.md) — **RTK as a product tier**
  - SCOPED, not decided. No code. No prices. Date: 2026-08-03.
- [`lidar-scanning-option-2026-07-29.md`](lidar-scanning-option-2026-07-29.md) — **LiDAR as a scanning option — scoping**
  - SCOPED, NOT STARTED. No code, no hardware commitment. This memo exists to make the decision legible before money or an arc is spent.
- [`automation-and-active-learning-arc-2026-07-20.md`](automation-and-active-learning-arc-2026-07-20.md) — **Scoping — one-command inspection pipeline + active-learning loop**
  - SCOPED 2026-07-20 — devising the way; not yet built. Decisions below are proposals with recommendations. Domain: local operator platform (terranovaoperator/ Qt GUI + tnv/ CLI), with a bridg…
- [`preflight-iec-intake-gap-2026-07-15.md`](preflight-iec-intake-gap-2026-07-15.md) — **Scoping — close the pre-flight IEC acquisition-intake gap**
  - SCOPED, not built (owner call, 2026-07-15). No code in this change. Date: 2026-07-15. Domain: operator intake (tnv/preflight.py, tnv wizard, mobile app), IEC TS 62446-3 / IEC 62446-1 proven…
- [`asset-layout-importer-arc-2026-07-13.md`](asset-layout-importer-arc-2026-07-13.md) — **Asset-layout importer — georeferenced site layout → exact module addressing**
  - SCOPED — decision-pending, NOT started. Frames the load-bearing decisions (D1–D5) for an AskUserQuestion pass before any code. Date: 2026-07-13. Domain: backend ingestion + assets (terranov…
- [`customer-org-hierarchy-staff-portal-2026-07-09.md`](customer-org-hierarchy-staff-portal-2026-07-09.md) — **Customer org hierarchy + Terranova staff oversight + customer portal (2026-07-09)**
  - SCOPED, load-bearing decisions D1–D3 resolved via AskUserQuestion 2026-07-09. Not started. LARGE arc (7 PRs). PR 2 is security-critical (rewrites the tenant-isolation read path) and MUST ge…
- [`mobile-m3-offline-data-layer-2026-07-06.md`](mobile-m3-offline-data-layer-2026-07-06.md) — **Mobile app M3 — offline-first data layer — 2026-07-06**
  - ✅ SCOPED — top LBDs locked via AskUserQuestion 2026-07-06. This is the arc the program memo flagged as "the hardest, highest-risk piece — scope it as its own arc." PR α is this memo; β.1–β.…
- [`epc-punch-list-arc-2026-07-02.md`](epc-punch-list-arc-2026-07-02.md) — **EPC punch-list export arc — 2026-07-02**
  - ✅ SCOPED — LBDs locked via AskUserQuestion 2026-07-02. Implementation PRs β.1 → γ below. The founder chose the more ambitious options (structured Contractor entity + both CSV & branded PDF)…
- [`mobile-app-phase0-access-sync-2026-07-02.md`](mobile-app-phase0-access-sync-2026-07-02.md) — **Mobile app Phase 0 — per-site access + sync API — 2026-07-02**
  - ✅ SCOPED — LBDs locked via AskUserQuestion 2026-07-02. Implementation PRs P0.1 → P0.3 below. Backend (+ one small web UI) prerequisites for the React Native technician app ([technician-mobi…
- [`technician-mobile-app-2026-07-02.md`](technician-mobile-app-2026-07-02.md) — **Technician mobile app (React Native) — 2026-07-02**
  - ✅ SCOPED — top LBDs locked via AskUserQuestion 2026-07-02. This is a multi-phase program, not a single arc: it needs backend prerequisites (per-site access control + a mobile sync API) befo…
- [`competitive-differentiation-roadmap-2026-06-28.md`](competitive-differentiation-roadmap-2026-06-28.md) — **Competitive Differentiation Roadmap — 2026-06-28**
  - SCOPED across 4 sibling memos. Entry-point index for the competitive analysis run 2026-06-28 + the 4 moves it surfaced.
- [`competitive-el-inspection-arc-2026-06-28.md`](competitive-el-inspection-arc-2026-06-28.md) — **Competitive Move #3 — Electroluminescence (EL) drone inspection arc (2026-06-28)**
  - SCOPED, LARGE arc, HARDWARE-DEPENDENT — STATUS UPDATED 2026-06-28 POST-FOUNDER-CONTEXT FROM HELD → ACTIVE. Original scoping had this as "deliberately held with 5 trigger conditions document…

## 📐 MEASURED — a finding, not a plan

- [`finding-identity-2026-09-09.md`](finding-identity-2026-09-09.md) — **Finding identity — what is durable, what is not, and what is refuted**
  - measured. Part 1 implemented; parts 2–3 open.
- [`reflection-gate-fitted-on-its-own-misses-2026-09-05.md`](reflection-gate-fitted-on-its-own-misses-2026-09-05.md) — **The reflection gate was fitted on its own false negatives, and #812 moved its firing rate 57%**
  - 🔴 MEASURED, 2026-09-05. The gate is DEMOTED to annotating — the same move [crop-registration-2026-08-12.md](crop-registration-2026-08-12.md)'s sibling arc made for isgroundcrop in #732.
- [`rgb-dirt-signal-was-registration-2026-09-05.md`](rgb-dirt-signal-was-registration-2026-09-05.md) — **"The RGB dirt feature has no signal" was false. It was pointing at the wrong glass.**
  - 🔴 MEASURED, 2026-09-05. This RETRACTS the founding measurement of the crop-registration arc and the headline of the ground-gate ceiling memo.
- [`visible-sibling-index-fallback-2026-09-05.md`](visible-sibling-index-fallback-2026-09-05.md) — **4.5% of frames had no visible sibling, and the filename timestamp is not the capture time**
  - ✅ MEASURED AND FIXED, 2026-09-05. 165 of 3,638 frames recovered; unresolved is now 0.00%.
- [`uniform-head-ground-finding-2026-08-31.md`](uniform-head-ground-finding-2026-08-31.md) — **The block-087 module-outage findings are instrument drift, not outages**
  - 🔴 MEASURED, then CORRECTED 2026-09-01. The conclusion holds and is now supported by stronger evidence. The mechanism this memo originally gave was wrong, and so was the table it rested on.…
- [`taxonomy-producer-gap-2026-08-20.md`](taxonomy-producer-gap-2026-08-20.md) — **The taxonomy promises 15 classes. Real flights produce 4.**
  - MEASURED 2026-08-20, across every analysis/anomalies.json on disk.
- [`unbiased-rejector-validation-2026-08-19.md`](unbiased-rejector-validation-2026-08-19.md) — **The rejector, measured on a uniform random sample**
  - MEASURED, 2026-08-19. The first unbiased evaluation this model has had, and it corrects two figures I previously reported as honest.
- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — **500 adjudicated detections, block 087 — what the labels say**
  - MEASURED, 2026-08-13. The first field-labelled corpus the platform has ever had.
- [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md) — **Stratum B scored — the hotspot blindness holds at 5x the sample**
  - ✅ FINDING — measured, not estimated. Date: 2026-08-05. Companion to [stratum-a-finding-2026-08-04.md](stratum-a-finding-2026-08-04.md); the two strata are never pooled.
- [`stratum-a-finding-2026-08-04.md`](stratum-a-finding-2026-08-04.md) — **Stratum A scored — -prod is MODEL-blocked, and the failure is class-specific**
  - ✅ FINDING — measured, not estimated. The blind-labelled systematic stratum has been scored through the production path. Date: 2026-08-04.
- [`uniform-anomaly-finding-2026-08-04.md`](uniform-anomaly-finding-2026-08-04.md) — **uniformanomaly finds the dead strings — and can now be scored properly**
  - ✅ FINDING + enabling change. Date: 2026-08-04. Companion to [stratum-a-finding-2026-08-04.md](stratum-a-finding-2026-08-04.md), which measured the hotspot head.
- [`panel-segmentation-gap-2026-07-15.md`](panel-segmentation-gap-2026-07-15.md) — **The detector has no idea where the panels are — and never did**
  - FINDING (settled + measured). FIX NOW DECIDED — see below.
- [`audit-logging-arc-2026-06-23.md`](audit-logging-arc-2026-06-23.md) — **Audit logging arc — 2026-06-23**
  - open. Arc memo for the audit-logging pilot-readiness gap picked from [pilot-readiness-eval-2026-06-23.md](pilot-readiness-eval-2026-06-23.md) (Tier-S2). Memo-only PR; the code PR(s) come af…

## ❔ No parsed status

- [`platform-functionality-readiness-2026-10-19.md`](platform-functionality-readiness-2026-10-19.md) — **What the TerranovaDrones platform can do, and how ready it is — 2026-10-19**
- [`screening-price-2026-10-19.md`](screening-price-2026-10-19.md) — **The screening price — 2026-10-19**
  - DECIDED by the owner 2026-10-19 after a pricing review and a business-strategy review; built in the same PR as this memo.
- [`zeitview-shaped-report-2026-09-16.md`](zeitview-shaped-report-2026-09-16.md) — **The Permian report, reshaped to what the customer asked for**
  - ACTIVE, building. Three owner decisions taken 2026-09-16 (below).
- [`field-assessment-second-signature-2026-09-15.md`](field-assessment-second-signature-2026-09-15.md) — **Field proposes, office confirms — the second signature on "not a defect"**
  - ACTIVE. Owner decisions 2026-09-15: the flow ("field proposes, office confirms"), the name (fieldassessment), and the value set (notadefect, duplicate, needsrevisit).
- [`platform-state-review-2026-09-15.md`](platform-state-review-2026-09-15.md) — **Where the TerranovaDrones platform stands — 2026-09-15**
- [`platform-state-review-measurements-2026-09-15.md`](platform-state-review-measurements-2026-09-15.md) — **Measurement review — 8 headline conflicts, settled by measurement — 2026-09-15**
- [`dead-lbd-detection-2026-09-10.md`](dead-lbd-detection-2026-09-10.md) — **Detecting a dead LBD — measured, and the ortho is not the blocker**
- [`multiple-faults-per-module-2026-09-10.md`](multiple-faults-per-module-2026-09-10.md) — **Can one module carry two faults? — scope**
- [`gui-webapp-newhire-review-2026-09-06.md`](gui-webapp-newhire-review-2026-09-06.md) — **GUI, web app and new-hire review (2026-09-06)**
- [`substation-path-to-deliverable-2026-09-06.md`](substation-path-to-deliverable-2026-09-06.md) — **Substation: what actually stands between it and a deliverable (2026-09-06)**
- [`flight-capture-checklist-2026-08-25.md`](flight-capture-checklist-2026-08-25.md) — **Capture checklist — Permian block 087, Tuesday 2026-08-25**
  - planned. Every clause below is quoted from thermography/extract/solar/rjpeg.py, which is the authority — if this disagrees with it, that file wins.
- [`submodule-emitter-dead-path-2026-08-25.md`](submodule-emitter-dead-path-2026-08-25.md) — **The sub-string emitter has never constructed a record**
  - The four fatals are FIXED (D-SM1, #721). ⛔ Emission was turned ON (#722) and turned back OFF the same day (#723) after a four-agent review — see "Why emission was turned back off". The bloc…
- [`mobile-thermal-image-cache-2026-08-21.md`](mobile-thermal-image-cache-2026-08-21.md) — **The field app's thermal images expired 15 minutes after sync**
  - FIXED — bytes are cached during sync.
- [`competitor-anchors-2026-08-20.md`](competitor-anchors-2026-08-20.md) — **Competitor price + value anchors — real, sourced, and scope-matched**
  - REFERENCE. Numbers below are public vendor statements, not audited.
- [`submodule-diode-detection-2026-08-12.md`](submodule-diode-detection-2026-08-12.md) — **Sub-module / bypass-diode detection — the 59% class**
  - PR-1 DONE 2026-08-19 — and it moves the blocker. On the critical path by owner decision (D-UNGATE2 → NO: no report ships until this lands).
- [`platform-status-walkthrough-2026-08-03.md`](platform-status-walkthrough-2026-08-03.md) — **Platform walkthrough — what's done, what's pending, what needs rework**
  - Survey, 2026-08-03. Memo only. Supersedes no decision; it exists so the next session can see the whole board rather than the last thing touched.
- [`module-crop-phase-alignment-2026-08-02.md`](module-crop-phase-alignment-2026-08-02.md) — **Module crop phase alignment — the crops are on the wrong modules**
- [`multi-site-generalisation-2026-07-30.md`](multi-site-generalisation-2026-07-30.md) — **Multi-site generalisation — what is calibrated to one desert, and how it fails**
  - SCOPING ONLY. No code, no schema, deliberately nothing built yet.
- [`r1-permian-validation-runbook-2026-07-14.md`](r1-permian-validation-runbook-2026-07-14.md) — **R1 ingestion runbook — 2W Permian validation flight**
- [`first-real-data-validation-plan-2026-07-13.md`](first-real-data-validation-plan-2026-07-13.md) — **First real-data validation — staged, block-first plan**
  - ACTIVE plan. Date: 2026-07-13. Updated 2026-07-14 with the authoritative engineering site plan (owner supplied the Ørsted/Blattner overall site plan PDF + field-map photos). Motivating case…
- [`train-detectors-arc-2026-07-13.md`](train-detectors-arc-2026-07-13.md) — **Train-the-Detectors Arc — bring in-house defect detection to production**
- [`strategic-direction-2026-07-03.md`](strategic-direction-2026-07-03.md) — **Strategic direction (successor) — 2026-07-03**
  - owner-set strategic direction. Extends (does not supersede) [strategic-direction-2026-06-23.md](strategic-direction-2026-06-23.md). The three priorities in that memo still stand; this memo…
- [`customer-onboarding-newcomer-assessment-2026-06-28.md`](customer-onboarding-newcomer-assessment-2026-06-28.md) — **Customer-onboarding newcomer assessment — 2026-06-28**
- [`pilot-tech-newcomer-assessment-2026-06-26.md`](pilot-tech-newcomer-assessment-2026-06-26.md) — **Pilot/tech newcomer assessment — 2026-06-26**
- [`gui-replaces-cli-doc-audit-2026-06-24.md`](gui-replaces-cli-doc-audit-2026-06-24.md) — **GUI-replaces-CLI doc audit — 2026-06-24**
- [`operator-gui-newcomer-assessment-2026-06-24.md`](operator-gui-newcomer-assessment-2026-06-24.md) — **Operator-GUI fresh-hire newcomer assessment — 2026-06-24**
- [`solar-substation-feature-stocktake-2026-06-24.md`](solar-substation-feature-stocktake-2026-06-24.md) — **Solar + substation feature stocktake — 2026-06-24**
  - scoping memo; no code in this PR. Single-doc artifact that materialises what's missing on the in-focus verticals (priority 1 of the [2026-06-23 strategic-direction memo](strategic-direction…
- [`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md) — **Pilot-readiness evaluation — 2026-06-23**
  - open. Memo-only artifact; ranks the remaining gaps between "works on the founder's laptop" and "first real customer can use it on real data without losing trust or data." Decision on which…
- [`three-perspective-evaluation-2026-06-13.md`](three-perspective-evaluation-2026-06-13.md) — **Three-perspective evaluation — 2026-06-13**
  - open. Memo-only artifact; surfaces 2-3 candidate moves for the next session ranked by customer-value / scope. Decision on which move to pick happens out-of-band with the platform owner via…
