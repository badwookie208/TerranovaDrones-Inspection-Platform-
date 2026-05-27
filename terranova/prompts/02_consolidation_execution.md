# Prompt 02 — Consolidation Execution

**When to run:** After CONSOLIDATION_REPORT.md is reviewed and approved.
**Purpose:** Execute the cleanup before building new features.

---

Based on CONSOLIDATION_REPORT.md, execute the changes:

1. Move all substation, oil & gas, and agriculture vertical code into /parked/{vertical_name}/ with a README explaining it's deferred until solar v1 ships
2. Delete or merge duplicate implementations, keeping the one that aligns with ARCHITECTURE.md
3. Standardize on the patterns defined in ARCHITECTURE.md: one auth, one DB connection, one error handler, one logging setup
4. Add missing dependencies to requirements.txt / package.json
5. Add a CLAUDE.md file at the repo root that summarizes architecture, conventions, and points to ARCHITECTURE.md, so future agent sessions have context

Show me a summary of changes after each major step before continuing. Don't proceed to the next step if a test fails or a change is risky — surface it to me.

## Acceptance criteria
- /parked/ directory exists with non-solar vertical code moved into it
- Single canonical implementation of: auth, DB connection, error handler, logger
- requirements.txt and package.json are complete and locked
- CLAUDE.md exists at repo root
- All existing tests still pass
- BUILD_LOG.md updated with a summary of what changed
