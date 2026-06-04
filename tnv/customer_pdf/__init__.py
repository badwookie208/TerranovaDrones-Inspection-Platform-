"""Customer-PDF ingestion → georef → label pipeline.

Joins customer-supplied inspection PDFs (the *what*) with Terra Nova's
flight data and orthomosaics (the *where*) into a single labeled
deliverable. The orthomosaic is the spatial ground truth; every
finding gets reprojected into the ortho's CRS before being placed.

Sub-modules
-----------

* :mod:`tnv.customer_pdf.schema` — :class:`Finding` dataclass +
  ``FindingSource`` / ``ConfidenceTier`` enums. Provenance is
  baked in: every Finding declares ``source ∈ {customer_pdf,
  own_inspection}`` so customer-supplied findings are never
  silently emitted as Terra Nova's own.
* :mod:`tnv.customer_pdf.resolver` — the coordinate-resolution
  fallback chain (ortho geotransform → EXIF GPS → flight-log
  telemetry → asset DB → manual flag). Records the tier that
  succeeded on each finding.
* :mod:`tnv.customer_pdf.exif_reader` — reads source-image EXIF
  GPS via :mod:`exifread`.
* :mod:`tnv.customer_pdf.flight_log` — flight-log abstraction;
  one CSV parser shipped, DJI .DAT/.txt/.srt parsers land in a
  follow-up PR.
* :mod:`tnv.customer_pdf.cli` — operator CLI entry point;
  stubbed for PDF extraction (PR C) and rendering (PR D), live
  for the coordinate-resolution step.

Build plan (see the README in this directory):

* PR A: scaffold + Finding schema + provenance plumbing (this PR).
* PR B: coordinate-resolution fallback chain (this PR).
* PR C: PDF extraction (pdfplumber / PyMuPDF / OCR fallback +
  optional Anthropic JSON-coerce pass).
* PR D: rendering — label drawing on ortho + thermal raster.
* PR E: Streamlit integration in ``frontend/app.py``.
* PR F: NL query chat over structured findings (optional).
"""

from tnv.customer_pdf.schema import (
    ConfidenceTier,
    Coordinates,
    Finding,
    FindingSource,
    PixelPosition,
)

__all__ = [
    "ConfidenceTier",
    "Coordinates",
    "Finding",
    "FindingSource",
    "PixelPosition",
]
