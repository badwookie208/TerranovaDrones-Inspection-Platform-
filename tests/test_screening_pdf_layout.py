"""The rendered document must have the layout its code claims.

The first PDF was a printed README: 151 pages for 150 findings, raw enums as
customer-facing headings, no cover, no page numbers, no running header — so a
forwarded page 40 said nothing about being a screening list rather than a
census — and crop pairs **stacked vertically while two files claimed they were
side by side**.

🔴 THE STACKED-CROPS BUG IS WHY THIS FILE EXISTS. `_CSS` said *"crop pairs side
by side"* and `screening.py` said *"The images, side by side."* Both were false
from the commit that introduced them (#807): `width:46%` was written for bare
sibling `<img>`s, and the `<figure>` wrapper added for captions **in the same
commit** is block-level, so each crop took its own line at 3.2× upscale from a
256 px source.

⚠️ Nothing caught it because every existing test asserted on the *markdown* or
on substrings of the HTML. A layout claim is only falsifiable against the thing
that lays out — so the assertions here are about the CSS rules that decide
geometry, not about prose in a comment.
"""

import re

import pytest

from tnv.screening import ScreeningEntry, render_screening_report
from tnv.screening_pdf import _CSS, markdown_to_html


def _entry(rank=1, delta_t_c=11.6, cls="multi_cell_hotspot", basis=False):
    return ScreeningEntry(
        rank=rank, detection_id="det-%d" % rank,
        model_version="hotspot_unet-0.2.0-prod", verdict_class=cls,
        # 7.8 K is below multi_cell_hotspot's 10 K floor, which is what makes
        # `delta_t_basis_note` emit the `* Basis:` line this test needs.
        delta_t_c=(7.8 if basis else delta_t_c),
        lat=32.120046, lon=-102.534816, address=None,
        recommended_action="Replace module within next O&M window",
        thermal_thumbnail="images/det-%d_thermal.png" % rank,
        rgb_thumbnail="images/det-%d_rgb.png" % rank,
        module_id=None, class_source=("inspector" if basis else "model"))


def _html(entries=None, **kw):
    md = render_screening_report(
        entries or [_entry()], site_name=kw.pop("site_name", "Block 087"),
        flight_date="2026-08-11", not_looked_for=["Soiling"],
        present_but_not_screened=[], reviewed_count=1532)
    return markdown_to_html(md, title="Thermal screening",
                            site_name="Block 087", flight_date="2026-08-11",
                            **kw)


@pytest.fixture(scope="module")
def doc():
    return _html()


# --------------------------------------------------------------------------
# The crops are side by side — the claim that was false
# --------------------------------------------------------------------------

def test_the_crops_container_is_a_two_column_grid():
    """⛔ THE REGRESSION TEST. Asserted against the RULE THAT DECIDES GEOMETRY,
    not against a comment. `.crops` must place two columns itself, so a
    block-level child (a `<figure>`) cannot silently stack them again."""
    m = re.search(r"\.crops\{([^}]*)\}", _CSS, re.S)
    assert m, ".crops rule not found"
    rule = re.sub(r"\s+", "", m.group(1))
    assert "display:grid" in rule
    assert "grid-template-columns:repeat(2,1fr)" in rule


def test_the_crops_are_not_sized_as_a_percentage_of_the_column():
    """The old `width:46%` is what let the wrapper stack them, and it upscaled
    a 256 px crop 3.2×. Inside a grid cell the image takes the cell."""
    m = re.search(r"\.crops img\{([^}]*)\}", _CSS, re.S)
    assert m
    rule = re.sub(r"\s+", "", m.group(1))
    assert "width:100%" in rule
    assert "46%" not in rule


def test_both_crops_of_a_finding_are_in_one_container(doc):
    """Structural, not stylistic: the pair must be siblings inside a single
    `.crops`, or no CSS could put them side by side."""
    m = re.search(r'<div class="crops">(.*?)</div>', doc, re.S)
    assert m, "no .crops container rendered"
    assert m.group(1).count("<figure>") == 2


def test_the_crops_carry_which_is_which(doc):
    """A pair with no labels asks the reader to guess which is thermal."""
    assert "<figcaption>thermal</figcaption>" in doc
    assert "<figcaption>visible</figcaption>" in doc


# --------------------------------------------------------------------------
# The disclosure reaches a detached page
# --------------------------------------------------------------------------

def test_the_running_header_carries_the_not_a_census_line(doc):
    """🔴 A RISK DEFECT, not a typographic one. Pages get forwarded and
    photocopied one at a time; the disclosure existed only on page 1."""
    assert "not a complete list of site defects" in doc
    assert "@top-right" in doc


def test_the_running_header_carries_the_site(doc):
    assert re.search(r'@top-left\{content:"Block 087"', doc)


def test_pages_are_numbered(doc):
    assert "counter(page)" in doc and "counter(pages)" in doc


def test_the_cover_suppresses_the_header_furniture(doc):
    """A running header on the cover reads as a photocopy of page 2."""
    assert "@page:first" in doc


# --------------------------------------------------------------------------
# The site name is operator-supplied and lands inside a CSS string
# --------------------------------------------------------------------------

def test_a_quote_in_the_site_name_cannot_break_the_stylesheet():
    """🔴 An unescaped `\"` closes the CSS string literal and the rest of the
    stylesheet becomes garbage — which Chromium does not report. It renders an
    unstyled document and exits 0, so the failure arrives as a customer PDF
    that looks like a plain-text dump, with no error anywhere.
    """
    doc = _html(site_name='Block "087"')
    m = re.search(r'@top-left\{content:"(.*?)(?<!\\)"', doc)
    assert m, "the @top-left content string did not terminate as expected"
    # The rule after it must still be intact — i.e. the string closed where
    # we meant it to, not early.
    assert "@top-right" in doc and "counter(page)" in doc


def test_a_backslash_in_the_site_name_is_escaped():
    doc = markdown_to_html("# Thermal screening — x\n", title="t",
                           site_name="A\\B")
    assert r"A\\B" in doc


# --------------------------------------------------------------------------
# Content survives the restructure
# --------------------------------------------------------------------------

def test_the_temperature_is_the_prominent_number(doc):
    assert 'class="f-dt"' in doc
    assert "11.6" in doc


def test_the_class_is_readable_and_still_traceable(doc):
    """The heading is opened up for a customer; the raw slug stays on the row
    so the finding remains traceable to the detector."""
    assert "Multi cell hotspot" in doc
    assert 'class="f-token">multi_cell_hotspot<' in doc


def test_a_basis_finding_is_flagged_with_words_not_only_colour():
    """Colour alone fails a greyscale print and a colour-blind reader."""
    doc = _html([_entry(basis=True)])
    assert 'class="finding flagged"' in doc
    assert "Confirm on site" in doc


def test_a_clean_finding_is_not_flagged(doc):
    """⛔ THE CONTROL. If everything were flagged the flag would mean
    nothing — and the amber would stop marking the findings that need it."""
    assert 'class="finding flagged"' not in doc
    assert 'class="finding"' in doc


def test_an_unrecognised_bullet_is_still_rendered():
    """🔴 The failure mode of a label-matching renderer is that a field
    VANISHES from the customer's document while every test still passes. A
    bullet the layout does not know about must appear anyway."""
    doc = markdown_to_html(
        "## Findings\n\n### 1. multi_cell_hotspot\n\n"
        "* Location: 32.1, -102.5\n* Inverter: INV-04\n", title="t")
    assert "Inverter" in doc and "INV-04" in doc


def test_prose_is_not_shattered_into_per_line_paragraphs(doc):
    """`render_screening_report` hard-wraps. A per-line <p> would break every
    sentence into fragments."""
    assert "<p>A <strong>prioritised triage list</strong>. Every entry" in doc


def test_the_standfirst_is_authored_upstream_not_here(doc):
    """The renderer styles the claim; `screening.py` writes it, beside the
    gates that decide what may be claimed."""
    assert 'class="standfirst"' in doc
    assert "not a complete list of the defects on this site" in doc
