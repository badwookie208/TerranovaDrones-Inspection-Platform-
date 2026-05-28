# Prompt 01 — Repo Consolidation Audit

**When to run:** After Prompt 00, before any new code.
**Purpose:** Inventory existing code from prior parallel agents and identify what to keep, refactor, delete, or park.

---

The current repo has been worked on by multiple parallel agents and likely has inconsistencies. Before we add new code, audit what exists.

Walk through the current codebase and produce CONSOLIDATION_REPORT.md that lists:

1. All Python files in /backend and what each one does in one sentence
2. All TypeScript/React files in /frontend and what each does in one sentence
3. Duplicates: any functionality implemented more than once (e.g., two auth implementations, two DB connection patterns)
4. Inconsistencies: places where different files use different patterns for the same thing (e.g., error handling, naming, ORM usage)
5. Stub/scaffold code that's not actually wired up
6. Code specifically related to substation, oil & gas, or agriculture verticals (we're parking these)
7. Code that depends on libraries not in requirements.txt or package.json
8. Anything that looks broken, half-finished, or risky

For each issue, recommend: KEEP / REFACTOR / DELETE / PARK (move to /parked directory).

Do not make any changes yet. Just produce the report.

## Acceptance criteria
- CONSOLIDATION_REPORT.md exists at /docs/CONSOLIDATION_REPORT.md
- Every file in /backend and /frontend is accounted for
- Each issue has a clear recommendation
- No code changes made yet
