# Intake auto-population — stop typing what the SD card already knows

**Status:** **SCOPED, not decided.** No code. **Date:** 2026-08-03. **Domain:**
`terranova_operator/screens/inspection_intake.py`, `thermography/extract/solar/rjpeg.py`,
`tnv/`.

## Why now

The one-command pipeline is **done** (automation arc A1: `tnv run` + the GUI
`RunInspectionPanel`, ingest-audit → detect → analyze → report → deliver, one button,
9 tests green). For an already-configured site, SD-card-to-report needs no operator
input at all.

So the remaining human interaction in the solar lifecycle is exactly two things:

1. **Intake** — ~20 fields typed per flight, most of which the imagery already knows.
2. **Adjudication** — every run is unpublishable while the detector is `-candidate`, so
   every run lands in the review queue.

**(2) is gated on `-prod`** and cannot be shortened with code. **(1) is available now**
and is what this memo scopes.

## Three tiers, and only one of them is irreducible

**Tier 1 — DERIVABLE from EXIF/XMP, zero new dependencies.** Measured on real frames
tonight; every one of these is already read by code in this repo:

| field | source |
|---|---|
| flight date | `EXIF DateTimeOriginal` |
| aircraft | `Image Model` / `drone-dji:DroneModel` (M3T) |
| altitude AGL | `drone-dji:RelativeAltitude` (22.9 m) |
| thermal GSD | altitude + `FocalLengthIn35mmFilm` (40 mm ⇒ 48.2° HFOV ⇒ 3.2 cm/px) |
| overlap | consecutive-frame GPS spacing vs footprint (3.08 m / 16.4 m ⇒ **80%**) |
| frame count, first/last timestamp | directory scan |
| site match | GPS envelope vs each site's `location_id` |
| `distance_to_target_m` | `RelativeAltitude` (nadir) |

**Tier 2 — READABLE FROM THE CAMERA, and this is the finding.**
`dirp_get_measurement_params` is **already implemented** in
`thermography/extract/substation/thermal.py:1080`. It returns what the operator had
configured on the aircraft: **emissivity, reflected apparent temperature, ambient
temperature, relative humidity, distance.** The solar path only ever *sets* these from
`site.toml`; it has never asked the file what the camera recorded.

⚠️ **They are NOT in EXIF** — verified: `SubjectDistance = 0/0`,
`drone-dji:LRFTargetDistance = 0.000`, and no emissivity/humidity keys among the 90
EXIF/XMP tags. They live in the thermal APP segments and need the SDK.

**Tier 3 — IRREDUCIBLE.** `irradiance_readings` needs a pyranometer at the site; IEC TS
62446-3 requires it and it cannot be derived or invented. Wind likewise. These stay
manual, and that is correct.

## The safety win is bigger than the typing win

Auto-population is convenience. **Cross-checking is a correctness control**, and this
platform has already been bitten twice by exactly this:

* **`rh_percent = 0.0` and `pressure_hpa = 0.0`** sit in the committed block-072
  `site.toml` today. Those are unfilled defaults being fed to atmospheric correction as
  if measured.
* **The Trefl incident**: the operator measured reflected temperature at 77 °C; feeding
  that to the SDK produced a scene median of 6.2 °C and p01 of −17.9 °C — impossible at
  midday. It was caught by a human noticing an absurd number, and the site.toml note
  records the whole diagnosis. A camera-vs-config comparison would have flagged it
  mechanically.

⇒ **Read the camera's params, compare against `site.toml`, and warn on disagreement.**
Do not silently overwrite: the operator's measured value may be the correct one and the
camera's may be a stale default. **Disagreement is a question, not an answer.**

## Deliberately NOT in scope: changing the radiometry

The solar extractor SETS measurement params from `site.toml` before inversion. This work
**does not touch that path.** Tier 2 values are used for **intake pre-fill and
cross-check only**, so a bad read cannot change a single temperature. That keeps the
blast radius at "a form field was pre-filled" rather than "every °C moved".

## Phases

* **PR-1 — Tier 1 pre-fill.** Scan the frames dir at intake; propose date, aircraft,
  altitude, GSD, overlap, frame count, distance, and the matching site. Operator confirms
  or edits. No SDK, no network.
* **PR-2 — Tier 2 read + cross-check.** Lift `dirp_get_measurement_params` into a shared
  helper (it is substation-only today), read the camera's params, pre-fill, and **warn on
  disagreement with `site.toml`** — including the "still at 0.0" case.
* **PR-3 (optional) — weather backfill.** Ambient / RH / pressure / wind from a weather
  API for the flight's time and GPS. ⚠️ Introduces a network dependency and a provenance
  question: a modelled ambient is not a measured one, and IEC cares about the difference.
  **Record the source per field** or do not do it at all.

## Open questions

1. **What if the camera's params are factory defaults?** Reading them then pre-fills
   plausible-looking wrong values, which is worse than an empty box. Needs a "camera
   default vs deliberately set" heuristic, or the pre-fill must be visibly labelled as
   *from camera, unverified*.
2. **Which wins on disagreement?** Recommend: neither — surface both and make the
   operator choose, exactly once, and record which they picked in the site.toml note.
3. **Is the GSD derivation trustworthy at frame edges?** The 3.2 cm/px figure is a nadir
   centre value; off-nadir it changes. Fine for intake metadata, wrong for anything
   metric — do not let it leak into geometry.
4. **Does the SDK read cost a per-frame call?** `dirp_get_measurement_params` needs a
   handle per file. Reading ONE frame per flight is enough for intake; do not do 2,000.

## Related

- `automation-and-active-learning-arc-2026-07-20.md` — Workstream A, whose A1 is done
- `thermography/extract/substation/thermal.py:1080` — the existing SDK read to lift
- `sites/permian-block072-2026-07-31/site.toml` — the Trefl note, and the 0.0 placeholders
