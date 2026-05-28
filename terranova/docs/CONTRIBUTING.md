# Contributing

## Branching

- `main` — always deployable. Direct commits prohibited.
- `feature/short-description` — new features
- `fix/short-description` — bug fixes
- `chore/short-description` — refactors, dependency bumps, etc.

## Commit Messages

Use [Conventional Commits](https://www.conventionalcommits.org/):

```
feat: add inverter correlation endpoint
fix: handle missing GPS in Terra export
chore: bump fastapi to 0.110
docs: expand glossary with BOS terms
test: cover bulk-defect-update edge cases
refactor: extract asset hierarchy traversal to service
```

Body (optional) explains *why*, not *what* — the diff shows what.

## Pull Requests

### Required for every PR

- [ ] Description: what changed, why, and any non-obvious decisions
- [ ] Linked issue or prompt reference (e.g., "implements prompts/04")
- [ ] Tests added or updated
- [ ] Migrations included if schema changed
- [ ] BUILD_LOG.md updated with a new entry
- [ ] CI passing (lint, type-check, tests)
- [ ] Self-review completed (look at the diff yourself first)

### PR Template

```markdown
## What
Brief description of the change.

## Why
What problem does this solve? What's the user-facing impact?

## How
Non-obvious technical decisions. Skip if straightforward.

## Testing
- [ ] Tests added/updated
- [ ] Manually verified: <steps>

## Migration
- [ ] No schema changes
- [ ] Schema changes (migration included)

## Breaking changes
- [ ] None
- [ ] Yes — describe and document migration path
```

## Code Review

### Reviewer responsibilities

- Read the description before the diff
- Verify the change matches ARCHITECTURE.md
- Check multi-tenancy: any new query touching customer data scoped by org_id?
- Check error handling: does it follow the structured error format?
- Check tests: do they cover the failure paths, not just the happy path?
- Run it locally if it's non-trivial

### Author responsibilities

- Respond to comments, don't just resolve them
- Push fixes as separate commits during review (squash on merge)
- Don't force-push after review starts unless rebasing on main

### Approval

- One approval from a maintainer (or founder)
- For AI-agent-generated PRs: explicit human reviewer required, no auto-merge
- Approval expires if main moves significantly — re-request review

## Adding a New API Endpoint

1. Route in `backend/app/api/v1/<resource>.py`
2. Request/response models in `backend/app/schemas/<resource>.py` (Pydantic)
3. Business logic in `backend/app/services/<resource>_service.py`
4. Test in `backend/tests/api/test_<resource>.py`
5. Frontend type regenerated via `npm run gen:types`
6. Update API docs surface (OpenAPI auto-generates, but check the description)

## Adding a New Defect Type

1. Add to `backend/alembic/versions/<next>_add_defect_type.py` as a data migration
2. If solar, add to the seed list pattern in 0002
3. If new vertical, also add the vertical to the enum
4. Update correlation rules in `backend/app/services/correlation_rules.py` if the type warrants a new rule
5. Update GLOSSARY.md
6. Add fixtures for tests

## Adding a New Vertical

Don't, unless explicitly approved. The current verticals (solar v1; substation, oil & gas, agriculture parked) cover the roadmap through 2027.

If adding one is approved:
1. Vertical added to `VerticalType` enum (migration)
2. Defect taxonomy seeded for the vertical (migration)
3. Vertical-specific services in `backend/app/services/verticals/<name>/`
4. Frontend vertical-aware components in `frontend/src/components/verticals/<name>/`
5. Correlation rules extended (likely a separate rule module)
6. Documentation: glossary entries, architecture doc updates

## AI-Agent Workflow

When an AI agent (Claude Code, Cursor, etc.) is doing the work:

1. The human sets the prompt and context (referring to `/prompts/`)
2. The agent reads CLAUDE.md, ARCHITECTURE.md, BUILD_LOG.md, and the relevant prompt before writing code
3. The agent produces a PR with the same checklist as a human PR
4. The human reviews the PR with extra scrutiny on:
   - Multi-tenancy enforcement
   - Architectural consistency with existing patterns
   - Subtle bugs that look right at a glance
   - Test quality (agents often write tests that pass by tautology)
5. The agent updates BUILD_LOG.md
6. The human merges

Cap concurrent agents at 2–3 working on non-overlapping scope.

## Style

- Python: Black (line length 100), Ruff with default rules
- TypeScript: Prettier (default config), ESLint with Next.js rules
- HTML/CSS in reports: hand-written, no formatter (intentional)
- Markdown: no enforced formatter, but keep it readable
