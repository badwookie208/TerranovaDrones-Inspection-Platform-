# Multi-site generalisation — what is calibrated to one desert, and how it fails

**Status:** SCOPING ONLY. No code, no schema, deliberately nothing built yet.
**Raised:** 2026-07-30, owner: *"there will be different terrains and setups across
the country that we will be using this platform on."*

**The finding is not that constants are wrong.** It is that the site-specific ones
are **invisible** and, worse, most of them **fail open** — out of their calibrated
domain they keep returning "fine" instead of "I don't know". A gate that fails
open is worse than no gate, because it looks like protection on a status board.

Every entry below was verified in code on 2026-07-30, not recalled.

---

## The inventory

### Tier 1 — site-varying PHYSICAL facts, currently hardcoded

| what | where | consequence elsewhere |
|---|---|---|
| `MODULE_LONG_M = 2.28`, `MODULE_SHORT_M = 1.13` | `ml/inference/solar/thermal/module_crops.py` | sizes **every module crop box** (`pitch_px = row_depth_px * SHORT/LONG`) and the row-depth sanity band (`expected = MODULE_LONG_M / gsd`) |
| module pitch 1.13 m | `frame_match.py::DEFAULT_MAX_DISTANCE_M = 0.5` | the matcher's association gate is bounded *below* by pose error (0.46 m) and *above* by pitch − pose error (≈0.67 m). **A different pitch moves that window.** |
| `_DIAGONAL_FOV_DEG = 60.0` | `geo/transform.py` | placeholder camera intrinsics; already documented as such |

⚠️ **The matcher constant is new debt added the same day this memo was written.**
Worth stating plainly: the pressure to hardcode a site fact is ongoing, not
historical.

**"Setups" varies as much as terrain:** fixed-tilt vs single-axis tracker,
portrait vs landscape, 1-up vs 2-up racking, row pitch, mounting height. All of
them move Tier 1.

### Tier 2 — site-varying ENVIRONMENT, calibrated on Permian desert

| what | where | failure mode out of domain |
|---|---|---|
| `_GROUND_HUE_MIN/MAX = 5, 35` (tan/brown), `_GROUND_SAT_MIN`, `_GROUND_VAL_MIN`, `_GROUND_WHOLE_CROP_FRAC`, `_GROUND_FOOTPRINT_FRAC` | `crop_thumbnails.py` | 🔴 **FAILS OPEN.** Green vegetation matches no part of that hue range, so `is_ground_crop` returns False and every crop is kept. No error, no warning. |
| `_GLINT_*` (V>225, S<45, peak 75–85 °C) | `crop_thumbnails.py` | fails open the same way |
| segmenter weights — **49 Permian frames** | `module_segmenter.py` | unknown; see polarity below |

### Tier 2b — the one that is not a constant: **contrast polarity**

The segmenter normalises **per frame** (p1–p99 → [0,1]) precisely so it cannot
learn "warm = panel" — that is what makes a January Permian frame work despite a
panel there being colder than July *ground*.

But per-frame normalisation **preserves sign**. At Permian panels are the
*coolest* large objects, so they are dark rectilinear rows. On irrigated or
humid-climate ground (evapotranspiration cools the soil), **panels may be the
hottest objects** — bright rows. That is a polarity the model has never seen, and
normalisation does not fix it.

**This is the single highest-value thing to measure at a new site**, and it is
answerable from a few hundred frames.

### Tier 3 — terrain-INDEPENDENT (no action)

IEC thresholds (10 K single-cell floor, 5 cm/px GSD ceiling, 600 W/m² irradiance
floor), the DJI SDK radiometric inversion, and all ΔT-relative logic. These are
physics and standards, not site calibration.

### Tier 4 — modelling gap: terrain relief

`geo/transform.py`'s per-frame path assumes **flat ground at the pose location**.
At 22.9 m the frame corner is ~30° off nadir, so a point `Δh` above the assumed
plane is misplaced by ≈ `Δh · tan(30°)`:

| relief | corner position error |
|---|---|
| 2 m | ~1.2 m |
| 5 m | **~2.9 m** |
| 10 m | **~5.8 m** |

**5 m of relief exceeds the 1–3 m no-RTK GPS error the whole C5 arc was about**,
and is several times the 1.13 m module pitch.

Mitigating: consecutive frames see the same terrain, so this largely cancels in
the frame-to-frame matcher — *tracks still form*. What degrades is **absolute**
placement: the map, GeoJSON/KML exports, and any asset-tree join.

---

## The pattern to adopt (when the time comes)

1. **Site-varying physical facts belong in `site.toml`.** The precedent already
   exists — `[loss_model]` holds `module_w_dc`, tariff and yield per site. Module
   dimensions and row pitch belong in exactly the same place; nothing new has to
   be invented.
2. **Every calibrated constant states the domain it was calibrated on.** Several
   already do (*"from the 2026-07-24 field analysis of the real flight"*) — the
   practice exists, it is just applied unevenly.
3. **Out-of-domain must be LOUD, not open.** The goal is not "handle every
   terrain" — unachievable — but "know when you are outside calibration and say
   so". A ground gate on a grass site should report *outside calibrated domain*
   and be counted, not silently pass everything.
4. **A first-flight site profile.** On the first flight at a new site, measure and
   record: panel-vs-ground contrast polarity, ground hue distribution, module
   pitch (the segmenter can estimate it), and site relief. That is an automated
   version of the by-hand analysis done on block 85 on 2026-07-30, and it turns
   "will this work here?" into a cheap measurement instead of a survey.

---

## ⛔ Sequencing — do NOT build this now

`-prod` is blocked on a single site that does not yet work. Building a
multi-terrain abstraction before the detector is good **anywhere** would be
optimising for imagined data — the same trap as writing the DJI Terra integration
before seeing a Terra export, and as tuning a detector against a gold set whose
frames were never inspected.

**Record the debt now (this memo). Pay it when site #2 is real**, and let the
actual second site tell us which tier bites first — the evidence so far says it
depends entirely on where: a green-cover site breaks Tier 2 first, a foothills
site breaks Tier 4 first, and a different module format breaks Tier 1 first.

**Cheapest real diagnostic for any prospect:** a few hundred thermal frames over
one array answers polarity, ground-hue and pitch at once. For a site with relief,
a topographic check is cheaper still and can be done before anyone flies.

## 2026-08-02 — Tier 2 measured at the HOME site (and it is fine here)

The desert-calibrated RGB ground gate (`is_ground_crop`, hue [5,35] / S>=50 / V>=100)
was measured against block 072's real ground: **0.0% of ground pixels read as green**,
67.3% read as dirt, and the gate rejects **90.8%** of crops verified to be 100% inter-row
ground. So the tan/brown assumption HOLDS at 2W Permian — including the olive/khaki dry
growth that looks green to the eye but sits inside the hue window.

⚠️ **This does not de-risk Tier 2, it confirms the cliff is untested.** Hue 40-80 is
outside the window by construction, and 0.0% green here means we have never once
exercised that path. A green site still fails open, silently, exactly as this memo
says. Galloway OH remains the case to measure.

🔎 Newly visible: the gate's `V >= 100` floor makes it blind to ground in SHADOW —
32.6% of ground pixels are too dark to qualify, and 9.2% of pure-ground crops survive.
That is a second fail-open path, present at the home site, independent of terrain.
