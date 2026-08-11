"""
Regenerate the demo bundle's page-preview PNGs from its PDF.

🔴 WHY THIS FILE EXISTS. `deliverable/preview/page-*.png` were TRACKED
artifacts produced by NO script. That is the #607 trap in its pure form: an
artifact nobody can reproduce cannot be kept in step with the thing it depicts,
so the previews silently drifted from the report they preview. Committing the
generator is the fix; the previews are now reproducible from the PDF.

Renders at 144 DPI (1224x1584 for US Letter), which reproduces the previously
committed PNGs PIXEL-FOR-PIXEL -- verified across all 30 pages, where only the
two pages with genuine content changes differed. The byte-level differences
against a naive re-render are PNG encoder metadata, not pixels, which is why
this script compares PIXELS and not bytes.

⭐ IDEMPOTENT BY DESIGN. A page is rewritten only when its pixels actually
change, so re-running produces an EMPTY git diff and a content change touches
only the pages it really affects. Rewriting all 30 every time would bury two
real changes in twenty-eight meaningless binary diffs -- and a diff nobody can
read is a diff nobody checks.

Run (after regenerate_sample_report.py, which produces the PDF):
    python scripts/regenerate_report_previews.py

Requires PyMuPDF, which is NOT in requirements.txt -- this is a maintainer
script, not part of the runtime or the test suite. Install with:
    pip install pymupdf
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SAMPLE_SITE = REPO_ROOT / "sites" / "permian-demo-block-a-2026-05-18"
PDF = SAMPLE_SITE / "deliverable" / f"{SAMPLE_SITE.name}-inspection-report.pdf"
PREVIEW_DIR = SAMPLE_SITE / "deliverable" / "preview"

#: US Letter at 144 DPI -> 1224x1584, matching the committed previews exactly.
DPI = 144


def _pixels_differ(a: Path, b: Path) -> bool:
    """True when two PNGs differ in PIXELS (not in encoder bytes)."""
    import numpy as np
    from PIL import Image

    if not b.exists():
        return True
    with Image.open(a) as ia, Image.open(b) as ib:
        if ia.size != ib.size:
            return True
        arr_a = np.asarray(ia.convert("RGB"), dtype=np.int16)
        arr_b = np.asarray(ib.convert("RGB"), dtype=np.int16)
    return bool((arr_a != arr_b).any())


def main() -> int:
    try:
        import fitz  # PyMuPDF
    except ImportError:
        print("PyMuPDF is required: pip install pymupdf", file=sys.stderr)
        return 2

    if not PDF.is_file():
        print(f"No PDF at {PDF}\nRun scripts/regenerate_sample_report.py first.",
              file=sys.stderr)
        return 2

    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="tnv-preview-"))

    written, unchanged = [], 0
    with fitz.open(PDF) as doc:
        page_count = doc.page_count
        for index, page in enumerate(doc, start=1):
            candidate = scratch / f"page-{index}.png"
            page.get_pixmap(dpi=DPI).save(candidate)
            target = PREVIEW_DIR / f"page-{index}.png"
            if _pixels_differ(candidate, target):
                target.write_bytes(candidate.read_bytes())
                written.append(index)
            else:
                unchanged += 1

    # 🔴 Stale pages from a SHORTER previous report would otherwise survive as
    # previews of pages that no longer exist -- the report would appear longer
    # than it is. Named, not silently removed.
    for orphan in sorted(PREVIEW_DIR.glob("page-*.png")):
        try:
            number = int(orphan.stem.split("-")[1])
        except (IndexError, ValueError):
            continue
        if number > page_count:
            print(f"Removing orphaned {orphan.name} (report is {page_count} pages)")
            orphan.unlink()

    print(f"{page_count} pages: {len(written)} rewritten, {unchanged} unchanged")
    if written:
        print("  rewritten: " + ", ".join(f"page-{n}" for n in written))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
