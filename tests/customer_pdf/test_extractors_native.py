from __future__ import annotations

"""Integration smoke for the native pdfplumber extractor.

Builds a real (matplotlib-generated) PDF with text content that
includes a known component-ID pattern, runs it through the full
extractor stack, and verifies the orchestrator picks the finding up.
The same fixture also exercises ``extract_pages.has_native_text`` —
matplotlib's PDF backend embeds real text streams, so the orchestrator
must pick the native tier (not OCR) on these pages.
"""

from pathlib import Path

import pytest

from tnv.customer_pdf.extractors import extract_findings
from tnv.customer_pdf.extractors.native import extract_pages
from tnv.customer_pdf.schema import FindingSource


@pytest.fixture
def native_text_pdf(tmp_path: Path) -> Path:
    """Tiny PDF with one page of native text — no tables, just prose
    that includes a component-ID pattern the regex picks up."""
    import matplotlib

    matplotlib.use("Agg")  # no display
    import matplotlib.pyplot as plt

    path = tmp_path / "native_text.pdf"
    fig = plt.figure(figsize=(8.5, 11))
    ax = fig.add_subplot(111)
    ax.axis("off")
    ax.text(
        0.1,
        0.9,
        "Customer Inspection Report — Solar Block A",
        fontsize=14,
        weight="bold",
    )
    ax.text(
        0.1,
        0.8,
        (
            "Field crew observed Panel INV-03/STR-12/MOD-08 with a thermal anomaly "
            "consistent with bypass diode failure. Location 31.605, -103.504."
        ),
        wrap=True,
        fontsize=10,
    )
    fig.savefig(path, format="pdf")
    plt.close(fig)
    return path


def test_extract_pages_reads_native_text(native_text_pdf: Path):
    pages = extract_pages(native_text_pdf)
    assert len(pages) == 1
    page = pages[0]
    assert page.page_no == 1
    assert page.has_native_text is True
    assert "INV-03/STR-12/MOD-08" in page.text


def test_extract_findings_end_to_end_native(native_text_pdf: Path):
    findings = extract_findings(native_text_pdf)
    assert len(findings) >= 1
    target = next(
        (f for f in findings if "MOD-08" in f.component_id), None
    )
    assert target is not None
    assert target.source == FindingSource.CUSTOMER_PDF
    # Coordinates picked up from the prose.
    assert target.coordinates is not None
    assert target.coordinates.x == pytest.approx(-103.504)
    assert target.coordinates.y == pytest.approx(31.605)


def test_extract_pages_returns_empty_for_invalid_path(tmp_path: Path):
    """pdfplumber raises on a non-PDF; extract_pages must swallow."""
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"not a pdf at all")
    pages = extract_pages(junk)
    assert pages == []


def test_extract_pages_returns_empty_for_missing_file(tmp_path: Path):
    pages = extract_pages(tmp_path / "missing.pdf")
    assert pages == []
