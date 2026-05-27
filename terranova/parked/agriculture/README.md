# Parked: Agriculture

This vertical is **deferred until solar v1 ships**.

## Why this directory exists

The Terranova data model is intentionally generic across verticals — see [`docs/ARCHITECTURE.md`](../../docs/ARCHITECTURE.md) §"Data Model" and the `VerticalType` enum in [`backend/app/db/models.py`](../../backend/app/db/models.py). `VerticalType.AGRICULTURE` exists. Agriculture-specific asset types are not enumerated yet in `AssetType` — they will be added when activation begins (likely `FIELD`, `BLOCK`, `IRRIGATION_SEGMENT`, `PLANT_ROW`).

This README exists so the directory structure described in `README.md` is honest. The platform code itself doesn't reference this folder yet.

## What activation will require (not now)

- An `AssetType` enum extension migration (field / block / irrigation segment / row).
- A defect taxonomy. Less standardized than solar (no IEC equivalent); will draw from agronomy practice and customer-specific protocols.
- A rule engine that maps drone-derived indices to actionable interventions.
- Index processing pipeline: NDVI, NDRE, GNDVI, and thermal water-stress maps require multispectral or recalibrated NIR-capable sensors. The current `Inspection` model assumes thermal + RGB only — extend `sensors: JSONB` per the oil & gas note.
- Frontend: field-overlay-style maps differ meaningfully from solar's per-module markers. May need a new map layer mode.

## Asset hierarchy (sketch)

```
Field
├── Block / Management zone
│   └── Plant row (optional, for orchard / vineyard customers)
└── Irrigation segment
```

## Primary inspection modes (sketch)

- NDVI / NDRE — crop vigor and chlorophyll content
- Thermal water-stress detection
- Pest / disease hotspot identification
- Yield variability mapping (correlation with subsequent harvest data)

## When to revisit

After solar v1 has 3+ paying customers and an agriculture customer signal exists. Not before.
