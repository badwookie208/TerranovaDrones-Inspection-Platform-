# Parked: Oil & Gas

This vertical is **deferred until solar v1 ships**.

## Why this directory exists

The Terranova data model is intentionally generic across verticals — see [`docs/ARCHITECTURE.md`](../../docs/ARCHITECTURE.md) §"Data Model" and the `VerticalType` enum in [`backend/app/db/models.py`](../../backend/app/db/models.py). `VerticalType.OIL_GAS` exists. Oil & gas asset types are not enumerated yet in `AssetType` — they will be added when activation begins (likely `PIPELINE_SEGMENT`, `VALVE`, `PUMP`, `COMPRESSOR`, `TANK`).

This README exists so the directory structure described in `README.md` is honest. The platform code itself doesn't reference this folder yet.

## What activation will require (not now)

- An `AssetType` enum extension migration adding pipeline / valve / pump / compressor / tank.
- A defect taxonomy seed migration. Reference standards: **API 1160** (pipeline integrity), **40 CFR Part 60 Subpart OOOOa** (methane emissions), **API 510 / 570** (pressure vessel / piping inspection).
- A rule engine that correlates leaks and corrosion with operational telemetry (pressure drop, throughput).
- Sensor fusion: methane drones use OGI (optical gas imaging) and TDLAS in addition to RGB+thermal. The `Inspection` model's `thermal_sensor` / `rgb_sensor` fields will need a generic `sensors: JSONB` extension — surface as a schema decision in the activation prompt.
- Distinct PDF template — oil & gas reports lean on leak localization maps more than thermal-defect imagery.

## Asset hierarchy (sketch)

```
Asset (well pad / pipeline corridor)
├── Pipeline segment
│   ├── Joint / weld
│   └── Valve
├── Pump / Compressor station
└── Storage tank
```

## Primary inspection modes (sketch)

- Methane leak detection (OGI / TDLAS)
- Corrosion / paint degradation mapping (RGB)
- Pipeline encroachment & right-of-way surveys
- Tank vapor / pressure relief monitoring

## NDAA-compliant drones may be required

Oil & gas customers (especially in US federal-adjacent jurisdictions) often require NDAA-compliant drones, which excludes DJI. This is a meaningful constraint on the ingestion path — see `docs/GLOSSARY.md` "NDAA-compliant" entry. Plan accordingly when activating.

## When to revisit

After solar v1 has 3+ paying customers and an oil & gas customer signal exists. Not before.
