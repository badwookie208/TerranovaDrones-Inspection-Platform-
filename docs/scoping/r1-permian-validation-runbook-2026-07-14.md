# R1 ingestion runbook — 2W Permian validation flight

**Written 2026-07-14; CORRECTED 2026-07-15.** Turnkey steps to process the real
thermal flight from the 2W Permian Solar Project (Andrews County, TX).

> ## ⚠️ CORRECTION 2026-07-15 — the Terra route in this runbook's original §2–§4 is void
>
> This runbook originally routed the flight through DJI Terra to get a
> `defects.csv` + radiometric thermal ortho. **DJI Terra cannot produce either —
> it has no PV thermal inspection capability in any version.** Full evidence in
> `docs/scoping/terra-premise-correction-2026-07-15.md`. The 2026-07-14 flight
> *was* processed through Terra's 2D-reconstruction workflow and produced a
> 4-band **uint8 Iron-palette** ortho with no temperatures in it and no defects
> file — exactly as that finding predicts.
>
> **Do not feed that ortho to anything.** An 8-bit palette render carries no
> quantitative temperature; deriving ΔT from palette colours fabricates numbers
> that look plausible and mean nothing. `thermography/extract/solar/rjpeg.py`
> refuses this fallback deliberately.
>
> The raw data is fine — the `_T.JPG` frames are genuinely radiometric. The
> in-house path (§3 below) is now the route.

**The flight (in hand):** `D:\DCIM\DJI_202607141238_005_Create-Area-Route8` —
1,973 `_T` + 1,973 `_V` frames, M3T, 640×512, 2026-07-14 12:47–13:10.
Flight params: **75 ft AGL (~23 m), ~3.3 cm/px thermal, Iron palette, M3T
radiometric.** Inspection type = **routine O&M** (NOT commissioning).

## ✅ Already staged (local dev, this machine)

- Local dev DB **created + migrated to head (0027)** —
  `postgresql+asyncpg://terranova:terranova@localhost:5432/terranova`
  (solar `defect_types` seeded by the migration).
- **Isolated test tenant + site seeded** (so nothing lands in a real portal):
  - `ORG_ID  = 001199be-0d2e-4cb5-95c5-b1693b373038`  (slug `permian-validation`)
  - **`SITE_ID = 3c1550d7-aa5e-40e3-901c-8dece500b500`**  ← feed this to `--site-id`
  - Seed script (idempotent, rerun-safe): **`scripts/seed_validation_tenant.py`**
    (was a scratchpad one-off on 2026-07-14; committed 2026-07-15 so it survives).
- The site is **empty and ready** — a `terranova-ingest` smoke test ran against
  it and its inspection was deleted.

Everything below is **local-first** (local DB + LocalStore). Prod/customer-portal
walk is a separate, deliberate step (see §5).

## 1. Pre-Terra gate — run on the raw DJI frames (before any processing)

```bash
# from repo root; tnv runs in base python
tnv ingest <RAW_DJI_FRAMES_FOLDER> | tee analysis/ingest_audit_<block>.json
# exit 0 = OK to process. Checks _V/_T parity, camera=M3T, emissivity
# 0.80–0.95, reflected temp ≠ 25 °C default, thermal resolution.
```
If this FAILS (e.g. the thermal payload was off), do not bother processing —
re-fly. This is the gate that caught the May-2025 "thermal disabled" mission.

**Already run + PASSED for the 2026-07-14 flight**: parity 1973/1973, camera M3T,
640×512, no issues, no warnings.

> Note: this gate reported `emissivity: null` / `reflected_apparent_temp: null` in
> its EXIF sample and still passed. Worth a look — a null is not a value in
> 0.80–0.95, so the check may be skipping rather than failing on absent tags.

## 2. ~~Process each block in DJI Terra~~ — VOID

See the correction banner. Terra's 2D reconstruction produces a palette ortho with
no temperature and no defect export. Nothing in this pipeline can consume it.

If a georeferenced **radiometric** thermal ortho is wanted later (to feed the
existing `[detect] source_type = "validated_ortho"` path), **Pix4D** — not Terra —
is the tool to evaluate. That's a separate scoping question; §3 needs no ortho.

## 3. The route — in-house detection per frame (no ortho, no Terra)

Requires **PR ε'** (`_run_dji_inversion` wired to the DJI Thermal SDK). Given that:

```toml
# site.toml
[detect]
source_type = "rjpeg_frame"

[detect.rjpeg_frame]
frames_dir = "D:/DCIM/DJI_202607141238_005_Create-Area-Route8"
```
```bash
tnv detect <site_dir>     # HotspotUNet over real °C → analysis/raw_anomalies.json
tnv analyze <site_dir>
```

The `libdirp` native binary is **already on this machine** — DJI Thermal Analysis
Tool 3 ships it, and ε' auto-discovers it. No DJI developer-portal download
needed. Formula validated on a real frame 2026-07-15 (22.46–53.59 °C).

**The publishability gate (#377) will reroute the export to
`deliverable_unpublishable/`** because HotspotUNet's `model_version` is not
`prod`. That is correct and intended — it is not a failure. Read the output
there; do not promote the model to `prod` to make the gate quiet.

## 4. ~~In-house vs Terra (shadow)~~ — VOID

`tnv shadow` scores the in-house detector against **Terra as a reference oracle**.
That oracle does not exist (see the correction memo). The harness will run against
synthetic Terra data and report meaningless agreement numbers. **Don't.**

Validating detection quality without an oracle is now an open problem — likely
manual review of block 001's detections against the raw imagery. That's the honest
version of "review before continuing", and it's a scoping question, not a step.

## 5. (Deliberate, later) prod + customer-portal walk

The local pass proves **correctness**. To also close the standing "never
browser-walked on real prod data" gap, repeat against **prod** under an isolated
prod test org:
- Point `DATABASE_URL` + `S3_*` at prod (see the platform reference memory for the
  live values; the report-worker still needs the one-time Render **blueprint
  re-sync** so async report PDFs land in S3).
- Create the same isolated org/site via `POST /organizations` + `POST /sites`
  (platform-staff token) — do NOT reuse a real customer org.
- Then walk documents / notifications / quotes / invoices in the portal.

⚠️ Do the local correctness pass first. Don't make prod the first place real,
unvalidated data lands.

## Rollback / cleanup (local)

```bash
export DATABASE_URL="postgresql+asyncpg://terranova:terranova@localhost:5432/terranova"
cd terranova/backend
./.venv/Scripts/python.exe - <<'PY'
import asyncio; from sqlalchemy import text; from app.db.session import AsyncSessionLocal
async def m():
    async with AsyncSessionLocal() as s:
        await s.execute(text("delete from organizations where slug='permian-validation'"))
        await s.commit(); print("dropped permian-validation org")
asyncio.run(m())
PY
```

## Still yours to decide / do

- **Site financials** — ballpark West-Texas values seeded (kwh $0.035, 5.5 sun-h,
  $250 module / $400 truck-roll). Correct them if you want accurate $-loss numbers
  (`scripts/seed_validation_tenant.py` → `SITE_SETTINGS`, then rerun).
- **[acquisition] IEC params** — record irradiance / wind / ambient / reflected-temp
  at flight time (for the report's IEC TS 62446-3 provenance). The flight's EXIF
  carries no emissivity/reflected-temp, so these are operator-supplied or defaulted.
- **Asset tree** — none seeded, so defects stay `unmapped`. Fine for validation;
  seed a module tree later if you want per-module mapping.
- **Detection validation without an oracle** — see §4. Open question.
- **Prod portal walk** — §5, when you're ready.
