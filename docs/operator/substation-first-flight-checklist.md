# Substation first-flight checklist

**Who this is for:** whoever plans and flies the Ohio substation, and whoever
processes the card afterwards.

**Why it exists:** this will be the first substation flight this platform has
ever ingested. Nothing in `sites/` has ever carried a substation vertical, and
no substation number this platform has produced has ever come from real
apparatus. A first flight is expensive to repeat and the failure modes here are
quiet ones.

Everything below is marked ✅ **verified** (read or ran the code, 2026-09-07)
or ⚠️ **inference** (thermography practice, not a standard or a measurement in
this repo). Do not treat the second kind as settled.

---

## Read this before promising anything to the customer

✅ **Flight #1 produces raw radiometric frames and a conditions record.** That
is the honest claim, and it is genuinely valuable — it is the first real
substation imagery this platform has ever had.

✅ **2026-09-07: the thermal anomaly head can measure a component again.**
`_polygon_pixel_bbox` used to return `None` unconditionally — it had replaced
a function that ignored the polygon and returned a fixed rectangle at the
centre of the frame, and there was no inverse projector to put in its place.
There is now, so the head reads temperatures off the pixels a component
actually occupies: on a planted 65 K fault placed **off-centre**, it returns
88 °C, ΔT_phase 64.6 K and grades it `critical`, while its two cool peers
grade `none`.

⚠️ **That unblocks the measurement, not the identification.** Three reasons
flight #1 still does not produce a usable inventory, and the first of them
also degrades the ΔT the head now computes:

1. **The component classifier assigns one class per FRAME, not per object.**
   `component_classifier.py:396` computes `argmax` *before* the region loop at
   line 409. A frame holding a breaker, three insulators and a bus jumper emits
   detections that are all labelled the same thing, with the same material and
   the same confidence.

2. **It was trained on RGB photographs and will be handed a Celsius array.**
   144,709 RGB crops from a public 15-class dataset; `detect.py` passes
   `extraction.data`, which for this modality is float32 °C. Modality, value
   distribution and viewpoint are all mismatched, and nothing raises. Its
   weights are on disk (`component_classifier-0.2.0-candidate.pt`) and **will
   load** — the module docstring claiming `from_pretrained` raises is stale.

3. **There is no `connector` or `clamp` class in the taxonomy.** The ten
   classes are arrester, breaker, bushing, conductor, ct_pt, disconnect_switch,
   insulator, transformer_radiator, transformer_tank, unknown. **The commonest
   substation finding by a wide margin cannot be named.**

⚠️ (1) also quietly breaks the phase logic: the thermal head's peer set is
"other components of the same class in this extraction". If every blob in a
frame shares one class, every blob is a peer of every other, and the "phase
reference" becomes the coolest warm patch in the frame. That is not phase
comparison in any sense NETA would recognise.

**So: fly it, and describe it as a data-capture, radiometric-calibration and
commissioning-baseline mission.** Part G explains why a de-energized yard makes
that unusually valuable rather than a consolation prize.

---

## Part A — before you travel

Every item here is a phone call, an email, or a desk rehearsal. **None can be
fixed on site.**

### A0. Build and rehearse the telemetry CSV 🔴🔴 the most likely way this trip produces nothing

✅ `[substation.thermal_radiometric].telemetry_path` is **hard-required** —
`tnv/substation.py` raises without it. Nothing on an M3T emits it. Someone has
to build it, and the required schema is exact:

```
t_utc, lat, lon, alt_m_wgs84, yaw, pitch, roll, rtk_fix
```
(optional: `bay_name`, `horizontal_accuracy_m`, `vertical_accuracy_m`)

Three ways it kills the run, all verified:

- **`_pose_at` refuses to extrapolate.** Any frame whose timestamp falls
  outside the telemetry window **raises** and stops everything. The window must
  cover every frame at both ends. That refusal is correct — a clamped pose is
  well-formed and wrong, and findings are reported against a named bay — but it
  is unforgiving.
- **`_read_telemetry` raises on one malformed row** rather than skipping it,
  deliberately: a dropped row would widen the interpolation gap silently.
- 🔴 **`rtk_fix` is per-sample, and the parser treats any token it does not
  recognise as NOT fixed.** `rtk_lost` is a **blocking** flag. If whoever builds
  the CSV cannot emit a real per-sample fix flag, **every frame is blocked and
  the run produces exactly zero detections.**
- 🔴 **Save it as plain UTF-8 — not Excel's "CSV UTF-8 (Comma delimited)".**
  That option writes a byte-order mark: an invisible three-byte prefix that
  attaches itself to the first column name. The platform now strips it
  (`utf-8-sig`, 2026-09-09), but before that the run failed with *"line 2 is
  not a valid telemetry row ('t_utc')"* while the header looked
  character-for-character identical to the one printed above — because a BOM
  does not render in Notepad or in Excel. Prefer plain "CSV (Comma delimited)".

⛔ **Rehearse this at the desk before anyone books travel.** There is a command
built for exactly this, and it runs the REAL parser and the REAL pose
interpolation against your candidate CSV and your frames:

```
python -m tnv substation-telemetry-check <site_dir>
```

It checks the telemetry window against the first and last frame timestamp, the
per-sample fix flags, and every row's shape — the failure modes above, in one
pass, without a flight. It is what found the double-extraction bug (#798) on
its first real run. **Run it until it is clean, then book travel.**

Decide now where the per-sample fix flag comes from. Discovering this after
Ohio means the imagery is unprocessable.

### A1. Rated current per bay or circuit (`I_rated`)

Without it, the load correction `ΔT_corrected ≈ ΔT × (I_rated / I_measured)²`
cannot be computed and `load_percent` is a number nobody can audit. ⚠️ *That is
standard practice, not something this repo derives; the square-law form ignores
the temperature dependence of R and the convective term, so it is a **floor** on
the correction rather than a point estimate.*

### A2. Phase identification per bay, and which phase is nearest the camera

Phase-to-phase comparison is the method. If nobody wrote down which conductor
is A, B and C, findings cannot be tied to a phase and a crew cannot act on them.

### A3. Per-bay energization status, in writing ⛔ safety, not data

**"Under construction" is not "de-energized."** A station under construction
very commonly has an energized line side, or an in-service adjacent bay, while
the new bay is built. Get a written, per-bay energization status and a
clearance/grounding confirmation from the utility — not a verbal "the yard's not
live yet."

### A4. SCADA load readings arranged for the survey window — or a decision that there is no load

✅ `NETA_LOAD_REFERENCE_PERCENT = 30.0`, and the refusal is at the detector, not
just a flag: `thermal_anomaly_detector.py` sets `severity_tier = None` when
`inspection_load_class == "unknown"` or load is below 30%. ✅ Neither
`load_too_low` nor `load_unknown` is in `BLOCKING_FLAGS`, so the run still
proceeds and still emits records — the right shape.

If the station cannot be loaded to 30%, that does **not** mean cancel. See
Part G.

### A5. NERC CIP classification, in writing

✅ `nerc_cip_classification` accepts `public` / `BCSI` / `CEII` / `unknown`, and
**only `public` permits delivery**. The shipped example defaults to `unknown`
deliberately so the gate forces an explicit decision.

⛔ This is the field a tired person edits to make the gate go away. It comes back
as a written statement from the utility's CIP compliance contact, per site,
before anyone types it.

### A6. Escort, clearance, minimum approach distance

Usually a different person from A5. Start both early. Ask explicitly **how close
you will be permitted to fly** — Part D shows why that number decides what the
data is worth.

### A7. Bay list and a site diagram — then one site directory per bay

✅ `[substation].bay_id` and `[substation.load_context]` are mission-wide. If
Ohio covers more than one bay in one run, every finding is attributed to the same
bay and graded against the same load figure. **A work order pointing at the wrong
breaker is worse than no work order.**

Until the schema carries per-bay context: **one site directory per bay.** Decide
the directory names before you travel.

### A8. Record the standoff — it is now what positions the findings ✅ fixed

✅ **Fixed 2026-09-07.** The projector used to derive its scale by multiplying
`alt_m_wgs84` — an *ellipsoidal* height — by a placeholder 60° FOV, as though
the first were height above ground and the second were the camera. At Ohio
elevations that was ~20× too large, so every polygon was inflated and every
centroid landed tens of metres away, silently. It also poisoned
`tnv/substation_identity.py`, which matches findings **by position**.

The scale now comes from the **recorded standoff** and the M3T's real
intrinsics, and where there is no standoff the projector **refuses** rather
than inventing one.

🔴 **So the standoff is now load-bearing, and it is yours to record.** Put it
in `[substation.calibration].distance_to_target_m`. Without it:

- every detection loses its position (they keep their bay, and their
  temperatures are unaffected — ΔT does not need a map)
- the run raises a `gsd_unknown` quality flag saying so

⚠️ One standoff per site directory, so it is another reason for **one site
directory per bay** (A7). If a bay is flown at materially different ranges,
split it further or record the range you want the positions computed at.

⚠️ `camera_model` in `[substation.calibration]` must be a camera the
intrinsics table knows — `M3T`, `M30T`, `H20T`, `H30T`, `XT2`. Spellings like
`DJI M3T` are handled; `FLIR T-865` is not, and an unknown camera refuses
rather than borrowing another camera's optics.

---

## Part B — what to take

- **B1.** Air temperature, RH and pressure instrument. All three are required
  keys; none can be recovered afterwards.
- **B2.** Anemometer. ✅ Sustained wind blocks the run; gusts are a soft flag —
  a gust is a transient the component's thermal mass rides out, sustained wind
  strips the boundary layer. ✅ An absent reading raises `wind_not_measured` and
  is never silently treated as zero.
- **B3.** A reflected-temperature target: crumpled aluminium foil, re-flattened,
  matte side out. See C4.
- **B4. Laptop and card reader.** Without them C-post-1 cannot be done, and
  C-post-1 is the step that saves the trip.
- **B5.** The camera's real calibration record — serial, calibration id, date.
- **B6.** RTK base station or NTRIP credentials — **and a decided answer to
  where the per-sample fix flag in A0 comes from.**
- **B7.** 🟢 **Contact or spot thermometer.** The platform has never had an
  independent absolute-temperature reading. One number is worth more for
  calibration than the rest of the flight's imagery.
- **B8.** 🟢 **Matte electrical tape** (ε ≈ 0.95). See G2 — this is how you get
  a real emissivity number for aluminium hardware instead of a table guess.
- **B9.** The printed pre-flight form
  (`customers/_template/PRE-FLIGHT-INTAKE.md`). ⚠️ It is written for solar; its
  altitude and overlap rows do not apply. Use its payload and crew sections,
  which do.

---

## Part C — on site, before the first sortie

### C1. Payload — both Wide AND Infrared ⛔ STOP IF NO

✅ **The platform now refuses a substation run whose mission file records no
thermal component.** That gate had existed since the payload work landed and was
wired only into the solar pipeline — so the one vertical it was built for, the
December 2025 substation sortie, was the one it did not cover. It covers this
path as of 2026-09-07.

⚠️ **But the gate fires at the desk, not in the field.** It reads the mission
file when you process the card, hours or days after the sortie it would have
saved. **Verify the payload in DJI Pilot by eye, every sortie.** This is still
the checkbox that costs a whole trip; the gate is the second line, not the
first.

### C1b. The pre-flight form is now required to process the card

✅ Also new on 2026-09-07: the substation path enforces the **whole** pre-flight
gate, exactly as solar does. A site without
`[pre_flight_gate].checklist_completed = true` is refused, and the refusal names
both the GUI panel and the CLI command.

**After the flight:** GUI **New Inspection → Acquisition conditions**, or
`tnv wizard preflight <site_dir>`.

**If there is genuinely no form** — a hand-flown sortie — set `bypass = true`
*and* a non-empty `bypass_reason`. ✅ A bypass with no reason is refused: an
unrecorded decision is the thing the audit trail exists to prevent.

### C2. Camera settings, photographed

⛔ Do **not** rely on reading parameters back from the files.
`dirp_get_measurement_params` returns constant factory defaults (5.0 / 50.0 /
0.95 / 25.0), identical across flights weeks apart, so it cannot confirm what
the operator set. A photograph of the screen is the only honest record.

✅ **Fixed 2026-09-07:** `tnv/substation.py` now builds a
`ThermalExtractionParams` from `[substation.calibration]`, so the
`distance_to_target_m` and `assumed_emissivity_table_id` you set actually
reach the extractor. Before, both were silently replaced by module defaults —
and the emissivity one was then *stamped back into the record*, so a
transformer-bay operator selecting 0.95 got 0.90 applied and 0.90 written
down. Self-consistent, and wrong.

### C3. Soak the camera; record what the shutter actually does

⚠️ The largest drift on an uncooled microbolometer is in the warm-up window. Let
the camera sit at ambient 5–10 minutes before the first radiometric frame.

⛔ **The M3T has no "force NUC" control** — the shutter fires on its own
schedule. So: **record power-on time, and the time of the last shutter event you
actually observed.** ✅ If you did not observe one, **leave `nuc_last_done_utc`
out of `site.toml` and write on the paper form that it was not observed** —
omitting the key skips the staleness check entirely, and the form note is what
stops the desk reading a skipped check as a passed one.

### C4. Measure reflected apparent temperature

✅ Verified defect: `reflected_apparent_temp_c` is **not** a required key, the
wizard never prompts for it, and when absent the extractor silently substitutes
air temperature with nothing recording the assumption
(`calibration.get("reflected_apparent_temp_c", ambient.air_temp_c)`).

⚠️ On a clear day a camera looking obliquely upward at a bus sees **sky** as the
reflected source — tens of K below air temperature in the 8–14 µm band, not
equal to it. On porcelain the error is small; on low-emissivity metal it is not,
and it runs in the direction that **hides** faults.

Measure it at the geometry you actually fly. Put it in `[substation.calibration]`.

### C5. Confirm RTK fix from inside the fence, and know your abort

⚠️ Magnetometer interference and GPS multipath off steel and buswork are
expected in a switchyard, not exceptional. Hover and hold at working standoff
near the busbar before committing to a pattern.

⛔ **Abort criterion:** a compass or IMU warning near the structure means land.
Do not try to fly it out. This is a flyaway risk, not a data-quality one.

### C6. Comms and abort brief with the escort, before the first launch

### C7. Write down the sky condition

Clear or overcast. One line. ⚠️ It changes how every bright-metal surface in the
set should be read, and there is **no field for it anywhere** in `site.toml` —
so it goes on the paper form or it is lost.

---

## Part C-post-1 — immediately after the first sortie ⛔ hard gate

**Do this before flying the rest of the day.** It needs a sortie, which is why
it is not in Part C.

### CP1. Pull frames off the card and confirm they are radiometric

Not "did files appear". In DJI Pilot you cannot tell an R-JPEG from a rendered
thermal JPEG by looking. The field test:

- filename ends `_T.JPG`, with a paired `_V.JPG`, **and**
- ⚠️ **file size ~1–2 MB.** An R-JPEG carries the embedded raw; a rendered 8-bit
  thermal image is a few hundred KB.

### CP2. Counts match

Thermal and visible frame counts equal. A mismatch means the thermal camera
stopped mid-flight.

### CP3. Timestamps land inside your telemetry window

The A0 failure, checked while you can still refly. Do not eyeball it — run the
same command A0 names, on the card you just pulled:

```
python -m tnv substation-telemetry-check <site_dir>
```

It compares every frame against the telemetry window using the real parser, so
a pass here means the office run will not refuse. Frame one and frame N against
the CSV's first and last `t_utc` is the manual version, and it misses a gap in
the middle.

---

## Part D — flying

### D1. Standoff decides whether a temperature can be quoted at all

Computed from this repo's own thermal intrinsics — 640 × 12 µm over a 9.1 mm IR
lens, giving HFOV 45.8° (`crop_thumbnails.py`, corroborated by
`_DJI_IR_INTRINSICS_MM_UM["M3T"]` in `rjpeg.py`) — **0.132 cm/px per metre of
slant range**:

| slant range | GSD | 10 cm clamp | 3 cm bolt |
|---|---|---|---|
| 5 m | 0.66 cm/px | 15.2 px | 4.5 px |
| 8 m | 1.06 cm/px | 9.5 px | 2.8 px |
| **10 m** | 1.32 cm/px | 7.6 px | **2.3 px** |
| 15 m | 1.98 cm/px | 5.1 px | **1.5 px** |
| 20 m | 2.64 cm/px | 3.8 px | 1.1 px |

**What the numbers mean:** ⚠️ ≥3 px across the target is detection only —
"something there is warm". **≥10 px before quoting an absolute temperature.**

Three caveats, all of which push the wrong way:

- ⚠️ **The constant is a bracket, not a point: 0.132–0.140 cm/px/m.** The repo's
  measured wide/thermal focal ratio disagrees with the stated FOVs by ~4.5%, and
  nothing established which of the two cameras is off. If it is the thermal one,
  the table is up to 6% optimistic.
- ⚠️ **These are face-on numbers.** A flat contact face presented 45° off-normal
  foreshortens to 70% of its pixels across; at 60°, half. The 10 m row's 2.3 px
  becomes ~1.15 px at 60°. Cylindrical conductors are nearly immune; clamp pads
  and blade-and-jaw faces are not.
- ✅ Do **not** apply the solar per-sortie GSD correction (0.894) to this table.
  That correction was diagnosed as a **barometric altitude** error; a measured
  standoff has no barometric term.

✅ Reassurance: the installed DJI SDK's valid distance range is **[1.0, 25.0] m**,
so a 5–10 m switchyard standoff is comfortably inside it. This is not the solar
distance-cap problem.

**Ohio rule: ≤10 m slant range on anything you intend to quote a temperature
for; ≤5 m on bolted connections. Record the range flown per bay.**

### D2. Record the standoff per bay, and the gimbal pitch

✅ The standoff is what positions every finding (A8) — it is no longer a
salvage input, it is the input. Gimbal pitch is still worth recording: the
projector assumes the frame looks straight down, so an oblique pass places
findings along the line of sight rather than under the aircraft. ⚠️ At 10 m
and 45° that is metres, which at 138 kV bay spacing is enough to name the
wrong structure. Note it and treat oblique positions as approximate.

### D3. One deliberate close pass per bay

≤5 m slant on a known-good connection, as a radiometric anchor. Pair with B7.

### D4. Note the time of each pass

⚠️ For separating solar loading from joule heating. Sun azimuth and elevation
are recoverable at the desk from the timestamp and site coordinates — do not
try to record them in the field.

### D5. Note live work, recent switching, or deliberately unbalanced loading

⚠️ All three produce real phase-to-phase ΔT that is not a defect, and are the
commonest way a first survey burns its credibility.

### D6. Budget sorties honestly

⚠️ Close oblique work at 5 m per component is slow — nothing like a solar grid
pass. Underestimating sorties per bay is a classic first-trip failure.

---

## Part E — before you leave site

- **E1.** Repeat CP1–CP3 for the day's full card.
- **E2. Coverage and exceptions log.** Bays surveyed, bays not surveyed and
  why, components obscured. ⚠️ No field for this in the schema, and NETA /
  NFPA-70B reports state what could *not* be inspected as well as what was.
- **E3.** Thermographer name and certification level. ⚠️ Also has no field.
- **E4.** Second set of ambient readings at survey end.
- **E5. Photograph the paper form.** Parts C–E collect irreplaceable data on
  paper and nothing else backs it up.

---

## Part F — code defects that change what you can claim

All ✅ verified 2026-09-07. **None should stop the flight.** The first three
change pilot behaviour; the rest are desk-side and are here so the person
processing the card is not surprised.

**Affects what you do in the field:**

| what | consequence |
|---|---|
| `enforce_preflight_gate` is called only from `tnv/analyze.py` | the payload gate **does not cover substations** — C1 is manual, every sortie |
| oblique passes place a finding along the line of sight, not under the aircraft | record gimbal pitch; treat oblique positions as approximate (D2) |

**Desk-side:**

| what | consequence |
|---|---|
| `component_classifier.py:396` argmax precedes the region loop (409) | one class per frame; peer sets collapse, so ΔT_phase is measured against the wrong peers |
| classifier trained on RGB, fed a °C array; weights load clean | its output is not an inventory |
| no `connector` / `clamp` class in the taxonomy | the commonest finding cannot be named |
| `check_saturation` is a stub whose `NotImplementedError` is caught and passed | `saturated` is **blocking** and **can never fire** — `any_blocking_gate_fired: false` is not evidence of clean frames |
| no assignable material intersects `UNRELIABLE_MATERIALS` | `target_emissivity_unreliable`, also blocking, is dead code |
| `conductor` → `copper_oxidized`, ε 0.85 | the repo's own table carries `aluminum_oxidized` 0.30 and `aluminum_polished` 0.05. HV bus, jumpers and compression connectors are aluminium — the highest-ε assumption on the lowest-ε hardware, in the direction that **hides** a loose connector. Treat `conductor` and `disconnect_switch` readings as ε-untrusted; rely on phase comparison there |
| `reflected_apparent_temp_c` defaults to air temp with no flag | C4 |

**On NETA, corrected from an earlier draft:** ✅ the two severity scales are
*not* being mixed at runtime — `severity_tier` is assigned in exactly one place,
always from the phase bucket, and `delta_t_ambient_c` is computed and never
bucketed. That half is safe. Two things are genuinely open, and both are
specific enough to put to the purchased standard rather than left as worry:
the `reference_frame` field the config says outputs MUST carry **does not exist
on the record**; and the phase scale's top band does not match the shape the
config itself documents (it grades 15–39.9 K as `major` and reserves `critical`
for ≥40 K, while the config records the phase column as three tiers with
>15 K = repair immediately — and `substation_review.py` ranks `major` below
`critical`). ⛔ Open ANSI/NETA MTS and cite the edition; do not change those
numbers on anyone's recollection, mine included. Latent while
`_polygon_pixel_bbox` returns `None`.

---

## Part G — if the yard is de-energized

**Do not treat this as a degraded survey.** For four purposes a de-energized
station is strictly better than any energized flight will ever be, and three of
them are things this platform cannot otherwise obtain.

**G1. It is the only time you can fly close enough for the physics to work.**
Part D says a 3 cm bolt needs ≤5 m. In an energized 138 kV yard, minimum
approach distance will very likely refuse you that. De-energized, 2–3 m is
negotiable. **Fly the close passes now; you may never be allowed them again.**

**G2. It is the only realistic chance at ground truth.** B7's contact
thermometer will almost certainly be refused in a live yard. Better still, with
B8: tape a patch of matte electrical tape (ε ≈ 0.95) onto a polished aluminium
clamp and shoot taped and untaped surfaces at the same temperature. That is a
**direct field measurement of that clamp's actual emissivity**. Do it on a
conductor, a clamp, a galvanized structure member and a painted tank and you come
home with four numbers the platform has never had — aimed squarely at the
`_DEFAULT_MATERIAL_BY_CLASS` problem in Part F.

**G3. A de-energized yard is a pure negative control, and the platform has never
had one.** No load means no joule heating, so **every thermal signature in that
imagery is an artifact by construction** — solar loading on sun-facing steel,
sky reflection off polished metal, emissivity boundaries at paint-to-bare-metal
transitions, tank walls warm from the sun. That is a labelled false-positive
corpus with certain ground truth. In an energized yard you can never be sure a
warm thing is not a real fault, so this set cannot be built later. The screening
product's standing weakness is that it rests on a detector with **no measured
false-alarm rate**; this flight measures exactly that.

**G4. Reflected apparent temperature at real viewing geometry, measured safely**,
without an escort waiting on you.

⛔ **Two things to put in writing before the customer sees anything:**
- **Phase comparison is unavailable.** No current means no phase-to-phase ΔT.
  The primary method is off the table for this trip and the deliverable must not
  imply otherwise.
- **A commissioning baseline is a legitimate NFPA-70B artifact in its own
  right** — provided you record the standoff (A8). A baseline whose findings
  have no positions is not a baseline.

---

## The `site.toml`

⛔ **Do not hand-type one.** Scaffold with `python -m tnv wizard substation`,
then copy the structure from the complete, correct example at
`sites/example-substation-2026-05-22/site.toml`. A partial block dies on the
first missing key, and debugging TOML in a truck is a wasted afternoon.

Numbers the pilot must bring home for it:

- `[substation]` — `bay_id`, `voltage_level_kv`, `nerc_cip_classification`
  (A5, in writing), plus `tenant_id` / `site_id` / `mission_id`
- `[substation.ambient]` — air temp, RH, pressure, sustained wind, gust
- `[substation.load_context]` — load percent, three phase currents,
  `inspection_load_class`
- `[substation.calibration]` — real calibration id and date, a
  `camera_model` the intrinsics table knows, **`distance_to_target_m`** — the
  standoff, which now positions every finding (A8) — **`reflected_apparent_temp_c`**
  (C4), and `nuc_last_done_utc` **only if observed** (C3)
- `[substation.thermal_radiometric]` — `image_paths` and **`telemetry_path`**
  (A0)

`camera_model` is free text; the vendor decoder is chosen from EXIF, not from
that string.

---

## If you get stuck somewhere this page does not cover

That is a gap in this page, not a failure on your part. Say so, so it can be
fixed before the next flight.
