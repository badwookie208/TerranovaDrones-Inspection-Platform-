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

🔴 **THE FIRST VERSION LOOKED LIKE A PRINTED README.** 151 pages for 150
findings (one per page, ~40% of every sheet blank), raw enums as customer-facing
headings, no cover, no page numbers, no running header — so a forwarded page 40
carried nothing saying it was a screening list rather than a census — and crops
upscaled 3.2× from a 256 px source and stacked vertically while both this file
and `screening.py` claimed they were side by side. Rebuilt 2026-09-07 after a
design review that rendered the real 150-finding bundle: **151 pages → 53**,
same content, nothing removed.
"""

import html
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)


#: Print-oriented, A4. The reader is a utility engineer with a PDF, often on
#: paper, and often holding one forwarded page.
#:
#: ⚠️ VERIFIED against the Edge on this box on 2026-09-07 by rendering and
#: reading the result, not assumed:
#:   - `@page` margin boxes and `counter(page)`/`counter(pages)` WORK here.
#:   - `string-set` / `content: string(x)` DOES NOT. It fails to an EMPTY
#:     margin box — silently — which is why the header text is substituted in
#:     Python below instead. If this is ever "simplified" back to `string-set`
#:     the running header disappears and nothing errors.
#:   - background colours print without `print-color-adjust`; it is kept as
#:     insurance, and every filled element also carries a border and a text
#:     label, so the document stays correct if a build suppresses them.
#:
#: 🔴 THE PREVIOUS STYLESHEET CLAIMED "crop pairs side by side" AND STACKED
#: THEM. `width:46%` was written for bare sibling `<img>`s; the `<figure>`
#: wrapper added for captions in the same commit (#807) is block-level, so each
#: crop took its own line. The thermal and visible crops of one module — the
#: pair whose whole purpose is comparison — never appeared next to each other.
#: `.crops` is now an explicit two-column grid.
_CSS = """
:root{
  --ink:#16191d; --ink-2:#454b53; --ink-3:#7b828b;
  --rule:#d7d3cb; --rule-hair:#e8e5df;
  --panel:#f5f3ee; --panel-edge:#e2ded5;
  --accent:#0e3b46;
  --flag:#8a5300; --flag-tint:#fbf2e0; --flag-edge:#e3c98a; --flag-ink:#4a3510;
  --sp-1:1.5mm; --sp-2:3mm; --sp-3:5mm; --sp-4:8mm; --sp-5:13mm;
  --font-display:"Bahnschrift","DIN Alternate","Franklin Gothic Medium","Segoe UI",sans-serif;
  --font-body:Cambria,Constantia,Georgia,"Times New Roman",serif;
  --font-data:"Cascadia Mono",Consolas,"Lucida Console",monospace;
  --t-micro:6.6pt; --t-data:8.4pt; --t-small:8.6pt; --t-body:9.8pt;
  --t-lead:11.5pt; --t-h3:13pt; --t-h2:10pt; --t-rank:15pt; --t-dt:19pt;
  --t-display:34pt;
  /* THE DENSITY KNOB. Widening --meta narrows the crops. Measured on the real
     150-finding block 087 report: 62mm meta (49mm crops) = 65 pages, 74mm
     (46mm crops) = 53 pages, 86mm (40mm crops) = 52 pages. 74mm is the knee —
     past it the evidence shrinks and no pages are saved. */
  --meta:74mm;
}
@page{
  size:A4; margin:17mm 16mm 16mm;
  /* THE DISCLOSURE TRAVELS ON EVERY PAGE. Pages get forwarded and photocopied
     one at a time; before this it existed only on page 1, so a detached page
     40 read as a census. */
  @top-left{content:"@@HDR_LEFT@@"; font:400 7.2pt/1 var(--font-display);
            letter-spacing:.06em; color:#7b828b;}
  @top-right{content:"@@HDR_RIGHT@@"; font:400 7.2pt/1 var(--font-display);
             letter-spacing:.06em; color:#7b828b;}
  @bottom-left{content:"@@HDR_FOOT@@"; font:400 7.2pt/1 var(--font-display);
               letter-spacing:.06em; color:#9aa1a9;}
  @bottom-right{content:counter(page) " / " counter(pages);
                font:600 7.2pt/1 var(--font-data); color:#7b828b;}
}
@page:first{ margin:0; @top-left{content:""} @top-right{content:""}
             @bottom-left{content:""} @bottom-right{content:""} }

*{box-sizing:border-box; -webkit-print-color-adjust:exact; print-color-adjust:exact;}
html,body{margin:0; padding:0;}
body{font:400 var(--t-body)/1.55 var(--font-body); color:var(--ink);
     orphans:3; widows:3;}
p,li{margin:0 0 var(--sp-2); hyphens:none;}
strong{font-weight:700;}
code,.mono{font:var(--t-data)/1.4 var(--font-data); font-variant-numeric:tabular-nums;}
code{background:var(--panel); border:.2mm solid var(--panel-edge);
     padding:.3mm 1mm; border-radius:.6mm; overflow-wrap:anywhere;}

.cover{break-after:page; page-break-after:always; height:297mm;
       padding:26mm 20mm 18mm; display:flex; flex-direction:column;
       background:var(--panel);}
.cover .kicker{font:600 8pt/1 var(--font-display); letter-spacing:.22em;
               text-transform:uppercase; color:var(--accent);
               margin-bottom:var(--sp-5);}
.cover h1{font:700 var(--t-display)/1.04 var(--font-display);
          letter-spacing:-.012em; color:var(--ink); margin:0 0 var(--sp-4);
          max-width:150mm; border-bottom:1.1mm solid var(--accent);
          padding-bottom:var(--sp-4);}
.cover .facts{display:grid; grid-template-columns:38mm 1fr;
              gap:var(--sp-3) var(--sp-4); max-width:150mm; align-items:baseline;}
.cover .facts dt{font:600 var(--t-micro)/1 var(--font-display);
                 letter-spacing:.16em; text-transform:uppercase; color:var(--ink-3);}
.cover .facts dd{margin:0; font:400 var(--t-lead)/1.3 var(--font-body); color:var(--ink);}
.cover .facts dd.mono{font:var(--t-data)/1.4 var(--font-data); font-size:9.6pt;}
.standfirst{border-left:1.6mm solid var(--accent);
            padding:var(--sp-2) 0 var(--sp-2) var(--sp-3); max-width:132mm;
            font:400 var(--t-lead)/1.5 var(--font-body); color:var(--ink);
            margin:var(--sp-5) 0 auto;}

.front{break-after:page; page-break-after:always;}
h2{font:700 var(--t-h2)/1.2 var(--font-display); letter-spacing:.13em;
   text-transform:uppercase; color:var(--accent);
   margin:var(--sp-5) 0 var(--sp-2); padding-bottom:var(--sp-1);
   border-bottom:.35mm solid var(--rule);
   break-after:avoid; page-break-after:avoid;}
.front > h2:first-child{margin-top:0;}
.front p{max-width:150mm;}
.front ul{list-style:none; margin:0 0 var(--sp-3); padding:0;
          columns:2; column-gap:var(--sp-5);}
.front ul:has(code){columns:1;}
.front li{position:relative; padding-left:var(--sp-3); font-size:var(--t-small);
          break-inside:avoid; margin-bottom:var(--sp-1);}
/* A dash, NOT an empty box: an unticked checkbox reads as work still to do, on
   a list of things deliberately NOT inspected. */
.front li::before{content:""; position:absolute; left:0; top:1.75mm;
                  width:2.4mm; height:.35mm; background:var(--accent);}

/* A finding and its evidence must never be split by a page break — a crop pair
   on the page after its temperature is a different document. */
.finding{
  display:grid;
  grid-template-columns:var(--meta) 1fr;
  grid-template-areas:"hd hd" "meta crops" "note note";
  column-gap:var(--sp-3); row-gap:var(--sp-2);
  break-inside:avoid; page-break-inside:avoid;
  border-top:.5mm solid var(--ink);
  border-left:1.6mm solid var(--ink-3);
  padding:var(--sp-2) 0 var(--sp-3) var(--sp-3);
  margin:0 0 var(--sp-3);
}
/* ⛔ THE ONLY STATE THIS DOCUMENT MAY ASSERT, and it is a restatement of the
   `* Basis:` line the markdown already carries — not a severity ramp. Do NOT
   add a colour scale keyed to delta-T: 80 of block 087's 150 findings sit
   BELOW their own class threshold and were assigned by an inspector on
   pattern, so a temperature ramp would rank them on the very number the text
   says is not the basis. */
.finding.flagged{border-left-color:var(--flag);}

.f-head{grid-area:hd; display:flex; align-items:baseline; gap:var(--sp-2);
        border-bottom:.25mm solid var(--rule-hair); padding-bottom:var(--sp-1);}
.f-rank{font:700 var(--t-rank)/1 var(--font-data); color:var(--accent);
        font-variant-numeric:tabular-nums; letter-spacing:-.02em;}
.f-class{font:600 var(--t-h3)/1.1 var(--font-display); color:var(--ink);}
.f-token{font:400 var(--t-micro)/1 var(--font-data); color:var(--ink-3);
         margin-left:auto;}
/* A TEXT label, not only a colour: survives greyscale printing and a
   colour-blind reader. */
.f-flag{font:600 var(--t-micro)/1 var(--font-display); letter-spacing:.13em;
        text-transform:uppercase; color:var(--flag); background:var(--flag-tint);
        border:.25mm solid var(--flag-edge); padding:.9mm 1.6mm;
        border-radius:.6mm; white-space:nowrap;}

.f-meta{grid-area:meta; margin:0;}
.f-meta .row{margin-bottom:var(--sp-2);}
.f-meta dt{font:600 var(--t-micro)/1 var(--font-display); letter-spacing:.16em;
           text-transform:uppercase; color:var(--ink-3); margin-bottom:.7mm;}
.f-meta dd{margin:0; font-size:var(--t-small); line-height:1.35; color:var(--ink);}
.f-meta dd.mono{font:var(--t-data)/1.4 var(--font-data);
                font-variant-numeric:tabular-nums;}
.f-dt{font:600 var(--t-dt)/1 var(--font-display); letter-spacing:-.01em;
      font-variant-numeric:tabular-nums;}
.f-dt .u{font-size:10pt; font-weight:400; color:var(--ink-2); margin-left:.6mm;}
.finding.flagged .f-dt{color:var(--flag); border-bottom:.4mm dotted var(--flag);
                       display:inline-block; padding-bottom:.4mm;}
.f-action{font-size:var(--t-small); line-height:1.35;}

/* The pair, genuinely side by side. Crops are 256px native; at ~46mm they
   DOWNSAMPLE and print sharp. The old rule blew them up 3.2x. */
.crops{grid-area:crops; display:grid; grid-template-columns:repeat(2,1fr);
       gap:var(--sp-2); align-items:start;}
.crops figure{margin:0;}
.crops img{display:block; width:100%; height:auto;
           border:.3mm solid var(--ink-3);}
/* ⛔ No filter/contrast/saturate here. These are the evidence a technician is
   asked to confirm against; adjusting them is an undisclosed alteration. */
.crops figcaption{font:600 var(--t-micro)/1 var(--font-display);
                  letter-spacing:.16em; text-transform:uppercase;
                  color:var(--ink-3); padding-top:1.1mm;}
.no-crop{grid-area:crops; font-size:var(--t-small); font-style:italic;
         color:var(--ink-2); border:.3mm dashed var(--rule);
         padding:var(--sp-3); text-align:center;}

.f-note{grid-area:note; background:var(--flag-tint);
        border-left:.9mm solid var(--flag); padding:var(--sp-1) var(--sp-2);
        font:400 8pt/1.38 var(--font-body); color:var(--flag-ink);}
.f-note b{font:600 var(--t-micro)/1 var(--font-display); letter-spacing:.13em;
          text-transform:uppercase; color:var(--flag); display:block;
          margin-bottom:.8mm;}
"""


#: One image, restricted to the bundle's own `images/` directory. An
#: unconstrained URL would let crafted content make the customer's PDF fetch a
#: remote resource.
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\((images/[^)]+)\)")
#: A line that is ENTIRELY image pairs and whitespace — the only shape
#: `render_screening_report` emits for crops.
_IMAGE_LINE_RE = re.compile(r"\s*(?:!\[[^\]]*\]\(images/[^)]+\)\s*)+")
#: `### 43. multi_cell_hotspot`
_HEAD_RE = re.compile(r"^(\d+)\.\s+(.*)$")
#: A bare `snake_case` token, i.e. a raw class slug rather than prose.
_TOKEN_RE = re.compile(r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
#: `* Location: 32.1, -102.5`
_BULLET_RE = re.compile(r"^([A-Z][A-Za-z /]{2,28}):\s*(.*)$")
#: `11.6 K`
_DT_RE = re.compile(r"^([-\d.]+)\s*(K|C|°C)$")

#: Display order for the meta column. ⚠️ NOT a filter — see `close_finding`: a
#: bullet whose label is not listed here is still rendered, after these.
_META_ORDER = ["Circuit", "Location", "Plant address",
               "Temperature rise", "Suggested action"]


def _css_str(s: str) -> str:
    """Escape operator/customer text for use inside a CSS string literal.

    🔴 The running header carries the SITE NAME, which is operator-supplied. An
    unescaped `"` closes the string literal and the rest of the stylesheet
    becomes garbage — which Chromium does not report. It renders an unstyled
    document and exits 0, so the failure arrives as a customer PDF that looks
    like a plain-text dump, with no error anywhere.
    """
    out = []
    for ch in s:
        if ch in '\\"':
            out.append("\\" + ch)
        elif ord(ch) < 0x20:
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out)


def _inline(text: str) -> str:
    """Bold and inline code. Escaped FIRST, so content cannot inject markup."""
    out = html.escape(text)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+?)`", r"<code>\1</code>", out)
    return out


def markdown_to_html(md: str, *, title: str, site_name: str = "",
                     flight_date: str = "") -> str:
    """Convert the narrow dialect `render_screening_report` actually emits.

    A whole finding is BUFFERED before it is emitted, because `* Basis:`
    arrives after `* Temperature rise:` but decides the card's state and
    belongs in a different grid area from either.
    """
    lines = md.split("\n")

    # Where the findings begin. Found STRUCTURALLY — the last `## ` before the
    # first `### ` — never by matching the heading's TEXT, which is prose in
    # screening.py and would drift away from a hard-coded copy here.
    first_finding = next((i for i, l in enumerate(lines)
                          if l.startswith("### ")), None)
    findings_h2 = None
    if first_finding is not None:
        for i in range(first_finding - 1, -1, -1):
            if lines[i].startswith("## "):
                findings_h2 = i
                break

    body: list[str] = []
    para: list[str] = []
    in_list = False
    section: "str | None" = None
    fin: "dict | None" = None

    def flush_para():
        if para:
            (fin["extra"] if fin is not None else body).append(
                "<p>%s</p>" % _inline(" ".join(para)))
            para.clear()

    def close_list():
        nonlocal in_list
        if in_list:
            body.append("</ul>")
            in_list = False

    def close_section():
        nonlocal section
        if section:
            body.append("</section>")
            section = None

    def open_section(name: str):
        nonlocal section
        close_section()
        body.append('<section class="%s">' % name)
        section = name

    def close_finding():
        nonlocal fin
        if fin is None:
            return
        f, fin = fin, None
        out = ['<article class="finding%s" id="f%s">'
               % (" flagged" if f["basis"] else "", html.escape(f["rank"]))]

        out.append('<div class="f-head">')
        if f["rank"]:
            out.append('<span class="f-rank">%s</span>' % html.escape(f["rank"]))
        cls = f["cls"]
        if _TOKEN_RE.match(cls):
            # ⚠️ The heading is a raw enum (`multi_cell_hotspot`). Underscores
            # are opened up so a customer can read it, and the RAW TOKEN is
            # still printed alongside so the row stays traceable to the
            # detector. This cannot punctuate ("Multi cell hotspot", not
            # "Multi-cell") and it must NOT guess — `screening.py` supplies a
            # display name for the classes it knows.
            pretty = cls.replace("_", " ")
            out.append('<span class="f-class">%s</span>'
                       % html.escape(pretty[:1].upper() + pretty[1:]))
            out.append('<span class="f-token">%s</span>' % html.escape(cls))
        else:
            out.append('<span class="f-class">%s</span>' % _inline(cls))
        if f["basis"]:
            out.append('<span class="f-flag">Confirm on site</span>')
        out.append("</div>")

        out.append('<dl class="f-meta">')
        rows, seen = f["rows"], set()
        for label in _META_ORDER:
            if label not in rows:
                continue
            seen.add(label)
            val = rows[label]
            if label == "Temperature rise":
                m = _DT_RE.match(val)
                v = ('<span class="f-dt">%s<span class="u">%s</span></span>'
                     % (html.escape(m.group(1)), html.escape(m.group(2)))
                     if m else '<span class="f-dt">%s</span>' % _inline(val))
                out.append('<div class="row"><dt>&#916;T over neighbours</dt>'
                           '<dd>%s</dd></div>' % v)
            elif label in ("Circuit", "Location", "Plant address"):
                out.append('<div class="row"><dt>%s</dt>'
                           '<dd class="mono">%s</dd></div>'
                           % (html.escape(label), _inline(val)))
            else:
                out.append('<div class="row"><dt>%s</dt>'
                           '<dd class="f-action">%s</dd></div>'
                           % (html.escape(label), _inline(val)))
        # 🔴 NEVER DROP AN UNRECOGNISED BULLET. If screening.py adds or renames
        # a field, the failure mode of a label-matching renderer is that the
        # field VANISHES from the customer's document while every test still
        # passes. Anything unmatched renders here — unstyled, but present.
        for label, val in rows.items():
            if label not in seen and label != "Basis":
                out.append('<div class="row"><dt>%s</dt><dd>%s</dd></div>'
                           % (html.escape(label), _inline(val)))
        for raw in f["loose"]:
            out.append('<div class="row"><dd>%s</dd></div>' % _inline(raw))
        out.append("</dl>")

        if f["imgs"]:
            out.append('<div class="crops">')
            for alt, src in f["imgs"]:
                first = alt.split(",")[0].split(" ")[0] if alt else ""
                cap = first if first in ("thermal", "visible") else (alt or "crop")
                out.append('<figure><img src="%s" alt="%s">'
                           '<figcaption>%s</figcaption></figure>'
                           % (html.escape(src), html.escape(alt),
                              html.escape(cap)))
            out.append("</div>")
            leftover = f["extra"]
        else:
            # Covers `_No crop image was produced for this finding._` — stated,
            # never silent, and never allowed to look like an oversight.
            out.append('<div class="no-crop">%s</div>'
                       % ("".join(f["extra"]) or "No crop image was produced "
                          "for this finding."))
            leftover = []

        if f["basis"]:
            out.append('<div class="f-note">'
                       '<b>Confirm on site before acting</b>%s</div>'
                       % _inline(f["basis"]))
        out.extend(leftover)          # nothing buffered is ever discarded
        out.append("</article>")
        body.extend(out)

    for idx, raw in enumerate(lines):
        line = raw.rstrip()

        if line.startswith("### "):
            flush_para()
            close_list()
            close_finding()
            if section != "findings":
                open_section("findings")
            head = line[4:]
            m = _HEAD_RE.match(head)
            fin = {"rank": m.group(1) if m else "",
                   "cls": m.group(2) if m else head,
                   "rows": {}, "loose": [], "imgs": [], "basis": "",
                   "extra": []}
            continue

        if line.startswith("## "):
            flush_para()
            close_list()
            close_finding()
            if idx == findings_h2:
                open_section("findings")
            elif section in (None, "cover"):
                open_section("front")
            body.append("<h2>%s</h2>" % _inline(line[3:]))
            continue

        if line.startswith("# "):
            flush_para()
            close_list()
            close_finding()
            open_section("cover")
            body.append('<div class="kicker">Thermal screening '
                        '&#183; triage list</div>')
            t = re.sub(r"^Thermal screening\s*[—-]\s*", "", line[2:])
            body.append("<h1>%s</h1>" % _inline(t))
            body.append('<dl class="facts">')
            if flight_date:
                body.append("<dt>Flight date</dt><dd class='mono'>%s</dd>"
                            % html.escape(flight_date))
            body.append("<dt>Document</dt><dd>Prioritised triage list</dd>")
            body.append("</dl>")
            continue

        # `> ` is the cover standfirst. The TEXT is authored in screening.py,
        # beside the gate that decides what may be claimed; this layer only
        # styles it. A presentation layer must never author a customer claim.
        if line.startswith("> "):
            flush_para()
            close_list()
            body.append('<p class="standfirst">%s</p>' % _inline(line[2:]))
            continue

        if line.startswith("* ") or line.startswith("- "):
            flush_para()
            item = line[2:]
            if fin is not None:
                m = _BULLET_RE.match(item)
                if m and m.group(1) == "Basis":
                    fin["basis"] = m.group(2)
                elif m:
                    fin["rows"][m.group(1)] = m.group(2)
                else:
                    fin["loose"].append(item)
                continue
            if not in_list:
                body.append("<ul>")
                in_list = True
            body.append("<li>%s</li>" % _inline(item))
            continue

        # 🔴 THE IMAGE BRANCH MUST COME LAST. It used to run first, so any line
        # merely CONTAINING an image lost its other text.
        if line and _IMAGE_LINE_RE.fullmatch(line):
            flush_para()
            close_list()
            found = _IMAGE_RE.findall(line)
            if fin is not None:
                fin["imgs"].extend(found)
                continue
            body.append('<div class="crops">')
            for alt, src in found:
                body.append('<figure><img src="%s" alt="%s"></figure>'
                            % (html.escape(src), html.escape(alt)))
            body.append("</div>")
            continue

        close_list()
        if not line:
            flush_para()
            continue
        if fin is None and line.startswith("Flight date:"):
            continue                      # promoted onto the cover fact list
        # 🔴 BUFFER, do not emit per line — screening.py hard-wraps its prose,
        # so a per-line <p> would break every sentence into fragments.
        para.append(line)

    flush_para()
    close_list()
    close_finding()
    close_section()

    # 🔴 `.replace`, NOT `%`-formatting: the stylesheet contains `width:100%`
    # and `%`-formatting raises TypeError on it.
    css = (_CSS
           .replace("@@HDR_LEFT@@", _css_str(site_name or title))
           .replace("@@HDR_RIGHT@@", _css_str(
               "Screening list — not a complete list of site defects"))
           .replace("@@HDR_FOOT@@", _css_str(
               ("Flight " + flight_date) if flight_date else "")))

    return ("<!doctype html>\n<html lang='en'><head><meta charset='utf-8'>"
            "<title>%s</title><style>%s</style></head><body>\n%s\n</body></html>\n"
            % (html.escape(title), css, "\n".join(body)))


class StalePdfError(RuntimeError):
    """A previous export's PDF could not be replaced.

    Distinct from "no PDF could be rendered", which is a degraded but honest
    bundle. This one leaves the bundle self-contradictory, so it is a refusal
    rather than a warning: callers must let it propagate.
    """


def write_screening_pdf(bundle_dir: Path, *, title: str = "",
                        site_name: str = "",
                        flight_date: str = "") -> "Path | None":
    """Render `screening-report.md` in ``bundle_dir`` to a sibling PDF.

    Returns the PDF path, or ``None`` when rendering was not possible.

    ⚠️ Returns None rather than raising: the markdown bundle is already
    written and complete by this point, and losing it because a browser could
    not be found would trade a usable artefact for none. The caller warns.

    ``site_name`` and ``flight_date`` feed the cover and the running header,
    which carries the not-a-census disclosure onto every page.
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
            # no PDF — incomplete, and obviously so.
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
            # the customer — carrying the duplicate findings the regeneration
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
                         title=title or "Thermal screening report",
                         site_name=site_name, flight_date=flight_date),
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
