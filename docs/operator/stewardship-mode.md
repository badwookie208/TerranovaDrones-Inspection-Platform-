# Stewardship mode

**Strategic posture for methane + agriculture inspection
workflows on the Terranova platform.**

Per [ADR-0025](../adr/ADR-0025-platform-focus-solar-substation.md)
(2026-06-21 strategic-focus pivot), the platform's two stewarded
modalities are **methane** and **agriculture**. Solar +
substation are the **in-focus** modalities receiving new
investment.

This page documents what stewardship mode means in practice —
for operators who already run stewarded pipelines, for sales
conversations about new customers in stewarded industries, and
for engineers contemplating new feature work in stewarded
domains.

---

## Quick summary

Stewardship mode means **the platform preserves what works
without adding new investment**:

- ✅ `tnv.methane` + `tnv.agriculture` pipelines **run unchanged**.
- ✅ Existing operators continue receiving stewardship-grade
  detection output, deliverables, and audit-trail behavior.
- ✅ Discipline artifacts (calibration ADRs, deliverable schemas,
  audit-log emission, tenant isolation, masking + retention)
  remain shared platform-wide.
- ⛔ No new Stage 1/2 selection ADRs in stewarded domains.
- ⛔ No new trainers, adapters, or eval pipelines for stewarded
  heads.
- ⛔ No new platform-engineering features that target the
  stewarded surface specifically.
- 🔁 **Reactivation requires a single supersession ADR** that
  cites ADR-0025 + documents the strategic reason.

The phrase "stewardship-grade behavior" is load-bearing:
existing customers should not be able to tell their modality is
stewarded from the platform's runtime behavior. The audit-trail
emit (below) is the only operational signal.

---

## Affected pipelines

| Module | Operator entry point | Stewarded since |
|---|---|---|
| `tnv.methane` | **New Inspection → Process** in the operator GUI (vertical = methane); CLI fallback `tnv methane <site_dir>` | 2026-06-21 (ADR-0025) |
| `tnv.agriculture` | **New Inspection → Process** in the operator GUI (vertical = agriculture); CLI fallback `tnv agriculture <site_dir>` | 2026-06-21 (ADR-0025) |

Both orchestrators emit one info-severity
`pipeline.stewardship_mode_run` audit event at run start (see
[Audit-trail visibility](#audit-trail-visibility) below). They
otherwise behave identically to the in-focus solar + substation
pipelines.

The model cards under
[`ml/cards/oil_gas/methane/`](../../ml/cards/oil_gas/methane/)
and [`ml/cards/agriculture/`](../../ml/cards/agriculture/) each
carry a "Stewardship status (2026-06-21)" annotation linking
back to ADR-0025.

---

## What existing operators experience

**No behavior change.** Running a methane or agriculture
inspection is identical to running a solar or substation
inspection:

- Same CLI ergonomics + `site.toml` schema.
- Same publishability gates + IEC validity checks.
- Same deliverable bundle shape under
  `<site_dir>/deliverable/`.
- Same audit-log retention + tenant-isolation guarantees.
- Same wizard-family scaffolders (`tnv wizard customer`,
  `tnv wizard site`) — though new customer onboarding for
  stewarded NAICS codes surfaces an info callout (see
  [Customer onboarding](#customer-onboarding) below).

The only runtime difference is one extra audit event per run
(see next section). Operators do not see it on stderr or in
the deliverable.

---

## What changes for new investment

The four "No new..." rules from ADR-0025, surfaced for
platform-engineering work:

| Surface | In stewarded domains |
|---|---|
| Stage 1/2 selection ADRs | Refused unless ADR-0025 is superseded first |
| Trainers / adapters / eval pipelines | Refused unless reactivated |
| Autonomous research / model promotions | Paused — existing heads stay at their current registry stages |
| Platform-engineering features targeting the stewarded surface | Refused unless reactivated |

Bug fixes + dependency bumps + audit-trail / compliance / safety
improvements **are still in scope** — anything that maintains
"stewardship-grade behavior" for existing operators is welcome.
The closed door is on *expanding* the surface (new features,
new heads, new selection cycles), not on *maintaining* it.

The pytest-marker discipline (next section) is the test-layer
enforcement of this rule.

---

## Pytest marker discipline

Tests touching the stewarded `tnv.methane` + `tnv.agriculture`
surfaces are covered by `@pytest.mark.stewardship`. The marker
itself is informational — it does **not** skip tests by default.
What it does is make new test investment in stewarded domains
visible at code-review time.

Drift-guard at
[`tests/test_stewardship_marker_discipline.py`](../../tests/test_stewardship_marker_discipline.py)
enforces:

1. Existing methane / agriculture test files (the
   `_EXISTING_STEWARDSHIP_TEST_FILES` allowlist captured at PR
   α's commit) are grandfathered — no marker required.
2. **New** test files matching `test_methane*.py` /
   `test_agriculture*.py` MUST apply
   `@pytest.mark.stewardship` (module-level
   `pytestmark = pytest.mark.stewardship` or per-test
   decoration).

If you add a new stewardship test file, the drift-guard tells
you what to do; the marker is the deliberate "I'm
acknowledging that this investment violates ADR-0025's letter,
and the maintenance-quality reason is X" signal at the PR.

---

## Customer onboarding

The customer-onboarding wizard
([`tnv wizard customer`](customer-onboarding.md)) recognises
common O&G + agriculture NAICS prefixes and surfaces a one-line
info callout at the `naics` prompt:

```
NAICS code (default 221114 Solar Electric Power Generation):
211120

  Note: methane / agriculture inspection workflows are in
  stewardship mode per ADR-0025 — pipelines work but aren't
  actively advancing. See docs/operator/stewardship-mode.md.
```

NAICS prefixes that trigger the callout:

| Prefix | Industry |
|---|---|
| `111` | Crop Production |
| `112` | Animal Production + Aquaculture |
| `211` | Oil + Gas Extraction |
| `213` | Support Activities for Mining (incl. O&G drilling) |

The callout is **informational only**: it doesn't block the
wizard, doesn't loop the prompt, doesn't change the
`customer.toml` output. Operators onboarding a legitimate
stewarded customer continue cleanly past it.

---

## Audit-trail visibility

The `pipeline.stewardship_mode_run` event (event #39 of
[`tnv.audit_log.KNOWN_EVENT_TYPES`](../../tnv/audit_log.py))
fires once per `tnv.methane.run()` / `tnv.agriculture.run()`
call, immediately after the existing `pipeline.run_started`
event.

Payload always carries:

- `adr_reference`: `"ADR-0025"`
- `stewardship_mode_since`: `"2026-06-21"`
- plus the per-domain detail dict (`sensor_type` for methane;
  `modality` + `data_classification` for agriculture).

### Query the fleet's stewardship usage

**In the operator GUI**: open the **Audit log** tab in the left
rail and filter by event type `pipeline.stewardship_mode_run`.
For cross-tenant rollups, toggle **Cross-tenant** mode (requires
an operator name); for nested filters on the event details (e.g.
`adr_reference = ADR-0025`), use the nested-details filter row.
See [`audit-dashboard.md`](audit-dashboard.md) for the full
filter reference.

The volume answer (how many stewardship runs the fleet recorded
in the trailing 90 days) is what informs future supersession
decisions — if a stewarded modality keeps seeing real fleet
usage, the case for reactivation strengthens.

<details>
<summary>Power-user CLI</summary>

```powershell
# Per-tenant fleet usage:
tnv audit-dashboard query `
    --tenant-id <slug> `
    --event-type pipeline.stewardship_mode_run

# Cross-tenant (requires operator + --cross-tenant; see audit-dashboard.md):
tnv audit-dashboard query `
    --cross-tenant `
    --operator <name> `
    --event-type pipeline.stewardship_mode_run

# Just methane:
tnv audit-dashboard query `
    --tenant-id <slug> `
    --event-type pipeline.stewardship_mode_run `
    --domain methane

# Filter on the canonical ADR cite in the payload:
tnv audit-dashboard query `
    --tenant-id <slug> `
    --event-type pipeline.stewardship_mode_run `
    --details.adr_reference ADR-0025
```

</details>

---

## Reactivation path

Stewardship is reversible. Reactivating a stewarded modality
takes a single ADR:

1. Author `docs/adr/ADR-XXXX-reactivate-<modality>.md`.
2. Cite ADR-0025 directly + mark it superseded.
3. Document the strategic reason (customer commitment, fleet
   usage volume from the audit-trail query above, regulatory
   change, etc.).
4. Document the investment plan (which heads, which selection
   cycles, which platform-engineering work).
5. Land the ADR before any new methane / agriculture code,
   model-card, or test investment ships.

The `@pytest.mark.stewardship` allowlist + the
`pipeline.stewardship_mode_run` audit event continue to fire
even after reactivation until the reactivation ADR explicitly
removes them — they're documentary, not gating.

The platform-engineering surface (audit emit + pytest marker +
wizard callout) becomes a no-op once the reactivation ADR
lands by removing the relevant domain from
`tnv._stewardship.STEWARDSHIP_DOMAINS` /
`STEWARDSHIP_NAICS_PREFIXES`.

---

## Cross-references

- [`ADR-0025`](../adr/ADR-0025-platform-focus-solar-substation.md)
  — the authoritative strategic-focus ADR. Read this first if
  you're contemplating new methane / agriculture work.
- [`tnv._stewardship`](../../tnv/_stewardship.py) — runtime
  helpers (`STEWARDSHIP_DOMAINS`, `STEWARDSHIP_NAICS_PREFIXES`,
  `emit_stewardship_mode_run`, etc.).
- [`tests/test_stewardship_marker_discipline.py`](../../tests/test_stewardship_marker_discipline.py)
  — pytest-marker drift-guard with the existing-files
  allowlist.
- [`docs/scoping/stewardship-mode-arc-2026-06-08.md`](../scoping/stewardship-mode-arc-2026-06-08.md)
  — the arc scoping memo that locks the four arc-level
  decisions.
- [`how-to-run.md`](how-to-run.md) — operator-facing pipeline
  launch guide; cross-linked back to this page in its top-of-
  file banner.
- [`daily-workflow.md`](daily-workflow.md) — end-to-end
  five-phase walkthrough; stewardship pipelines appear in
  Phase 4 with the ADR-0025 callout.
- [`wizard-family.md`](wizard-family.md) — wizard family
  rollup; cross-linked back to this page in its "Related work"
  section.
- [`audit-dashboard.md`](audit-dashboard.md) — the consumer
  CLI for the `pipeline.stewardship_mode_run` queries above.
- Methane model cards:
  [`ml/cards/oil_gas/methane/`](../../ml/cards/oil_gas/methane/)
  (each carries the `## Stewardship status (2026-06-21)`
  annotation).
- Agriculture model cards:
  [`ml/cards/agriculture/`](../../ml/cards/agriculture/)
  (same annotation).
