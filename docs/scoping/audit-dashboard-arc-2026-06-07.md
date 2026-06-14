# Audit-log dashboard arc — scoping memo

**Status:** ✅ **ARC COMPLETE.** All four PRs shipped (PRs #113 +
#114 + #115 + #116, 2026-06-07). PR δ (#116) closed the arc. All
five arc-level + four per-PR load-bearing decisions resolved
2026-06-07 via AskUserQuestion before any code (arc-level five
below; per-PR resolutions recorded in each PR's section):
**Q1 surface = CLI-first** (Qt panel deferred to a follow-up arc);
**Q2 access = operator self-serve, single-tenant by default**
(cross-tenant gated behind an explicit `--cross-tenant` flag +
authoring operator slug recorded in the query's audit emit);
**Q3 query language = key=value CLI args in v1** (JMESPath deferred
to v2 only if operator feedback shows key=value isn't enough);
**Q4 saved-query persistence = TOML config files** at
`config/audit_queries.toml` (platform-level) and
`customers/<slug>/audit_queries.toml` (customer-specific);
**Q5 export formats = CSV + JSON in v1** (PDF deferred).
**Date:** 2026-06-07 (memo).
**Driver:** Three compliance / operator-feedback signals converged
into the same gap:

1. **The handoff-prompt menu (2026-06-07).** Prompt 2 surfaced
   audit-log queryability as the most-strategic next move. The
   `extraction.radiometric_inverted` emit added in #108 carries
   `distance_source_counts` — a payload field that's exactly the
   shape a fleet-compliance review queries ("show every solar
   mission where `distance_source_counts.sdk_default > 0` —
   operators flying without intake distance").
2. **Adaptive-assistant arc tool surface (#94-#98).** The AI
   assistant can already answer "what events fired on this site"
   via the `audit_log.read_events` tool. That tool is single-site,
   gated behind the assistant, and answers operator-typed natural-
   language queries — useful for in-the-moment narration but the
   wrong shape for periodic compliance review or fleet-wide audits.
3. **`tnv.provenance` (PR #104).** The radiometric provenance
   appendix is the first audit-log → structured-report consumer in
   the platform. It walks one site's audit log + projects three
   events into a Jinja2 template payload. The dashboard arc is the
   generalisation: any operator-defined slice of any subset of
   sites, projected to CSV or JSON.

## Honest scope statement — read first

**Medium-scope arc, ~4 PRs / ~3-4 sessions.** Smaller than SDK-shim
(6 PRs); comparable to YoY trend (4 PRs). The arc is mechanically
straightforward — the audit log is already a well-defined append-only
JSONL with a stable schema (`_SCHEMA_VERSION = 1` in
`tnv/audit_log.py:71`), 37 registered event types, and 6 valid
domains. The work is **cross-site aggregation** + **payload-level
filtering** + **saved-query ergonomics** + **structured export**.

The load-bearing structural change is **`tnv.audit_log.read_events`
is single-site today**. Cross-site queries are the v1 wedge — every
other decision (filter syntax, output format, persistence) sits on
top of that.

This arc is **independent of the SDK-shim arc** and the **operator-
wizard arc** (both closed at session-close 2026-06-07). The
deliverable is a new top-level module — `tnv.audit_dashboard` — that
sits next to `tnv.report` / `tnv.detect` / `tnv.delivery` in the
existing CLI surface family. It does not modify the audit log's
emit-side API; the dashboard is read-only.

**Out of scope for this arc**: the Qt operator-panel wrapping; PDF
export; JMESPath / SQL query languages; cross-platform audit-log
storage migration (the JSONL file at
`<site_dir>/analysis/audit_log.jsonl` stays the source of truth).
Each is a separate future arc on its own merits — the Q1/Q3/Q5
decisions explicitly defer them rather than ship-then-deprecate.

**Follow-up arc shipped (2026-06-14):** the Qt operator-panel
wrapping landed as PR α of the operator-GUI parity arc
(`docs/scoping/operator-gui-parity-arc-2026-06-14.md`, PR #141 +
the parity-arc memo #140). The Q1 deferral was honoured —
audit-dashboard arc shipped CLI-first; the GUI port came later,
reuses the same primitives, and a parity drift-guard pins every
CLI subcommand to a GUI handler so the surfaces stay in lock-step
going forward.

## Investigation findings (2026-06-07)

### What's already in place

| Surface | File | What exists |
|---|---|---|
| Audit log JSONL | `<site_dir>/analysis/audit_log.jsonl` | One JSON event per line. Append-only. Atomic per-line write. Schema v1 with `event_type` / `severity` / `tenant_id` / `site_id` / `mission_id` / `domain` / `actor` / `details` payload + `timestamp_utc`. |
| Customer-scope audit log | `<customer_dir>/audit_log.jsonl` | Same schema, customer-scoped events (e.g. `customer.created` / `customer.archived`). `tenant_id` = customer slug; `site_id` / `mission_id` are empty strings. |
| `KNOWN_EVENT_TYPES` | `tnv/audit_log.py:387-427` | Frozenset of 37 event types (8 from the 2026-06-05 / 2026-06-06 / 2026-06-07 sessions alone). Drift-guarded by `tests/test_invariants.py`. |
| `tnv.audit_log.read_events` | `tnv/audit_log.py:572` | Single-site reader. Filters: `event_type` (exact), `domain` (exact), `severity_min` (info < notice < warning < error < critical), `since` (timestamp lower bound). Returns `list[dict]`. Best-effort: missing log → `[]`; malformed line → `logger.warning` + skip. |
| `tnv.audit_log.read_customer_events` | `tnv/audit_log.py:778` | Same surface for customer-scope events. |
| `tnv.provenance` (PR #104) | `tnv/provenance.py` | The current state of the art for audit-log → structured-output. Reads three events from one site's audit log + projects to a Jinja2-friendly dict. Pure-function; never raises. |
| AI assistant tool | `tnv/adaptive_assistant/tools/audit_log.py` (PR γ''.3 from the adaptive-assistant arc) | Wraps `read_events` as `audit_log.read_events` for the in-panel agent loop. Read-only across all five sensitivity classes; metadata-only contract means no cloud-egress gate is needed. |
| Tenant isolation | Working-agreement #2 + per-event `tenant_id` field | Every audit event carries `tenant_id`; every per-site directory is implicitly scoped via the `<repo_root>/sites/<short_id>/site.toml`'s `[detect].tenant_id` field. Cross-tenant queries today are operator-typed glob commands. |
| Saved CLI / config surface | `config/iec_thresholds.toml`, `config/security_baseline.toml`, etc. | Platform's established TOML config convention. Read at module-load time; never written by the platform itself; hand-edited by the operator. |

### What's NOT in place (the gap)

- **No cross-site walk.** `read_events(site_dir, ...)` takes a single site directory. A compliance query like "show every `pipeline.preflight_gate_fired` event in the last 30 days where `blocked=true`" requires walking `<repo_root>/sites/*/analysis/audit_log.jsonl` + accumulating, with the tenant-isolation gate applied per site. No code does this today.
- **No payload-level (`details.*`) filters.** `read_events` filters on top-level fields only. Filtering on `details.blocked == true` or `details.emissivity_source == "iec_default"` requires walking the result list after the read, with a hand-rolled getter. Every compliance query in the handoff calls out the same gap.
- **No structured export.** `read_events` returns `list[dict]`. Today's downstream consumers (the provenance appendix, the AI assistant tool) project to their own shapes. A compliance reviewer wanting CSV for Excel pivots writes their own adapter every time.
- **No named-query persistence.** Each compliance question is re-typed (or re-narrated to the AI assistant). The dashboard's #1 ergonomic gap.
- **No meta-audit of who queried the audit log.** Reading the audit log for compliance review is itself a compliance-relevant action. Today there's no audit event recording it. **Worth a small new event type in PR δ below.**

### Inventory of queryable event types (for v1's filter coverage)

The 37 currently-registered event types group into 8 functional buckets the dashboard's v1 has to cover queryably:

| Bucket | Events |
|---|---|
| **Pipeline lifecycle** | `pipeline.run_started` / `_completed` / `_failed` / `.preflight_gate_fired` |
| **Calibration provenance** | `calibration.source_resolved` / `.iec_validity_warning` / `.atmospheric_transmittance_resolved` |
| **Extraction + detection** | `extraction.quality_gate_fired` / `.radiometric_inverted` / `detection.emitted` / `publishability.gate_fired` |
| **Deliverable + delivery** | `deliverable.written` / `.egressed` / `audit_log.exported_masked` |
| **YoY + clustering** | `site.run_indexed` / `analysis.repeat_anomalies_matched` / `.yoy_panel_rendered` / `.anomalies_clustered` |
| **Operator + assistant** | `operator.wizard_completed` / `ai_assistance.query` / `.response` / `.tool_call` / `review.state_changed` |
| **Compliance + classification** | `nerc_cip.classification_change` / `data_classification.default_applied` / `data.masked` / `ingest.exif_scrubbed` / `cloud_service.enabled` / `.disabled` / `external_review.finding_remediated` |
| **Lifecycle (data + customer)** | `data.destroyed` / `.destruction_certificate_issued` / `customer.created` / `.edited` / `.archived` / `dependency.cve_found` / `change.merged` |

v1's `--event-type` flag has to round-trip every name in `KNOWN_EVENT_TYPES`. v1's `--domain` flag has to round-trip every member of `_VALID_DOMAINS` (`methane` / `solar` / `substation` / `agriculture` / `frontend` / `platform`). v1's `--severity-min` flag inherits the existing 5-tier order.

## Load-bearing decisions — resolved 2026-06-07 via AskUserQuestion

All five locked before any code per [[feedback-ask-before-code]].

1. **Q1 surface = CLI-first.** v1 ships as `python -m
   tnv.audit_dashboard <subcommand> ...` — standalone CLI matching
   the platform's established `tnv.analyze` / `tnv.detect` /
   `tnv.report` / `tnv.wizard` / `tnv.delivery` pattern. Qt operator
   panel deferred to a separate follow-up arc. Smallest blast radius
   per review; reuses the established subcommand pattern; closest
   shape to how compliance engineers actually script these queries.

2. **Q2 access = operator self-serve, single-tenant by default.**
   The audit log is metadata-only by docstring contract (no PII, no
   detection details, no geometry / image bytes) so gatekeeping at
   the dashboard would be redundant. Single-tenant queries (the
   default) walk only sites whose `[detect].tenant_id` matches the
   `--tenant` flag (or, when `--tenant` is omitted, the platform-
   level `[default_tenant]` from `config/audit_queries.toml`).
   Cross-tenant queries require explicit `--cross-tenant` + an
   `--operator <slug>` argument; both are recorded in the query's
   audit emit (PR δ below) so a fleet-compliance review can audit
   who's been running cross-tenant queries.

3. **Q3 query language = key=value CLI args in v1.** v1 supports
   `--event-type X --details.blocked true --details.emissivity_source
   iec_default --since 2026-05-01 --severity-min warning --tenant
   acme`. Nested-field filters use the `--details.<key> <value>`
   shape (one dot-separated path per filter; multiple filters combine
   AND). Zero new PyPI deps; covers ~80% of the handoff's compliance
   queries; doc burden is one `--help` page. JMESPath deferred to
   v2 only if operator feedback shows operators need OR / NOT /
   range queries.

4. **Q4 saved-query persistence = TOML config files.** Named queries
   persist to two locations: platform-level
   `config/audit_queries.toml` (cross-customer queries, e.g. the
   monthly IEC-validity sweep) + per-customer
   `customers/<slug>/audit_queries.toml` (single-customer fleet
   queries). The two locations mirror the platform's existing
   config + customer surface split. Operators run `python -m
   tnv.audit_dashboard run <query-name>` after defining the query
   once. Ad-hoc fire-and-forget queries still supported via the
   `query` subcommand.

5. **Q5 export formats = CSV + JSON in v1.** CSV for Excel-driven
   compliance review (the pivot-table workflow); JSON for the AI
   assistant tool surface + downstream pipelines (machine-readable).
   PDF deferred. CSV writer is stdlib `csv` (no dep cost); JSON
   writer is stdlib `json`. Both write to stdout by default; `--out
   <path>` flag persists to disk. v1 tests cover both formats on
   every query type; PDF testing would triple the v1 surface for
   unclear v1 demand.

## Proposed phased plan (4 PRs)

### PR α — `tnv.audit_dashboard` package + cross-site walk + JSON output ✅ SHIPPED (PR #113, 2026-06-07)

~250-350 LOC + tests as scoped; **as-shipped: 10 files, +1341 / -0
LOC, +38 new tests**. Clean first-try CI green on every shard. Two
PR-α-specific decisions confirmed via AskUserQuestion before code:
**cross-tenant role enforcement = `--operator <slug>` only** (no role
list; meta-audit is the compliance backstop); **`--tenant` default
behavior = require `--tenant` OR `--cross-tenant` explicitly** (no
auto-discovery; explicit choice is the compliance-friendly default).

**The wedge** is in. The CLI ships but covers only the cross-site
walk + JSON output + the top-level `event-type` / `domain` /
`severity-min` / `since` / `tenant` filters that `read_events`
already supports per-site. Sets the package shape so PR β / γ / δ
all extend rather than restructure.

- New `tnv/audit_dashboard/__init__.py` (package marker) +
  `tnv/audit_dashboard/cli.py` (argparse dispatcher with subcommand
  scaffolding for `query` / `run` / `list-queries`; only `query`
  implemented in PR α). Mirrors `tnv/wizard/cli.py`'s structure so
  future subcommands ship purely additive.
- New `tnv/audit_dashboard/walker.py` — `walk_sites(repo_root, *,
  tenant: str | None, cross_tenant: bool) -> Iterator[tuple[Path,
  list[dict]]]`. Pure-Python; reuses `tnv.audit_log.read_events`
  per-site so the dashboard inherits its filter behaviour for free.
  Tenant-isolation gate applied per site: when `--cross-tenant` is
  false, sites whose `[detect].tenant_id` doesn't match `--tenant`
  are skipped silently (a `tenant_mismatch_skipped` counter
  surfaces in the output's metadata for transparency).
- New `tnv/audit_dashboard/query.py` — `run_query(events:
  Iterable[dict], *, event_type: str | None, domain: str | None,
  severity_min: str | None, since: datetime | None) -> list[dict]`.
  Pure-function filter engine; consumes the walker's output. Same
  semantics as `read_events` but applied across the cross-site
  aggregated stream.
- New `tnv/audit_dashboard/outputs/json.py` — writer that emits one
  JSON object per query result (`{"query": {...}, "result_count":
  N, "events": [...]}`). Writes to stdout by default; `--out
  <path>` flag persists to disk.
- **Q1 + Q2 confirmed via AskUserQuestion before code touched
  anything** (same discipline as PR γ' of SDK-shim + PR α of YoY).
- Tests: ~20-25 in `tests/test_audit_dashboard_walker.py` +
  `tests/test_audit_dashboard_query.py` + `tests/test_audit_
  dashboard_cli.py`. Walker exercises with two-site / three-tenant
  fixtures + the `cross_tenant=False` isolation case + the missing-
  audit-log case (returns empty per-site list, never raises). Query
  engine inherits coverage from `tnv.audit_log.read_events`'s
  existing tests; new tests cover the cross-site aggregation
  semantics + the tenant-mismatch-counter. CLI tests cover stdout
  vs `--out` + the JSON output shape's schema stability.
- No new audit event (PR δ adds the meta-audit emit). No new
  dependencies. No `KNOWN_EVENT_TYPES` update.

### PR β — Saved-query persistence + CSV output ✅ SHIPPED (PR #114, 2026-06-07)

~150-200 LOC + tests as scoped; **as-shipped: 9 files, +1236 / -40
LOC, +38 new tests**. Clean first-try CI green on every shard. Two
PR-β-specific decisions confirmed via AskUserQuestion before code:
**saved-query collision policy = customer shadows platform** (most-
specific wins; `logger.warning` records the shadow); **starter
config content = 3 example queries using v1 top-level filters**
(`details.*` queries deferred to avoid silently-ignored filters
until PR γ).

The ergonomic layer is in. Adds the TOML config file surface + the
`run` / `list-queries` subcommands + the CSV writer. Closes the
repeat-query loop the handoff prompt called out.

- New `tnv/audit_dashboard/saved_queries.py` — `load_queries(
  repo_root: Path, *, customer_slug: str | None) -> dict[str,
  SavedQuery]` reader. Walks `config/audit_queries.toml` (platform-
  level) + `customers/<slug>/audit_queries.toml` (customer-specific
  when `--customer` is set). Customer-level queries shadow platform-
  level on slug collision; collision logs `logger.warning`. Pure-
  Python; never raises (missing file → no queries; malformed TOML
  → log + return empty).
- `SavedQuery` dataclass (frozen): `name: str` / `description:
  str` / `event_type: str | None` / `domain: str | None` /
  `severity_min: str | None` / `since: str | None` (ISO 8601
  string for stability — `datetime.fromisoformat` at run time) /
  `details: dict[str, str]` (nested-field filter map, populated by
  PR γ). Forward-compat for PR γ's `details.*` extension.
- New CLI subcommands: `run <query-name>` (executes a saved query;
  inherits the same `--out` / `--cross-tenant` / `--customer`
  flags as `query`); `list-queries` (prints saved-query catalog
  with name / description / per-query filter summary).
- New `tnv/audit_dashboard/outputs/csv.py` — writer that emits one
  CSV row per result event. Columns: `timestamp_utc` /
  `event_type` / `severity` / `tenant_id` / `site_id` /
  `mission_id` / `domain` / `actor` + one column per top-level
  `details` key seen across the result set (sparse-fill with empty
  string for events missing that key). Header row stable + sorted
  for diff-clean exports.
- A starter `config/audit_queries.toml` ships with four canonical
  compliance queries the handoff prompt called out (IEC validity
  warnings; pre-flight gate fires; cluster-density rollup;
  solar-mission `distance_source_counts`). Operators extend by
  adding TOML blocks.
- Tests: ~12-15 in `tests/test_audit_dashboard_saved_queries.py` +
  `tests/test_audit_dashboard_csv.py`. Saved-queries: load + shadow
  + collision-warn + missing-file + malformed-TOML. CSV: column-
  ordering stability + sparse-fill semantics + stdout-vs-`--out` +
  the "details payload changes between runs" drift case.
- No new audit event yet (PR δ). No new dependencies.

### PR γ — Nested-field (`details.*`) filters ✅ SHIPPED (PR #115, 2026-06-07)

~100-150 LOC + tests as scoped; **as-shipped: 4 files, +574 / -20
LOC, +34 new tests**. Clean first-try CI green on every shard. One
PR-γ-specific decision confirmed via AskUserQuestion before code:
**type coercion = case-insensitive string compare** on both sides
(`str(value).lower() == str(filter_value).lower()`). Fixes the
boolean problem (Python's `str(True)` is `"True"` while operators
naturally type `true`) with one `.lower()` call per side; numeric
values work natively; strings match modulo case. Operators wanting
case-sensitive or range queries graduate to JMESPath in v2.

**The filter-expressivity layer** is in. Extends the query engine to
support `--details.<dotted-path> <value>` filters. Closes the queries
the handoff prompt called out directly (`details.blocked == true`,
`details.emissivity_source == "iec_default"`). Two new saved-query
examples in `config/audit_queries.toml` (`blocked-preflight-gates` +
`iec-default-emissivity`) exercise the new surface.

- Extends `tnv/audit_dashboard/query.py:run_query` with a
  `details_filters: dict[str, str] | None` parameter. Each filter
  is a (dotted-path, value) pair; the filter matches when the
  result of walking the path in `event["details"]` (using
  `dict.get` at each step; missing intermediate keys → no match)
  equals the value. **String comparison only in v1**; numeric +
  bool values are stringified for the comparison (`"true"` /
  `"42"`). Operators wanting numeric / range queries graduate to
  JMESPath in v2.
- Argparse extension in `tnv/audit_dashboard/cli.py`: accepts
  `--details.<path> <value>` flags via a custom action that
  collects into the `details_filters` dict. argparse doesn't
  support arbitrary `--<x>` patterns natively, so the action
  parses `sys.argv` for any token starting with `--details.` after
  the `query` subcommand and consumes the next token as the value.
- Saved-query TOML schema extended with a `[<query-name>.details]`
  sub-table: `[iec_validity_sweep.details]` + `field =
  "emissivity"` etc. Compatible with PR β's `SavedQuery.details:
  dict[str, str]` (already wired through).
- Tests: ~8-10 in `tests/test_audit_dashboard_details_filter.py`.
  Coverage: single-key filter; multi-key filter (AND semantics);
  missing intermediate key (no match, no raise); type coercion
  (bool → "true" / int → "42"); the dotted-path traversal of
  nested-dict payloads; the CLI argparse extension's edge cases
  (`--details.` with no value, repeated keys → last wins).
- No new audit event yet (PR δ). No new dependencies.

### PR δ — `audit_dashboard.query_run` meta-audit event + arc closeout ✅ SHIPPED (PR #116, 2026-06-07)

~150 LOC + tests + docs as scoped; **as-shipped: 5 files, +899 / -17
LOC, +16 new tests + docs/operator/audit-dashboard.md (243 lines)**.
Clean first-try CI green on every shard. Two PR-δ-specific decisions
confirmed via AskUserQuestion before code: **Q1 emit landing path =
`<repo_root>/.audit/audit_log.jsonl`** (new fleet-scope path; third
audit-log family alongside per-site + per-customer); **Q2
`--no-audit` opt-out = no opt-out** (a flag would undermine the
very compliance posture this event exists to establish; best-effort
wrap stays in place so an emit failure never aborts the dashboard
run).

**The meta-audit + production-gate layer** is in. Closes the loop
that reading the audit log is itself a compliance-relevant action.
After PR δ the arc ships as the canonical compliance-review surface.

- New audit event `audit_dashboard.query_run` (event #38 in the
  `test_invariants` narrative; severity = info). Emits once per
  CLI invocation that returned ≥1 result. Payload:
  `query_name` (string; `"_adhoc"` for ad-hoc `query` calls; saved
  query name for `run` calls), `event_type_filter` /
  `domain_filter` / `severity_min_filter` / `since_filter` /
  `details_filters` (all the filter args used), `cross_tenant`
  (bool), `tenant_filter` (string; the `--tenant` value or
  `"_all"` for cross-tenant), `operator` (the `--operator <slug>`
  argument; required when `--cross-tenant`), `result_count`,
  `sites_walked`, `tenant_mismatch_skipped`. Emit lands at the
  platform-level audit log (`<repo_root>/.audit/audit_log.jsonl`
  or the closest fleet-scope analogue; the exact path is the one
  open question — see "Open scope questions" below).
- New `tnv.audit_log.KNOWN_EVENT_TYPES` entry + `test_invariants`
  narrative section #38 + the `expected` frozenset drift-guard.
- `audit_dashboard.query_run` is **always** emitted on a query
  run (even when `--no-audit` is passed — the meta-audit is the
  whole point of this PR; no override path). Failures of the emit
  are caught + logged but never abort the dashboard run (best-
  effort posture mirrors `tnv.detect`'s emit-side discipline).
- `tnv.audit_dashboard._should_emit_iec_validity_warning`-style
  gate extended to surface a CLI warning when the operator runs
  a query against a tenant whose audit log hasn't been touched
  in > 90 days (helps spot abandoned sites in the fleet review
  flow).
- Documentation surface: `docs/operator/audit-dashboard.md` —
  operator-facing walkthrough modeled on
  `docs/operator/how-to-run.md`. Example transcripts for the four
  canonical queries from PR β's starter
  `config/audit_queries.toml`.
- Tests: ~10-12 in `tests/test_audit_dashboard_meta_audit.py` +
  `tests/test_invariants.py` (the narrative + frozenset update).
  Coverage: emit fires on every query; payload shape; cross-tenant
  required-`--operator` enforcement; the 90-day stale-tenant
  warning; the `KNOWN_EVENT_TYPES` drift-guard.
- No new dependencies.

## Open scope questions — decide before each PR lands

For PR α:

1. **Cross-tenant default flag posture**: should `--cross-tenant`
   require both `--operator <slug>` AND a configured fleet-
   compliance-role list, or just the `--operator <slug>`? The
   platform doesn't have an RBAC layer today, so a configured
   role list adds complexity for unclear v1 benefit. Recommend
   `--operator` only; the audit emit captures the slug and
   compliance review can spot unauthorised cross-tenant queries
   after the fact. Surface via AskUserQuestion at PR α start.

For PR β:

2. **Saved-query collision policy**: a saved query named `monthly-
   iec-sweep` in `config/audit_queries.toml` + a same-named query
   in `customers/acme/audit_queries.toml` — which wins? Recommend
   customer-level shadows platform-level (most-specific wins) +
   `logger.warning` on collision. Same rationale as
   `tnv.detect._resolve_calibration_sources`'s precedence chain.

For PR γ:

3. **Type coercion for `details.*` filters**: should `--details.
   blocked true` match payload `details.blocked = true` (the
   boolean) or only the string `"true"`? Recommend stringify both
   sides for comparison — preserves the v1-simplicity decision
   from Q3 and matches the audit log's JSON-serialisation
   behaviour (which itself stringifies booleans + numbers at line-
   write time via `json.dumps(..., default=str)`).

For PR δ:

4. **Where does the `audit_dashboard.query_run` event land?**
   The audit log model today is per-site or per-customer; the
   dashboard runs at fleet scope. Two options:
   - **(a)** Land at `<repo_root>/.audit/audit_dashboard.jsonl`
     (new top-level fleet-scope audit log path). Cleanest
     conceptually; introduces a third audit-log path family.
   - **(b)** Land at the queried `--tenant`'s primary site
     (resolved as the most-recently-modified site for that
     tenant). Reuses existing path infrastructure; downside is
     cross-tenant queries don't have a natural single landing
     site.
   - **(c)** Land at every site the query touched. Duplicates
     event records; over-counts in compliance review.

   Recommend **(a)** + extend the platform's path-resolution
   conventions to recognise the fleet-scope audit log. Surface
   via AskUserQuestion at PR δ start.

5. **`--no-audit` opt-out**: should an operator be able to suppress
   the meta-audit emit for "I'm exploring; don't pollute the
   audit log" sessions? The whole point of PR δ is closing the
   "who's reading the audit log" loop, so a `--no-audit` flag is
   counter to that intent. **Recommend no opt-out**; if the
   meta-audit is too noisy in practice, fix the emit's payload
   not its presence. Lock at PR δ start.

## Recommended starting move

**PR α** is the right starting move because it (a) commits zero
new audit events / dependencies / panels, (b) ships the cross-site
walk + tenant-isolation gate + JSON output that every subsequent
PR consumes, and (c) is the smallest blast radius per review at
~250-350 LOC.

All five load-bearing decisions are resolved in this memo; the
three PR-α-specific open questions (Q1 above only) are all "lean
toward the recommendation" tier — surface via AskUserQuestion at
the top of the PR α implementation session if you want them locked
explicitly.

**Concrete shape for PR α**:

- Branch: `feat/terranova-audit-dashboard-wedge`.
- File layout: `tnv/audit_dashboard/__init__.py` +
  `tnv/audit_dashboard/cli.py` +
  `tnv/audit_dashboard/walker.py` +
  `tnv/audit_dashboard/query.py` +
  `tnv/audit_dashboard/outputs/__init__.py` +
  `tnv/audit_dashboard/outputs/json.py`.
- Tests: 20-25 in
  `tests/test_audit_dashboard_walker.py` +
  `tests/test_audit_dashboard_query.py` +
  `tests/test_audit_dashboard_cli.py`.
- PR body: reference this memo + the three driver-signals (handoff
  prompt 2, adaptive-assistant tool, provenance appendix); call
  out that PR β / γ / δ are the polish + completeness follow-ups.

## Total estimated effort

4 PRs × 1 session each = **~3-4 focused sessions**. PR α is the
larger of the four (~300 LOC + ~25 tests); PR β + γ + δ are each
~150-200 LOC + 10-15 tests. Smaller than YoY trend (which shipped
in 4 sessions; this arc has comparable scope but no schema-stability
load-bearing decision).

## Related work / references

- **PR #94-#98 (adaptive-assistant arc)** — registered
  `audit_log.read_events` as an in-panel AI tool. The dashboard
  generalises this from single-site / natural-language to fleet-
  wide / scripted. `docs/scoping/adaptive-assistant-arc-2026-06-05
  .md` for the load-bearing decisions that shaped the tool surface.
- **PR #104 (`tnv.provenance`)** — first audit-log → structured-
  report consumer. The dashboard's per-site walker reuses the same
  best-effort posture (`read_events` failure → empty list, never
  raise). See `tnv/provenance.py:127-172`.
- **PR #108 (`extraction.radiometric_inverted` solar emit)** — the
  `distance_source_counts` payload field is one of the v1 dashboard's
  canonical query targets ("show every solar mission where
  `distance_source_counts.sdk_default > 0`"). Validates the v1
  `--details.<path> <value>` filter shape.
- **`tnv/audit_log.py:387-427`** — the 37-entry `KNOWN_EVENT_TYPES`
  the dashboard's v1 `--event-type` flag has to round-trip.
- **`tests/test_invariants.py`** — narrative + drift-guard the new
  `audit_dashboard.query_run` event (event #38, added by PR δ)
  must update. Same discipline as every prior new event from the
  2026-06-05 / 06 / 07 sessions.
- **Working-agreement #2** (tenant isolation) — the dashboard's
  cross-tenant gate at Q2 inherits this. Every per-site walk
  checks the resolved `[detect].tenant_id` against the `--tenant`
  filter; no cross-tenant default.
- **ADR-0025 (strategic-focus pivot)** — the dashboard is modality-
  agnostic + scoped at the platform level, so the pivot's
  solar-+-substation focus doesn't constrain the arc. (Methane /
  agriculture audit events surface in the dashboard's results
  just like the in-focus modalities; ADR-0025 governs feature work,
  not read surfaces.)
- **[[feedback-ask-before-code]]** — all five load-bearing decisions
  resolved via AskUserQuestion before any code, per the established
  discipline pattern.
- **[[feedback-small-bite-prs]]** — 4 PRs at ~150-350 LOC each,
  inside the ~300-450 LOC sweet spot. Resist while-I'm-here
  scope-creep (e.g. don't bundle the Qt panel into PR α; it's a
  separate arc).
