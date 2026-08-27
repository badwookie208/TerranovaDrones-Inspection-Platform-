# G8 — Equipment catalog arc (payloads + RTK base stations) — scoping memo

**Status:** SCOPING LOCKED 2026-08-09. Owner picked all three gaps via
AskUserQuestion. No code shipped yet. PR α next.
**Date:** 2026-08-09
**Driver:** Owner asked for "a database for equipment like drones, payloads, RTK
basestations that can be entered and selected in the GUI for faster referencing
and data types."

## ⛔ READ FIRST — THE DRONE HALF ALREADY EXISTS. DO NOT REBUILD IT.

The **G7 arc** ([`g7-aircraft-calibration-profile-arc-2026-06-27.md`](g7-aircraft-calibration-profile-arc-2026-06-27.md)) already
shipped precisely that, for aircraft:

| Piece | Where |
|---|---|
| Data file | `config/aircraft_profiles.toml` (keyed on serial) |
| Schema + load/save | `tnv/aircraft_profiles.py` (`AircraftProfile`) |
| GUI screen | `terranova_operator/screens/aircraft.py`, nav-rail entry, reachable |
| Add/edit form + table model | `aircraft_form.py`, `models/aircraft_model.py` |
| CLI (power-user path) | `tnv wizard aircraft` |
| Intake autofill | AcquisitionPanel picker writes profile values into `[acquisition]` |

Fields: `serial`, `model`, `display_name`, `emissivity`,
`sensor_calibration_id`, `calibration_date_utc`, `nuc_last_done_utc`,
`distance_to_target_m`, `notes`, `decommissioned_at_utc`.

⚠️ This memo exists because that was nearly rebuilt from scratch. The request
sounded like a greenfield feature and was 60% delivered. **Check `config/` and
`docs/scoping/` before designing anything that sounds like a catalog.**

## The three real gaps

### 1. `report.py` ignores the catalog (PR α — smallest, do first)

`tnv/report.py::render_html` maps aircraft → payload / thermal sensor /
resolution with a hardcoded `if/elif` on the model string, entirely independently
of `aircraft_profiles.toml`. So the catalog knows the aircraft and the report
re-derives it. Adding a drone means editing Python.

🔑 This is the same **one-fact-two-places** shape as the emissivity bug fixed in
#590/#591 — where the IEC conditions table and the equipment table each stated
emissivity separately and drifted into contradicting each other. Same failure
mode, same fix: one resolver.

### 1b. 🔴 THE FLIGHT DOES NOT RECORD WHICH AIRCRAFT FLEW IT (found while scoping α)

The AcquisitionPanel picker copies five profile VALUES into `[acquisition]`
(`emissivity`, `sensor_calibration_id`, `calibration_date_utc`,
`nuc_last_done_utc`, `distance_to_target_m`) and **never records the serial**.
No `site.toml` in the repo contains one.

Consequences:

- **α as originally scoped is impossible** — there is no key to look the profile
  up by. `[flight].aircraft` is a free-text MODEL string ("M3T"), and an
  operator with three M3Ts cannot be resolved to one profile.
- **Beyond the report: a flight is not traceable to an airframe.** The SENSOR is
  traceable (`sensor_calibration_id` is copied through), but which physical
  aircraft carried it is not recorded anywhere. For an IEC-traceability posture
  that is a real gap, independent of this arc.

⇒ **α now also writes `[flight].aircraft_serial`** at intake, and resolves the
profile from it. Sites written before this land on the existing
"Not specified" fallback — no migration, no behaviour change for historical
reports.

### 2. Payload is fused into the airframe (PR γ — biggest, do last)

`MODELS = ("M3T", "M30T", "M400+H30T", "XT2", "H20T", "Other")`. `M400+H30T` is
already a compound, which is the tell. A swappable payload — the same H30T moved
between airframes — cannot be represented.

⚠️ **Calibration is a property of the SENSOR, not the airframe.** So
`sensor_calibration_id` and `nuc_last_done_utc` are on the wrong entity today.
That is the substantive correctness argument for this split; "tidier model" is
not.

### 3. RTK base stations do not exist at all (PR β)

Nothing in `tnv/`, the operator app or `config/`. The no-RTK gate blocks
publishability (`tnv/analyze.py`, gap-review C5), so base-station identity,
antenna height and correction source are compliance-relevant and **currently
recorded nowhere**.

## Sequence, and why this order

**α → β → γ.**

- **α (report wiring)** is independent, ~small, and removes a live duplication
  now. It also makes the catalog authoritative, which is the precondition for
  reasoning about the payload split at all.
- **β (base stations)** is independent of the payload split and mirrors the
  Aircraft screen pattern almost exactly — the cheapest new entity.
- **γ (payload split)** is last because it is a schema change plus a migration
  of existing profiles plus every consumer of the `model` string. Riskiest,
  and nothing else depends on it.

⚠️ **α gets touched twice** — once now against the airframe model, again in γ
once payload is its own entity. That is ~30 lines of rework, accepted
deliberately: doing γ first to avoid it would delay removing a live duplication
behind the riskiest piece of the arc.

## Scope boundaries

**No SaaS-backend changes**, same as G7. This is operator-org-internal config;
the backend has no concept of the operator's fleet and should not gain one.

**No new dependencies.** Stdlib + existing PySide6 + the existing
`tnv.aircraft_profiles` / `wizard/_common` / `audit_log` patterns. No device
discovery, no MAVLink — these are operator-curated records, not auto-detected.

**No migration of `site.toml` history.** Existing sites keep the values already
written into `[acquisition]`; profiles are defaults, hand-edits win (the G7 Q6
resolution, unchanged).

## Open questions for the owner — γ blockers, not α/β

1. **Does the payload split migrate `M400+H30T` automatically** into airframe
   `M400` + payload `H30T`, or does it require the operator to confirm each?
   Auto is faster; confirm is honest, since the compound string does not say
   which physical H30T.
2. **When a payload moves between airframes, does calibration history follow
   it?** It should, physically — but the existing per-aircraft records cannot
   say which sensor was fitted when, so history before the split is
   unattributable. Options: attach it to the payload and mark pre-split records
   "airframe-attributed", or leave history on the airframe and start payload
   history at the split.
3. **RTK: is `correction_source` a per-base-station property or per-flight?** A
   base station has a model and antenna, but NTRIP-vs-local-base can change
   between jobs. Likely per-flight with a per-station default.

## Per-PR scope (each independently shippable + revertable)

- **α** — (1) intake records `[flight].aircraft_serial`; (2) `report.py`
  resolves payload/sensor/resolution from that profile; hardcoded map deleted;
  falls back to "Not specified" when no serial or no matching profile, so every
  historical site renders exactly as it does today. Tests incl. the mutation
  that restores the hardcoded map.
- **β** — `config/basestation_profiles.toml` + `tnv/basestation_profiles.py` +
  GUI screen mirroring Aircraft + `tnv wizard basestation` + a
  `[flight].basestation_serial` reference.
- **γ** — `config/payload_profiles.toml` + schema + migration of existing
  aircraft profiles + GUI screen + every `model` consumer updated + `report.py`
  re-pointed at the payload for sensor/resolution.
