# ADR-0019: Methane TDLAS Stage 1 — candidate framework

- **Status**: Proposed
- **Date**: 2026-06-18
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/tdlas_plume_detector.py` + `tdlas_plume_detector-0.1.0-scaffold` (current registry) + `ml/cards/oil_gas/methane/tdlas_plume_detector.md`
- **Decision-makers**: Platform owner; cv-ml agent (head + adapter design; contract-gap reconciliation); thermography agent (TDLAS sensor calibration anchor); compliance agent (training-data IP + per-engagement licensing); operator IT lead (per-deployment + per-tenant DPA execution).

## Honest scope statement — read first

This ADR is the **TDLAS Stage 1 framework** — the first-real-data adoption framework for the methane TDLAS sensor type. It is parallel to:

- ADR-0011 (methane hyperspectral Stage 1, AVIRIS-NG)
- ADR-0015 (methane hyperspectral Stage 2 framework)
- ADR-0013 / ADR-0014 (substation / agriculture Stage 2 frameworks)

ADR-0008 (the broad methane framework) covered OGI + TDLAS + hyperspectral at the conceptual level. ADR-0010 + ADR-0011 carried hyperspectral forward into architecture + selection. **TDLAS has had no Stage 1 framework ADR until this one** — the 75th + 77th audit-doc follow-ups flagged this gap by surfacing the TDLAS contract mismatch (head expects GeoDataFrame; orchestrator passes ndarray; the defensive guard at commit `6bcd246c` honestly documents the mismatch but does not close it).

**This ADR enumerates Stage 1 candidates + selection criteria + integration plan; it does NOT make a selection.** Per the framework-vs-selection discipline (ADR-0008 → ADR-0011; ADR-0013 → ADR-0017; ADR-0014 → ADR-0018; ADR-0015 → ADR-0016), the selection requires:

1. Operator IT lead onboarding the chosen vendor / source per `compliance/frameworks/supplier_relationships.md` §4.1.
2. Platform owner sign-off on cost + integration roadmap.
3. Per-tenant counsel review (where utility-tenant data is the candidate).
4. Compliance agent sign-off on the IP framework §4.2 row.

The TDLAS head **stays at `0.1.0-scaffold`** regardless of this ADR. The 77th-follow-up defensive typed guard preserves honest contract surfacing; Stage 1 adoption requires both (a) a corpus to train against AND (b) a contract-reconciliation decision (head accepts ndarray? orchestrator constructs GeoDataFrame? extractor produces GeoDataFrame? — each option below addresses this in §"Integration plan").

The 47th-follow-up Stanford withdrawal precedent looms over this ADR: the canonical TDLAS Stage 1 corpus candidate is **Stanford METEC controlled-release**, which was withdrawn from hyperspectral Stage 1 because it shipped ground-truth-only (no satellite imagery). For TDLAS, the operational question is structurally different — TDLAS measurements ARE per-point data; ground-truth-only release MAY be exactly the data the TDLAS head consumes. The framework below addresses this explicitly.

## Context

### Current TDLAS state

Per `ml/inference/oil_gas/methane/_version.py`:

```python
"tdlas": ModelVersion("tdlas_plume_detector", "0.1.0", "scaffold"),
```

Per `ml/inference/oil_gas/methane/models/tdlas_plume_detector.py`:

- `predict(gdf, capture_pose, extraction_provenance, *, tenant_id, mission_id, site_id, model_version)` — expects `gdf: geopandas.GeoDataFrame` with `ppm_m` column + point geometry per row.
- Algorithm: DBSCAN clustering in UTM-projected metres on 3-D features `(x_m, y_m, log10(ppm_m))`.
- Output: one `MethaneDetection` per cluster; confidence proxy `n / (n + 5)` (uncalibrated; pending controlled-release calibration).
- **77th-follow-up defensive guard** (commit `6bcd246c`): `isinstance(gdf, gpd.GeoDataFrame)` check; raises `TypeError` with operator-readable contract documentation if violated.

Per `thermography/extract/methane/contract.py`:

- `MethaneExtraction.sensor_type ∈ {"ogi", "tdlas", "hyperspectral"}`
- `ALLOWED_UNITS["tdlas"] = ("ppm_m",)`
- `data: Any` — **TDLAS data shape is currently UNCONSTRAINED at the contract level**.

Per the methane orchestrator (`ml/inference/oil_gas/methane/detect.py:185`):

- Passes `extraction.data` straight to `head.predict(...)` for TDLAS sensor_type.
- Per 77th-follow-up: the resulting `TypeError` is caught by the orchestrator's try/except; smoke test classifies as `PASS_WITH_SCAFFOLD_GAP` per the 75th-follow-up stage-aware discipline.

**This is the contract mismatch ADR-0019 must reconcile as part of Stage 1 adoption.**

### Why Stage 1 work matters now (2026-06-18)

Three triggers:

1. **The 75th + 77th audit-doc follow-ups flagged TDLAS as forward-looking work**. The 77th's defensive typed guard improved error-type honesty but explicitly did NOT close the contract gap. ADR-0019 is the natural successor to address it.
2. **Per the 2026-06-15 third scorecard's open-items list**: "TDLAS Stage 1 adoption (forward-looking; 75th + 77th)" is one of the platform's named open workstreams. This ADR addresses the framework half (selection ADR is downstream).
3. **The TDLAS contract gap is the longest-open scaffold-mode discipline gap on the platform**. Solar / methane-hyperspectral / substation / agriculture all reached `-candidate`; OGI is at synthetic-only `-candidate` per the 2026-06-15 convention recognition. TDLAS is at `-scaffold` with documented wiring debt. Stage 1 adoption ADR moves it forward.

### Why TDLAS Stage 1 is structurally different from hyperspectral Stage 1

ADR-0008 + ADR-0011 framed methane Stage 1 around hyperspectral imagery (per-pixel ppm·m rasters). TDLAS produces per-point measurements (single ppm·m value per beam path per timestamp). Structural differences:

- **Data shape**: per-point `(lat, lon, timestamp, ppm_m)` vs per-pixel raster.
- **Geographic coverage**: TDLAS beam paths are sparse linear traverses (vehicle-mounted) or fixed beam paths (perimeter monitoring) vs full-area scenes.
- **Plume isolation**: TDLAS clustering is in geographic-space + concentration-space (DBSCAN); hyperspectral is per-pixel matched-filter + spatial connectivity.
- **License posture of available corpora**: TDLAS has FEWER public corpora than hyperspectral (most TDLAS data is operator-side LDAR; NASA / academic public hyperspectral has no TDLAS analog).
- **Phase A inspection criteria** differ: per-pixel raster format requirements (rasterio readability, CRS, ppm·m units) don't apply; TDLAS requires per-point CSV or GeoJSON with `(lat, lon, timestamp, ppm_m)` columns at minimum.

### What "advancing past `-scaffold`" requires

To move TDLAS to `-candidate`, a Stage 1 corpus must provide ALL of:

A. **Per-point methane measurements** with units convertible to ppm·m (Picarro / Aeris / similar TDLAS instruments output ppm·m directly; some research instruments output mol/m² or absorption-coefficient and require conversion).

B. **Geolocation per measurement** — `(lat, lon)` at minimum; preferably with altitude + timestamp + RTK quality flag.

C. **Operator-confirmed ground-truth labels** for plume vs background — either by controlled-release event timing OR by post-survey LDAR confirmation (operator returned to the site + verified the leak source). Per the 47th-follow-up Stanford lesson: ground-truth-only release is FINE for TDLAS if the ground-truth IS the data.

D. **Held-out-site validation possibility** — per the cv-ml hard rule. Either the corpus spans multiple sites OR a per-tenant data source provides held-out at deployment time.

### Contract reconciliation — three options

The 77th-follow-up surfaced the head-vs-orchestrator contract mismatch. ADR-0019's selection ADR (downstream) must pick one of:

**Option α — Extractor produces GeoDataFrame** (TDLAS-extractor authors a `geopandas.GeoDataFrame` from raw per-point measurements; orchestrator forwards unchanged; head consumes directly).

- Pros: minimal head change; aligns with the head's existing `predict()` signature.
- Cons: requires a TDLAS extractor at `thermography/extract/methane/tdlas.py` (currently scaffold) + the `MethaneExtraction.data` contract gains a TDLAS-specific shape constraint (GeoDataFrame).
- Discipline implication: tightens the `MethaneExtraction` contract; documented at extractor adoption time.

**Option β — Orchestrator bridges ndarray → GeoDataFrame**

- Pros: head signature unchanged; extractor can produce ndarray.
- Cons: orchestrator becomes responsible for constructing geographic objects from raw arrays — requires per-point geolocation provenance the orchestrator doesn't currently see.
- Discipline implication: the 70th-follow-up `from_pretrained` wiring pattern shows orchestrator-bridges are acceptable when contract gaps exist; but THIS bridge requires data the orchestrator doesn't have (geolocation per point).
- **Likely rejected** unless the bridge data is materialized in the extraction (e.g., `extraction.calibration["per_point_geolocation"]`).

**Option γ — Head accepts both ndarray and GeoDataFrame**

- Pros: maximum flexibility.
- Cons: complicates the head's predict signature; risk of silent failure modes; harder to reason about.
- Discipline implication: dual-input contracts are an anti-pattern per the M2 single-source-of-truth lesson from workstream A.

**The selection ADR (ADR-0020 or later) chooses among α/β/γ based on which Stage 1 corpus lands.**

---

## Decision

**TO BE MADE — this ADR documents candidate options + selection criteria. The selection itself awaits operator IT lead onboarding, platform owner cost approval, per-tenant counsel review (where utility-sourced), and compliance sign-off.**

### Candidate dataset roster (2026-06-18 snapshot, NOT autonomously verified per-candidate)

| # | Source | Modality | License (snapshot, NOT re-verified today) | Gap closure | Phase A status |
|---|---|---|---|---|---|
| 1 | **Stanford METEC controlled-release** (per ADR-0009 + 47th-follow-up withdrawal precedent) | Per-event ground-truth + per-instrument readings; multiple sensor types co-deployed (OGI / TDLAS / hyperspectral) at each event | Per-engagement with Stanford EFI / METEC director | A + B + C — controlled-release IS the ground-truth + per-point TDLAS data | **Phase A re-evaluation gate per 47th-follow-up**: confirm whether the post-2024-2025-restructure METEC release includes per-instrument readings (vs the ground-truth-only release that withdrew ADR-0009 for hyperspectral). If TDLAS readings ship → strong Candidate 1. |
| 2 | **NIST Methane Reference Tests** (controlled mass-flow testbeds; emission-rate-traceable) | Mass-flow rate at known release point; multi-instrument observation; potentially TDLAS-instrumented | Per-engagement; US-government / NIST data typically public-domain | A + B + C — NIST traceability is the gold standard for emission-rate calibration | ⚠ NOT verified; operator IT lead must check NIST methane-reference-test publication channel |
| 3 | **Academic publication-accompanying TDLAS datasets** (e.g., methane survey papers from MIT / Stanford / European groups) | Per-paper variability; some publish vehicle-mounted TDLAS traverse data + ground-truth labels | Per-paper terms; CC-BY common in academic publishing | A + B; C variable per paper | ⚠ NOT verified; per-paper outreach required |
| 4 | **Commercial LDAR vendor reference data** (Picarro Surveyor, Aeris Technologies, ABB / GE) | Per-vendor; typically commercial-license-only | Per-engagement commercial agreement | A + B + sometimes C — vendor reference is high-quality but expensive | ⚠ NOT verified; commercial subscription cost gates this candidate |
| 5 | **EPA Methane Challenge / Subpart W reporting data** (US EPA methane reporting program publications) | Aggregated reporting per OOOOb / Subpart W — typically site-level annual aggregates, NOT per-measurement | A — possibly; B + C — aggregation level may be too coarse for per-point training | Public domain (US gov) | ⚠ NOT verified; aggregation-level concern is the gate |
| 6 | **Per-tenant operator-collected TDLAS LDAR data** (same as ADR-0011/0013/0014/0015 Candidate 6 pattern) | Per-tenant proprietary | Per-tenant proprietary; DPA addendum flow-through | A + B + **C (held-out-site)** | Per-tenant — DPA addendum at deployment time |
| 7 | **Continued synthetic augmentation** — extension of any existing synthetic dataset generator | Procedurally-generated TDLAS-style point measurements + plume locations | Platform-owner copyright | A (synthetic) — NOT C | Generator-bounded; would NOT advance to Stage 1 `-candidate` per the 2026-06-15 synthetic-only-`-candidate` convention recognition. Fallback for closing the contract-gap without operator outreach. |

### Selection criteria

A Stage 1 candidate is ADOPTABLE if it satisfies ALL of:

1. **License explicit on host page** (per ADR-0008 §Criterion 3). The WebFetch-verified verbatim license text must be quotable.
2. **Phase A file-format inspection passes** (per `docs/templates/phase-a-inspection-checklist.md` 78th-follow-up). **Particularly important for Candidate 1** — the 47th-follow-up Stanford withdrawal mandates Phase A as the non-negotiable gate.
3. **Per-point measurements with ppm·m units** (or convertible) + per-point geolocation.
4. **Operator-confirmed ground-truth labels** — controlled-release event timing OR post-survey LDAR confirmation.
5. **Compliance agent sign-off** on the IP framework §4.2 row.
6. **Operator IT lead** completes supplier-relationships §4.1 onboarding.

**Additional contract-reconciliation criterion**:

7. **Selection ADR (downstream) explicitly picks Option α/β/γ** for the head-vs-orchestrator contract reconciliation. Without this pick, the Stage 1 adoption commit cannot ship a working pipeline.

### Integration plan (if a candidate is selected)

Mirrors ADR-0011 + ADR-0016 with TDLAS-specific differences:

1. **Phase A inspection** per `docs/templates/phase-a-inspection-checklist.md`. **For Candidate 1 specifically**: re-verify whether the post-restructure METEC release ships per-instrument TDLAS readings (vs the ground-truth-only release that withdrew ADR-0009 for hyperspectral).
2. **License + IP framework §4.2 row addition** — compliance agent commits new row at adoption time.
3. **Contract reconciliation decision** — selection ADR explicitly picks Option α/β/γ from §"Contract reconciliation" above. This decision is BINDING; it propagates into the extractor + orchestrator + head + adapter.
4. **Extractor authoring** — `thermography/extract/methane/tdlas.py` (currently scaffold) must be implemented. For Option α: produces `geopandas.GeoDataFrame`. For Option β: produces ndarray + orchestrator bridges. For Option γ: produces either, head accepts both.
5. **Adapter authoring** — `scripts/adapt_<corpus>_tdlas_to_npz_OR_geojson.py`. Output format depends on the head's training-data contract (the existing scaffold head uses DBSCAN clustering — does NOT need pre-trained weights; "training" may be limited to threshold + epsilon hyperparameter tuning). **Adapter output may differ from the AVIRIS-NG / EMIT adapter pattern** because TDLAS may not require per-tile npz format.
6. **Trainer authoring** — if the head is rule-based (DBSCAN), "training" is hyperparameter tuning (eps + min_samples) against ground-truth-labeled measurements. If a neural variant is introduced (analogous to ADR-0010 for hyperspectral), a per-point classifier or per-cluster classifier is the natural shape.
7. **`detect.py` wiring** — for Option α/γ, `_construct_head("tdlas")` continues to use the existing GeoDataFrame-accepting predict path. For Option β, the orchestrator dispatch at `detect.py:185` constructs a GeoDataFrame before calling predict; the existing `from_pretrained` wiring discipline (70th-follow-up) applies.
8. **Smoke test extension** — `scripts/smoke_test_detect_e2e.py` already covers methane TDLAS (currently as `PASS_WITH_SCAFFOLD_GAP` per 75th). Post-adoption: should produce `PASS` (zero silent exceptions). The selection commit verifies this.
9. **Candidate-promotion checklist** — every section satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run; output archived per the 2026-06-15 gap-#2 dual-path convention.
10. **Audit-doc follow-up** — documents the adoption per the per-follow-up template; OR (per the post-78 cadence shift) as a standalone artifact under `docs/compliance/` if that pattern is preferred at the time.
11. **`_version.py` registry update** — `0.1.0-scaffold` → `0.2.0-candidate` (first real-data tier, per the platform's stage progression conventions — Stage 1 adoption produces a 0.2.0 candidate).

### Promotion to `-shadow` (out of scope for this ADR)

Same constraint as ADR-0013/0014/0015/0016. **Advancement to `-shadow` requires held-out-customer-site evaluation** per the cv-ml hard rule. Candidate 6 (per-tenant) is the long-term path. Candidate 1 (METEC) controlled-release CAN provide cross-site held-out if multiple releases at different sites are in the corpus — to be verified at Phase A.

---

## Consequences

### Positive

- **77th-follow-up contract gap closes** as part of the Stage 1 adoption commit (selection ADR picks Option α/β/γ; selection commit reconciles).
- **TDLAS head advances from `0.1.0-scaffold` to `0.2.0-candidate`** — first time across the platform that a scaffold-mode head moves to real-data candidate (the other 4 candidate-having heads moved from synthetic-only candidates or directly from initial real-data adoption; TDLAS is the first scaffold-to-real-candidate progression).
- **The 47th-follow-up Stanford withdrawal precedent gets revisited**: METEC's ground-truth-only ship which BROKE hyperspectral Stage 1 may actually be EXACTLY what TDLAS Stage 1 needs. This ADR explicitly addresses the structural-fitness reversal.
- **Methane domain reaches structural parity**: post-adoption, all three methane sensor types (OGI / TDLAS / hyperspectral) will be at real-data `-candidate` or above.

### Negative

- **TDLAS public corpora are scarce** — far fewer than hyperspectral (NASA AVIRIS-NG / EMIT) or substation (EPRI Distribution / IEEE PES). The "honest yield rate" from autonomous research is unknown.
- **Commercial-license-only paths** (Candidate 4) introduce per-engagement cost that the platform may not have budget for.
- **Aggregation-level concern** (Candidate 5) may make EPA Subpart W data unsuitable for per-point training even though the license is public-domain.
- **Stanford METEC re-evaluation risk**: if the post-restructure release does NOT include per-instrument TDLAS readings, Candidate 1 fails Phase A the same way ADR-0009 did — and the framework needs to escalate to Candidate 2 (NIST) or Candidate 6 (per-tenant) directly.
- **Contract reconciliation introduces a non-trivial selection-ADR decision** (Option α vs β vs γ). The selection ADR must explicitly pick; defaulting is not an option.

### Mitigating actions

- **Phase A inspection on Candidate 1 (METEC) is the lowest-cost first-pass** — likely an operator email or Stanford EFI portal check. ADR-0017 + ADR-0018 demonstrate that even autonomous Phase A can hit access blockers; budget for operator-side outreach.
- **Candidate 6 (per-tenant)** is the long-term anchor across all methane sensor types. ADR-0019 explicitly notes per-tenant TDLAS LDAR data is the most-realistic path to genuine `-shadow` advancement.
- **Contract reconciliation prep work**: the selection ADR's Option α/β/γ pick can be designed up-front (cv-ml agent + thermography agent collaboration) before a Phase A pass is in hand. The contract decision is independent of the corpus selection.

---

## Alternatives considered

### A. Stay at `-scaffold` permanently; accept TDLAS as a contract-gap forever

**Rejected**. The 75th + 77th audit-doc follow-ups + the 2026-06-15 third scorecard's open-items list all flag this as forward-looking work. Permanently scoping TDLAS as scaffold-only would be operationally limiting + out-of-line with platform's three-sensor-type methane positioning.

### B. Skip framework ADR; jump straight to a specific selection ADR (e.g., "TDLAS Stage 1 = METEC")

**Rejected**. Per the framework-vs-selection discipline (ADR-0008 → ADR-0011 supersession of withdrawn 0009 demonstrates the cost of skipping framework rigor). The framework ADR enumerates fallbacks BEFORE the selection commits to one; this is how the 47th-follow-up Stanford withdrawal stayed bounded.

### C. Author a SECOND TDLAS head (neural variant analogous to ADR-0010 for hyperspectral)

**Deferred to selection ADR or later**. ADR-0010 chose a per-pixel CNN for hyperspectral after considering rule-based vs learned alternatives. The TDLAS head's current rule-based DBSCAN approach (per `tdlas_plume_detector.py`) may be sufficient for Stage 1 — DBSCAN with operator-tuned eps + min_samples is interpretable + auditable. A neural variant could be ADR-0020 or later if rule-based proves insufficient. **NOT a Stage 1 framework decision**.

### D. Pivot to OGI Stage 1 framework instead

**Rejected for this ADR**. OGI is at synthetic-only `0.1.0-candidate` per ADR-0010 (c) + the 2026-06-15 convention. OGI's real-data adoption would be a separate framework ADR (ADR-0020 or later). The 75th + 77th flagged TDLAS specifically as the discipline-gap candidate; this ADR honors that flag.

---

## Verification

After Stage 1 adoption lands (commit shipping `tdlas_plume_detector-0.2.0-candidate.pt` OR equivalent rule-based hyperparameter-tuned artifact):

1. **Importability**: `python -c "from ml.inference.oil_gas.methane import detect, MethaneDetection, MODEL_VERSION_REGISTRY"` succeeds.
2. **Smoke test**: `python scripts/smoke_test_detect_e2e.py` produces TDLAS dispatch as `PASS` (not `PASS_WITH_SCAFFOLD_GAP`) — the contract gap is closed.
3. **Candidate-promotion checklist** satisfied per `docs/templates/candidate-promotion-checklist.md`. Reviewer agent run; output archived per the 2026-06-15 dual-path convention.
4. **Model card refresh**: `ml/cards/oil_gas/methane/tdlas_plume_detector.md` updated with the Stage 1 corpus + per-point metrics (precision / recall on plume vs background; cluster F1 vs ground-truth events).
5. **IP framework §4.2 update**: new row added per candidate.
6. **`_version.py` registry update**: `0.1.0-scaffold` → `0.2.0-candidate`.
7. **77th-follow-up audit-doc cross-reference**: the defensive guard at `tdlas_plume_detector.py` is either removed (Option α/γ — head now accepts the correct shape natively) OR updated to reflect Option β orchestrator bridge.
8. **Audit-doc follow-up entry OR standalone artifact** documenting the adoption.

---

## Cross-references

- ADR-0008: methane multi-head framework — covers OGI + TDLAS + hyperspectral at the broadest level. This ADR is the TDLAS-specific Stage 1 framework analog.
- ADR-0009: methane hyperspectral Stage 1 selection (Stanford METEC; WITHDRAWN per 47th-follow-up). The structural-fitness reversal explained in §"Honest scope" above hinges on the difference between hyperspectral and TDLAS data shapes.
- ADR-0010: methane hyperspectral architecture decision — relevant if a TDLAS neural variant is pursued later (Alternative C above).
- ADR-0011: methane hyperspectral Stage 1 selection (AVIRIS-NG; supersedes 0009).
- ADR-0015: methane hyperspectral Stage 2 framework — scope-excluded TDLAS, flagged this ADR-0019 work as forward-looking.
- ADR-0016: methane hyperspectral Stage 2 selection (EMIT V002; Proposed pending real authorization).
- ADR-0017 / ADR-0018: substation / agriculture Stage 2 deferred-selection ADRs — establish the deferred-selection-as-honest-substitute pattern that may apply to TDLAS Stage 1 selection IF Candidates 1-5 all stall.
- 47th-follow-up: Stanford METEC ground-truth-only withdrawal precedent. This ADR explicitly addresses why the precedent may NOT apply to TDLAS Stage 1.
- 75th-follow-up: TDLAS contract gap surfaced via stage-aware smoke test discipline.
- 77th-follow-up: TDLAS defensive typed guard (commit `6bcd246c`) — improved error-type honesty but did NOT close the contract gap. This ADR's Stage 1 adoption closes it.
- 2026-06-15 candidate-promotion checklist §Documentation: synthetic-only-`-candidate` convention recognition — relevant to Candidate 7 (synthetic) framing.
- 2026-06-15 third scorecard: identifies "TDLAS Stage 1 adoption (forward-looking; 75th + 77th)" as a named open workstream; this ADR addresses the framework half.
- `docs/templates/phase-a-inspection-checklist.md` (78th-follow-up): the operational artifact future operator IT lead applies during Phase A.

---

## Honest scope reminder

**This ADR is a framework, not a selection.** Future operators MUST NOT cite this ADR as authorization for TDLAS Stage 1 adoption. The TDLAS head stays at `0.1.0-scaffold` until a selection ADR (ADR-0020 or later) lands a positively-verified Phase A pass + a contract-reconciliation decision (Option α/β/γ).

**The 47th-follow-up Stanford withdrawal precedent applies here too** — the candidate-roster characterizations above are 2026-06-18 snapshots based on prior-knowledge characterization, NOT autonomous WebFetch verification. Per-deployment Phase A re-verification at the moment of adoption is mandatory. Specifically Candidate 1 (METEC re-evaluation) has the highest re-verification stakes given the withdrawal precedent.

**ADR landscape post-this-commit**:

| ADR | Domain / Topic | Status |
|---|---|---|
| 0001-0012 | Pre-existing frameworks + selections + architecture decisions across 4 domains | various |
| 0013 / 0014 / 0015 | Substation / agriculture / methane-hyperspectral Stage 2 frameworks | all Proposed |
| 0016 | Methane hyperspectral Stage 2 selection (EMIT V002 positive) | Proposed |
| 0017 / 0018 | Substation / agriculture Stage 2 selections (both deferred) | Proposed |
| **0019** | **Methane TDLAS Stage 1 framework (this)** | **Proposed** |

**No code changes. No registry changes. No metric shifts. No model card changes.** TDLAS head stays at `0.1.0-scaffold`. Pytest 197/197 (no code touched). The ADR is the deliverable; nothing else changed.
