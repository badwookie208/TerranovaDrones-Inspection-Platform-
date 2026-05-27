# Consolidation Report

**Generated:** 2026-05-27 (Prompt 01)
**Scope:** Full audit of `/backend`, `/frontend`, `/ingestion`, `/ml`, `/shared`, `/infrastructure`, `/parked`, `/docs`, `/prompts`.
**Headline:** The repo is *much* thinner than the BUILD_LOG implies. There are no parallel-agent duplicates to resolve — only six code-bearing files exist. The real consolidation work is **closing gaps**, not picking winners between competing implementations.

---

## 1. Python files in `/backend` (4 files)

| Path | One-line purpose | Recommendation |
|------|------------------|----------------|
| `backend/app/db/models.py` | SQLAlchemy 2 async ORM declarations for all 10 tables (Organization, User, Site, Asset, Inspection, DefectType, Defect, InverterReading, Report, FeedbackSubmission) plus the five Postgres SAEnum types and a `TimestampMixin`. | **KEEP** (source of truth for schema) |
| `backend/app/services/correlation_rules.py` | Pure-function rule engine: takes a `CorrelationInput` (defect types, severity, string underperformance, weather flags) and a site-settings `ctx` dict, walks 7 ordered rules, returns a `CorrelationOutput` (priority, finding, recommended action, payback estimate). No DB I/O — meant to be called from a service. | **KEEP, REFACTOR** (see §4 — duplicates `DefectType` enum) |
| `backend/alembic/versions/0001_initial.py` | Creates the postgis extension, the five enum types, and all 10 tables with their indexes, FKs, and unique constraints. Mirrors `models.py`. | **KEEP** (but unrunnable — see §8) |
| `backend/alembic/versions/0002_seed_solar_defects.py` | Seeds the `defect_types` taxonomy table with 11 solar defect codes mapped to IEC 62446-3 sections. | **KEEP** |

### Non-Python backend files (2)
| Path | Purpose | Rec |
|------|---------|-----|
| `backend/app/reporting/templates/inspection_report.html` | Jinja2 template for the WeasyPrint PDF report: cover, executive summary with KPIs, site overview, per-critical-defect pages, production-correlation table, defect inventory, methodology. Uses Jinja filters `format_currency`, `format_pct`, `format_date`, `format_datetime`, `round`. | **KEEP** |
| `backend/app/reporting/templates/report.css` | Print-quality CSS for the template above: `@page` rules for Letter paper, typography, KPI grid, severity badges (sev-1…sev-5 color scale), table styles. | **KEEP** |

---

## 2. TypeScript / React files in `/frontend`

**None.** The `/frontend` directory does not exist on disk. Same for `/ingestion`, `/ml`, `/shared`, `/infrastructure`, and `/parked` — all referenced by `README.md` and `docs/ARCHITECTURE.md`, none actually present.

---

## 3. Duplicates (functionality implemented more than once)

### 3.1 `DefectType` enum — defined in two places
- **`backend/app/services/correlation_rules.py:23-34`** declares `class DefectType(str, Enum)` with 11 codes.
- **`backend/alembic/versions/0002_seed_solar_defects.py:17-40`** inserts the same 11 codes as rows into the `defect_types` taxonomy table.
- **`backend/app/db/models.py`** has *no* `DefectType` enum — it correctly uses the taxonomy table (`DefectType` Python class is the row model, not an enum).

The codes match exactly today (`hotspot_single`, `hotspot_multi`, `string_outage`, `bypass_diode`, `pid`, `cell_crack`, `soiling`, `vegetation`, `junction_box`, `disconnected`, `none_detected`), but there is no mechanism keeping them in sync. Adding a defect code to the taxonomy without updating the enum will cause the correlation engine to silently route it to the default "no action" branch.

**Recommendation: REFACTOR.** Make the taxonomy table the single source of truth. Either (a) generate a Python enum from the DB at startup, or (b) drop the enum and have rules match by string code with a startup-time validation that every code the rules reference exists in the seeded taxonomy.

### 3.2 `Severity` enum — partial duplicate
- `correlation_rules.py:37-42` declares `class Severity(int, Enum)` (INFO=1 … CRITICAL=5).
- `models.py` and `0001_initial.py` use plain `Integer` for `Defect.severity` (range 1-5 documented only in a comment).

Not a functional bug today but the mapping is implicit. **Recommendation: KEEP** (Severity enum is a code-side convenience), but document the int↔name mapping somewhere central (probably in `models.py` as a comment near the column) so the rest of the codebase doesn't reinvent its own labels.

---

## 4. Inconsistencies

### 4.1 ARCHITECTURE.md ERD says `bigint id PK` on `INVERTER_READING`; the actual column is `Integer`
Introduced in the previous turn (Prompt 00 close-out). `models.py:299` and `0001_initial.py:237` both use `sa.Integer` with autoincrement — that's a 32-bit signed int (~2.1B-row ceiling). The ERD overstates.

**Two-part fix needed:**
1. Correct the ERD to `int` (documentation-only).
2. *Decide* whether 32-bit is actually the intent. At 5-minute SCADA cadence × 1 inverter × 4M rows/year — a single mid-sized site fills 2B rows in ~500 years, so safe. But at string-level cadence (×100s of strings per site) × multi-tenant, the ceiling is reachable in <10 years. **Recommendation: REFACTOR to `BigInteger`** before any production data lands. Cheap now, painful later.

### 4.2 `Defect.confidence` is `Float`; correlation engine emits strings
`models.py:273` defines `confidence: Float` (0-1). `correlation_rules.py:CorrelationOutput.confidence` is a string ("high" / "medium" / "low"). Whoever wires the engine to the DB will need a mapping layer. **Recommendation: REFACTOR.** Pick one representation. Recommend Float on the DB (allows future ML scoring) + a const map in the service that converts the engine's string output before persisting.

### 4.3 `Defect.acknowledged_by` / `Report.generated_by` FKs to `users.id` have no `ondelete`
Default is RESTRICT, which means deleting a user with any acknowledged defects or generated reports fails. May be intentional (audit trail), but it's not documented. **Recommendation: KEEP** if intentional + add a comment; or **REFACTOR** to `ondelete="SET NULL"` if user deletion should be permitted (and the audit need is satisfied by clerk_user_id-side history).

### 4.4 `User.email` has no unique constraint
`models.py:117` and the migration both omit it. Clerk owns identity (`clerk_user_id` is unique), so duplicates are theoretically possible. **Recommendation: REFACTOR** to add a unique index, or document explicitly that email is non-unique and Clerk is sole identity authority.

### 4.5 `models.py` uses `datetime.utcnow` (deprecated in 3.12)
`models.py:84,87` — should be `datetime.now(timezone.utc)`. **Recommendation: REFACTOR** during Prompt 03 (backend foundation).

### 4.6 SQLAlchemy `metadata` column shadows the `MetaData` attribute
`models.py:174` declares `metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, name="metadata")` — the Python attr is renamed to dodge the conflict with `Base.metadata`. Works, but the naming is split (`asset.metadata_json` in Python, `metadata` in SQL). **Recommendation: KEEP** (the workaround is the standard pattern).

### 4.7 `correlation_rules.py:68` parameter named `input` shadows Python's `input()`
Minor. **Recommendation: REFACTOR** to `signal` or `correlation_input` in Prompt 02.

### 4.8 `server_default` vs `default` divergence on JSONB columns
Migration uses `server_default="{}"` / `"[]"`; models use Python-side `default=dict` / `default=list`. Both work and serve different purposes (DB-side vs ORM-side), but they should ideally agree on the empty-state shape. They do today, just worth knowing. **Recommendation: KEEP**, document in ARCHITECTURE.

---

## 5. Stub / scaffold code not actually wired up

### 5.1 `correlation_rules.py` has no caller
The engine is a pure function with no service, worker, or route invoking it. The Defect schema has a `correlation_notes` JSONB and a `recommended_action` text field meant to be populated by it. **Recommendation: KEEP, address in Prompt 08** (correlation prompt).

### 5.2 PDF template references Jinja filters and fields that don't exist anywhere yet
- Filters: `format_currency`, `format_pct`, `format_date`, `format_datetime`, `round`. None defined.
- Fields: `defect.string_underperformance_pct`, `defect.asset_path`, `defect.id_short`, `defect.type_display`, `defect.lat`/`lng`, `summary.*`, `previous_inspection.*`, `correlations[]`. None of these come directly off `Defect`/`Inspection` — they're computed/derived view-model fields.
**Recommendation: KEEP.** Build a `ReportRenderer` service in Prompt 09 that constructs the view model from ORM rows and registers the Jinja filters.

### 5.3 `inspection_report.html` references a Terranova logo via `terranova_logo_url` context var
No static asset, no public URL, no fallback. **Recommendation: KEEP, address in Prompt 09.**

---

## 6. Code for parked verticals (substation / oil & gas / agriculture)

The schema is intentionally generic, so the following stay even though their vertical is parked:

- `VerticalType` enum values `SUBSTATION`, `OIL_GAS`, `AGRICULTURE` in `models.py:36-38` and migration `0001` line 25 — **KEEP** (zero cost, enables future verticals without schema migration).
- `AssetType` enum values `TRANSFORMER`, `SWITCHGEAR`, `BUSHING` in `models.py:48-50` — **KEEP** (same rationale).
- `DefectType.vertical` column scoped to verticaltype — **KEEP**.

No vertical-specific *services*, *routes*, or *seed data* exist for non-solar verticals. Nothing to move.

**However:** `README.md:46-48` and `docs/ARCHITECTURE.md` reference a `/parked/{substation,oil_gas,agriculture}/` directory. **It does not exist on disk.** **Recommendation: PARK (cosmetic).** Either create the empty directories with a `README.md` stub explaining they're placeholders, or remove the references from the top-level docs. Pick one in Prompt 02.

---

## 7. Code depending on libraries not in `requirements.txt` / `package.json`

There is **no `requirements.txt`, no `pyproject.toml`, and no `package.json`** anywhere in the repo. Every imported third-party library is technically undeclared:

| Used by | Library |
|---------|---------|
| `models.py` | `sqlalchemy`, `geoalchemy2` |
| `models.py` (declared async target per ARCHITECTURE) | `asyncpg` (not yet imported) |
| `0001_initial.py`, `0002_seed_solar_defects.py` | `alembic`, `sqlalchemy`, `geoalchemy2` |
| `inspection_report.html` | `jinja2`, `weasyprint` (implied by `@page` CSS rules) |
| (Per ARCHITECTURE, not yet imported) | `fastapi`, `pydantic` v2, `structlog`, `httpx`, `pytest`, `pytest-asyncio`, `clerk-sdk-python` (or equivalent) |

**Recommendation: REFACTOR (urgently, in Prompt 02 or 03).** First action of backend foundation should be a `backend/pyproject.toml` pinning these. Same for `frontend/package.json` when Prompt 05 starts the frontend.

---

## 8. Broken / half-finished / risky

### 8.1 Alembic migrations cannot actually run — **CRITICAL**
The two migration files exist, but there is no `backend/alembic.ini`, no `backend/alembic/env.py`, and no `backend/alembic/script.py.mako`. Without `env.py`, `alembic upgrade head` cannot bootstrap a connection or load metadata. The README's "Run migrations" section in the quickstart is currently a lie.
**Recommendation: REFACTOR (BLOCKING).** Address as the first task in Prompt 03 (backend foundation): generate the standard Alembic scaffolding pointing at `app.db.models:Base.metadata` and the async engine.

### 8.2 No FastAPI entry point
`docs/ARCHITECTURE.md` says `backend/app/main.py` is the FastAPI app instance. It does not exist. No routers exist. No middleware exists. No `core/config.py`. The backend is just the schema + a correlation function — nothing serves HTTP. **Recommendation: REFACTOR**, Prompt 03.

### 8.3 No `__init__.py` files anywhere
`backend/`, `backend/app/`, `backend/app/db/`, `backend/app/services/`, `backend/app/reporting/`, `backend/app/reporting/templates/`, `backend/alembic/`, `backend/alembic/versions/` — none have `__init__.py`. PEP 420 namespace packages will make imports work in practice, but it's inconsistent with most FastAPI tooling and several test runners assume `__init__.py`. **Recommendation: REFACTOR** to add explicit `__init__.py` during Prompt 03.

### 8.4 No Docker / docker-compose / no `.env.example`
README's quickstart references `docker-compose up -d`, `cp backend/.env.example backend/.env`, and `cp frontend/.env.example frontend/.env.local`. **None exist.** **Recommendation: REFACTOR**, Prompt 03 (compose) and Prompt 05 (frontend env).

### 8.5 No tests, no test fixtures
`docs/ARCHITECTURE.md` claims pytest + httpx coverage threshold of 70% for backend. **Zero test files exist.** **Recommendation: REFACTOR**, build tests alongside Prompt 03/04/etc.

### 8.6 ERD in ARCHITECTURE.md mis-types `INVERTER_READING.id` as `bigint`
Self-introduced in Prompt 00 close-out. The schema is `Integer`. See §4.1 for the underlying decision question. **Recommendation: REFACTOR** the doc in Prompt 02 (or fix it the moment §4.1 is resolved either way).

### 8.7 Risk: `0002_seed_solar_defects.py` is non-idempotent
Re-running on a database that already has solar defect types will fail on the `(vertical, code)` unique constraint. Standard Alembic migrations don't need to be idempotent, but seed data sometimes does. **Recommendation: KEEP** unless re-seeding becomes a workflow we want to support; if so, **REFACTOR** to `INSERT ... ON CONFLICT DO NOTHING`.

### 8.8 `correlation_rules.py:68` accepts a `ctx: dict` with no validation
If any of `module_wp`, `kwh_price_usd`, `sun_hours_per_day`, `module_replacement_cost_usd`, `truck_roll_cost_usd` is missing or zero, the function either crashes (`KeyError`), divides by zero, or silently produces nonsense payback numbers. The site/org settings JSONB has no schema enforcement. **Recommendation: REFACTOR** to a typed `SiteSettings` Pydantic model in Prompt 03 (define) and Prompt 08 (use).

---

## Summary of recommendations

| Action | Count | Items |
|---|---|---|
| **KEEP** as-is | 6 | models.py · 0001 · 0002 · inspection_report.html · report.css · vertical/asset enums for parked verticals |
| **REFACTOR** | 14 | DefectType enum dedup · Severity int/name map · ERD bigint typo · Defect.confidence representation · acknowledged_by/generated_by ondelete · User.email unique · datetime.utcnow · `input` shadowing · InverterReading.id → BigInteger · Alembic env.py/ini (BLOCKING) · FastAPI main.py · __init__.py files · Docker/.env scaffolding · tests · pyproject.toml |
| **DELETE** | 0 | Nothing to delete — there's not enough code to have created cruft yet |
| **PARK** | 1 | Decide on `/parked/` directories: create stubs or remove references in README/ARCHITECTURE |

## Suggested order of attack (input for Prompt 02)

1. **Unblock execution:** create `pyproject.toml`, `alembic.ini`, `alembic/env.py`, `__init__.py` files. Migrations runnable end-to-end against a local Postgres+PostGIS.
2. **Fix the two structural inconsistencies that affect the schema:** `InverterReading.id` → `BigInteger`; decide on `User.email` uniqueness and `acknowledged_by`/`generated_by` ondelete. These are easier to fix *before* the FastAPI app and any seed data exist.
3. **Doc fixes:** correct the ERD bigint typo; either create the `/parked/` directory stubs or strike the references.
4. **Then proceed to Prompt 03** (backend foundation) with a clean slate.

## What this audit did *not* do

- Did not modify any code or docs (per Prompt 01 instructions).
- Did not run migrations, tests, or the report renderer (none are runnable).
- Did not evaluate the *correctness* of the correlation rules' financial math (that belongs in Prompt 08's review).
- Did not assess the PDF template's visual design (out of scope).
