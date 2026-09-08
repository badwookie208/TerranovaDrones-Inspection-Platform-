"""The screening bundle must be openable by the person it is sent to.

⛔ The first bundle sent to a customer went out as `screening-report.md` plus a
296-file `images/` folder. Most recipients see raw
`![thermal crop, finding 1](images/....png)` syntax, and the crops — **the
entire evidentiary basis of every finding** — do not render at all.

Every check the bundle had passed up to that point was about whether its
*contents* were honest. None was about whether its *container* was openable.

⚠️ **And the PDF path was broken in a way that could not be seen.** Headless
Edge resolves `--print-to-pdf` against ITS OWN working directory, so a relative
path makes it log "Failed to write file", **exit 0**, and produce nothing. The
only symptom reaching the caller was `RuntimeError("Edge did not produce a
PDF")`. It never bit the inspection report, whose caller happens to pass an
absolute path.

⚠️ I first diagnosed that as image-load timing and added
`--virtual-time-budget` / `--run-all-compositor-stages-before-draw`. Measured
against the real 300-image report: absolute path with **no** extra flags
renders 30.3 MB in 3.9 s, and the flags change nothing. They were reverted.
`test_no_unmeasured_flags_crept_in` keeps them out.
"""

from pathlib import Path

import re

import pytest

from tnv.screening_pdf import markdown_to_html, write_screening_pdf


# --------------------------------------------------------------------------
# The bug: a relative path makes Edge write nothing and exit 0
# --------------------------------------------------------------------------

def test_html_to_pdf_passes_edge_an_absolute_path(tmp_path, monkeypatch):
    """Deterministic, and needs no browser: intercept the command line.

    Asserting on the produced PDF would make this test skip wherever Edge is
    absent — which is exactly where a regression would land unnoticed.
    """
    import subprocess

    import tnv.report as report

    html = tmp_path / "r.html"
    html.write_text("<html><body>x</body></html>", encoding="utf-8")

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        # Edge would write the file here; emulate that so the existence
        # check downstream passes and we reach the assertions.
        for arg in cmd:
            if str(arg).startswith("--print-to-pdf="):
                Path(str(arg).split("=", 1)[1]).write_bytes(b"%PDF-1.4\n")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(report, "find_edge", lambda: "msedge.exe")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.chdir(tmp_path.parent)

    report.html_to_pdf(Path(html.name) if False else html)

    pdf_arg = next(a for a in seen["cmd"] if str(a).startswith("--print-to-pdf="))
    out = Path(str(pdf_arg).split("=", 1)[1])
    assert out.is_absolute(), f"Edge was given a relative path: {out}"


def test_a_relative_input_path_still_yields_an_absolute_output(tmp_path, monkeypatch):
    """The actual failing shape: the caller passes a relative html path."""
    import subprocess

    import tnv.report as report

    (tmp_path / "b").mkdir()
    html = tmp_path / "b" / "r.html"
    html.write_text("<html></html>", encoding="utf-8")

    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        for arg in cmd:
            if str(arg).startswith("--print-to-pdf="):
                Path(str(arg).split("=", 1)[1]).write_bytes(b"%PDF-1.4\n")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(report, "find_edge", lambda: "msedge.exe")
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.chdir(tmp_path)

    report.html_to_pdf(Path("b/r.html"))
    pdf_arg = next(a for a in seen["cmd"] if str(a).startswith("--print-to-pdf="))
    assert Path(str(pdf_arg).split("=", 1)[1]).is_absolute()


def test_no_unmeasured_flags_crept_in():
    """Keeps out the flags my first (wrong) diagnosis added.

    They looked load-bearing and were not: measured on the real 300-image
    report, they changed neither the output nor the 3.9 s runtime. Flags that
    nobody can point at a measurement for are how cargo-cult command lines
    accumulate.
    """
    import inspect

    import tnv.report as report

    src = inspect.getsource(report.html_to_pdf)
    body = "\n".join(l for l in src.split("\n") if not l.lstrip().startswith("#"))
    assert "--virtual-time-budget" not in body
    assert "--run-all-compositor-stages-before-draw" not in body


# --------------------------------------------------------------------------
# The markdown dialect the report actually emits
# --------------------------------------------------------------------------

def test_headings_bullets_and_emphasis_render():
    html = markdown_to_html(
        "# Title\n\n## Section\n\n### 1. bypass_diode\n\n"
        "* Location: 32.1, -102.5\n* **bold** and `code`\n",
        title="t")
    assert "<h1>Title</h1>" in html
    assert "<h2>Section</h2>" in html
    # A finding is no longer an <h3>: it is an <article> whose rank and class
    # are separate elements, so the rank can be set in tabular figures and the
    # raw slug can sit beside a readable name. Same content, different carrier.
    assert 'class="f-rank">1<' in html
    assert "Bypass diode" in html and 'class="f-token">bypass_diode<' in html
    assert "<strong>bold</strong>" in html and "<code>code</code>" in html


def test_a_crop_pair_becomes_two_images():
    """The point of the whole exercise — the evidence must appear."""
    html = markdown_to_html(
        "![thermal crop, finding 1](images/a_thermal.png) "
        "![visible crop, finding 1](images/a_rgb.png)\n", title="t")
    assert html.count("<img") == 2
    assert "images/a_thermal.png" in html and "images/a_rgb.png" in html


def test_a_finding_is_wrapped_so_it_does_not_split_across_pages():
    """A crop pair on the page after its temperature is a different
    document."""
    html = markdown_to_html("### 1. x\n\n* Temperature rise: 7.8 K\n", title="t")
    assert 'class="finding"' in html
    # Both properties, and whitespace-insensitively: the stylesheet is written
    # unspaced, so asserting the spaced form passed on formatting rather than
    # on the rule being present.
    css = re.sub(r"\s+", "", html)
    assert "page-break-inside:avoid" in css
    assert "break-inside:avoid" in css


def test_the_basis_line_is_marked_up_distinctly():
    """It now needs its finding, because the Basis line sets the whole card's
    state — an amber rule, a "Confirm on site" chip and a full-width note —
    rather than colouring one span. Fed a bare bullet with no `### `, there is
    no card to mark."""
    html = markdown_to_html(
        "### 1. bypass_diode\n\n* Temperature rise: 7.8 K\n"
        "* Basis: 7.8 K is below the 15 K\n", title="t")
    assert 'class="finding flagged"' in html
    assert 'class="f-note"' in html
    assert "7.8 K is below the 15 K" in html
    # The state is carried by WORDS as well as colour, so it survives a
    # greyscale print and a colour-blind reader.
    assert "Confirm on site" in html


def test_content_cannot_inject_markup():
    """Findings carry customer and site strings. Escaping happens before any
    emphasis substitution, so a stray angle bracket cannot become a tag."""
    html = markdown_to_html("* Site: <script>alert(1)</script>\n", title="t")
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


# --------------------------------------------------------------------------
# Failure must not cost the bundle
# --------------------------------------------------------------------------

def test_a_missing_markdown_file_returns_none(tmp_path):
    assert write_screening_pdf(tmp_path) is None


def test_a_render_failure_leaves_the_markdown_bundle_intact(tmp_path, monkeypatch):
    """The bundle is already written and complete by this point. Losing it
    because a browser could not be found would trade a usable artefact for
    none.
    """
    md = tmp_path / "screening-report.md"
    md.write_text("# t\n\n### 1. x\n", encoding="utf-8")

    import tnv.report as report

    monkeypatch.setattr(report, "find_edge",
                        lambda: (_ for _ in ()).throw(RuntimeError("no Edge")))
    assert write_screening_pdf(tmp_path) is None
    assert md.is_file() and md.read_text(encoding="utf-8").startswith("# t")


def test_the_intermediate_html_is_not_left_beside_the_pdf(tmp_path, monkeypatch):
    """Scaffolding, not a deliverable. Leaving it invites someone to send the
    wrong file — which is how this whole problem started."""
    (tmp_path / "screening-report.md").write_text("# t\n", encoding="utf-8")

    import tnv.report as report

    monkeypatch.setattr(report, "find_edge",
                        lambda: (_ for _ in ()).throw(RuntimeError("no Edge")))
    write_screening_pdf(tmp_path)
    assert not (tmp_path / "screening-report.html").exists()
