# Audit-log dashboard

Operator-facing query surface over every site's
`analysis/audit_log.jsonl` (plus the customer-scope + platform-scope
audit logs). Use it to answer compliance-review questions like:

- "Show every `pipeline.preflight_gate_fired` event in the last
  30 days where the gate blocked an analyze run."
- "Which sites are running with the IEC TS 62446-3 default
  emissivity?"
- "Which solar missions ran without an intake-supplied distance?"

> **Most operators**: open the **Audit log** tab in the operator
> GUI — same surface, GUI-shaped (saved queries, cross-tenant
> toggle, nested filters, CSV export — shipped 2026-06-14 as PR
> α of the [operator-GUI parity arc](../scoping/operator-gui-parity-arc-2026-06-14.md)).
> This doc is the **CLI flag reference for the underlying
> `tnv audit-dashboard` command**, used for scripted / headless
> runs, CI pipelines, and the cases where the GUI's filter row
> doesn't yet wrap a flag. The flag names here also map 1:1 to
> the GUI's filter fields — useful as a reference whether you're
> driving the CLI or the GUI. A
> `test_service_covers_all_cli_subcommands` drift-guard pins
> the two surfaces in lock-step so future CLI features can't
> bypass the GUI port.

The audit-log query surface is Phase 5 of the five-phase
inspection flow — see [`daily-workflow.md`](daily-workflow.md)
for the end-to-end context.

---

## Quick start

```powershell
# Ad-hoc query: find every blocked pre-flight gate across acme's fleet.
tnv audit-dashboard query `
    --tenant acme `
    --event-type pipeline.preflight_gate_fired `
    --details.blocked true

# Same query via a saved name (defined in config/audit_queries.toml).
tnv audit-dashboard run blocked-preflight-gates `
    --tenant acme

# Excel-ready CSV instead of JSON.
tnv audit-dashboard run iec-validity-sweep `
    --tenant acme --format csv --out reports\iec-sweep.csv

# List the saved-query catalog.
tnv audit-dashboard list-queries
```

---

## Subcommands

| Subcommand | Purpose |
|---|---|
| `query` | Run an ad-hoc query with CLI filter flags. |
| `run <name>` | Execute a saved query from `config/audit_queries.toml` (or `customers/<slug>/audit_queries.toml` when `--customer` is set). |
| `list-queries` | Print the saved-query catalog with source attribution. |

Every query subcommand requires **either** `--tenant <slug>` **or**
`--cross-tenant`. The v1 CLI does not auto-discover the tenant —
explicit choice is the compliance-friendly default.

`--cross-tenant` requires `--operator <slug>` so the meta-audit
emit can attribute the query (recorded in
`<repo_root>/.audit/audit_log.jsonl`; see *Meta-audit trail* below).

---

## Filters

### Top-level event fields

| Flag | Matches |
|---|---|
| `--event-type <name>` | exact match against `event.event_type` |
| `--domain <name>` | one of `methane` / `solar` / `substation` / `agriculture` / `frontend` / `platform` |
| `--severity-min <level>` | events at this level or above; order: `info` < `notice` < `warning` < `error` < `critical` |
| `--since <iso-8601>` | events at or after this timestamp (date-only like `2026-05-01` is treated as midnight UTC) |

### Nested `details.*` fields

`--details.<dotted-path> <value>` filters against keys inside the
event's `details` payload. The path is dot-separated and traverses
nested dicts.

```powershell
# preflight_gate_fired events where details.blocked == true
tnv audit-dashboard query --tenant acme `
    --event-type pipeline.preflight_gate_fired `
    --details.blocked true

# extraction.radiometric_inverted events where the operator flew
# without intake distance (details.distance_source_counts.sdk_default > 0
# is a v2 JMESPath query — for v1 you'd run the query then post-process)
tnv audit-dashboard query --tenant acme `
    --event-type extraction.radiometric_inverted
```

**Coercion**: case-insensitive string comparison on both sides.
`--details.blocked true` matches Python `True` / `true` / `TRUE` in
the event payload. Numeric values work natively
(`--details.frame_count 42` matches integer 42). Operators wanting
case-sensitive match, numeric ranges, or OR / NOT queries graduate to
JMESPath in v2 (a separate future arc).

**Missing-key semantics**: a path like `vendor_counts.flir` against
an event whose details doesn't carry `vendor_counts` is a no-match
(not an error). Paths landing on a dict / list / None also no-match
— v1 only filters against scalar leaves.

---

## Saved queries

Define named queries in `config/audit_queries.toml` (ships with the
platform) or `customers/<slug>/audit_queries.toml` (per-customer
overlay). Customer-level entries **shadow** platform-level on name
collision; a `logger.warning` records the shadow.

```toml
# config/audit_queries.toml (excerpt)

[queries.blocked-preflight-gates]
description = "..."
event_type = "pipeline.preflight_gate_fired"

[queries.blocked-preflight-gates.details]
blocked = "true"
```

Run with:

```powershell
tnv audit-dashboard run blocked-preflight-gates --tenant acme
```

CLI `--details.<path>` flags overlay the saved query's details map
on collision (CLI wins). Lets you tighten a saved query at run time
without editing the TOML.

```powershell
# Use the saved query but flip blocked from "true" to "false":
tnv audit-dashboard run blocked-preflight-gates `
    --tenant acme --details.blocked false
```

---

## Output formats

| Format | Use case |
|---|---|
| `--format json` (default) | Self-describing envelope: `{query, result_count, events, metadata}`. Best for scripted pipelines + the in-panel AI assistant tool. |
| `--format csv` | One row per event; stable column ordering (fixed top-level prefix + alphabetically-sorted `details.*` keys); sparse-fill empty for missing keys. Best for Excel-driven compliance review. |

Both formats write to stdout by default; `--out <path>` persists to
disk (parent directories are created).

PDF export is **deferred** to a follow-up — see the arc memo's Q5
resolution for the deferral rationale.

---

## Meta-audit trail

**Every** successful CLI invocation that produces output emits one
`audit_dashboard.query_run` event to
`<repo_root>/.audit/audit_log.jsonl` (the fleet-scope audit log
introduced by this arc — distinct from per-site and per-customer
logs).

There is **no `--no-audit` opt-out** (resolved 2026-06-07 via
AskUserQuestion). The whole point of this event is the
who-queried-the-audit-log loop; a flag would undermine the very
compliance posture it exists to establish.

The payload captures: `query_name` (saved-query name or `"_adhoc"`),
every filter argument used, `cross_tenant` + `tenant_filter` +
`operator`, `output_format`, `result_count`, plus walker counters
(`sites_walked`, `sites_with_audit_log`,
`tenant_mismatch_skipped`).

A compliance reviewer can read the fleet-scope log with the same
dashboard surface — point `--repo-root` at the platform root + filter
on `event_type=audit_dashboard.query_run`:

```powershell
tnv audit-dashboard query --tenant acme `
    --event-type audit_dashboard.query_run
```

---

## Stale-tenant warning

Single-tenant queries that return events but whose latest event is
**> 90 days old** trigger a CLI warning to `stderr`:

```
warning: tenant 'dormant-customer' has no audit-log activity in the
last 127 days (last event 2026-02-01T08:45:12+00:00). Sites may be
abandoned; verify with the platform owner before relying on this
query for compliance review.
```

Cross-tenant queries suppress the warning (per-tenant staleness
would over-flag against mixed-activity fleets). Empty result sets
suppress the warning (a fresh tenant with no events is non-stale,
not abandoned).

---

## Common compliance queries

The starter `config/audit_queries.toml` ships with five canonical
queries:

| Name | What it surfaces |
|---|---|
| `iec-validity-sweep` | Every `calibration.iec_validity_warning` event at warning+ severity (sites where IEC TS 62446-3 defaults fell back at detect time). |
| `preflight-gate-fires` | All `pipeline.preflight_gate_fired` events across the fleet (passes + blocks). |
| `recent-warnings` | Every event at warning+ severity since 2026-01-01. Pair with `--format csv` for an Excel-ready table. |
| `blocked-preflight-gates` | Subset of `preflight-gate-fires` where the gate actually blocked an analyze run (`details.blocked = true`). |
| `iec-default-emissivity` | `calibration.source_resolved` events where the operator left the intake emissivity blank + the IEC default applied. |

Add your own by appending a `[queries.<name>]` TOML table per the
schema in `tnv/audit_dashboard/saved_queries.py:SavedQuery`.

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `error: pass --tenant <slug> or --cross-tenant` | The v1 CLI requires an explicit tenant choice; pick one. |
| `error: --cross-tenant requires --operator <slug>` | Cross-tenant queries need an authoring operator slug for the meta-audit; supply one. |
| `error: saved query 'X' not found` | The name isn't in `config/audit_queries.toml`. Run `list-queries` to see the catalog. |
| `error: --since 'X' is not a parseable ISO 8601 date/datetime` | Use ISO 8601: `2026-05-01` or `2026-05-01T12:00:00+00:00`. |
| Output is empty but you expected matches | Check the meta-audit: did `tenant_mismatch_skipped` increment? Sites in the wrong tenant get silently dropped. |
| `audit_dashboard.query_run` event in operator results when running `query` against the fleet log | Expected — the dashboard reads its own meta-audit. Filter with `--event-type` if you want to exclude. |

---

## Related work

- Arc scoping memo: `docs/scoping/audit-dashboard-arc-2026-06-07.md`
- Per-site audit log infrastructure: `tnv/audit_log.py`
- Per-anomaly provenance reader (the audit-log → report ancestor):
  `tnv/provenance.py`
- AI assistant tool wrapping the per-site reader:
  `tnv/adaptive_assistant/tools/audit_log.py`
