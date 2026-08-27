# Stewardship-mode enforcement arc — scoping memo

**Status:** ✅ ARC COMPLETE (2026-06-09). PR #130 (memo) + PR
#132 (α: runtime emit + pytest marker + wizard NAICS callout)
+ PR #133 (β: operator docs landing page + cross-links) all
shipped. The strategic-focus posture from ADR-0025 is now
enforced at every layer a future agent / platform owner would
touch when contemplating new methane / agriculture work
(strategic → code-runtime → test-time → customer-onboarding →
operator-docs → model-cards). All four arc-level + three PR-α-
specific + one PR-β-specific load-bearing decisions resolved
2026-06-08 / 06-09 via AskUserQuestion before any code:
**Q1 runtime posture = audit-log emit only** (info-severity
`pipeline.stewardship_mode_run` event per stewardship pipeline
run; existing operators see no behavior change; dashboard can
spot fleet usage with the `--event-type` filter from the
audit-dashboard arc — matches ADR-0025's "preserves
stewardship-grade behavior" intent);
**Q2 test posture = new `@pytest.mark.stewardship` marker**
(custom pytest marker + drift-guard test that fails if new
methane / agriculture test files are added without the marker;
existing tests stay untouched; forces new investment to
acknowledge stewardship via marker import);
**Q3 operator-docs posture = new `docs/operator/stewardship-mode.md`
landing page + cross-links** (single discoverable page;
cross-links from `how-to-run.md` + the wizard-family rollup);
**Q4 customer-wizard posture = inline NAICS-detection info
callout** (recognise common O&G + agriculture NAICS codes,
surface a one-line info callout at the NAICS prompt — doesn't
block, doesn't change customer.toml output).
**Date:** 2026-06-08 (memo).
**Driver:** The 2026-06-08 look-around survey at PR #128's
close flagged a gap between [[feedback-update-memo-reflex]] +
ADR-0025 (2026-06-21 strategic-focus pivot) and the actual
codebase. ADR-0025 declares methane + agriculture in stewardship
mode + carries the operational definition + each model card
gained a one-line stewardship annotation. **The platform-
engineering layer has no enforcement** — `tnv/methane.py`
(666 LOC) + `tnv/agriculture.py` (886 LOC) run with no
stewardship-aware signals; tests can be added freely; operator
docs don't mention stewardship mode; the new `tnv.wizard
customer` (#124) accepts any NAICS code without flagging O&G
or agriculture as stewarded. The memory record says "Any work
touching methane / agriculture should explicitly opt into
stewardship-mode scope or be deferred" — this arc makes that
intent enforceable at code / test / docs layers without
removing existing functionality.

## Honest scope statement — read first

**Small-to-medium arc, 2 PRs / ~2 focused sessions.** Comparable
in scope to the audit-dashboard arc's PR β (a single new module
+ a new pytest marker + a single docs page); lighter than any
of the wizard arcs because no interactive surface ships.

The **load-bearing structural choice** is that stewardship
enforcement is **additive, not restrictive**. ADR-0025 §"Does
NOT mean stewarded domains are unsupported" explicitly says
existing operators get normal-grade behavior. The runtime
emit (Q1) + the pytest marker (Q2) + the docs landing page
(Q3) + the NAICS callout (Q4) all add visibility without
blocking any existing operation. A methane customer running
`python -m tnv.methane sites/<id>` today gets exactly the same
detection output; the platform-side audit log gains one extra
event for the platform-owner's future supersession decision.

**Out of scope for this arc**: any actual reactivation work
(supersession ADR; new framework/selection ADRs for stewarded
domains; new trainers/adapters/eval pipelines for stewarded
heads); model-card stewardship lines (already in place per
ADR-0025 §"Model card stewardship-status annotation"); cards
under `ml/cards/*` (already annotated 2026-06-21); the discipline-
architecture surface (audit doc / INDEX / scorecards — cross-
domain, unchanged); any per-tenant Cand 6 DPA flow.

## Investigation findings (2026-06-08)

### What ADR-0025 establishes

ADR-0025 (`docs/adr/ADR-0025-platform-focus-solar-substation.md`,
226 lines, accepted 2026-06-21) is a strategic-focus ADR — the
only platform-wide prioritization ADR among ADR-0001 through
ADR-0025. Key operational definitions:

- **Solar + substation are IN FOCUS** — active investment;
  reviewer-agent priority; reallocated-capacity targets named
  (DJI MSDK/PSDK, NERC CIP playbook, per-tenant DPA flows,
  geo-pipeline, customer review UI).
- **Methane + agriculture are STEWARDSHIP MODE** — no new
  Stage 1/2 selection ADRs; no new trainers/adapters/eval
  pipelines; no autonomous research; **existing heads stay
  at current registry stages**; discipline artifacts remain
  shared platform-wide.
- **Reactivation path**: single supersession ADR cites
  ADR-0025 + documents the strategic reason + explicitly marks
  it superseded.

The ADR explicitly says it "Does NOT change any code." This
arc closes the gap between the strategic decision + the
platform-engineering layer.

### What's already in place (governance / docs layer)

| Surface | State |
|---|---|
| `docs/adr/ADR-0025-platform-focus-solar-substation.md` | Authoritative; 2026-06-21 |
| Each methane model card (3 cards under `ml/cards/oil_gas/methane/`) | Carries `## Stewardship status (2026-06-21)` annotation cross-linking ADR-0025 |
| Each agriculture model card (3 cards under `ml/cards/agriculture/`) | Same annotation |
| `tnv/flight_ops.py` header | Cites ADR-0025 §"Forward work" for the in-focus reallocation |
| Project memory (`memory/MEMORY.md`) | Reminds future Claude sessions to flag ADR-0025 when methane/agriculture work surfaces |

### What's NOT in place (platform-engineering layer — the gap)

1. **No runtime signal.** `tnv.methane.run()` + `tnv.agriculture.run()`
   emit standard `pipeline.run_started` + `pipeline.run_completed`
   events. An operator running a stewardship pipeline produces
   audit-log output indistinguishable from a solar / substation
   run.
2. **No test-time signal.** Tests under
   `tests/test_methane*.py` + `tests/test_agriculture*.py` (sized
   roughly comparable to the solar/substation suites) accept new
   additions freely. A future agent writing
   `tests/test_methane_new_feature.py` produces no review-time
   signal that the new investment violates ADR-0025.
3. **No operator-facing visibility.** `docs/operator/how-to-run.md`
   walks through the four-domain pipeline launch without mentioning
   stewardship mode. The wizard-family rollup (`docs/operator/
   wizard-family.md`, #126) is silent. A new operator onboarding
   a methane customer wouldn't know the platform is in stewardship
   for their modality.
4. **No customer-wizard signal.** `python -m tnv.wizard customer`
   (#124) accepts NAICS code 221114 as the default (Solar Electric
   Power Generation) but takes any operator-typed value without
   flagging it. An operator typing `211120` (Crude Petroleum
   Extraction) or `111110` (Soybean Farming) gets the same
   wizard run as a solar customer.

### What `_VALID_DOMAINS` covers today

`tnv/audit_log.py:434-436` carries:

```python
_VALID_DOMAINS: frozenset[str] = frozenset(
    {"methane", "solar", "substation", "agriculture", "frontend", "platform"}
)
```

Stewardship pipelines emit `domain="methane"` or `"agriculture"`.
The audit-log dashboard's tenant-isolation gate keys on
`tenant_id`; the `domain` filter is operator-supplied. No
existing query auto-distinguishes stewardship runs from
in-focus runs.

## Load-bearing decisions — resolved 2026-06-08 via AskUserQuestion

All four locked before any code per [[feedback-ask-before-code]].

1. **Q1 runtime posture = audit-log emit only.** Each
   stewardship pipeline run emits one info-severity
   `pipeline.stewardship_mode_run` event at run start (event
   #38 of `KNOWN_EVENT_TYPES`; new entry; drift-guard required
   in `test_invariants.py`). Existing operators see no behavior
   change — no stderr warning, no error, no flag. The
   audit-log dashboard can spot fleet usage with
   `--event-type pipeline.stewardship_mode_run` to inform
   future supersession decisions per the existing arc's
   `details.wizard_kind` pattern from PR γ (#115).

2. **Q2 test posture = new `@pytest.mark.stewardship` marker.**
   Custom pytest marker registered in `pyproject.toml` (or
   `conftest.py` `pytest_configure` hook). Drift-guard test
   in `tests/test_stewardship_marker_discipline.py` fails if
   any `tests/test_methane*.py` or `tests/test_agriculture*.py`
   file lands without the marker. **Existing tests are
   grandfathered** by an `_EXISTING_STEWARDSHIP_TEST_FILES`
   allowlist computed at memo-write time; new files have to
   add the marker explicitly. Forces a code-review-time
   acknowledgment that the new investment violates ADR-0025;
   doesn't fail CI on existing test runs.

3. **Q3 operator-docs posture = new `docs/operator/stewardship-mode.md`
   landing page + cross-links.** Single discoverable page
   modelled on `docs/operator/audit-dashboard.md`'s shape.
   Sections: What stewardship mode means (one-paragraph
   plain-English summary citing ADR-0025); affected pipelines
   (`tnv.methane` + `tnv.agriculture`); existing-operator
   posture ("pipelines work; not actively advancing");
   reactivation path (supersession ADR template); how to
   audit-log query the fleet usage. Cross-links added from
   `docs/operator/how-to-run.md` (top-of-file banner) +
   `docs/operator/wizard-family.md` ("Related work" section).

4. **Q4 customer-wizard posture = inline NAICS-detection
   info callout.** `tnv/wizard/customer.py` (#124) gains a
   small NAICS-pattern check at the `naics` prompt. If the
   operator-typed value matches common O&G NAICS prefixes
   (`211`, `213`, etc.) or agriculture NAICS prefixes (`111`,
   `112`), the wizard surfaces a one-line info callout BELOW
   the prompt: "Note: methane / agriculture inspection
   workflows are in stewardship mode per ADR-0025 — pipelines
   work but aren't actively advancing. See
   `docs/operator/stewardship-mode.md`." Doesn't block the
   run; doesn't change `customer.toml` output; doesn't loop
   the prompt.

## Proposed phased plan (2 PRs)

### PR α — Runtime audit emit + pytest marker + customer-wizard NAICS callout (~250-300 LOC + tests)

**The enforcement layer.** Three small surfaces ship together
because none of them is independently shippable cleanly (the
pytest marker discipline-test references the emit event type;
the customer-wizard callout references the operator docs that
PR β creates).

- New `tnv/_stewardship.py` (~50-80 LOC). Small helper module:
  `STEWARDSHIP_DOMAINS = frozenset({"methane", "agriculture"})`;
  `STEWARDSHIP_NAICS_PREFIXES = frozenset({"111", "112", "211",
  "213"})`; `is_stewardship_domain(domain: str) -> bool`;
  `is_stewardship_naics(code: str) -> bool`;
  `emit_stewardship_mode_run(...)` thin wrapper around
  `tnv.audit_log.emit` that the methane + agriculture
  orchestrators call at run start. Pure-function; no IO
  outside the audit emit.
- `tnv.methane.run()` + `tnv.agriculture.run()` gain a single
  call to `emit_stewardship_mode_run` immediately after the
  existing `pipeline.run_started` emit. Best-effort wrap
  (matches the PR #108 solar emit pattern); failure doesn't
  abort the pipeline.
- `tnv/audit_log.py:KNOWN_EVENT_TYPES` gains
  `"pipeline.stewardship_mode_run"` (event #38). Drift-guard
  in `tests/test_invariants.py` updated with the narrative
  section + the `expected` frozenset update.
- `conftest.py` (root or `tests/conftest.py`)
  `pytest_configure` registers the `stewardship` marker.
  Drift-guard test at
  `tests/test_stewardship_marker_discipline.py` walks
  `tests/test_methane*.py` + `tests/test_agriculture*.py`,
  fails if any new file lacks the marker. Existing files
  are grandfathered via an `_EXISTING_STEWARDSHIP_TEST_FILES`
  allowlist captured at this PR's commit.
- `tnv/wizard/customer.py` `_collect_answers` extended at the
  `naics` prompt. If the operator-typed value matches
  `is_stewardship_naics`, a single info line prints below
  the prompt with the docs cross-reference. No prompt loop,
  no block, no `customer.toml` impact. New helper:
  `_stewardship_naics_callout(naics: str)` in
  `tnv/wizard/customer.py` (kept module-local; pure).
- Tests: ~20-25 in `tests/test_stewardship.py` (new module)
  + 3-5 in `tests/test_wizard_customer.py` (NAICS callout
  matrix). Coverage: domain classifier (positive + negative
  matrix); NAICS classifier (positive + negative matrix);
  emit fires on stewardship pipelines + doesn't fire on
  solar/substation; pytest-marker drift-guard (existing
  files allowlist round-trip; new file simulated via
  tmp_path); audit-event payload shape; wizard NAICS callout
  fires on stewardship codes + stays silent on others.

### PR β — Operator-docs page + cross-links (~30-50 LOC docs + ~5 tests)

**The visibility layer.** Closes the docs loop matching the
solar/substation/customer PR β pattern.

- `docs/operator/stewardship-mode.md` (NEW). Sections: Quick
  summary (what stewardship mode is + cites ADR-0025);
  Affected pipelines (`tnv.methane`, `tnv.agriculture`);
  What existing operators experience ("pipelines work
  unchanged"); What changes for new investment (the four
  ADR-0025 "No new..." rules); Reactivation path (supersession
  ADR; cross-reference to the ADR's reactivation template);
  Audit-trail visibility (the `pipeline.stewardship_mode_run`
  event from PR α + an audit-dashboard query example);
  Cross-references (ADR-0025 + the model-card stewardship
  lines).
- `docs/operator/how-to-run.md` top-of-file gains a one-line
  callout: "**Stewardship-mode notice**: methane + agriculture
  pipelines are in stewardship mode per ADR-0025. See
  [`docs/operator/stewardship-mode.md`](../operator/stewardship-mode.md)."
- `docs/operator/wizard-family.md` "Related work" section
  gains a cross-reference to the new page.
- Tests: ~5 in
  `tests/test_stewardship_mode_docs.py` — drift-guard that
  the new page exists, carries the canonical event name,
  cites ADR-0025, lists both stewardship domains, links
  back from `how-to-run.md` + `wizard-family.md`.

## Open scope questions — decide before each PR lands

For PR α:

1. **Emit cardinality**: per pipeline run vs per pipeline
   process invocation? Recommend per-run (matches the existing
   `pipeline.run_started` cardinality). A single `python -m
   tnv.methane <site_dir>` invocation produces one emit; if
   the same operator runs five sites in sequence, five emits
   fire. Surfaces fleet-use volume cleanly to the audit-log
   dashboard.

2. **Allowlist freezing strategy for the pytest marker drift-
   guard**: snapshot the existing test file list at the PR α
   commit + bake into the drift-guard module? Or compute
   dynamically from the working tree? Recommend snapshot —
   forces a deliberate marker-add when a stewardship test
   file is renamed; CI-deterministic.

3. **NAICS classifier scope**: prefix match (recommended;
   `naics.startswith(prefix)`) vs exact-code match against
   a list of ~12 specific codes? Prefix is conservative
   (catches every sub-code under the prefix); operators
   typing a non-stewardship sub-code under `213`
   (Support Activities for Mining) would still see the
   callout. Tradeoff: false positives vs maintenance burden.
   Recommend prefix.

For PR β:

4. **`how-to-run.md` callout placement**: top-of-file banner
   (recommended; first thing operators see) vs inside the
   per-domain pipeline section (more contextual, less
   visible). Recommend top-of-file matching the audit-
   dashboard page's surface placement.

## Recommended starting move

**PR α** is the right starting move because it (a) commits
the runtime event + pytest marker + wizard callout together
(all three are entangled via the new `_stewardship.py` helper
module + the marker discipline test referencing the event
type), and (b) lands the cite-able event + helpers that PR β's
docs page references concretely. PR β is mechanical once PR α
has shipped — the docs page + cross-links + 5 drift-guards.

All four arc-level load-bearing decisions are resolved in this
memo; the three PR-α-specific open questions + one PR-β-specific
question are all "lean toward the recommendation" tier —
surface via AskUserQuestion at PR α / β start if you want them
locked.

**Concrete shape for PR α**:

- Branch: `feat/terranova-stewardship-mode-enforcement`.
- File layout: `tnv/_stewardship.py` (~50-80 LOC) + edits to
  `tnv/methane.py` + `tnv/agriculture.py` (1-line emit each) +
  `tnv/audit_log.py` (event registration) +
  `tnv/wizard/customer.py` (NAICS callout) +
  `tests/test_stewardship.py` (~20-25 tests) + edits to
  `tests/test_invariants.py` (narrative + frozenset) +
  `tests/test_wizard_customer.py` (NAICS callout matrix).
- Tests: 25-30 in total.
- PR body: reference this memo + the audit-trail gap as the
  load-bearing driver; call out that PR β closes the docs
  loop.

## As shipped (2026-06-09)

### PR #132 — α (runtime emit + pytest marker + wizard NAICS callout)

Shipped 2026-06-08; 4 CI shards green (operator shard rerun
once for the documented intermittent Qt resource-leak crash;
clean second run). All three PR-α-specific open scope questions
resolved via AskUserQuestion before code (per-run cardinality;
snapshot allowlist; prefix-match NAICS).

Concrete deltas vs. memo:

- **Event number is #39, not #38** as the memo originally
  scoped. The audit-dashboard arc claimed #38
  (`audit_dashboard.query_run`); the off-by-one was caught
  during PR α's investigation.
- Final LOC: 978 insertions across 10 files (vs. the
  ~250-300 LOC estimate; the larger surface is the test count,
  not the production code — `tnv/_stewardship.py` itself is
  ~140 LOC).
- **63 new tests** (54 in `tests/test_stewardship.py`, 4 in
  `tests/test_stewardship_marker_discipline.py`, 5 NAICS
  callout matrix in `tests/test_wizard_customer.py`); larger
  than the ~25-30 memo estimate but covering more invariants
  (constants subsetness against `_VALID_DOMAINS`,
  short-circuit semantics across every non-stewardship
  domain, detail-merge edge cases, cross-reference
  invariants).

### PR #133 — β (operator docs landing page + cross-links)

Shipped 2026-06-09; 4 CI shards green first-try. Q4 resolved
via AskUserQuestion before code (top-of-file banner placement).

Concrete deltas vs. memo:

- Landing page is ~240 lines (vs. the ~30-50 LOC estimate;
  the memo underestimated because the page picked up the
  4-query audit-dashboard usage section + the four "No new..."
  rules table + the reactivation-path how-to).
- **8 drift-guards** (vs. the ~5 memo estimate) — separate
  guards for the NAICS prefix table, the pytest-marker
  reference, the reactivation-path discussion, and the
  back-link presence in `how-to-run.md`'s top-50 lines (Q4
  enforcement).

### Enforcement surface (all six layers)

| Layer | Surface | Shipped at |
|---|---|---|
| Strategic | ADR-0025 | 2026-06-21 (pre-arc) |
| Code-runtime | `pipeline.stewardship_mode_run` event #39 + `tnv/_stewardship.py` | PR #132 |
| Test-time | `@pytest.mark.stewardship` + drift-guard | PR #132 |
| Customer-onboarding | NAICS-prefix info callout in `tnv.wizard customer` | PR #132 |
| Operator docs | `docs/operator/stewardship-mode.md` + cross-links | PR #133 |
| Model cards | "Stewardship status (2026-06-21)" annotations | 2026-06-21 (pre-arc) |

## Total estimated effort

2 PRs × 1 session each = **~2 focused sessions**. PR α at
~250-300 LOC is inside [[feedback-small-bite-prs]]'s sweet
spot; PR β well inside. Smaller than every prior arc shipped
this session — the platform-engineering surface is the small
gap, not a new feature.

**Actual:** 2 sessions, matching the estimate. PR α landed
2026-06-08 (one CI rerun on operator-shard Qt flake); PR β
landed 2026-06-09 first-try.

## Related work / references

- **ADR-0025** (`docs/adr/ADR-0025-platform-focus-solar-substation.md`,
  2026-06-21) — the strategic-focus ADR this arc enforces.
  Cite explicitly in both PR bodies + the new operator docs
  page.
- **Model card stewardship lines** (`ml/cards/oil_gas/methane/
  *.md` + `ml/cards/agriculture/*.md`) — the ML-layer
  equivalent of this arc; carries the same posture for model
  registries. This arc complements rather than overlaps.
- **`tnv/methane.py` + `tnv/agriculture.py`** — the runtime
  orchestrators PR α extends with the single emit call.
- **`tnv/audit_log.py:KNOWN_EVENT_TYPES`** — PR α adds the
  new `pipeline.stewardship_mode_run` event (#38).
- **`tnv/wizard/customer.py`** (#124) — PR α extends the
  `naics` prompt with the stewardship NAICS callout.
- **`docs/operator/how-to-run.md`** + **`docs/operator/
  wizard-family.md`** — PR β adds cross-links to the new
  stewardship-mode page.
- **Audit-dashboard PR γ (#115)** — the
  `--details.<dotted-path> <value>` filter PR β's docs page
  uses for the `pipeline.stewardship_mode_run` query example.
- **[[feedback-ask-before-code]]** — all four load-bearing
  decisions resolved before code.
- **[[feedback-small-bite-prs]]** — both PRs inside the
  sweet spot; the arc is the smallest in this session's
  cluster.
- **Project memory (`MEMORY.md`)**: this arc closes the gap
  the strategic-posture note flagged — "Any work touching
  methane / agriculture should explicitly opt into
  stewardship-mode scope or be deferred."
