# Glossary

Domain vocabulary for engineers and AI agents working on Terranova. If you don't know what a term means, look it up here before writing code that touches it.

## Solar / PV

**Module** — A single solar panel. Typically 60, 72, or 144 half-cells per module. Modern utility-scale modules are 400–700 Wp.

**Cell** — One photovoltaic unit within a module. Modules are made of cells wired in series.

**String** — A series-connected set of modules feeding one input on a combiner or inverter. String length depends on voltage limits (e.g., 1500V systems allow ~28–30 modules per string).

**Combiner** — Combines multiple strings into one DC output. Houses fuses for each string. Typical combiner has 8–24 string inputs.

**Inverter** — Converts DC from modules into AC for the grid. Two main types: central (large, MW-scale, often outdoor cabinet) and string (smaller, distributed, one per ~30 modules).

**MPPT** — Maximum Power Point Tracking. The inverter algorithm that finds the optimal voltage/current to extract maximum power. An inverter typically has multiple MPPT channels.

**BOS** — Balance of System. Everything in a solar plant that's not modules or inverters: wiring, racking, combiners, transformers, monitoring, etc.

**MC4** — Standard PV connector. The plug-and-socket pair connecting modules together. A faulty MC4 is a common cause of string-level issues that aren't visible thermally on modules.

**Tracker / Tracker Row** — Mechanism that rotates modules to follow the sun. Single-axis trackers are standard in utility-scale. A "row" is the unit of tracking.

**Wp / kWp / MWp** — Watts peak / kilowatts peak / megawatts peak. Nameplate capacity at standard test conditions (1000 W/m² irradiance, 25°C).

**Capacity factor** — Actual energy produced over a period / theoretical max. Utility solar typically 18–28%.

**IPP** — Independent Power Producer. The asset owner of a solar plant (e.g., NextEra, Brookfield, EDF Renewables).

**O&M** — Operations and Maintenance. The team or contractor responsible for keeping the plant running.

**Asset manager** — Sits between the IPP and O&M, owns plant financial performance. Your primary buyer.

## Defects

**Hotspot** — A localized thermal anomaly. Single-cell hotspots may be benign (cell-level defects within bypass diode tolerance). Multi-cell hotspots indicate sub-string failures.

**Bypass diode** — A diode wired across a group of cells (typically 20–24 cells) that routes current around shaded/damaged cells. Bypass diode failure causes a characteristic thermal signature: the whole cell group goes warm.

**PID (Potential Induced Degradation)** — A degradation pattern caused by voltage stress between cells and frame. Shows as a distinctive thermal pattern that progresses over time. Mitigated by PID boxes, grounding changes, or replacement.

**LID (Light Induced Degradation)** — Initial degradation in the first hours of sun exposure. Not a defect; expected.

**Cell crack** — Microcracks from handling, hail, or thermal stress. May or may not be thermally visible depending on severity and electrical isolation.

**Soiling** — Surface contamination (dust, bird droppings, pollen, snow) reducing irradiance to cells. Causes uniform underperformance, not localized hotspots.

**String outage** — An entire string producing zero or near-zero output. Usually a fuse, MC4, or junction box failure, not a module problem.

**Junction box failure** — The plastic enclosure on the back of a module containing connections and bypass diodes. Failure shows as elevated temperature at the module edge.

**IV curve** — Current-voltage curve. Tracing it on-site reveals failure mode (cell damage, mismatch, bypass diode, etc.). The gold-standard diagnostic but requires physical access.

**Electroluminescence (EL)** — Imaging technique that runs current backwards through modules and captures NIR emission. Reveals microcracks invisible thermally. Usually done at night or in dark conditions.

## Inspection / Drone

**Thermal / IR** — Infrared imaging. Detects surface temperature. Standard for solar inspections at irradiance >600 W/m².

**Radiometric** — Thermal image where each pixel has an actual temperature value, not just a relative color. DJI R-JPEG format.

**R-JPEG** — DJI's radiometric thermal format. Looks like a JPEG but contains embedded temperature data. Must be parsed with DJI SDK or Terra to extract.

**RGB / Visible** — Standard color imagery. Used alongside thermal for context and identifying physical damage, soiling, vegetation.

**Delta-T (ΔT)** — Temperature difference. Typically the difference between a defect and adjacent normal modules. Severity correlates with ΔT magnitude.

**Orthomosaic** — A geometrically corrected, stitched aerial image where every pixel has a true map coordinate. Used as the base layer for displaying defects.

**GSD (Ground Sampling Distance)** — Pixel size in real-world units, e.g., 2 cm/px. Lower altitude = lower GSD = more detail.

**AGL (Above Ground Level)** — Altitude relative to the terrain below, not sea level. Solar inspections typically fly at 30–60m AGL.

**Nadir** — Camera pointing straight down. Standard for solar mosaics.

**Mission planning** — Pre-flight programming of the drone's flight path. Tools: DJI Pilot 2, DroneDeploy, Pix4Dcapture.

**M3T / Mavic 3 Thermal** — DJI's mid-range thermal-equipped drone. Workhorse for small-to-mid solar inspections. Has 640×512 thermal + 48MP RGB.

**M30T / Matrice 30T** — Enterprise-tier DJI with longer flight times and rugged build. Common on larger inspections.

**DJI Terra** — DJI's photogrammetry and inspection software. Handles thermal stitching, defect detection, and basic reporting. v1 of Terranova uses Terra for processing.

**NDAA-compliant** — Drones compliant with US National Defense Authorization Act (Section 848). Excludes Chinese-manufactured drones (DJI). Required for many utility and federal contracts. Skydio, Parrot, Autel (some), Brinc are NDAA options.

## Standards & References

**IEC 62446-3** — International standard for outdoor IR thermography of PV modules. Defines capture conditions, defect categories, and reporting. The reference for inspection methodology.

**IEC 61215 / 61730** — Module qualification and safety standards. Reference points for warranty discussions.

**NFPA 70 / NEC** — National Electrical Code. Relevant for understanding combiner/string wiring.

**UL 3741** — PV hazard control standard.

## Production / SCADA

**SCADA** — Supervisory Control and Data Acquisition. The system collecting real-time data from inverters and other plant equipment.

**Power monitoring platforms** — AlsoEnergy (PowerTrack), QuickBase, Power Factors, Locus Energy, Solar-Log. These aggregate SCADA data into a usable interface.

**PR (Performance Ratio)** — Ratio of actual energy output to theoretical output given measured irradiance. Industry KPI, typically 0.75–0.85 for healthy plants.

**Availability** — % of time the plant was capable of producing power. Different from production-based metrics.

**Curtailment** — Forced reduction in output, usually by the grid operator. Not a plant defect but affects production data interpretation.

**Clipping** — Inverter limiting AC output below DC capacity at peak irradiance. Designed behavior, not a defect.

## Financial

**LCOE (Levelized Cost of Energy)** — Total lifecycle cost / total lifecycle production. The denominator any underperformance affects.

**PPA (Power Purchase Agreement)** — Long-term contract to sell power at a fixed or escalating price. Affects how a kWh of recovered production is valued.

**Truck roll** — Sending a field tech to a site. Costs $500–$2000 depending on geography. Truck rolls have to be justified by the value of the work performed.

**Payback** — Months for the recovered production to pay for the repair (parts + truck roll + labor).

## Industry Players

**Raptor Maps** — Boston-based, solar-pure inspection software. Largest competitor. Strong on solar, weak on cross-vertical.

**Zeitview (formerly DroneBase)** — Broader vertical (solar, wind, real estate). Mid-market.

**Heliolytics** — Toronto-based, services-led inspection. Manned-aircraft heritage.

**SkySpecs** — Wind-focused, expanding to solar.

**NovaSource, SOLV Energy** — Major third-party O&M providers. Potential customers and partners.

## Acronyms Quick Reference

- AGL: Above Ground Level
- BOS: Balance of System
- EL: Electroluminescence
- GSD: Ground Sampling Distance
- IPP: Independent Power Producer
- IR: Infrared
- IV: Current-Voltage
- LID: Light Induced Degradation
- MPPT: Maximum Power Point Tracking
- O&M: Operations & Maintenance
- PID: Potential Induced Degradation
- PPA: Power Purchase Agreement
- PR: Performance Ratio
- PV: Photovoltaic
- R-JPEG: Radiometric JPEG
- SCADA: Supervisory Control And Data Acquisition
- Wp: Watts peak
