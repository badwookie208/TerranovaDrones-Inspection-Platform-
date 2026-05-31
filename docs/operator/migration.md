# Operator HMI migration — PS1 wizards → desktop GUI

**Status:** active as of 2026-05-31 (PRs #30, #31, #32, #33, #34, #35, #36, and this one).

The office operator's primary workflow surface is now the **Terranova
Operator** desktop GUI (`bin/launch_operator.pyw`, Start Menu shortcut
created by `install.ps1`). The `bin/tnv-*.ps1` wizards are not deleted —
they're demoted to "advanced / devops" status.

## What moved to the GUI

These flows are end-to-end runnable from the desktop app and should be
the operator's default path:

| Old (PS1 wizard) | New (GUI tab / page) |
|---|---|
| `bin/tnv-new-customer.ps1` | Customers tab → New (lands in a future PR; read+view is shipped) |
| `bin/tnv-new-site.ps1` | New inspection wizard → Customer & site page |
| `bin/tnv-ingest.ps1` | New inspection wizard → Ingest page |
| `bin/tnv-ingest-scrub.ps1` | New inspection wizard → Validate page |
| `bin/tnv-detect.ps1` | New inspection wizard → Process page |
| Manual `python -m tnv.dashboard` | Dashboard tab |
| Manual `tail -f .../audit_log.jsonl` | Audit tab |
| Manual `explorer sites/<id>/deliverable` | Wizard → Deliver page |

## What stays in PS1 (advanced / devops)

These are kept on disk and still callable from a PowerShell prompt
when the operator needs them. They are intentionally **not** surfaced
in the GUI — they're maintenance tooling, not part of the per-flight
workflow:

| Script | What it does |
|---|---|
| `bin/tnv-test.ps1` | Run the pytest suite in the repo venv |
| `bin/tnv-review.ps1` | Open the detection review UI (Streamlit, `frontend/app.py`) |
| `bin/tnv-sca-scan.ps1` | pip-audit + emit `dependency.cve_found` audit events |
| `bin/tnv-audit-tail.ps1` | Plain-text tail of a site's audit log (CLI fallback) |
| `bin/tnv-emit-change.ps1` | Emit a `change.merged` audit event after a manual merge |
| `bin/install-git-hooks.ps1` | One-time install of the post-commit hook |

If you find yourself reaching for one of these regularly in the
per-flight workflow, that's a signal it should get a GUI surface — open
an issue.

## Customer-side delivery (still PS1 in v1.0)

The wizard's Deliver page opens the local `sites/<id>/deliverable/`
folder; pushing the bundle to the customer (signed link, email, SFTP,
customer portal) stays in the corresponding `bin/tnv-customer-*.ps1`
scripts for v1.0. Promotion to the GUI is a separate scoped PR after
the rest of the HMI arc settles.

## Frontend (terranova/frontend/)

The web frontend (Clerk auth + Mapbox tile cache, Playwright e2e) is
the **customer-facing** surface, not the operator surface. The
operator GUI does not duplicate it; the two products are intentionally
separate:

- **terranova_operator/** — Python + PySide6, runs on the office
  laptop, single user, local-first.
- **terranova/frontend/** — Next.js + Clerk, runs on the customer's
  browser, multi-tenant, cloud-shaped.

## Where to file friction

If the GUI is missing an affordance the PS1 wizards had, the right
move is to keep using the PS1 wizard *and* file an issue describing
what you tried to do; that becomes the spec for the next operator-PR.
The GUI is built on the same `tnv/` modules the PS1 wizards call, so
adding the missing affordance is usually a one-screen change.
