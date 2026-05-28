# Parked: Substation

This vertical is **deferred until solar v1 ships**.

## Why this directory exists

The Terranova data model is intentionally generic across verticals — see [`docs/ARCHITECTURE.md`](../../docs/ARCHITECTURE.md) §"Data Model" and the `VerticalType` / `AssetType` enums in [`backend/app/db/models.py`](../../backend/app/db/models.py). The schema already supports substation assets via `AssetType.TRANSFORMER`, `AssetType.SWITCHGEAR`, and `AssetType.BUSHING`, and `VerticalType.SUBSTATION`. **No schema migration will be required to activate.**

This README exists so the directory structure described in `README.md` is honest. The platform code itself doesn't reference this folder yet.

## What activation will require (not now)

When the team has bandwidth post-solar-v1, an activation pass needs:

- A defect taxonomy seed migration analogous to `backend/alembic/versions/0002_seed_solar_defects.py`. Reference standards: **IEEE C57.91** (transformer thermal evaluation), **IEC 60076-7** (transformer loading guide), **IEEE C37.04** (switchgear).
- A rule engine analogous to `backend/app/services/correlation_rules.py`, correlating thermal anomalies with substation-side telemetry (load curves, oil temperature, dissolved gas analysis if available).
- Frontend asset-hierarchy views for the Transformer → Bushing / Switchgear tree.
- PDF report template — likely a substation-specific cover and methodology page; reuse the rest of `inspection_report.html`.

## Asset hierarchy (sketch)

```
Substation
├── Transformer
│   ├── Bushing (HV / LV)
│   └── Tap changer
├── Switchgear
│   ├── Circuit breaker
│   └── Disconnector
└── Bus
```

## Primary defect modes (sketch)

- Bushing thermal degradation
- Transformer tank / radiator hotspots
- Switchgear arcing and connection heating
- Transformer oil leaks (RGB-detectable)

## When to revisit

After solar v1 has 3+ paying customers and a substation customer signal exists. Not before.
