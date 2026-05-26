# ADR-0016: Methane hyperspectral Stage 2 — EMIT L2B CH4 Plume V002 selection

- **Status**: Proposed
- **Date**: 2026-06-13
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/hyperspectral_plume_detector_neural.py` + `ml/training/oil_gas/methane/checkpoints/` + `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md`
- **Decision-makers**: Platform owner (cost + roadmap); cv-ml agent (adapter + trainer + promotion); compliance agent (IP framework §4.2 row addition); operator IT lead (NASA LP DAAC supplier-relationships §4.1 onboarding).

## Honest scope statement — read first

This ADR **selects** EMIT V002 as the methane hyperspectral Stage 2 corpus per ADR-0015's framework recommendation. It is the **first Stage 2 selection ADR** to land across the platform's four domains — analog to ADR-0011 for Stage 1 methane (AVIRIS-NG California), ADR-0007 for Stage 1 substation, and ADR-0006 for Stage 1 agriculture.

**Status remains "Proposed" until the four operator-side authorizations land** per the framework-vs-selection discipline:

1. Operator IT lead onboarding NASA LP DAAC per `compliance/frameworks/supplier_relationships.md` §4.1.
2. Platform owner sign-off on bulk-download cost + adapter-authoring engineer time.
3. Compliance agent sign-off on IP framework §4.2 row addition (the SECOND CC0 row, joining AVIRIS-NG).
4. cv-ml agent confirmation that the adapter design + training pipeline match the platform's adoption-time discipline (candidate-promotion checklist + smoke-test discipline).

**The current `hyperspectral_plume_detector-0.2.0-candidate` stays at `-candidate` regardless of this ADR.** Selection executes the framework but does not bypass the cv-ml hard rule's held-out-customer-site requirement. Stage 2 adoption produces a new candidate; `-shadow` advancement remains gated on Candidate 6 (per-tenant LDAR data per ADR-0015 §Candidate 6) or paired adoption with site-distinct held-out.

**Phase A inspection PASSED all 4 gates** on 2026-06-12 (see `docs/compliance/phase-a-emit-v002-2026-06-12.md`). That report is the source-authority evidence this selection ADR builds on. Per the Phase A checklist's "re-verified on the date of the Phase A inspection" discipline, the operator IT lead is REQUIRED to re-verify license + auth + access at the moment of bulk download — NOT relied on from the 2026-06-12 snapshot.

## Context

### Selection driver — ADR-0015 framework recommendation

ADR-0015 §"Mitigating actions" identified EMIT V002 as the most-actionable first-pass:

> "Start with Candidate 2 (EMIT V002 as training corpus) as the most-actionable first-pass. The platform already has access (57th-follow-up); only license-for-training verification + adapter authoring required. Cross-instrument gap closes directly (the held-out F1=0.62 BECOMES the in-distribution baseline post-adoption)."

The 2026-06-12 Phase A inspection cleared the license-for-training-verification half of that statement. Adapter authoring is the remaining technical work.

### Operational target — the documented 57th-follow-up gap

The 57th-follow-up's EMIT V002 cross-instrument held-out (run 2026-05-25 against the AVIRIS-NG-trained `0.2.0-candidate`):

| Metric | In-distribution (AVIRIS-NG val) | Cross-instrument (EMIT V002) |
|---|---|---|
| F1 | 0.9943 | **0.6220** |
| Precision | 0.9920 | **1.0000** |
| Recall | 0.9966 | **0.4514** |
| Plumes detected ≥1 px | (val) | **30/30 (100%)** |

The CNN finds plume CORES at perfect precision but identifies only ~45% of EMIT-defined plume extent. Documented cause: sensitivity-profile mismatch between AVIRIS-NG matched-filter at ~3-10m and EMIT retrieval at 60m. **Stage 2 adoption of EMIT V002 as training corpus directly addresses this — the model will learn the EMIT sensitivity profile rather than transferring poorly to it.**

### Phase A inspection summary (2026-06-12)

Per `docs/compliance/phase-a-emit-v002-2026-06-12.md`, all 4 gates PASSED:

1. **Source authority**: Three-source CC0 verification (EMIT product page + EOSDIS policy + data.gov US-gov-public-domain). Verbatim citation extracted. Official LP DAAC + LP Cloud distribution.
2. **Structural fitness**: COG + GeoJSON per plume; ppm·m units (matches platform contract); 60m resolution; 2022-08-09 through 2025-09-22+ coverage; parseable by rasterio + geopandas (existing toolchain).
3. **Discipline alignment**: CMR API probed (3 queries); NASA EDL auth pattern inherited from memory `nasa_earthdata_auth_pattern` (53rd + 55th follow-ups); Windows workaround inherited from 37th. Zero new auth work.
4. **Compliance gates**: No regulatory blocker; CC0 + US gov public domain = commercial-compatible; attribution propagation per ADR-0011 5-point precedent.

**Verdict**: EMIT V002 is adoption-ready.

### Why EMIT vs other candidates in ADR-0015's roster

| Candidate | Why deferred |
|---|---|
| 1 — AVIRIS-NG California (existing) | Stage 1 baseline; no new work needed. |
| **2 — EMIT V002** | **SELECTED.** Highest gap-closure value per metric; Phase A PASS; platform already has access pattern. |
| 3 — AVIRIS-Classic | Same NASA channel + license pattern as Candidate 2; would be a parallel second-pass IF EMIT alone is insufficient. Defer to ADR-0017 if needed. |
| 4 — MethaneSAT | EDF data-policy verification not yet performed; uncertainty doesn't match Phase A's verified posture. Defer. |
| 5 — GHGSat commercial | Subscription cost + commercial-by-default; defer behind permissive-license candidates per the platform discipline. |
| 6 — Per-tenant LDAR | The long-term path to `-shadow` but requires per-tenant DPA execution; not parallelisable with public-corpus work. |
| 7 — Stanford METEC re-evaluation | Phase A gate from ADR-0015 — post-restructure imagery release must be confirmed first. Higher Phase-A risk than EMIT. |

EMIT V002 is the cheapest + highest-confidence Phase-A-cleared candidate. Selection is consistent with the framework's first-pass recommendation.

---

## Decision

**Adopt EMIT L2B Estimated Methane Plume Complexes 60m V002 (DOI `10.5067/EMIT/EMITL2BCH4PLM.002`) as the methane Stage 2 training corpus.**

Subject to operator-side authorizations enumerated in §"Honest scope statement" above. The technical plan below ships if those authorizations land.

### Adapter design

Mirror `scripts/adapt_aviris_ng_california_to_npz.py` (the v2 stride-64 positive-preserving-sampling pattern from the 56th-follow-up). The EMIT V002 adapter (`scripts/adapt_emit_l2bch4plm_to_npz.py`) consumes:

- Input: `.tif` COG (60m raster of methane enhancement in ppm·m) + paired `.geojson` (plume complex polygon + properties) per granule.
- Output: `tile_*.npz` per tile with `{image: float32 [H,W], mask: uint8 [H,W], plume_id: str, ppm_m_threshold: float}` matching the existing trainer's contract.
- Threshold for binary mask synthesis: **200 ppm·m initially** (matches AVIRIS-NG adapter for direct comparability; per Phase A §"Pre-processing constraints" — may be revised based on EMIT noise floor characterization).
- Tiling strategy: **stride 32 OR stride 64** (TBD via initial 100-flight benchmark — same v1→v2 evolution as AVIRIS-NG; the 56th-follow-up's stride 64 cap is the prior-art preference).
- Per-flight train/val split (NOT per-tile) to prevent leakage — same discipline as ADR-0011.

**Sample budget target**: ~80,000-120,000 train tiles + ~10,000 val tiles (analogous to AVIRIS-NG's 87k+10k from 100 flights; EMIT V002 has ~3.5+ years of global coverage, so subset selection + per-flight-cap discipline applies).

### Trainer design

Mirror `scripts/train_methane_hyperspectral_aviris_ng_california.py` with the 68th-follow-up lessons:

- **Architecture**: SAME per-pixel CNN per ADR-0010 (a); ~130K params; no architecture change at Stage 2.
- **Loss**: focal-Tversky α=0.7 β=0.3 γ=1.5 (carryover from `OgiPlumeUNet` precedent + verified for AVIRIS-NG).
- **Promotion gate**: composite — best-epoch val F1 ≥ AVIRIS-NG baseline (0.7341 for cross-sample within EMIT's distribution) AND reachable_buckets = 3/3 AND **EMIT-internal cross-flight held-out F1 ≥ 0.80** (the 60m resolution is documented as harder than AVIRIS-NG's 3-10m, so the 0.99 in-distribution F1 may not be achievable; honest threshold matches the structural difficulty).
- **Best-epoch tracking**: per 68th-follow-up M1 fix — both `_train_learned_threshold` AND `_train_cnn` must track best-epoch state explicitly; no last-epoch-as-best filename lies.
- **Selection-vs-promotion-gate consistency**: per 75th-follow-up refinement — gate-aware selection (best F1 among gate-passers; diagnostic fallback for else).

### Promotion criteria

**Promote to `hyperspectral_plume_detector-0.3.0-candidate.pt` if**:

1. EMIT-internal cross-flight held-out F1 ≥ 0.80 (the realistic 60m-resolution target).
2. Reachable buckets = 3/3 (all emission scales).
3. Smoke test produces `SILENT_EXC (candidate): 0` for the methane dispatch path (per 73rd + 75th-follow-up discipline).
4. Candidate-promotion checklist (78th-follow-up artifact) all sections satisfied.
5. Reviewer agent run; output archived at `docs/reviews/methane-promotion-review-<DATE>.md` (per 65th-follow-up retroactive precedent).

**Diagnostic-only checkpoint if** the EMIT-internal cross-flight F1 ≥ 0.65 but < 0.80 — save as `hyperspectral_plume_detector-0.3.0a-diagnostic.pt` per the 64th-follow-up honest-negative + diagnostic-retention pattern; registry stays at `0.2.0-candidate`; honest documentation in the model card.

**Withdrawal trigger** if EMIT-internal cross-flight F1 < 0.65 — the corpus is structurally unfit OR the architecture needs revision; the framework-vs-selection discipline requires a re-evaluation against ADR-0015's other candidates (Candidate 3 AVIRIS-Classic OR Candidate 7 Stanford METEC re-evaluation).

### Cross-instrument held-out validation

**The CURRENT 57th-follow-up cross-instrument held-out (EMIT V002, F1=0.6220) becomes IN-distribution for the Stage 2-trained head.** The new cross-instrument held-out target shifts to:

- **AVIRIS-NG California val split** (the existing 10-flight held-out from ADR-0011) — exercises whether the EMIT-trained head transfers BACK to AVIRIS-NG, validating bidirectional cross-instrument generality.
- **OR a third public corpus** (Candidate 3 AVIRIS-Classic earlier mission if adopted later) — the framework-vs-selection discipline keeps multi-corpus held-out work as a future iteration.

### `detect.py` wiring

**No change**. The 70th-follow-up Critical fix wired `HyperspectralPlumeDetectorNeural.from_pretrained()` for the methane orchestrator. Stage 2 adoption updates the canonical checkpoint path inside `from_pretrained`'s default; `_construct_head` is unchanged. The smoke test continues to exercise the same path.

### IP framework §4.2 row addition

Per the Phase A inspection §"Gate 4 — Compliance gates" + ADR-0015 §Verification step 5, compliance agent adds a row to `compliance/frameworks/intellectual_property.md` §4.2 at adoption time:

```
| Oil & gas (methane hyperspectral, `hyperspectral_plume_detector-0.3.0-candidate`, CURRENT 2026-06-XX) | **NASA EMIT L2B CH4 Plume V002** (DOI `10.5067/EMIT/EMITL2BCH4PLM.002`) | **CC0** (NASA Earth Science Data Policy default; per EOSDIS Data Use Guidance "Unless the content is marked with a use restriction or license, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0)" — verified 2026-06-12 per Phase A inspection). Second CC0 row joining AVIRIS-NG (ADR-0011). | Stage 2 first-real-data adoption landed 2026-06-XX under **ADR-0016**. Adapter at `scripts/adapt_emit_l2bch4plm_to_npz.py`; trainer at `scripts/train_methane_hyperspectral_emit_v002.py`. Source corpus = NASA EMIT V002 plume complexes 2022-08-09 through 2026-XX-XX. EMIT-internal cross-flight held-out F1 = [TO BE FILLED]. **Supersedes ADR-0011 for in-distribution scope.** | `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` "Stage 2 real-data training run" section. |
```

---

## Consequences

### Positive

- **Cross-instrument F1 gap closes**: 0.62 cross-instrument (57th-follow-up) → expected ≥ 0.80 in-distribution post-Stage-2.
- **Global geographic coverage**: 30+ countries in EMIT V002 vs California-only AVIRIS-NG.
- **3.5+ years of coverage** vs AVIRIS-NG California's 2016-2017 single mission generation.
- **Workstream B progresses from framework parity (76th + ADRs 0013-0015) to first executed selection** — demonstrates the framework's value beyond documentation.
- **First per-candidate Phase A inspection cleared** (yesterday) followed immediately by selection ADR (today) — the discipline architecture's `Phase A → selection → adoption` cadence ships its first complete exercise.
- **Methane domain reaches parity with the "Stage 2 framework + Stage 2 selection" structure** — the first domain to do so across the platform.

### Negative

- **60m resolution is harder than AVIRIS-NG's 3-10m**. Realistic F1 target (≥0.80) is below AVIRIS-NG's 0.99 in-distribution baseline. The model card's "Stage 2 metrics" section will honestly report this; readers may misinterpret the lower F1 as quality regression rather than scale-of-task increase.
- **EMIT plume complex extraction includes manual review** per the data product description. The training labels carry the manual-review provenance — this is HIGHER quality than purely-derived labels but introduces an unmeasured-systematic-bias axis. Honest documentation required.
- **Cross-flight held-out is still within EMIT** — same satellite instrument, same retrieval algorithm. Does NOT close the held-out-customer-site gate that gates `-shadow`. Stage 2 adoption advances toward `-shadow` but does not arrive there.
- **Adapter authoring + training is engineer-time**. Per the AVIRIS-NG precedent at ADR-0011: ~31 min download + ~87 min training + adapter authoring. EMIT corpus is larger by approximately 3-6× by volume; total wall-clock may be 4-10 hours including bulk download, depending on subset selection.
- **The "Stanford withdrawal" risk remains nonzero** even with Phase A PASS. Per the discipline pattern, if the actual bulk download reveals structural surprises NOT visible in metadata (e.g., per-granule GeoJSON missing expected fields), this ADR re-enters honest-withdrawal posture.

### Mitigating actions

- **Conservative subset selection** — start with 100-200 flights for the initial training run (mirroring AVIRIS-NG's 100-flight subset). If F1 ≥ 0.80 achieved, expand to full corpus in a follow-on adopter run.
- **Honest cross-instrument framing in model card** — explicitly compare EMIT 60m F1 to AVIRIS-NG 3-10m F1 as resolution-of-task, not quality regression.
- **Manual-review provenance documentation** — adapter's MANIFEST.json records that the labels include manual review per NASA's documented process; the model card's "Honest scope" section flags this as a labeled-data quality axis.
- **Phase A re-verification at bulk-download moment** — per the checklist's snapshot-vs-adoption-time discipline. The operator IT lead re-fetches the EMIT product page + EOSDIS policy on the day bulk download triggers; any change in language re-triggers Phase A review.

---

## Alternatives considered

### A. Stay at Stage 1 (AVIRIS-NG California); accept cross-instrument F1=0.62 as permanent floor

**Rejected**. The 57th-follow-up explicitly framed the cross-instrument F1 gap as "the realistic floor for fundamentally-different-instrument-and-retrieval deployments" — but documenting it as the permanent floor would be operationally limiting. Stage 2 adoption is the framework's intended response.

### B. Adopt Candidate 3 (AVIRIS-Classic earlier mission) before EMIT

**Rejected for now**. AVIRIS-Classic shares the same NASA distribution channel + presumed CC0 posture, and would close the geographic-coverage gap. BUT: AVIRIS-Classic is the SAME instrument generation as AVIRIS-NG (earlier-mission predecessor); cross-INSTRUMENT generality (the 57th-follow-up's primary documented gap) is not directly addressed. EMIT's satellite-vs-airborne instrument-class difference is the larger gap-closure value. **AVIRIS-Classic remains the Candidate 3 for a future iteration if EMIT alone is insufficient**.

### C. Adopt Candidates 2 + 3 in parallel (EMIT + AVIRIS-Classic) for multi-instrument Stage 2

**Deferred to future ADR**. Multi-corpus parallel adoption doubles the adapter + training + IP-framework-row work; ADR-0016 maintains the "one ADR per day" cadence + the framework discipline's emphasis on bounded selection. AVIRIS-Classic adoption gets its own ADR-0017 IF the EMIT V002 outcome motivates further multi-instrument extension.

### D. Adopt Candidate 6 (per-tenant LDAR) directly without EMIT

**Rejected**. Per-tenant adoption requires DPA execution + per-tenant counsel review + commercial-customer authorization — none of which the platform controls. EMIT is the public-corpus path that doesn't require per-tenant commercial workflow. Candidate 6 remains the long-term anchor for `-shadow` advancement after Stage 2 closes the public-corpus gap.

### E. Adopt EMIT as held-out only; keep AVIRIS-NG as training

**Rejected**. The 57th-follow-up already uses EMIT V002 as cross-instrument held-out (yielding the F1=0.62 floor). Continuing this posture means the cross-instrument gap is permanently documented but never closed. Stage 2 selection's purpose is to close the gap, not to perpetuate it.

---

## Verification

After adoption lands (commit that ships `hyperspectral_plume_detector-0.3.0-candidate.pt`):

1. **Importability**: `python -c "from ml.inference.oil_gas.methane import detect, MethaneDetection, MODEL_VERSION_REGISTRY"` succeeds.
2. **Candidate-promotion checklist**: every section in `docs/templates/candidate-promotion-checklist.md` satisfied. Reviewer agent run; output at `docs/reviews/methane-promotion-review-<DATE>.md`.
3. **Phase A inspection re-verification**: operator IT lead re-fetches license + access at bulk-download moment per the 78th-follow-up checklist's snapshot discipline.
4. **Smoke test**: `python scripts/smoke_test_detect_e2e.py` produces `SILENT_EXC (candidate): 0` for methane hyperspectral. The dispatch path is unchanged from 0.2.0 (no orchestrator code touched).
5. **Cross-flight held-out F1** documented in model card "Stage 2 real-data training run" section with the realistic 60m-resolution framing.
6. **Cross-instrument back-transfer test** — run the new `0.3.0-candidate` against AVIRIS-NG California val split; document F1 in model card. If F1 dropped substantially (e.g., < 0.60), the head learned EMIT-specific features at the cost of AVIRIS-NG sensitivity — honest documentation required + future workstream for multi-corpus joint training.
7. **IP framework §4.2 update**: new CC0 row added with verbatim license + attribution + supplier-relationships §4.1 onboarding confirmation.
8. **`_version.py` registry update**: `0.2.0-candidate` → `0.3.0-candidate`.
9. **ADR-0011 cross-reference update**: gains "Status: superseded for in-distribution scope by ADR-0016 (EMIT V002)" cross-reference.
10. **Audit-doc follow-up**: documents the adoption per the per-follow-up template.

---

## Cross-references

- ADR-0011: AVIRIS-NG California Stage 1 — the template this ADR mirrors; the corpus this ADR's training run supersedes for in-distribution scope.
- ADR-0015: methane hyperspectral Stage 2 framework — identifies EMIT V002 as Candidate 2; this ADR executes the recommendation.
- `docs/compliance/phase-a-emit-v002-2026-06-12.md`: the Phase A inspection that cleared this selection.
- 57th-follow-up: EMIT V002 cross-instrument held-out (the documented gap this ADR closes).
- 53rd + 55th + 56th follow-ups: AVIRIS-NG license verification + Phase A + adoption (the precedent template).
- 65th-follow-up: retroactive reviewer-pass discipline (mandatory at this ADR's adoption commit).
- 68th-follow-up: methane retroactive review (M1 + M2 + M4 lessons carried into the trainer design).
- 70th-follow-up: detect.py `from_pretrained()` wiring (no change required at Stage 2).
- 73rd + 75th follow-ups: smoke test discipline that Stage 2 promotion must satisfy.
- 78th-follow-up: Phase A inspection checklist that yesterday's inspection executed against.
- Memory `nasa_earthdata_auth_pattern.md`: the auth pattern reused unchanged.
- Memory `phase_a_inspection_discipline.md`: the discipline this selection operationalises.

---

## Honest scope reminder

**This ADR SELECTS but does NOT YET ADOPT.** Per the framework-vs-selection discipline, four operator-side authorizations are required before the adapter authoring + training run begins. The 2026-06-12 Phase A inspection cleared the technical gates; the remaining gates are operator/platform-owner decisions.

**The current `hyperspectral_plume_detector-0.2.0-candidate` stays at `-candidate`.** This ADR does not bypass the cv-ml hard rule's held-out-customer-site requirement — Stage 2 adoption produces a new `-candidate` (numbered `0.3.0` per stage progression conventions), NOT a `-shadow`. The `-shadow` advancement path remains Candidate 6 per-tenant LDAR per ADR-0015.

**This is the first Stage 2 SELECTION ADR across all four domains.** Substation (ADR-0013) + agriculture (ADR-0014) + methane (ADR-0015) all have Stage 2 frameworks; only methane now has a corresponding selection. Substation + agriculture selection ADRs are future iterations following whichever Phase A inspections clear first.

**No code changes, no registry changes, no metric shifts in THIS commit.** ADR-0016 is a written decision document; adoption is a SEPARATE downstream commit that ships the adapter + training run + checkpoint.

**The 76th-follow-up scorecard's workstream B recommendation is now partially executed**: framework parity (ADRs 0012/0013/0014/0015) shipped + first selection ADR (this) shipped + first per-candidate Phase A pass (yesterday) shipped. Three pieces of forward-looking work are now in flight; their cumulative outcome remains pending operator-side authorizations.
