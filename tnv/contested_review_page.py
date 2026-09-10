"""A single self-contained page for settling contested modules.

🔴 THE MARKDOWN WORKSHEET NAMES CROP PATHS; THIS SHOWS THE CROPS. The decision
is *"is this whole substring warm, or one hot patch within a module"* — it
cannot be made from a filename, and opening sixty PNGs one at a time is how a
ten-minute job becomes one nobody does.

Every image is embedded as a data URI, so the page works from any path and
survives being moved or copied to another machine.

⛔ NEVER PUBLISH IT. These are customer thermal crops of a named site, under
``farmer_confidential``, showing judgements that are *not settled*. The page
exists to be opened locally by the operator and nowhere else — it is written
into ``review_queue/`` beside the worksheet, never near a deliverable, and
carries the warning in its own header.
"""
from __future__ import annotations

import base64
import html as _html
import re
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

#: Written beside `contested-modules.md`. Same directory, same audience.
CONTESTED_REVIEW_PAGE = "contested-modules.html"

#: ⛔ Two classes, two tints, used on the view chips AND the buttons. The whole
#: decision is "which of these two", so a reader must be able to see at a
#: glance which views said which without reading every caption.
_CLASS_TINT: tuple = ("#4a2a1a", "#1b3340")

_CSS = """
:root{--bg:#14100e;--panel:#1e1917;--edge:#332b27;--ink:#f2ece8;
--muted:#a3948c;--warm:#ff8a3d;--ok:#7fc99a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 ui-sans-serif,system-ui,"Segoe UI",sans-serif}
code,.mono{font-family:ui-monospace,"Cascadia Mono",Consolas,monospace}
header{position:sticky;top:0;z-index:5;background:rgba(20,16,14,.97);
border-bottom:1px solid var(--edge);padding:14px 22px}
h1{margin:0;font-size:17px;letter-spacing:.01em}
.warn{margin-top:6px;font-size:12.5px;color:var(--warm);
text-transform:uppercase;letter-spacing:.09em}
main{max-width:1180px;margin:0 auto;padding:26px 22px 90px}
.intro{color:var(--muted);font-size:14px;max-width:68ch;margin-bottom:30px}
.mod{background:var(--panel);border:1px solid var(--edge);border-radius:10px;
padding:20px;margin-bottom:26px}
.mod>h2{margin:0 0 2px;font-size:15px;font-weight:600}
.key{font-size:12.5px;color:var(--muted);margin-bottom:16px}
.views{display:flex;gap:14px;overflow-x:auto;padding-bottom:8px}
.view{flex:0 0 auto;width:212px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:4px}
.pair img{width:100%;height:auto;display:block;border-radius:4px;
background:#000;border:1px solid var(--edge)}
.gone{display:flex;align-items:center;justify-content:center;min-height:88px;
border:1px dashed var(--edge);border-radius:4px;font-size:11px;
color:var(--warm);text-align:center;padding:4px}
.cap{margin-top:7px;font-size:12px;color:var(--muted);line-height:1.4}
.cls{display:inline-block;font-size:11.5px;font-weight:600;padding:2px 7px;
border-radius:99px;margin-bottom:5px}
.dt{font-variant-numeric:tabular-nums;color:var(--ink)}
.flag{font-size:11.5px;font-weight:600;color:var(--warm);background:#3a2418;border-radius:99px;padding:2px 8px}
.sig{margin-top:16px;padding:12px 14px;background:#241d1a;border:1px solid var(--edge);border-radius:8px;font-size:12.5px;color:var(--muted);line-height:1.5}
.sig p{margin:0 0 6px}.sig p:last-child{margin:0}.sig b{color:var(--ink)}
.choose{margin-top:18px;padding-top:16px;border-top:1px solid var(--edge)}
.choose p{margin:0 0 10px;font-size:13px;color:var(--muted)}
.opts{display:flex;flex-wrap:wrap;gap:10px}
button{font:inherit;font-size:13px;cursor:pointer;color:var(--ink);
background:#2a2320;border:1px solid var(--edge);border-radius:7px;
padding:9px 13px;display:flex;align-items:center;gap:9px}
button:hover{border-color:var(--warm)}
button:focus-visible{outline:2px solid var(--warm);outline-offset:2px}
button .n{color:var(--muted);font-size:12px}
button.copied{border-color:var(--ok);color:var(--ok)}
.cmd{margin-top:12px;font-size:12px;color:var(--muted);word-break:break-all}
footer{color:var(--muted);font-size:12.5px;border-top:1px solid var(--edge);
padding-top:18px}
@media(prefers-reduced-motion:no-preference){button{transition:border-color .12s}}
"""

_JS = """
document.querySelectorAll('button[data-cmd]').forEach(function(b){
  b.addEventListener('click', function(){
    var t = b.getAttribute('data-cmd');
    var label = b.firstChild;
    function done(){
      b.classList.add('copied');
      var was = label.nodeValue;
      label.nodeValue = 'copied \\u2713 ';
      setTimeout(function(){
        b.classList.remove('copied'); label.nodeValue = was; }, 1400);
    }
    function fallback(){
      var a = document.createElement('textarea');
      a.value = t; a.style.position = 'fixed'; a.style.opacity = '0';
      document.body.appendChild(a); a.select();
      try { document.execCommand('copy'); done(); }
      catch (e) { window.prompt('Copy this command:', t); }
      document.body.removeChild(a);
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(t).then(done, fallback);
        return;
      }
    } catch (e) {}
    fallback();
  });
});
"""


#: One substring on this module geometry (2.008 m long axis / 3). The number a
#: `bypass_diode` call has to clear — see `config/iec_thresholds.toml`.
_SUBSTRING_M = 0.67


def _class_signatures() -> dict:
    """`{class_slug -> signature}` from the class config, or `{}`.

    ⛔ READ FROM THE CONFIG, never restated here. The criterion lives with the
    class that carries the derate; a second copy in the review UI is how the
    reviewer and the pricing come to disagree.
    """
    try:
        from tnv.screening import _load_class_config

        return {k: str(v.get("signature") or "")
                for k, v in (_load_class_config() or {}).items()
                if v.get("signature")}
    except Exception:  # noqa: BLE001 - the page is worth having without it
        logger.debug("class signatures unavailable", exc_info=True)
        return {}


def _data_uri(path: Path) -> str:
    """A crop as a data URI, or "" when it cannot be read.

    ⛔ The caller renders "" as a VISIBLE "crop missing" tile. A view whose
    image is gone must not look like a view with nothing to see — that would
    read as evidence of absence.
    """
    try:
        return ("data:image/png;base64,"
                + base64.b64encode(path.read_bytes()).decode("ascii"))
    except OSError:
        logger.warning("contested review page: crop not found at %s", path)
        return ""


def write_contested_review_page(site_dir: "Path | str", groups: list,
                               *, heading: "str | None" = None) -> Path:
    """Write the reviewable page. Returns its path.

    ``groups`` is ``rank_confirmed``'s ``collect["contested_groups"]``.
    """
    from tnv.review_queue import REVIEW_QUEUE_DIRNAME

    site_dir = Path(site_dir)
    analysis = site_dir / "analysis"
    # ⚠️ The same renderer serves two questions: "these two labels disagree"
    # and "this class's criterion was written down after the labels were". The
    # page must not tell a reviewer the second is the first.
    review = bool(heading)
    site_name = _html.escape(site_dir.name)
    posix = _html.escape(site_dir.as_posix())

    out: list = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>%s &mdash; %s</title>"
        % (_html.escape(heading) if review else "Contested modules", site_name),
        "<style>%s</style></head><body>" % _CSS,
        "<header><h1>%s &mdash; %s</h1>"
        % (("Re-review: %s" % _html.escape(heading)) if review
           else "Contested modules", site_name),
        "<div class='warn'>Operator worksheet &middot; not for a customer "
        "&middot; %d module(s)</div></header>" % len(groups),
        "<main>",
        ("<p class='intro'>Every module below is currently labelled "
         "<strong>%s</strong>. That class's shape test was written down on "
         "2026-09-10, after these were labelled &mdash; so this is a re-check "
         "against a criterion that did not exist at the time, not a suggestion "
         "that anything is wrong. The measured extent is printed under each "
         "crop; the class definitions are below the views. Sorted smallest "
         "extent first.</p>" % _html.escape(heading)) if review else
        ("<p class='intro'>Each block below is <strong>one physical module"
         "</strong> that was confirmed as two different classes on different "
         "passes. That is not an inspector mistake &mdash; the review queue "
         "showed one crop at a time, keyed by a frame-local id, so the same "
         "module came up as separate items and there was no way to see it was "
         "the same glass. Compare the views, pick one class, copy the "
         "command.</p>"),
    ]

    for n, g in enumerate(groups, 1):
        classes = list(g["classes"])
        tint = {c: _CLASS_TINT[i % len(_CLASS_TINT)]
                for i, c in enumerate(classes)}
        counts: dict = {}
        for o in g["observations"]:
            k = str(o.get("verdict_class") or "?")
            counts[k] = counts.get(k, 0) + 1

        out.append("<section class='mod'>")
        head_txt = (("currently %s" % classes[0]) if review
                    else " vs ".join(classes))
        ext0 = g["observations"][0].get("defect_extent_m") if g["observations"] else None
        flag = ""
        if review and ext0 is not None and ext0 < _SUBSTRING_M:
            # ⛔ FLAGS, does not decide. The extent measures the winning
            # component, so a real diode whose hottest cell was localised reads
            # short. It is a prompt to look, never a verdict.
            flag = (" &nbsp;<span class='flag'>extent %.2f m &lt; %.2f m</span>"
                    % (ext0, _SUBSTRING_M))
        out.append("<h2>%d of %d &nbsp;&middot;&nbsp; %s%s</h2>"
                   % (n, len(groups), _html.escape(head_txt), flag))
        out.append("<div class='key mono'>%s</div>" % _html.escape(g["key"]))

        out.append("<div class='views'>")
        for o in g["observations"]:
            cls = str(o.get("verdict_class") or "?")
            dt = o.get("delta_t_c")
            out.append("<div class='view'>")
            out.append("<span class='cls' style='background:%s'>%s</span>"
                       % (tint.get(cls, "#2a2320"), _html.escape(cls)))
            out.append("<div class='pair'>")
            for field, label in (("thermal_thumbnail", "thermal"),
                                 ("rgb_thumbnail", "visible")):
                rel = o.get(field)
                src = _data_uri(analysis / str(rel)) if rel else ""
                out.append("<img src='%s' alt='%s crop'>" % (src, label)
                           if src else
                           "<div class='gone'>%s crop<br>missing</div>" % label)
            out.append("</div>")
            # ⭐ THE SHAPE TEST, printed per view. The whole diode-vs-hotspot
            # decision is "does the warm region span a substring", and a
            # reviewer cannot apply that from a picture alone at this scale.
            ext = o.get("defect_extent_m")
            ext_txt = ("extent %.2f m" % ext) if ext is not None else "extent n/a"
            if ext is not None:
                ext_txt += " (1/3 = %.2f m)" % _SUBSTRING_M
            out.append("<div class='cap'><span class='dt'>%s &middot; %s</span>"
                       "<br>%s</div>"
                       % (("&Delta;T %.1f K" % dt) if dt is not None
                          else "no &Delta;T",
                          _html.escape(ext_txt),
                          _html.escape(str(o.get("source_frame_name") or "?"))))
            out.append("</div>")
        out.append("</div>")

        sigs = _class_signatures()
        shown = [c for c in classes if sigs.get(c)]
        if shown:
            out.append("<div class='sig'>")
            for c in shown:
                out.append("<p><b>%s</b> &mdash; %s</p>"
                           % (_html.escape(c), _html.escape(sigs[c])))
            out.append("</div>")
        out.append("<div class='choose'><p>Settle it as:</p><div class='opts'>")
        for c in classes:
            cmd = ("python -m tnv screening %s --resolve %s=%s"
                   % (site_dir.as_posix(), g["key"], c))
            k = counts.get(c, 0)
            out.append(
                '<button type="button" data-cmd="%s">%s'
                '<span class="n">%d view%s said this</span></button>'
                % (_html.escape(cmd, quote=True), _html.escape(c),
                   k, "" if k == 1 else "s"))
        out.append("</div>")
        out.append("<div class='cmd mono'>python -m tnv screening %s "
                   "--resolve %s=&lt;class&gt;</div>"
                   % (posix, _html.escape(g["key"])))
        out.append("</div></section>")

    out.append(
        "<footer>Settling a module writes that class onto every confirmed "
        "verdict on it and records what each replaced. Re-run "
        "<code>python -m tnv screening &lt;site&gt;</code> afterwards to "
        "rebuild the document.</footer></main>")
    out.append("<script>%s</script></body></html>" % _JS)

    out_dir = site_dir / REVIEW_QUEUE_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)
    # ⛔ A CLASS RE-REVIEW GETS ITS OWN FILE. Writing both to
    # `contested-modules.html` would silently clobber the contested worksheet —
    # two different questions, one of which is blocking a deliverable.
    path = out_dir / (("review-%s.html" % re.sub(r"[^a-z0-9_]+", "-",
                                                 heading.lower()))
                      if review else CONTESTED_REVIEW_PAGE)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    logger.info("wrote %s (%.1f MB, %d module(s))",
                path, path.stat().st_size / 1e6, len(groups))
    return path


__all__ = ["CONTESTED_REVIEW_PAGE", "write_contested_review_page"]
