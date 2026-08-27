# Locating a finding by electrical address, not by coordinate

**Status:** **SCOPED, not started.** One owner action (obtain the as-built string
map) and one decision (D-ADDR1).
**Date:** 2026-08-12
**Domain:** `ml/inference/solar/thermal/config.py::PANEL_GRID_SUPPLIED`,
`SolarDetection.module_id / inverter_id / string_id`,
`tnv/classify.py::_build_address`, `tnv/masking.py`.
**Origin:** the competitor benchmark
([[competitor-deliverable-benchmark-2026-08-12]]) — **the largest
deliverable-quality gap found.**

## What the market delivers and we do not

Zeitview's anomaly list carries no GPS at all. Every finding is located by
**electrical address**: Inverter ID / Combiner ID / Electrical ID / Client ID /
Stack ID / Position ID, where the position field encodes a row/module offset with
a compass sense. A repair crew navigates by asset identity.

We emit `module_id = "{frame_key}:{crop.module_key}"` — e.g. a 12-hex frame hash
plus `r1m4`. That is **frame-local by construction** and deliberately so: the
docstring on `_frame_key` explains that `module_key` alone would let a consumer
merge unrelated modules across thousands of frames. It is an excellent internal
identifier and a useless work order.

`SolarDetection` already carries `inverter_id` and `string_id`, and
`classify.py::_build_address` already renders `"INV-03 / STR-12 / MOD-08"`.
**Nothing populates them.** Every code path copies them through; none sources
them. The address renders as `"(unaddressed)"`.

## The hook exists, and its designed mechanism does not work here

`config.py` already anticipates this:

> ``PANEL_GRID_SUPPLIED``: If True, ``site.toml`` is expected to supply a
> panel-grid GeoJSON that the hotspot head can use to populate
> ``SolarDetection.module_id`` / ``inverter_id`` / ``string_id`` **from the
> detection centroid**.

🔴 **Reverse-geocoding from the centroid is defeated by the same error the RTK
gate is about.** Non-RTK positional error is 1–3 m; module pitch is 1.13 m
(`MODULE_WIDTH_M`). A centroid lookup against a panel grid would therefore assign
the **wrong module** a large fraction of the time — and, worse, would do it
*silently and confidently*, producing a work order that sends a crew to a healthy
module. An address that is wrong is worse than an address that is absent, in
exactly the way a misplaced defect marker is worse than none (#643).

⇒ **This is not "obtain the string map and switch the flag on."** The flag's
mechanism needs replacing, not enabling.

## Two candidate mechanisms

**(a) Topological, from flight structure.** A mapping flight is a serpentine over
known rows at known spacing. Within a frame the segmenter already resolves module
positions (`r<row>m<col>`), and consecutive frames overlap. If the flight's row
sequence can be tied to the array's row numbering ONCE per pass, position within
the row follows by counting — no absolute accuracy required. This is what
Zeitview's `<n>[<a>-<b>S,<c>-<d>N]` shape suggests: a relative offset with a
compass sense, not a coordinate.
⚠️ Needs the frame-to-frame matcher, which exists (`frame_tracks.json`), and a
row-anchoring step that does not exist.

**(b) Positional, with better geometry.** Fix the accuracy instead: RTK hardware
(none owned), PPK post-processing, or ground control points. Turns the problem
into the designed centroid lookup.
⚠️ [`rtk-tier-2026-08-03.md`](rtk-tier-2026-08-03.md) frames RTK as a **paid upsell**, so making addressing
depend on it would put a core deliverable feature behind the upsell.

⭐ (a) is the one worth scoping first: it works on flights ALREADY FLOWN, which
is the same argument that made frame-to-frame matching attractive.

## Proposed shape

**PR-1 — establish the input.** Define the panel-grid / string-map schema
`site.toml` would reference, and validate a real one from the customer. ⛔ Do not
design against an imagined file — that is the DJI Terra failure exactly (a whole
ingest path built on a synthetic fixture; every test passed).

**PR-2 — anchor a pass to a row.** The minimum viable topological step: given a
frame sequence and a row map, determine which physical row each pass covers, and
report the confidence of that assignment.

**PR-3 — populate the address, fail-closed.** Set `inverter_id` / `string_id`
only when the anchoring is confident; leave `"(unaddressed)"` otherwise. A
partially-addressed report is honest; a confidently-wrong address is not.

**PR-4 — put the address on the deliverable and the work-order CSV.** The CSV is
the artefact that leaves the platform.

## Decision owed

**D-ADDR1 — topological or positional?** (a) works on existing flights and needs
no hardware but requires a row-anchoring step nobody has built; (b) is the
designed path but needs positional accuracy the platform does not have and that
its own pricing treats as an upsell.
⚠️ Do not answer this before PR-1 — the customer's actual string map may itself
decide it. If Ørsted's map is keyed by row/position, (a) is natural; if it is
geospatial, (b) may be closer than it looks.

## Owner action

**Obtain the as-built string map from Ørsted.** They evidently already supply one
to Zeitview — the competitor's rows carry a populated client-side combiner/LBD
identifier — so **the data exists and is already shared with a vendor.** Nothing
here can start without it, and asking is free.

## Related

- [`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) — where this gap was found.
- [`frame-to-frame-matching-arc-2026-07-29.md`](frame-to-frame-matching-arc-2026-07-29.md) — the matcher mechanism (a) builds on.
- [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md) — the 1–3 m vs 1.13 m problem, same root.
