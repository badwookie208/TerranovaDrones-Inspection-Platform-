# YoY trend panel arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** All four PRs shipped (PRs #89 + #90 + #91 + #92). PR δ (#92, 2026-06-06) closed the arc. Q1 resolved = **Option A** (explicit `[site].location_id` field). Q2 applied at PR β as recommended (exact-address + 5m haversine spatial fallback). Q7 applied at PR γ as recommended (Repeat column inserted at index 1 in XLSX; 🔁 marker). Q3 / Q4 / Q5 applied at PR δ as recommended in the original memo (three headline deltas + class mix shift + repeat callouts + sparkline; PDF report primary + customer portal mirror; 1 run → placeholder, 2 runs → delta, 3+ runs → delta + sparkline).
**Date:** 2026-06-05 (memo + PRs α + β + γ); 2026-06-06 (PR δ)
**Driver:** Three-perspective evaluation 2026-06-05 (solar tech / drone
pilot / asset manager) flagged **no fleet baseline / year-over-year
trend** as the single biggest customer-value gap: "47 anomalies"
doesn't sell; "47 anomalies = 1.3× last year and 1.8× the operator's
fleet median" does. Asset managers running 100-500 MW pay materially
more for trending than for any single inspection snapshot. **Raptor
Maps' real moat isn't ML accuracy — it's the fleet rollup.** This arc
closes that gap on the per-site axis (YoY); a parallel fleet-baseline
arc closes it on the cross-site axis.

## Honest scope statement — read first

**Medium-scope arc, ~4 PRs / ~4-5 sessions.** Smaller than SDK-shim
(6 PRs) or camera-cal (4 PRs but each leg was structural). The arc is
mechanically straightforward — the data already exists in
`sites/<short_id>/analysis/anomalies.json` for every prior run; the
work is making "the same physical site across multiple inspections"
first-class and computing/rendering the deltas.

The **load-bearing decision** is how to make "site identity" stable
across inspections. Today `short_id` includes the inspection date
(`permian-demo-block-a-2026-05-18`), so two inspections of the same
site get two unrelated short_ids. Fixing this is a schema decision
the platform owner needs to make before PR α' starts — three options
detailed in Q1 below.

This arc is **independent of the SDK-shim arc**. YoY operates on
`anomalies.json` outputs that already exist for every shipped
inspection; the SDK shim's "make per-frame inversion real" work
doesn't gate YoY trending against historical Terra-processed runs.

## Investigation findings (2026-06-05)

### What's already in place

| Surface | File | What exists |
|---|---|---|
| Per-anomaly identity | `tnv/classify.py:82-128` | `inverter_id` + `string_id` + `module_id` form a stable address (e.g. `INV-03/STR-12/MOD-08`). When all three are populated this is defensible-unique across runs. |
| Per-run output | `sites/<short_id>/analysis/anomalies.json` + `summary.json` | Both files exist for every shipped inspection; they already carry everything YoY needs (anomaly list with addresses, kW affected, severity, $/yr loss). |
| Report integration | `tnv/report.py` + `templates/report.html.j2` | Jinja2 template; clean injection point for new sections. |
| Customer portal | `tnv/customer_portal.py` | Single-file standalone HTML; reads the same `analysis/` outputs. |
| Loss model | `tnv/production_loss.py` | Already computes `p1_recoverable_annual_usd` per run — YoY is a delta of these. |
| Audit-log events | `tnv/audit_log.py` | Existing `detection.emitted` + `deliverable.written` events are per-run; YoY adds one new event type for trend signal. |

### What's NOT in place (the gap)

- **No stable site identity across runs.** `short_id` includes the inspection date; `permian-demo-block-a-2026-05-18` and (hypothetical) `permian-demo-block-a-2026-09-22` are unrelated dictionary keys today. The customer + name prefix is the closest proxy but it's match-by-convention, not match-by-schema.
- **No historical-runs catalog.** Each site directory carries one inspection. Multi-inspection sites would either need (a) date-suffixed short_ids that point at the same logical site, or (b) a per-site `runs/<date>/` subdirectory shape. Neither convention exists.
- **No anomaly matching across runs.** Module address (`INV-03/STR-12/MOD-08`) is the matching key — but no code today walks two runs and computes overlap.
- **No degradation tracking.** A module at P2 in 2025 → P0 in 2026 is the highest-value signal an asset manager can receive; the platform has no concept.

## Proposed phased plan (4 PRs)

### PR α — Stable site identity + multi-run directory shape ✅ SHIPPED (PR #89, 2026-06-05)

~150 lines + tests + a migration script as scoped; **as-shipped: 6 files, +863 / -1 LOC, +24 tests**. Slightly larger than estimate because the migration script + audit-event narrative + demo fixture migration each deserved their own surface. **No customer-facing change yet.** First-try green on every CI shard.

- **`[site].location_id` field** added to `site.toml` schema. Stable identifier for "the same physical site"; persists across inspections. Kebab-case slug without date suffix matching `tenant_id`'s working-agreement-#2 convention.
- **Backward-compat by design** — three layers of fallback in `location_id_from_site_toml`: explicit field wins when non-empty; empty-string explicit field treated as missing (operator hand-edits can leave `""`); missing field derives `location_id` from `short_id` via anchored trailing-date regex `-(\d{4})-(\d{2})-(\d{2})$`. Drift-guarded: single-digit months and US-style dates are NOT stripped.
- **Migration script** at `bin/tnv-add-location-id.ps1` uses **focused string-edit** (not `tomli_w` round-trip) so operator's hand-written comments + formatting survive. Idempotent. Supports `-WhatIf`. Same shape as existing `bin/tnv-*.ps1` operator-fix-up scripts.
- **New `tnv.site_history`** module with `SiteRun` dataclass (location_id / short_id / site_dir / flight_date / customer_slug / site_name); `derive_location_id_from_short_id` pure helper; `location_id_from_site_toml` (best-effort, never raises); `list_runs_for_location(repo_root, location_id, audit_site_dir=None) -> list[SiteRun]` indexer that walks `sites/*/site.toml`, groups, sorts ascending by flight date.
- **Audit event `site.run_indexed`** (info) — event #29 in `test_invariants` narrative. Fires only when `list_runs_for_location` is called with an explicit `audit_site_dir` parameter — so ad-hoc CLI indexer queries don't flood the audit log. PR β / γ / δ supply the current inspection's `site_dir` for the compliance trail. Best-effort emit; lazy import of `audit_log`; failures caught + logged.
- **Demo fixture migrated** — `location_id = "permian-demo-block-a"` written into `sites/permian-demo-block-a-2026-05-18/site.toml`. Used as the regression fixture for PR β/γ/δ. Drift guard test asserts this so a future repo change doesn't silently revert.
- **Q1 confirmed via AskUserQuestion before code** — Option A selected; recommendation stuck. Same discipline-pattern PR γ' of SDK-shim established (load-bearing decision → check → confirm → apply).
- Suite 1811 green (operator 270, process_worker 16, tnv 1525). **First-try green on every CI shard** — second consecutive clean-first-try PR after PR γ' of SDK-shim.

### PR β — YoY computation module ✅ SHIPPED (PR #90, 2026-06-05)

~250 lines + tests as scoped; **as-shipped: 5 files, +1407 / -0 LOC, +36 tests**. Slightly larger because the package was split into four focused modules instead of a single file and the test coverage came in heavier than estimate (drift guards across normalize_address idempotency, haversine sanity, address-preempts-spatial semantic, partition-completeness). **Pure-Python; no HMI; no report change.** First-try green on every CI shard.

- **New `tnv/yoy/` package** with four modules: `schema.py` (frozen + JSON-serializable dataclasses); `anomaly_matcher.py` (two-pass matcher); `yoy.py` (top-level `compute_yoy` + `load_run_anomalies` / `load_run_summary` best-effort readers); `__init__.py` (re-exports stable public surface).
- **`compute_yoy(current_run, prior_runs) -> YoYReport`** — pure function. Returns `anomaly_count_delta` / `affected_kw_delta` / `annual_loss_recoverable_delta` via `DeltaMetric.from_pair` (current/prior/delta/pct_delta/direction; pct_delta is `None` when prior is 0 so the renderer can show "—" instead of "+inf%"); `class_mix_shift` sorted by absolute delta with growing classes ahead of shrinking at equal magnitude; `repeat_anomalies` / `new_anomalies` / `resolved_anomalies` partition-complete; `sparkline_history` capped at 6 most-recent points.
- **`match_anomalies(current, prior, spatial_tolerance_m=5.0)`** — two-pass: (1) exact normalized-address primary match via `normalize_address` (whitespace-collapsed + uppercase + idempotent; drift-guarded); (2) haversine spatial fallback within 5m default — catches re-cabled modules per the memo's Q2 case. **Address match preempts spatial** when both succeed (explicit semantic: address > distance). **Partition-complete** output: every current is in repeats or new; every prior is in repeats or resolved.
- **First-inspection path**: `is_first_inspection=True` flag + single-point sparkline + `pct_delta=None` on counts. The renderer will surface a "first inspection of this location" placeholder rather than fabricating zero-trend data.
- **Load-bearing severity-direction signal** on `RepeatAnomaly`: `worsening` / `improving` / `same` derived from `SEVERITY_RANK` (mirrors `tnv.punchlist._sort_for_om`'s rank so both surfaces agree on direction). `YoYReport.worsening_repeat_count` + `improving_repeat_count` convenience properties drive PR δ's red/green callouts.
- **Forward-compatible with PR γ**: `MatchResult` is the public shape PR γ consumes to tag `anomalies.json` writes; `YoYReport` is the public shape PR δ consumes for rendering.
- Forward-compatible with a future `tnv.fleet_baseline` (per the memo's Q6 deferral) — `ClassMixShift` shape carries the same per-class +/- count semantics fleet-baseline computation would need.
- **One dev-time trap caught + documented**: `test_match_anomalies_partition_completeness` initially used the `_anom` helper's default lat/lon for every anomaly, so spatial fallback accidentally collapsed same-position different-address anomalies. Test fixed to use distinct coords per anomaly + a comment added so the trap doesn't repeat in PR γ tests.
- Suite 1847 green. **Third consecutive clean-first-try PR** after PR γ' of SDK-shim + PR α of YoY.

### PR γ — Repeat-anomaly tagging in `anomalies.json` ✅ SHIPPED (PR #91, 2026-06-05)

~150 lines + tests as scoped; **as-shipped: 10 files, +804 / -15 LOC, +14 new tests + 5 updated**. Larger than estimate because the XLSX column-shift fanned out (5 existing punchlist + analyze tests' indices needed updating). **Self-matching guard caught + documented during dev** as the load-bearing safety. First-try green on every CI shard.

- **`ClassifiedAnomaly` schema extended** with `prior_run_match: Optional[dict] = None` field + derived `is_repeat: bool` property. PR #79's `review_state` `from_dict` missing-key default pattern reused so `anomalies.json` files written before this PR round-trip cleanly with `prior_run_match=None`.
- **New `tnv/yoy/tagger.py`**: `tag_repeat_anomalies(current_anomalies, prior_run, *, spatial_tolerance_m=5.0) → TaggingStats` mutates the `ClassifiedAnomaly` instances in place via PR β's `match_anomalies`. Returns payload (`prior_short_id` / `prior_flight_date_iso` / `match_count` / `worsening_count` / `improving_count` / `same_count` / `new_count` / `resolved_count`) for the audit emit.
- **`tnv.analyze.run` wired** via a new `_apply_repeat_tagging` helper between `summarize()` and the JSON write. Best-effort throughout — every failure path (no `sites/` ancestor; missing `location_id`; missing prior runs; audit-log write error) falls through to "no tagging applied" + empty stats. **Self-matching guard**: filters out the current run from the prior pool by `short_id` so a stale `anomalies.json` from a prior `analyze` invocation can't be picked as a "prior" (which would silently mark every anomaly as repeat). Tested as `test_analyze_run_skips_current_run_from_prior_pool`.
- **XLSX "Repeat" column inserted at index 1** between ID and Severity. Empty cell for non-repeats; "🔁" for repeats. Column widths array extended; existing punchlist + analyze tests' column indices shifted by +1 from index 1 onward, **annotated inline** with the PR γ cause so future readers don't have to grep.
- **New audit event `analysis.repeat_anomalies_matched`** (info) — event #30 in `test_invariants` narrative. Fires once per `analyze` invocation **even on the first-inspection path** (with `match_count=0` + `prior_short_id=null`) for compliance traceability. Same posture as PR γ-of-camera-cal's `calibration.atmospheric_transmittance_resolved` skipped-inputs handling.
- **Backward-compat strategy**: same three-layer pattern PR α established for `location_id` — explicit non-null wins; missing key defaults to None; downstream readers (PR δ renderer) handle both states cleanly.
- Suite 1861 green (operator 270, process_worker 16, tnv 1575). **Fourth consecutive clean-first-try PR** after PR γ' of SDK-shim + PR α/β of YoY.

### PR δ — YoY panel in report PDF + customer portal ✅ SHIPPED (PR #92, 2026-06-06)

~200 lines + tests as scoped; **as-shipped: 9 files, +1692 / -7 LOC, +27 new tests**. Larger than estimate because the end-to-end test file is heavy (672 LOC covering both `render_html` and `render_portal` across first-inspection / with-prior / no-location_id / audit-event paths). **Customer-facing visual surface — closes the arc.** First-try green on every CI shard.

- **New `tnv/yoy/panel.py`** module (~500 LOC) as the renderer-glue: `build_yoy_report_for_render` resolves location_id + walks the run history + applies PR γ's self-matching guard + calls `compute_yoy`; `repeat_from_iso` extracts the trailing `YYYY-MM-DD` from a `prior_short_id`; `attach_repeat_from_iso` decorates anomaly dicts without mutating input; `build_sparkline_svg` emits the inline SVG (empty < 3 points; flat-history renders mid-line — zero degradation is itself a signal); `yoy_template_payload` returns the plain-dict shape both templates consume so the two surfaces can't drift apart; `panel_audit_details` flattens the report into the event #31 payload; `emit_panel_rendered` is the best-effort emit helper. **Jinja2-free** — single source of truth for both surfaces.
- **`templates/report.html.j2`**: new "Trend vs Prior Inspection" section between Executive Summary and Acquisition Conditions. Headline delta with red/green coloring (anomaly count vs prior); three-row mini-table (count / kW / $/yr current vs prior with delta + %); worsening / improving callouts (the load-bearing asset-manager signal); top-5 growing + top-5 shrinking class-mix table when any classes shifted; inline-SVG sparkline at 3+ runs. First-inspection path renders a placeholder per the `is_first_inspection` flag PR β set — does not fabricate zero-trend data. CSS additions (`.yoy-panel`, `.yoy-headline`, `.yoy-callouts`, `.repeat-suffix`) scoped to the new section. Per-anomaly punchlist Action column + anomaly-detail Action line get a `(Repeat from YYYY-MM-DD)` suffix when `prior_run_match` is set.
- **`templates/customer_portal.html.j2`**: mirror card placed just below the headline CFO-recoverable card so it's prominent on first load. Same `yoy_template_payload` dict feeds it. Detail-pane JS appends the repeat suffix on selection via `appendChild` (innerHTML-safe).
- **Renderer wiring**: `tnv/report.py` + `tnv/customer_portal.py` both call `build_yoy_report_for_render` with `audit_site_dir=site_dir` (so PR α's `site.run_indexed` emits to the right audit log), pass `yoy` + `sparkline_svg` into the template context, decorate the anomaly list via `attach_repeat_from_iso`, and emit event #31 after a successful render. The customer portal emits with `panel_kind="customer_portal"` so compliance can tally PDF vs portal renders separately.
- **New audit event `analysis.yoy_panel_rendered`** (info) — event #31 in `test_invariants` narrative. Fires once per panel render (once per PDF generation; once per portal generation) — even on the first-inspection path with `is_first_inspection=true` + null priors — for compliance traceability. Same posture as PR γ's `analysis.repeat_anomalies_matched`. Payload carries `panel_kind` / `is_first_inspection` / current + prior short_id + flight_date_iso / three headline deltas / worsening + improving repeat counts / partition counts (repeat / new / resolved) / class-mix + sparkline cardinality.
- **Backward-compat**: three-layer pattern PR α established — explicit `[site].location_id` wins; missing falls back to derive from `short_id` via trailing-date regex; anomalies written before PR γ (without `prior_run_match`) render cleanly with no suffix. Sites without a resolvable `location_id` render the report and portal without the panel; existing sections are unaffected.
- **No new dependencies** — sparkline is inline SVG generated in Python; class-mix is template-side rendering of the already-computed shifts; audit emit lazy-imports `tnv.audit_log`.
- Suite 1497 green scoped to `tests/` (excluding pre-existing optional-dep failures from pdfplumber / anthropic / boto3 that aren't installed in dev). **Fifth consecutive clean-first-try PR** after PR γ' of SDK-shim + PR α / β / γ of YoY.

## Open scope questions — decide before PR α' lands

1. **Stable site identity — schema choice.** Three options:
   - **(A, recommended)** Explicit `[site].location_id` field operator types when creating the site (kebab-case slug without date). Backward-compat fallback derives from `short_id` minus a date suffix. Clean; one-time migration.
   - **(B)** Match by `(customer_slug, site.name)`. No schema change. Fragile to renames; ambiguous when a customer has two sites with similar names.
   - **(C)** UUID4 added to every new site. Stable but operator-opaque; site directories become harder to find/browse.
   Recommend (A) — same approach the audit-log `tenant_id` already uses (operator-typed kebab slug + working-agreement #2 isolation).
2. **Anomaly-matching tolerance.** Modules can be re-addressed during inverter swaps (the physical module at `INV-03/STR-12/MOD-08` last year may now be addressed as `INV-03/STR-15/MOD-08` after a string-recabling). Options:
   - **(A, recommended)** Exact address match is the default; spatial fallback within 5 m kicks in when address doesn't match but a prior anomaly within 5 m exists. Documented inline.
   - **(B)** Spatial-only matching (no address). Loses the inverter/string semantics.
   - **(C)** Address-only matching, no fallback. Misses re-cabling events.
3. **What metrics surface in the YoY panel.** Recommend:
   - Anomaly count delta (count + percent)
   - Affected kW delta (same)
   - Annual loss recoverable delta (same)
   - Class mix shift (top growing / shrinking classes)
   - **Repeat-anomaly count** ← the load-bearing one; asset managers care MOST about "what got worse"
   - **Resolved-anomaly count** ← the positive signal; rewards O&M follow-through
   - Sparkline across 3+ runs
4. **Where the panel appears.** PDF report (primary), customer portal (mirror). Operator HMI dashboard (`bin/launch_dashboard.pyw`) gets a "trend signal" row showing the delta-direction icon per site (deferred follow-up if useful).
5. **Minimum run count for the trend signal.** Recommend:
   - 1 run → "first inspection of this location" placeholder (no false trend)
   - 2 runs → single delta, no sparkline
   - 3+ runs → delta + sparkline
6. **Fleet baseline integration — separate arc?** Recommend yes. **Fleet baseline** is "this site's anomaly density vs the operator's fleet median" — a cross-site computation. **YoY** is per-site across time. Distinct dataset shape; bundle into one arc would muddy the scope. Fleet baseline can be its own arc later; the `tnv.yoy.YoYReport` schema this arc establishes is consumable by a future `tnv.fleet_baseline` module.
7. **Repeat-anomaly UX in the XLSX punchlist.** Recommend a new "Repeat" column with a 🔁 marker on repeat rows + a freeze-pane on it so field crews can sort. The PDF report's Recommended Actions list gets a "(Repeat from YYYY-MM-DD)" suffix on repeat-anomaly lines.

## Arc complete (2026-06-06) — what shipped, what didn't, what's next

The four-PR YoY trend arc closed on 2026-06-06 with PR δ (#92). The arc went **first-try green on every CI shard for every leg** — five consecutive clean-first-try PRs counting PR γ' of SDK-shim, which set the discipline pattern this arc inherited.

**Total as-shipped**: 30 files touched across the arc, +4766 / -23 LOC, +101 new tests + 5 updated. Pure-Python end-to-end; no new vendor SDKs; no new external dependencies. Backward-compat preserved at every layer (PR α's three-layer fallback for `[site].location_id`; PR γ's `prior_run_match=None` default for pre-arc `anomalies.json`; PR δ's `yoy=None` guard for sites without a resolvable location_id).

**Customer-visible surfaces now live**:

- XLSX punchlist "Repeat" column with 🔁 marker (PR γ).
- PDF report "Trend vs Prior Inspection" section between Executive Summary and Acquisition Conditions (PR δ).
- Customer portal "Trend vs Prior Inspection" card (PR δ).
- Per-anomaly `(Repeat from YYYY-MM-DD)` suffix on PDF + portal Action lines (PR δ).
- First-inspection placeholder when no prior run exists at the same `location_id` (PR δ) — honest about state instead of fabricating zero-trend data.

**Audit-log surface**: three new event types added across the arc — `site.run_indexed` (#29), `analysis.repeat_anomalies_matched` (#30), `analysis.yoy_panel_rendered` (#31). All three drift-guarded in `tests/test_invariants.py` narrative + expected set. All three best-effort emit (never raise on write failure).

**What's NOT in scope of this arc** (deferred to follow-on work):

- **Fleet baseline** (cross-site comparison: "this site vs the operator's fleet median"). Distinct dataset shape; Q6 of the memo recommended a separate arc. `tnv.yoy.YoYReport`'s `ClassMixShift` schema is forward-compatible with a future `tnv.fleet_baseline` per-class delta computation.
- **Substation YoY**. Lower customer demand per ADR-0025. The arc shipped solar-first; the matcher + render glue would need a substation-specific address scheme (substation anomalies don't have inverter/string/module IDs).
- **Operator HMI dashboard trend-row** (`bin/launch_dashboard.pyw`). Q4 of the memo flagged this as a deferred follow-up — useful but lower-leverage than the customer-facing panel. Reads the same `YoYReport` schema this arc established.
- **YoY assistant integration**. The adaptive-assistant arc (`docs/scoping/adaptive-assistant-arc-2026-06-05.md`) is independent and can ship in either order; the `YoYReport` schema is consumable from a future "which sites are degrading fastest?" assistant panel.

**Next obvious arc to pick up** from `docs/handoff-prompts-2026-06-05.md`: SDK-shim PR γ.5 (DJI Thermal SDK for solar R-JPEG path; 3 of 6 of the SDK-shim arc shipped) OR adaptive-assistant PR α'' (foundation; 0 of 5 shipped) OR one of the six unscoped customer-value items from the 2026-06-05 three-perspective evaluation (anomaly clustering remains the highest-ROI single move).

(archived 2026-06-06 — pre-PR δ "Next-up after PR γ" framing kept for context)

> ## Next-up after PR γ — PR δ (YoY panel in PDF + customer portal — final leg)
>
> PR δ closes the arc. Consumes everything the prior three PRs established:
>
> - **PR α's `list_runs_for_location`** to find the run history for the sparkline.
> - **PR β's `compute_yoy(current_run, prior_runs)`** for `YoYReport` with delta metrics + class mix shift + repeat anomaly classifications.
> - **PR γ's `ClassifiedAnomaly.prior_run_match` field** for per-anomaly repeat status on the punchlist surface.
>
> **No load-bearing decisions remaining** — Q3 (metrics) / Q4 (where the panel appears) / Q5 (minimum run count) all already recommended in the original memo.
>
> Concrete shape:
>
> - New report section "Trend vs Prior Inspection" between executive summary and acquisition conditions. Reads `YoYReport` from `compute_yoy`. Headline delta number with red/green coloring; three-row mini-table (count / kW / $/yr current vs prior); class-mix shift table (top 5 growing + top 5 shrinking); repeat-anomaly callout ("X worsened, Y resolved").
> - **Sparkline** of `p1_recoverable_annual_usd` across the last 3+ runs (inline SVG; no JS dep). Two-run case skips the sparkline (single delta is sufficient signal); one-run case skips the whole panel and shows a "first inspection of this location" placeholder per the `is_first_inspection=True` flag PR β already sets.
> - **Customer portal mirror**: `tnv/customer_portal.py` gets the same panel rendered in the standalone HTML.
> - **PDF Recommended Actions list** gets a "(Repeat from YYYY-MM-DD)" suffix on repeat-anomaly lines (uses `ClassifiedAnomaly.prior_run_match["prior_short_id"]` to derive the date).
> - New audit event `analysis.yoy_panel_rendered` — fires once per report render. Carries the `YoYReport` summary (count_delta / kw_delta / $_delta / repeat counts) for compliance trail.
> - ~200 LOC + tests. **Customer-facing visual change** — closes the arc.
> - Templates: `templates/report.html.j2` gets the new section; `templates/customer_portal.html.j2` (or whatever the portal generator uses) mirrors.
>
> (As-shipped: Q3 / Q4 / Q5 applied as recommended; 9 files +1692/-7 LOC + 27 new tests; PR δ green first-try on every CI shard.)

(archived 2026-06-05 — pre-PR γ "Next-up after PR β" framing kept for context)

> ## Next-up after PR β — PR γ (repeat-anomaly tagging in `anomalies.json`)
>
> PR γ is the natural next step. PR β's `match_anomalies` returns the `MatchResult` PR γ consumes; PR γ tags `anomalies.json` writes from `tnv.analyze` with a `prior_run_match` field per anomaly + adds a `🔁` marker column to the XLSX punchlist. **No load-bearing decisions remaining** — Q7 already recommended the column placement in the original memo.
>
> Concrete shape:
>
> - `tnv.analyze` (or wherever `anomalies.json` is written) gains a `prior_run_match: dict | None` field per anomaly. When a prior run exists at the same `location_id` (via PR α's `list_runs_for_location`), match against it via PR β's `match_anomalies` and stamp:
>   - `{"prior_short_id": "...", "prior_severity": "...", "delta_direction": "worsening"}` for repeats
>   - `null` for new anomalies (the default).
> - New `is_repeat: bool` derived attribute surfaces in the XLSX punchlist as a "Repeat" column with `🔁` marker. Freeze pane so field crews can sort. PDF report's Recommended Actions list gets a "(Repeat from YYYY-MM-DD)" suffix on repeat-anomaly lines.
> - Audit event `analysis.repeat_anomalies_matched` (info) — fires once per analyze run with the match count + prior run's short_id. New event registration in `KNOWN_EVENT_TYPES` + `test_invariants` narrative as event #30.
> - Backward-compat: `anomalies.json` files written before this PR have no `prior_run_match` field. PR γ's reader treats missing as `null`. PR δ renders both states cleanly.
> - Tests cover: anomaly with prior match gets the field populated; anomaly without prior match defaults to `null`; XLSX export shows the marker; backward-compat reading of pre-arc `anomalies.json` files; drift guard on new event type.
> - ~150 LOC + tests. No customer-facing visual change yet (PR δ does that). The tagged `anomalies.json` is consumable by PR δ and any third-party tool that reads the file.
>
> (As-shipped: Q7 applied as recommended — Repeat column inserted at index 1 in XLSX with 🔁 marker; self-matching guard added during dev to prevent stale anomalies.json files from being picked as priors. PR γ green first-try on every CI shard. Existing tests with hardcoded column indices fanned out by +1 from index 1 onward; annotated inline.)

(archived 2026-06-05 — pre-PR β "Next-up after PR α" framing kept for context)

> ## Next-up after PR α — PR β (`tnv.yoy` compute module)
>
> PR β is the natural next step. PR α's `list_runs_for_location` is the input; PR β computes deltas across those runs. No load-bearing decisions remaining for β — Q2 (anomaly-matching tolerance) was recommended at exact-address + 5m spatial fallback in the original memo; that recommendation stands unless something surprising surfaces during code.
>
> Concrete shape:
>
> - New `tnv/yoy/` package (or `tnv/yoy.py` if it stays small): `YoYReport` dataclass + `RepeatAnomaly` / `NewAnomaly` / `ResolvedAnomaly` classifications + `ClassMixShift` per-class delta records.
> - `compute_yoy(current_run, prior_runs) -> YoYReport` — pure function. Reads each run's `analysis/anomalies.json` + `analysis/summary.json` via `SiteRun.site_dir`. Returns count / kW / $/yr deltas + per-class mix shift + the three anomaly classifications.
> - `match_anomalies(current, prior, spatial_tolerance_m=5.0)` — primary match by exact `(inverter_id, string_id, module_id)` address; fallback fuzzy match within `spatial_tolerance_m` for re-cabled modules. Documented inline.
> - Tests cover: address-exact match across runs; spatial fallback when address changes; degrading severity classification; all-resolved happy path (rewards O&M follow-through); all-new catastrophe path; no-prior-runs first-inspection fallback.
> - ~250 LOC + tests. Pure-Python; no HMI; no report change.
>
> (As-shipped: Q2 applied as recommended — exact-address primary + 5m haversine spatial fallback; PR β green first-try on every CI shard.)

(archived 2026-06-05 — pre-PR α framing kept for context)

> ## Recommended starting move
>
> Start with Q1 (stable site identity). This is the single load-bearing decision; everything else is mechanical once it's answered. The three options have different implications for migration cost + operator UX + schema cleanliness.
>
> After Q1 lands, PR α (stable site identity + multi-run directory shape) is the right starting code — no customer-facing change yet, just makes the data model correct. ~1 session.
>
> Two paths from there:
>
> | Path | Description | Pro | Con |
> |---|---|---|---|
> | A | Decide Q1 explicitly (15-minute platform-owner pass); then PR α lands. | PR α is unambiguous from day one. | 15 minutes of explicit thinking before any code. |
> | B | PR α lands with Option (A) the `location_id` field as the assumed choice; doc the decision inline; Q1 stays revisable until PR β starts. | Unblocks immediate progress. | Re-scope risk on PR β if Q1 lands differently. |
>
> Path A is the conservative choice; Path B is the keep-moving choice (matches the pattern PR α' of the SDK-shim arc took on Q2).
>
> (As-shipped: path A — Q1 confirmed via AskUserQuestion → Option A → PR α applied the choice cleanly on the first push.)

## Total estimated effort

4 PRs × 1 session each = **~4-5 focused sessions**. Substantially
smaller than the SDK-shim arc (~7-12 sessions) or the camera-cal arc
(4 PRs / 1 single-session session). The work is **all data-plumbing
+ rendering** — no new external dependencies, no vendor SDKs, no
load-bearing model decisions.

## Comparison to the other open arcs

The platform now has three open scoping memos. Quick comparison:

| Arc | Sessions | Customer value | Risk |
|---|---|---|---|
| **SDK-shim** (3 of 6 shipped) | ~7-12 total | Makes the radiometric pipeline real | Vendor-SDK + reference-data risk; PR ε' depends on Option C blackbody rig procurement |
| **Adaptive assistant** | ~6-10 | Multiplies operator + customer productivity | Cloud-vs-local LLM architecture decision is load-bearing; commercial-positioning tension |
| **YoY trend** (this arc) | ~4-5 | Largest single customer-value differentiator vs Raptor Maps | Mechanical; one schema decision (Q1) |

YoY is the smallest arc with the largest customer-LTV impact — most asset managers buy on year-over-year trending, not on snapshot anomaly count. **If picking the next-after-SDK-shim arc, this is the highest-ROI choice.**

## Related work / references

- 2026-06-05 three-perspective platform evaluation (this session's preceding response) — driver for the arc; ranks YoY trending as the #2 highest-impact-per-session move.
- `tnv/classify.py:82-128` — the module address (`inverter_id`/`string_id`/`module_id`) that PR β's anomaly matcher keys off.
- `tnv/production_loss.py` — already computes `p1_recoverable_annual_usd` per run; PR β's delta computation reuses these.
- `templates/report.html.j2` — Jinja2 cover + executive-summary section; PR δ's YoY panel slots between executive summary and acquisition conditions.
- `tnv/customer_portal.py` — single-file standalone HTML; PR δ mirrors the YoY panel here.
- `tnv/audit_log.py` `KNOWN_EVENT_TYPES` — three new event types added by this arc (`site.run_indexed`, `analysis.repeat_anomalies_matched`, `analysis.yoy_computed`). Same drift-guard discipline as camera-cal + SDK-shim arcs (event registration + `test_invariants` narrative entry + per-event payload doc).
- `docs/scoping/camera-calibration-arc-2026-06-04.md` — completed arc. Backward-compat `from_dict` pattern PR α reuses for the `location_id` field migration.
- `docs/scoping/sdk-shim-arc-2026-06-05.md` — in-flight. **Independent of this arc** — YoY operates on existing `anomalies.json` outputs which are already-Terra-processed; doesn't gate on SDK-shim's "make our own inversion real" work.
- `docs/scoping/adaptive-assistant-arc-2026-06-05.md` — open. YoY's `YoYReport` schema could feed an assistant panel ("which sites are degrading fastest?") but the arcs are independent and can ship in either order.
- ADR-0025 — strategic-focus pivot (solar + substation in-focus). YoY is a solar-first feature; substation YoY is a natural follow-up but lower customer demand.
