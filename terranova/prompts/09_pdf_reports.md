# Prompt 09 — PDF Report Generation

**When to run:** After correlation feature is working.
**Purpose:** Generate the artifact customers spend the most time with.

---

Build the PDF report generation. This is the artifact customers spend the most time with outside the platform — it needs to be polished.

Backend:

1. Use WeasyPrint (Python) for server-side HTML→PDF rendering.
2. Endpoint POST /api/v1/inspections/{id}/reports that generates a PDF and stores in S3, with a versioned URL.
3. Report template (Jinja2 + HTML/CSS) lives at /backend/app/reporting/templates/inspection_report.html — already provided in this repo. Use it as the canonical template.
4. Companion CSS at /backend/app/reporting/templates/report.css — also provided.

The template contains:
- Cover page with site info, customer logo
- Executive summary with KPI grid and priority actions
- Site overview with orthomosaic and defect distribution
- One page per critical defect (severity 4-5) with thermal + RGB + recommended action
- Production correlation section (when SCADA data exists)
- Defect inventory table
- Methodology page (IEC 62446-3 reference)

5. Implement Jinja filters used by the template:
   - format_date (ISO date → "May 26, 2026")
   - format_datetime (datetime → "May 26, 2026 14:32 UTC")
   - format_currency (number → "14,200" with commas)
   - format_pct (0.087 → "+8.7%")

Frontend:

1. Reports list page (per inspection): generated reports with timestamps, "Download" and "Regenerate" buttons
2. Report preview modal: embed PDF in iframe for quick viewing
3. Customer logo upload in organization settings → flows into reports

## Acceptance criteria
- Generate a real report for the 420MW site → it looks visibly better than a Raptor or Zeitview sample report I'll provide for comparison
- PDF renders correctly in Acrobat, Preview, and browser PDF viewers
- File size <15MB even with many images (use proper compression)
- Generation completes in <30s for a 200-defect inspection
