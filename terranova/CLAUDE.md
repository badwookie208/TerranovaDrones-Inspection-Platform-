# CLAUDE.md

This file is the entry point for AI coding agents working on the Terranova codebase.

## Read These In Order

1. `README.md` — what the product is, who it's for, tech stack
2. `docs/ARCHITECTURE.md` — system design, schema, conventions
3. `docs/BUILD_LOG.md` — what's been built, what's broken, current state
4. `docs/GLOSSARY.md` — solar domain vocabulary you need to write good code
5. The specific prompt in `/prompts/` for your current task

## Rules of Engagement

### Match existing patterns
The codebase has chosen patterns for auth (Clerk), DB access (SQLAlchemy 2 async), state (TanStack Query), UI (shadcn/ui). Don't introduce alternatives. If you think a new library is justified, surface the question instead of adding it.

### Multi-tenancy is sacred
Every DB query touching customer data scopes by `organization_id`. The middleware injects this. If you write a query that doesn't filter by org, you've created a security bug. No exceptions.

### Verticals are generic in schema, specific in services
Solar is v1. Substation, oil & gas, agriculture are parked. The data model is intentionally generic to support all of them later. Resist adding solar-only columns. Vertical logic lives in `app/services/`, not in tables.

### Dollars matter more than metrics
Every defect carries `estimated_annual_loss_usd`. Every report leads with money. The user is an asset manager who thinks in dollars. Match that mental model in code, copy, and UI.

### Rule-based, not LLM-based, for correlation
The inverter correlation engine (`app/services/correlation_rules.py`) is intentionally deterministic. Enterprise customers need explainable findings. Do not replace with an LLM call or black-box model without explicit founder approval.

### Don't roll your own auth
Clerk handles it. Backend verifies JWTs. If you find yourself writing password hashing, session storage, or login forms, stop and ask.

### Reports are immutable
Generating a report creates a new versioned PDF. Never overwrite. Customers reference reports months later.

## Working Style

- Run tests before declaring a task complete
- Update `docs/BUILD_LOG.md` after every meaningful change with a one-paragraph entry
- Match the file structure described in ARCHITECTURE.md
- Type everything. Python: type hints. TypeScript: strict mode, no `any`
- Async by default in Python
- Don't comment out code; delete it (git remembers)
- If a prompt is ambiguous, ask. Don't guess on architectural decisions

## Constraints

- Don't touch `/parked/` directories — those are deferred verticals
- Don't add new top-level dependencies without justification in the PR
- Don't generate placeholder data in production code paths (only in `/backend/app/scripts/seed_dev.py`)
- Don't bypass the migration system — schema changes go through Alembic

## When You're Stuck

- Re-read ARCHITECTURE.md
- Check BUILD_LOG.md for relevant prior work
- Search the codebase for similar patterns before inventing new ones
- Surface the question to the human reviewer rather than guessing

## Glossary Quick Hits (full list in `docs/GLOSSARY.md`)

- **Module:** a single solar panel
- **String:** a series-connected set of modules feeding one combiner input
- **Combiner:** combines multiple strings, outputs to inverter
- **Inverter:** converts DC to AC
- **Bypass diode:** routes current around a shaded/failed cell group
- **PID:** Potential Induced Degradation, a degradation pattern
- **R-JPEG:** radiometric JPEG, DJI thermal format with embedded temperatures
- **GSD:** Ground Sampling Distance, cm per pixel
- **AGL:** Above Ground Level (altitude reference for drone flights)
- **IEC 62446-3:** the standard for outdoor IR thermography of PV modules
