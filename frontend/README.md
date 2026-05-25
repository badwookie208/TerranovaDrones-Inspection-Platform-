# Detection Review UI

A read-only Streamlit app for inspecting drone detection results without
opening XLSX or QGIS files. Operators point their browser at localhost and
see detections on a map plus a filterable table, with domain-specific detail
panels.

## What it does

- Auto-discovers every `sites/*/` directory that has at least one domain
  summary file under `analysis/`.
- Shows summary stats (detection count, extractions, model versions,
  completed_at_utc, unpublishable flag).
- Renders detections on a Folium/OpenStreetMap map; markers are colour-coded
  by domain (red=methane, orange=solar, blue=substation, green=agriculture).
- Displays a prominent red banner when any domain marks the run unpublishable,
  showing the full `unpublishable_reasons` list.
- Provides a filterable `st.dataframe` with confidence slider and
  class/tier text filter.
- Shows full record JSON in an expandable detail panel.

## In scope

- All four domains: methane, solar PV, substation, agriculture.
- Summary stats and per-domain breakdown expander.
- Map marker click -> detail panel.
- Detection table with row-level JSON expander.
- Unpublishable banner surfacing scaffold-tag refusals.

## Out of scope

- Ortho / thermal raster overlays (no georeferenced rasters).
- Detection editing or annotation (read-only by design).
- Report / PDF export.
- Mission planner, flight telemetry.
- Authentication / multi-tenant isolation (single-tenant local-laptop tool).
- Per-domain ML re-runs from the UI.

## How to run

1. Install dependencies into the project venv:

       pip install streamlit folium streamlit-folium

2. Generate demo data (only needed once):

       python scripts/generate_review_demo_data.py

3. Launch with the PowerShell helper:

       .\bin\tnv-review.ps1

   Or directly:

       streamlit run frontend/app.py

4. Open http://localhost:8501 in your browser.

## File layout

```
frontend/
    __init__.py
    app.py              Main Streamlit application
    domain_config.py    Per-domain constants (files, colours, columns)
    review_data.py      Loaders: discover_sites, load_summary, load_detections
    README.md           This file

scripts/
    generate_review_demo_data.py   Writes demo JSON into sites/demo-review-2026-05-22/

bin/
    tnv-review.ps1      PowerShell launcher

sites/
    demo-review-2026-05-22/
        site.toml
        analysis/       Populated by the demo data generator
```

## Domain file-name quirk

Solar's pipeline (`tnv/detect.py`) writes `detect_summary.json`, not
`solar_summary.json`. The domain config reflects this exactly — the UI reads
`detect_summary.json` for the solar domain.
