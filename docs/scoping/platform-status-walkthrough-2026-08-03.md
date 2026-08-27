# Platform walkthrough — what's done, what's pending, what needs rework

**Status:** Survey, 2026-08-03. Memo only. Supersedes no decision; it exists so the
next session can see the whole board rather than the last thing touched.

Grounded in the code as it stands at `795f8c44`, not in recollection.

## The one-paragraph read

The **engineering is in good shape and the constraint is elsewhere.** SD-card-to-report
runs from one button; intake is down to the two fields IEC requires a human to measure;
171 test files, 33 ADRs, CI green on five shards. What stops a customer being invoiced is
**two** things, neither of which is code: **no detector has reached `-prod`** and **no
delivery can pass the RTK gate**. The first is gated on the gold set plus a second site;
the second on a threshold decision. *(A third — "no quoting surface" — was reported here
and is RETRACTED; see the commercial-surface section.)*

---

## Surface-by-surface

### ✅ Pipeline (`tnv/`) — complete and exercised
44 modules, full chain: ingest audit → detect → analyze → report → deliver, with
`run_pipeline.py` driving it from one action and `tnv run` as the CLI shim. Publishability
fork routes non-prod output to `deliverable_unpublishable/` and captures to the review
queue. Nothing structurally missing here.

### ✅ Operator desktop (`terranova_operator/`) — complete for the daily flow
~20 screens incl. the pipeline panels (Run inspection / Process / Punchlist / Review
queue / Deliver), intake wizard with draft persistence, aircraft profiles, delivery
settings, audit. 45 operator test files.

### ⚠️ Detectors — **the binding constraint**
| component | stage | blocks publishability? |
|---|---|---|
| `hotspot_unet` 0.4.0 | candidate | **yes** |
| `module_segmenter` 0.2.0 | candidate | **yes** |
| `uniform_anomaly` 0.1.0 | candidate | **yes** (new — began emitting 2026-08-03) |
| `pattern_classifier` 0.1.0 | scaffold | no — emits 0 |
| `soiling_detector` 0.1.0 | scaffold | no — suppressed on the R-JPEG path |

### ⚠️ SaaS (`terranova/`) — live, but downstream of the same gate
backend + frontend + mobile + ingestion + infrastructure, deployed. The edge→cloud wire
is verified live and **correctly publishes nothing**, because the detector is
`-candidate`. It cannot demonstrate value until the gate opens.

### ✅ Commercial surface — **BUILT** (correction, 2026-08-03)
🔴 **This section originally read "absent — nothing is built". That was WRONG.** The
quote system is complete: `app/services/pricing.py` (D9/D10 formulas exactly),
`quote_service.py`, `quote_pdf.py`, `api/v1/quotes.py`, migration `0010_quotes_tables`,
`/admin/quotes/{new,[id]}`, a customer-facing `/quotes`, and **e-signing** — four backend
test files, green in the `terranova/backend` CI shard.

**Two compounding errors produced the false finding:** the arc memo's status line still
said "SCOPED", never updated when it shipped; and this survey grepped `tnv/quote*` —
the **desktop** package — when the arc explicitly targets `terranova/backend/app/`. The
memo's own PR-β description names `app/services/quote_service.py`, so reading it
properly would have caught it. **A grep that finds nothing proves nothing until you have
confirmed you grepped where the thing would live.**

### ⏸️ Parked by decision — agriculture, oil & gas, substation
Under `terranova/parked/`. Substation has real assets (a `-candidate` component
classifier, NETA severity logic, an agent) but the arc is owner-deferred behind solar.

---

## Pending checklist

### P0 — blocks the first invoice
- [ ] **Label stratum A (41 frames) + stratum B (198)** — the only thing that answers
      whether `-prod` is data- or model-blocked. *Owner, tomorrow.*
- [ ] **Score the gold set** against `permian-block072-seg2-2026-07-31` (flight `003b`)
      on the **fresh** re-detect. ⚠️ NOT the base `block072` site.
- [ ] **Decide the count-stability threshold** — needs every candidate run re-detected
      first; all prior numbers are stale (`count-stability-gate-2026-08-03.md`).
      *Owner + compliance, not engineering.*
- [ ] **Flip the RTK gate** to count-stability once a threshold exists.
- [x] ~~Build the quote system~~ — **already shipped**; this line was a survey error.
- [ ] **A second site with comparable geometry** for `module_segmenter`'s `-shadow`.
      Nadir, similar GSD. *Needs a customer flight; the Mendeley shortcut is closed.*

### P1 — blocks scale / credibility
- [ ] **RTK module purchase** — removes a structural delivery blocker and opens the
      premium tier (`rtk-tier-2026-08-03.md`; P1 code shipped at #532).
- [ ] **Re-detect the remaining candidate runs** (block-072 flights 002 and 004c, r1-full)
      so stability figures are comparable.
- [ ] **`uniform_anomaly` has no model card** — it now emits and gates, so it needs one
      with promotion criteria like every other component.
- [ ] **Adjudicate a real review queue** end-to-end — still never done on live output;
      it is the input to the active-learning flywheel.
- [ ] **Chase the ~59% hotspot precision ceiling** — unexplained, and becomes the main
      work if stratum A precision is poor.

### P2 — correctness debt found tonight, not yet fixed
- [ ] `mission_id = "2w-permian-block085-2026-07-29"` is copy-pasted into all three
      **block-072** site configs.
- [ ] `calibration_date_utc` unset → detect warns and uses a placeholder date, which
      undermines IEC traceability on every run.
- [ ] **83 TODO/FIXME** in non-test code; several are unverified threshold constants in
      `agriculture/config.py` and `oil_gas/methane/config.py` (parked verticals, so
      low urgency — but they are *invented numbers* sitting in config).
- [ ] Widen the stranded-key CI guard to the GUI writers and the
      `[terra_exports]` / `[detect]` blocks — two instances found in one day.

### P3 — scoped, deliberately not started
- [ ] `technician-mobile-app-2026-07-02` — scoped, LBDs locked, unbuilt.
- [ ] `preflight-iec-intake-gap-2026-07-15` — scoped, owner call, unbuilt.
- [ ] `sdk-shim-validation-data-plan` — decision deferred to the owner.
- [ ] Substation arc — deferred behind solar by owner decision.
- [ ] Dead `terra_exports.*` values across 11 site configs (harmless; the panel is now
      wired, so these are just empty).

---

## What needs REWORK rather than completion

1. **Every count-stability number recorded before 2026-08-03 evening.** The re-detect
   moved the same flight from ±14% to ±44%. Re-measure, don't reuse.
2. **The 2026-08-02 recall figures** (7/36 strict, 9/36 generous). Measured under the
   old `[acquisition]` config, which moved scene temperatures +2.6–4.9 °C.
3. **Block-085's three configs** — conditions suspect (operator recalls cloud); excluded
   from threshold derivation, and not valid evidence for anything conditions-dependent.
4. **`irradiance_readings` across other sites** — the intake GUI writes a list nothing
   consumes; confirm no other site has a measurement stranded that way.

## What is genuinely finished

The one-command pipeline · intake auto-population · the acquisition plausibility checker
· the IEC gate failing closed · the gold-set converter · YoY two-inspection tolerance and
the same-day guard · delivery credentials in a GUI dialog · customer org hierarchy,
onboarding, team management, documents hub, notifications, role hardening · the
edge→cloud interchange.

## Related

- [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md), [`rtk-tier-2026-08-03.md`](rtk-tier-2026-08-03.md),
  [`segmenter-held-out-site-2026-08-03.md`](segmenter-held-out-site-2026-08-03.md) — the three live scopes
- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — tomorrow's work
- [`quote-system-arc-2026-06-30.md`](quote-system-arc-2026-06-30.md) — the unbuilt commercial surface
