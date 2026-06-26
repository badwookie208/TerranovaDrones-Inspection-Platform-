# Field reference

Pre-flight cheat sheet for solar PV thermography. Read once before your first flight; keep it on the laptop or print it for the field bag.

The IEC §6.2 acquisition checklist enforcement is automated by the operator GUI's **New Inspection → Acquisition conditions** panel (or `tnv wizard preflight <site_dir>` from the power-user CLI) — this page is the **conditions you check while still on the ground deciding whether to fly today**. The panel/wizard runs after the flight (or just before) and writes the checklist into `site.toml`.

---

## §1 — IEC TS 62446-3 §6.2 acquisition conditions

| Condition | Threshold | Why |
|---|---|---|
| Irradiance at array plane | ≥ 600 W/m² | Below this the cell-vs-fault ΔT signal is too weak for reliable classification |
| Sustained wind | ≤ 4 m/s | Above this cools cells uniformly, masks bypass-diode signatures |
| Wind gust | ≤ 8 m/s | Above this also threatens M3T / M400 platform stability |
| Sun elevation | ≥ 30° | Below this the array plane reflects sky temperature into the radiometric reading |
| Cell-to-ambient ΔT | ≥ 30 °C (target) | Hot fault contrast vs healthy cell needs the cell to be operating warm |
| Sky | Clear or thin cirrus | Cumulus → reschedule; broken cloud → wait or cancel |

`tnv wizard preflight <site_dir>` is a hard gate: it refuses to mark the checklist complete when any threshold fails, unless `--allow-noncompliant --bypass-reason "..."` is passed. Bypass writes the reason to the audit log.

---

## §2 — Aircraft + payload

### DJI Mavic 3 Thermal (M3T)

- Altitude: 40 m AGL for utility-PV (generate a starter KML for DJI Pilot 2 via `tnv docs mission-template <site_dir>` once the site is scaffolded — see Phase 2 of [`daily-workflow.md`](daily-workflow.md))
- Overlap: 80% / 80%
- Thermal: R-JPEG (radiometric); FLIR/DJI Wide tied; both payloads ticked in DJI Pilot 2
- Emissivity: **0.85–0.95** for solar PV modules (DJI default 0.95 is fine for crystalline silicon)
- Reflected-apparent temp: set to actual sky temp, NOT DJI's 25 °C default
- NUC: fluttering-shutter (mechanical). `tnv ingest <sd-card-dir>` audits frames post-flight and catches missing-NUC frames

### DJI Matrice 400 + H30T (M400 + H30T)

- Altitude: 60 m AGL for larger sites
- Payload: H30T radiometric + visible
- Mission template: same `tnv docs mission-template <site_dir>` generator; with `[flight] aircraft = "M400+H30T"` + `altitude_m_agl = 60` in `site.toml`, the embedded description quotes those values

### Pre-flight in DJI Pilot 2

Before you arm: confirm **both** Wide and Infrared payloads are ticked in the mission's payload tab. The Permian-style "mission template forgot the thermal payload" failure is caught later by `tnv ingest <sd-card-dir>` (visible-vs-thermal frame parity check) — but rather catch it pre-flight than after a wasted mission.

---

## §3 — DJI Terra recipe

For the radiometric ortho processed from the SD card:

| Setting | Value |
|---|---|
| Project type | 2D Mapping → Visible + Thermal (multi-layer) |
| Cluster output | One folder per inspection (so `tnv.validate` reads `terra-project/map/result.tif`) |
| GSD target | ≤ 5 cm/px for utility-PV |
| Camera model overrides | None — Terra autodetects from EXIF |
| Coordinate system | EPSG:4326 (WGS84) for output |
| Radiometric output | **Required.** Without this the ortho writes uint8 RGB and `tnv.validate` hard-fails. See §4. |

### Terra's silent failure mode

Terra can produce a non-radiometric ortho without warning when the radiometric flag isn't set in the project config. The ortho will look fine to the eye — colored pixels, georegistered — but the pixel values are uint8 RGB, not the radiometric float32 ΔT needed for IEC TS 62446-3 anomaly classification.

`tnv validate <path-to-result.tif>` is the gate that catches this. It checks:

- dtype is float32 (not uint8 / uint16)
- band count is 1 (single radiometric channel, not 3 RGB or 4 RGBA)
- pixel-size on disk matches the GSD target

**Run validate before you load anything into the detection pipeline.** The cost of catching here is seconds; the cost of catching it after `tnv detect` runs is an hour of wasted analysis and an embarrassed call to the customer.

---

## §4 — Validator gate

```powershell
.\bin\tnv.cmd validate sites\<id>\terra-project\map\result.tif
```

Exits 0 (passes) when the ortho is genuinely radiometric. Exits non-zero with a specific reason otherwise:

- `not_float32` — Terra wrote uint8 or uint16 (most common — radiometric flag missing in Terra project)
- `wrong_band_count` — 3-band or 4-band RGB rather than single-channel
- `coarse_gsd` — pixel size too large for IEC classification

---

## §5 — Audit-log emit on every operator action

Every wizard / pipeline / delivery / dashboard query writes an event to `<site_dir>/analysis/audit_log.jsonl`. Schema is in `tnv/audit_log.py`. Query it via:

```powershell
.\bin\tnv.cmd audit-dashboard query --tenant <slug> --since 2026-06-01
```

See [`audit-dashboard.md`](audit-dashboard.md) for the full operator surface.

---

## §6 — Stewardship mode (ADR-0025)

Methane and agriculture inspection workflows are in **stewardship mode** per ADR-0025: pipelines run unchanged for existing operators; new investment goes to solar + substation. The customer-onboarding wizard surfaces an inline callout when an operator types a methane / agriculture NAICS code (211 / 213 / 111 / 112). See [`stewardship-mode.md`](stewardship-mode.md).

---

## Further reading

- [`daily-workflow.md`](daily-workflow.md) — five-phase end-to-end inspection walkthrough
- [`wizard-family.md`](wizard-family.md) — decision table across all four wizards
- [`how-to-run.md`](how-to-run.md) — operator GUI walkthrough
- [`site-bootstrap.md`](site-bootstrap.md) — solar site wizard walkthrough
- [`substation-bootstrap.md`](substation-bootstrap.md) — substation site wizard walkthrough
- [`migration.md`](migration.md) — four-surface map (GUI / launcher / per-module / PS1)
- [`stewardship-mode.md`](stewardship-mode.md) — ADR-0025 + reactivation procedure
- DJI Terra documentation — vendor docs for the radiometric ortho pipeline
- IEC TS 62446-3 — standard the platform's classification + gate logic implements
- IEA PVPS Task 13 Report 10 — companion standard for thermographic inspection
