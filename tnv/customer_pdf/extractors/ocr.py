from __future__ import annotations

"""Tesseract OCR fallback for scanned / photo PDFs.

Pages where pdfplumber can't extract real text streams
(:attr:`ExtractedPage.has_native_text` False) get rasterised via
pdfplumber's page-to-image path and handed to tesseract. The result
is plain-text that flows back into the same
:func:`tnv.customer_pdf.extractors.heuristics.findings_from_text`
path the native extractor uses.

Tesseract is a system binary (not bundled with pip's ``pytesseract``)
— the Windows operator laptop may or may not have it installed.
:func:`is_available` probes for the binary at call time; the
orchestrator skips this tier when False instead of raising. This
keeps the operator workflow unchanged on machines without OCR;
scanned PDFs simply produce no findings and the operator falls back
to manual entry.
"""

import logging
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def is_available() -> bool:
    """True iff both :mod:`pytesseract` and the tesseract binary are
    importable / executable. Cached because the probe spawns a
    subprocess; the answer doesn't change during a process lifetime."""
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    try:
        pytesseract.get_tesseract_version()
    except (EnvironmentError, OSError):
        return False
    return True


def ocr_pdf_page(pdf_path: Path, page_no: int, *, dpi: int = 200) -> str:
    """OCR a single page of ``pdf_path`` (1-indexed). Returns the
    extracted text or ``""`` on any failure.

    Renders the page at ``dpi`` (200 is a good balance for inspection
    PDFs — sharper text than 150, half the memory of 300). Higher DPI
    means slower per-page; the orchestrator stays at the default
    unless a customer report has tiny fonts and the operator passes
    ``--ocr-dpi``.
    """
    if not is_available():
        return ""
    try:
        import pdfplumber
        import pytesseract

        with pdfplumber.open(pdf_path) as pdf:
            if page_no < 1 or page_no > len(pdf.pages):
                return ""
            page = pdf.pages[page_no - 1]
            image = page.to_image(resolution=dpi).original
            return pytesseract.image_to_string(image) or ""
    except Exception as exc:
        logger.warning(
            "ocr_pdf_page: OCR failed on page %d of %s: %s",
            page_no,
            pdf_path,
            exc,
        )
        return ""
