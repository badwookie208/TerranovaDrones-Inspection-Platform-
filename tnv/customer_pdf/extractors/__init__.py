"""PDF extraction layer (PR C of the customer_pdf arc).

Public API
----------

* :func:`extract_findings(pdf_path)` — top-level dispatch that walks a
  PDF page by page, trying native text + tables first, OCR fallback
  for scanned pages, and an optional Anthropic JSON-coerce pass for
  inconsistent vendor layouts. Returns a list of
  :class:`tnv.customer_pdf.schema.Finding` with ``source=customer_pdf``,
  ready to feed into the resolver from PR B.

Sub-modules (all stay below the package public surface):

* :mod:`tnv.customer_pdf.extractors.native` — pdfplumber wrappers
  for text + table extraction.
* :mod:`tnv.customer_pdf.extractors.heuristics` — pure-Python
  helpers that turn extracted text and tables into Findings.
  Knows nothing about how the text was extracted.
* :mod:`tnv.customer_pdf.extractors.ocr` — pytesseract fallback
  for scanned PDFs. Gracefully degrades if the tesseract binary
  isn't installed.
* :mod:`tnv.customer_pdf.extractors.coerce` — Anthropic
  JSON-coerce pass for free-form vendor layouts. Lazy-imports
  :mod:`anthropic` so the SDK dep stays optional until PR F.
* :mod:`tnv.customer_pdf.extractors.orchestrator` — top-level
  dispatch; what :func:`extract_findings` actually runs.
"""

from tnv.customer_pdf.extractors.orchestrator import extract_findings

__all__ = ["extract_findings"]
