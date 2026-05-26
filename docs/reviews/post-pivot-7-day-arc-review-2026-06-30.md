# Post-Pivot 7-Day Arc — Reviewer-Agent Findings (2026-06-30)

| Field | Value |
|---|---|
| Review date | 2026-06-30 |
| Reviewer | `reviewer` agent (Claude Code persona) |
| Scope | ADRs 0026-0031 + their associated engineering code + compliance frameworks (the 7-day arc 2026-06-22 → 2026-06-28 per ADR-0025) |
| Out of scope | Pre-2026-06-22 code (previously reviewed via 67th/68th/69th audit-doc follow-ups); existing `frontend/app.py` + `review_data.py` + `report.py`; existing `geo/transform.py` + `metrics.py` + `utm.py` + `rasterise.py` + `exports.py`; ML training code; stewarded methane/agriculture work |
| Persistence convention | Per 2026-06-15 candidate-promotion-checklist amendment (commit `6ab69313`) — `docs/reviews/<topic>-<DATE>.md` dual-path option |
| Verdict | **APPROVE WITH NITS** — declaration of arc COMPLETE is supported; candidate-stage promotion is BLOCKED until the 3 MAJOR items are addressed |

## Verdict

**APPROVE WITH NITS** — the 7-day arc is structurally sound:

- Tenant isolation is uniform across every new dataclass with tenant scope
- Cross-package isolation holds end-to-end (no `ml.*` / `thermography.*` / `tnv.*` / `geo.*` / `frontend.*` cross-imports in the new scaffold code, except `tnv/flight_ops.py` which imports `flight_ops.*` by design)
- Customer-view `model_version` leakage gate is real, not just doctrinal — covered by a regression test
- 223 new tests passing on the in-scope subset

The three MAJOR items are all the same pattern (scaffold pre-validation absent before NotImplementedError). They are NOT blockers for declaring the arc COMPLETE. They ARE blockers for candidate-stage promotion of any in-scope scaffold.

## CRITICAL (blocks any customer engagement)

None.

## MAJOR (should be fixed before any candidate-stage promotion)

All three are the same pattern: scaffold-stage methods raise `NotImplementedError` without first validating their inputs. At candidate-stage advancement the silent regression risk repeats — bad inputs that get `NotImplementedError` today would pass into a real implementation tomorrow.

| # | File | Finding | Remediation |
|---|---|---|---|
| M1 | `geo/pipelines/solar/orthomosaic.py:75-104` + `geo/pipelines/substation/orthomosaic.py:81-114` | `stitch()` raises `NotImplementedError` without validating `tenant_id` / `mission_id` / `site_id` non-empty or `output_dir` is a usable `Path`. Asymmetric with `TilePyramidPipeline.generate()` which DOES pre-validate at `geo/pipelines/tile_pyramid.py:95-105`. Tenant-isolation regression risk at candidate-stage. | Add `for attr in ("tenant_id", "mission_id", "site_id"): ...` block + `isinstance(output_dir, Path)` check before `raise NotImplementedError(...)` in both `stitch()` methods. |
| M2 | `flight_ops/geofence.py:330-336` | `FaaUasFacilityMapLookup.max_altitude_ft_agl(lat, lon)` raises `NotImplementedError` without lat/lon-range validation. Asymmetric with `StubLaancLookup.max_altitude_ft_agl` at lines 308-313 which validates. | Add `-90 <= lat <= 90` / `-180 <= lon <= 180` guards before the raise, mirroring `StubLaancLookup`. |
| M3 | `flight_ops/adapters/dji_msdk.py:66-108` + `skydio.py:84-124` + `mavlink.py:96-142` | `serialize(mission)` accepts a `Mission` argument with no isinstance/non-None check; `parse_telemetry(blob)` accepts arbitrary `dict[str, Any]` with no shape check. Severity lower than M1/M2 because `Mission.__post_init__` is the upstream gate, but still inconsistent. | Lightweight `isinstance(mission, Mission)` + `isinstance(blob, dict)` guards before `raise`, OR document explicitly in docstring that pre-validation is delegated upstream. |

## MINOR (would catch in second-pass before first commit)

| # | File | Finding |
|---|---|---|
| m1 | `flight_ops/geofence.py:104-119` vs `flight_ops/targets/solar_array.py:141-149` vs `flight_ops/targets/substation.py:336-343` | Three copies of `_utm_epsg_for_lonlat` + `_utm_transformers`. The geofence-module docstring explicitly claims it "factors out the UTM-projection pattern that `targets/solar_array.py` and `targets/substation.py` currently inline" — but the targets modules still inline. Either migrate the targets to call the geofence helper or remove the claim from the docstring. |
| m2 | `geo/pipelines/solar/orthomosaic.py:34-35` + `geo/pipelines/substation/orthomosaic.py:41-42` | `datetime, timezone` and `BoundingBox` imported but unused at scaffold tier (the `NotImplementedError` fires before any datetime construction). Harmless; linters will flag. Acceptable to leave for candidate-stage use; could also `# noqa: F401` with a comment explaining intent. |
| m3 | `flight_ops/targets/substation.py:226` | `_GEOD = pyproj.Geod(ellps="WGS84")` module-global. Fine for performance but undocumented; consider lazy-init OR add a comment that it's intentionally module-global. |
| m4 | `frontend/customer_view.py:111` | Tenant comparison: `detection.get("tenant_id") != tenant_id` does NOT strip whitespace. Malformed detection record with `"tenant_id": "tenant_a "` would silently fail isolation. Consider `.strip()` on both sides OR document the upstream-normalization assumption. |
| m5 | `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` §1 + `docs/adr/ADR-0028-solar-per-tenant-onboarding-playbook.md:16` | ADR-0028 cites "§1.3 NERC CIP overlay invocation" but the playbook does not appear to have an explicit `### §1.3` header anchor (subsections aren't enumerated). Either add the subsection header in the playbook or relax the ADR cite to "§1". |

## DISCIPLINE-ARCHITECTURAL

| # | Observation | Implication |
|---|---|---|
| D1 | **Scaffold pre-validation pattern is inconsistent across the 7-day arc.** `TilePyramidPipeline.generate()` pre-validates; the orthomosaic stitchers don't. `StubLaancLookup` pre-validates; `FaaUasFacilityMapLookup` doesn't. | Author one short doctrinal note (in `docs/templates/candidate-promotion-checklist.md`) requiring scaffold methods to validate inputs before `NotImplementedError`. Future reviewer-agent can then grep-enforce. Auditor question "does this scaffold leak unsafe data shapes at candidate-promotion?" gets a defensible single answer. |
| D2 | **`tnv/flight_ops.py` is the only `tnv/*` module that PRE-gates a vendor-emit; all others POST-gate a deliverable.** The split is structurally correct but undocumented in `tnv/__init__.py`. | Add a one-paragraph note in `tnv/__init__.py` distinguishing pre-gates from post-gates. Future agents reading `tnv/` will otherwise assume uniform semantics. |
| D3 | **Three duplicated NamedTuples** (`ModelVersion` in `ml.inference.*._version`, `AdapterVersion` in `flight_ops._version`, `PipelineVersion` in `geo._version`). The 6-line duplication is documented + intentional per the package-isolation doctrine. | At the 4th instance, consider promoting to a vendored `discipline/_version_base.py` with a "do not import outside this idiom" docstring. Not blocking; flagging as forward-looking observation. |

## POSITIVE OBSERVATIONS

| # | Observation |
|---|---|
| P1 | Tenant-isolation `__post_init__` gate is implemented uniformly across **every** new dataclass with tenant scope (`Mission`, `TelemetryRecord`, `Capture`, `Orthomosaic`, `TilePyramid`, `AuthenticatedSession`, `SolarArrayMissionSpec`, `SubstationMissionSpec`). FIRST validation in every `__post_init__` per working agreement #2 precedence. |
| P2 | Cross-package isolation holds end-to-end. `flight_ops/`, `geo/pipelines/` (new code), `frontend/customer_view.py`, `frontend/auth.py` all clean of `ml.*` / `thermography.*` / `tnv.*` / sibling-package imports. `tnv/flight_ops.py` correctly imports `flight_ops.*` by design (the gate's purpose). |
| P3 | `customer_view_summary` deliberately omits `model_version` from output AND has an explicit regression test (`test_summary_does_not_expose_model_version`). Customer-vs-operator separation enforced by code, not just convention. |
| P4 | `tnv/flight_ops.py` uses a `Protocol` (`Exporter`) rather than hard-importing each vendor adapter. Clean structural typing; new adapters slot in without touching the gate. |
| P5 | `StubAuthenticator` requires explicit `allow_local_dev=True` kwarg AND emits a `RuntimeWarning` at construction. Defensive against accidental prod instantiation. Pattern-worthy for future scaffold-with-stub-implementations work. |
| P6 | `geo/pipelines/oil_gas/__init__.py` + `agriculture/__init__.py` stewardship callouts are concise and reactivation instructions are explicit ("Reactivation requires ADR-0025 supersession"). Pattern-worthy. |
| P7 | 223 new tests passing locally on the in-scope subset. |

## Recommended next-step disposition

Two paths, platform-owner choice:

| Path | Description | Pro | Con |
|---|---|---|---|
| **A** | Author a short follow-up commit fixing all 3 MAJOR items in one pass. Adds 3 small validation blocks + matching tests. | Closes the inconsistency immediately; clean state for any future candidate-stage promotion. | Adds 1 small commit before declaring the arc COMPLETE-with-review-clearance. |
| **B** | Defer the 3 MAJOR fixes to candidate-stage promotion time + add a clause to `docs/templates/candidate-promotion-checklist.md` requiring scaffold methods to pre-validate inputs before `NotImplementedError`. Reviewer-agent grep-enforces at promotion time. | Keeps the arc COMPLETE declaration unchanged; converts a code-fix gap into a discipline-architecture gate. | Defers the work; depends on future operator-IT-lead diligence at promotion time. |

Path A is the conservative choice; Path B is the discipline-architecture-leverage choice. Either preserves the arc's substantive integrity.

## Cross-references

- ADRs 0026-0031 (the 6 ADRs reviewed)
- ADR-0025: platform-focus strategic pivot (the work this review covers)
- `docs/compliance/platform-discipline-scorecard-2026-06-29.md`: 5th scorecard declaring the arc COMPLETE
- `docs/templates/candidate-promotion-checklist.md`: recommended insertion point for the D1 scaffold-pre-validation clause
- 2026-06-15 candidate-promotion-checklist dual-path amendment (commit `6ab69313`): authorizes this `docs/reviews/<topic>-<DATE>.md` artifact pattern
- Working agreement #2 (tenant isolation), #7 (reviewer before declaring work done)
