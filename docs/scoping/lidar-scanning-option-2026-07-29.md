# LiDAR as a scanning option — scoping

**Status:** SCOPED, NOT STARTED. No code, no hardware commitment. This memo
exists to make the decision legible before money or an arc is spent.
**Raised:** 2026-07-29 (owner).
**Drivers named by the owner:** (2) vegetation encroachment / shading,
(3) construction + commissioning as-built, (4) a customer asked /
competitive differentiation. **Explicitly NOT** (1) asset addressing.

---

## The constraint to state first

**LiDAR measures geometry, not temperature.** It cannot detect a hotspot, a
bypass diode, or a string outage. Every defect class the platform currently
finds is thermal. So LiDAR is **an additional service line with its own
deliverables**, never a substitute for or an improvement to the thermal
inspection. Scoping it as "better scanning" would be a category error.

That framing matters because it sets the bar: LiDAR has to justify itself as
revenue or as a capability customers ask for — not as a fix for the detector.

---

## Hardware reality — this is a capital decision, not a software arc

The **M3T cannot carry a LiDAR payload.** The Mavic 3 Enterprise airframe has
an integrated fixed sensor; DJI's LiDAR payloads (Zenmuse L-series) mount on
the M300/M350-class airframe. A LiDAR capability therefore means **a second
aircraft plus payload**, not a software feature.

- [CONFIRM] current DJI lineup, payload compatibility and pricing before any
  commitment — figures move, and this memo should not carry an invented number.
- [CONFIRM] whether any credible third-party micro-LiDAR exists for the M3
  platform (assumed no; verify rather than trust this assumption).

### The second payoff nobody counted

An M350-class airframe brings **RTK**. That independently fixes a problem the
platform is measurably suffering from today, and which has nothing to do with
LiDAR:

- no-RTK GPS error is **1–3 m (~68 px)**, larger than a module (1.13 m)
- so the gold set had to be labelled and scored in **pixel space**, not WGS84
- and the anomaly **count is dedup-tolerance-determined** (gap-review C5, a
  15× swing) because the 2.0 m merge tolerance is inside the GPS error
- deliverables are currently gated on `rtk_absent_acknowledged` (PR #454)

⇒ **If the airframe is bought, RTK comes with it and C5 largely dissolves.**
That belongs in the ROI calculation for the purchase even though the owner did
not pick asset addressing as a driver.

---

## What actually needs LiDAR vs. what the `_V` frames already give

Every thermal flight already captures a paired **`_V` RGB frame** (parity is
enforced at ingest). Structure-from-motion over those frames yields a point
cloud and a DSM with no new hardware. So the honest question per use case is
"does this need LiDAR, or is SfM enough?"

| Use case | SfM from existing `_V` | LiDAR advantage | Verdict |
|---|---|---|---|
| Substation vegetation **clearance to conductor** | canopy top + conductor are both top surfaces — likely adequate | better vertical precision | **SfM probably suffices** |
| **Under-array** vegetation height (solar) | ✗ grass beneath panels is not visible from above | penetrates to ground under structures | **LiDAR genuinely needed** |
| Construction earthworks / volumes | good on bare ground pre-build | better in low light / low texture | SfM likely adequate |
| Pile plumb + height, torque-tube alignment | marginal at 3 cm GSD | mm-class vertical, direct ranging | **LiDAR clearly better** |
| DSM/DTM under vegetation | ✗ SfM sees canopy, not ground | the classic LiDAR case | **LiDAR needed** |
| As-built row geometry | adequate | better | SfM first |

**Reading:** driver (3) construction/as-built is mostly reachable via SfM;
driver (2) splits — substation clearance probably does not need LiDAR, but
**under-array solar vegetation does**. That is the single strongest technical
case in the list.

⚠️ This matters commercially: an SfM-first path costs a vendor integration
(already named in ADR-0030 forward work) instead of an airframe.

---

## Where it lands in the codebase

Not greenfield. There is a documented, deliberately vendor-agnostic slot:

- **`geo/pipelines/`** is at **scaffold tier** — `stitch()` / `generate()`
  raise `NotImplementedError` with operator-readable messages pointing at
  ADR-0030. Candidate-stage advancement is "a per-vendor wrap, not a per-vendor
  rewrite" (ADR-0030 §Consequences), and forward work already names NodeODM /
  Pix4D Engine / OpenDroneMap as the vendor choice.
- **`geo/` is isolated by rule** — no imports from `ml.inference.*`,
  `thermography.*`, `tnv.*`, `flight_ops.*` (ADR-0030 verification §7). Any
  point-cloud/LiDAR work must respect that boundary.
- **`ml/inference/substation/models/vegetation_encroachment.py`** already
  exists at `-scaffold` and its model card states the dependency outright:
  `vegetation_height_estimate_m` is **always `None`**, and clearance distance
  "requires structure-from-motion or LiDAR-derived heights from the `geo/`
  photogrammetry pipeline (not yet shipped)". Regulatory basis: **NESC §232**,
  **OSHA 1910.269** minimum-approach-distance tables.

⇒ The cheapest first increment is **not LiDAR at all**: it is giving
`geo/pipelines` a real SfM implementation so the vegetation model can emit a
height and stop being a bbox-area proxy.

---

## Strategy fit

- **ADR-0025 / strategic direction:** vertical focus is **solar + substation
  only**. Vegetation and construction on those two verticals are IN scope.
  This must not become a wedge for reactivating methane/agriculture.
- **Competitive Move #5 Phase 2 (construction)** is **gated** on ≥5 paid
  commissioning customers OR an EPC deal OR an existing customer asking.
  Driver (3) is Move #5 Phase 2 work — **the gate applies.** If an EPC is
  asking, that is the gate opening, and it should be recorded as such.
- **Priority #2 (fresh-hire operator UX):** a LiDAR mission adds a second
  airframe, a second payload, a second processing path and a new deliverable
  type. That is a lot of new operator surface; GUI-first applies to all of it.
- **Priority #3 (robust backend):** a new deliverable type needs the same
  multi-tenant isolation, audit-log integration and publishability gating as
  every other one. Not a bolt-on.

---

## Open owner decisions (NOT answered here)

1. **Who asked, and for what deliverable?** Driver (4) is the one that sets
   commercial priority, and it is currently unspecified. A named customer
   wanting a named artefact changes sequencing completely.
2. **SfM-first or LiDAR-first?** The table above says SfM covers most of
   drivers (2)+(3) for the price of a vendor integration. Buying an airframe
   to do what the `_V` frames already support would be the expensive path.
3. **Is Move #5 Phase 2's gate open?** If yes, say so explicitly and record
   which condition was met.
4. **Does the RTK payoff change the airframe decision?** C5 is a real, measured
   defect that RTK fixes; that may justify the airframe on its own merits.
5. **Deliverable definition.** What does the customer receive — a point cloud?
   a DSM? a clearance report? a volumes table? Nothing can be scoped until the
   artefact is named.
6. **Who flies it?** A second airframe is a second training + maintenance +
   insurance burden on a one-pilot operation.

---

## What this memo deliberately does NOT do

- Commit to hardware, a vendor, or a schedule.
- Assert prices (every figure above is `[CONFIRM]`).
- Start an arc. There is no PR associated with this memo.
- Treat LiDAR as an improvement to thermal defect detection. It is not.

**Next step is a decision, not code:** answer (1) and (2) above. If the answer
to (2) is SfM-first, the arc is "advance `geo/pipelines` to candidate stage per
ADR-0030 forward work" and no hardware is needed to start.
