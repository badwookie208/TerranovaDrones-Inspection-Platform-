# Intake auto-population — stop typing what the SD card already knows

**Status:** ✅ **DELIVERED 2026-08-03** (PR #514, #515, #516) — plus **PR #555
(2026-08-07)**, which closed finding 1 below and found it was structural: *every*
GUI-created site stranded its pyranometer reading, not just block-072. **Domain:**
`tnv/solar_position.py`, `tnv/acquisition_check.py`, `tnv/wizard/preflight.py`,
`tnv/irradiance.py`.

> ⚠️ **This memo was rewritten after implementation. Both of its original PRs were
> scoped on premises that turned out to be false, and both were found false by
> *testing them against real imagery before writing code*. The original plan is kept
> below under "What was scoped and why it was wrong" so the dead ends are not
> re-scoped by a future session.** [[feedback-verify-premises-before-building]]

## Why this arc existed

The one-command pipeline was already **done** (automation arc A1: `tnv run` + the GUI
`RunInspectionPanel`, ingest-audit → detect → analyze → report → deliver, one button).
For a configured site, SD-card-to-report needs no operator input at all. So the only
remaining human interaction in the solar lifecycle was:

1. **Intake** — fields typed per flight ← what this arc addressed
2. **Adjudication** — gated on `-prod`, **cannot be shortened with code**

## ✅ What actually shipped

### PR #514 — sun elevation derived from the frames

`sun_elevation_deg` is an IEC gate value (`IEC_SUN_ELEVATION_MIN_DEG = 30.0`) that was
typed by hand, and is exactly computable from each frame's GPS + exposure time. The
wizard now offers the derived value as the default; provenance
(`sun_elevation_from_frames`) reaches the confirm-before-write summary and the audit
payload, mirroring `flight_fields_from_kmz`.

🔴 **The timezone trap, which is the reusable lesson.** `EXIF DateTimeOriginal` is the
camera's **local clock**, not UTC. On block-072 the two differ by four hours, and
Midland is UTC−5 — so the camera clock was not even set to the flight's local zone, and
"derive the timezone from the GPS position" would *also* have been wrong. Measured:

| timestamp used | elevation | outcome |
|---|---|---|
| `drone-dji:UTCAtExposure` | **67.0°** | correct, clears the gate |
| `DateTimeOriginal` as UTC | **17.6°** | 49.4° error, fails the gate |

Both look like plausible sun elevations. ⇒ read `UTCAtExposure`; **refuse to guess**
when it is absent. The flight **minimum** is what is recorded, because the IEC
criterion is a floor.

### PR #515 — `[acquisition]` plausibility checker

`tnv/acquisition_check.py`: flags impossible zeros, out-of-range values, the Trefl
signature (reflected temp far above ambient), IEC fields that are absent, and
`distance_to_target_m` against the altitude actually flown. **Advisory, not a gate** —
surfaced at confirm-before-write; the operator may have measured something unusual.

### PR #516 + block-072 config correction

Corrected the real site config (untracked on disk — ADR-0032):

| field | was | now | basis |
|---|---|---|---|
| `irradiance_w_per_m2` | **absent** | 1012.0 | measured; was stranded (below) |
| `distance_to_target_m` | 30.6 | 22.9 | the file's own notes + EXIF |
| `sun_elevation_deg` | absent | 67.0 | derived by #514 |
| `rh_percent`, `pressure_hpa`, wind | 0.0 | **removed** | never measured; absent is honest |

## 🔴 What was scoped and why it was wrong

### Original "Tier 2": read the camera's measurement params — **REFUTED**

The memo claimed `dirp_get_measurement_params` "reads back what the operator configured
on the aircraft". **Probed on real imagery 2026-08-03: it does not.** Across 2,017
block-072 frames the SDK returns constant factory defaults —
`distance=5.0, humidity=50.0, emissivity=0.95, reflection=25.0` — identical at every
sampled frame, and identical to what the substation code recorded for the *2026-07-14*
flight. Two flights weeks apart, different conditions, same numbers.

Pre-filling from them would have **overwritten** the operator's correct 0.88 emissivity
with 0.95, a measured 33.9 °C reflected temp with 25.0, and a real 30.6 m distance with
5.0 — degrading three good measurements *while wearing the authority of "read from the
camera"*. ⛔ **Do not re-scope this.** The M3T does not record operator settings.

### Original "Tier 1": pre-fill flight params from EXIF — **ALREADY BUILT**

Altitude, side/front overlap, speed, gimbal pitch, course angle and
`distance_to_target_m` were already auto-populated from the **DJI Pilot 2 KMZ**
(`_collect_flight_from_kmz`, with per-field `from_kmz` provenance) and the **aircraft
profile**. Both are better sources than EXIF — the KMZ is the planned mission, the
profile is device-physical truth. Only sun elevation was genuinely still typed.

## Findings worth acting on separately

1. ✅ **RESOLVED 2026-08-07 (PR #555) — a measurement stranded under an unread key.**
   block-072 recorded its pyranometer reading as `irradiance_readings = [1012.0]` while
   the pipeline read `irradiance_w_per_m2`; nothing outside the intake surfaces
   consumed the list, so a real measurement sat in the file while `detect` saw `None`.
   **A present-but-unread key looks exactly like a filled-in form.**

   🔴 **The audit this finding asked for showed it was NOT a block-072 quirk.**
   `intake_draft._acquisition_block` — the writer behind both the operator GUI and the
   field-tablet server — emits `irradiance_readings` and **never** the scalar, so
   **every site created through the GUI stranded its reading.** Two symptoms, both
   customer-affecting: the IEC §6.2 check fails CLOSED on a missing irradiance, so the
   pre-flight gate refused flights whose irradiance *had* been measured; and the
   conditions table in the deliverable printed **`0 W/m^2 — FAILED`** for flights that
   conformed.

   `tnv/irradiance.py::resolve_irradiance_w_per_m2` resolves on the **read path** —
   deliberately, because rewriting `site.toml` would only help sites intaken after the
   fix and would edit a file the operator owns. Wired into `_build_ambient` (detect),
   `_build_conditions_table` (report) and the wizard's IEC prompt default. The
   **minimum** reading becomes the scalar (IEC states irradiance as a floor, so the
   worst moment governs — the precedent PR #514 set for sun elevation), and an
   **explicit scalar always wins** (block-072 sets both on purpose: 1012 measured once,
   carried across the day's three flights). Both on-disk shapes are handled — the GUI's
   `{time, w_per_m2}` tables and the bare numbers hand-written files carry.

   🔴🔴 **And the guard for this bug was pointed at the wrong surface.**
   `tests/test_site_toml_keys_are_consumed.py` was written for exactly this failure and
   reported *"every key the intake writes is read by something"* — because
   `WRITER_FILES` listed only the CLI wizard, never `intake_draft.py`. It used
   `irradiance_readings` as its **canary for "unconsumed"**, so the single key it knew
   about was the one it was structurally unable to fail on. It now covers the GUI writer
   (14 keys, all consumed) and the canary is a synthetic name, so a future bugfix cannot
   invalidate it. ⇒ **when a guard's canary is a real defect, fixing the defect breaks
   the guard — prefer a synthetic fixture.**
2. ✅ **RESOLVED — the IEC gate is no longer asymmetric on missing values.** This read
   "**Open decision** — tightening could block existing sites." It has since been
   tightened: `_validate_iec` appends a **distinct** `... not recorded` failure for each
   of `irradiance`, `wind_avg`, `wind_gust` and `sun_elevation` on `is None`, and the
   function's docstring states the reasoning — not-recorded and out-of-band are
   different failures because they call for different actions (go measure it, versus do
   not fly). ⚠️ **Do not re-raise this as open**; verified in code 2026-08-07.
3. ⚠️ **The corrected config moves the numbers.** Removing the placeholder zeros and
   supplying real irradiance shifted median scene temperature **+2.6 to +4.9 °C** and
   widened the p99−p50 spread by ~1.6–2.4 °C — roughly **15% on ΔT against a 10 K IEC
   floor**. ⇒ **the recall figures measured 2026-08-02 (7/36 strict, 9/36 generous,
   head fires on 22/36) were computed under the old config and are SUPERSEDED.** Score
   the gold set on the corrected config.
4. ⚠️ **`rh_percent` absent falls back to 50%** (`rjpeg.py:390`), but the Permian in
   July is realistically 20–30%. The fallback is a documented code-level default rather
   than a site claim, so it is defensible — but recovering the real RH is worth a few
   degrees.

## Not done, and why

* **PR-3 weather backfill** — still unbuilt and still carries the provenance objection:
  a modelled ambient is not a measured one, and IEC cares about the difference. If ever
  built, record the source per field.
* **Irreducible by design**: `irradiance_readings` and wind need instruments at the
  site. IEC requires measurement; they stay manual, and that is correct. ⚠️ Manual to
  *capture* is not the same as unread — as of #555 the readings the operator does take
  reach detect, the report and the IEC gate rather than stopping at `site.toml`.
* **Adjudication** — `-prod`-gated. Not a code problem.

## Related

- [`automation-and-active-learning-arc-2026-07-20.md`](automation-and-active-learning-arc-2026-07-20.md) — Workstream A, complete
- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the scoring this arc's corrections feed
- ADR-0032 — site configs and imagery are never committed
