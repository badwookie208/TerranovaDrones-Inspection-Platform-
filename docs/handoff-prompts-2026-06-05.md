# Handoff prompts — 2026-06-05 checkpoint

Pickup prompts for the next Claude Code session. Each one is
self-contained and pastes cleanly into a fresh conversation; they
explicitly reference the in-repo scoping memos and project memory so
the model loads the right context up front.

This file captures the state of platform development at the close of
the 2026-06-05 session, which shipped 10 PRs (#82-91) across two
complete arcs and three in-flight arcs.

## State at this checkpoint

- **Camera-calibration arc** ✅ COMPLETE (#82-85, all four legs).
- **SDK-shim arc** in flight: 4 of 6 PRs shipped (#86-88 + #99;
  substation **+ solar** modality vendor matrices both closed
  end-to-end via flirpy + DJI). PR δ' (conditional FLIR Atlas
  fallback) and PR ε' (validation closeout — gates on Option C
  blackbody rig procurement) open.
- **YoY trend arc** ✅ COMPLETE (#89-91 + #93; per-anomaly repeat
  persistence + XLSX 🔁 column + PDF/portal "Trend vs Prior
  Inspection" section all live).
- **Adaptive-assistant arc** ✅ COMPLETE (#94-98; PRs β'' / γ'' /
  δ'' / δ''.2 / δ''.3 — collapsible findings panel, lazy SDK
  loader, in-panel Q&A, history persistence + clear-history,
  per-anomaly deep-link).
- **Six unscoped customer-value suggestions** from the 2026-06-05
  three-perspective evaluation:
  - ✅ anomaly clustering (PR #101)
  - ✅ per-anomaly QR codes in XLSX/PDF (PR #102)
  - ✅ `tnv.delivery.cmms` webhook channel (PR #103 — canonical TIR
    envelope + HMAC + idempotency)
  - ⏳ pre-flight gate + DJI Pilot 2 ingest (open)
  - ⏳ radiometric provenance appendix (open)
  - ⏳ SDK-shim PR ε' (blocked on Option C blackbody rig
    procurement — external work)
- **Solar post-SDK pipeline completion** ✅ SHIPPED (PR #100; gsd +
  pose + quality flags wired into `extract_frame`, DEM lookup
  bypassed via `drone-dji:RelativeAltitude` for nadir captures).

## How to use

Pick one prompt from the menu below based on what you want to work on.
Paste it as the first message in a fresh Claude Code session. The
prompts assume the working directory is the repo root.

If you don't know which to pick yet, use prompt 5 (the "look around"
prompt) first.

---

## 1. Finish the YoY trend arc — PR δ (recommended; closes a customer-visible arc)

```
Pick up where we left off on the YoY trend arc. PRs α + β + γ have shipped
(stable site identity, tnv.yoy compute module, repeat-anomaly tagging in
anomalies.json + XLSX 🔁 column). PR δ is the final leg: the YoY panel
rendering in the PDF report + customer portal.

Read docs/scoping/yoy-trend-arc-2026-06-05.md (specifically the
"Next-up after PR γ — PR δ" section) for the concrete shape. No
load-bearing decisions remaining — Q3 / Q4 / Q5 all already-recommended
in the original memo.

Build it: new "Trend vs Prior Inspection" section in templates/report.html.j2
between Executive Summary and Acquisition Conditions. Reads YoYReport
from tnv.yoy.compute_yoy. Headline delta + three-row mini-table + class
mix shift table + repeat-anomaly callout + sparkline as inline SVG for
3+ runs. Single-run path shows "first inspection of this location"
placeholder per the is_first_inspection flag PR β already sets. Mirror
in tnv/customer_portal.py. PDF Recommended Actions get "(Repeat from
YYYY-MM-DD)" suffix from ClassifiedAnomaly.prior_run_match. New
analysis.yoy_panel_rendered audit event as #31 in test_invariants
narrative.

Same discipline as the prior three PRs in this arc: pure-Python where
possible, audit event registered + narrative-documented, backward-compat
for runs without YoY data, drift-guards on the new event type. Test
against the permian-demo-block-a-2026-05-18 demo fixture as the
regression case.

Branch: feat/terranova-yoy-panel-rendering. Open as PR #92.
```

---

## 2. Continue the SDK-shim arc — PR γ.5 (DJI for solar R-JPEG path)

```
Pick up where we left off on the SDK-shim arc. PRs α' + β' + γ' have
shipped — substation modality vendor matrix is closed end-to-end via
flirpy + DJI. PR γ.5 is the natural next step: wire DJI Thermal SDK
into the solar per-frame R-JPEG path.

Read docs/scoping/sdk-shim-arc-2026-06-05.md (specifically the
PR γ.5 section in the phased plan). Reuses PR γ''s _load_dji_sdk_handle
+ _build_dji_measurement_params + _run_dji_inversion helpers from
thermography/extract/substation/thermal.py. Algorithm outline at
thermography/extract/solar/rjpeg.py:272-294 is the spec.

Before code: surface the three smaller load-bearing decisions
documented in the in-repo memo via AskUserQuestion: (1) per-frame vs
mission-level extraction.radiometric_inverted cardinality for solar
(substation chose mission-level; solar's R-JPEG flights are smaller —
~5-15k frames; customer review surface may want per-frame);
(2) per-frame EXIF GPSAltitude distance vs intake fallback precedence;
(3) NUC EXIF validation scope (M3T only or M3T + M4T + H30T against
Option A sourcing-plan samples).

After decisions are locked, write the wiring + tests. Same extras-
install discipline (dji_thermal_sdk stays in requirements-dji.txt; no
base pin). Closes the tnv/exif_nuc.py spike status by validating the
candidate NUC EXIF tag list against the test fixtures.

Branch: feat/terranova-dji-thermal-sdk-solar. Open as PR #92.
```

---

## 3. Start the adaptive-assistant arc — PR α'' (foundation; no user-facing surface)

```
Pick up the adaptive-assistant arc. Memo at
docs/scoping/adaptive-assistant-arc-2026-06-05.md scoped 5 PRs ~6-10
sessions. PR α'' is the foundation — shared LLM-call infrastructure;
no new user-facing surface.

Before code: surface the two load-bearing decisions documented in the
memo via AskUserQuestion: Q1 (cloud Claude vs self-hosted local LLM vs
hybrid keyed off sensitivity_class) and Q2 (operator-first vs
customer-first launch order). Q1 is the harder commercial-positioning
decision; the platform's "raw customer-owned data, not SaaS-lock-in"
posture is in tension with cloud LLM use for BCSI/CEII customers.

After decisions are locked, build:
- tnv/ai/client.py (shared `ask` API matching PR #67's signature;
  swappable cloud/local backend keyed off sensitivity_class)
- tnv/ai/prompts.py (role + classification system-prompt builders)
- tnv/ai/redact.py (pre-flight PII / classified-content masking using
  tnv/delivery/ship.py's five-class vocabulary)
- tnv/ai/audit.py (event-emit helpers)
- Refactor frontend/customer_pdf_chat.py (PR #67) to use tnv/ai/
- Two new audit events: ai_assistance.query + ai_assistance.response
  added to KNOWN_EVENT_TYPES + test_invariants narrative
- Per-tenant cloud_service.enabled integration — calls fail fast when
  tenant hasn't opted in

Branch: feat/terranova-ai-assistance-infrastructure. Open as PR #92.
```

---

## 4. Knock out one of the unscoped customer-value items (anomaly clustering — highest ROI per the evaluation)

```
Pick up the anomaly clustering / dedup item from the 2026-06-05
three-perspective evaluation (recorded in project memory's
"Three-perspective evaluation" section). Highest-ROI single move per
the evaluation: a single missed bypass diode hit across 6 adjacent
frames currently generates 6 line items; cluster by spatial proximity
+ class so the XLSX punchlist is usable as-is by O&M crews without
manual dedup.

Read tnv/classify.py for the ClassifiedAnomaly shape (lat/lon +
class_slug are the cluster keys). Add a new tnv/cluster.py module:
cluster_anomalies(anomalies, *, spatial_tolerance_m=2.0) → list of
ClusteredAnomaly records that wrap the primary anomaly + list of
constituents. Wire into tnv.analyze.run AFTER PR γ's repeat tagging
but BEFORE the JSON write. The XLSX export gets a "Cluster size"
column showing 1 for singletons, N for clustered groups.

No new dependencies. ~150 LOC + tests. Same audit-log discipline:
new analysis.anomalies_clustered event registered + narrative-
documented.

Reuse PR β-of-YoY's haversine implementation
(tnv/yoy/anomaly_matcher._haversine_m).

Branch: feat/terranova-anomaly-clustering. Open as PR #92.
```

---

## 5. Generic "what's the state" pickup (when you just want to look around)

```
Reload context for the Terranova Drones inspection platform at
C:\Users\badwo\TerranovaDrones-Inspection-Platform.

Read:
- The MEMORY.md index at ~/.claude/projects/C--Users-badwo/memory/MEMORY.md
- The project memory at terranova_inspection_platform.md (look at
  "THREE PARALLEL TRACKS" + "Planning artifacts on disk" + the most
  recent PR ledger entries)
- The four scoping memos in docs/scoping/

Then tell me, in 200 words: (1) where each in-flight arc stands now,
(2) what the next obvious move would be for each arc, (3) which of the
six unscoped customer-value suggestions you'd recommend tackling next
and why.

Don't start any work — just summarize. I'll pick the next move from
your summary.
```

---

## Discipline notes carried forward

If you pick a prompt that starts a new arc PR, these patterns are
established and worth applying without re-asking:

- **Lock load-bearing decisions before code** via AskUserQuestion at
  the natural pause point. Record the resolution in the in-repo
  scoping memo so a future session doesn't re-litigate.
- **Drift-guard new audit event types** in two places: add to
  `KNOWN_EVENT_TYPES` in `tnv/audit_log.py` AND add a narrative entry
  in `tests/test_invariants.py::test_audit_log_known_event_types
  _documented`'s docstring with fire conditions + payload shape.
- **Backward-compat for new schema fields** via the three-layer
  pattern PR α-of-YoY established: explicit non-empty wins; empty-
  string treated as missing; missing field derives from another field.
- **Best-effort emit + best-effort IO**: audit-log write failures
  should never break the calling pipeline; lazy-import optional deps
  via swap-point helpers so tests can monkeypatch without touching
  the import machinery.
- **Annotate fan-out test updates inline** with the PR that caused
  the shift so future readers don't have to grep commit history.
- **Watch out for self-matching when indexing "prior runs"** — filter
  the current run out of the prior pool by ID before picking the
  most recent.
- **Restore the demo-bundle drift** every time: `git restore
  sites/permian-demo-block-a-2026-05-18/deliverable/permian-demo-block-a-2026-05-18-customer-portal.html`
  before staging any commit.

## What NOT to do

- Don't pin new vendor SDKs in base `requirements.txt`. Use
  `requirements-<vendor>.txt` extras with a `_load_<sdk>_handle`
  swap-point helper. PR β' of SDK-shim learned this on a CI failure;
  PR γ' applied it correctly on first push. Don't re-learn the lesson.
- Don't merge a PR before watching CI complete — the muscle memory of
  "tests pass locally so it's fine" has been wrong twice this session.
- Don't proliferate scoping memos without checking whether the work
  fits an existing arc. The `[[arc-name]]` cross-references in memory
  are the discovery surface.
