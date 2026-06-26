# Operator surface map

The platform has **four operator-facing surfaces** that have accumulated as the codebase grew. This page is the map across them: which surface is canonical for which workflow, when each one shipped, and when an older surface still gets you something the newer ones don't.

If you're new, the short version: **use the desktop GUI for day-to-day operator work; use `tnv <subcommand>` for scripted runs and headless tasks.** The two cover everything; the older surfaces are kept for back-compat and edge cases.

---

## The four surfaces

| Surface | Entry point | Status | Use when |
|---|---|---|---|
| **Qt desktop GUI** | Start Menu → "Terranova Operator" | Canonical for office workflow | Day-to-day office operator — customers, sites, audit log, pipeline runs |
| **Top-level launcher** | `bin\tnv.cmd <subcommand>` | Canonical for CLI | Scripted runs, CI, audit-dashboard queries, anything not yet wrapped in the GUI |
| **Per-module CLI** | `.\venv\Scripts\python.exe -m tnv.<subcommand>` | Still works, no banner | Debugging a specific module; force-importing one path |
| **Legacy PS1 wizards** | `.\bin\tnv-*.ps1` | Deprecated, deprecation banner on run | Existing muscle memory only — every PS1 wizard prints its replacement command on first run |

The Qt GUI and the launcher both call into the same `tnv.*` modules and emit the same audit events. A compliance reviewer can't tell from the audit log which surface ran a query other than from the `actor` field (the GUI uses `terranova_operator.<service>`, the CLI uses `tnv.<module>.cli`).

---

## Surface → workflow map

| Workflow | GUI | Launcher | Per-module | PS1 |
|---|---|---|---|---|
| Onboard customer | Customers → New | `tnv wizard customer` | `python -m tnv.wizard customer` | `bin\tnv-new-customer.ps1` |
| Scaffold solar site | New Inspection → Customer & site | `tnv wizard site` | `python -m tnv.wizard site` | `bin\tnv-new-site.ps1` |
| Scaffold substation | New Inspection → Customer & Site (vertical = Substation) | `tnv wizard substation` | `python -m tnv.wizard substation` | (none) |
| Generate mission template KML | (CLI only) | `tnv docs mission-template <site>` | `python -m tnv.docs.cli mission-template <site>` | (none) |
| Pre-flight gate | New Inspection → Pre-flight | `tnv wizard preflight <site>` | `python -m tnv.wizard preflight <site>` | (none) |
| Ingest SD card | New Inspection → Ingest | `tnv ingest <site>` | `python -m tnv.ingest <site>` | `bin\tnv-ingest.ps1` |
| Validate radiometric ortho | New Inspection → Validate | `tnv validate <path>` | `python -m tnv.validate <path>` | `bin\tnv-ingest-scrub.ps1` |
| Run solar detection | New Inspection → Process | `tnv detect <site>` | `python -m tnv.detect <site>` | `bin\tnv-detect.ps1` |
| Run substation pipeline | New Inspection → Process (after substation vertical scaffold) | `tnv substation <site>` | `python -m tnv.substation <site>` | `bin\tnv-substation.ps1` |
| Render customer PDF | New Inspection → Deliver | `tnv customer-pdf <site>` | `python -m tnv.customer_pdf <site>` | (manual) |
| Dispatch deliverable | New Inspection → Deliver | `tnv delivery <site>` | `python -m tnv.delivery <site>` | various `bin\tnv-customer-*.ps1` |
| Portfolio dashboard | Dashboard | `tnv dashboard` | `python -m tnv.dashboard` | (manual) |
| Audit log (single site) | Audit | `tnv audit-dashboard query` | `python -m tnv.audit_dashboard query` | `bin\tnv-audit-tail.ps1` (plain tail) |
| Audit log (cross-tenant + saved queries) | Audit → Cross-tenant toggle | `tnv audit-dashboard query --cross-tenant` | `python -m tnv.audit_dashboard query --cross-tenant` | (none) |
| Detection review UI (Streamlit) | (none) | (none) | (none) | `bin\tnv-review.ps1` |
| Run pytest suite | (none) | (none) | (none) | `bin\tnv-test.ps1` |
| Dependency CVE scan | (none) | (none) | (none) | `bin\tnv-sca-scan.ps1` |
| Install git hooks | (none) | (none) | (none) | `bin\install-git-hooks.ps1` |

The bottom four rows are deliberately PS1-only — they're devops / maintenance tooling, not per-flight operator workflow.

---

## When did each surface ship?

- **PS1 wizards** — 2025-Q4 through 2026-Q1. The original operator surface; one script per task.
- **Per-module CLI** — 2026-Q1 through 2026-Q2. As Python modules acquired argparse interfaces, operators could call them directly without the PS1 wrappers.
- **Qt desktop GUI** — 2026-05 (PRs #30 through #36). The operator HMI consolidating customers + sites + audit log into one window.
- **Top-level launcher** — 2026-06 (PR #137). `python -m tnv <subcommand>` flat mirror of `python -m tnv.<subcommand>` with a categorized interactive picker for `python -m tnv` bare-call.
- **`tnv.cmd` shim** — 2026-06 (newcomer-onboarding polish pass). Strips the `.\venv\Scripts\python.exe -m` prefix so operators type `tnv <subcommand>` instead.

---

## What about delivery push to the customer?

The wizard's Deliver page opens the local `sites/<id>/deliverable/` folder; pushing the bundle to the customer (signed link, email, SFTP, customer portal) runs through `tnv delivery` (or the equivalent per-channel `bin\tnv-customer-*.ps1` script for the v1.0 channels not yet promoted to the dispatcher). Both emit `delivery.dispatched` audit events.

## Customer-facing frontend vs operator GUI

The web frontend (`terranova/frontend/`, Next.js + Clerk + Mapbox) is the **customer-facing** surface, not the operator surface. The operator GUI does not duplicate it; the two products are intentionally separate:

- **`terranova_operator/`** — Python + PySide6, runs on the office laptop, single user, local-first.
- **`terranova/frontend/`** — Next.js + Clerk, runs on the customer's browser, multi-tenant, cloud-shaped.

## When the GUI is missing something the CLI has

The CLI surface is wider than the GUI — substation work, methane / agriculture pipelines, scripted detection runs, and some audit-dashboard features land in the CLI first and get a GUI wrapper later. If you find yourself reaching for a CLI command regularly that the GUI hasn't wrapped, file an issue describing the workflow — that's the spec for the next operator-PR. The GUI is built on the same `tnv/` modules the CLI calls, so adding the missing affordance is usually a one-screen change.

The 2026-06-14 operator-GUI parity arc (PRs #141 + #142 + #143) closed the three biggest gaps: audit-dashboard parity (saved queries, cross-tenant, nested `--details.<path>` filters, CSV export), customer-form schema parity (form grew from 4 active tabs to 11 covering all 10 wizard sections), and the stewardship-mode NAICS callout. A `test_service_covers_all_cli_subcommands` drift-guard now pins every public CLI audit-dashboard subcommand to a GUI handler so future CLI additions can't silently bypass the GUI.

## Where to file friction

If a surface is awkward for a workflow you do daily, the right move is to keep using the surface that works *and* file an issue describing what you tried to do. That becomes the spec for the next operator-PR.

## Historical: this page used to be a PS1 → GUI migration plan

Before 2026-06-14 this page was titled "Operator HMI migration — PS1 wizards → desktop GUI" and only documented one transition. The 2026-06-14 newcomer-onboarding polish pass rewrote it as the current four-surface map because the per-module CLI and the top-level launcher had landed in between and weren't documented anywhere central. The PS1-deprecation table from the original lives in the workflow grid above (the "PS1" column on each workflow row).
