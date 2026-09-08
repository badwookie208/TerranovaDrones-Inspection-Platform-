from __future__ import annotations

"""Render the screening report to a single PDF a customer can open.

⛔ **WHY THIS EXISTS.** The screening bundle shipped as `screening-report.md`
plus a 296-file `images/` folder. That is a fine artefact for an engineer with
a markdown viewer and a wrong one to email a utility: most recipients see raw
`![thermal crop, finding 1](images/...png)` syntax, and the crops — which are
the entire evidentiary basis of every finding — do not render at all.

The first bundle sent to a customer went out in that form. Nobody caught it,
because every check up to that point had been about whether the *contents* were
honest, and none about whether the *container* was openable.

Reuses :func:`tnv.report.html_to_pdf` — headless Edge, already proven on the
full inspection report — rather than adding a PDF library. Nothing new to
install, and one PDF path for the platform instead of two.

⚠️ Markdown is converted by a small deliberate subset renderer, not a library.
The screening report is machine-generated from
:func:`tnv.screening.render_screening_report`, so its markdown is a known and
narrow dialect: headings, bullets, bold, inline code, and image pairs. A
general markdown library would add a dependency to handle syntax this document
never emits.
"""

import html
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)


#: Print-oriented. The reader is a utility engineer with a PDF, possibly on
#: paper, so: serif body for long-form reading, findings that do not split
#: across a page break, and crop pairs side by side at a size where a
#: substring-shaped warm band is actually visible.
_CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font: 10.5pt/1.5 Georgia, 'Times New Roman', serif; color: #1a1a1a; }
h1 { font: 700 20pt/1.2 Georgia, serif; margin: 0 0 4pt; }
h2 { font: 700 13pt/1.3 Georgia, serif; margin: 18pt 0 6pt;
     border-bottom: 1px solid #ccc; padding-bottom: 3pt; }
h3 { font: 700 11.5pt/1.3 Georgia, serif; margin: 14pt 0 4pt; color: #14304d; }
p, li { margin: 0 0 5pt; }
ul { margin: 0 0 8pt; padding-left: 16pt; }
code { font: 9pt ui-monospace, 'Cascadia Mono', Consolas, monospace;
       background: #f2f4f7; padding: 1pt 3pt; border-radius: 2pt; }
strong { font-weight: 700; }
/* A finding and its evidence must not be separated by a page break -- a crop
   pair on the page after its temperature is a different document. */
.finding { break-inside: avoid; page-break-inside: avoid; margin-bottom: 10pt; }
.crops { margin-top: 5pt; }
.crops img { width: 46%; max-width: 46%; margin-right: 2%;
             border: 1px solid #bbb; vertical-align: top; }
.basis { color: #7a4b00; }
"""


#: One image, restricted to the bundle's own `images/` directory. An
#: unconstrained URL would let crafted content make the customer's PDF fetch a
#: remote resource.
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((images/[^)]+)\)")
#: A line that is ENTIRELY image pairs and whitespace — the only shape
#: `render_screening_report` emits for crops.
_IMAGE_LINE_RE = re.compile(r"\s*(?:!\[[^\]]*\]\(images/[^)]+\)\s*)+")


def _inline(text: str) -> str:
    """Bold, inline code and the arrow. Escaped first, so content cannot
    inject markup into the customer's document."""
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+?)`", r"<code>\1</code>", out)
    return out


def markdown_to_html(md: str, *, title: str) -> str:
    """The narrow dialect `render_screening_report` actually emits."""
    body: list[str] = []
    para: list[str] = []
    in_list = False
    in_finding = False

    def flush_para():
        """Emit buffered prose lines as ONE paragraph."""
        if para:
            body.append("<p>%s</p>" % _inline(" ".join(para)))
            para.clear()

    def close_list():
        nonlocal in_list
        if in_list:
            body.append("</ul>")
            in_list = False

    def close_finding():
        nonlocal in_finding
        if in_finding:
            body.append("</div>")
            in_finding = False

    for raw in md.split("\n"):
        line = raw.rstrip()

        if line.startswith("### "):
            flush_para()
            close_list()
            close_finding()
            body.append('<div class="finding">')
            in_finding = True
            body.append("<h3>%s</h3>" % _inline(line[4:]))
            continue
        if line.startswith("## "):
            flush_para()
            close_list()
            close_finding()
            body.append("<h2>%s</h2>" % _inline(line[3:]))
            continue
        if line.startswith("# "):
            flush_para()
            close_list()
            close_finding()
            body.append("<h1>%s</h1>" % _inline(line[2:]))
            continue
        if line.startswith("* ") or line.startswith("- "):
            flush_para()
            if not in_list:
                body.append("<ul>")
                in_list = True
            item = _inline(line[2:])
            cls = ' class="basis"' if line.startswith("* Basis:") else ""
            body.append("<li%s>%s</li>" % (cls, item))
            continue

        # 🔴 THE IMAGE BRANCH MUST COME LAST. It used to run first, so any
        # line CONTAINING an image shape lost all its other text -- and a
        # `### 3. ![x](y.png) anomaly` heading lost its heading AND never
        # opened its `.finding` div, so the next finding's bullets rendered
        # inside the previous finding's box. Reachable through
        # `verdict_class`, `recommended_action` and `asset_address`, all of
        # which carry operator- or customer-supplied text.
        #
        # Anchored to `images/` because that is the only src the generator
        # emits; an unconstrained URL would let crafted content make the
        # customer's PDF fetch a remote image.
        if line and _IMAGE_LINE_RE.fullmatch(line):
            flush_para()
            close_list()
            body.append('<div class="crops">')
            for alt, src in _IMAGE_RE.findall(line):
                body.append('<figure><img src="%s" alt="%s">'
                            '<figcaption>%s</figcaption></figure>'
                            % (html.escape(src), html.escape(alt),
                               html.escape(alt)))
            body.append("</div>")
            continue

        close_list()
        if not line:
            flush_para()
            continue
        # 🔴 BUFFER, do not emit per line. `render_screening_report` hard-wraps
        # its prose, so one <p> per source line broke the disclosure paragraph
        # into 6 orphaned fragments -- including "Entries below: 150 (a review
        # depth chosen for this" / "inspection, from 1532 findings examined)."
        # A count that reads as truncated, in the paragraph whose entire job is
        # to stop the list being read as a census.
        para.append(line)

    flush_para()
    close_list()
    close_finding()
    return (
        "<!doctype html>\n<html><head><meta charset='utf-8'>"
        "<title>%s</title><style>%s</style></head><body>\n%s\n</body></html>\n"
        % (html.escape(title), _CSS, "\n".join(body))
    )


class StalePdfError(RuntimeError):
    """A previous export's PDF could not be replaced.

    Distinct from "no PDF could be rendered", which is a degraded but honest
    bundle. This one leaves the bundle self-contradictory, so it is a refusal
    rather than a warning: callers must let it propagate.
    """


def write_screening_pdf(bundle_dir: Path, *, title: str = "") -> "Path | None":
    """Render `screening-report.md` in ``bundle_dir`` to a sibling PDF.

    Returns the PDF path, or ``None`` when rendering was not possible.

    ⚠️ Returns None rather than raising: the markdown bundle is already
    written and complete by this point, and losing it because a browser could
    not be found would trade a usable artefact for none. The caller warns.
    """
    md_path = bundle_dir / "screening-report.md"
    if not md_path.is_file():
        return None

    # 🔴 REMOVE THE OLD PDF FIRST. `html_to_pdf` unlinks it, but only after
    # `find_edge()` — so on a machine without Edge the previous export's PDF
    # survives beside a freshly regenerated markdown and a freshly SWEPT
    # images/ dir, and the log says "no PDF was produced, DO NOT SEND" while a
    # plausible-looking PDF sits right there. Same shape as the stale-crop bug
    # the export already guards against, reintroduced one file up.
    stale = bundle_dir / "screening-report.pdf"
    if stale.exists():
        try:
            stale.unlink()
        except OSError as exc:
            # ⛔ REFUSE. NOT a warning, and NOT `return None`.
            #
            # `return None` is the right answer when there is no Edge: the
            # stale PDF was already deleted, so the bundle is a markdown with
            # no PDF - incomplete, and obviously so.
            #
            # 🔴 THIS IS THE OPPOSITE CASE. The old PDF is still there, and
            # the markdown beside it has just been rewritten. The bundle now
            # holds two artefacts that DISAGREE, and the PDF is the one a
            # customer opens. Warning would leave that on disk looking
            # finished.
            #
            # ⚠️ Measured 2026-09-07: a viewer had the file open
            # (`WinError 32`), the export logged "markdown bundle intact", and
            # the PDF sat there byte-identical to the version already sent to
            # the customer - carrying the duplicate findings the regeneration
            # had just removed. "Intact" was true of the markdown and
            # irrelevant to what would have been sent.
            raise StalePdfError(
                "refusing to leave a stale PDF beside a regenerated report: "
                "%s could not be replaced (%s). The markdown has been "
                "rewritten, so that PDF now CONTRADICTS it - and the PDF is "
                "the file a recipient opens. Close anything holding it open "
                "and re-run." % (stale, exc)) from exc

    html_path = bundle_dir / "screening-report.html"
    html_path.write_text(
        markdown_to_html(md_path.read_text(encoding="utf-8"),
                         title=title or "Thermal screening report"),
        encoding="utf-8",
    )
    try:
        from tnv.report import html_to_pdf

        pdf = html_to_pdf(html_path)
    except Exception as exc:  # pragma: no cover - environment dependent
        logger.warning(
            "could not render the screening PDF (%s: %s). The markdown bundle "
            "is complete and unaffected; install/point at Edge to get a PDF.",
            type(exc).__name__, exc,
        )
        return None
    finally:
        # The intermediate HTML is scaffolding, not a deliverable. Leaving it
        # beside the PDF invites someone to send the wrong file.
        try:
            html_path.unlink()
        except OSError:
            pass
    return pdf
