# ADR-0024: Methane TDLAS — contract reconciliation pre-design (Option α canonical)

- **Status**: Proposed (pre-design ADR; selects Option α from ADR-0019's three reconciliation options; does NOT trigger code changes)
- **Date**: 2026-06-20
- **Domain**: Oil & gas methane — `ml/inference/oil_gas/methane/models/tdlas_plume_detector.py` + `thermography/extract/methane/contract.py` + `ml/inference/oil_gas/methane/detect.py` (orchestrator) + `tdlas_plume_detector-0.1.0-scaffold` (UNCHANGED by this ADR)
- **Decision-makers**: cv-ml agent (head contract authoritative); thermography agent (extractor contract authoritative); platform owner; reviewer agent (will gate-review at adoption time).

## Honest scope statement — read first

**This is a pre-design ADR.** It picks one of the three contract-reconciliation options surfaced in ADR-0019 §"Contract reconciliation" (Option α — extractor produces GeoDataFrame; Option β — orchestrator bridges ndarray→GeoDataFrame; Option γ — head accepts both) **without requiring corpus availability**. The pick is the FORWARD design decision that future Stage 1 selection ADRs (currently deferred per ADR-0023) inherit.

**What this ADR does**:

- Selects **Option α** as the canonical TDLAS contract-reconciliation approach.
- Documents the design (extractor signature; GeoDataFrame schema; contract narrowing).
- Provides the migration plan that lands when Stage 1 adoption is no longer deferred.
- Closes the 77th-follow-up contract-gap at the DESIGN layer (the gap itself still remains open at the implementation layer; this ADR documents how it will close).

**What this ADR does NOT do**:

- Does NOT touch `tdlas_plume_detector.py` (head signature already aligns with Option α — the gap is at the extractor + orchestrator layers).
- Does NOT touch `thermography/extract/methane/contract.py` (the `data: Any` field stays Any; the per-sensor-type contract narrowing is documented here for future implementers but NOT enforced at runtime yet).
- Does NOT remove the 77th-follow-up defensive typed guard in `tdlas_plume_detector.predict()` (the guard's TypeError message stays as honest contract surfacing until adoption).
- Does NOT make a Stage 1 corpus selection (ADR-0023 stays deferred).
- Does NOT change `_version.py` (TDLAS stays at `0.1.0-scaffold`).

## Context

### The contract gap (per ADR-0019 §Context + 77th-follow-up)

Current TDLAS state across three layers:

| Layer | Current behavior |
|---|---|
| **Head** (`tdlas_plume_detector.py:50`) | `predict(gdf: GeoDataFrame, ...)` — expects `geopandas.GeoDataFrame` with `ppm_m` column + shapely.Point geometry per row |
| **Contract** (`thermography/extract/methane/contract.py:46-54`) | `MethaneExtraction.data: Any` — unconstrained for TDLAS sensor_type; `ALLOWED_UNITS["tdlas"] = ("ppm_m",)` |
| **Orchestrator** (`ml/inference/oil_gas/methane/detect.py:185`) | Passes `extraction.data` straight to `head.predict()` for TDLAS sensor_type |

**The gap**: the head EXPECTS GeoDataFrame; the contract DOESN'T REQUIRE GeoDataFrame; the orchestrator DOESN'T BRIDGE. Per the 77th-follow-up defensive typed guard (commit `6bcd246c`): the head raises TypeError with operator-readable contract message when `isinstance(gdf, gpd.GeoDataFrame)` fails. The 75th-follow-up stage-aware smoke test catches this as `PASS_WITH_SCAFFOLD_GAP`.

### Why design-now-implement-later is the right sequencing

Three reasons this pre-design ADR is the right shape:

1. **The design decision doesn't depend on corpus selection.** ADR-0019 surfaced three options; picking among them requires reasoning about contract architecture + the methane contract module's stated single-source-of-truth role, NOT operator-side action. The pick CAN be made autonomously; deferring it until corpus selection lands would be needless delay.
2. **Pre-design unblocks future selection ADR drafting.** When ADR-0023 (deferred) eventually advances to a positive selection, the selection ADR can reference ADR-0024's design directly + focus on Phase A inspection + Route A/B trainer authorship without re-litigating the contract shape.
3. **Closes the 77th-follow-up at the design layer.** The 75th flagged the gap; the 77th surfaced the defensive guard but did NOT close it; ADR-0019 framed the three options; ADR-0024 picks one. The implementation closes at adoption time. This is the right progression of discipline-architecture work.

### Why this ADR is structurally distinct

| ADR | Layer | What it decides |
|---|---|---|
| ADR-0019 | Framework | Enumerates TDLAS Stage 1 candidates + surfaces the contract gap with 3 options |
| ADR-0023 | Selection | Deferred — no positive corpus selected; Option α/β/γ pick stays deferred |
| **ADR-0024 (this)** | **Pre-design** | **Picks Option α as the canonical contract reconciliation; design-only; no code** |
| Future ADR | Adoption | When operator-side action lands, implements the extractor + closes the gap; cites ADR-0024 for the design |

The pre-design layer is a NEW pattern on the platform. Closest precedent: ADR-0010 (methane head architecture decisions) — pre-architecture decisions made before training-corpus selection. ADR-0024 follows that same forward-design model.

---

## Decision

**Option α is canonical**: the TDLAS extractor produces `geopandas.GeoDataFrame`; the orchestrator forwards unchanged; the head consumes directly via its existing signature.

### Why Option α over β and γ

Per the ADR-0019 §"Contract reconciliation" framing, with explicit elimination criteria:

**Option β rejected**: would require the orchestrator to bridge ndarray → GeoDataFrame, but the orchestrator does NOT have per-point geolocation provenance — it sees `extraction.data` + `extraction.capture_pose` (which is a single platform pose, not per-point coordinates). The bridge would need geolocation data the orchestrator can't see. Per ADR-0019: *"likely rejected unless the bridge data is materialized in the extraction (e.g., `extraction.calibration["per_point_geolocation"]`)"* — and even then, this would push per-point structured data into a metadata field, which is an anti-pattern (calibration should hold scalar settings, not bulk data).

**Option γ rejected**: dual-input contracts violate the M2 single-source-of-truth lesson (workstream A; per the 67th + 68th follow-ups). A head that accepts both ndarray and GeoDataFrame has two code paths to maintain, two test surfaces, and two failure modes that look identical from the outside. Per the methane contract module's docstring: *"This is the only module that cv-ml should import from when consuming methane extractions. Field names, units, and semantics in this file are stable and changes here are breaking changes."* — dual-input violates that stable-semantics commitment.

**Option α selected** because:

- Aligns with the head's existing `predict()` signature (no head changes).
- Aligns with the methane contract module's single-source-of-truth role (the contract narrows for TDLAS sensor_type; tightening is forward-compatible with the current `data: Any` since callers passing GeoDataFrame already satisfy Any).
- Localizes the change to one layer (extractor authoring); orchestrator + head stay structurally unchanged.
- TDLAS is per-point measurement modality by nature — GeoDataFrame is the most natural representation (each point = one row; geometry = shapely.Point; measurement = `ppm_m` column).

### Canonical TDLAS GeoDataFrame schema

The future TDLAS extractor at `thermography/extract/methane/tdlas.py` (currently NOT IMPLEMENTED; scaffold-only) MUST produce a GeoDataFrame with:

**Required columns** (cv-ml head will reference these by name):

| Column | dtype | Semantics | Notes |
|---|---|---|---|
| `geometry` | `shapely.geometry.Point` | Per-measurement location | Must be valid Point geometry; null geometries raise at extractor time |
| `ppm_m` | `float64` | TDLAS measurement (path-integrated methane concentration × path length) | Units enforced via `ALLOWED_UNITS["tdlas"]` |

**Required GeoDataFrame metadata**:

| Attribute | Value | Notes |
|---|---|---|
| `.crs` | `EPSG:4326` (WGS84) | Lat/lon convention; head reprojects to local UTM internally |

**Recommended columns** (used by head's quality + provenance enrichment; NOT required for predict but populated by extractor when available):

| Column | dtype | Semantics |
|---|---|---|
| `measured_at_utc` | `datetime64[ns, UTC]` | Per-point timestamp |
| `beam_path_id` | `str` or `int` | Survey leg / beam identifier (for clustering hint + audit) |
| `rtk_fix` | `bool` | RTK quality flag per point |
| `horizontal_accuracy_m` | `float64` | Per-point GPS horizontal accuracy estimate |
| `instrument_id` | `str` | Vendor + serial (Picarro G2204 / Aeris MIRA / Workswell etc.); audit trail |
| `path_length_m` | `float64` | TDLAS optical path length (if vendor reports separately from integrated ppm·m) |

**Forbidden columns** (would conflict with head-internal naming):

- `x_m`, `y_m` — these are the local-UTM-projected coordinates the head computes internally; extractor must NOT pre-compute them (the head's reprojection logic is the canonical source).
- `cluster_label`, `confidence`, `severity_tier` — these are head outputs, not extractor inputs.

### Contract narrowing — documentation pattern

Rather than tightening `MethaneExtraction.data: Any` to a Union type (which would require versioning the contract type itself), ADR-0024 specifies the per-sensor-type data-shape constraint as **documented contract** rather than **typed contract**. Rationale:

- Python typing of `Union[GeoDataFrame, np.ndarray, dict]` would surface in mypy noise across all consumer code (OGI + hyperspectral don't need GeoDataFrame).
- Per-sensor-type isinstance checks are the natural runtime gate (which is what the 77th-follow-up defensive typed guard already does).
- The `MethaneExtraction.data` field stays `Any` at the type-system level; the per-sensor-type narrowing is documented in `thermography/extract/methane/contract.py`'s module docstring + this ADR.

**Implementation note for future extractor author**: add a `_validate_tdlas_data()` helper at `thermography/extract/methane/tdlas.py` that asserts the GeoDataFrame schema (required columns + CRS) at extractor exit; matches the 77th-follow-up defensive-typed-guard pattern on the head side.

### Migration plan (future; lands when Stage 1 adoption is no longer deferred)

1. **Author** `thermography/extract/methane/tdlas.py` implementing the canonical GeoDataFrame producer per the schema above.
2. **Add** `_validate_tdlas_data()` helper at extractor exit; raises `ValueError` with operator-readable schema documentation if violated.
3. **Update** `thermography/extract/methane/contract.py` module docstring to document the per-sensor-type data-shape constraints (refer to this ADR).
4. **Update** `thermography/extract/methane/__init__.py` to export `extract_tdlas_survey(...)` per the package surface convention used by `extract_thermal_frame()` and `extract_uv_frame()`.
5. **Remove** the 77th-follow-up defensive typed guard in `tdlas_plume_detector.predict()` (the guard's purpose was honest contract-gap surfacing; with the contract closed, the guard becomes redundant). REPLACE with a positive assertion of the required columns (`ppm_m`, geometry) that surfaces a clean error on misshapen extractor output.
6. **Update** `ml/inference/oil_gas/methane/_version.py` TDLAS row: `0.1.0-scaffold` → `0.2.0-candidate` (Stage 1 adoption per the eventual selection ADR).
7. **Smoke test**: `scripts/smoke_test_detect_e2e.py` TDLAS dispatch should produce `PASS` (no scaffold-gap; no silent exception).

This migration plan is referenced verbatim by the future positive Stage 1 selection ADR (which today is deferred per ADR-0023).

---

## Consequences

### Positive

- **77th-follow-up contract gap has a DESIGN-layer closure** even while the implementation layer awaits Stage 1 adoption. The gap is no longer "open with 3 options" — it's "Option α decided; implementation pending Stage 1".
- **Future Stage 1 selection ADRs inherit the design** — no need to re-litigate α/β/γ at selection time.
- **Establishes the pre-design ADR pattern** for other forward-design decisions that don't depend on operator-side action. Closest precedent is ADR-0010; ADR-0024 generalizes the pattern.
- **No code changes; no test changes; no risk of regression.** The discipline-architecture work is purely documentary.
- **Cost-amortizable with ADR-0019 / ADR-0020 / ADR-0023**: when METEC operator outreach lands (Priority 1 of all four ADRs' escalation paths), Stage 1 corpus selection + Option α implementation can land in the same workstream.

### Negative

- **Pre-design ADR is a new pattern.** Future operators must understand that ADR-0024 is binding for the contract shape even though it's not the adoption ADR — the layered ADR landscape (framework / pre-design / selection / adoption) is more complex than a 2-layer (framework / adoption) landscape.
- **Option α puts implementation burden on the extractor author** at Stage 1 adoption time. The extractor has more work to do than under Option β (which would have offloaded GeoDataFrame construction to the orchestrator).
- **Documented-not-typed contract narrowing** relies on extractor authors reading the documentation + adopting `_validate_tdlas_data()`. Type-checker enforcement would be stronger but introduces broader cost. Mitigated by the explicit validation helper.

### Mitigating actions

- **Cross-reference from extractor scaffold to this ADR**: the scaffold at `thermography/extract/methane/` should include a module docstring pointer to ADR-0024 so future extractor authors find the design without ADR-archaeology.
- **Reviewer agent gate at adoption time**: when the extractor is authored + the migration plan lands, reviewer agent verifies the GeoDataFrame schema matches this ADR + the `_validate_tdlas_data()` helper is in place.
- **The 77th-follow-up defensive guard stays in place until adoption** — it's the safety net that prevents Option α design drift between ADR commit + extractor implementation.

---

## Alternatives considered

### A. Don't author a pre-design ADR; let the design decision land inside the future Stage 1 selection ADR

**Rejected**. The future Stage 1 selection ADR will have its own substantive content (which corpus; Phase A findings; Route A/B for paired data; promotion criteria). Adding contract-shape decisions on top would bloat that ADR + mix layers (selection-vs-design). Separating concerns is cleaner.

### B. Pick Option β (orchestrator bridges)

**Rejected per ADR-0019's analysis** — orchestrator lacks per-point geolocation; the bridge data would need to be materialized somewhere ad-hoc. Pushing per-point structured data into `extraction.calibration` is a metadata-as-data anti-pattern.

### C. Pick Option γ (head accepts both ndarray + GeoDataFrame)

**Rejected per the M2 single-source-of-truth lesson + contract module's stable-semantics commitment.** Dual-input contracts have two code paths to maintain + two test surfaces + two failure modes.

### D. Tighten `MethaneExtraction.data` type-system constraint to `Union[GeoDataFrame, np.ndarray, dict]`

**Rejected**. Cross-sensor-type Union noise across OGI + hyperspectral consumers; per-sensor-type isinstance check is the natural runtime gate. The contract narrowing is documented in the module docstring + this ADR.

### E. Pre-compute `x_m`, `y_m` UTM coordinates in the extractor and ship them as additional columns

**Rejected**. The head's `predict()` does the UTM reprojection internally; pre-computing in the extractor would either (a) duplicate logic + risk drift, or (b) require the extractor to know which UTM zone the head will use (unstable across mission boundaries). Keep reprojection in one place — the head.

### F. Defer the design decision until a TDLAS-specific reviewer pass

**Considered + partially adopted**. The migration plan §"Reviewer agent gate at adoption time" preserves a reviewer pass at implementation time; the design itself is documented now. The reviewer gate confirms the design hasn't drifted between ADR + implementation, not the design itself.

---

## Verification

After this commit:

1. **No code changes** — `git diff HEAD --stat` shows only `docs/adr/ADR-0024-...` + INDEX update.
2. **`tdlas_plume_detector.py` unchanged** — head signature stays as documented; 77th-follow-up defensive guard intact.
3. **`thermography/extract/methane/contract.py` unchanged** — `data: Any` stays Any; narrowing is documented not typed.
4. **`_version.py` unchanged** — TDLAS stays at `0.1.0-scaffold`.
5. **Pytest 197/197** unchanged.
6. **Smoke test exit 0** unchanged (TDLAS still `PASS_WITH_SCAFFOLD_GAP` per the 75th-follow-up stage-aware discipline; this ADR documents how the gap will close but doesn't close it).
7. **ADR cross-references valid**: ADR-0008 / ADR-0010 / ADR-0019 / ADR-0023 / 75th / 77th / methane contract module docstring single-source-of-truth statement.

After future Stage 1 adoption (out of scope for this ADR):

8. **Migration plan steps 1-7** all executed; smoke test TDLAS `PASS`; `_version.py` shows `0.2.0-candidate`; reviewer agent gate passed.

---

## Cross-references

- ADR-0008: methane multi-head framework — the contract module's stable-semantics commitment originates here.
- ADR-0010: methane head architecture decisions — closest precedent for forward-design ADR (decisions made before training-corpus selection); ADR-0024 generalizes the pattern to the contract layer.
- ADR-0019: methane TDLAS Stage 1 framework — surfaced the three options; ADR-0024 picks Option α.
- ADR-0023: methane TDLAS Stage 1 selection — deferred; ADR-0024 design will be inherited when ADR-0023 (or its successor) advances to positive selection.
- 75th audit-doc follow-up: stage-aware smoke test discipline; surfaced the TDLAS contract gap.
- 77th audit-doc follow-up: defensive typed guard at `tdlas_plume_detector.predict()`; honest gap surfacing; ADR-0024 closes the design layer.
- M2 single-source-of-truth lesson (workstream A; 67th + 68th): grounds the Option γ rejection.
- `thermography/extract/methane/contract.py` module docstring: "*This is the only module that cv-ml should import from when consuming methane extractions.*" — the stable-semantics commitment that ADR-0024 honors via documented-not-typed narrowing.
- `compliance/frameworks/supplier_relationships.md` §4.1: operator IT lead onboarding (relevant for the eventual Stage 1 corpus selection that triggers the migration plan).

---

## Honest scope reminder

**This is a design ADR with zero code touched.** It is binding for the future TDLAS extractor's GeoDataFrame schema + the migration sequencing, but it does NOT implement anything. Future operators reading this ADR understand: the contract gap's closure SHAPE is decided; the closure ITSELF lands at Stage 1 adoption time (currently deferred per ADR-0023).

**The 77th-follow-up defensive typed guard stays in place** as the safety net between ADR-0024 commit + extractor implementation. Operators who run the smoke test today still see `PASS_WITH_SCAFFOLD_GAP` for TDLAS dispatch — that's expected; the gap closure ships with the future positive Stage 1 selection ADR.

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0019 / 0020 | Stage 1 frameworks (TDLAS / OGI) | Proposed |
| 0021 | Stage 2 retrospective honest-negative (solar) | Accepted |
| 0022 / 0023 | Stage 1 deferred selections (OGI / TDLAS) | Proposed (deferred) |
| **0024** | **TDLAS contract-reconciliation pre-design (this)** | **Proposed (pre-design layer)** |

**The pre-design layer is now defined**. Future pre-design ADRs across other domains can cite ADR-0024 as the pattern precedent. The closest sibling is ADR-0010 (architecture pre-design); ADR-0024 + ADR-0010 jointly establish the forward-design ADR family.

**No code changes. No registry changes. No metric shifts.** Pytest 197/197 unchanged.
