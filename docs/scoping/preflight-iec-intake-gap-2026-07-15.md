# Scoping — close the pre-flight IEC acquisition-intake gap

**Status:** **SCOPED, not built** (owner call, 2026-07-15). No code in this
change. **Date:** 2026-07-15. **Domain:** operator intake (`tnv/preflight.py`,
`tnv wizard`, mobile app), IEC TS 62446-3 / IEC 62446-1 provenance.

## What happened

The 2026-07-14 Permian R1 flight came back with **none of its IEC acquisition
conditions recorded** — no irradiance, wind, ambient, or reflected temperature.
Nobody noticed until the data was on the desktop and `tnv detect` blocked, a day
later, ~500 km from the site. A re-fly to capture five numbers is not viable.

Nothing was broken. The gate did its job. **The numbers were simply never
collected**, and the platform never asked for them at a moment when asking was
cheap.

## Why it mattered less than it could have

Detection ran anyway, because the extractor already draws the distinction that
matters:

| `[acquisition].irradiance_w_per_m2` | Flag | Blocking |
|---|---|---|
| **absent** (key omitted → `None`) | `irradiance_unknown` | no — soft |
| **measured** and `< 600` | `irradiance_too_low` | **yes** |

"Unknown" and "measured bad" are different facts and the code already knew it.
The R1 run was initially misconfigured with `irradiance_w_per_m2 = 0`, which
asserts *measured zero* and correctly blocked. Omitting the key yielded
`irradiance_unknown`, detection ran, and the deliverable records that the
condition was never measured.

**Do not "fix" this by writing a plausible number into the field.** That converts
an honest gap into a false measurement, which is strictly worse — see
[`terra-premise-correction-2026-07-15.md`](terra-premise-correction-2026-07-15.md) for what that costs.

Pilot attestation ("irradiance was definitely above 600") is real evidence and
belongs in `[acquisition].notes`. It is **not** a measurement and must never be
written to `irradiance_w_per_m2`.

## The five numbers, and what each one gates

| Field | Gates | Blocking? | Recoverable after the fact? |
|---|---|---|---|
| `irradiance_w_per_m2` | `irradiance_too_low` (IEC 62446-1 §10.2, ≥600 W/m²) | **yes** when measured-low | ❌ only satellite-derived (NSRDB) or modelled — not measured. Plant SCADA pyranometer is the one real path. |
| `wind_avg_m_per_s` | `wind_too_high` | **yes** | ⚠️ METAR from a nearby station (Midland KMAF ~50 km) — genuinely measured, but not *at* the array |
| `ambient_c_takeoff` / `_landing` | `ambient_too_cold` / `_too_hot` | no — soft | ⚠️ same as wind |
| `reflected_temp_c` | `reflected_temp_missing` | no — soft | ❌ needs the crumpled-foil measurement at flight time |
| `emissivity` | `emissivity_out_of_range`, `calibration.iec_validity_warning` | no — soft | ✅ **fine to default.** A material property of AR-coated PV glass, not a measurement of that day. The IEC TS 62446-3 / ASTM E1933 fallback exists precisely for this. |

**Only irradiance and wind can actually block, and only irradiance is truly
unrecoverable.** That's the one to design around.

## The shape of the fix (deliberately not chosen yet)

The platform already has the right hooks; none of them ask for these:

- `tnv ingest` — the pre-flight gate that already runs on raw DJI frames **in the
  field** and passed this flight clean (parity, camera, resolution). It is the
  only surface that runs while a re-fly is still cheap. It does not look at
  `[acquisition]` at all.
- `tnv/preflight.py` + `[pre_flight_gate]` — the paper PRE-FLIGHT-INTAKE
  transcription gate. R1 bypassed it (`bypass = true`), which is legitimate for
  an engineering shakedown and is exactly how the miss slipped through.
- The mobile app — already in the field with the operator.

Candidate directions, for a later decision:

1. **Extend `tnv ingest` to fail on absent IEC params.** Highest leverage: it
   fires in the field. Risk: it currently gates *frames*, not *conditions*, and
   an operator with no pyranometer would be blocked from processing at all —
   which for a non-IEC engineering flight is the wrong answer. Would need the
   same known-vs-unknown distinction the extractor already draws.
2. **A wizard step** (`tnv wizard`) prompting for the five numbers at intake.
   GUI-first, matches strategic priority #2. Doesn't help if the operator is
   already home.
3. **A mobile-app capture screen**, filled while standing at the array. Closest
   to the moment of truth; most work.
4. **Do nothing structural; the runbook documents it.** Cheapest. Relies on
   memory, which is what just failed.

**Recommendation when this is picked up:** (1) + (3) — catch it in the field or
not at all. A desktop-time prompt is a prompt nobody can answer.

## Open questions for whoever builds this

- Does the operator have an irradiance sensor at all? If not, is a **plant-SCADA
  pyranometer pull** the intended source, and is that a per-customer
  integration rather than an operator-intake problem?
- Should a non-IEC "engineering flight" be a first-class, declared mode (like
  `[rtk_gate]`), rather than a `[pre_flight_gate] bypass` that silently disables
  the checklist?
- Is `irradiance_unknown` staying soft the right long-term call? It is right for
  engineering validation; for a **customer deliverable** an unknown irradiance
  arguably should block at the punchlist gate, where `tnv/punchlist.py` already
  owns customer-facing IEC gating.

## Related

- `docs/scoping/r1-permian-validation-runbook-2026-07-14.md` — the R1 flight
- `docs/scoping/terra-premise-correction-2026-07-15.md` — why we don't fabricate
  values into IEC fields
