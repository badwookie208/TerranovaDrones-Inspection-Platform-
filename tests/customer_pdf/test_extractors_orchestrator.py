from __future__ import annotations

"""Tests for the top-level extractor dispatch.

The pdfplumber + OCR + Anthropic layers are monkeypatched so we can
exercise the four-tier fallback chain without spinning real pdfplumber
calls. Real-PDF smoke is covered by ``test_extractors_native.py``.
"""

from pathlib import Path

import pytest

from tnv.customer_pdf.extractors import orchestrator
from tnv.customer_pdf.extractors.native import ExtractedPage
from tnv.customer_pdf.schema import (
    Coordinates,
    Finding,
    FindingSource,
)


def _make_pdf(tmp_path: Path) -> Path:
    """Just a path; the orchestrator doesn't open the file because we
    monkeypatch ``extract_pages``. But it has to exist for the
    ``pdf_path.is_file()`` guard."""
    path = tmp_path / "fake.pdf"
    path.write_bytes(b"%PDF-1.4\n%fake\n")
    return path


def _patch_pages(monkeypatch, pages: list[ExtractedPage]) -> None:
    monkeypatch.setattr(orchestrator, "extract_pages", lambda _p: pages)


# ---------------------------------------------------------------------------
# Tier 1 — tables
# ---------------------------------------------------------------------------


def test_table_tier_resolves(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="header text on the page",
        tables=[[
            ["Component", "Defect", "Severity"],
            ["MOD-01", "hot spot", "high"],
            ["MOD-02", "soiling", "low"],
        ]],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])

    findings = orchestrator.extract_findings(pdf)
    assert len(findings) == 2
    assert all(f.source == FindingSource.CUSTOMER_PDF for f in findings)


def test_table_tier_skips_non_finding_tables(tmp_path: Path, monkeypatch):
    """A table whose headers don't match the finding patterns should
    fall through to the text tier."""
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="Inspector noted MOD-99 with bypass diode failure.",
        tables=[[
            ["Page", "Section", "Status"],
            ["1", "Summary", "Reviewed"],
        ]],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])

    findings = orchestrator.extract_findings(pdf)
    assert len(findings) == 1
    assert findings[0].component_id == "MOD-99"


# ---------------------------------------------------------------------------
# Tier 2 — native text regex
# ---------------------------------------------------------------------------


def test_text_tier_resolves(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="Free prose. MOD-42 had a hot spot at 31.60, -103.50.",
        tables=[],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])

    findings = orchestrator.extract_findings(pdf)
    assert len(findings) == 1
    assert findings[0].component_id == "MOD-42"
    assert findings[0].coordinates is not None


# ---------------------------------------------------------------------------
# Tier 3 — OCR fallback for scanned pages
# ---------------------------------------------------------------------------


def test_ocr_tier_fires_for_pages_with_no_native_text(
    tmp_path: Path, monkeypatch
):
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(page_no=1, text="", tables=[], has_native_text=False)
    _patch_pages(monkeypatch, [page])
    monkeypatch.setattr(
        orchestrator.ocr_layer,
        "ocr_pdf_page",
        lambda _path, _no: "Scanned report. MOD-7 with hot spot.",
    )

    findings = orchestrator.extract_findings(pdf)
    assert len(findings) == 1
    assert findings[0].component_id == "MOD-7"


def test_ocr_tier_silent_when_no_text_returned(
    tmp_path: Path, monkeypatch
):
    """Tesseract not installed → ocr_pdf_page returns "". Orchestrator
    should produce no findings without raising."""
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(page_no=1, text="", tables=[], has_native_text=False)
    _patch_pages(monkeypatch, [page])
    monkeypatch.setattr(orchestrator.ocr_layer, "ocr_pdf_page", lambda _p, _n: "")

    assert orchestrator.extract_findings(pdf) == []


def test_use_ocr_false_disables_tier(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(page_no=1, text="", tables=[], has_native_text=False)
    _patch_pages(monkeypatch, [page])
    # If OCR were called, it would return findings — but use_ocr=False
    # gates it out.
    called: list[int] = []

    def _ocr(_path, _no):
        called.append(1)
        return "MOD-1 hot spot"

    monkeypatch.setattr(orchestrator.ocr_layer, "ocr_pdf_page", _ocr)
    findings = orchestrator.extract_findings(pdf, use_ocr=False)
    assert called == []
    assert findings == []


# ---------------------------------------------------------------------------
# Tier 4 — Anthropic coerce
# ---------------------------------------------------------------------------


def test_anthropic_tier_is_off_by_default(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="prose with no component references",
        tables=[],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])
    called: list[str] = []

    def _coerce(text):
        called.append(text)
        return []

    monkeypatch.setattr(
        orchestrator.coerce_layer, "coerce_text_to_findings", _coerce
    )
    orchestrator.extract_findings(pdf)
    assert called == []


def test_anthropic_tier_runs_when_enabled(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="prose with no component references",
        tables=[],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])

    forged_finding = Finding.new(
        source=FindingSource.CUSTOMER_PDF,
        component_id="ANTHROPIC-1",
        defect_type="bypass",
        coordinates=Coordinates(x=-103.5, y=31.6),
    )
    monkeypatch.setattr(
        orchestrator.coerce_layer,
        "coerce_text_to_findings",
        lambda _text: [forged_finding],
    )

    findings = orchestrator.extract_findings(pdf, use_anthropic=True)
    assert len(findings) == 1
    assert findings[0].component_id == "ANTHROPIC-1"


# ---------------------------------------------------------------------------
# Provenance + edge cases
# ---------------------------------------------------------------------------


def test_missing_pdf_returns_empty_without_raising(tmp_path: Path):
    assert orchestrator.extract_findings(tmp_path / "missing.pdf") == []


def test_pdfplumber_failure_returns_empty(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    _patch_pages(monkeypatch, [])
    assert orchestrator.extract_findings(pdf) == []


def test_provenance_assertion_holds_across_all_tiers(
    tmp_path: Path, monkeypatch
):
    """Every Finding the orchestrator returns must carry
    source=CUSTOMER_PDF; the orchestrator asserts this."""
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="MOD-1 hot spot at 31.6, -103.5.",
        tables=[],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])
    findings = orchestrator.extract_findings(pdf)
    assert all(f.source == FindingSource.CUSTOMER_PDF for f in findings)


def test_table_findings_take_priority_over_text(tmp_path: Path, monkeypatch):
    """A page with both a finding-shaped table AND a stray
    component-ID mention in the prose should yield the table findings
    only — table is the richer signal."""
    pdf = _make_pdf(tmp_path)
    page = ExtractedPage(
        page_no=1,
        text="Also see MOD-99 elsewhere.",
        tables=[[
            ["Component", "Defect"],
            ["MOD-01", "soiling"],
        ]],
        has_native_text=True,
    )
    _patch_pages(monkeypatch, [page])
    findings = orchestrator.extract_findings(pdf)
    assert len(findings) == 1
    assert findings[0].component_id == "MOD-01"


def test_multiple_pages_concat_findings(tmp_path: Path, monkeypatch):
    pdf = _make_pdf(tmp_path)
    pages = [
        ExtractedPage(
            page_no=1,
            text="MOD-1 hot spot.",
            tables=[],
            has_native_text=True,
        ),
        ExtractedPage(
            page_no=2,
            text="MOD-2 bypass diode.",
            tables=[],
            has_native_text=True,
        ),
    ]
    _patch_pages(monkeypatch, pages)
    findings = orchestrator.extract_findings(pdf)
    assert [f.component_id for f in findings] == ["MOD-1", "MOD-2"]
