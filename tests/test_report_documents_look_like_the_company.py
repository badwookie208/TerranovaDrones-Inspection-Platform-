"""The customer deliverable renders in the typeface it asks for, and its cover
does not lead with the least certain number in the document.

Two defects, both invisible in the artefact rather than in a stack trace.

WHAT THESE GUARDS DO NOT COVER, said plainly. They check the stylesheets and
the files beside them; they do NOT render a PDF and read its font objects back.
That check exists and was run by hand when the fonts landed --

    before: CLPPNU+Verdana-Bold, GUYZZF+Verdana
    after:  QUWLDS+Inter-Bold, LNXIQZ+Inter, ZBEAAE+JetBrains-Mono

-- but it cannot live here: CI deliberately does not install WeasyPrint (see
`terranova/backend/tests/test_multi_tenant_isolation.py`, which carries the scar
from an `importorskip` that turned a real assertion into a CI-only skip and let
a cross-org isolation bug through). A guard that silently skips on the one
machine that matters is worse than a documented gap.

So the residual risk is narrow and named: if `renderer.render_pdf`'s `base_url`
stops pointing at the templates directory, the @font-face URLs stop resolving,
the PDFs revert to a substitute face, and nothing in this file goes red. That
belongs with the renderer's own tests, not with the stylesheets.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_TEMPLATES = (
    REPO_ROOT / "terranova" / "backend" / "app" / "reporting" / "templates"
)
FONTS = BACKEND_TEMPLATES / "fonts"


# ---------------------------------------------------------------------------
# The typeface is real
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "stylesheet", sorted(p.name for p in BACKEND_TEMPLATES.glob("*.css"))
)
def test_every_named_font_is_actually_shipped(stylesheet):
    """The stylesheets asked for Inter and JetBrains Mono. The Dockerfile
    installs only `fonts-dejavu`, there was no @font-face anywhere, and no
    font file shipped — so every PDF ever produced rendered in DejaVu Sans
    while the CSS said otherwise. A missing font does not error; it
    substitutes silently and the document still renders.

    PER STYLESHEET, not across all of them concatenated. The first cut of
    this test joined every .css together and compared the SETS, so deleting
    the @font-face block from one file still passed on the strength of the
    other — while that file's PDF fell straight back to DejaVu. Caught by
    mutation-testing it. Each document carries its own faces or it has none.
    """
    css = (BACKEND_TEMPLATES / stylesheet).read_text(encoding="utf-8")
    named = set(re.findall(r"font-family:[^;]*?'([^']+)'", css))
    named -= {"-apple-system", "system-ui"}
    if not named:
        pytest.skip(f"{stylesheet} names no quoted families")
    declared = set(
        re.findall(r"@font-face\s*\{[^}]*?font-family:\s*'([^']+)'", css, re.S)
    )
    missing = sorted(named - declared)
    assert not missing, f"{stylesheet} names but never provides: {missing}"


def test_the_font_files_exist_and_are_real_woff2():
    """An @font-face pointing at nothing fails exactly like having no rule at
    all — silently, back to DejaVu."""
    files = sorted(FONTS.glob("*.woff2"))
    assert files, "no font files shipped"
    for f in files:
        assert f.read_bytes()[:4] == b"wOF2", f"{f.name} is not a woff2 file"


def test_every_font_face_src_resolves_to_a_shipped_file():
    css = "\n".join(
        p.read_text(encoding="utf-8") for p in BACKEND_TEMPLATES.glob("*.css")
    )
    for rel in set(re.findall(r"url\('([^']+\.woff2)'\)", css)):
        assert (BACKEND_TEMPLATES / rel).is_file(), rel


def test_each_bundled_font_carries_its_licence():
    """Both are SIL OFL 1.1, which permits redistribution provided the licence
    travels with the files. Shipping the binary without it would not."""
    licences = "\n".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in FONTS.glob("*OFL*.txt")
    )
    assert "SIL Open Font License" in licences
    assert "Inter Project Authors" in licences
    assert "JetBrains Mono Project Authors" in licences


# ---------------------------------------------------------------------------
# The logo is the wordmark, not a square of empty space
# ---------------------------------------------------------------------------

def test_the_brand_mark_is_cropped_to_its_ink():
    """`terranova-drones-logo.png` is 1024x1024 with the artwork filling 19.5%
    of the height, so `width: 200pt` rendered a 39pt wordmark inside a 200pt
    box — and a negative margin existed to claw back some of the gap."""
    from PIL import Image

    mark = Image.open(BACKEND_TEMPLATES / "terranova-mark.png")
    w, h = mark.size
    aspect = w / h
    assert 3.0 < aspect < 3.6, f"mark aspect {aspect:.2f} — is it still cropped?"


def test_the_documents_that_embed_a_logo_use_the_cropped_mark():
    for name in ("invoice.html", "quote.html"):
        body = (BACKEND_TEMPLATES / name).read_text(encoding="utf-8")
        assert "terranova-mark.png" in body, name
        assert "terranova-drones-logo.png" not in body, name


# ---------------------------------------------------------------------------
# The cover does not lead with a point estimate
# ---------------------------------------------------------------------------

def test_the_cover_does_not_lead_with_an_unbracketed_dollar_figure():
    """Owner decision 2026-09-14. The cover carried a 28pt bold point estimate
    with no bracket and no method, while the same quantity two pages later is a
    midpoint WITH a printed range -- so the largest number in the document was
    the least certain one.

    Deliberately blocks ANY rendered money expression on the cover, not just
    the one variable that was there. A guard naming a single identifier is
    satisfied by re-adding the same headline through a different field, which
    is the likeliest way this comes back.
    """
    body = (REPO_ROOT / "templates" / "report.html.j2").read_text(encoding="utf-8")
    cover, _, _rest = body.partition("cover-footer")
    assert cover != body, "cover-footer marker gone -- this guard is not looking at the cover"

    # Jinja comments are prose, not output. The removal is RECORDED in one, so
    # leaving them in would make this guard fail on its own explanation.
    cover = re.sub(r"\{#.*?#\}", "", cover, flags=re.S)

    money = re.findall(r"\$\s*\{\{.*?\}\}", cover, flags=re.S)
    money += [
        m for m in re.findall(r"\{\{.*?\}\}", cover, flags=re.S)
        if "_usd" in m or "currency" in m.lower()
    ]
    assert not money, f"a dollar figure is back on the cover: {money}"


def test_the_figure_still_appears_with_its_range_further_in():
    """Removed from the COVER, not from the report. Losing it entirely would
    trade one dishonesty for another."""
    body = (REPO_ROOT / "templates" / "report.html.j2").read_text(encoding="utf-8")
    assert "annual_revenue_loss_usd_max" in body, "the range disappeared"
    assert "has_loss_range" in body


def test_the_committed_mark_is_what_the_generator_produces():
    """The mark is a TRACKED, customer-facing artifact, so it needs a generator
    and a guard tying the two together. Without one it drifts from the master
    the way `deliverable/preview/*.png` once did -- an artifact nobody can
    reproduce cannot be kept in step with the thing it depicts.

    Compares PIXELS, not bytes: PNG encoders differ between Pillow versions and
    a byte comparison would fail for reasons that have nothing to do with the
    artwork.
    """
    import sys

    from PIL import Image

    scripts = REPO_ROOT / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    from regenerate_brand_mark import build

    committed = Image.open(BACKEND_TEMPLATES / "terranova-mark.png").convert("RGBA")
    fresh = build()
    assert committed.size == fresh.size, (
        f"committed mark is {committed.size}, generator makes {fresh.size} -- "
        "run: python scripts/regenerate_brand_mark.py"
    )
    assert committed.tobytes() == fresh.tobytes(), (
        "the committed mark no longer matches a fresh crop of the master -- "
        "run: python scripts/regenerate_brand_mark.py"
    )


def test_the_logo_width_preserves_the_historical_wordmark_size():
    """Cropping away empty canvas must NOT resize the brand. The master laid out
    at the old `width: 200pt` put the wordmark on the page 133.6pt wide, so the
    cropped mark has to be laid out at that same 133.6pt to land identically.

    Without this, tightening the crop silently ENLARGES the logo on every
    invoice and quote, and nothing anywhere renders an error.
    """
    from PIL import Image

    master = Image.open(BACKEND_TEMPLATES / "terranova-drones-logo.png")
    mark = Image.open(BACKEND_TEMPLATES / "terranova-mark.png")

    historical_pt = mark.size[0] * (200.0 / master.size[0])

    css = (BACKEND_TEMPLATES / "quote.css").read_text(encoding="utf-8")
    # Strip CSS comments first. The rule's own comment quotes the OLD 200pt
    # while explaining the change, and a naive search finds that instead --
    # which is how this assertion first "passed" the wrong number.
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    block = css[css.index(".brand-logo"):]
    match = re.search(r"width:\s*([\d.]+)pt", block)
    assert match is not None, ".brand-logo declares no pt width"
    declared = float(match.group(1))

    assert abs(declared - historical_pt) < 0.5, (
        f".brand-logo is {declared}pt but the wordmark historically rendered "
        f"{historical_pt:.1f}pt wide -- the crop resized the brand"
    )
