# Solar + substation feature stocktake — 2026-06-24

**Status:** scoping memo; **no code in this PR**. Single-doc artifact
that materialises what's missing on the in-focus verticals (priority
1 of the [2026-06-23 strategic-direction memo](strategic-direction-2026-06-23.md)).
**Date:** 2026-06-24.
**Driver:** the strategic-direction memo named **solar + substation
focus** as priority 1 but the queued "feature stocktake" item had
no concrete artifact. This memo materialises it — what exists
today, what's missing, candidate features ranked by strategic
alignment + effort. Decision on which gap to take first happens
out-of-band via AskUserQuestion per [[feedback-ask-before-code]].

## Honest scope statement — read first

**Memo-only PR; no code.** Same pattern as
[`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md):
surface ranked options, owner picks, scope the chosen move as its
own arc memo if it warrants one.

What this memo IS:
- A current-state inventory of what's shipped on solar + substation
- A walk of customer use cases against the current platform
- A ranked list of gap features with effort + strategic-alignment
  characterisation
- A recommendation for the immediate next step

What this memo IS NOT:
- A commitment to ship any specific gap on any timeline
- A complete platform audit (out-of-scope verticals — methane +
  agriculture — are stewardship-mode per ADR-0025; not surveyed here)
- A pricing / GTM document — gaps surfaced here may or may not
  warrant being sold as separate SKUs

## Method

1. Read the codebase top-down: `tnv/detect.py` (solar pipeline) +
   `tnv/substation.py` (substation pipeline) + `thermography/extract/`
   (per-modality extractors) + the SaaS backend + the customer frontend.
2. Grep-walk for substation-specific code paths in the SaaS layer
   (backend `app/`, frontend `src/`).
3. Read the customer-intake form (`customers/_template/CUSTOMER-INTAKE.md`)
   to see what we ask customers up front.
4. Walk a hypothetical customer journey on each vertical end-to-end
   ("the asset manager just signed; what can they actually do?").
5. Compare against the strategic-direction memo's priority-1
   wording ("vertical focus — solar + substation only").

**What this method DOES NOT do**: customer interviews, competitor
analysis, pricing research, regulatory deep-dive. Those are separate
exercises.

---

## Current state (post-#183, 2026-06-24)

### Solar PV — **mature on both sides**

| Surface | State |
| --- | --- |
| **Operator pipeline (`tnv/detect.py`)** | ✅ Full end-to-end: DJI Terra ingestion, R-JPEG inversion, atmospheric transmittance, IEC TS 62446-3 validity gate, ML inference (`ml.inference.solar.thermal`), anomaly classification, production-loss salvage, publishability gating |
| **Pre-flight + intake** | ✅ Solar wizard + GUI panel; IEC §6.2 acquisition checklist; per-aircraft defaults (M3T / M30T / H20T / H30T / XT2) |
| **Deliverables** | ✅ Branded PDF (Edge headless), offline customer-portal HTML, GeoTIFF / KML / GeoJSON / XLSX punch-list, multi-channel delivery (secure-link / S3 / email / SFTP / CMMS webhook) |
| **SaaS backend** | ✅ Full CRUD for orgs / users / sites / assets / inspections / defects / reports; defect taxonomy seeded (0002_seed_solar_defects.py); per-defect financial impact (estimated_power_loss_kw, estimated_annual_loss_usd); correlation rules; YoY trend support via `location_id` |
| **Customer frontend** | ✅ `/dashboard` (portfolio KPI + needs-attention + recent activity), `/sites` + `/sites/[id]` (map with defect markers, lasso bulk-select), `/inspections` + detail, `/defects/[id]`, `/reports` + detail iframe, `/audit` (admin-only), `/help`, `/field/sites/[siteId]` (field-tablet workflow) |
| **ML models** | ✅ Production-stage solar inference (per `MODEL_VERSION_REGISTRY`); `-prod` stage gating |
| **Asset hierarchy** | ✅ INVERTER → COMBINER → STRING → MODULE + TRACKER_ROW (per `AssetType` enum) |

### Substation — **operator-shipped, customer-frontend-EMPTY**

**This is the biggest finding of the stocktake.**

| Surface | State |
| --- | --- |
| **Operator pipeline (`tnv/substation.py`)** | ⚠️ Partial: `thermal_radiometric` works end-to-end; `uv_corona` extraction raises `NotImplementedError` (3 sites in `thermography/extract/substation/uv_corona.py`); `visual_rgb` extraction raises `NotImplementedError` (2 sites in `thermography/extract/substation/visual_rgb.py`); thermal extraction itself has vendor-binding gaps (5 sites in `thermal.py` raise `NotImplementedError`, including the SDK-shim arc's PR ε' work blocked on blackbody rig) |
| **Pre-flight + intake** | ✅ Substation wizard + GUI panel; NERC CIP classification gate (load-bearing safety field); per-modality calibration blocks; `[substation_defaults].nerc_cip_default` customer-level cascade |
| **Deliverables** | ✅ Substation-specific XLSX / KML / GeoJSON; publishability gate enforces `nerc_cip_classification = "public"` for any export |
| **SaaS backend** | ❌ **ZERO substation-specific endpoints, services, schemas, or pipeline integration.** The only references are: (a) `VerticalType.SUBSTATION` enum value in `app/db/models.py:42`; (b) substation `AssetType` values (`TRANSFORMER`, `SWITCHGEAR`, `BUSHING`) at line 54-57 marked "parked, but schema-ready"; (c) NERC CIP citation in audit-log retention comment at `app/core/config.py:64`. **No substation defect taxonomy seeded** (no `0003_seed_substation_defects.py` migration); **no substation API endpoint serves substation-specific data** |
| **Customer frontend** | ❌ **ZERO substation references in `terranova/frontend/src/`.** No substation defect types, no substation-specific dashboard KPIs, no NERC CIP filter on the audit log, no substation report UI |
| **ML models** | ⚠️ `ml.inference.substation` exists with `MODEL_VERSION_REGISTRY` but production-stage status unclear (no `-prod` substation model verified) |

### Customer-intake form (the upstream surface)

`customers/_template/CUSTOMER-INTAKE.md` — solar-heavy:
- §4 "Technical context" asks about module technology, mounting,
  MLPE, SCADA, string addressing, inverter manufacturers — all
  solar-shaped.
- §6 "Branding & report preferences" lists IEC TS 62446-3 / IEA
  PVPS T13-10 (solar standards) but no NERC CIP / IEEE 1247
  (substation standards).
- No substation-equivalent section asking about bay-id conventions,
  NERC CIP classification policy, transformer counts, voltage
  levels, substation OEM, NETA inspection-class preferences, etc.

---

## Customer use-case walk

### Solar PV (operator's existing flow)

1. **Onboarding**: paper CUSTOMER-INTAKE → GUI customer-form → `customer.toml` ✅
2. **Site bootstrap**: GUI New Inspection → `sites/<id>/site.toml` ✅
3. **Pre-flight + flight**: GUI acquisition-conditions panel → fly the M3T mission ✅
4. **Pipeline**: GUI Process panel → `tnv detect` → `raw_anomalies.json` → `analyze` → `defects` ✅
5. **Customer-side review**: customer logs into Next.js frontend; sees their portfolio in `/dashboard`, drills into `/sites/[id]` (map + defect markers), reviews per-defect detail at `/defects/[id]`, opens `/reports/[id]` for the PDF ✅
6. **Field follow-up**: field tech opens `/field/sites/[siteId]` on a tablet, sees prioritised defect list with photos, marks resolutions ✅
7. **YoY**: same `location_id` across re-flights enables trend analysis ✅

**End-to-end coverage: complete.**

### Substation (current flow)

1. **Onboarding**: paper CUSTOMER-INTAKE asks solar-shaped questions; substation-specific intake captured only as free-form notes ⚠️
2. **Site bootstrap**: GUI substation wizard → `sites/<id>/site.toml` ✅
3. **Pre-flight + flight**: GUI acquisition-conditions panel; substation-specific calibration block ✅
4. **Pipeline**: GUI Process panel → `tnv substation` → thermal_radiometric works; UV corona + visual RGB extraction return `NotImplementedError` ⚠️
5. **Customer-side review**: **customer cannot view substation defects in the Next.js frontend.** The deliverable PDF + XLSX exist (shipped via `tnv delivery`) but the web app has no substation defect types, no NERC CIP filtering, no per-bay drill-down ❌
6. **Field follow-up**: field-tablet workflow exists but for solar defects only; no substation equivalent ❌
7. **YoY**: `location_id` works the same way structurally, but no substation-specific YoY analytics ⚠️

**End-to-end coverage: deliverables ship, but the customer's
ongoing experience post-delivery is "open a PDF" — no web-app
defect management, no NERC-CIP-aware filtering, no per-bay
hierarchy view.**

---

## Findings, ranked

### Tier 1 — strategic alignment + customer differentiation

**G1. Substation surface for the SaaS backend + customer frontend.**
The biggest gap by far. Substation is named in priority 1
alongside solar, but the customer-facing platform treats it as a
PDF-delivery vertical, not a managed-asset vertical. Closing this
gap is what makes "Terranova for substations" a real product
versus "we send you a PDF after the flight."

**Scope (multi-PR arc, 6-10 PRs)**:
- α: backend defect taxonomy migration (`0003_seed_substation_defects.py`) — partial-discharge, hot bushing, corona, surface-tracking, hot connection, hot busbar, joint failure, etc. (per IEEE 1247 / NETA MTS classifications)
- β: substation-specific Site + Asset endpoints (asset hierarchy: substation → bay → equipment → component); NERC CIP classification as a Site-level field exposed via API
- γ: substation defect endpoints with NERC-CIP-aware filtering (the audit-log-arc pattern translates to "defects are only retrievable by users with the right clearance"); customer-frontend `/substations` page (parallel to `/sites`)
- δ: substation-specific report template
- ε: field-tablet substation workflow (per-bay defect prioritisation; LOTO-aware)

**Effort estimate**: 4-6 weeks of focused work; can be done as
parallel PRs after the α schema lands. Sets up real substation
sales narratives. **Aligned with priority 1 directly.**

**G2. Substation UV corona + visual RGB extraction.**
The two non-thermal substation modalities raise
`NotImplementedError` at extraction. Operators today have to drop
to thermal-only inspections; customers asking about partial-
discharge corona work get "we're working on it."

**Scope**: 2-3 PRs.
- α: Ofil DayCor / CoroCAM SDK binding for UV corona; integrate
  the photon-count normalization the contract already specifies
- β: RGB extraction wiring (the contract is in place; just need
  the extractor body)
- γ: end-to-end substation pipeline test fixture exercising all
  three modalities

**Effort estimate**: 2-3 weeks. Gated on access to the vendor
SDKs (Ofil / CoroCAM SDKs are licensed). **Aligned with priority 1
(substation completeness) + priority 3 (robust backend).**

### Tier 2 — solar-side mature-product moves

**G3. Field-tablet substation workflow.**
The field-tablet flow at `/field/sites/[siteId]` is solar-only. A
field tech walking a substation bay needs: per-bay queue, LOTO-
aware checklist, NERC-CIP-public-only defect set, single-bay
heat-map view rather than the solar polygon-and-markers view.

**Scope**: 1-2 PRs. Customer-frontend code change; backend changes
are minimal (gated on G1's substation endpoint surface).

**Effort estimate**: 1-2 weeks (after G1.γ lands).

**G4. Customer-intake form (`CUSTOMER-INTAKE.md`) — substation
section.** The current form asks solar-shaped questions; a
utility customer fills out §4 mostly N/A. Add a §4b substation-
specific section: bay-id conventions, fleet-wide NERC CIP
default, transformer count + OEM mix, voltage levels, NETA
inspection-class preferences, IEEE 1247 / 1248 alignment, BES
Cyber Asset policy.

**Scope**: 1 PR. Pure docs + customer-wizard GUI form extension.

**Effort estimate**: 1 week. Drives sales conversation quality.

**G5. Solar YoY trend visualisation in the customer frontend.** ✅
SHIPPED 2026-06-25 as a 2-PR arc.

- PR α at **#192** — `GET /api/v1/sites/{id}/yoy` server-side
  aggregation (per-inspection counts + severity mix + annual loss
  + latest-vs-previous delta). PROCESSED-only filter; cross-org
  404. 12 new tests; backend suite 256/256 + 1 skip.
- PR β at **#194** — "Trends" tab on `/sites/[id]`. Delta cards +
  inline SVG sparkline (no recharts dep) + history table. Four
  NODE_ENV-gated states (loading / error / empty /
  first-inspection-only). 6 new Playwright tests; 27/27 e2e.

**Note re original framing**: the stocktake's mention of a backend
`location_id` field was wrong — that's an operator-side concept
(filesystem identity for re-flown sites). The SaaS Site row is
persistent, so `site_id` grouping was sufficient.

### Tier 3 — small wins, not strategic-direction-aligned but solid

**G6. Solar defect taxonomy seed refresh.** Current seed
(`0002_seed_solar_defects.py`) covers the IEC TS 62446-3 core
codes. The IEA PVPS Task 13 Report 10 catalog has additional
codes (e.g. backsheet delamination, snail trails, glass cracks
from hail). Worth adding if a customer asks.

**Scope**: 1 PR. Alembic migration + frontend display-name updates.

**Effort estimate**: 2-3 days.

**G7. Per-aircraft thermal calibration profiles.** Camera-
calibration arc (#82-85) shipped the framework; per-vendor
calibration data exists in `customers/_template/...`. Building a
GUI panel for managing those profiles would be a power-user
quality-of-life feature.

**Scope**: 1 PR, operator-GUI only.

**Effort estimate**: 1 week.

### Tier 4 — explicitly out of scope per ADR-0025

Methane + agriculture features. Not surveyed. Stewardship-mode
per ADR-0025 means maintenance only; no new investment unless
ADR-0025 is superseded.

---

## Recommendation

**Take G1 (substation SaaS surface) first.** Rationale:

1. **Closes the biggest structural gap.** Substation is in
   priority 1 of the strategic direction memo, but the customer-
   facing platform is solar-only today. Until G1 lands, "we sell
   substation inspections" is a PDF-delivery story, not a
   platform story.
2. **Customer-frontend visible.** Asset managers who buy the
   solar product expect to manage substation defects in the same
   web app. The current gap is sales-conversation-blocking.
3. **Operator side is already mature.** The substation pipeline
   ships deliverables today; G1 connects those deliverables to
   the SaaS backend + frontend so customers can manage findings
   like they do for solar.
4. **Multi-PR arc fits the [[feedback-small-bite-prs]] pattern.**
   Each sub-PR (α schema, β endpoints, γ frontend, δ report, ε
   field-tablet) is independently mergeable.
5. **Prevents the next class of operator/SaaS divergence.** Once
   substation has parity with solar, the platform's "operator
   pipeline + customer SaaS" contract holds across BOTH in-focus
   verticals.

**G2 (UV / RGB extraction) is a close second** but is gated on
vendor-SDK access. If those SDKs are blocked, defer.

**G4 (intake form substation section)** is the cheapest item.
Could be done in parallel with G1.α as the customer-intake
update doesn't depend on backend changes.

## Open questions (to surface before scoping the chosen arc)

1. **Pilot customer substation interest level**: is there a
   committed customer asking for substation parity in the web
   app, or is this preemptive? Affects whether to take G1 as a
   single committed arc or scope it incrementally as customers
   ask.
2. **Vendor SDK access**: do we have Ofil DayCor + CoroCAM
   licenses for G2? If not, G2 is blocked until procurement +
   the same blackbody-rig procurement that blocks SDK-shim PR ε'.
3. **NERC CIP classification policy**: who decides per-defect
   classification when an operator marks an asset BCSI? Is this
   a customer-admin role, a Terranova-operator role, or both?
   Affects the API design in G1.β.
4. **Substation report template format**: customers used to
   IEEE 1247 / NETA MTS expect a specific report shape. Worth
   sampling 2-3 utility customers' current PDF reports before
   designing the template (G1.δ).
5. **Solar YoY surfacing (G5) urgency**: deferred or take in
   parallel? G5 doesn't depend on G1 and is well-scoped; could
   be a 1-2 PR side-effort.

## What this memo doesn't claim

- That G1's 6-10 PR scope estimate is precise. Will firm up
  during α scoping.
- That substation is a bigger market than solar. The strategic
  memo names them BOTH as priority 1; this memo doesn't
  re-litigate that.
- That the field-tablet substation flow (G3) needs to look
  exactly like solar's. The Tier-2 framing assumes parallel UX
  shape; UX research could surface that substation field crews
  want a different layout (single-bay focus rather than
  polygon-with-markers).

## Cross-references

- [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md)
  — the priority-1 wording driving this stocktake.
- [`pilot-readiness-eval-2026-06-23.md`](pilot-readiness-eval-2026-06-23.md)
  — same pattern; pilot-readiness gaps now closed.
- [ADR-0025](../adr/ADR-0025-platform-focus-solar-substation.md)
  — solar + substation in-focus; methane + agriculture
  stewardship.
- [`operator-wizard-substation-arc-2026-06-07.md`](operator-wizard-substation-arc-2026-06-07.md)
  — operator-side substation scaffold work.
- [`sdk-shim-arc-2026-06-05.md`](sdk-shim-arc-2026-06-05.md) +
  [`sdk-shim-validation-data-plan.md`](sdk-shim-validation-data-plan.md)
  — cross-vendor sensor abstraction; PR ε' rig-dependent half
  blocks G2.
- [`yoy-trend-arc-2026-06-05.md`](yoy-trend-arc-2026-06-05.md)
  — `location_id` cross-inspection identity; G5 builds on this.
- [`camera-calibration-arc-2026-06-04.md`](camera-calibration-arc-2026-06-04.md)
  — calibration framework G7 extends.
