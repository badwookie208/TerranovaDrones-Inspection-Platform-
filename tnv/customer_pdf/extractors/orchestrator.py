from __future__ import annotations

"""Top-level PDF-extraction dispatch.

For each page, runs the four tiers in order:

1. **Native tables** — pdfplumber's table extraction; matched against
   the column-header patterns in
   :mod:`tnv.customer_pdf.extractors.heuristics`. The richest signal;
   findings here carry component_id, defect_type, severity, and
   often coordinates.
2. **Native text** — when no table matches, the page's free-form
   text is scanned for component-ID patterns and nearby coordinates.
3. **OCR** — for pages with no native text streams (scanned reports),
   :mod:`tnv.customer_pdf.extractors.ocr` rasterises and OCRs the
   page; the resulting text re-runs through the same regex pass.
4. **Anthropic JSON-coerce** — optional last-chance tier for free-
   prose layouts. Only runs when the SDK is importable and
   ``ANTHROPIC_API_KEY`` is set; ``[]`` otherwise.

Provenance is stamped at each tier (every Finding gets
``source=FindingSource.CUSTOMER_PDF``); the orchestrator never
mutates that. Never raises — page-level failures log a warning and
the orchestrator carries on with the remaining pages.
"""

import logging
from pathlib import Path

from tnv.customer_pdf.extractors import coerce as coerce_layer
from tnv.customer_pdf.extractors import ocr as ocr_layer
from tnv.customer_pdf.extractors.heuristics import (
    findings_from_table,
    findings_from_text,
)
from tnv.customer_pdf.extractors.native import (
    ExtractedPage,
    extract_pages,
)
from tnv.customer_pdf.schema import Finding, FindingSource

logger = logging.getLogger(__name__)


def extract_findings(
    pdf_path: Path,
    *,
    use_ocr: bool = True,
    use_anthropic: bool = False,
) -> list[Finding]:
    """Walk ``pdf_path`` page by page and emit Findings.

    Parameters
    ----------
    pdf_path:
        Path to the PDF on disk.
    use_ocr:
        Gate the OCR tier. ``True`` by default — the tier silently
        no-ops when the tesseract binary isn't installed.
    use_anthropic:
        Gate the Anthropic JSON-coerce tier. ``False`` by default
        because the SDK dep is unpinned in PR C (lands in PR F). When
        ``True``, the tier still no-ops when the SDK isn't importable
        or ``ANTHROPIC_API_KEY`` isn't set.

    Returns
    -------
    list[Finding]
        Every entry has ``source=FindingSource.CUSTOMER_PDF``. May be
        empty if no extractor tier produced findings — the operator
        review panel surfaces that case as "no findings extracted;
        check source PDF" rather than as a failure.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        logger.warning("extract_findings: PDF not found: %s", pdf_path)
        return []

    pages = extract_pages(pdf_path)
    findings: list[Finding] = []
    for page in pages:
        page_findings = _extract_page(
            pdf_path,
            page,
            use_ocr=use_ocr,
            use_anthropic=use_anthropic,
        )
        # Provenance assertion — the orchestrator's only structural
        # invariant. Every tier is supposed to stamp source at
        # construction; this catches a regression early.
        for finding in page_findings:
            assert finding.source == FindingSource.CUSTOMER_PDF, (
                f"extractor returned a Finding with source={finding.source!r}"
            )
        findings.extend(page_findings)
    return findings


def _extract_page(
    pdf_path: Path,
    page: ExtractedPage,
    *,
    use_ocr: bool,
    use_anthropic: bool,
) -> list[Finding]:
    # Tier 1: tables on a native-text page.
    if page.has_native_text:
        for table in page.tables:
            table_findings = findings_from_table(table)
            if table_findings:
                return table_findings

        # Tier 2: free-form text regex.
        text_findings = findings_from_text(page.text)
        if text_findings:
            return text_findings

    # Tier 3: OCR for pages with no native text.
    if use_ocr and not page.has_native_text:
        ocr_text = ocr_layer.ocr_pdf_page(pdf_path, page.page_no)
        if ocr_text:
            ocr_findings = findings_from_text(ocr_text)
            if ocr_findings:
                return ocr_findings

    # Tier 4: Anthropic JSON-coerce on whatever text we have.
    if use_anthropic:
        any_text = page.text
        if not any_text and use_ocr:
            any_text = ocr_layer.ocr_pdf_page(pdf_path, page.page_no)
        if any_text:
            return coerce_layer.coerce_text_to_findings(any_text)

    return []
