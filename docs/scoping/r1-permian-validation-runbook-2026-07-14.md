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
Inspection type = **routine O&M** (NOT commissioning).

**Flight params — CORRECTED 2026-07-15 from the frames' own XMP (authoritative):
~100 ft AGL (30.566 m)**, Iron palette, M3T radiometric. ⚠️ This runbook first
said *75 ft AGL (~23 m), ~3.3 cm/px*; `drone-dji:RelativeAltitude` reads
**+30.566** on frame 1, so 100 ft is what was actually flown. Two consequences:

- **Thermal GSD is ~4.4 cm/px, not ~3.3.** Still inside IEC TS 62446-3's 5 cm/px
  ceiling, but with much less headroom than the old figure implied — the
  `gsd_too_coarse` flag fires above 5 cm/px, so a higher pass would breach it.
- **30.566 m exceeds DJI's 25 m distance cap.** The SDK's own advertised range
  for `dirp_set_measurement_params` is [1, 25] m, so the inversion clamps to 25 m
  and warns per frame. ΔT is relative so the effect largely cancels, but the
  absolute temperatures carry that approximation. Flying nearer the planned 75 ft
  would sit inside the SDK's range.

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
walk is a separate, deliberate step (see §6).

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

Requires **PR ε'** (`_run_dji_inversion` wired to the DJI Thermal SDK, #399) and
**PR ε'.1** (real EXIF/XMP parsing + `[rtk_gate]`). Given those:

```toml
# site.toml
[detect]
source_type = "rjpeg_frame"

[detect.rjpeg_frame]
frames_dir = "G:/tests/7-14-2026/DCIM/DJI_202607141238_005_Create-Area-Route8"

# This M3T has no RTK module — its XMP carries no RtkFlag and GpsStatus is
# "Normal" — so the blocking `rtk_lost` fires on every frame and the whole
# flight is unprocessable without this. The flag is DOWNGRADED to the soft
# `rtk_absent_acknowledged`, never dropped: the deliverable still records
# ~1-3 m GPS coordinates rather than centimetre RTK. A bypass without a
# reason is refused.
[rtk_gate]
bypass        = true
bypass_reason = "M3T flown without the RTK module; ~1-3 m GPS knowingly accepted"
```

> ## ✅ R1 RESULT — full run completed 2026-07-15
>
> **All 1,973 frames: 1,973/1,973 extracted, 15m41s, 477 ms/frame, exit 0, no
> crash** across ~4 GB of SD-card reads. Real °C, real GPS, real per-frame
> 30.566 m distance from XMP, real nadir pose. `rtk_lost` → `rtk_absent_acknowledged`,
> `gsd_unknown` cleared, run correctly marked **UNPUBLISHABLE** (candidate model +
> non-prod extractor). **The mechanism is proven end to end.**
>
> **24,462 detections** (12,432 hotspot, 12,030 soiling) — and they are **not
> credible**. See §5.
>
> Note: `irradiance_w_per_m2 = 0` blocked every frame on the first attempt. `0`
> means *measured zero*; **omit the key** to mean "unknown" (soft
> `irradiance_unknown`, detection runs). See [`preflight-iec-intake-gap-2026-07-15.md`](preflight-iec-intake-gap-2026-07-15.md).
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

Validating detection quality without an oracle is now an open problem — and after
the full run it is the *central* one (§5). **Scoped in
`docs/scoping/gold-set-arc-2026-07-15.md`**: a hand-labelled, per-frame,
pixel-space gold set feeding the already-existing (and never-used)
`ml/eval/solar/thermal/evaluate.py` contract. Do NOT re-point `tnv shadow` at it —
point-haversine matching at a 5 m tolerance is meaningless when GPS error is 1-3 m.

## 5. What R1 actually found — read this before trusting any number

**Proven:** the mechanism. Real R-JPEG → real °C → real GPS/pose/distance →
HotspotUNet, 1,973/1,973 frames, no crash. That was the gated unknown and it is
gone.

**Not proven, and looking bad:** the detections. Two **distinct** problems —
keeping them apart matters, because they have different fixes.

> ## ⛔ 5a IS WRONG AND TOO KIND — corrected 2026-07-15, same day
>
> **The detector does not "over-fire by ~4–50×". It fires EXCLUSIVELY on the
> ground.** 100% of 24,462 detections have a peak temp **≥ 51.2 °C**; the scene's
> p99 is 51.8 °C; the panels are the **coolest** large objects in frame (~28–45 °C,
> the dark strips in any render). **Precision on panels is ≈ 0. Not one detection
> is on a panel.**
>
> Cause: HotspotUNet was trained on IRSAD **single-module crops** — 100% panel, one
> module resized 24×40 → 256×256 so it fills the input — and is fed full 640×512
> frames of mostly-desert in which a module is ~25×50 px. That is a **content
> mismatch and a ~10× scale mismatch**, either one fatal. **Nothing masks the
> frame: no panel segmentation exists anywhere in the platform.** Full evidence and
> options: **`docs/scoping/panel-segmentation-gap-2026-07-15.md`**.
>
> **Also void: the "~140 anomalies/block ≈ the site plan's 100–290" cross-check**
> from the 20-frame smoke run **was a COINCIDENCE.** It was hedged at the time as
> "consistency, not validation" — correctly — and it was still false comfort for
> several hours while the detector was finding desert. **A number that agrees with
> your prior is not evidence.**
>
> 5a is preserved verbatim below, because how a wrong conclusion got reached is
> worth being able to re-read.

### 5a. ~~The detector appears to over-fire by ~an order of magnitude~~ — WRONG, see above

The site plan predicts **100–290 anomalies per block** → **13,500–39,150 for the
entire 420 MW / 1.31 M-module site**. This flight imaged ~2–10 blocks' worth of
array and produced **11,285 unique anomalies at the production dedup tolerance** —
about what the *whole site* should have.

ΔT agrees: **median 7.32 °C; 79% of detections below the 10 K industry hotspot
convention**; only 1.7% above 15 °C. That looks like firing on thermal texture, not
defects. And **12,030 of 24,462 came from `soiling_detector-0.1.0-scaffold`** — half
the output is from a model that isn't a model.

⚠️ **This is a hunch, not a measurement.** It is inference from priors (expected
defect rate, IEC ΔT convention) — the exact move that produced this arc's other
failures. The over-firing factor is somewhere between ~4× and ~50× and **cannot be
narrowed without labels**. Converting it to a number is what
[`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md) is for. Do not quote a factor as fact.

### 5b. The anomaly COUNT is tolerance-determined, not data-determined

Unique anomalies from the same 24,462 detections, by dedup tolerance:

| tolerance | unique |
|---|---|
| 1.0 m | 18,932 |
| **2.0 m** ← `cluster_anomalies` default | **11,285** |
| 3.0 m | 6,588 |
| 5.0 m | 2,748 |
| 10.0 m | 770 |

**A 15× swing.** The number that would headline an inspection report is set by a
parameter, not by the plant.

**Cause: the no-RTK decision, and this is a cost we had not articulated.**
`tnv/cluster.py` merges at 2.0 m, justified by its docstring assuming *"~0.2 m
frame-to-frame steps"* — true for an RTK flight. **This flight's GPS error is 1–3 m,
larger than the merge tolerance itself**, so it under-merges (one defect across ~5
frames scatters wider than the radius → count inflates) *and* over-merges (distinct
neighbouring modules ~1–2 m apart fall inside it → two defects become one), at once
and unpredictably.

**This is a far stronger argument for the RTK module than "coordinates are 1–3 m
off": without RTK, cross-frame dedup does not work, so the anomaly count is
unreliable no matter how good the detector gets.** A gold set will not fix it —
that is a separate arc (RTK, or dedup by frame-to-frame feature matching rather
than GPS proximity).

## 6. (Deliberate, later) prod + customer-portal walk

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
- **🔴 [acquisition] IEC params — THE ONE BLOCKER between us and detections.**
  A `tnv detect` run on 20 real frames (2026-07-15) extracted **20/20 frames
  successfully** and then produced **0 detections**, because `irradiance_too_low`
  hard-blocks every frame: irradiance was not recorded at flight time and IEC TS
  62446-3 wants **≥600 W/m²**. Supply the measured values and detection runs:
  - `irradiance_w_per_m2` — **blocking**. Plane-of-array if you have it.
  - `ambient_c_takeoff` / `ambient_c_landing` — currently trips `ambient_too_cold`
    (soft) because they're 0.
  - `wind_avg_m_per_s` / `wind_gust_m_per_s` — `wind_too_high` is blocking above
    the threshold, so a real value matters.
  - `reflected_temp_c` and `emissivity` — emissivity currently falls back to the
    IEC default and raises `calibration.iec_validity_warning`; the frames' EXIF
    carries neither.

  Do **not** substitute estimates: a modelled number in an IEC field is exactly
  the failure this arc already paid for once (see
  [`terra-premise-correction-2026-07-15.md`](terra-premise-correction-2026-07-15.md)).
- **Asset tree** — none seeded, so defects stay `unmapped`. Fine for validation;
  seed a module tree later if you want per-module mapping.
- **Detection validation without an oracle** — see §4 + §5. Now scoped in [`gold-set-arc-2026-07-15.md`](gold-set-arc-2026-07-15.md).
- **Prod portal walk** — §6, when you're ready.
