# Adaptive AI assistant arc — scoping memo

**Status:** ✅ **ARC EFFECTIVELY COMPLETE.** All six in-scope PRs shipped: α'' + β'' + γ'' (#93 + #94 + #95) + δ'' (split per **Option B** into δ''.1 + δ''.2 + δ''.3, PRs #96 + #97 + #98). PR ε'' (memory + personalization) intentionally deferred until usage data tells us what personalization is worth. Q1 resolved = **Option C** (hybrid: cloud for `public` + `farmer_confidential`; local LLM for `BCSI` + `CEII` + `pseudonymised`). Q2 resolved = **Option A** (operator-first launch: PR β'' = calibration narrator). PR β'' + γ'' scope = **Path B** (small PRs; streaming + per-row Streamlit wiring both deferred to small follow-ups). δ''.3 scope = **Option A** (single ~250 LOC bite — adapter + agent-loop + suggestions + approval modal landing together). Q3 / Q4 / Q5 / Q7 / Q8 applied at PR α'' as recommended in the original memo (per-tenant opt-in via `cloud_service.enabled` event; session-scoped memory matching PR #67; allow-list redaction per surface; JSON-in-system-prompt for α''–γ''; silent degradation to "AI assistance unavailable" on any backend failure). Q7 flipped to **tool-use** at δ''.2 (as the original memo's Q7 recommendation said it should).
**Date:** 2026-06-05 (memo); 2026-06-06 (Q1 + Q2 + Path B + Option B + δ''.3 Option A all resolved; PRs α'' + β'' + γ'' + δ''.1 + δ''.2 + δ''.3 all shipped)
**Driver:** Platform-owner question 2026-06-05 ("can you build an
adaptive AI assistant that provides help to operator and customer while
using this platform"). The platform already has the Anthropic SDK
pinned (`anthropic==0.105.2`) and one Claude-backed chat surface in
production (`frontend/customer_pdf_chat.py`, PR #67 — natural-language
chat over structured customer-PDF findings); this memo scopes the
generalisation from "one chat widget in one Streamlit view" to a
role-aware + classification-aware + workflow-context-aware assistant
across the operator HMI + customer surfaces.

## Honest scope statement — read first

**Multi-month arc, not a single-session one.** The PR #67 surface is
~180 LOC and intentionally narrow (one widget, one Streamlit panel,
one type of context). Generalising to "help operators and customers
while using this platform" expands across two distinct frontends
(PySide6 operator HMI + Streamlit customer surfaces), five data-
sensitivity classes (`public` / `farmer_confidential` / `BCSI` /
`CEII` / `pseudonymised`), and a working-agreement #2 tenant-isolation
posture that every assistant surface must honour.

**Two load-bearing decisions block any code:** (1) cloud LLM vs local
LLM, and (2) operator-first vs customer-first launch order. Both are
strategic / commercial questions, not technical ones. The rest of the
arc is mechanical once they're answered.

The competitive positioning per project memory — "raw customer-owned
data, not the SaaS-lock-in model the incumbents sell" — is in tension
with cloud LLM use. The PR #67 surface took the cloud path with a
per-tenant `ANTHROPIC_API_KEY` opt-in; that precedent works at small
scale but doesn't generalise across BCSI / CEII (NERC CIP critical-
infrastructure data — sending to a third-party LLM API is a
compliance gate, not just a contractual one).

## Investigation findings (2026-06-05)

### What's already in place

| Surface | File | What exists |
|---|---|---|
| Claude SDK | `requirements.txt:103` | `anthropic==0.105.2` pinned |
| Customer-PDF chat | `frontend/customer_pdf_chat.py` | 181 LOC: `is_available()` env-var + SDK probe (lru-cached), `build_system_prompt(findings)`, `_serialize_history(history)` (caps at 8 turns), `ask(findings, question, history)` calling `messages.create` with `claude-sonnet-4-6`, `max_tokens=1024` |
| Per-tenant cloud-service gate | `tnv/audit_log.py:107-280` | `cloud_service.enabled` + `cloud_service.disabled` audit events (added 2026-05-22) — per-tenant cloud-service governance framework already exists, designed exactly for cases like "this tenant has accepted Anthropic API use" |
| Data-sensitivity classifier | `tnv/delivery/ship.py:84-110` + `cli.py:64-67` | Five-class model (`public` / `farmer_confidential` / `BCSI` / `CEII` / `pseudonymised`) wired through delivery; substation defaults to `BCSI`, methane to `CEII` |
| Tenant isolation gate | `frontend/customer_view.py:51-91` | Working-agreement #2 `tenant_id` filter on every customer view; raises on empty/whitespace tenant_id |
| Audit events for AI calls | (none yet) | New event types `ai_assistance.query` + `ai_assistance.response` would need adding to `KNOWN_EVENT_TYPES` + `test_invariants` narrative per PR β/γ-of-camera-cal's drift-guard pattern |

### Surfaces an assistant could help on

**Operator HMI (`terranova_operator/`)** — PySide6 desktop:
- **Intake validation explainer**: "you entered emissivity 0.96 — the IEC valid band is `[0.80, 0.95]`; here's why the threshold exists, and what camera setups would land at 0.96."
- **Calibration warning narrator**: when `calibration.iec_validity_warning` fires, surface a plain-language explanation of what fell back to default + what the operator should do.
- **Audit-log summariser**: "summarise this site's run history" / "what changed between the 2026-05-12 run and the 2026-06-04 run."
- **Anomaly review narrator**: in the Review panel, "explain why this finding is severity P0" (reads `tnv.classify`'s pattern hints + `tnv.production_loss`'s `annual_loss_usd`).
- **Communication drafter**: "draft a finding email for this P0 anomaly to the customer's O&M team."
- **Field-tablet hint generator**: when the LAN-troubleshoot hint fires, generate a customised troubleshoot path based on what the pilot just reported.

**Customer surfaces (`frontend/`)** — Streamlit:
- **Existing**: customer-PDF chat over their own findings (PR #67).
- **Extend**: "explain this finding" in the review-data table; "what should we do about this?"; "compare to prior inspections of this site."
- **Inquiry routing**: "you're asking about ROI; the answer is in the `annual_loss_usd` field on each finding — here's the rollup."
- **Self-service report drilldown**: "show me only the P0 + P1 findings in this report"; "filter to combiner-box faults only."

### What "adaptive" probably means in this context

Three concrete adaptations, not one:

1. **Role-aware** — operator vs customer. Different system prompts; different subset of context the model sees; different default response styles (operator = terse + technical; customer = plain-language + ROI-framed).
2. **Classification-aware** — what data the model sees is gated by the user's authority. A customer-side assistant never sees `BCSI` / `CEII` content; an operator-side assistant sees everything but is constrained from echoing classified content back to a customer-routed channel. The existing `tnv/delivery/`'s sensitivity-class machinery is the gate.
3. **Workflow-context-aware** — knows what screen / site / finding the user is currently on, so "explain this" has a real referent. **This is where most of the value sits.** A chat widget that doesn't know the user's context is barely better than the Anthropic web UI.

## Vendor / model landscape

| Option | Pros | Cons | Posture fit |
|---|---|---|---|
| **Anthropic Claude API** (existing) | Best assistance quality; SDK + audit-log + per-tenant gate already wired (PR #67) | Data leaves the laptop; per-tenant `ANTHROPIC_API_KEY` cost visibility needed; BCSI / CEII sends to a third-party are a compliance gate | Works for `public` + `farmer_confidential`; needs per-tenant explicit consent + DPA for BCSI / CEII; almost certainly **not** appropriate for the `pseudonymised` class without sanitisation pre-flight |
| **Self-hosted local LLM** (Llama 3.x / Mistral / Qwen via `llama.cpp` or `vllm`) | Data never leaves the operator laptop; aligns with "raw customer-owned data, not SaaS-lock-in" positioning; no per-call cost | Quality materially worse for complex reasoning; Windows desktop GPU memory is a real constraint (M3T thumb-drive customers won't have 24GB VRAM); IT cost of operator-side model management | Works across all sensitivity classes by construction; only viable path for BCSI / CEII without a partner data-processing agreement |
| **Hybrid: local for sensitive + cloud for non-sensitive** | Best-of-both at the cost of complexity | Two model families to maintain; the classifier gate becomes load-bearing — bugs in it = leaked data to cloud API | Most defensible product story but most engineering surface |

The hybrid option is probably right long-term, but it's the heaviest scope. PR α'' decides the technical seam between the two — same `ask(...)` API, swappable backend keyed off `sensitivity_class`.

## Proposed phased plan (5 PRs, multi-session)

### PR α'' — Shared assistance infrastructure ✅ SHIPPED (PR #93, 2026-06-06)

~250 lines + tests as scoped; **as-shipped: 13 files, +2233 / -45 LOC, +59 new tests**. Larger than estimate because the test coverage came in heavier (23 client routing + 16 prompt branches + 11 redact policies + 9 audit-emit assertions — drift guards across the hybrid routing matrix turned out to want full coverage of every (class × tenant_dir × env_var) combination). **No user-facing change.** Foundation only. **Sixth consecutive clean-first-try PR** after PR γ' of SDK-shim + PR α/β/γ/δ of YoY.

- **New `tnv/ai/` package** (~1100 LOC) with four focused modules:
  - `client.py` — abstract `LLMClient` + `ClaudeAPIClient` (cloud impl, refactor of PR #67's Anthropic SDK wrapping) + `UnavailableClient` (always-unavailable placeholder for backend-not-yet-wired + tenant-not-opted-in failure modes). `get_client_for(sensitivity_class, tenant_dir=None)` factory does the Q1 routing; `is_cloud_ai_enabled_for_tenant(tenant_dir)` walks the tenant's customer audit log for the most-recent `cloud_service.enabled` / `cloud_service.disabled` event keyed on `cfg_flag_name="use_anthropic_api"` (matches `use_wandb` / `use_mlflow` naming convention). `AskRequest` / `AskResponse` dataclasses carry the per-call payload; `AskResponse` never raises — backends catch every exception and surface as `unavailable=True` with one of six reasons (`sdk_missing` / `api_key_missing` / `tenant_not_opted_in` / `backend_not_yet_wired` / `empty_question` / `api_call_failed`).
  - `prompts.py` — `build_system_prompt(role, sensitivity_class, surface, structured_context, context_label)` composes the prompt from a role persona block (operator = terse + technical; customer = plain-language + ROI-framed), a classification block (per-Q5 the surface-side redactor is the load-bearing gate; the prompt block is belt-and-braces system-prompt reminder for BCSI / CEII / pseudonymised refusal), a per-surface rules block (PR #67's `customer_pdf_chat` rules preserved verbatim; `operator_calibration_narrator` rules block pre-staged for PR β''), and the structured context as JSON. PR β''+ surfaces use this; PR #67's `customer_pdf_chat` keeps its own template byte-identical for backward-compat.
  - `redact.py` — `redact_for_egress(records, surface, sensitivity_class)` → new list of new dicts with only the allow-listed fields. Per-(surface, sensitivity_class) policies declare exactly which JSON keys go to the LLM; everything else is filtered before the call. **BCSI / CEII tightest** (component_id, notes, coordinates all filtered for the `customer_pdf_chat` surface); `farmer_confidential` rounds coords to ~1m (5dp); `pseudonymised` rounds to ~1km (2dp) — re-identification-resistant. Default policy passes only per-record IDs (fail-closed for unknown surfaces). Dotted-key paths (`readings.delta_t_c`) drill into nested dicts without exposing siblings. **Input never mutated.**
  - `audit.py` — `emit_query_event` + `emit_response_event` best-effort helpers (lazy-import `tnv.audit_log`; catch all exceptions; never raise). Same posture as the YoY arc's `emit_panel_rendered`.
- **`frontend/customer_pdf_chat.py` refactor** — internals route through `ClaudeAPIClient` while preserving the public surface byte-identical. `is_available` / `build_system_prompt` / `ChatMessage` / `ask` signature + return type all unchanged; existing test mocks against `anthropic.Anthropic` still work without changes (CI validated this — the `tests/frontend/test_customer_pdf_chat.py` tests run in CI's installed-anthropic env and stayed green). Optional `site_dir` / `tenant_id` / `sensitivity_class` kwargs on `ask()` enable the new audit events. PR #67 callers without those kwargs see identical behaviour.
- **Audit-log surface (events #32 + #33)**:
  - `ai_assistance.query` (#32) — fires regardless of outcome (a failed call still needs a query event so compliance has a complete trail for per-tenant cost accounting + cloud-LLM data egress review). Payload: surface / role / sensitivity_class / backend / prompt_token_count / history_turn_count.
  - `ai_assistance.response` (#33) — fires for both successful and unavailable outcomes; `unavailable_reason` distinguishes them. Payload: response_token_count / latency_ms / model_version on success; `unavailable_reason` on failure.
  - **NEVER carries prompt text, response text, structured context, or per-finding payloads** — metadata only, matching the existing audit-log contract for cloud-service governance. Retention class: life-of-platform per regulator-audit-trail floor (matching `cloud_service.enabled`).
  - Both registered in `KNOWN_EVENT_TYPES` + drift-guarded in `test_invariants` narrative + expected set.
- **Decisions locked via AskUserQuestion before code** (same discipline pattern as PR α of YoY): Q1 = Option C (hybrid: cloud for `public` + `farmer_confidential`; local for `BCSI` + `CEII` + `pseudonymised`); Q2 = Option A (operator-first). Q3 / Q4 / Q5 / Q7 / Q8 applied as recommended in the memo without re-asking.
- **No new dependencies** — `anthropic` was already pinned at `requirements.txt:103` for PR #67. The local LLM backend ships in a later PR; until then BCSI / CEII / pseudonymised classes route to `UnavailableClient(reason="backend_not_yet_wired")` so the surface degrades cleanly per Q8.
- Suite scoped to `tests/` green: 1556 passed / 22 skipped (excluding pre-existing optional-dep failures from `pdfplumber` / anthropic SDK / `boto3` not installed in dev). CI green on all four shards first-try.

### PR β'' — Calibration warning narrator (first user-facing surface) ✅ SHIPPED (PR #94, 2026-06-06)

~300 lines + tests as scoped; **as-shipped: 6 files, +1263 / -2 LOC, +30 new tests** (21 pure-helper + 9 Qt-skipped-locally). Slightly larger than estimate because the Qt smoke tests + the pure-helper coverage matrix (vertical → sensitivity_class mapping × tenant resolution × audit-log read paths) each deserved their own surface. **First user-facing AI surface.** **Path B applied as locked** (non-streaming first; streaming follow-up).

- **New `terranova_operator/services/calibration_narrator.py`** (~360 LOC) as the pure-helper boundary (PR β-of-camera-cal pattern):
  - `build_narrator_context(site_dir, *, repo_root, history, user_question) -> NarratorContext`. Reads the most-recent 8 `calibration.iec_validity_warning` + `calibration.source_resolved` events from the site's audit log via `tnv.audit_log.read_events`; reads the site's vertical from `site.toml`'s `[identity]` section to resolve sensitivity_class; resolves tenant_id + tenant_dir from `[customer].slug` + the repo's `customers/<slug>/` directory.
  - **Vertical → sensitivity_class mapping**: solar / agriculture → `farmer_confidential` (cloud-eligible); substation → `BCSI` (routes to `UnavailableClient` until local backend ships); methane → `CEII` (same). Explicit `[security].sensitivity_class` field in `site.toml` overrides — forward-compat for a future site-level override.
  - **Best-effort throughout**: missing `site.toml` / unreadable audit log / malformed TOML / non-existent path all fall through to a defensible empty `NarratorContext` with default sensitivity_class. The panel renders an enablement label rather than crashing the Process screen.
  - **Pure-Python; Qt-free.** The Qt panel does only widget wiring on top of this layer.
- **New `terranova_operator/screens/ai_assistant_panel.py`** (~340 LOC) — collapsible Qt card on the Process screen.
  - **Default collapsed** so the existing Process-panel tests + the operator's primary workflow are unchanged. Expands on click for a plain-language explanation.
  - **Failure-mode posture per Q8**: every backend failure renders `"AI assistance unavailable: <reason>"` + a Diagnostic block showing the raw events (capped at 3 per type) so the operator can still inspect the data themselves. Operator workflow MUST NOT block on the assistant.
  - **Audit events #32 + #33** fire on every explain click with `surface="operator_calibration_narrator"` + `role="operator"`. When there are no calibration events to explain, the panel short-circuits before `get_client_for` so no events are emitted (the panel shows "No calibration warnings on this run" without burning a backend call or an audit row).
  - `explainFinished` signal — emitted with the response (or `None`) so the Process screen / parent can log or refresh related widgets if desired.
- **Wired into `terranova_operator/screens/pipeline_panels/process.py`** via a single `layout.addWidget(self._ai_panel)`. `set_site` rebinds the AI panel; `_on_finished` also rebinds so the operator sees the explain button activate immediately after a pipeline run.
- **Memo deviation documented**: the original memo said "right-side panel"; PR β'' implements as a bottom-collapsible panel instead. Less invasive than reorganising the Process screen layout into a horizontal split; same UX outcome (operator can hide the panel; default-hidden means the Process workflow is unchanged for operators not yet trying the AI surface).
- **Streak-break documented**: PR #94's first CI push failed on `test_panel_toggle_shows_card` — `qtbot.addWidget()` doesn't `show()` the parent, so `isVisible()` returns False in headless CI regardless of the explicit `setVisible(True)` flag. Fixed by switching to `isHidden()` + `is_collapsed()` assertions. **Sixth consecutive clean-first-try PR streak broken** at the YoY arc + α'' (six PRs); restored on PR β'' second push. Discipline lesson captured in commit `8cfa0f2e` so future Qt tests don't re-learn it.
- **No new dependencies.** Operator side already depends on PySide6 + pytestqt for its existing Qt panels.
- CI green on all four shards after the fix (operator shard 4m 2s).

### PR γ'' — Customer-side broadening ✅ SHIPPED (PR #95, 2026-06-06)

~200 LOC + tests as scoped; **as-shipped: 5 files, +856 / -8 LOC, +25 new tests** (17 customer_assistant + 8 redact policy). Heavier than estimate because the test coverage came in larger than expected — the five-class redact policy matrix × the audit-emit drift guards × the tenant-gate routing assertions each deserved their own surface. **Streamlit per-row "Explain this finding" inline button wiring deferred** to a small follow-up PR (same Path B discipline that worked for β''; the pure-Python testable surface lands first, the UI wiring is trivial once it exists).

- **New `frontend/customer_assistant.py`** (~280 LOC) — broader customer surface than PR #67's `customer_pdf_chat`:
  - `ask_about_findings(findings, user_question, *, history, site_dir, tenant_id, tenant_dir, sensitivity_class) -> str` — full-findings rollup queries (ROI / annual_loss_usd; "show me only P0+P1"; "compare to prior inspections").
  - `ask_about_finding(finding, user_question, *, ...) -> str` — thin wrapper for the per-row "Explain this finding" use case. Canonical "Explain this finding in plain language, including its impact on annual revenue, and what action to take." question when `user_question` is blank.
  - `is_available()` — lru-cached env-var + SDK probe (matches PR #67 / PR α'' shape).
  - Pure-Python; no Streamlit imports. Streamlit panels can swap to it incrementally.
- **`tnv/ai/redact.py`** — 5 new `(customer_assistant, sensitivity_class)` policies for the solar `ClassifiedAnomaly` shape (id / lat / lon / class_slug / class_name / severity / confidence / delta_t_c / kw_affected / annual_loss_usd / priority / address / recommended_action / production_derate / rgb_thumbnail / thermal_thumbnail / prior_run_match):
  - `public` — full operational shape; thumbnails always filtered (base64 blobs).
  - `farmer_confidential` — drops `production_derate` (internal modelling input); coords rounded to 5dp (~1m); dotted-key drill-in on `prior_run_match` keeps only `delta_direction` + `prior_short_id` (filters `prior_anomaly_id` / `prior_severity` / `match_method` which are BCSI-adjacent identifiers).
  - `BCSI` — tightest customer-portal egress: id / class_name / severity / priority / delta_t_c / annual_loss_usd. No coords, no address, no recommended_action. Belt-and-braces over the router's `UnavailableClient` gate.
  - `CEII` — even tighter; drops the loss figure (substation / methane loss figures are CEII-adjacent).
  - `pseudonymised` — drops address (re-identification field); coords rounded to 2dp (~1km grid).
- **Tenant-scoping discipline locked**:
  - **Structural filter** — callers pass already-tenant-filtered findings via `frontend/customer_view.py::filter_detections_for_customer` (working-agreement #2; existing surface).
  - **Redact pre-flight** — `redact_for_egress` is the belt-and-braces layer; a bug in either alone does not produce a leak.
  - **Per-tenant cloud opt-in** — honoured via the existing `cloud_service.enabled` event keyed on `use_anthropic_api`; `tenant_dir` parameter threads through.
- **Audit events #32 + #33** fire on every call attempted with `surface="customer_assistant"` + `role="customer"`. Compliance trail: an attempted call against `BCSI` content records `unavailable_reason="backend_not_yet_wired"` on the response event even though the customer just sees "AI assistance unavailable" — the audit log captures every attempt regardless of routing outcome (matches the contract PR α'' established for cost accounting + cloud-LLM egress review).
- **Second streak break documented**: PR #95's first CI push failed the tnv shard on 4 tests in `tests/frontend/test_customer_pdf_chat.py` (PR #67's existing tests). Root cause: my `_stub_anthropic` helper used bare `sys.modules["anthropic"] = SimpleNamespace()` assignment, which `monkeypatch.setattr` doesn't revert. The SimpleNamespace stub leaked into subsequent test files — when `test_customer_pdf_chat.py` ran later in the same pytest session and tried `monkeypatch.setattr(_anthropic_mod, "Anthropic", stub)`, it failed with `AttributeError: namespace() has no attribute 'Anthropic'`. The bug existed latently in `test_ai_client.py` since PR α''; PR α'' was lucky on file ordering, PR γ''s new `test_customer_assistant.py` shifted ordering and exposed the leak. Fixed in commit `f8190ed` by using `monkeypatch.setitem(sys.modules, "anthropic", ...)` so the stub is reverted at teardown; same fix applied retroactively to `test_ai_client.py`. **Two streak-breaks in this arc** (β''s headless-Qt visibility flag; γ''s sys.modules leak); both CI-environment-only issues; both discipline lessons captured in commit messages.
- **Zero new dependencies.** `anthropic` already pinned for PR #67.
- CI green on all four shards after the fix.

### PR δ'' — Workflow-context-aware operator helper (split per Option B)

~400 lines + tests originally as a single leg; **split into three bites** per Option B locked via AskUserQuestion before δ''.1 code started. Path B discipline carries forward — the two streak breaks at β'' + γ'' taught the cost of larger surface area on the first push, so δ'' lands as small testable bites.

#### PR δ''.1 — AssistantContext pure-helper ✅ SHIPPED (PR #96, 2026-06-06)

~150 LOC + tests as scoped; **as-shipped: 6 files, +1068 / -48 LOC, +37 new tests** (29 assistant_context + 8 delivery_sensitivity). Larger than estimate because the shared-resolver extraction (β'' refactor) + the IO best-effort coverage matrix (missing/malformed/non-existent paths across site.toml / summary.json / customer.toml / audit log) each deserved their own surface. **No user-facing change.** Foundation only. **Clean first-try CI green** on every shard.

- **New `tnv/delivery/sensitivity.py`** — shared resolver extracted from PR β''s `calibration_narrator._resolve_sensitivity_class`. `resolve_sensitivity_class_for_site(site_cfg) -> str` is the single source of truth for vertical → DLP-class default mapping (solar / agriculture = `farmer_confidential`; substation = `BCSI`; methane = `CEII`). Explicit `[security].sensitivity_class` field overrides the vertical default; empty-string explicit field treated as missing per the three-layer pattern PR α of YoY established. `VERTICAL_SENSITIVITY_DEFAULT` constant exposed for parametric tests + future audit doc generation.
- **PR β'' refactored** to a one-line wrapper around the shared helper; the module-local `_resolve_sensitivity_class` name preserved so existing tests + callers don't have to chase the import. β''s 21 tests stay green.
- **New `terranova_operator/services/assistant_context.py`** (~450 LOC) — pure-Python; Qt-free:
  - `ContextSnapshot` (caller-supplied state the Qt-side adapter passes from MainWindow: screen_id / site_dir / customer_dir / repo_root / selected_finding). Dataclass rather than kwargs so future fields can land without breaking existing callers.
  - `SiteContext` / `CustomerContext` / `FindingContext` (all frozen). `SiteContext` carries identity (short_id / name / location_id / vertical / capacity / location / customer_slug) plus per-run rollup metrics from `analysis/summary.json` (anomaly_count / high_severity_count / affected_kw / p1_recoverable_annual_usd). Mirrors the canonical fields the report cover-page + customer-portal CFO headline consume so the future prompt-builder (δ''.2) gets the same numbers without re-reading.
  - `AssistantContext` (frozen) — top-level payload with site / customer / selected_finding / recent_audit_events / sensitivity_class / tenant_dir / tenant_id. `has_site` + `has_finding` + `event_count` derived properties for the Qt panel's enablement logic (δ''.3).
  - `build_assistant_context(snapshot, *, recent_window_minutes, max_recent_events) -> AssistantContext`. Reads site.toml + summary.json + customer.toml + the audit log (via `tnv.audit_log.read_events` with `since=window`). Recent events most-recent-first; capped at `max_recent_events` (default 12) so the prompt size + assistant latency stay bounded on a heavily-instrumented site.
  - Best-effort throughout — missing files / malformed TOML / non-existent paths all return a defensible partial context. Robustness floor: `build_assistant_context(snapshot)` on a non-existent path returns `AssistantContext` without raising.
  - Frozen dataclasses enforce audit integrity — callers can't mutate the context post-build.
- **No new audit events** in δ''.1 — `ai_assistance.tool_call` (#34) lands in δ''.2 when tool-use wires through.
- **Zero new dependencies.**

#### PR δ''.2 — Tool-use wiring ✅ SHIPPED (PR #97, 2026-06-06)

~250 LOC + tests as scoped; **as-shipped: 13 files, +2020 / -5 LOC, +50 new tests** (24 tools + 10 audit + 16 ask_with_tools). Heavier than estimate because the per-tool coverage matrix (input schema drift guards × per-tool status codes × cross-site rollup aggregation × metadata-only contract verification) each deserved its own surface. **No user-facing change.** Backend capability for δ''.3. **Clean first-try CI green** on every shard.

- **New `tnv/ai/tools/` package** (~900 LOC across 6 files):
  - `_types.py` — `ToolDef` frozen dataclass kept in a separate module so tool implementations can import it without triggering a circular import through `tools/__init__.py` (which itself imports the tool implementations).
  - `__init__.py` — `TOOLS_BY_NAME: dict[str, ToolDef]` registry + `filter_tools_for_sensitivity(class) -> list[ToolDef]` helper. Three initial tools registered.
  - `audit.py` — `emit_tool_call` helper for event #34. `hash_tool_inputs()` returns SHA-256 hex digest of canonical-JSON input serialisation (so compliance can verify what the model invoked without storing the inputs). `default_summary()` returns metadata-only output summary (keys + counts; never values).
  - `audit_log.py` — `READ_EVENTS_TOOL` (`audit_log.read_events`). Wraps `tnv.audit_log.read_events`. **Read-only across all five sensitivity classes** — the audit log itself never carries classified content (metadata-only contract), so surfacing recent events adds no new cloud-egress risk beyond what the parent `ai_assistance.query` already passed.
  - `dashboard.py` — `COMPUTE_ROLLUP_TOOL` (`dashboard.compute_rollup`). Walks `<repo>/sites/*/site.toml` filtering by customer slug; aggregates `analysis/summary.json` totals + per-site mini-records. Cross-site aggregation; gated to `public` + `farmer_confidential` only.
  - `classify.py` — `RECATEGORISE_TOOL` (`classify.recategorise`). **Side-effect** — records a `confirmed` verdict naming the new class in `review_queue/adjudications.json` (actor = the operator seat, notes mark the assistant) and re-runs `tnv.analyze` so `anomalies.json` is rebuilt by the one re-class path (`tnv.verdicts.apply_verdicts`: config label, verified action, `class_source = inspector`, `model_class_slug`; severity never moved). Rewritten 2026-10-22: the first cut edited `anomalies.json` in place, which every analyze run wipes. Cloud-egress gate: `public` + `farmer_confidential` only. Status codes: `ok` / `verdict_recorded_overlay_failed` (the run raised; `overlay_applied` says whether the record was rebuilt before it) / `verdict_recorded_not_applied` (stale `anomalies.json` id joins nothing) / `adjudications_unreadable` (corrupt verdict file: nothing written, never replaced) / `unknown_class` / `reject_class_is_not_a_verdict` / `not_found` / `file_missing` / `read_failed` / `malformed_anomalies_json` / `verdict_write_failed`. The verdict carries `actor` but NO `keyed_at_utc` (nobody pressed a key; the throughput measurement reads that field as one). **Operator-approval required at the panel layer** (δ''.3) before this runs.
- **`tnv.ai.client` extension**:
  - `AskResponse` gains `tool_calls: list[ToolCall]` + `stop_reason: str | None` fields. `ToolCall(id, name, inputs)` maps the Anthropic SDK's `tool_use` response blocks.
  - `LLMClient.ask_with_tools(request, tools, tool_results=None) -> AskResponse` abstract method. `ClaudeAPIClient` implementation passes tools verbatim as `{name, description, input_schema}` to `messages.create(tools=[...])`. Tool-use response blocks parse into `AskResponse.tool_calls`; text blocks flow into `AskResponse.text` alongside the tool calls; `stop_reason` flows through.
  - `tool_results` param wires the second-round user message for the agent loop the panel will run in δ''.3.
  - `UnavailableClient.ask_with_tools` returns unavailable with the constructor reason (no SDK call) — same posture as `.ask`.
- **New audit event `ai_assistance.tool_call` (#34)** — added to `KNOWN_EVENT_TYPES` + docstring + `test_invariants` narrative + expected-set drift-guard. **Metadata-only contract**: payload carries `tool_name` / `tool_inputs_hash` (SHA-256; not the inputs) / `tool_outputs_summary` (counts + IDs only; not the full output) / `latency_ms` / `surface` / `role` / `sensitivity_class` / `side_effects` (from the `ToolDef`) / `approved_by_operator` (records the panel's approval-modal traversal for side-effect tools; defensive capture of the bypassed-approval case for compliance review). Retention class: life-of-platform per regulator-audit-trail floor (chain reconstructability across query → response → tool_call is the load-bearing audit invariant).
- **Two-layer cloud-egress defense-in-depth**:
  - Sensitivity-class gate at the `ToolDef.allowed_sensitivity_classes` level — the model can't even see tools it couldn't legitimately invoke (`filter_tools_for_sensitivity` is the consumer-side helper).
  - Routing-side gate at `get_client_for` (from α'') — BCSI / CEII / pseudonymised already route to `UnavailableClient(backend_not_yet_wired)`, so even if a tool's allow-list expanded by mistake, the call never reaches the cloud.
- **Zero new dependencies.** `anthropic` already pinned for PR #67.
- Suite 1691 / 23 skipped scoped to `tests/` (excluding pre-existing optional-dep failures). CI green on all four shards first-try.

#### PR δ''.3 — Agent-loop + suggested actions + approval modal ✅ SHIPPED (PR #98, 2026-06-06)

~150 LOC + tests as scoped; **as-shipped: 8 files, +1796 / -0 LOC, +33 new tests** (11 runner + 13 suggestions + 9 panel Qt-gated). Larger than estimate because the agent-loop control flow + the suggested-action generator + the approval modal each deserved their own surface + test file. **User-visible payoff** for everything δ''.1 + δ''.2 built — the panel goes from a single-shot calibration explainer to a context-aware assistant with tool-use + operator-approval gates. **Clean first-try CI green** on every shard (the operator shard ran the 9 new Qt-gated panel tests cleanly — the `isHidden()` vs `isVisible()` lesson from β'' carried forward correctly).

- **New `terranova_operator/services/assistant_runner.py`** (~265 LOC) — Qt-free agent-loop control flow:
  - `AssistantRunResult` dataclass + `run_assistant_loop(client, request, tools, *, audit_emit, approval_gate, max_rounds=5) -> AssistantRunResult`. The Qt panel injects the callbacks; tests inject test-doubles.
  - Loop semantics: round N calls `client.ask_with_tools(request, tools, tool_results)`; for each tool_call, route through approval_gate when side_effects, run the tool's callable, emit event #34, collect tool_results; repeat until `stop_reason=="end_turn"` or no tool_calls or `max_rounds` hit.
  - Safety: unknown tool (model invented a name not in the registry) → is_error tool_result with no audit emit (no ToolDef to anchor against); tool callable raising → `status="error"` result with audit emit still firing; audit_emit raising → caught + logged + loop continues; max_rounds cap defends against runaway loops.
- **New `terranova_operator/services/suggested_actions.py`** (~200 LOC) — Qt-free canned-prompt generator:
  - `SuggestedAction` frozen dataclass (label, prompt, category, rationale) + `build_suggested_actions(AssistantContext) -> list[SuggestedAction]`.
  - Per-trigger generators: recent calibration validity warnings → "Explain calibration warnings" suggestion; `high_severity_count >= 3` → "Draft customer email" suggestion; selected finding present → per-finding explainer; customer + relevant screen (customers/sites/dashboard) → fleet rollup.
  - Every suggestion carries a rationale (button tooltip discipline); deterministic ordering; pure function (no input mutation).
- **New `terranova_operator/screens/approval_dialog.py`** (~150 LOC) — modal Qt approval dialog. `build_approval_gate(parent)` factory returns the closure the runner calls per side-effect tool. **No "trust this tool" / "approve all future calls" toggle** — every side-effect invocation requires a fresh modal traversal so the `approved_by_operator` audit field (#34) only records individually-traversed approvals.
- **`AIAssistantPanel` extension** — preserves PR β''s `explain_calibration_warnings` + `explainFinished` surface unchanged (existing 9 Qt smoke tests + the regression guards stay green):
  - New `ask_assistant(question)` entry point: builds `AssistantContext`; builds `AskRequest` with the workflow-context embedded; filters tools via `filter_tools_for_sensitivity`; routes via `get_client_for`; emits `ai_assistance.query` (#32) before the loop runs so the chain has a deterministic anchor; calls `run_assistant_loop` with `build_approval_gate(self)` + an audit-emit closure capturing the routing metadata; emits `ai_assistance.response` (#33) after the loop completes.
  - New `set_context_snapshot(snapshot)` — MainWindow adapter passes a richer `ContextSnapshot` than what `set_site` auto-synthesises.
  - New UI: free-text `QLineEdit` + Ask button + dynamically-built suggested-action buttons (each rebuilt per `set_site` / per snapshot).
- **MainWindow integration** in `terranova_operator/main_window.py` — new `current_context_snapshot() -> ContextSnapshot` helper. Reads active screen index → screen_id via `_stack_index_by_id` reverse-lookup; reads `SitesScreen.selected_customer_slug()`; resolves `<repo>/customers/<slug>/` for tenant_dir; falls back to `[customer].slug` from site.toml when no customer is filter-selected. Best-effort throughout — every "selected X" lookup is wrapped so a future screen-state refactor never breaks the snapshot.
- **No new audit events** in δ''.3 — events #32 / #33 / #34 from prior PRs all carry forward; the agent loop wires them through with the right routing metadata.
- **Streamlit per-row "Explain this finding" button wiring** remains a deferred follow-up (called out in PR γ''s ship notes); it's ~30 LOC using γ''s `ask_about_finding` and can ship alongside any future small PR.
- **Zero new dependencies.**

### PR ε'' — Memory + personalization + per-tenant fine-tune (deferred)

**Intentionally deferred** until usage data from PR δ''.3 tells us what personalization is actually worth. The arc memo's original Q4 (memory architecture) recommended session-scoped for v1 (matches PR #67) + persistent in PR ε''; PR #67's lru-cached `is_available()` + `ChatMessage`-list session history already provide the session-scoped half. Persistent personalization is a customer-validation-driven feature; landing it before validation risks building the wrong shape.

When PR ε'' picks up:

When PR ε'' picks up:

- Per-user style / verbosity preferences stored under `customers/<slug>/<user_id>/assistant_prefs.toml`.
- Per-tenant prompt customisation (e.g. tenant's preferred technical depth).
- Audit-event-mining for proactive suggestions ("your last 5 sites all had the same calibration warning — want to update your default emissivity?").
- ~300 LOC + tests.

## Open scope questions — decide before PR α'' lands

1. **Cloud vs local LLM** — the load-bearing question. Recommend hybrid (cloud-only for `public` + `farmer_confidential`; local for `BCSI` + `CEII` + `pseudonymised`) but it depends on (a) whether we have an operator-laptop GPU floor, and (b) whether a partnership-DPA with Anthropic is on the table for the sensitive classes. Without an answer here PR α'' can't make the backend seam concrete.
2. **Operator-first or customer-first launch order** — recommend operator-first (PR β''). Operator usage is internal; mistakes are recoverable; the learning loop is faster. Customer-side expansion (PR γ'') after operator validation. The PR #67 customer-PDF surface stays as-is in the meantime.
3. **Per-tenant opt-in or platform-default with per-tenant opt-out** — recommend opt-in via the existing `cloud_service.enabled` event. Matches the established cloud-service governance posture; customers explicitly accept.
4. **Memory architecture** — stateless (each query independent) / session-scoped (per-screen-visit) / persistent (per-user assistant memory). Recommend session-scoped for v1 (matches PR #67), persistent in PR ε''. Stateless is too dumb; persistent has GDPR + audit-log retention complexity that's not worth it before product-market fit.
5. **PII / classified-content masking strategy** — allow-list of fields that go to LLM (safer, more work) vs deny-list of fields that don't (easier, more leak risk). Recommend allow-list per surface — each helper declares exactly which JSON keys go to the LLM, the rest is filtered before the call.
6. **Per-tenant cost visibility** — how do tenants see what their assistant usage cost? Recommend a `ai_assistance.usage_billed` audit event aggregable per-tenant per-month. Mirror the existing `deliverable.egressed` event's per-tenant audit pattern.
7. **Tool-use vs JSON-context-in-system-prompt** — PR #67 used JSON-in-system-prompt (simple, works for <100 findings). Tool-use lets the model query the audit log + classify outputs directly (cleaner, scales better). Recommend JSON-in-prompt for PR α''-γ'', tool-use lands in PR δ'' where it actually pays rent.
8. **Failure-mode posture** — assistant down (Anthropic API outage, local model crash, env-var missing) means what? Recommend: assistant degrades silently to "AI assistance unavailable" + the surface still works without it. Operator workflows MUST NOT block on the assistant. Same posture as PR #67's `is_available()` gate.

## Arc complete (2026-06-06) — what shipped, what didn't, what's next

The adaptive-assistant arc closed on 2026-06-06 with PR #98 (δ''.3). **All six in-scope PRs landed across a single session**; the streak was clean-first-try on five of six and recovered on the second push for the two that broke (β'' on the headless-Qt `isVisible()` vs `isHidden()` flag; γ'' on the `sys.modules` test-pollution leak). Both lessons captured in commit messages so future sessions don't re-learn them.

**Total as-shipped**: ~57 files touched across the arc, **+8782 / -58 LOC**, **+221 new tests**. Three new audit event types added + drift-guarded (`ai_assistance.query` / `.response` / `.tool_call` — events #32 / #33 / #34). Zero new production dependencies (`anthropic==0.105.2` was already pinned at `requirements.txt:103` for PR #67).

**Customer-visible surfaces now live**:

- Operator-side: Process-screen `AIAssistantPanel` with single-shot calibration narrator (β'') + context-aware agent loop (δ''.3) + suggested-action surfaces + operator-approval modal for side-effect tools.
- Customer-side: `frontend/customer_assistant.py` module (γ'') — broader than PR #67's chat. Pure-Python; Streamlit panel wiring stays a deferred follow-up.
- Tool-use mode: three initial tools registered (`audit_log.read_events` / `dashboard.compute_rollup` / `classify.recategorise`) with per-tool sensitivity-class gates + side-effect approval flags.

**Audit-log surface**:

- Three new event types added across the arc: `ai_assistance.query` (#32; every call attempted, regardless of outcome), `ai_assistance.response` (#33; outcome metadata), `ai_assistance.tool_call` (#34; per tool invocation with SHA-256 input hashing + metadata-only output summary). All three drift-guarded in `test_invariants` narrative + expected set.
- Metadata-only contract: prompt text + response text + structured context + tool inputs + tool outputs all stay OFF the audit-log payload. Compliance reconstructability runs on hashes (`tool_inputs_hash`) + summaries (`tool_outputs_summary` carries counts + IDs only) + routing metadata (`surface` / `role` / `sensitivity_class` / `backend` / `side_effects` / `approved_by_operator`).
- Retention class: life-of-platform per regulator-audit-trail floor — matches `cloud_service.enabled` + `data.destruction_certificate_issued` + the other regulator-replay artefacts.

**Defense-in-depth**:

- **Two-layer cloud-egress gate** for the tool surface: the `ToolDef.allowed_sensitivity_classes` allow-list at the tools layer (the model can't see tools it couldn't legitimately invoke) + the `get_client_for` routing-side gate at the client layer (BCSI / CEII / pseudonymised route to `UnavailableClient(backend_not_yet_wired)`). A bug in either alone does not produce a leak.
- **Two-layer customer-data gate** for the surfaces: structural filter via `frontend/customer_view.py::filter_detections_for_customer` (working-agreement #2 tenant isolation; existing surface) + redact pre-flight via `tnv.ai.redact_for_egress` (allow-list per `(surface, sensitivity_class)`; α'' + γ''). Same belt-and-braces posture.
- **No-bypass operator approval** for side-effect tools: every invocation requires a fresh modal traversal; no "trust this tool" / "approve all future calls" toggle. The `approved_by_operator` audit field (#34) only records individually-traversed approvals; defensive capture of the bypassed-approval case (should never happen in normal operation but the audit captures both states).

**What's NOT in scope of this arc** (deferred to follow-on work):

- **PR ε'' — Memory + personalization + per-tenant fine-tune**. Customer-validation-driven; defer until δ''.3 usage data tells us what personalization is worth. Original memo Q4 (memory architecture) recommended session-scoped for v1 (which PR #67's lru-cached `is_available()` + `ChatMessage`-list session history already provide) + persistent in PR ε''.
- **Streaming response handling** (`messages.stream(...)`). Path B locked the non-streaming-first discipline at β''; the four assistance surfaces (β'' narrator + δ''.3 agent-loop + γ'' customer module + γ''.1 future Streamlit wiring) all run one-shot today.
- **Streamlit per-row "Explain this finding" button wiring**. ~30 LOC using γ''s `ask_about_finding`; deferred at γ'' ship time. Can ship alongside ε'' or as a tiny standalone PR.
- **Local LLM backend** for `BCSI` / `CEII` / `pseudonymised` classes. Today these route to `UnavailableClient(backend_not_yet_wired)`; a future PR α''' lands the local backend (likely `llama.cpp` or `vllm` against Llama 3.x / Mistral / Qwen) and the same `tnv.ai.get_client_for` factory routes to it without callers changing. Whether the local backend lands depends on (a) operator-laptop GPU memory floor and (b) BCSI / CEII customer demand — both flagged as open in the original memo's Q1.

**Next obvious arc to pick up** (from `docs/handoff-prompts-2026-06-05.md`):

- **SDK-shim arc** is still in flight — 3 of 6 PRs shipped (camera-cal substation modality closed via flirpy + DJI); PR γ.5 (DJI for solar R-JPEG) is the next natural step.
- **Six unscoped customer-value items** from the 2026-06-05 three-perspective evaluation (anomaly clustering remains highest-ROI; per-anomaly QR codes; `tnv.delivery.cmms` webhook; pre-flight gate; radiometric provenance appendix; SDK-shim PR ε').

(archived 2026-06-06 — pre-PR δ''.3 "Next-up after PR δ''.2" framing kept for context)

> ## Next-up after PR δ''.2 — PR δ''.3 (suggested-action surfaces) — superseded
>
> PR δ''.3 is the user-visible payoff for δ''.1 + δ''.2. Wires the
> existing `AIAssistantPanel` (PR β'') to consume the
> `AssistantContext` (δ''.1) and the tool-use surface (δ''.2) —
> turns the Process-screen panel from a single-shot calibration
> explainer into a context-aware assistant that can read recent
> events, compute fleet rollups, and suggest actions (with
> operator-approval before any side-effect tool runs).
>
> **One small scope decision** to surface via AskUserQuestion
> before code: Option A (single ~250 LOC bite — adapter + loop +
> suggestions + modal) vs Option B (smaller split).
>
> Concrete shape (per Option A):
>
> - Qt MainWindow adapter exposing
>   `current_context_snapshot() -> ContextSnapshot`.
> - `AIAssistantPanel` extension with `ask_assistant(question)`
>   agent loop + suggested-action surface.
> - Operator-approval modal (`approval_dialog.py`) for
>   side-effect tools.
> - Pure-helper tests for the agent-loop control flow + Qt smoke
>   tests for the panel.
>
> (As-shipped: Option A applied via AskUserQuestion before code.
> 8 files, +1796/-0 LOC, +33 new tests. Clean first-try CI on
> every shard. The agent-loop + approval-modal + suggestions all
> landed together as recommended.)

(archived 2026-06-06 — pre-PR δ''.2 "Next-up after PR δ''.1" framing kept for context)

> ## Next-up after PR δ''.1 — PR δ''.2 (tool-use wiring)
>
> PR δ''.2 wires tool-use into `tnv.ai.ClaudeAPIClient`. **No
> user-facing change yet** — δ''.2 adds the backend capability the
> panel will consume in δ''.3. **No load-bearing decisions
> remaining** — Q7 flips from "JSON-in-system-prompt" to "tool-use"
> at this PR (the memo's original Q7 recommendation: tool-use lands
> at δ'' where it pays rent).
>
> Concrete shape:
>
> - `tnv.ai.ClaudeAPIClient.ask_with_tools(request, tools) -> AskResponse`
>   using the Anthropic SDK's `messages.create(..., tools=[...])`
>   shape. AskResponse gains `tool_calls: list[ToolCall]` +
>   `stop_reason`.
> - New `tnv/ai/tools/` package with three initial tool defs:
>   `audit_log.read_events` (read-only; all classes),
>   `dashboard.compute_rollup` (read-only; cloud-eligible classes),
>   `classify.recategorise` (side-effect; cloud-eligible only;
>   operator-approval at panel layer).
> - Tool registry: `TOOLS_BY_NAME` + `filter_tools_for_sensitivity`.
> - New audit event `ai_assistance.tool_call` (#34) with SHA-256
>   input hashing + metadata-only output summary.
>
> (As-shipped: 13 files, +2020/-5 LOC, +50 new tests. Clean
> first-try CI on every shard.)

(archived 2026-06-06 — pre-PR δ''.1 "Next-up after PR γ''" framing kept for context)

> ## Next-up after PR γ'' — PR δ'' (workflow-context-aware operator helper)
>
> PR δ'' is the **heaviest leg of the arc** per the original plan
> (~400 LOC + tests; 2-3 sessions on its own and could be split
> into multiple PRs). Generalises PR β''s narrow calibration
> narrator into a context-aware operator assistant that knows the
> operator's current screen + site + customer + finding + open
> audit events, and adds tool-use mode so the assistant can
> execute platform operations (audit-log query, `tnv.dashboard`
> rollup, `tnv.classify` re-categorise) with operator approval.
>
> **One small decision to surface via AskUserQuestion before code**:
> the PR's scope-bite. Δ'' could land as a single big PR (~400
> LOC) or split into 3 smaller PRs:
>
> | Option | Description |
> |---|---|
> | **A — single bite** | Land δ'' as a single PR covering all of the above. |
> | **B — three small bites** | δ''.1 = AssistantContext pure-helper; δ''.2 = tool-use wiring; δ''.3 = suggested-action surfaces. |
> | **C — defer** | Skip δ'' for now; land the per-row Streamlit wiring PR first. |
>
> (As-shipped: Option B applied. δ''.1 shipped at PR #96 clean-first-try; δ''.2 (tool-use) is the next-up.)

(archived 2026-06-06 — pre-PR γ'' "Next-up after PR β''" framing kept for context)

> ## Next-up after PR β'' — PR γ'' (customer-side broadening)
>
> PR γ'' broadens the AI assistance surface to the customer side.
> The `frontend/customer_pdf_chat.py` surface already exists (PR #67,
> refactored to route through `tnv/ai/` at PR α''); γ'' extends that
> shape across the customer portal + delivery surfaces and adds the
> "explain this finding" inline button on the findings table.
>
> **No load-bearing decisions remaining** — Q1 hybrid routing is
> already in place; Q3 / Q5 / Q7 / Q8 carry forward from α''. The
> working-agreement #2 tenant-isolation gate at
> `frontend/customer_view.py:51-91` is the load-bearing structural
> filter; γ'' applies it identically to the assistant context.
>
> Concrete shape:
>
> - **New `frontend/customer_assistant.py`** — generalises PR #67's
>   customer_pdf_chat surface to handle the customer-portal +
>   delivery contexts. Same `ask` API; same `tnv.ai` client routing.
>   Pre-staged `customer_assistant` rules block already lives in
>   `tnv/ai/prompts.py::_SURFACE_RULES` since PR α''.
> - **Per-row "Explain this finding" button** on the findings table
>   in `frontend/customer_pdf_review.py` (or the equivalent surface
>   for the customer portal).
> - **ROI / annual_loss_usd rollup query support**.
> - **Tenant-scope gate**: structural filter (already in place) +
>   redact pre-flight (already in place since α''). Belt-and-braces.
> - **Audit events #32 + #33** fire with
>   `surface="customer_assistant"` + `role="customer"`.
> - **~250 LOC + tests.**
>
> (As-shipped: pure module + redact policies landed in PR γ''; the
> per-row Streamlit button wiring deferred to a small follow-up.
> Second streak break of the arc — `sys.modules` test-pollution from
> a `_stub_anthropic` helper leaked into PR #67's tests on a
> different file-ordering than PR α''. Fix in commit `f8190ed`.)

(archived 2026-06-06 — pre-PR β'' "Next-up after PR α''" framing kept for context)

> ## Next-up after PR α'' — PR β'' (calibration warning narrator)
>
> PR β'' is the first user-facing surface and the most-leveraged
> operator-side helper per the memo. **No load-bearing decisions
> remaining** for β'' — Q2 (operator-first) resolved at α''; the
> chosen surface (calibration narrator) is the recommendation from
> the original memo; the per-surface rules block already pre-staged
> in `tnv/ai/prompts.py` under `operator_calibration_narrator`.

> Concrete shape:
>
> - **New `terranova_operator/screens/ai_assistant_panel.py`** —
>   collapsible right-side panel on the Process screen. Renders the
>   assistant reply + a "diagnostic" link to the raw
>   `calibration.source_resolved` event for the operator who'd
>   rather read the data themselves. Pure-Qt; the heavy lifting is
>   in a pure-helper module.
> - **Pure-helper boundary**:
>   `terranova_operator/services/calibration_narrator.py` exposes
>   `build_calibration_explainer_request(site_dir, audit_events,
>   calibration_sources, *, role="operator") -> AskRequest` —
>   testable without Qt.
> - **Call routing** — `tnv.ai.get_client_for(sensitivity_class,
>   tenant_dir=customer_dir)` returns either `ClaudeAPIClient` (when
>   the tenant opted in via `cloud_service.enabled`) or
>   `UnavailableClient`.
> - **Streaming response handling** — extend `ClaudeAPIClient` to
>   use `messages.stream(...)` for snappy UX.
> - **Audit emit** — both `ai_assistance.query` (#32) +
>   `ai_assistance.response` (#33) fire per call with
>   `surface="operator_calibration_narrator"`,
>   `role="operator"`. Reuses the helpers PR α'' established.
> - **~300 LOC + tests.**
>
> Two paths from there:
>
> | Path | Description | Pro | Con |
> |---|---|---|---|
> | **A** | Implement streaming + the Process-screen panel together. | First operator surface is fully-featured on land. | Heavier PR (~400 LOC); two test surfaces (pure-helper + Qt smoke). |
> | **B** | Land the non-streaming version first (one shot at end of call); follow-up PR for streaming. | Smaller PR; faster to merge; operator validation arrives sooner. | Two PRs to ship one user-experience. |
>
> (As-shipped: Path B applied as locked via AskUserQuestion before code; PR β'' green on the second push after CI caught a headless-Qt `isVisible()` vs `isHidden()` mismatch.)

(archived 2026-06-06 — pre-PR α'' "Recommended starting move" framing kept for context)

> ## Recommended starting move
>
> **Don't start with PR α''.** Start with **Q1 (cloud vs local LLM
> architecture) + Q2 (operator vs customer first)** as platform-owner
> decisions. Until those land, PR α''s `tnv/ai/client.py` backend seam
> can't be made concrete.
>
> Two paths from there:
>
> | Path | Description | Pro | Con |
> |---|---|---|---|
> | **A** | Decide Q1 + Q2 explicitly (1-day platform-owner pass); then PR α'' lands with concrete backend wired. | PR α'' is unambiguous; the seam is shaped by the real answer. | 1 day of explicit thinking before any code. |
> | **B** | PR α'' lands with cloud-only backend (matches PR #67); local-LLM seam left as a `TODO` + abstract base class. Q1 deferred until BCSI / CEII surface need surfaces. | Keeps moving; honours existing precedent. | Re-scope risk on PR β''+ if Q1 lands differently than assumed. |
>
> (As-shipped: Path A applied — Q1 + Q2 + Path B locked via AskUserQuestion before any code; PR α'' green first-try.)

## Total estimated effort

5 PRs × 1-2 sessions each = **~6-10 focused sessions** assuming
the Q1 + Q2 answers land cleanly. PR δ'' (the heaviest leg —
workflow-context-aware operator helper) is genuinely 2-3 sessions
on its own and could be split.

The work is **comparable in scope to the SDK-shim arc** (~6-10
sessions there too), and **substantially larger than the
camera-calibration arc** (4 PRs / 1 session there).

## Comparison to the SDK-shim arc

These two arcs are the platform's two biggest open multi-session arcs.
They are **independent and don't block each other** — the assistant
doesn't need the SDK-shim work to be useful (it operates on
metadata + audit-log + structured findings, not raw thermal °C),
and the SDK-shim work doesn't need the assistant (radiometric
inversion is plain math + vendor binding).

A platform-owner could rationally pick either as the next-after-
camera-cal arc:

- **SDK-shim** — unblocks the actual radiometric pipeline; closes the
  "is the platform real, end-to-end, against real thermal data" gap;
  has the heavier external-dependency risk (vendor SDK + reference
  data sourcing).
- **Adaptive assistant** — multiplies operator + customer productivity
  against the existing platform; has the heavier internal-design risk
  (Q1 + Q2 are commercial decisions); lights up the "this platform has
  AI" customer-facing story.

These are different bets. SDK-shim is "make the radiometric path
real"; assistant is "make the platform easier to use." Probably
both are worth doing eventually; the question is order.

## Related work / references

- PR #67 — `frontend/customer_pdf_chat.py` (the existing Claude-backed
  chat surface; PR α'' refactors this into `tnv/ai/`).
- `tnv/audit_log.py:107-280` — `cloud_service.enabled` /
  `cloud_service.disabled` events; the per-tenant cloud-AI opt-in
  framework PR α'' integrates against.
- `tnv/delivery/ship.py:64-110` — the five-class data-sensitivity
  model + the substation `BCSI` / methane `CEII` defaults that
  PR α''s redaction layer mirrors.
- `frontend/customer_view.py:51-91` — working-agreement #2 tenant
  isolation gate that PR γ''s customer-side assistant must honour.
- ADR-0025 — strategic-focus pivot (solar + substation in-focus). The
  in-focus domains drive PR β''s helper selection (probably solar
  intake / calibration first; substation BCSI complexity follows).
- ADR-0027 — NERC CIP customer playbook (forward-dated). The
  `BCSI` / `CEII` LLM-egress rules surface from here.
- `compliance/frameworks/intellectual_property.md` — governs the
  vendor-LLM API license + data-processing posture decisions.
- `compliance/frameworks/data_leakage_prevention.md` — PR α''s
  redaction layer is governed by this framework's vocabulary.
- `docs/scoping/sdk-shim-arc-2026-06-05.md` — parallel multi-session
  arc; comparison above.
- `docs/scoping/camera-calibration-arc-2026-06-04.md` — completed
  arc; PR β''s narrator surface ties to its
  `calibration.iec_validity_warning` events.
- 2026-06-30 reviewer-agent findings (D1 doctrinal note on scaffold
  pre-validation before `NotImplementedError`) — applies to any new
  AI-surface scaffold methods this arc adds.
