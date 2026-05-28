# Prompt 08 — Inverter / SCADA Correlation (The Differentiator)

**When to run:** After site detail view is functional.
**Purpose:** Build the feature that differentiates Terranova from Raptor/Zeitview.

---

Build the inverter correlation feature. This is Terranova's primary differentiator vs Raptor/Zeitview — connecting drone-detected module defects to actual production data.

Backend:

1. Add endpoint POST /api/v1/sites/{site_id}/inverter-data that accepts CSV upload with columns: timestamp, inverter_id (or string_id), kw_output, expected_kw (optional, computed if absent).
2. Parser supports common formats: AlsoEnergy, PowerTrack, generic CSV.
3. Store in inverter_readings table with proper indexing on (asset_id, timestamp).
4. Use the correlation_rules.py module (already provided in this repo) to evaluate findings — DO NOT replace this with an LLM or black-box model. Rules are auditable; that matters to enterprise customers.
5. Add endpoint GET /api/v1/sites/{site_id}/correlation that returns, for each affected inverter/string:
   - 30-day average kW vs expected
   - % underperformance
   - Linked drone-detected defects on that string
   - Estimated dollar impact (correlated, not just module-counted)
   - Output of evaluate() from correlation_rules.py

Frontend:

1. New tab on site detail page: "Production Correlation"
2. Default view: list of underperforming strings/inverters, sorted by $ impact
3. For each underperforming asset:
   - Mini sparkline showing 30 days of actual vs expected production
   - Linked drone defects (with thumbnails)
   - Recommended action (from correlation_rules output)
   - One-click export to work order with all the context

4. On the main map view, add a toggle: "Show production overlay" — colors strings by underperformance %, so the user can see hot spots both thermally AND electrically.

## Acceptance criteria
- Upload a sample SCADA CSV (commit a fixture) and see correlations appear in UI
- Production overlay on map visibly highlights underperforming strings
- Generated recommendations match the rules in correlation_rules.py
- Rules engine has unit tests covering each rule branch
