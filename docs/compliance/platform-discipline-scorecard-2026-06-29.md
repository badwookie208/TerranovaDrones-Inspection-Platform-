# Platform discipline scorecard — 2026-06-29 (5th; documents the post-pivot 7-day execution arc)

Fifth snapshot of platform discipline state. The fourth (2026-06-21) documented ADR-0025's strategic focus pivot landing. **This fifth refresh documents the 7-day execution arc that translated the pivot from documentation into executable scaffolds + compliance artifacts.**

Per the 66th + 76th framing: this is a **snapshot, not a roadmap**. What is, as of 2026-06-29.

## The dominant 2026-06-29 theme: strategic-pivot ARC COMPLETE

ADR-0025 (2026-06-21) named 6 reallocated capacity targets. **All 6 delivered in 7 days** (2026-06-22 → 2026-06-28). One day after the final priority landed, this scorecard documents the arc.

| Priority | Date | Type | ADR | Deliverable | Tests |
|---|---|---|---|---|---|
| 1 | 2026-06-22 → 24 | Engineering | 0026 | Flight-ops scaffold (15 files: contracts + 3 vendor adapters + 2 target planners + geofence + tnv/flight_ops.py gate) | +144 |
| 2 | 2026-06-24 | Compliance | 0027 | NERC CIP customer playbook v1.0 (11 sections; 407 lines) | — |
| 3 | 2026-06-25 | Compliance | 0028 | Solar per-tenant onboarding playbook v1.0 (11 sections; 428 lines) | — |
| 4 | 2026-06-26 | Compliance | 0029 | Substation per-tenant DPA flow runbook v1.0 (9-step procedural; 390 lines) | — |
| 5 | 2026-06-27 | Engineering | 0030 | Geo pipeline scaffold (per-domain stitchers + tile pyramid + contracts) | +40 |
| 6 | 2026-06-28 | Engineering | 0031 | Customer-facing review UI scaffold (CustomerViewPolicy + auth scaffold) | +39 |

**Net change since 2026-06-21**: 6 new ADRs (0026-0031); 3 engineering scaffolds; 3 compliance playbooks/runbooks; **223 new passing tests**; 0 model registry updates; 0 customer engagements (none triggered yet — readiness, not revenue).

## Discipline architecture status

### Layer 1 — Per-commit honesty patterns (5; unchanged)

Unchanged from 4th. The 7-day arc did NOT trigger a new honesty pattern as primary actor. ADR-0031's `exclude_diagnostic_artifacts` gate (frontend customer-view) carries forward the 5th honesty pattern's customer-view enforcement — translates the existing pattern into the customer-facing layer.

### Layer 2 — Per-workstream meta-discipline patterns (4; unchanged)

Unchanged. The 7-day arc is a focused-execution sprint, not a new meta-discipline pattern. The arc DEMONSTRATED the patterns rather than added to them.

### Layer 3 — Operational artifacts (3; unchanged)

| Artifact | Path | Established |
|---|---|---|
| Candidate-promotion checklist | `docs/templates/candidate-promotion-checklist.md` | 70th + 73rd + 75th + 2026-06-15 |
| E2E smoke test diagnostic | `scripts/smoke_test_detect_e2e.py` | 71st-75th |
| Phase A inspection checklist | `docs/templates/phase-a-inspection-checklist.md` | 78th |

### NEW pattern (documented; not promoted to Layer 2): scaffold-tier-everywhere

ADR-0026 → ADR-0030 → ADR-0031 establish a **consistent scaffold-tier pattern across the platform's four "engineering" layers**:

| Layer | Registry | First scaffold ADR | Pattern |
|---|---|---|---|
| ML inference heads | `ml/inference/<domain>/_version.py` | ADR-0001 era | `<head>-<semver>-<stage>`; `from_pretrained` raises at scaffold |
| Flight-ops vendor adapters | `flight_ops/_version.py` | ADR-0026 (2026-06-22) | `<adapter>-<semver>-<stage>`; serialize/parse raise at scaffold |
| **Geo pipelines** | **`geo/_version.py`** | **ADR-0030 (2026-06-27)** | `<pipeline>-<semver>-<stage>`; stitch/generate raise at scaffold |
| **Frontend customer-view** | **(policy-based; no registry)** | **ADR-0031 (2026-06-28)** | CustomerViewPolicy gates + Authenticator ABC; OIDC/SAML raise at scaffold |

All four use the same scaffold→candidate→shadow→prod ladder + the same NotImplementedError-with-ADR-pointer discipline. Future operators recognize the pattern across layers; the cost of learning one layer transfers to others.

### NEW pattern (documented): per-tenant-DPA-as-config

ADR-0027 + ADR-0028 + ADR-0029 establish a pattern where customer-facing platform behavior is parameterized through the **per-tenant DPA addendum** rather than per-tenant code. Examples:

- `nerc_cip_classification_intent` default per-substation (DPA Section 5 NERC CIP playbook)
- `cand6_data_use_pattern` SHARED/SILOED/NO-TRAINING (DPA addendum substation runbook Step 2)
- `data_residency` US-only default (both playbooks §9)
- OIDC IdP issuer URL + client_id (frontend auth scaffold per ADR-0031)
- Per-customer recipient list (solar playbook §5 `authorized_recipients` field)

The platform's CODE is uniform; per-tenant VARIATION lives in negotiated DPA addendums. Operationally cleaner than per-tenant code branches.

## Domain × discipline matrix (refreshed)

Format mirrors the 4th scorecard with the strategic-pivot rollup folded in.

| Domain | Focus | 1 ADR | 2 License | 3 Phase A | 4 Scaffold | 5 Candidate | 6 Promotion | 7 Cross-dist | 8 Honesty | 9 Stage 2 framework | 10 Stage 2 selection | 11 Customer-view ready |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Solar** | **IN FOCUS** | ✓ ADR-0001 | ✓ MIT | n/a | ✓ | ✓ `hotspot_unet-0.2.0-candidate` | ✓ 65th | ✓ 59th + 63rd | honest-negative (64th; ADR-0021) | ✓ ADR-0012 | ✓ ADR-0021 (retrospective honest-negative) | ✓ (customer-view + ADR-0028 playbook) |
| **Substation** | **IN FOCUS** | ✓ ADR-0007 | ✓ Apache-2.0 | n/a | ✓ | ✓ `component_classifier-0.2.0-candidate` | ✓ 67th | ✓ 60th | rejection (61st) | ✓ ADR-0013 | ✓ ADR-0017 (deferred) | ✓ (customer-view + ADR-0027 playbook + ADR-0029 runbook) |
| Methane (hyperspectral) | STEWARDSHIP | ✓ ADR-0011 | ✓ CC0 | ✓ 2026-06-12 | ✓ | ✓ `hyperspectral_plume_detector-0.2.0-candidate` | ✓ 68th | ✓ 57th | withdrawal (52nd) | ✓ ADR-0015 | ✓ ADR-0016 Proposed | n/a (stewardship) |
| Methane (TDLAS) | STEWARDSHIP | ✓ ADR-0019 framework | n/a | ❌ deferred | n/a | `tdlas_plume_detector-0.1.0-scaffold` | n/a | n/a | scaffold-gap (75th) | n/a | ADR-0023 deferred + ADR-0024 pre-design | n/a (stewardship) |
| Methane (OGI) | STEWARDSHIP | ✓ ADR-0020 framework | n/a | ❌ deferred | n/a | `ogi_plume_unet-0.1.0-candidate` (synthetic-only per 2026-06-15) | n/a | n/a | n/a | n/a | ADR-0022 deferred | n/a (stewardship) |
| Agriculture | STEWARDSHIP | ✓ ADR-0006 | ✓ CC-BY 4.0 | n/a | ✓ | ✓ `plant_counter-0.2.0-candidate` | ✓ 69th | ✓ 58th | none as primary | ✓ ADR-0014 | ✓ ADR-0018 (deferred) | n/a (stewardship) |

**Key matrix changes from the 4th scorecard**:

- **Column 11 NEW**: "Customer-view ready" — IN FOCUS domains (solar + substation) now have:
  - Frontend customer-view utilities (ADR-0031)
  - Per-tenant onboarding playbook (ADR-0028 solar; ADR-0027 + ADR-0029 substation)
  - Flight-ops mission planner (ADR-0026 + targets/)
  - Geo pipeline scaffold ready for orthomosaic candidate-stage (ADR-0030)
- **Stewarded domains preserved**: matrix entries unchanged from the 4th. Stewardship-status callouts now propagated through 3 layers: model cards (commit `0b6dc989` per ADR-0025) + geo pipelines (commit `90bf9ea5` per ADR-0030).

## Workstream status

| Workstream | 76th | 2026-06-15 | 2026-06-21 (4th) | **2026-06-29 (5th)** |
|---|---|---|---|---|
| A — Retroactive promotion reviews | ✓ CLOSED | Unchanged | Unchanged | Unchanged |
| B — Stage 2 framework ADRs | Open | ✓ CLOSED | Unchanged | Unchanged |
| C — Process control | ✓ CLOSED | Unchanged | Unchanged | Unchanged |
| D — Proactive honesty trigger | Open | Unchanged | EFFECTIVELY DEFERRED via ADR-0025 | Unchanged (agriculture stewardship) |
| E — Strategic focus operationalization | n/a | n/a | ✓ CLOSED same-day | Unchanged |
| **F — Strategic-pivot 6-priority execution** | n/a | n/a | n/a | ✓ **CLOSED 2026-06-28** (all 6 priorities; 7-day arc; ADR-0026 through ADR-0031) |

## Strategic-pivot execution detail

### Engineering track (Priorities 1, 5, 6)

**Priority 1 — Flight-ops scaffold (2026-06-22 → 2026-06-24)**:
- ADR-0026 + `flight_ops/` package (Mission + Telemetry contracts; DJI MSDK + Skydio + MAVLink vendor adapters; targets/solar_array + targets/substation planners; geofence + LAANC scaffolds; tnv/flight_ops.py publishability gate)
- 15 production files + 144 tests
- 3-day mini-arc; daily test growth: +26 → +25 → +30 → +27 → +8 → +8 → +20

**Priority 5 — Geo pipeline scaffold (2026-06-27)**:
- ADR-0030 + `geo/_version.py` + `geo/pipelines/contracts.py` + per-domain orthomosaic stitchers (solar + substation) + tile_pyramid generator + stewardship callouts on oil_gas + agriculture subpackages
- Single-day commit; 40 tests
- Pipeline-version registry pattern now extends ML registries + flight-ops registry to a THIRD layer

**Priority 6 — Customer-facing review UI scaffold (2026-06-28)**:
- ADR-0031 + `frontend/customer_view.py` (CustomerViewPolicy + filters + summary) + `frontend/auth.py` (AuthenticatedSession + Authenticator ABC + Stub/OIDC/SAML)
- Single-day commit; 39 tests
- Pure utilities + scaffold pattern (NOT a Streamlit page — that's forward work gated on geo pipelines candidate-stage)

### Compliance track (Priorities 2, 3, 4)

**Priority 2 — NERC CIP customer playbook (2026-06-24)**:
- ADR-0027 + `compliance/frameworks/nerc_cip_customer_playbook.md` v1.0
- 11 sections + 6 strategic posture decisions encoded
- Standards anchor: CIP-002 through CIP-014 + FERC Order No. 887

**Priority 3 — Solar per-tenant onboarding playbook (2026-06-25)**:
- ADR-0028 + `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` v1.0
- 11 sections mirroring NERC CIP structure with solar-specific overlay
- 3-tier classification (commercial_confidential default) + NERC CIP overlay invocation per §1.3
- IEC TS 62446-3 + ASTM E2848 honest-scope caveat (preserves ADR-0021 disclosure discipline)

**Priority 4 — Substation per-tenant DPA flow runbook (2026-06-26)**:
- ADR-0029 + `compliance/runbooks/substation_per_tenant_dpa_flow.md` v1.0
- 9-step procedural flow + 7-party RACI matrix + 5 edge cases
- PROCEDURAL companion to ADR-0027 playbook (playbook = customer reference; runbook = operator-IT-lead procedure)
- 8-12 week total timeline encoded; SHARED/SILOED/NO-TRAINING Cand 6 data use patterns documented

## Operational completeness checkpoint

The platform is now READY for first-customer engagement at all four control layers:

| Layer | Component | Readiness |
|---|---|---|
| Mission planning | `flight_ops/targets/<solar/substation>.py` | Scaffold (pre-NotImplementedError; ready for candidate at first vendor adapter advancement) |
| Flight execution | `flight_ops/adapters/<dji/skydio/mavlink>.py` | Scaffold (3 vendor adapters; per-vendor candidate-stage = per-tenant operator-side work) |
| Capture → orthomosaic | `geo/pipelines/<solar/substation>/orthomosaic.py` | Scaffold (per-vendor stitching at candidate stage; rio-cogeo / NodeODM / Pix4D operator choice) |
| Detection | `ml/inference/<solar/thermal/substation>/` | OPERATIONAL — heads at `*-0.2.0-candidate` (IRSAD + AndrzejDD) |
| Customer delivery | `tnv/detect.py` + `tnv/substation.py` + `frontend/customer_view.py` | OPERATIONAL — tnv gates + customer-view utilities ready |
| Per-tenant onboarding | NERC CIP playbook + solar playbook + substation DPA flow runbook | OPERATIONAL — first utility-tenant can be engaged per playbook §3 |

**Readiness, not revenue.** No first customer has yet engaged. The platform is positioned for engagement; the engagement itself is operator-side commercial work.

## Test count trajectory (post-pivot)

| Day | Date | Event | Pytest |
|---|---|---|---|
| 0 | 2026-06-21 | ADR-0025 strategic pivot lands (documentation) | 197 |
| 1 | 2026-06-22 | flight-ops core scaffold (P1.1) | 223 |
| 1 | 2026-06-22 | solar_array target planner (P1.2) | 248 |
| 1 | 2026-06-22 | substation target planner (P1.3) | 278 |
| 2 | 2026-06-23 | geofence + LAANC (P1.4) | 305 |
| 2 | 2026-06-23 | Skydio adapter (P1.5) | 313 |
| 2 | 2026-06-23 | MAVLink adapter (P1.6) | 321 |
| 3 | 2026-06-24 | tnv/flight_ops.py gate (P1.7) | 341 |
| 6 | 2026-06-27 | geo pipeline scaffold (P5) | 381 |
| 7 | 2026-06-28 | customer-facing review UI scaffold (P6) | **420** |

223 new tests across 7 days. Compliance-track days (2026-06-24/25/26) added 0 tests (documentation only).

## Honest scope reminder

**This scorecard is a snapshot, not a roadmap.** What's documented above is what exists as of 2026-06-29 commit `d4b5817d`. The actual customer-facing engagement (utility-tenant outreach; flight-ops candidate-stage; geo pipeline candidate-stage; OIDC/SAML candidate-stage) lands in subsequent commits — not in this scorecard.

**Strategic pivot ARC COMPLETE.** The 7-day arc (2026-06-22 → 2026-06-28) translated ADR-0025 from documentation into:
- 3 engineering scaffolds
- 3 compliance frameworks
- 6 new ADRs
- 223 new tests
- A unified scaffold/candidate/shadow/prod ladder across 4 platform layers
- A consistent per-tenant-DPA-as-config pattern across customer-facing surfaces

**The 4th scorecard (`platform-discipline-scorecard-2026-06-21.md`) is preserved as the prior-state historical record.** This 5th scorecard supersedes it on the dominant-theme axis (execution-arc-complete vs strategic-pivot-landing); matrix entries propagate forward with the addition of Column 11 (Customer-view ready) for IN FOCUS domains.

**Forward direction beyond ADR-0025**:

| Surface | Type |
|---|---|
| Candidate-stage advancement for any vendor adapter (DJI / Skydio / MAVLink) | Per-vendor; operator-side gates |
| Candidate-stage advancement for any geo pipeline (NodeODM / Pix4D / OpenDroneMap; rio-cogeo / gdal2tiles / TiTiler) | Per-vendor; operator-side gates |
| Customer-facing Streamlit page consuming `customer_view` + `auth` | Forward engineering; gated on geo pipelines candidate-stage |
| OIDC + SAML candidate-stage (per-tenant IdP integration) | Per-tenant; operator-side |
| First real customer engagement triggering the playbooks + runbooks | External — utility-tenant pipeline activation |
| Reactivation of methane / agriculture domains | Requires ADR-0025 supersession |

---

## Cross-references

- ADR-0025: platform-focus strategic pivot. The 7-day arc this scorecard documents executes its 6 reallocated capacity targets.
- ADR-0026 / ADR-0030 / ADR-0031: engineering-track scaffolds (flight-ops + geo pipeline + customer-facing review UI).
- ADR-0027 / ADR-0028 / ADR-0029: compliance-track playbooks + runbook (NERC CIP + solar onboarding + substation DPA flow).
- `docs/compliance/platform-discipline-scorecard-2026-06-21.md`: 4th scorecard; documents the strategic-pivot landing; this 5th supersedes on the dominant-theme axis; matrix entries preserved + extended.
- `docs/compliance/regulatory-threshold-audit-INDEX.md`: Phase 9 is the authoritative reference for post-78 work; the strategic-pivot rollup is captured in the key-cross-reference shortcuts.
- `docs/compliance/regulatory-threshold-audit-2026-05-22.md`: audit doc body (follow-ups 1-78); historical record; post-78 cadence shift means no follow-ups added during the 7-day arc.
- CLAUDE.md `## What this platform does`: four-domain capability framing remains; ADR-0025 IN FOCUS is the investment-prioritization overlay; this scorecard documents the overlay's translation into code + compliance.
