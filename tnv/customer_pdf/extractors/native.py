from __future__ import annotations

"""Native text + table extraction via :mod:`pdfplumber`.

Thin wrapper around pdfplumber so the orchestrator can stay focused on
dispatch + provenance. Each extracted page is exposed as an
:class:`ExtractedPage` carrying the raw text, any tables found, and a
flag for whether the page appeared to have real text streams (used by
the orchestrator to decide whether to fall through to OCR).

Stitcher-agnostic: works the same on Pix4D's PDFs, DroneDeploy's,
Solis's, etc. The pdfplumber side is read-only; we never write the
input PDF.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_MIN_TEXT_CHARS_PER_PAGE = 20
"""A page with fewer than this many characters of extracted text is
treated as "no native text" — the orchestrator will fall through to
OCR. Cover page banners + page numbers + headers/footers easily
exceed 20 chars, so the threshold catches the scanned-page case
without false-positives on light-content native pages."""


@dataclass
class ExtractedPage:
    """One PDF page after pdfplumber has had a look at it.

    Attributes
    ----------
    page_no:
        1-indexed page number (matches what the operator sees in a
        viewer).
    text:
        All native text streams concatenated, line-broken as
        pdfplumber emits them.
    tables:
        List of tables; each table is a list of rows; each row is a
        list of cell strings. Empty when no tables are detected.
    has_native_text:
        ``False`` when the page has < :data:`_MIN_TEXT_CHARS_PER_PAGE`
        characters of extracted text (likely scanned / image-only).
        The orchestrator gates the OCR fallback on this.
    """

    page_no: int
    text: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)
    has_native_text: bool = False


def extract_pages(pdf_path: Path) -> list[ExtractedPage]:
    """Open ``pdf_path`` with pdfplumber and snapshot per-page text +
    tables.

    Never raises on a malformed PDF — pdfplumber's own error is logged
    at ``warning`` and an empty list returned. (PR C's contract: the
    extractor must not be able to take down a job; the operator gets
    no findings, sees the empty result in the review panel, and
    inspects the source PDF.)
    """
    import pdfplumber

    pdf_path = Path(pdf_path)
    pages: list[ExtractedPage] = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for idx, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                try:
                    tables = page.extract_tables() or []
                except Exception as exc:  # pragma: no cover — defensive
                    logger.warning(
                        "extract_pages: table extraction failed on page %d of %s: %s",
                        idx,
                        pdf_path,
                        exc,
                    )
                    tables = []
                pages.append(
                    ExtractedPage(
                        page_no=idx,
                        text=text,
                        tables=[
                            [
                                [cell or "" for cell in row]
                                for row in (table or [])
                            ]
                            for table in tables
                        ],
                        has_native_text=len(text) >= _MIN_TEXT_CHARS_PER_PAGE,
                    )
                )
    except Exception as exc:
        logger.warning("extract_pages: pdfplumber failed on %s: %s", pdf_path, exc)
        return []
    return pages
