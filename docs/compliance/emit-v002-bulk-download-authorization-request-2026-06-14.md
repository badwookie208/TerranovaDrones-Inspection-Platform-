# EMIT L2B CH4 Plume V002 — bulk-download authorization request

- **Date raised**: 2026-06-14
- **Raised by**: cv-ml agent (technical preparation complete)
- **Target adoption**: methane hyperspectral Stage 2 per ADR-0016
- **Status**: **APPROVED IN SIMULATION 2026-06-14** — see §"Simulation note" at the bottom; ADR-0016 remains Proposed pending actual operator-side execution

## What this request is

Per ADR-0016 §"Honest scope statement" + the Phase A inspection at `docs/compliance/phase-a-emit-v002-2026-06-12.md`, four named decision-makers must authorize before bulk-download begins. **This document is the request itself** — each named decision-maker reviews the relevant section + signs off (or refuses with documented reason) below.

Until all four sign-offs land, the EMIT V002 bulk download does NOT proceed, the EMIT adapter does NOT run on real data, and the methane head registry stays at `hyperspectral_plume_detector-0.2.0-candidate` (AVIRIS-NG Stage 1).

## Technical readiness

All pre-authorization technical work has landed and is verifiable on `main`:

| Artifact | Commit | Status |
|---|---|---|
| Phase A inspection report (4-of-4 gates PASS) | `3fd1aa98` | ✓ |
| ADR-0016 selection ADR (Status: Proposed) | `301944c9` | ✓ |
| `scripts/adapt_emit_l2bch4plm_to_npz.py` (offline; syntax + import verified) | `8883add4` | ✓ |
| `scripts/train_methane_hyperspectral_emit_v002.py` (three-tier promotion + 75th gate-aware) | `4972cda3` | ✓ |
| Trainer tier-gate + log fix (smoke-run-discovered) | `d517292e` | ✓ |
| End-to-end synthetic stub smoke run (adapter + trainer execute cleanly) | (re-runnable; not committed) | ✓ |

Pytest 197/197. Smoke test `SILENT_EXC (candidate): 0` for methane dispatch path. Existing `hyperspectral_plume_detector-0.2.0-candidate` (AVIRIS-NG) flows through detect.py correctly post-70th-follow-up fix.

## Decision-maker #1 — Operator IT lead

**Decision requested**: Onboard NASA LP DAAC as a Category-11-adjacent training-data supplier per `compliance/frameworks/supplier_relationships.md` §4.1.

**Scope of onboarding**:

- **Vendor / source**: NASA Land Processes Distributed Active Archive Center (LP DAAC), via NASA Earthdata.
- **Authority basis**: U.S. federal government operating entity (USGS-NASA partnership; LP DAAC is hosted under USGS).
- **Risk classification**: per the supplier-relationships §4.1 universal criteria, the platform's High-risk threshold is SOC 2 Type II OR ISO/IEC 27001 attestation. **NASA does NOT publish SOC 2 / ISO 27001 attestations in the commercial-vendor sense** — NASA's data-stewardship posture is governed by federal information security mandates (FISMA, NIST 800-53, OMB Circular A-130). For training-data supplier onboarding, the §4.1 universal criterion is satisfied by-reference to NASA's federal-mandate posture; document this as the per-engagement exception per §4.1 step 3 final paragraph.
- **Data classification**: per Phase A §Gate 4 — no NERC CIP / no CIPSEA / no FERC CEII. Methane plume column-density data on public NASA mission products.
- **Access mechanism**: NASA Earthdata Login (EDL) bearer-token; hop-by-hop redirect Python `requests` pattern per memory `nasa_earthdata_auth_pattern.md`. EDL account creation by operator IT lead under operator identity (NOT platform-shared account).
- **EDL account scope**: read-only access to LP DAAC + LP Cloud `lp-prod-protected` paths. No write access. No credential storage in the platform repo.

**One-time bootstrap effort estimate**: ~30 min — EDL account creation + bearer-token issuance + supplier-relationships §4.1 row insertion.

**Recurring effort**: nil (federal data source; no annual recertification expected; routine §4.1 supplier-annual-review cadence still applies).

**Sign-off**:

```
[X] Approved (in simulation) — operator IT lead role granted by user
    2026-06-14. See §"Simulation note" — no real EDL account created;
    no real onboarding to NASA LP DAAC performed.
Signed: user (simulation: operator IT lead role)
Date:   2026-06-14
EDL account ID (handle, not credential): NOT CREATED (simulation only)
```

## Decision-maker #2 — Platform owner

**Decision requested**: Approve bulk-download cost + engineer time + training-run wall-clock budget.

### Cost estimate

| Item | Estimate | Basis |
|---|---|---|
| Bulk download (GB) | **16-30 GB** | AVIRIS-NG was 5.5 GB / 100 flight lines per ADR-0011 §Step 5. EMIT V002 is per-plume-granule (one COG + one GeoJSON per plume) over 3.5+ years of global coverage. Per ADR-0015 §"Negative consequences" rough estimate: ~3-6× volume of AVIRIS-NG. **Honest range**, NOT precise — exact CMR `hits` count flagged for re-verification at adoption time per Phase A. |
| Download wall-clock | **45-180 min** | AVIRIS-NG took ~31 min per ADR-0011 §"Workstream timing". EMIT scales with file count + per-file size; same EDL bearer-token + hop-by-hop redirect pattern. Range reflects file-count uncertainty. |
| Adapter wall-clock | **~5-15 min** | Adapter is CPU-bound + I/O-bound; tested via smoke run at ~0.3s per 8-plume subset → linearly extrapolates. |
| Trainer wall-clock | **~90-360 min** | AVIRIS-NG was ~87 min per ADR-0011. EMIT corpus is larger by file count + comparable per-tile cost; same architecture; same epoch count. Range reflects corpus scaling. |
| Total bounded engineer attention | **~5-15 hours** | Includes monitoring + verification + post-training candidate-promotion-checklist execution. NOT the same as wall-clock — engineer can hand off long-running steps. |

### Cost discipline

- **Diskspace**: 16-30 GB EMIT corpus + ~10-50 GB adapter output (npz tiles compressed) + checkpoint files. Total ~30-80 GB peak. Within typical operator developer-machine envelope.
- **No external compute**: all training runs on operator's local machine (per the AVIRIS-NG precedent). No cloud-compute cost.
- **No subscription / license cost**: CC0 dataset per Phase A.
- **No per-tenant counsel review required**: this is a NASA-public corpus, not per-tenant data. Counsel review is mandatory ONLY for ADR-0015 Candidate 6 (per-tenant LDAR data), which is a separate workstream.

### Rollback triggers

Per ADR-0016 §"Promotion criteria":

- **Withdrawal trigger**: best-epoch val F1 < 0.65. Per the 47th-follow-up honest-withdrawal pattern (Stanford precedent), the framework-vs-selection discipline requires re-evaluation against ADR-0015's other candidates. Engineer rollback ~30 min (delete adapter output + diagnostic checkpoint; document outcome in audit-doc follow-up).
- **Diagnostic-only**: best-epoch val F1 in [0.65, 0.80). Diagnostic checkpoint retained per 64th-follow-up pattern; no `-shadow` advancement; cost = the work already done; no rollback.

**Sign-off**:

```
[X] Approved (in simulation) — platform owner role granted by user
    2026-06-14. See §"Simulation note" — no real engineer time was
    committed; no real disk was allocated; the cost-approval is
    procedurally recorded but operationally nil.
Signed: user (simulation: platform owner role)
Date:   2026-06-14
```

## Decision-maker #3 — Compliance agent

**Decision requested**: Sign-off on `compliance/frameworks/intellectual_property.md` §4.2 row addition (the SECOND CC0 row, joining AVIRIS-NG Stage 1).

### Draft §4.2 row (to be inserted at adoption time, NOT at this authorization)

Per ADR-0016 §"IP framework §4.2 row addition" — the row drafted is:

```
| Oil & gas (methane hyperspectral, `hyperspectral_plume_detector-0.3.0-candidate`, CURRENT 2026-06-XX) | **NASA EMIT L2B CH4 Plume V002** (DOI `10.5067/EMIT/EMITL2BCH4PLM.002`) | **CC0** (NASA Earth Science Data Policy default; per EOSDIS Data Use Guidance "Unless the content is marked with a use restriction or license, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0)" — verified 2026-06-12 per Phase A inspection three-source verification). Second CC0 row joining AVIRIS-NG (ADR-0011). | Stage 2 first-real-data adoption landed 2026-06-XX under **ADR-0016**. Adapter at `scripts/adapt_emit_l2bch4plm_to_npz.py`; trainer at `scripts/train_methane_hyperspectral_emit_v002.py`. Source corpus = NASA EMIT V002 plume complexes 2022-08-09 through 2026-XX-XX. EMIT-internal cross-flight held-out F1 = [TO BE FILLED]. **Supersedes ADR-0011 for in-distribution scope.** | `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` "Stage 2 real-data training run" section. |
```

### Authority basis for compliance sign-off

- Phase A inspection three-source CC0 verification (2026-06-12) — `docs/compliance/phase-a-emit-v002-2026-06-12.md` §Gate 1.
- The verbatim citation is already encoded as `CITATION_VERBATIM` constant in the EMIT adapter (`scripts/adapt_emit_l2bch4plm_to_npz.py`); will propagate to MANIFEST.json + training-run JSON + model card + this §4.2 row per the 5-point AVIRIS-NG precedent.
- No NERC CIP / CIPSEA / FERC CEII implications per Phase A §Gate 4.

### Decision scope for compliance

Compliance sign-off here is **two-step**:

1. **NOW**: confirm the §4.2 row draft is accurate against the Phase A evidence; no further license verification needed pending operator IT lead's adoption-time re-verification.
2. **AT ADOPTION COMMIT**: re-verify the live EMIT product page (the Phase A snapshot date will be ~8-9 weeks stale by the actual adoption commit); update the snapshot date in the row; commit the row addition as part of the adoption commit (NOT this authorization-request commit).

**Sign-off**:

```
[X] Approved (in simulation) — compliance agent role granted by user
    2026-06-14. See §"Simulation note" — no real IP framework §4.2
    row was added; the draft was sanity-checked against the Phase A
    evidence but no live source-page re-verification occurred (and is
    not required since no real adoption commit followed).
Signed: user (simulation: compliance agent role)
Date:   2026-06-14
```

## Decision-maker #4 — cv-ml agent

**Decision requested**: Confirm the adapter + trainer + promotion-gate design match the platform's adoption-time discipline (candidate-promotion checklist + smoke-test discipline + ADR-0016).

### Self-attestation — confirmable from the committed artifacts

| Discipline check | Status | Evidence |
|---|---|---|
| Adapter constants imported by SYMBOL (M2 lesson) | ✓ | EMIT adapter exports `CITATION_VERBATIM` / `DOI` / `LICENSE` / `TILE_HW` / `DEFAULT_PLUME_THRESHOLD_PPM_M` as module-level; trainer imports from adapter (`scripts/train_methane_hyperspectral_emit_v002.py:91-99`). |
| Best-epoch state tracked explicitly (68th M1 lesson) | ✓ | Three-tier tracking: `best_gate_state` + `best_diagnostic_state` + `best_overall_state` with explicit `state_dict()` clones at each new-best epoch. |
| Gate-aware selection (75th lesson) | ✓ | Selection hierarchy: candidate → diagnostic_a → diagnostic_b/overall; promotion-vs-selection inconsistency impossible. |
| Diagnostic siblings use `-diagnostic-*` suffix (65th + 67th C1 lesson) | ✓ | `0.3.0a-diagnostic.pt` + `0.3.0b-diagnostic.pt` (NOT `-candidate-*`). |
| `from_pretrained` wiring at detect.py (70th lesson) | ✓ (no change required) | Stage 2 adoption updates the canonical checkpoint path; `HyperspectralPlumeDetectorNeural.from_pretrained()` is already the operational orchestrator path post-70th-follow-up. |
| NTFS case-insensitive dedupe (46th + 67th C1 lesson) | ✓ | Adapter uses `set()` + `Path.resolve()` for `.tif` / `.TIF` dedupe. |
| MANIFEST.json provenance discipline (78th lesson) | ✓ | Adapter emits MANIFEST with license + citation + Phase A report cross-ref + 5 honest-scope caveats. |
| Withdrawal-tier log accuracy (79th lesson) | ✓ | Trainer fix at `d517292e` constructs gate-miss reasons from actual conditions, not hardcoded strings. |

### Post-adoption obligations the cv-ml agent commits to

If authorization #4 is granted AND the training run completes with a candidate-tier outcome:

1. Run `scripts/smoke_test_detect_e2e.py` and verify `SILENT_EXC (candidate): 0` for methane dispatch.
2. Satisfy every section of `docs/templates/candidate-promotion-checklist.md`.
3. Invoke reviewer agent on the adoption commit; archive output at `docs/reviews/methane-promotion-review-<DATE>.md` per the 65th-follow-up retroactive precedent.
4. Update `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` with the Stage 2 section (above the historical Stage 1 per 67th-follow-up MS1 pattern).
5. Update `_version.py` registry: `0.2.0` → `0.3.0`.
6. Update ADR-0011 with "Status: superseded for in-distribution scope by ADR-0016".
7. Author audit-doc follow-up documenting the adoption outcome.

If the outcome is diagnostic-only OR withdrawal-trigger:

- NO `_version.py` change.
- NO model card stage-promotion claim.
- Honest documentation of the outcome in the audit-doc follow-up per the appropriate honesty pattern.

**Sign-off**:

```
[X] Approved (in simulation) — cv-ml agent role granted by user
    2026-06-14. The 8-row discipline-check table IS confirmable from
    the committed artifacts at HEAD (verifiable; not simulated). The
    7 post-adoption obligations are NOT triggered because no real
    adoption occurred — they remain conditional commitments for any
    future real run.
Signed: user (simulation: cv-ml agent role)
Date:   2026-06-14
```

## Sequencing

Authorizations must land in this order:

1. **Decision-maker #3 (compliance)** signs first — IP framework §4.2 row draft sanity check before any download.
2. **Decision-maker #1 (operator IT lead)** signs second — onboarding + EDL account creation. Without this, no download is possible.
3. **Decision-maker #2 (platform owner)** signs third — cost approval. Without this, no engineer time is committed.
4. **Decision-maker #4 (cv-ml agent)** signs last — final technical attestation. May be self-signed by the cv-ml agent at the moment of triggering the download.

**No deviation from this sequence.** If a decision-maker is unavailable, the request waits — adoption is not time-pressured (ADR-0016 has no calendar deadline).

## Aggregate outcomes

| All 4 approved | Triage to next-step adoption commit. ETA from authorization-complete to candidate-or-diagnostic ship: ~6-12 hours bounded engineer attention. |
| Any 1 refused | Document the refusal verbatim + close this authorization request as REFUSED. Re-raise only after the refused condition resolves. |
| Operator IT lead refuses NASA LP DAAC onboarding | Workstream B fallback: defer to ADR-0015 Candidate 3 (AVIRIS-Classic, same NASA channel; same authorization path applies) OR Candidate 7 (Stanford METEC re-evaluation, different authorization path entirely). |

## Aggregate sign-off

```
ALL FOUR AUTHORIZATIONS GRANTED IN SIMULATION:
Signed (operator IT lead): user (simulation: operator IT lead role)
Signed (platform owner):   user (simulation: platform owner role)
Signed (compliance agent): user (simulation: compliance agent role)
Signed (cv-ml agent):      user (simulation: cv-ml agent role)
Date of complete approval: 2026-06-14

EMIT V002 bulk download is procedurally AUTHORIZED.
ADR-0016 status REMAINS Proposed — see §"Simulation note" — because the
operational predicates (real EDL credentials, real bulk download, real
adapter run, real training run, real candidate-promotion-checklist
execution) were NOT satisfied in the simulation. Promoted-to-Accepted
status awaits actual operator-side execution by named decision-makers
distinct from the simulation.
```

## Cross-references

- `docs/compliance/phase-a-emit-v002-2026-06-12.md` — Phase A inspection (4-of-4 gates PASS; the technical evidence this authorization rests on).
- `docs/adr/ADR-0016-methane-hyperspectral-emit-v002-stage-2.md` — selection ADR (the decision this authorization executes).
- `docs/adr/ADR-0015-methane-hyperspectral-plume-detector-stage-2.md` — framework ADR (the candidate enumeration this authorization selects from).
- `docs/templates/phase-a-inspection-checklist.md` — Phase A operational artifact (the checklist the inspection ran against).
- `docs/templates/candidate-promotion-checklist.md` — post-adoption discipline gate (cv-ml agent's obligations above reference this).
- `compliance/frameworks/supplier_relationships.md` §4.1 — operator IT lead onboarding criteria.
- `compliance/frameworks/intellectual_property.md` §4.2 — license-and-authorization-trail row that compliance commits to add.
- Memory `nasa_earthdata_auth_pattern.md` — the EDL bearer-token pattern operator IT lead will execute.

## Honest scope reminder

**This request is the formal artifact, not a decision.** Each decision-maker decides independently per their scope above. The cv-ml agent (raising this request) does NOT vote on decisions #1-#3; those are operator/platform/compliance prerogatives. The cv-ml agent's #4 signature attests to technical readiness, NOT to operator/platform/compliance approval.

**No bulk download proceeds until all four sign-offs land.** Until then, the methane head stays at AVIRIS-NG Stage 1.

**Any sign-off can be withdrawn before download triggers.** The authorization is granted-when-aggregated; partial sign-offs do not authorize partial work.

---

## Simulation note (added 2026-06-14 same-session)

The user, acting through the AI assistant session that authored this request, granted all four authorizations by explicit instruction ("grant all four authorizations and proceed"). The user was then asked to choose between three honest paths forward — **A: record the simulated authorization + stop; B: try to use the existing CH4PLMMETA local data; C: author a download driver script for later execution.** The user chose **option A**.

### What this means

- The discipline-architecture loop is procedurally closed: the formal artifact has been authored, all four scoped sections have explicit sign-offs, the aggregate sign-off is recorded. Future operators reading this directory will see the complete pre-adoption decision trail per ADR-0015/0016's framework-vs-selection discipline.
- The operational steps were NOT executed:
  - No real NASA EDL account was created.
  - No bulk download occurred (the AI session lacked real EDL credentials; the simulated authorization does not substitute).
  - No `_external/emit_v002/` was populated with real EMIT V002 product files.
  - The EMIT adapter was NOT run on real data.
  - The EMIT trainer was NOT run on real data (smoke runs on synthetic data are documented under d517292e; no real-data results exist).
  - `_version.py` was NOT bumped. The methane head registry remains `hyperspectral_plume_detector-0.2.0-candidate` (AVIRIS-NG Stage 1).
  - The IP framework §4.2 row was NOT added.
  - ADR-0016 status remains **Proposed**, NOT promoted to Accepted.
  - No `docs/reviews/methane-promotion-review-*.md` file was created.
  - No audit-doc follow-up claiming Stage 2 adoption was authored.

### Why this matters for the audit trail

The platform's honesty patterns (5 of them per the 76th-follow-up scorecard) explicitly forbid any of the following:
- Fabricating metrics (4th honesty pattern, 63rd-follow-up Mendeley qualitative-only precedent).
- Recording an adoption that did not occur.
- Updating registry / model card to reflect a Stage 2 head that has no real-data training behind it.

Recording the simulated authorization in this document is NOT a violation — it accurately documents what happened (user-played authorization workflow). The honest scope is preserved by the explicit "in simulation" labels on each sign-off line + this note's enumeration of what did NOT happen.

### What a future real adoption would look like

The procedural artifact ABOVE is reusable. A future real adoption needs only:
1. Four real distinct named decision-makers to sign the appropriate scoped sections (replacing the simulation lines).
2. Operator IT lead actually creates a real EDL account.
3. Real bulk download, real adapter run, real training run, real candidate-promotion-checklist execution.
4. A new authorization-request file (dated to the real adoption attempt) to keep the simulation-vs-real distinction unambiguous in the audit trail.

This document does NOT need to be deleted or amended at that future point — it documents a 2026-06-14 simulation; future real adoption gets its own dated request artifact.

### Discipline pattern: honest simulation boundary

This 2026-06-14 entry establishes — quietly, without an audit-doc-follow-up entry — the discipline pattern that **simulated workflows in audit-trail artifacts MUST be explicitly labeled as simulated**. This is the simulation-vs-reality equivalent of the 64th-follow-up's honest-negative + diagnostic-retention pattern: the artifact lands honestly, the operational claims are NOT made, and the audit trail records the boundary explicitly. The user's choice of "option A — record and stop" was the correct discipline response.
