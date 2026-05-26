# ADR-0026: Flight-ops module scaffold + DJI MSDK as first vendor adapter

- **Status**: Accepted (scaffold-layer adoption; first commit of `flight_ops/` package per ADR-0025 §"Reallocated capacity targets" Priority 1)
- **Date**: 2026-06-22
- **Domain**: Platform-wide flight-ops layer. Greenfield — first commit of `flight_ops/` package. Serves solar + substation IN-FOCUS domains per ADR-0025.
- **Decision-makers**: Platform owner; flight-ops agent (primary; owns the module + vendor adapter pattern); thermography + cv-ml + geospatial agents (consume the Mission contract for asset-driven planning); operator IT lead (per-deployment vendor SDK access + per-jurisdiction Part 107 / LAANC compliance).

## Honest scope statement — read first

**This is a scaffold-layer adoption ADR.** It establishes:

1. The `flight_ops/` Python package as the platform's vendor-agnostic flight-ops abstraction layer.
2. The vendor-adapter pattern (`flight_ops/adapters/<vendor>.py`) with DJI MSDK as the first scaffold.
3. The Mission + Waypoint + GimbalAction + TelemetryRecord dataclasses as the canonical contract between asset-driven mission planners and vendor SDKs.
4. The `_version.py` registry pattern mirroring `ml/inference/<domain>/_version.py` — vendor adapters track `<vendor>-<semver>-<stage>` with the same stage progression (scaffold → candidate → shadow → prod).

**What this ADR does NOT do**:

- Does NOT link against any real DJI MSDK / PSDK / Cloud API. The DJI MSDK lives in Android/iOS native code; Python cannot import it directly. The scaffold defines the CONTRACT that a future companion mobile app (or DJI Cloud API integration) consumes.
- Does NOT execute any real flight. Vendor adapters are `-scaffold` stage; they raise `NotImplementedError` on `serialize()` / `upload()` until adoption advances.
- Does NOT cover all 4 domains. Per ADR-0025, methane + agriculture are in stewardship; the asset-driven mission planners scaffolded here target solar + substation. Methane + agriculture target adapters can be added if/when stewardship is reactivated.
- Does NOT cover all vendors. DJI MSDK is the first scaffold; Skydio + MAVLink (PX4/ArduPilot) are explicitly forward-looking — adapter scaffolds for those vendors land in subsequent adoption ADRs.
- Does NOT include real geofencing logic. The `Geofence` dataclass is defined here; geofencing implementation (point-in-polygon checks against operator-supplied geofence GeoJSON, LAANC airspace classes, no-fly-zone overlays) lands in a follow-on ADR.

## Context

### Pre-existing state

Per CLAUDE.md `## Repo layout`: `missions/<site>/` is the assumed mission-storage convention; `compliance/jurisdictions/` covers regulatory surface; the `flight-ops` agent has been defined in `.claude/agents/` since the platform's discipline architecture started, but **no `flight_ops/` code module has existed until this commit**. The agent's responsibilities are scoped (mission planning, drone SDK integration, geofencing, RTK/PPK workflows, asset → flight plan) but the executable surface was empty.

Per ADR-0025 §"Reallocated capacity targets" (commit `84c5d354`, 2026-06-21):

> 1. **Flight-ops vendor SDK integration** — DJI MSDK / PSDK is the most-likely first integration (broadest hardware fleet support); secondary: Skydio + MAVLink/PX4. Owned by `flight-ops` agent.

ADR-0026 lands Priority 1 of the post-strategic-pivot reallocated capacity targets.

### Why DJI MSDK as the first vendor adapter

Three reasons:

1. **Broadest hardware fleet support.** DJI commercial drones (Matrice 350 / Matrice 30T / Mavic 3 Enterprise) dominate the utility-inspection drone fleet. Per the NIPSCO / Picarro public-utility deployment patterns surfaced in ADR-0023's research pass, DJI is the default fleet for distribution + transmission inspection work.
2. **Documented + stable SDK.** DJI publishes MSDK V5 (Android/iOS), PSDK (onboard companion compute), and the newer Cloud API (REST-able). Multiple integration surfaces give flexibility.
3. **NERC CIP-aligned mission auditability.** DJI's mission upload + telemetry stream patterns are documented to be auditable; useful for the NERC CIP customer playbook (ADR-0025 Priority 2).

### Why Python can't link MSDK directly + what that means for the scaffold

DJI MSDK is Android (Java/Kotlin) + iOS (Swift) only. The Python platform cannot import MSDK; it must produce mission specifications in a format a companion mobile app (or DJI Cloud API) consumes.

The scaffold therefore defines:

- **Vendor-agnostic Mission dataclass** in Python (`flight_ops/mission.py`). This is the contract.
- **Per-vendor exporter** (`flight_ops/adapters/dji_msdk.py`). At scaffold stage: raises `NotImplementedError` on `serialize()`. At candidate stage (future): produces a JSON file consumable by MSDK's `WaypointMissionV2` API + Cloud API mission upload. At prod stage: producer is field-tested against multiple drone units across multiple jurisdictions.
- **Telemetry contract** (`flight_ops/telemetry.py`). The companion app / Cloud API uploads telemetry back to the platform in this canonical format.

### Why a vendor-adapter pattern instead of a single MSDK-specific module

Per CLAUDE.md `flight-ops` agent scope: *"DJI MSDK/PSDK, MAVLink/PX4/ArduPilot, Skydio"*. The platform needs multi-vendor support eventually. A vendor-adapter pattern (mirroring the methane multi-head pattern from ADR-0008) means:

- Each vendor adapter implements the same Mission → vendor-format serialization contract.
- The asset-driven mission planners (`flight_ops/targets/solar_array.py`, `flight_ops/targets/substation.py` — forward work) produce a vendor-agnostic Mission; the operator picks the adapter at deployment time.
- Adding a vendor (Skydio; MAVLink) is a per-adapter ADR + scaffold commit; doesn't disturb other vendors.

---

## Decision

### Package layout (this commit)

```
flight_ops/
  __init__.py                 # package surface — Mission, Waypoint, GimbalAction, TelemetryRecord, MODEL_VERSION_REGISTRY
  _version.py                 # vendor adapter version registry (DJI MSDK at scaffold)
  mission.py                  # Mission, Waypoint, GimbalAction, FlightSpeed enum
  telemetry.py                # TelemetryRecord, TelemetryStream
  adapters/
    __init__.py               # adapter surface
    dji_msdk.py               # DjiMsdkExporter — scaffold; raises NotImplementedError
  README.md                   # module overview + cross-references
```

**Forward work** (NOT in this commit; named in §"Forward work" below):

- `flight_ops/targets/solar_array.py` + `flight_ops/targets/substation.py` (asset-driven mission planners)
- `flight_ops/geofence.py` (geofencing utilities)
- `flight_ops/adapters/skydio.py` + `flight_ops/adapters/mavlink.py` (other vendor adapters)
- Real DJI MSDK serialization (`DjiMsdkExporter.serialize()` implementation)

### Vendor adapter registry pattern

`flight_ops/_version.py` mirrors `ml/inference/<domain>/_version.py`:

```python
MODEL_VERSION_REGISTRY: dict[str, AdapterVersion] = {
    "dji_msdk": AdapterVersion("dji_msdk_exporter", "0.1.0", "scaffold"),
}
```

Stage progression mirrors the ML head pattern: `scaffold` → `candidate` → `shadow` → `prod`.

- **scaffold**: raises `NotImplementedError` on `serialize()`; no real flight execution possible.
- **candidate**: serialize() produces vendor-format JSON; tested against the vendor's emulator / simulator; no real flight execution.
- **shadow**: real flight execution against the vendor's hardware; observed-only (no customer deliverable depends on the output yet).
- **prod**: customer-deliverable-grade; multi-drone-unit field-tested across multiple jurisdictions.

### Mission contract (canonical; binding across all future vendor adapters)

`flight_ops/mission.py` defines:

- **`Mission`** (frozen dataclass): `mission_id`, `tenant_id`, `site_id`, `target_asset_kind`, `waypoints`, `gimbal_actions`, `home_lat`, `home_lon`, `home_alt_m_wgs84`, `flight_speed_m_s`, `max_altitude_m_agl`, `geofence_geojson`, `rtk_required`, `created_at_utc`.
- **`Waypoint`** (frozen dataclass): `index`, `lat`, `lon`, `alt_m_wgs84`, `hover_seconds`, `heading_deg`, `gimbal_action_index` (optional reference).
- **`GimbalAction`** (frozen dataclass): `index`, `pitch_deg`, `yaw_deg`, `capture_mode` (Literal: `none`, `single_shot`, `interval_2s`, `interval_5s`, `video`).
- **`FlightSpeed`** (str enum): `slow_2ms`, `normal_5ms`, `fast_8ms`.

**Tenant isolation**: `Mission.__post_init__` raises `ValueError` on empty `tenant_id` / `mission_id` / `site_id` — same pattern as `MethaneDetection`, `SolarDetection`, etc. (working agreement #2 precedence).

### Telemetry contract

`flight_ops/telemetry.py` defines:

- **`TelemetryRecord`** (frozen dataclass): `tenant_id`, `mission_id`, `site_id`, `timestamp_utc`, `lat`, `lon`, `alt_m_wgs84`, `battery_percent`, `rtk_fix` (Literal: `none`, `single`, `float`, `fixed`), `gps_satellites`, `gimbal_pitch_deg`, `gimbal_yaw_deg`, `vendor_telemetry_blob` (Any — vendor-specific extras; opaque to platform code).

**Tenant isolation**: same `__post_init__` pattern.

### Adapter contract (`flight_ops/adapters/dji_msdk.py`)

`DjiMsdkExporter` class with:

- `__init__(self, *, vendor_sdk_version: str)` — operator declares which MSDK version they're integrating against; recorded for audit.
- `serialize(self, mission: Mission) -> str` — returns vendor-format JSON. **Scaffold-stage: raises `NotImplementedError` with operator-readable explanation pointing at ADR-0026 + the candidate-stage requirements.**
- `parse_telemetry(self, blob: dict) -> TelemetryRecord` — converts MSDK telemetry to canonical TelemetryRecord. **Scaffold-stage: raises `NotImplementedError`.**

### Publishability gate (forward-looking)

Future `tnv/flight_ops.py` (NOT in this commit) will enforce: refuse to upload missions or persist telemetry from `-scaffold` adapters; same publishability discipline as `ml.inference.<domain>` heads.

---

## Consequences

### Positive

- **Greenfield `flight_ops/` module lands** — first executable surface for the `flight-ops` agent.
- **Mission contract is binding across vendors** — future Skydio / MAVLink adapters inherit the same data shape; no per-vendor schema drift.
- **Tenant isolation enforced at the dataclass layer** — working agreement #2 propagates into flight-ops automatically.
- **Vendor SDK version recorded** — operator-side audit trail of which MSDK version a mission was authored against.
- **Path to NERC CIP customer playbook (ADR-0025 Priority 2) opens** — mission auditability + telemetry-record retention are now defined.
- **Pre-existing platform discipline (scaffold/candidate/shadow/prod) transfers cleanly** — operators reading the module recognize the stage semantics immediately.

### Negative

- **Python cannot link MSDK natively.** The scaffold defines the contract but the actual MSDK calls happen in a future companion mobile app or via DJI Cloud API. Operators reading this ADR understand: ADR-0026's scaffold is the FIRST step; the mobile app + Cloud API integration are subsequent commits + ADRs.
- **No real flight execution possible yet.** The platform's flight-ops layer is documentation + contract until candidate-stage advancement.
- **`flight_ops/targets/` not yet authored** — asset-driven mission planners (solar array → mission; substation bay → mission) are forward work. Until they exist, mission specifications must be authored manually + that's not the platform's intent.
- **Tests cover dataclass shape + tenant isolation only** — no integration test against vendor emulator yet (scaffold-stage; appropriate).

### Mitigating actions

- **Forward work is explicitly named below** so future agents have a clear next-step list.
- **The `DjiMsdkExporter.serialize()` NotImplementedError message points at this ADR + the candidate-stage requirements** — future implementers find the spec without ADR-archaeology.
- **`flight_ops/README.md` documents the scaffold + cross-references** — module-local discovery path.

---

## Forward work (named; not in this commit)

| Surface | Owner |
|---|---|
| `flight_ops/targets/solar_array.py` — asset (solar array boundary GeoJSON) → mission planner | flight-ops + geospatial |
| `flight_ops/targets/substation.py` — asset (substation bay polygons + component list) → mission planner | flight-ops + geospatial |
| `flight_ops/geofence.py` — point-in-polygon checks; LAANC airspace overlays; no-fly-zone enforcement | flight-ops + compliance |
| `flight_ops/adapters/skydio.py` — second vendor adapter scaffold | flight-ops |
| `flight_ops/adapters/mavlink.py` — third vendor adapter scaffold (covers PX4 / ArduPilot) | flight-ops |
| `DjiMsdkExporter.serialize()` implementation — produces MSDK V5 `WaypointMissionV2` JSON | flight-ops |
| Companion Android/iOS app (separate sub-project) — consumes MSDK adapter output; runs the actual flights; uploads telemetry | mobile (new agent or operator-side) |
| `tnv/flight_ops.py` — publishability gate enforcement | backend |
| DJI Cloud API REST integration — alternative to mobile-app integration | flight-ops + backend |
| Reviewer agent pass at candidate-stage advancement | reviewer |

---

## Alternatives considered

### A. Skip the abstraction; write MSDK-specific Python that emits MSDK-format JSON directly

**Rejected**. Hard-coupling to MSDK at the first commit forecloses Skydio + MAVLink without rewrite. The methane multi-head pattern (ADR-0008) demonstrated that vendor-agnostic contracts pay off; flight-ops should benefit from the same discipline.

### B. Use DJI Cloud API (REST) instead of MSDK as the first integration target

**Considered + partially adopted**. The scaffold's vendor-adapter pattern accommodates EITHER MSDK-bound mobile app integration OR Cloud API REST integration — the Mission contract is the same. DJI MSDK is named as Priority 1 per ADR-0025; Cloud API is in forward work. Choosing one as the "first" is somewhat arbitrary; MSDK gives broader low-level control which matters for autonomous mission execution.

### C. Build on a community library (e.g., dronekit-python for MAVLink) instead of authoring from scratch

**Considered for MAVLink specifically**. dronekit-python is permissively licensed + widely used; could accelerate the MAVLink adapter. But this is the FIRST commit; the priority is the abstraction layer, not vendor depth. dronekit-python integration is an option for the future `flight_ops/adapters/mavlink.py` work.

### D. Defer flight-ops until per-tenant DPA flows land (ADR-0025 Priorities 3 + 4)

**Rejected**. Priority 1 in ADR-0025 was named first deliberately — flight-ops is what produces the data that everything downstream (per-tenant DPA, NERC CIP playbook, geo pipeline, review UI) processes. Doing it first un-blocks the downstream work.

### E. Author a single ADR covering all 3 vendor adapters (DJI + Skydio + MAVLink) up front

**Rejected**. Per-vendor adapter scaffolds should land per-vendor — each one will have vendor-specific gotchas (DJI's MSDK V5 → V4 transition; Skydio's API auth model; MAVLink's PX4 vs ArduPilot dialect differences) that deserve their own ADR. ADR-0026 is the FRAMEWORK ADR for the module + the first vendor adapter; future vendor adapters get their own ADRs (analogous to ADR-0019 + ADR-0020 same-day-paired Stage 1 frameworks for TDLAS + OGI).

---

## Verification

After this commit:

1. **Package importable**: `python -c "from flight_ops import Mission, Waypoint, GimbalAction, TelemetryRecord, MODEL_VERSION_REGISTRY"` succeeds.
2. **DJI MSDK adapter importable**: `python -c "from flight_ops.adapters.dji_msdk import DjiMsdkExporter"` succeeds.
3. **DJI MSDK adapter scaffold gate fires**: `DjiMsdkExporter(vendor_sdk_version="V5").serialize(...)` raises `NotImplementedError` with operator-readable message.
4. **Tenant isolation enforced**: constructing `Mission` with empty `tenant_id` raises `ValueError`.
5. **Pytest** — new tests in `tests/test_flight_ops_scaffold.py` pass; existing 197 tests unchanged.
6. **No imports from existing ML domain packages** — `flight_ops/` does not import from `ml.inference.*`, `thermography.*`, or `tnv.*`. Sibling-domain isolation per the `ml/inference/<domain>/_version.py` precedent.

---

## Cross-references

- ADR-0025: platform-focus strategic pivot — Priority 1 of the reallocated capacity targets is this work.
- ADR-0008: methane multi-head framework — closest sibling precedent for vendor-agnostic contracts + per-vendor adapter pattern.
- ADR-0013 / ADR-0017: substation Stage 2 framework + selection — flight-ops will eventually serve substation mission planning (Priority 4 substation Cand 6 DPA flow per ADR-0025).
- ADR-0012 / ADR-0021: solar Stage 2 framework + selection — flight-ops will eventually serve solar mission planning (Priority 3 solar Cand 6 onboarding per ADR-0025).
- `ml/inference/substation/_version.py` + sibling registries: the `_version.py` registry pattern + ModelVersion NamedTuple pattern that `flight_ops/_version.py` mirrors.
- `tests/test_invariants.py`: the platform's invariant test pattern; `tests/test_flight_ops_scaffold.py` follows the same shape.
- CLAUDE.md `## Repo layout` + `flight-ops` agent definition — establishes that `flight_ops/` was assumed to exist + this ADR + the scaffold lands it for real.
- `compliance/jurisdictions/` (forward-cross-reference): Part 107 / LAANC / BVLOS regulatory surface that flight-ops mission planning eventually must honor.

---

## Honest scope reminder

**This is a scaffold-layer adoption ADR.** The flight_ops/ package lands; the DJI MSDK adapter scaffold lands; the Mission + Telemetry contracts land. No real flight execution is possible until candidate-stage advancement (future commits + future ADRs).

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0025 | Platform-focus strategic pivot | Accepted; binding |
| **0026** | **Flight-ops module scaffold + DJI MSDK first vendor adapter (this)** | **Accepted (scaffold layer)** |

**`flight_ops/` is the first IN-FOCUS-domain forward-engineering work post-strategic-pivot.** It demonstrates that the pivot translates into concrete code, not just documentation. Pytest 197 → 197 + N (with new flight-ops tests passing).
