# AGENTS.md — instructions for Codex CLI and other non-Claude agents

**Read `CLAUDE.md` first.** It is the canonical agent context for this repo: what the
platform does, the architectural shape, and the nine working agreements every agent
follows. Everything in it applies to you. This file only adds what differs when the
agent is not Claude Code.

## What does not exist here for you

- The **agent roster** in `CLAUDE.md` (`architect`, `cv-ml`, `thermography`, `reviewer`,
  ...) names Claude Code subagents defined under `.claude/agents/`. You cannot call them.
  Where `CLAUDE.md` says "run `reviewer` before declaring work done", do the review
  yourself: a security pass and a correctness pass, written up in the PR body.
- The owner's Claude Code memory store is not in this repo. The portable record of
  platform state is `docs/scoping/*.md` (one memo per multi-PR arc, each with a Status
  header) and `docs/adr/*`. Open the relevant memo before proposing work; many obvious
  ideas were tried and refuted, and the memo says so.

## Hard rules that have already failed once

1. **Never `git add -A` or `git add .`** Real customer flights live under `sites/` and
   real customer records under `customers/`. Both are gitignored with named fixture
   re-admits, but the only thing that stopped a confidential commit on 2026-08-07 was a
   timeout. Stage files by name. Confidentiality basis: ADR-0032.
2. **Substation imagery is NERC-CIP BCSI.** Do not move it, summarise it into a prompt,
   or copy it outside the repo's storage paths.
3. **Secrets are never in a prompt.** `~/.tnv/delivery.toml`, Render `DATABASE_URL`,
   Clerk keys, S3 keys. If a task needs one, say so and stop.
4. **Verify a premise before building on it.** Open the file, run the test, read the
   number's source. A gate whose failure path returns the value that means "fine" is a
   bug, not a default. A test that compares output to itself passes under the bug.
5. **A customer-facing number is wrong invisibly.** Any field that reaches a report,
   quote, or invoice gets a test that would fail if the number were fabricated or zero.
   Counts and their money are each other's test.
6. **When a spec says block, raise.** A typed exception, not a warning and continue.
7. **One PR per discrete piece of customer value**, roughly 300–450 lines plus tests.
   No while-I'm-here changes.

## Working in this repo

- Python entry point is the `tnv` CLI (`tnv/`); the desktop operator app is
  `terranova_operator/` (PySide6); the SaaS is `terranova/backend` (FastAPI, Alembic)
  and `terranova/frontend` (Next.js, Playwright e2e). The top-level `frontend/` is a
  separate read-only Streamlit review UI. Thermal/ML work lives in `thermography/`
  and `ml/`.
- Tests: `pytest` from the repo root. Each concurrent backend pytest run needs its OWN
  database; two runs on one DB deadlock silently.
- Before committing anything that touched the demo bundle, restore it:
  `git checkout -- sites/permian-demo-block-a-2026-05-18/deliverable/`.
- Default branch `main` is fast-forward only. Never force-push. Open a PR; the owner
  merges.
- Machine-local notes (MCP server keys, hook behaviour) are in `CLAUDE.local.md`, which
  is not committed. Read it if present; do not copy from it into tracked files.
