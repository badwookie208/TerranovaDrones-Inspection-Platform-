# Operator-wizard substation-arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** Both PRs shipped (PRs #121 + #122,
2026-06-07). PR β (#122) closed the arc. All three arc-level +
three per-PR load-bearing decisions resolved 2026-06-07 via
AskUserQuestion before any code (arc-level three below; per-PR
resolutions recorded in each PR's section):
**Q1 surface = separate `tnv.wizard substation` subcommand**
(matches the per-vertical orchestrator pattern: `tnv.detect` for
solar, `tnv.substation` for substation; `tnv.wizard site` stays
solar-only per its #118 lock-in; shared helpers live in
`tnv/wizard/_common.py`);
**Q2 NERC CIP source = always ask, surface customer.toml default
in brackets** (preserves the platform-owner's explicit "never
silently classify" intent — see the `nerc_cip_classification`
comment in `sites/example-substation-2026-05-22/site.toml` —
while letting utility operators confirm a fleet-wide convention
with one keystroke);
**Q3 substation defaults = single canonical for v1; customer-
profile extension deferred** (mirrors the solar arc's "ship the
wedge; extend later" posture; the `[substation_defaults]` block
on `customer.toml` lands in a PR γ if operator feedback
justifies it).
**Date:** 2026-06-07 (memo).
**Driver:** Three converging signals from the late-2026-06-07
arc-closure cluster:

1. **The site-bootstrap wizard arc closed at #119** with solar-
   only scope per its Q3 ("solar only for v1; substation later if
   operator feedback justifies"). The post-closure handoff prompt
   flagged substation as the natural next-arc candidate. The
   wizard pattern is now validated against the new-hire critique
   + the audit-dashboard tenant-isolation gate; substation
   operators benefit from the same pattern.
2. **The audit-log dashboard arc closure at #116** introduced
   fleet-compliance queries that target both solar AND
   substation events (the `domain` filter accepts every member of
   `_VALID_DOMAINS` including `substation`). Substation sites
   bootstrapped via the legacy `bin/tnv-new-site.ps1` path don't
   carry `[substation].tenant_id` either — the same `[detect]`
   correctness gap that drove the solar site-bootstrap arc applies
   here. This arc closes the substation-side version.
3. **The `substation.py` schema is materially richer than
   solar's**. The 7-block solar `site.toml` becomes ~10 nested
   blocks under `[substation]` + per-modality sub-table dispatch
   (3 modalities: `thermal_radiometric` / `uv_corona` /
   `visual_rgb`) + the NERC CIP classification compliance gate.
   The hand-edit failure mode is substantially worse: a typo in
   `[substation.calibration].nuc_last_done_utc` (ISO 8601 string)
   silently breaks the publishability gate at analyze time.

## Honest scope statement — read first

**Small-to-medium arc, 2 PRs / ~2-3 focused sessions.** Comparable
to the solar site-bootstrap arc (#117 + #118 + #119 = 2 PRs +
memo) but each PR is materially heavier:

- **PR α's question flow is ~25 questions** vs solar's ~15. The
  three `[substation.*]` sub-tables alone carry 12 required
  fields (ambient: 6; load_context: 5; calibration: 4 base + 2
  modality-specific). The compliance-gate field
  (`nerc_cip_classification`) needs the longest explanation in
  the prompt so junior operators don't accidentally flip from
  `unknown` to `public`.
- **Per-modality dispatch** makes the wizard non-linear. The
  thermal_radiometric path asks about `nuc_last_done_utc` +
  `assumed_emissivity_table_id` + `image_paths` + `telemetry_
  path`; the uv_corona path asks about `video_path` +
  `telemetry_path`; the visual_rgb path matches thermal's path
  shape. The wizard needs three sub-flows.
- **No `[loss_model]` block** — substation reports don't surface
  $/yr loss; substation [flight] is minimal (no altitude/GSD/
  overlap). The wizard's flight section is shorter than solar's
  but the per-modality section more than compensates.
- **PR β is the same docs-cleanup shape** as solar's PR β (PS1
  deprecation banner + operator walkthrough page + customer-
  onboarding SOP rewrite) but the docs page is longer because
  the NERC CIP gate explanation is load-bearing for safety.

The **load-bearing structural choice** is whether substation gets
its own subcommand or extends `tnv.wizard site`. Q1 = separate
subcommand: `tnv.wizard substation`. Matches the per-vertical
orchestrator pattern (`tnv.detect` for solar; `tnv.substation`
for substation). `tnv.wizard site`'s solar lock-in from #118
stays intact; the substation wizard's prompts can surface
substation-specific defaults without runtime dispatch overhead.

**Out of scope for this arc**: customer-onboarding wizard
(separate arc — see prompt #2 in the 2026-06-07 handoff); methane
/ agriculture verticals (per ADR-0025 stewardship-mode posture);
bulk-mission provisioning via `--from <template>` (same Q2
deferral as the solar arc); `[masking]` block (BCSI / CEII
deliverable scrubbing — separate compliance work that lives in
`tnv/delivery/`); Qt operator-panel wrapping (separate arc).

## Investigation findings (2026-06-07)

### Substation `site.toml` schema (from `sites/example-substation-2026-05-22/site.toml`)

| Block | Required fields | Notes |
|---|---|---|
| `[site]` | `name`, `short_id`, `capacity_mw` (=0 for substations), `crs_local` | Same as solar; `capacity_mw` is forced 0 by convention. |
| `[customer]` | `slug`, `name` | Same as solar; no `logo_path` in the example fixture but the wizard should still write it for parity. |
| `[flight]` | `date`, `pilot`, `aircraft` | **Minimal** vs solar — no altitude/GSD/overlap fields. Substation flights are typically 5-15 m AGL ground-level bay inspection; geometry varies per substation and isn't worth a per-aircraft default table. |
| `[substation]` | `modality`, `tenant_id`, `site_id`, `mission_id`, `voltage_level_kv`, `bay_id`, `nerc_cip_classification` | **Replaces solar's `[detect]`.** `tenant_id` is the audit-dashboard tenant-isolation gate field. |
| `[substation.ambient]` | `air_temp_c`, `rh_percent`, `pressure_hpa`, `wind_avg_m_per_s` (+ optional `wind_gust_m_per_s`, `solar_irradiance_w_per_m2`) | Six fields total; ISO 18434-1 wind ceiling is 5 m/s gust. |
| `[substation.load_context]` | `load_percent`, `inspection_load_class` (+ optional `phase_a_current_a`, `phase_b_current_a`, `phase_c_current_a`) | Five fields total; NETA requires ≥ 30% load_percent for severity classification. |
| `[substation.calibration]` | `sensor_calibration_id`, `calibration_date_utc`, `camera_model`, `assumed_emissivity_value` | Four base fields. Thermal modality adds `nuc_last_done_utc` + `assumed_emissivity_table_id`. |
| `[substation.<modality>]` | per-modality paths (see below) | Sub-table name matches the `modality` value. |
| `[masking]` (optional) | `coordinate_precision_m`, `pseudonymise_tenant_id`, `pseudonymise_reviewer`, `redact_metadata_keys`, `salt` | BCSI / CEII deliverable scrubbing. **Out of scope for this arc**; delivered separately under the `tnv/delivery/` masking work. |

### Modality dispatch (from `tnv/substation.py:160-178`)

| Modality | Required path keys | Notes |
|---|---|---|
| `thermal_radiometric` | `image_paths`, `telemetry_path` | Production path. The only modality with a real customer-shippable pipeline today. |
| `uv_corona` | `video_path`, `telemetry_path` | Scaffolded; production pipeline lands in a separate arc. |
| `visual_rgb` | `image_paths`, `telemetry_path` | Scaffolded; production pipeline lands in a separate arc. |

### NERC CIP classification (from `tnv/substation.py:63-65`)

`_VALID_NERC_CIP_CLASSIFICATIONS: frozenset[str] = frozenset({"BCSI", "CEII", "public", "unknown"})`

Compliance posture (from the example fixture's prompt):

- `"public"` is the only classification that produces a customer-
  deliverable run.
- `"BCSI"` and `"CEII"` block delivery by design — utility
  imagery must be cleared.
- `"unknown"` is the platform default; the publishability gate
  forces an explicit decision before delivery.
- The fixture's comment literally says: **"DO NOT FLIP TO 'public'
  WITHOUT CONFIRMING THE BAY IS NOT A BES CYBER ASSET"**.

### What `bin/tnv-new-site.ps1` does + doesn't do for substation

`bin/tnv-new-site.ps1` doesn't differentiate between solar and
substation today — it writes `[site]` / `[customer]` / `[flight]` /
`[loss_model]` / `[acquisition]` regardless. Substation operators
who use the PS1 today have to hand-edit:

- `[site].capacity_mw` to 0 (manually; PS1 prompts for a MW value).
- Delete the entire `[loss_model]` block.
- Delete the entire `[acquisition]` block.
- Add the entire `[substation]` + 3 sub-tables + per-modality
  sub-table by hand.

That's ~50 lines of TOML to add + ~15 lines to delete per site.
The hand-edit failure mode is the load-bearing driver for this
arc: a typo in any one of `modality` / `nerc_cip_classification` /
`tenant_id` either crashes analyze or silently classifies as
public (the latter is the compliance disaster).

### What the audit-log dashboard arc keys on

Same as solar — `[detect].tenant_id` on solar / `[substation].
tenant_id` on substation. The dashboard's `walker.py:
_resolve_site_tenant_id` reads from either path depending on the
site's modality. PS1-bootstrapped substation sites without a
`[substation]` block are invisible to fleet-compliance queries
— exactly the same gap that drove the solar arc, closed here for
substation.

## Load-bearing decisions — resolved 2026-06-07 via AskUserQuestion

All three locked before any code per [[feedback-ask-before-code]].

1. **Q1 surface = separate `tnv.wizard substation` subcommand.**
   `tnv.wizard site` stays solar-locked from #118; substation
   gets its own subcommand. Matches the per-vertical orchestrator
   pattern (`tnv.detect` for solar; `tnv.substation` for
   substation). Shared helpers live in
   `tnv/wizard/_common.py` (the `[site]` / `[customer]` /
   `[flight]` collectors + the `derive_short_id` / `derive_
   location_id` / `_slugify` from `site_defaults.py` — already
   solar-agnostic). The substation wizard's prompts surface
   substation-specific defaults inline without runtime dispatch
   overhead.

2. **Q2 NERC CIP source = always ask; surface customer.toml
   default in brackets.** Wizard always prompts the per-mission
   NERC CIP classification. If `customer.toml` carries a new
   `[substation_defaults].nerc_cip_default` field (NEW in this
   arc; see PR α below), surface it as the bracketed prompt
   default for one-keystroke confirmation. Preserves the
   "never silently classify" intent the example fixture's comment
   demands; lets utility operators with a fleet-wide convention
   confirm with Enter. Catches the case where a utility's
   standard is BCSI but the operator is filming a public-facing
   bay.

3. **Q3 substation defaults = single canonical for v1.** Wizard
   prompts each mission with a single canonical default per field
   (138 kV voltage_level; 65% load_percent; 25°C air_temp_c;
   50% rh_percent; 1013 hPa pressure; 2.0 m/s wind_avg; etc.).
   Customer-profile extension (a new `[substation_defaults]`
   block on `customer.toml` carrying typical voltage / bay
   numbering / camera model) deferred until operator feedback
   justifies it. Mirrors the solar arc's "ship the wedge; extend
   later" posture.

## Proposed phased plan (2 PRs)

### PR α — `python -m tnv.wizard substation` interactive wizard ✅ SHIPPED (PR #121, 2026-06-07)

~500-650 LOC + tests as scoped; **as-shipped: 7 files, +2048 / -73
LOC, +30 new tests**. Clean first-try CI green on every shard. Two
PR-α-specific decisions confirmed via AskUserQuestion before code:
**Q1 NERC CIP safety-prompt verbosity = two-stage prompt** with
strict-no-default typed confirmation (via the new
`ask_exact()` helper); **Q2 modality default = always ask with
thermal_radiometric as the prompt default**.

**The wedge** is in. Full v1 wizard for substation site bootstrap.
Coexist posture preserved — `bin/tnv-new-site.ps1` stays untouched
(its deprecation banner from solar PR β covers substation
operators too).

- New `tnv/wizard/substation.py` (~350-450 LOC). `SubstationAnswers`
  frozen dataclass with the ~25 required fields broken into
  five sub-groups (site/customer/flight/substation/per-modality)
  to keep field-list maintenance manageable. Pure
  `_project_to_toml(answers, cascade) -> dict` for unit-test
  coverage without stdin replay; `run_wizard` orchestrates the
  cascade + question loop + the confirm-before-write step.
- New `tnv/wizard/substation_defaults.py` (~80-120 LOC). Single
  canonical defaults per field per Q3; the `_NERC_CIP_PROMPT_TEXT`
  + `_NERC_CIP_VALIDATION` helpers covering the four-value
  enum + the safety-prompt narrative ("DO NOT FLIP TO 'public'
  WITHOUT...") — load-bearing for safety; matches the example
  fixture's comment shape.
- New `tnv/wizard/_common.py` (~50-80 LOC). Extracted from
  `site.py` + `site_defaults.py` per Q1: `derive_short_id` /
  `derive_location_id` / `_slugify` / `_ask_string` / `_ask_float`
  / `_ask_choice` + the customer-cascade resolution. Solar
  wizard's existing imports update to point at `_common.py`;
  drift-guards stay green.
- `tnv/wizard/cli.py` edit (~50 LOC). Add `substation` subcommand
  alongside `preflight` + `site`. CLI args: `--customer-slug` /
  `--customer-name` (cascade) + `--site-name` (bay/substation
  name) + `--bay-id` + `--voltage-level-kv` + `--modality
  {thermal_radiometric,uv_corona,visual_rgb}` (default
  thermal_radiometric per Q3 intent) + `--flight-date` +
  `--legacy-fixture`.
- Question flow: `[site]` (name confirm, location, CRS;
  capacity_mw forced to 0) → `[customer]` cascade summary
  (read-only) → `[flight]` (date, pilot, pilot_credential,
  aircraft; no altitude/GSD/overlap) → `[substation]`
  (voltage_level_kv, bay_id, modality, **NERC CIP classification
  with safety prompt + customer.toml default in brackets**) →
  `[substation.ambient]` (6 environmental fields) →
  `[substation.load_context]` (5 SCADA fields) →
  `[substation.calibration]` (4 base + 2 thermal-only) →
  `[substation.<modality>]` (per-modality paths) → confirm-
  before-write.
- **`[substation_defaults]` extension to `customer.toml`** (NEW;
  optional). Read-only cascade target: `nerc_cip_default` (str
  ∈ `{BCSI, CEII, public, unknown}`; default `unknown`). The
  wizard surfaces this value as the bracketed prompt default for
  the NERC CIP question per Q2. Empty / missing → wizard
  defaults to `unknown` and surfaces the full safety prompt.
- Audit-event extension: `operator.wizard_completed` event #37
  gains `wizard_kind="substation"` — same reserved-string list
  as `"site"` from the solar arc; no `KNOWN_EVENT_TYPES` update
  + no `test_invariants` narrative update needed. The audit
  emit's `domain` field is `"substation"` (not solar's
  `"solar"`).
- Tests: ~30-35 in `tests/test_wizard_substation.py`. Unit tests
  for the question → TOML projection (every field; both
  thermal_radiometric and uv_corona / visual_rgb sub-table
  shapes); stdin-driven E2E with `io.StringIO`-fed input + a
  customer-profile fixture with + without
  `[substation_defaults]`; `nerc_cip_classification` validation
  (all four values + invalid string rejection); short_id
  collision (same posture as solar's Q1 = refuse + suggest);
  confirm-decline path; audit-event emit verification with
  `wizard_kind="substation"`; legacy-fixture path (substation
  legacy fixtures exist too — `sites/example-substation-2026-05-22/`
  is one).

### PR β — operator docs page + PS1 / customer-onboarding doc update ✅ SHIPPED (PR #122, 2026-06-07)

~30-50 LOC docs + ~5 tests as scoped; **as-shipped: 4 files,
+655 / -6 LOC, +20 drift-guards + 474-line operator walkthrough**.
Clean first-try CI green on every shard. One PR-β-specific
decision confirmed via AskUserQuestion before code: **Q1
walkthrough page length = single unified page** (operators
reading the substation walkthrough want the NERC CIP context
inline; splitting would demote a load-bearing safety section
to a cross-reference).

**The cleanup layer** is in. Closes the docs loop for substation
operators.

- `docs/operator/substation-bootstrap.md` (NEW) — operator-facing
  walkthrough modeled on `docs/operator/site-bootstrap.md`
  (the solar PR β shipped this pattern). Sections: Quick start,
  Customer profile cascade (+ the new `[substation_defaults]`
  block reference), Modality dispatch table, Question flow,
  NERC CIP classification explanation (load-bearing safety
  section, longer than solar's analogues), `short_id` collision
  posture, Example transcript, Audit-event emit (`wizard_kind=
  substation`), Migrating from PS1, Troubleshooting.
- `bin/tnv-new-site.ps1` deprecation banner from solar PR β
  already covers substation operators ("Use `python -m
  tnv.wizard site` instead..."). PR β extends the banner text
  to mention `python -m tnv.wizard substation` for substation
  operators specifically.
- `docs/customer-onboarding-process.md` Phase 4.1 — extend the
  rewrite from solar PR β with a substation-flow callout
  pointing at `python -m tnv.wizard substation` + the
  substation walkthrough page.
- `customers/_template/customer.toml` schema docstring — note
  the new optional `[substation_defaults]` block per Q2 +
  Q3-deferral.
- Tests: ~5 in `tests/test_substation_bootstrap_docs.py` —
  drift-guard that the new operator docs page exists + carries
  the `python -m tnv.wizard substation` command string + lists
  the four NERC CIP classifications + the three modalities.

## Open scope questions — decide before each PR lands

For PR α:

1. **NERC CIP safety-prompt verbosity**: the example fixture's
   comment is ~6 lines long including the all-caps "DO NOT FLIP
   TO 'public' WITHOUT CONFIRMING THE BAY IS NOT A BES CYBER
   ASSET" warning. Should the wizard's NERC CIP prompt show:
   - **(a)** Full verbatim text (most explicit; ~6 lines of
     prompt text).
   - **(b)** Abbreviated 2-line "BCSI/CEII block delivery;
     public only after BES check; default unknown" + a
     `--show-nerc-help` flag for the full text.
   - **(c)** Two-stage prompt: first ask the modality + bay
     details; then a separate confirmation step that shows
     the full text + requires the operator to type the four-
     letter classification (e.g. `public` not just `p`).
   Recommend **(c)** — friction at the safety-gate is the
   right tradeoff for "never silently classify"; matches the
   solar arc's confirm-before-write pattern but applied
   specifically to the highest-stakes field.

For PR α:

2. **Modality default**: `thermal_radiometric` is the only
   production-shippable modality today; `uv_corona` + `visual_rgb`
   are scaffolded. Should the wizard:
   - **(a)** Default to thermal_radiometric without asking; offer
     `--modality <uv_corona|visual_rgb>` for operators who need
     it.
   - **(b)** Always ask, with thermal_radiometric as the prompt
     default.
   Recommend **(b)** — operator might bootstrap a UV corona
   sortie + a thermal sortie back-to-back; asking each time
   surfaces the dispatch without adding meaningful friction.

For PR β:

3. **Substation walkthrough page length**: solar's `docs/operator/
   site-bootstrap.md` is 324 lines. Substation's analogue is
   richer (NERC CIP + per-modality + load_context); a faithful
   walkthrough is likely ~400-450 lines. Acceptable, or should
   PR β split the NERC CIP explanation into a separate compliance
   page? Recommend keeping it together — operators reading the
   substation walkthrough want NERC CIP context inline; the
   compliance section is the load-bearing safety surface.

## Recommended starting move

**PR α** is the right starting move because it (a) commits zero
PS1 changes (coexist posture inherited from solar PR β), (b)
ships the full v1 wizard which the docs update in PR β
references, and (c) is the larger implementation (~500-650 LOC +
~30-35 tests) so it benefits from landing first with the full
question-flow validation. PR β is mechanical once PR α has
shipped — the deprecation-banner extension + docs page + Phase
4.1 update are all small + isolated.

All three arc-level load-bearing decisions are resolved in this
memo; the three PR-α-specific open questions are all "lean toward
the recommendation" tier — surface via AskUserQuestion at PR α
start if you want them locked.

**Concrete shape for PR α**:

- Branch: `feat/terranova-wizard-substation-bootstrap`.
- File layout: `tnv/wizard/substation.py` (~350-450 LOC) +
  `tnv/wizard/substation_defaults.py` (~80-120 LOC) +
  `tnv/wizard/_common.py` (~50-80 LOC, extracted from
  `site_defaults.py`); `tnv/wizard/cli.py` edit (~50 LOC) wiring
  the subcommand.
- Tests: 30-35 in `tests/test_wizard_substation.py`.
- PR body: reference this memo + the audit-dashboard
  `[substation].tenant_id` correctness gap as the load-bearing
  driver; call out that PR β closes the docs loop.

## Total estimated effort

2 PRs × 1-2 sessions each = **~2-3 focused sessions**. PR α is
heavier than the solar arc's PR α (~500-650 LOC vs ~400-500)
because the question flow is materially longer; PR β is roughly
the same shape as solar's PR β (~30-50 LOC docs + ~5 tests).
Smaller than the audit-log dashboard arc (5 PRs over a single
session); comparable to the solar site-bootstrap arc when scaled
for substation's richer schema.

## Related work / references

- **PR #117 + #118 + #119 (solar site-bootstrap arc)** —
  established the wizard pattern + the `[detect]` correctness
  gap framing + the coexist+deprecate posture this arc inherits.
  `docs/scoping/operator-wizard-site-arc-2026-06-07.md` for the
  load-bearing decisions + `docs/operator/site-bootstrap.md` for
  the operator-docs page shape.
- **PR #106 + #107 + #110 (preflight wizard arc)** — established
  the question-flow + stdlib-only + confirm-before-write pattern
  the substation wizard reuses.
- **PR #112-#116 (audit-log dashboard arc)** — the
  `[substation].tenant_id` gate that the bootstrap wizard now
  fills at site-creation time rather than leaving as a post-
  bootstrap hand-edit. Same correctness gap as solar's
  `[detect].tenant_id`.
- **`tnv/substation.py`** — the substation orchestrator the
  wizard's TOML projection has to match exactly. Key surfaces:
  `_VALID_NERC_CIP_CLASSIFICATIONS` (line 63), `_VALID_MODALITIES`
  (line 68), `_require_substation_cfg` (line 120-200).
- **`sites/example-substation-2026-05-22/site.toml`** — the
  canonical reference for the substation schema; the wizard's
  output should diff-clean against this fixture (modulo the
  per-mission values).
- **`customers/_template/customer.toml`** — the 116-line customer
  profile schema; PR α adds an optional `[substation_defaults]`
  block per Q2.
- **ADR-0025 (strategic-focus pivot)** — solar + substation
  in-focus; substation is in-scope. Methane + agriculture
  bootstrap wizards are explicitly out of scope per the
  stewardship-mode posture.
- **NERC CIP-011-3 + 18 CFR § 388.113** — the compliance
  frameworks that drive the BCSI / CEII classification +
  delivery-gate posture. The wizard's safety prompt mirrors the
  fixture comment + the platform's existing publishability gate.
- **[[feedback-ask-before-code]]** — all three load-bearing
  decisions resolved via AskUserQuestion before any code.
- **[[feedback-small-bite-prs]]** — 2 PRs at ~30-50 (docs) /
  ~500-650 (code) LOC each. PR α exceeds the "~300-450 LOC sweet
  spot" by a bit but the question flow is irreducible; the test
  suite scales with the field count. PR β is well inside.
