# Adaptive AI assistant arc — scoping memo

**Status:** in flight. PR α'' open (foundation). Q1 resolved = **Option C** (hybrid: cloud for `public` + `farmer_confidential`; local LLM for `BCSI` + `CEII` + `pseudonymised`). Q2 resolved = **Option A** (operator-first launch: PR β'' = calibration narrator). Q3 / Q4 / Q5 / Q7 / Q8 applied at PR α'' as recommended in the original memo (per-tenant opt-in via `cloud_service.enabled` event; session-scoped memory matching PR #67; allow-list redaction per surface; JSON-in-system-prompt for α''–γ''; silent degradation to "AI assistance unavailable" on any backend failure).
**Date:** 2026-06-05 (memo); 2026-06-06 (Q1 + Q2 resolved + PR α'' starts)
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

### PR α'' — Shared assistance infrastructure (no new user-facing surface)

~250 lines + tests. **No user-facing change.** Foundation only.

- New `tnv/ai/` package: `client.py` (shared `ask` API matching PR #67's signature; swappable cloud / local backend keyed off `sensitivity_class`); `prompts.py` (role + classification system-prompt builders); `redact.py` (pre-flight PII / classified-content masking — same vocabulary as `tnv/delivery/ship.py`); `audit.py` (event-emit helpers).
- Refactor `frontend/customer_pdf_chat.py` to use `tnv/ai/`. Drop-in — same public surface, same tests pass.
- Two new audit events: `ai_assistance.query` (info, every call) carries `surface` / `role` / `sensitivity_class` / `prompt_token_count` / `backend` (`"claude_api"` / `"local_llm"`); `ai_assistance.response` (info, every successful call) carries `response_token_count` / `latency_ms` / `model_version`. Both added to `KNOWN_EVENT_TYPES` + `test_invariants` narrative per the drift-guard discipline.
- Per-tenant `cloud_service.enabled` integration — calls fail fast (with a "tenant has not enabled cloud AI" message) when the tenant hasn't opted in.
- Tests follow PR β-of-camera-cal's pattern (small pure helpers + boundary mocks; no real Anthropic API calls in CI).

### PR β'' — First operator-side helper (chosen Q2 dictates which)

~300 lines + tests. **First user-facing surface.**

Pick the most-leveraged operator-side helper from the "could help on" list above. **Recommend: calibration warning narrator** — narrowest scope, highest signal-per-LOC, ties directly to the camera-cal arc just shipped. The audit log already has `calibration.iec_validity_warning` events; the helper reads them + the resolved sources + writes a plain-language explanation in a side panel on the Process screen.

- New `terranova_operator/screens/ai_assistant_panel.py` — collapsible right-side panel on the Process screen.
- Pure-helper boundary (PR β-of-camera-cal pattern): `_build_calibration_explainer_prompt(audit_events, calibration_sources)` is testable without Qt.
- Streaming response handling via `messages.stream(...)` for snappy UX.
- Failure mode: assistant down → panel shows "AI assistance unavailable" + a "diagnostic" link to the raw `calibration.source_resolved` event. Operator workflow never blocks on the assistant.

### PR γ'' — Customer-side broadening (extend PR #67's surface)

~200 lines + tests.

- Extend `frontend/customer_pdf_chat.py` to a broader `frontend/customer_assistant.py` covering the customer-portal + delivery surfaces, not just the customer-PDF review view.
- New "explain this finding" inline button on every row of `review_data.py`'s findings table.
- ROI / annual_loss_usd rollup query support — assistant pulls from the structured findings exactly as PR #67 does today.
- Customer auth-tenant filter — assistant context-scope honours `frontend/customer_view.py:51-91`'s working-agreement #2 tenant gate. Tenant A's customer can never see tenant B's data even by prompting for it; redact pre-flight + structural filter.

### PR δ'' — Workflow-context-aware operator helper

~400 lines + tests. **Heaviest leg.**

- Generalise PR β''s narrow narrator to a context-aware assistant that knows the operator's current screen / site / customer / finding / open audit events.
- New `terranova_operator/services/assistant_context.py` — builds the per-query context payload from the current `MainWindow` state.
- Suggested-action surfaces: "your last run had 3 P0 findings — draft the customer email for those?" (operator approves before send).
- Streamlit equivalent on the operator-Streamlit side if that surface still gets traffic.
- Tool-use mode (`messages.create(... tools=[...])`) for the operations the assistant should be able to execute — `tnv.dashboard` query, audit-log read, `tnv.classify` re-categorise. Each tool call is audit-logged separately.

### PR ε'' — Memory + personalization + per-tenant fine-tune

~300 lines + tests. **Optional / customer-validation-driven.**

- Per-user style / verbosity preferences stored under `customers/<slug>/<user_id>/assistant_prefs.toml`.
- Per-tenant prompt customisation (e.g. tenant's preferred technical depth).
- Audit-event-mining for proactive suggestions ("your last 5 sites all had the same calibration warning — want to update your default emissivity?").
- Defer until PR β''-δ'' usage data tells us what personalization is actually worth.

## Open scope questions — decide before PR α'' lands

1. **Cloud vs local LLM** — the load-bearing question. Recommend hybrid (cloud-only for `public` + `farmer_confidential`; local for `BCSI` + `CEII` + `pseudonymised`) but it depends on (a) whether we have an operator-laptop GPU floor, and (b) whether a partnership-DPA with Anthropic is on the table for the sensitive classes. Without an answer here PR α'' can't make the backend seam concrete.
2. **Operator-first or customer-first launch order** — recommend operator-first (PR β''). Operator usage is internal; mistakes are recoverable; the learning loop is faster. Customer-side expansion (PR γ'') after operator validation. The PR #67 customer-PDF surface stays as-is in the meantime.
3. **Per-tenant opt-in or platform-default with per-tenant opt-out** — recommend opt-in via the existing `cloud_service.enabled` event. Matches the established cloud-service governance posture; customers explicitly accept.
4. **Memory architecture** — stateless (each query independent) / session-scoped (per-screen-visit) / persistent (per-user assistant memory). Recommend session-scoped for v1 (matches PR #67), persistent in PR ε''. Stateless is too dumb; persistent has GDPR + audit-log retention complexity that's not worth it before product-market fit.
5. **PII / classified-content masking strategy** — allow-list of fields that go to LLM (safer, more work) vs deny-list of fields that don't (easier, more leak risk). Recommend allow-list per surface — each helper declares exactly which JSON keys go to the LLM, the rest is filtered before the call.
6. **Per-tenant cost visibility** — how do tenants see what their assistant usage cost? Recommend a `ai_assistance.usage_billed` audit event aggregable per-tenant per-month. Mirror the existing `deliverable.egressed` event's per-tenant audit pattern.
7. **Tool-use vs JSON-context-in-system-prompt** — PR #67 used JSON-in-system-prompt (simple, works for <100 findings). Tool-use lets the model query the audit log + classify outputs directly (cleaner, scales better). Recommend JSON-in-prompt for PR α''-γ'', tool-use lands in PR δ'' where it actually pays rent.
8. **Failure-mode posture** — assistant down (Anthropic API outage, local model crash, env-var missing) means what? Recommend: assistant degrades silently to "AI assistance unavailable" + the surface still works without it. Operator workflows MUST NOT block on the assistant. Same posture as PR #67's `is_available()` gate.

## Recommended starting move

**Don't start with PR α''.** Start with **Q1 (cloud vs local LLM
architecture) + Q2 (operator vs customer first)** as platform-owner
decisions. Until those land, PR α''s `tnv/ai/client.py` backend seam
can't be made concrete.

Two paths from there:

| Path | Description | Pro | Con |
|---|---|---|---|
| **A** | Decide Q1 + Q2 explicitly (1-day platform-owner pass); then PR α'' lands with concrete backend wired. | PR α'' is unambiguous; the seam is shaped by the real answer. | 1 day of explicit thinking before any code. |
| **B** | PR α'' lands with cloud-only backend (matches PR #67); local-LLM seam left as a `TODO` + abstract base class. Q1 deferred until BCSI / CEII surface need surfaces. | Keeps moving; honours existing precedent. | Re-scope risk on PR β''+ if Q1 lands differently than assumed. | 

Path A is the conservative choice; Path B is the keep-moving choice.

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
