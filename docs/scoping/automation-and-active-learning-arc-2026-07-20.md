# Scoping — one-command inspection pipeline + active-learning loop

**Status:** **SCOPED 2026-07-20 — devising the way; not yet built.** Decisions below
are proposals with recommendations. **Domain:** local operator platform
(`terranova_operator/` Qt GUI + `tnv/` CLI), with a bridge to the eval/ML side
(`ml/eval/solar/thermal/`). **Not** the SaaS web app (that is a separate delivery
channel; see "Out of scope").

## Objective

Two operator goals, which turn out to be one system:

1. **One action, SD card → delivered report.** Today the operator drives ~3 separate
   steps (ingest, process, deliver). Collapse the automatable span into a single GUI
   action, gate-aware, with readable errors.
2. **Active learning** — when a flight surfaces an anomaly the detector cannot
   confidently identify, capture it, have the operator adjudicate it, and feed it back
   into the model. Every inspection makes the next detector better.

## Why the two halves are one system

The platform already has a **publishability gate** (`tnv/analyze.py`, PR #377): a
non-`prod` `SolarDetection.model_version` reroutes the export to
`deliverable_unpublishable/` instead of the customer. **That gate is the fork that
unifies both goals:**

- Detector is `prod` → the one-command pipeline **delivers to the customer**.
- Detector is not `prod` (true today — 1.4% precision on real data, see
  [`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md)) → the same pipeline routes detections to **review**,
  which *is* the active-learning capture step.

So: **the one-command pipeline feeds the learning loop until the detector earns its way
past the gate, then the same pipeline delivers to customers.** Nothing is wasted; the
automation is worth building now even though the detector is not yet usable.

## Grounded current state (from the 2026-07-20 operational survey)

**Already built — do NOT redo:**
- The pipeline stages exist as GUI **workers**: `ingest_worker`, `process_worker`
  (already chains **Detect → Analyze → Report**), `ship_worker` (customer-pdf + deliver).
- Wizard-driven atomic `customer.toml`/`site.toml` writes; aircraft-serial calibration
  autofill; customer→site→preflight defaults cascade.
- Deploy/migrate/backup/report-worker (SaaS side) are automated.
- **The landed gold set + pixel eval benchmark** (`ml/eval/solar/thermal/gold_sets/`,
  PR #419) — the substrate the learning loop grows and scores against.

**The real gap:** no orchestrator chains the full lifecycle. `process_worker` stops at
Report; **Deliver is a separate step**; **Ingest is deliberately separate** (to catch
EXIF/parity failures before a wasted detect run).

## Hard constraints (these shape every choice below)

- **Strategic Priority #2 — fresh-hire operator UX** ([`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md)):
  GUI-first for every operator workflow; **no env vars in the daily flow**; no "open a
  terminal"; readable errors, never stack traces. Any automation ships as a **GUI action**
  with GUI config; the CLI is a power-user shim only.
- **The 11-doc pin** (`tests/test_operator_docs_gui_first.py`): operator docs are pinned
  to exactly 11 files and must be GUI-first (no `python -m tnv`). Every new operator
  surface needs a GUI-first walkthrough **and** a deliberate update to that test.
- **Publishability gate is the safety net** — the automated pipeline must respect it and
  never ship non-`prod` detections.
- **No methane/agriculture automation** — stewardship-mode per ADR-0025.
- **Setup + pre-flight need human input** — customer/site data and IEC acquisition
  conditions cannot be invented; they stay as guided intake that *feeds* the one-command
  run. "One command from SD card" = for an already-set-up site, drop the card → get the
  bundle.
- **Delivery-credential debt:** `tnv/delivery` reads SMTP/S3 creds from **env vars** —
  a standing Priority-2 violation. Automating delivery must move this to a GUI config
  dialog (fix the debt, don't inherit it).

## Architecture

### Workstream A — the one-command pipeline
A new **full-lifecycle orchestrator** (a worker sequencing the existing workers), surfaced
as one GUI action ("Run inspection" on a configured site):

```
SD card ─▶ ingest (parity+EXIF gate) ─▶ pre-flight IEC gate ─▶ detect ─▶ analyze
        ─▶ report ─▶ [publishability gate] ─▶ customer-pdf + deliver   (if prod)
                                            └▶ review queue            (if not prod → Workstream B)
```
- Per-stage progress + cancel (reuse the `process_worker` pattern).
- **Stop-on-gate-failure with a readable error** ("thermal/visible frame count mismatch —
  reshoot" not a traceback).
- Power-user CLI shim: `tnv run <site_dir>` (collapsed under a Power-user block in docs).

### Workstream B — the active-learning loop
```
review queue ─▶ GUI adjudication panel (ΔT + aligned-RGB cards) ─▶ append to
   gold set + training corpus (geometry-only, provenance-stamped) ─▶ periodic retrain
   ─▶ auto-score via the landed benchmark ─▶ promote when it clears the gate
```
- **Reuse the gold-set adjudication surface** already proven this session (ΔT-contrast +
  RGB cards; the labelme/`gold_sets/` format and `adapt_labelme_gold_set.py`).
- **Trigger** ("an anomaly that hasn't been identified"): the current model's confidence
  is uninformative (max ~0.5), so a true novelty/uncertainty signal is its own sub-problem.
  **Build the loop with a crude trigger first** (all flagged modules, or ΔT-ranked), sharpen
  as the corpus grows. The plumbing is valuable immediately; the smart trigger is not a gate.
- **This is the path out of the arc's dead end:** the whole train-detectors arc concluded
  that no detector is buildable without real field-defect labels at scale. This loop is the
  mechanism that accumulates them, one flight at a time.

## Phased bites (small-bite PRs)

**A1** — orchestrator worker: chain ingest → process → deliver behind one GUI action;
gate-aware stop; readable errors; `tnv run` CLI shim. *(No new ML.)*
**A2** — move delivery credentials from env vars to a GUI config dialog (Priority-2 debt).
**A3** *(optional)* — close the last terminal-only step: mission-template KML GUI; consider
paper-intake OCR → wizard prefill.

**B1** — capture: after a run, collect flagged/unpublishable detections into a review queue.
**B2** — adjudicate: GUI panel (ΔT + aligned-RGB cards) → append to `gold_sets/` + a training
corpus, geometry-only, provenance-stamped; auto-grows the benchmark.
**B3** — learn: scheduled retrain on the growing corpus + auto-score via the benchmark; track
precision/recall over time; promote past the gate when it clears.

**Docs (the second half of the ask):** each new GUI surface gets a GUI-first walkthrough and
a deliberate 11-doc-pin update; `daily-workflow.md` updated to the one-command flow.

**Recommended order:** A1 → B1 → B2 (unblocks the flywheel) → A2 → B3 → A3. A1 is the biggest
toil win and has no ML dependency; B1/B2 start accumulating labels immediately.

## Open questions / decisions for the owner

1. **Retrain cadence + compute** (B3): on-laptop CPU (as this session's training ran) or a
   cloud step? Scheduled or manual-trigger?
2. **Review persona:** is adjudication the solo owner's job (Qt GUI), or does it belong in the
   SaaS review UI (the Streamlit `frontend/app.py` referenced in the gold-set memo)?
3. **How "one command" handles setup:** a fully guided new-inspection flow (intake wizards →
   run) as one screen, or keep setup separate and automate only ingest→deliver?
4. **Deliverable framing while the detector is sub-prod:** does the one-command pipeline ever
   deliver a customer report on this class of data (as "clean inspection"), or is delivery
   hard-gated on `prod` until the loop earns it?

## Out of scope
- SaaS web-app automation (separate channel; bridging local deliverable → SaaS report record
  is its own later arc).
- methane / agriculture (stewardship-mode).
- The novelty/uncertainty *model* (a research sub-problem; the loop works without it first).

See [`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md), [`train-detectors-arc-2026-07-13.md`](train-detectors-arc-2026-07-13.md),
[`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md).
