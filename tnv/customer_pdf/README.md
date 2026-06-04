# `tnv.customer_pdf`

Customer-PDF ingestion → georef → label pipeline. Joins customer-supplied
inspection PDFs (the *what*) with Terra Nova's flight data and orthomosaics
(the *where*) into a single labeled deliverable.

> **Design rule.** A customer-supplied finding must never appear in the
> deliverable unattributed. Every `Finding` carries a `source` field
> (`customer_pdf` or `own_inspection`) which the rendering layer surfaces
> visually and the report PDF lists in its own column.

## Pipeline diagram

```
   customer PDF(s)                Terra Nova flight artefacts
        │                                    │
        ▼                                    ▼
   ┌─────────┐                       ┌────────────────┐
   │ extract │  ──── findings ──→    │  ortho_io      │
   │ (PR C)  │                       │  (geo header)  │
   └─────────┘                       └────────────────┘
                  │                         │
                  └──────► resolver ◄───────┘
                           (PR B — this PR)
                                │
                                ▼
                       findings + pixel pos
                                │
                                ▼
                          ┌──────────┐
                          │  render  │
                          │ (PR D)   │
                          └──────────┘
                                │
                                ▼
                  annotated ortho / GeoJSON / report PDF
```

## Build status

| PR | Module | Status |
|----|--------|--------|
| A  | `schema.py` — `Finding` + `FindingSource` + provenance plumbing | ✅ PR #59 |
| B  | `resolver.py` + `exif_reader.py` + `flight_log.py` + `ortho_io.py` (top-level) | ✅ PR #59 |
| C  | `extractors/` — pdfplumber + heuristics + tesseract OCR + optional Anthropic JSON-coerce | ✅ PR #64 |
| D  | `rendering/` — label drawing on ortho + asset plugins (solar shipped) | ✅ PR #65 |
| E  | Streamlit integration in `frontend/app.py` + `frontend/customer_pdf_review.py` | ✅ PR #66 |
| F  | NL query chat in `frontend/customer_pdf_chat.py` | ✅ this PR |

## Streamlit integration (PR E)

The Detection Review app at `frontend/app.py` gains a top-of-sidebar
view-switcher (`Detection Review` / `Customer PDF`). Selecting
`Customer PDF` renders the five-panel customer-intake view via
`frontend.customer_pdf_review.render(repo_root)`:

1. **Site picker + status header** — current site name + mtime of
   any existing `extracted.json` / `resolved.json`.
2. **Upload zone** — `st.file_uploader` writes PDFs into
   `<site>/customer_pdf/uploads/`.
3. **Extract** — button runs `extract_findings` on every uploaded PDF;
   merged output written to `<site>/customer_pdf/extracted.json`.
4. **Review table** — `st.dataframe` over the projected findings with
   source / severity / confidence / coords / pixel position columns.
5. **Manual placement** — operator picks an UNRESOLVED / unplaced
   finding, drops a pin on a Folium map (or types lat/lon directly),
   and the entry is stamped `ConfidenceTier.MANUAL`. Caller re-runs
   the resolver to snap to pixel space. Map centres on the target's
   existing coords → centroid of placed findings → `(0, 0)`; shows
   placed findings as small navy dots for context (PR #70).
6. **Labeled ortho** — inline preview of the PR D `*-labeled.png`
   when present; otherwise a copy-pasteable CLI hint.

The Streamlit layer is intentionally thin — the persistence /
projection / placement helpers live in `frontend/customer_pdf_io.py`
so they're unit-testable without a Streamlit AppTest.

## NL chat (PR F)

A sixth panel — "Ask the findings" — lets the operator type natural-
language questions over the structured findings. Example prompts the
brief calls out:

- *which components have no coordinate yet*
- *show all critical-severity findings from the customer PDF*
- *how many panels did their report flag vs. mine*

The chat operates over the structured findings JSON, not the raw
PDF text — Claude is given the system prompt + the full
`extracted.json` / `resolved.json` payload, then the operator's
question. Source provenance is baked into the system prompt:
`customer_pdf` findings are the customer's claim, `own_inspection`
findings are Terra Nova's, and Claude must filter accordingly when
asked "theirs vs ours" questions.

Requires `anthropic` (pinned at v0.105.2) + `ANTHROPIC_API_KEY` in
the environment. Without either, panel 6 shows a setup hint instead
of a broken widget. The chat helper module
(`frontend/customer_pdf_chat.py`) is pure-Python; the Streamlit
panel wiring lives in `frontend/customer_pdf_review.py`.

## Extractor dispatch (PR C)

`extract_findings(pdf_path)` walks the PDF page by page and tries
four tiers in order; the first to yield findings wins for that page.

1. **Native tables** via `pdfplumber.Page.extract_tables()`, matched
   against the column-header patterns in `extractors/heuristics.py`.
   Richest signal — yields component_id + defect_type + severity +
   often lat/lon.
2. **Native text** via `pdfplumber.Page.extract_text()`, scanned for
   component-ID patterns (`INV-XX/STR-XX/MOD-XX`, `MOD-XXX`, etc.) and
   nearby coordinates.
3. **OCR** via `pytesseract` for pages with no native text streams.
   Gracefully no-ops when the tesseract binary isn't installed.
4. **Anthropic JSON-coerce** (optional). Asks Claude to coerce free-
   prose layouts into the Finding JSON schema. Gated on
   `ANTHROPIC_API_KEY` + the SDK being importable — no-ops otherwise.

Every Finding emitted carries `source=FindingSource.CUSTOMER_PDF`;
the orchestrator asserts that invariant before returning. The Finding
records are ready to feed straight into the PR B resolver to pick up
ortho-anchored coordinates + pixel positions.

## Rendering (PR D)

`render_labels_on_ortho(ortho_path, findings, out_dir)` reads the
GeoTIFF, draws every Finding with a `pixel_position` set, and writes:

- `<ortho_stem>-labeled.png` — annotated PNG for the client review packet
- `<ortho_stem>-labeled.tif` — annotated GeoTIFF with the original
  CRS + affine preserved for downstream GIS / Streamlit map use

Visual axes per marker:

1. **Color** by severity (`critical` red → `high` orange → `medium`
   amber → `low` green → `info` blue → unknown grey). UNRESOLVED
   findings get a red diamond overlay.
2. **Source distinction** — `OWN_INSPECTION` findings are drawn with
   *filled* markers; `CUSTOMER_PDF` findings get *outline-only*
   markers + a small "C" badge above. Per the brief, customer-supplied
   findings must never appear unattributed.
3. **Review state** (PR #80) — `DISMISSED` findings get a grey
   diagonal ✗ cross drawn on top of everything else. The marker
   still draws (audit-trail transparency) but the cross signals
   "reviewed and waived." PENDING and CONFIRMED draw normally.

Per-vertical asset plugins live under `rendering/asset_plugins/`.
Shipped today:

* **solar** (PR #65 + PR #75) — panels / modules → squares,
  strings → horizontal bars, combiners / j-boxes → upright
  rectangles, inverters → hexagons, other → circles
* **substation** (PR #69) — bays → wide rectangles, transformers →
  squares, breakers / disconnects → diamonds, bushings / insulators
  → small circles, other → circles

Oil-field and utilities plugins land as those verticals expand on the
platform. `plugin_for_vertical(name)` falls back to solar for any
vertical without a registered plugin.

Findings without a `pixel_position` are skipped (counted into
`RenderResult.skipped_unplaced`) — drawing them at (0, 0) would mislead;
the PR E review panel surfaces them in a "needs placement" list.

CLI:

```
python -m tnv.customer_pdf render \
    --findings-in resolved.json \
    --ortho       site.tif \
    --out-dir     deliverable/ \
    --vertical    solar
```

## Accuracy tiers

`ConfidenceTier` records *how* a finding was placed; the rendering layer
flags low-tier resolutions for operator review.

| Tier | Expected accuracy | Source |
|------|-------------------|--------|
| `rtk_cm`           | ~1 cm  | RTK ground-truth fix or surveyed ortho |
| `standard_gps_m`   | ~3–5 m | Consumer GPS / EXIF GPS on source image / coords from PDF table |
| `flight_log_m`     | ~3–10 m | DJI flight-log telemetry interpolated by timestamp |
| `db_approx`        | varies | Site asset-DB centroid lookup |
| `manual`           | varies | Operator placement via the GUI |
| `unresolved`       | n/a    | No tier succeeded — needs manual placement |

## Coordinate-resolution fallback chain

Implemented by `resolver.resolve_finding`. Tries each tier in order; the
first to succeed wins. A finding outside the ortho's footprint falls
through to the next tier (don't trust a coordinate that lands offsite).

1. **Existing coordinates** on the Finding (e.g. extracted from a PDF
   table). Reprojected into the ortho CRS and bounds-checked.
2. **Source-image EXIF GPS** via `exif_reader.read_exif_gps`.
3. **Flight-log telemetry** via `flight_log.FlightLog.at(timestamp)` —
   nearest-neighbour by timestamp; linear interpolation is a TODO when
   a real DJI fixture lands.
4. **Asset-DB lookup** for `component_id` via the injected `AssetDB`
   protocol (`DictAssetDB` ships for in-memory / test use).

A finding that runs the chain without resolution stays at
`ConfidenceTier.UNRESOLVED`. The renderer (PR D) draws those at the
edge of the ortho with an "unplaced" badge so the operator can drag
them into position.

## CLI

```
python -m tnv.customer_pdf resolve \
    --findings-in   path/to/findings.json \
    --findings-out  path/to/resolved.json \
    --ortho         path/to/site.tif \
    --image-root    path/to/raw/images/ \    # optional, EXIF tier
    --flight-log    path/to/log.csv \         # optional, telemetry tier
    --asset-db      path/to/assets.json       # optional, asset-DB tier
```

Output prints a tier-by-tier tally — useful for the operator to gauge
how reliable the placements are before reviewing the map.

The `extract` and `render` subcommands are wired to argparse but emit
"not implemented" stubs; they land in PR C and PR D.

## Integration with the rest of `tnv/`

* `tnv.ortho_io` is a new top-level module that consolidates ortho
  CRS / affine / bounds reading from rasterio. Existing call sites
  (`tnv.validate`, `tnv.report`) are not modified in this PR — the
  utility is additive. Adoption migrates in a follow-up so the change
  has a single concern per PR.
* `Finding.source` is the platform's first formal provenance field; the
  pre-existing detection records in `tnv.detect` / `tnv.classify` have
  no equivalent today. Crossing those over is part of PR E (the
  Streamlit integration ingests both surfaces into the same review
  list and needs a single source-tag column).

## Tests

* `tests/customer_pdf/test_schema.py` — Finding + Coordinates round-
  trip, provenance is required at construction, enums use the documented
  string values.
* `tests/customer_pdf/test_ortho_io.py` — `OrthoContext.from_geotiff`
  reads CRS / affine / bounds correctly; `world_to_pixel` round-trips
  with `pixel_to_world`; `contains_xy` boundary check.
* `tests/customer_pdf/test_resolver.py` — every tier in isolation,
  fallback order, outside-ortho rejection, provenance preserved.
* `tests/customer_pdf/test_exif_reader.py` — real JPEG with GPS EXIF
  parses; non-image / no-GPS / corrupt-tag returns None.
* `tests/customer_pdf/test_flight_log.py` — CSV parsing, nearest-
  neighbour lookup, empty-log + bad-timestamp graceful fall-through.
* `tests/customer_pdf/test_cli.py` — `resolve` subcommand wires
  end-to-end; `extract` / `render` print "not implemented".
