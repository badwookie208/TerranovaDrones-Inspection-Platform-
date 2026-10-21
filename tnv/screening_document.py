"""Render the screening report in the shape the customer asked for.

Permian's reply to the 2026-09-07 bundle (2026-09-16): "something like
Zeitview's reports". That document is cover · terms · contents · summary
with counts · definitions with a card per class · counts by class and tier ·
class cards with an example crop · how to locate a finding · the list.
This module builds that document from the same gated inputs the old
markdown→HTML path used, plus a :class:`tnv.census.Census`, and renders it
through the existing headless-Edge path (`tnv.report.html_to_pdf`).

⛔ Claims are authored in `tnv/screening.py` and `tnv/census.py`, beside the
gates that decide them. This module lays them out. It must never add a
sentence that asserts something about the array.

Contents page numbers
---------------------
Edge renders `target-counter()` as an empty string (verified 2026-09-16), so
the contents page cannot number itself in CSS. Each section carries a marker
(`[[tnv:<id>]]`, 1 pt white text, absolutely positioned inside its
`position:relative` section — without that ancestor every marker resolves
against page ONE and the contents reads "1" throughout, measured); the
document is rendered once, the PDF is read back with PyMuPDF to find the page
each marker landed on, and the document is rendered a second time with the
numbers filled in and the markers BLANKED, so no internal plumbing survives
into the delivered text layer. Without PyMuPDF the contents page prints
without numbers and says so. With PyMuPDF, a render in which any section's
marker is missing is REFUSED: that is the shape of an interstitial or blank
render, not a document.

Failure policy
--------------
Only "no browser could render this" returns None (the caller warns and keeps
the markdown bundle). A template error, a missing class card, a census that
cannot be computed or a stale PDF that cannot be replaced all RAISE — they are
not render failures and must not be logged as one.
"""
from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from tnv.census import (CLASS_PRECISION_MIN_N as CLASS_MIN_N, Census,
                        KIND_DETECTOR, LOCATION_TOL_HIGH_M as HIGH_TOL,
                        LOCATION_TOL_LOW_M as LOW_TOL)
from tnv.screening_tiers import (ClassCard, TIERS, display_name,
                                 load_class_cards)

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_NAME = "screening_report.html.j2"
HTML_NAME = "screening-report.html"
PDF_NAME = "screening-report.pdf"
COVER_IMAGE_NAME = "cover.jpg"
_BRAND_LOGO_NAME = "terranova-logo.png"
_CUSTOMER_LOGO_NAME = "customer-logo.png"

#: The sections that get a contents entry, in document order.
_SECTIONS: tuple[tuple[str, str, bool], ...] = (
    ("terms", "Terms of this report", False),
    ("contents", "Contents", False),
    ("summary", "Summary", False),
    ("definitions", "Definitions", False),
    ("counts", "Anomaly counts", False),
    ("classes", "Anomaly classes", False),
    ("location", "Locating a finding", False),
    ("findings", "Inspector-confirmed findings", False),
    ("list", "Confirmed locations, listed", False),
    ("provenance", "Version record", False),
)

#: Absolute-temperature uncertainty of the `-candidate` extractor, K. The one
#: figure the platform records for it (NUC sawtooth on a static hover); it is
#: printed as the band on the peak/base temperatures. ΔT is more defensible
#: than either absolute value and is printed without a band, as before.
ABSOLUTE_TEMP_UNCERTAINTY_K = 6.5
#: Position uncertainty printed on the map and the location page, metres:
#: 1–3 m GPS scatter plus the ~12 m east bias measured between the drone
#: frame and the as-built frame on block 072 (n=2). Owner decision 2026-09-16.
POSITION_DISC_M = 15


class RenderRefused(RuntimeError):
    """The rendered PDF is not the document: a section is missing from it."""


def active_sections(*, has_map: bool, has_addresses: bool) -> list[str]:
    """Section ids this document actually carries. "Locating a finding" is a
    page only when there is a map or a circuit address to locate by; with
    neither, its paragraphs live under Definitions — a page titled
    "Locating a finding" that says you cannot is a stub, not a section."""
    ids = [sid for sid, _, _ in _SECTIONS]
    if not (has_map or has_addresses):
        ids.remove("location")
    return ids


#: Customer names that must never print on a cover. Matched case-insensitively.
_PLACEHOLDER_CUSTOMER = ("test tenant", "validation (test", "demo tenant",
                         "placeholder", "example customer")


def refuse_placeholder_customer(site_cfg: dict) -> None:
    """A deliverable that calls the customer a test tenant on its cover is
    not sent. Raise here, loudly, rather than print it."""
    name = str((site_cfg.get("customer", {}) or {}).get("name") or "").strip().lower()
    if any(tok in name for tok in _PLACEHOLDER_CUSTOMER):
        raise RenderRefused(
            "customer.name in site.toml is %r, a placeholder; set the real "
            "customer name before rendering a customer document" % name)


def _css_str(s) -> Markup:
    """Escape operator/customer text for a CSS string literal INSIDE `<style>`.

    Returns Markup: the template has autoescape ON, and HTML entities are not
    decoded inside a style element, so an HTML-escaped site name would print
    `&#34;` in the running header of every page (measured). `<` is CSS-escaped
    so the value can never close the style element either.
    """
    out = []
    for ch in str(s):
        if ch in '\\"':
            out.append("\\" + ch)
        elif ch == "<":
            out.append("\\3c ")
        elif ord(ch) < 0x20:
            out.append(" ")
        else:
            out.append(ch)
    return Markup("".join(out))


def _thousands(v) -> str:
    if v is None:
        return "—"
    try:
        return f"{int(v):,}"
    except (TypeError, ValueError):
        return str(v)


def build_document_env(repo_root: Path = _REPO_ROOT) -> Environment:
    """The ONE environment this template renders in.

    autoescape ON (the document carries operator- and customer-supplied
    strings) and StrictUndefined: a key the context forgot to supply is an
    error in CI, not an empty cell in a customer's PDF.
    """
    env = Environment(loader=FileSystemLoader(str(repo_root / "templates")),
                      autoescape=True, undefined=StrictUndefined)
    env.filters["css_str"] = _css_str
    env.filters["thousands"] = _thousands
    return env


def _fmt_temp(v) -> str:
    try:
        return f"{float(v):.1f}"
    except (TypeError, ValueError):
        return "—"


def _range(lo, hi) -> str:
    """`lo–hi`; the single number when they agree; `lo (at 2 m)` when there is
    no upper bound. ⛔ An inverted pair is REFUSED, not sorted: the two ends
    are different measurements and a swap would print a range whose ends mean
    the opposite of their headers."""
    if lo is None:
        return "—"
    lo = int(lo)
    if hi is None:
        return f"{_thousands(lo)} (at {LOW_TOL:g} m)"
    hi = int(hi)
    if hi < lo:
        raise ValueError(f"inverted range {lo}–{hi}")
    if lo == hi:
        return _thousands(lo)
    return f"{_thousands(lo)}–{_thousands(hi)}"


def provenance_for(site_dir: Path, entries: Sequence) -> dict:
    """The provenance rows the export passes to the document: what produced
    the detections, the extractor, the crop grid, the review queue."""
    prov: dict = {}
    ds_path = Path(site_dir) / "analysis" / "detect_summary.json"
    try:
        ds = json.loads(ds_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # The CLI already required the sibling solar_detections.json, so this
        # is a broken analysis directory, not a legitimate state.
        logger.error("cannot read %s; the provenance page will name no "
                     "detector or extractor", ds_path, exc_info=True)
        ds = {}
    if ds.get("model_versions"):
        prov["Detector"] = ", ".join(ds["model_versions"])
    if ds.get("extractor_versions"):
        prov["Temperature extractor"] = ", ".join(ds["extractor_versions"])
    cov = ds.get("coverage") or {}
    if cov.get("frames_flown") is not None:
        prov["Frames flown / measured"] = (f"{cov.get('frames_flown')} / "
                                          f"{cov.get('frames_measured')}")
    for e in entries:
        if getattr(e, "crop_grid_version", None):
            prov["Crop grid"] = str(e.crop_grid_version)
            break
    for e in entries:
        if getattr(e, "visible_mapping_version", None):
            prov["Thermal–visible mapping"] = str(e.visible_mapping_version)
            break
    try:
        q = json.loads((Path(site_dir) / "review_queue" / "queue.json")
                       .read_text(encoding="utf-8"))
        prov["Review queue"] = str(q.get("trigger") or "")
    except (OSError, ValueError):
        pass
    return prov


def build_context(*, entries: Sequence, census: Census, site_cfg: dict,
                  site_dir: Path, not_looked_for: Sequence[str],
                  present_but_not_screened: Sequence[str],
                  reviewed_count: int, provenance: dict,
                  terms: dict, cards: Optional[dict[str, ClassCard]] = None,
                  detections: Optional[dict] = None,
                  generated_on: Optional[str] = None,
                  branding_logo: str = "", customer_logo: str = "",
                  cover_image: str = "", toc_pages: Optional[dict] = None,
                  map_pages: Optional[list] = None,
                  blank_marks: bool = False,
                  list_rows: Optional[Sequence] = None,
                  coverage=None, has_zones: bool = False) -> dict:
    """Everything the template needs, as plain dicts and lists."""
    cards = cards or load_class_cards()
    site = site_cfg.get("site", {}) or {}
    customer = site_cfg.get("customer", {}) or {}
    flight = site_cfg.get("flight", {}) or {}
    site_name = str(site.get("name") or site.get("short_id") or site_dir.name)
    flight_date = str(flight.get("date") or "unrecorded")
    generated_on = generated_on or datetime.now().strftime("%Y-%m-%d")
    doc_id = f"{site.get('short_id') or site_dir.name}-screening-{flight_date}"
    customer_name = str(customer.get("name") or "").strip()
    detector_census = census.kind == KIND_DETECTOR

    # 🔴 `detection_id` is minted fresh by every detect run, so an entry
    # sealed against an earlier run misses by id; `module_id` is the join that
    # survives (measured 0/102 vs 101/101 — see rank_confirmed). Same rule
    # here, or every peak/base temperature prints as "—".
    detections = detections or {}
    _by_module: dict[str, dict] = {}
    for _r in detections.values():
        _m = str(_r.get("module_id") or "")
        if _m:
            _by_module[_m] = None if _m in _by_module else _r
    _by_module = {k: v for k, v in _by_module.items() if v is not None}

    def _det_for(e) -> dict:
        d = detections.get(getattr(e, "detection_id", None))
        if d is None and getattr(e, "module_id", None):
            d = _by_module.get(str(e.module_id))
        return d or {}

    # ---- summary: tiers (reportable rows only; the monitor line is separate) ----
    def _tier_of(slug: str):
        card = cards.get(slug)
        return card.tier if card else TIERS[1]

    def _agg(rs) -> dict:
        d = {"observations": sum(r.observations for r in rs),
             "locations_low": sum(r.locations_low for r in rs),
             "confirmed": sum(r.confirmed for r in rs)}
        highs = [r.locations_high for r in rs]
        d["locations_high"] = (sum(highs) if rs and all(h is not None for h in highs) else None)
        ests = [r for r in rs if r.est_low is not None]
        d["est"] = (_range(sum(r.est_low for r in ests), sum(r.est_high for r in ests))
                    if rs and len(ests) == len(rs) else "—")
        d["locations"] = _range(d["locations_low"], d["locations_high"])
        return d

    tier_rows = []
    for t in TIERS:
        rs = [r for r in census.rows if _tier_of(r.slug).index == t.index]
        if not rs and t.index == 3:
            continue
        tier_rows.append({"name": t.name, "css": t.css, "index": t.index, **_agg(rs)})
    total = _agg(census.rows)
    # The totals that must not double count a track straddling two classes.
    total["locations_high"] = census.locations_high
    total["confirmed"] = census.confirmed
    total["locations"] = _range(total["locations_low"], total["locations_high"])
    monitor = _agg([census.monitor]) if census.monitor else None
    if monitor:
        monitor["est"] = "not measured"
        monitor["name"] = display_name(census.monitor.slug, cards)
    review_only = [{"name": display_name(r.slug, cards), "confirmed": r.confirmed}
                   for r in census.review_only]

    alt, gsd = flight.get("altitude_m_agl"), flight.get("thermal_gsd_cm")
    geometry = (f" at {alt} m above ground ({gsd} cm per thermal pixel)"
                if alt is not None and gsd is not None else "")
    import re as _re
    site_short = _re.sub(r"\s*[\u2014\u2013-]\s*" + _re.escape(flight_date) + r"\s*$", "", site_name)
    scope = [
        f"Terranova Drones flew a radiometric thermal survey of {site_short} on "
        f"{flight_date}{geometry} and analysed every module the camera "
        "resolved. This report covers that flight's footprint only; where a "
        "block was flown in several sorties, the other sorties are reported "
        "separately. Terms used in the tables are defined on the Definitions "
        "page.",
    ]
    if coverage is not None:
        from tnv.flown_area import hectares
        sentence = (f"The frames of this flight cover about {hectares(coverage.this_area_m2)} "
                    f"of ground ({_thousands(coverage.this_frames)} frames).")
        if coverage.fraction is not None:
            sentence += (f" It is one of {len(coverage.sorties)} sorties over this block, "
                         f"which together cover about {hectares(coverage.union_area_m2)}; "
                         f"this report describes roughly {100 * coverage.fraction:.0f} % of "
                         "the flown area, and nothing outside it.")
        elif coverage.unreadable:
            sentence += (f" It is one of {len(coverage.sorties) + len(coverage.unreadable)} "
                         "sorties over this block; the others' frames were not available "
                         "when this report was built, so no share of the block is stated.")
        scope.append(sentence)
    scope += [
        "Findings are produced two ways and are kept apart throughout: the "
        "detector's output, which is model prediction, and the entries an "
        "inspector reviewed and confirmed one by one. The list at the end of "
        "this report contains only the second kind.",
    ]
    if detector_census:
        kpis = [
            {"value": total["locations"], "unit": "", "label": "Distinct flagged locations",
             "sub": (f"Reportable classes; {LOW_TOL:g} m to {HIGH_TOL:g} m de-duplication"
                     if total["locations_high"] is not None
                     else f"Reportable classes; {LOW_TOL:g} m de-duplication only")},
            {"value": total["est"], "unit": "", "label": "Estimated real defects",
             "sub": ("From the random-sample precision below"
                     if census.overall and census.overall.statable
                     else "No random-sample precision for this flight")},
            {"value": _thousands(total["confirmed"]), "unit": "", "label": "Inspector-confirmed",
             "sub": f"{_thousands(reviewed_count)} detections reviewed; a floor, not a total"},
        ]
    else:
        kpis = [
            {"value": _thousands(total["confirmed"]), "unit": "", "label": "Inspector-confirmed entries",
             "sub": "The only counts in this document"},
            {"value": "—", "unit": "", "label": "Detector census",
             "sub": "Not available for this bundle"},
            {"value": _thousands(reviewed_count), "unit": "", "label": "Detections reviewed",
             "sub": "A measure of review effort, not of the array"},
        ]
    statements = [census.method]

    # ---- counts table ----
    groups = []
    for t in TIERS:
        rows = []
        for r in census.rows:
            if _tier_of(r.slug).index != t.index:
                continue
            rows.append({"name": display_name(r.slug, cards),
                         "observations": r.observations,
                         "locations": _range(r.locations_low, r.locations_high),
                         "est": (_range(r.est_low, r.est_high) if r.est_low is not None else "—"),
                         "est_basis": r.est_basis, "confirmed": r.confirmed})
        if not rows:
            continue
        groups.append({"index": t.index, "tier_name": t.name, "css": t.css,
                       "rows": rows, "subtotal": _agg([r for r in census.rows
                                                      if _tier_of(r.slug).index == t.index])})
    precision_rows = []
    for p in census.precision:
        precision_rows.append({
            "name": display_name(p.slug, cards), "reviewed": p.n,
            "confirmed": p.confirmed,
            "precision": (f"{100 * p.p:.1f} %" if p.p is not None and p.statable else "—"),
            "interval": (f"{100 * p.lo:.1f}–{100 * p.hi:.1f} %" if p.statable else ""),
            "basis": ("random holdout, this flight" if p.statable
                      else f"n = {p.n}: too few to state a class rate"),
        })
    if census.overall is not None:
        p = census.overall
        precision_rows.append({
            "name": "All reportable classes", "reviewed": p.n, "confirmed": p.confirmed,
            "precision": (f"{100 * p.p:.1f} %" if p.p is not None and p.statable else "—"),
            "interval": (f"{100 * p.lo:.1f}–{100 * p.hi:.1f} %" if p.statable else ""),
            "basis": ("random holdout, this flight" if p.statable
                      else f"n = {p.n}: too few to state a rate"),
        })
    counts = {
        "intro": ("One row per detector class, grouped by priority tier. "
                  "\"Flagged observations\" is exact; \"distinct locations\" is a "
                  f"range across the {LOW_TOL:g} m to {HIGH_TOL:g} m de-duplication "
                  "band; \"estimated real\" applies the measured precision to that "
                  "range; \"inspector-confirmed\" is the floor an analyst has "
                  "personally verified as that class."),
        "groups": groups, "total": total, "monitor": monitor,
        "review_only": review_only,
        "notes": list(census.qualifiers[:1]),
        "precision": precision_rows,
        "precision_intro": (
            "Precision is the share of reviewed detections an analyst confirmed "
            "as a real thermal feature, measured on the fully reviewed prefix of "
            "a blinded, randomly ordered holdout of this flight's flagged "
            "locations. A class rate is stated only where at least "
            f"{CLASS_MIN_N} of its detections were in that sample; otherwise "
            "the overall rate is carried and marked as such."),
    }

    # ---- class cards: only classes present, with an example from the list ----
    example_by_slug: dict[str, dict] = {}
    if entries:
        per: dict[str, list] = {}
        for e in entries:
            if e.verdict_class and e.delta_t_c is not None:
                per.setdefault(e.verdict_class, []).append(e)
        for slug, es in per.items():
            es = sorted(es, key=lambda x: x.delta_t_c)
            e = es[len(es) // 2]          # the median-ΔT confirmed example
            det = _det_for(e)
            example_by_slug[slug] = {
                "thermal": f"images/{Path(str(e.thermal_thumbnail)).name}" if e.thermal_thumbnail else "",
                "visible": f"images/{Path(str(e.rgb_thumbnail)).name}" if e.rgb_thumbnail else "",
                "peak_c": _fmt_temp(det.get("peak_temp_c")),
                "base_c": _fmt_temp(det.get("baseline_temp_c")),
                "delta_k": _fmt_temp(e.delta_t_c),
                "rank": e.rank,
            }

    from tnv.screening import delta_t_basis_note, plant_address, suggested_action
    below_floor = {e.verdict_class for e in entries
                   if e.verdict_class and delta_t_basis_note(e)}

    def _card(slug: str, count_text: str) -> dict:
        card = cards.get(slug)
        if card is None:
            raise KeyError(f"no class card for {slug!r}; the report counts a "
                           "class it cannot define")
        ex = example_by_slug.get(slug)
        return {"name": card.display_name, "slug": slug,
                "tier_index": card.tier.index, "tier_name": card.tier.name,
                "tier_css": card.tier.css, "description": card.description,
                "remediation": card.remediation, "loss_text": card.loss_text,
                "count_text": count_text,
                "below_floor_note": ("Some listed findings of this class sit below "
                                     "the threshold above; they were identified "
                                     "from the thermal pattern, are marked "
                                     "individually in the list, and their action "
                                     "reads 'Verify on site' first."
                                     if slug in below_floor else ""),
                "example": ex if (ex and ex["thermal"]) else None}

    card_rows = []
    for r in list(census.rows) + ([census.monitor] if census.monitor else []):
        text = f"{_thousands(r.observations)} flagged observations, " \
               f"{_range(r.locations_low, r.locations_high)} distinct locations"
        if r.confirmed:
            text += f", {_thousands(r.confirmed)} inspector-confirmed"
        card_rows.append(_card(r.slug, text))
    for ro in census.review_only:
        card_rows.append(_card(ro.slug, f"{_thousands(ro.confirmed)} inspector-confirmed; "
                                        "found by review only — the detector does "
                                        "not emit this class"))

    # ---- definitions prose ----
    definitions = [
        {"heading": "How findings are produced",
         "paragraphs": [
             "Each radiometric frame is converted to temperature with the "
             "camera manufacturer's SDK, every module in the frame is "
             "segmented, and a detector scores each module against its "
             "neighbours in the same frame. Detections above a class's "
             "threshold are recorded; an inspector then reviews a blinded, "
             "randomly ordered queue of them and marks each one confirmed, "
             "rejected or unsure. Only confirmed entries appear in the "
             "findings list; the counts pages include detector output as well "
             "and say so on every table.",
             "The priority pill printed on a finding (1–3) is the tier above. "
             "The platform also ranks fire risk separately; an outage is a "
             "total production loss with nothing left to overheat, which is "
             "why it is tier 1 here even though its fire risk is the lowest.",
         ]},
        {"heading": "Temperatures",
         "paragraphs": [
             "ΔT is the temperature rise of the anomaly over the neighbouring "
             "modules in the same frame, which cancels most of the camera's "
             "drift. Peak and base temperatures are absolute readings and "
             f"carry an uncertainty of about ±{ABSOLUTE_TEMP_UNCERTAINTY_K:g} K "
             "on this camera; use them for context, use ΔT for decisions. "
             "Classification thresholds are the platform's IEC TS 62446-3 "
             "derived floors and are stated on each class card.",
         ]},
        {"heading": "Typical losses",
         "paragraphs": [
             "Estimated losses are typical values for each defect type, taken "
             "from the platform's classification table; they are not "
             "measurements of this site or of any individual module. This "
             "report states no energy or revenue loss figure for the site.",
         ]},
    ]
    glossary = [
        ("Sortie", "One flight. A block flown in several sorties has one report per "
                   "sortie; the other sorties are not in this document."),
        ("Flagged observation", "One module image the detector flagged. A module seen in "
                                "several overlapping frames is several observations."),
        ("Distinct location", "Observations merged into one place. Given as a range because "
                              "how far apart two observations must be to count as different "
                              "places (the de-duplication distance) is a choice, and this "
                              "flight's positions are only accurate to a few metres."),
        ("De-duplication", "Merging observations that lie within a stated distance of each "
                           f"other. {LOW_TOL:g} m merges more than {HIGH_TOL:g} m, so the "
                           f"count at {LOW_TOL:g} m is the low end of the range."),
        ("Estimated real", "The location range multiplied by the measured share of flagged "
                           "locations that were real on review (the precision). An "
                           "estimate, not a count."),
        ("Inspector-confirmed", "A location a Terranova analyst personally reviewed and "
                                "confirmed as that class. A floor: only a sample of "
                                "detections is reviewed."),
        ("Precision", "The share of reviewed detections that were real, measured on a "
                      "randomly ordered, blinded sample of this flight's detections."),
        ("Holdout", "That random sample, reviewed from the top of its random order "
                    "downward; only the fully reviewed part is used, so it stays a random "
                    "sample."),
        ("ΔT, K, °C", "ΔT is the temperature rise over neighbouring modules. It is printed "
                      "in kelvin (K); a rise of 10 K is the same as a rise of 10 °C."),
        ("RTK", "Real-time kinematic GPS correction, which gives centimetre positions. "
                "This flight had none, so positions are accurate to about 1–3 m."),
        ("Detector class", "The class the model assigned. Where an analyst reviewed a "
                           "detection, the findings list uses the analyst's class instead."),
        ("Artifact suppressor", "A second model, not yet in use, that removes detections "
                                "that look like reflections or ground. When it is switched "
                                "on, later reports will show fewer detections for that "
                                "reason alone."),
    ]

    # ---- location ----
    # The as-built exists when the SITE has zones, not only when a listed
    # finding happens to carry an address: a report with no confirmed
    # findings yet (block 072 before adjudication) must not say "no as-built
    # DC schedule is on file" over a map of the block's fifteen circuits.
    has_addr = has_zones or any(getattr(e, "asset_address", None) for e in entries)
    location_paragraphs = [
        "Every finding carries a coordinate (WGS 84, decimal degrees). The "
        "aircraft carried no RTK correction, so a coordinate is metre-grade: "
        "it takes a crew to the right area, not to a single module. Use the "
        "thermal and visible crops on the finding to identify the module once "
        "there.",
    ]
    if has_addr:
        location_paragraphs.append(
            "Where the customer's as-built DC schedule is on file, a finding "
            "also names its circuit — inverter and combiner (LBD) — which is "
            "exact and is the address a crew should navigate by. A finding "
            "near a circuit boundary is left without a circuit rather than "
            "given the nearest one.")
    else:
        location_paragraphs.append(
            "No as-built DC schedule is on file for this block, so findings "
            "carry no inverter or combiner address in this issue. Supplying "
            "the schedule lets the next issue name the circuit for each "
            "finding.")
    location_paragraphs.append(
        "Findings are listed in the platform's confidence order, not in walking "
        "order; the tier and coordinate on each entry are what a crew plans "
        "from.")
    location = {
        "paragraphs": location_paragraphs,
        "legend": ([{"color": "#8a2a1b", "label": "Tier 1 — Remediation Recommended"},
                    {"color": "#8a5300", "label": "Tier 2 — Monitor and Remediate"},
                    {"color": "#3f5f6b", "label": "Tier 3 — Long-term Monitoring"},
                    {"color": "#ffffff", "label": f"Disc: ±{POSITION_DISC_M} m position uncertainty"}]
                   if map_pages else []),
        "disc_m": POSITION_DISC_M,
    }

    # ---- findings ----
    findings = []
    for e in entries:
        card = cards.get(e.verdict_class or "")
        t = card.tier if card else TIERS[1]
        det = _det_for(e)
        basis = delta_t_basis_note(e)
        if basis:
            basis = basis[len("* Basis: "):] if basis.startswith("* Basis: ") else basis
        loc = (f"{e.lat:.6f}, {e.lon:.6f}" if e.lat is not None and e.lon is not None
               else "not located")
        findings.append({
            "rank": e.rank, "name": display_name(e.verdict_class, cards),
            "slug": e.verdict_class or "", "circuit": e.asset_address or "",
            "location": loc, "address": plant_address(e) or "",
            "dt": (f"{e.delta_t_c:.1f}" if e.delta_t_c is not None else "not recorded"),
            "dt_unit": ("K" if e.delta_t_c is not None else ""),
            "peak_c": _fmt_temp(det.get("peak_temp_c")) if det.get("peak_temp_c") is not None else "",
            "base_c": _fmt_temp(det.get("baseline_temp_c")) if det.get("baseline_temp_c") is not None else "",
            "tier_index": t.index, "tier_name": t.name, "tier_css": t.css,
            "basis": basis or "", "action": suggested_action(e),
            "thermal": f"images/{Path(str(e.thermal_thumbnail)).name}" if e.thermal_thumbnail else "",
            "visible": f"images/{Path(str(e.rgb_thumbnail)).name}" if e.rgb_thumbnail else "",
        })
    n_conf_all = census.confirmed + (census.monitor.confirmed if census.monitor else 0) \
        + sum(r.confirmed for r in census.review_only)
    cap = ""
    if detector_census and n_conf_all > len(entries):
        cap = (f"They are the {len(entries)} highest-ranked of the "
               f"{_thousands(n_conf_all)} inspector-confirmed locations recorded in "
               "the counts pages; the remainder are held on file and are available "
               "as a data file on request. ")
    findings_intro = [
        f"{len(entries)} entries, each reviewed and confirmed by an inspector. "
        + cap
        + "Entries are ordered by how confident the platform is that the thermal "
        "feature is real, most confident first — not by severity and not by "
        "temperature. The tier and ΔT are stated on every entry so the list "
        "can be re-ordered by whoever plans the work.",
        "The class on an entry is the inspector's where they assigned one and "
        "the detector's otherwise; an entry whose ΔT sits below its class's "
        "threshold says so and is marked \"confirm on site\".",
    ]

    gloss = {
        "Detector": "the model that flagged modules, with its stage",
        "Temperature extractor": "the software that turned radiometric frames into temperatures",
        "Frames flown / measured": "frames captured / frames that produced a temperature "
                                   "image; a frame without one contributes no detections "
                                   "and its area is not separately mapped in this issue",
        "Crop grid": "the module-cutting geometry the crops were made with",
        "Thermal–visible mapping": "how the thermal and colour images were aligned",
    }
    # ---- the full confirmed list (landscape appendix) ----
    rows_out = []
    for r in (list_rows or []):
        rows_out.append({
            "rank": r.rank, "name": r.class_name, "tier_index": r.tier_index,
            "tier_name": r.tier_name, "circuit": r.circuit,
            "lat": (f"{r.lat:.6f}" if r.lat is not None else "—"),
            "lon": (f"{r.lon:.6f}" if r.lon is not None else "—"),
            "dt": (f"{r.delta_t_k:.1f}" if r.delta_t_k is not None else "—"),
            "peak": (f"{r.peak_c:.1f}" if r.peak_c is not None else "—"),
            "base": (f"{r.base_c:.1f}" if r.base_c is not None else "—"),
            "below_floor": r.below_floor, "action": r.action,
            "tier_css": {1: "t1", 2: "t2", 3: "t3"}.get(r.tier_index, "t2"),
        })
    n_listed_with_crops = len(entries)
    list_intro = [
        (f"Every inspector-confirmed location the platform can attach to this "
         f"flight's detections, in confidence order: {_thousands(len(rows_out))} rows. "
         + (f"The first {_thousands(n_listed_with_crops)} are shown with their crops in the "
            "findings section; the rest are listed here only. "
            if len(rows_out) > n_listed_with_crops else "")
         + "The same rows are held as a spreadsheet for hand-over on request."),
        "\"Below class floor\" marks an entry whose ΔT sits under its class's "
        "threshold; it was identified from the thermal pattern and should be "
        "confirmed on site before acting. Peak and base are absolute readings "
        f"(about ±{ABSOLUTE_TEMP_UNCERTAINTY_K:g} K); ΔT is the difference that "
        "classifications rest on.",
    ]

    prov = [{"label": k, "value": str(v), "gloss": gloss.get(k, "")}
            for k, v in provenance.items() if k != "Review queue"]
    n_verdicts = census.inputs.get("verdicts")
    n_holdout = census.inputs.get("holdout_reviewed")
    if coverage is not None:
        from tnv.flown_area import hectares as _ha
        prov.append({"label": "Flown area", "value": _ha(coverage.this_area_m2),
                     "gloss": "union of the frames' ground footprints on a 1 m grid; includes "
                              "the ground between rows, so it is not an array area"})
        if coverage.fraction is not None:
            prov.append({"label": "Share of the flown block",
                         "value": f"{100 * coverage.fraction:.0f} % of {_ha(coverage.union_area_m2)}",
                         "gloss": "this sortie's area over the union of all sorties with the "
                                  "same location id: " + ", ".join(s for s, _ in coverage.sorties)})
    prov += [
        {"label": "Detector records", "value": _thousands(census.inputs.get("records")),
         "gloss": "module images the detector flagged, all classes including below-threshold"},
        {"label": "Frame-matching tracks", "value": _thousands(census.inputs.get("frame_matching_tracks")),
         "gloss": f"observations linked across frames within {HIGH_TOL:g} m; the fine end of the location range"},
        {"label": "Inspector verdicts on file", "value": _thousands(n_verdicts),
         "gloss": ((f"{_thousands(n_holdout)} of these came from the blinded random holdout and "
                    "are the only verdicts behind the precision figure; the rest came from "
                    "earlier, non-random review queues and count only towards the "
                    "inspector-confirmed floor") if n_holdout else
                   "from review queues that were not random draws; no precision is derived from them")},
        {"label": "Version stamp", "value": census.version_stamp,
         "gloss": "counts carrying a different stamp are not comparable"},
    ]
    if census.overall is not None and census.overall.unsure:
        prov.append({"label": "Unsure verdicts", "value": _thousands(census.overall.unsure),
                     "gloss": "reviewed but undecided; excluded from the precision sample size"})

    from tnv.screening import report_issue_of
    issue, supersedes = report_issue_of(site_cfg)
    issue_line = ""
    if issue:
        issue_line = f"Issue {issue}"
        if supersedes:
            issue_line += f" — supersedes the report issued {supersedes}"
    contact = str(customer.get("support_contact") or "").strip()
    tier1 = next((r for r in tier_rows if r["index"] == 1), None)
    next_steps = [
        "Confirm every finding on site before acting on it; the crops on each "
        "entry are what to compare against.",
        ((f"Tier 1 (Remediation Recommended) holds {_thousands(tier1['confirmed'])} "
          "inspector-confirmed locations"
          + (f" and {tier1['locations']} flagged locations in all" if detector_census else "")
          + "; start there.") if tier1 else
         "Start with the highest tier present in the list."),
        "Use the tier and ΔT printed on each entry to order the work; the list "
        "itself is in confidence order, not urgency order.",
    ]
    if contact:
        next_steps.append(f"Questions about any finding: {contact}.")

    toc_pages = toc_pages or {}
    active = active_sections(has_map=bool(map_pages), has_addresses=has_addr)
    toc = [{"id": sid, "title": title, "sub": sub, "page": toc_pages.get(sid)}
           for sid, title, sub in _SECTIONS if sid in active]
    marks = {sid: ("" if blank_marks else f"[[tnv:{sid}]]") for sid, _, _ in _SECTIONS}

    hdr_right = ("Screening report — counts include unreviewed detector output"
                 if detector_census else
                 "Screening report — inspector-confirmed entries only")
    return {
        "doc": {"title": "Thermal screening report", "id": doc_id,
                "generated_on": generated_on, "kind_label": "Solar PV · aerial thermography",
                "issue_line": issue_line},
        "next_steps": next_steps,
        "glossary": glossary,
        "active_sections": active,
        "branding": {"logo_path": branding_logo},
        "customer": {"name": customer_name, "logo_path": customer_logo},
        "site": {"name": site_name, "short_id": str(site.get("short_id") or ""),
                 "block_label": str(site.get("block_label") or ""),
                 "location": str(site.get("location") or "")},
        "flight": {"date": flight_date, "altitude_m_agl": alt, "thermal_gsd_cm": gsd},
        "cover_image": cover_image,
        "terms": terms,
        "toc": toc, "toc_numbered": bool(toc_pages), "marks": marks,
        "dedup": {"low": f"{LOW_TOL:g}", "high": f"{HIGH_TOL:g}"},
        "summary": {"scope": scope, "kpis": kpis, "tier_rows": tier_rows, "total": total,
                    "monitor": monitor, "review_only": review_only,
                    "statements": statements, "qualifiers": census.qualifiers},
        "tiers": [{"key": t.key, "name": t.name, "definition": t.definition, "css": t.css} for t in TIERS],
        "definitions": definitions,
        "counts": counts,
        "cards": card_rows,
        "cards_intro": ("One card per class present in this report's counts, with a "
                        "median-ΔT inspector-confirmed example where one exists. "
                        "Classes that do not occur on this block are not defined here."),
        "location": location,
        "location_in_definitions": "location" not in active,
        "map_pages": [{"svg": Markup(m["svg"]), "caption": m["caption"]} for m in (map_pages or [])],
        "findings": findings, "findings_intro": findings_intro,
        "list_rows": rows_out, "list_intro": list_intro,
        "not_looked_for": list(not_looked_for),
        "present_but_not_screened": list(present_but_not_screened),
        "provenance": prov,
        "hdr": {"left": site_name, "right": hdr_right, "foot": f"Flight {flight_date}"},
    }


def default_terms(site_cfg: dict, *, flight_date: str, issued: str,
                  doc_id: str) -> dict:
    """The terms page. Drafted 2026-09-16 (legal agent, for counsel review);
    only fields the site actually configures are printed — no placeholders
    reach a customer."""
    customer = site_cfg.get("customer", {}) or {}
    meta = [{"label": "Report", "value": doc_id}]
    if str(customer.get("name") or "").strip():
        meta.append({"label": "Prepared for", "value": str(customer["name"]).strip()})
    meta += [{"label": "Prepared by", "value": "Terranova Drones"},
             {"label": "Flight", "value": flight_date},
             {"label": "Issued", "value": issued}]
    if customer.get("agreement_ref"):
        meta.append({"label": "Under", "value": str(customer["agreement_ref"])})
    if customer.get("support_contact"):
        meta.append({"label": "Questions", "value": str(customer["support_contact"])})
    sections = [
        {"heading": "What this report is for",
         "paragraphs": [
             "A screening and triage input for O&M planning: a prioritised "
             "list of where to send a crew first, with counts of what the "
             "detector saw. It is not a defect census, not an IEC TS 62446-3 "
             "inspection report, and not a substitute for field electrical "
             "testing. Confirm every finding on site before acting on it."],
         "bullets": []},
        {"heading": "What the numbers mean",
         "paragraphs": [],
         "bullets": [
             "Counts include unverified model output. Where this report states "
             "a count, it is the detector's output for the flight and includes "
             "detections no person has individually reviewed. Only entries "
             "marked inspector-confirmed were checked by a human.",
             "We do not know what we missed. The detector's precision is "
             "measured on a held-out sample; its recall — the share of real "
             "defects it finds — is not measured. Absence from this report is "
             "not evidence that a module is healthy.",
             "Temperatures: ΔT is a difference against neighbouring modules; "
             f"absolute peak and base readings carry about ±{ABSOLUTE_TEMP_UNCERTAINTY_K:g} K. "
             "Do not read them as calibrated absolute temperatures.",
             "Positions are metre-grade GPS without RTK correction. Use them to "
             "walk to a row, not to identify a single module."]},
        {"heading": "Your data",
         "paragraphs": [
             "Your imagery and findings are your confidential information. "
             "Thermal and visible captures stay on our operator systems; the "
             "findings and crops in this report are the only part prepared "
             "for release, and we share it only with the recipients you have "
             "named. We will not use your imagery to train or improve our "
             "models except as your agreement expressly permits."],
         "bullets": []},
        {"heading": "Reliance and limits",
         "paragraphs": [
             "This report is for your exclusive use under the agreement "
             "between us. Anyone else who relies on it does so at their own "
             "risk and needs our prior written authorisation. We prepare it "
             "with reasonable care and in general accordance with accepted "
             "practice for aerial solar thermography, but we do not represent "
             "or warrant that relying on it will prevent equipment failure, "
             "damage or production loss, and it does not establish the "
             "absence of risk."],
         "bullets": []},
    ]
    return {"meta": meta, "sections": sections}


def site_name_of(site_cfg: dict, site_dir: Path) -> str:
    site = site_cfg.get("site", {}) or {}
    return str(site.get("name") or site.get("short_id") or site_dir.name)


def _stage_assets(bundle_dir: Path, site_cfg: dict, site_dir: Path) -> tuple[str, str, str]:
    """Copy the brand mark, the customer logo and a cover frame beside the
    HTML. Returns the three filenames ('' when absent). An asset that was
    CONFIGURED but cannot be found is logged at WARNING by name — it will
    otherwise vanish from the cover without a trace."""
    brand = ""
    # The 684x200 CROP of the wordmark first: the 1024x1024 master carries its
    # ink in the middle fifth, so at a 16 mm slot it renders as a postage
    # stamp (see reference: customer document rendering, brand mark).
    candidates = (_REPO_ROOT / "terranova" / "backend" / "app" / "reporting"
                  / "templates" / "terranova-mark.png",
                  _REPO_ROOT / "assets" / "terranova_logo.png",
                  _REPO_ROOT / "assets" / "logo.png")
    for src in candidates:
        if src.is_file():
            shutil.copy2(src, bundle_dir / _BRAND_LOGO_NAME)
            brand = _BRAND_LOGO_NAME
            break
    if not brand:
        logger.warning("no brand mark found at %s; the cover prints a text "
                       "kicker instead", [str(c) for c in candidates])
    cust = ""
    raw = str((site_cfg.get("customer", {}) or {}).get("logo_path") or "")
    if raw and not raw.startswith(("data:", "http://", "https://")):
        p = Path(raw)
        if not p.is_absolute():
            p = (site_dir / p).resolve()
        if p.is_file():
            target = _CUSTOMER_LOGO_NAME.replace(".png", p.suffix.lower() or ".png")
            shutil.copy2(p, bundle_dir / target)
            cust = target
        else:
            logger.warning("customer logo configured at %r but not found; "
                           "the cover prints the customer name instead", raw)
    cover = ""
    try:
        cover = _cover_frame(bundle_dir, site_cfg, site_dir)
    except Exception:
        logger.warning("could not stage a cover frame; the cover prints "
                       "without an aerial", exc_info=True)
    if not cover:
        # A previous export's aerial must not sit in the bundle beside a PDF
        # that does not use it (measured 2026-10-04: a 2026-09-16 cover.jpg
        # lingered after a render with the frames drive unplugged).
        stale = bundle_dir / COVER_IMAGE_NAME
        if stale.exists():
            try:
                stale.unlink()
                logger.info("removed a stale %s left by an earlier export", COVER_IMAGE_NAME)
            except OSError:
                logger.warning("could not remove the stale %s", stale, exc_info=True)
    return brand, cust, cover


def _cover_frame(bundle_dir: Path, site_cfg: dict, site_dir: Path) -> str:
    """A downsampled visible frame from the middle of the flight, or ''."""
    # Where the pipeline reads the frames from (`[detect.rjpeg_frame]`), with
    # the older `[flight] frames_dir` spelling as a fallback; relative paths
    # resolve against the site directory, as detect resolves them.
    frames_dir = str(((site_cfg.get("detect", {}) or {}).get("rjpeg_frame", {}) or {})
                     .get("frames_dir")
                     or (site_cfg.get("flight", {}) or {}).get("frames_dir") or "")
    if not frames_dir:
        return ""
    d = Path(frames_dir)
    if not d.is_absolute():
        d = (site_dir / d).resolve()
    if not d.is_dir():
        logger.warning("frames directory %s is not available; the cover "
                       "prints without an aerial", d)
        return ""
    vis = sorted(p for p in d.iterdir()
                 if p.suffix.lower() == ".jpg" and p.stem.upper().endswith(("_V", "_W")))
    if not vis:
        logger.warning("no visible frames in %s; the cover prints without an "
                       "aerial", d)
        return ""
    from PIL import Image
    src = vis[len(vis) // 2]
    im = Image.open(src)
    im.thumbnail((1600, 1600))
    im.convert("RGB").save(bundle_dir / COVER_IMAGE_NAME, quality=82)
    return COVER_IMAGE_NAME


def _toc_pages_from_pdf(pdf: Path, expected: Optional[Sequence[str]] = None) -> Optional[dict]:
    """{section id: page number} read back from the first-pass PDF, or None
    when PyMuPDF is not installed. ⛔ With PyMuPDF present, a marker that is
    NOT found is refused: the PDF does not contain that section."""
    try:
        import fitz  # PyMuPDF
    except Exception:
        return None
    pages: dict = {}
    doc = fitz.open(str(pdf))
    try:
        for i, page in enumerate(doc):
            for sid, _, _ in _SECTIONS:
                if sid in pages or (expected is not None and sid not in expected):
                    continue
                if page.search_for(f"[[tnv:{sid}]]"):
                    pages[sid] = i + 1
    finally:
        doc.close()
    expected = list(expected) if expected is not None else [sid for sid, _, _ in _SECTIONS]
    missing = [sid for sid in expected if sid not in pages]
    if missing:
        raise RenderRefused(
            "the rendered PDF does not contain these sections: %s. That is the "
            "shape of a blank or interstitial render, not a document; refusing "
            "to deliver it." % ", ".join(missing))
    return pages


def render_screening_document(bundle_dir: "str | Path", *, entries: Sequence,
                              census: Census, site_cfg: dict, site_dir: "str | Path",
                              not_looked_for: Sequence[str],
                              present_but_not_screened: Sequence[str],
                              reviewed_count: int, provenance: dict,
                              detections: Optional[dict] = None,
                              generated_on: Optional[str] = None,
                              map_pages: Optional[list] = None,
                              keep_html: bool = False,
                              list_entries: Optional[Sequence] = None,
                              coverage=None) -> Optional[Path]:
    """Write the HTML beside the crops and render it to `screening-report.pdf`.

    ``list_entries`` is the FULL eligible confirmed set for the landscape
    list and the spreadsheet; ``entries`` is the top-N shown with crops and
    on the map. When ``list_entries`` is None the list is ``entries``.

    Returns the PDF path, or None ONLY when no browser could render it (the
    caller warns; the bundle is otherwise complete). Every other failure
    raises. The pre-existing PDF is removed FIRST, for the reason
    `screening_pdf.write_screening_pdf` gives: a stale PDF beside a
    regenerated report is the file a customer opens.
    """
    bundle_dir = Path(bundle_dir)
    site_dir = Path(site_dir)
    bundle_dir.mkdir(parents=True, exist_ok=True)
    pdf = bundle_dir / PDF_NAME
    if pdf.exists():
        try:
            pdf.unlink()
        except OSError as exc:
            # ⛔ REFUSE, with the same exception the old path raised, for the
            # same reason (screening_pdf.write_screening_pdf): the markdown
            # beside this PDF has just been rewritten, so the PDF a customer
            # would open now CONTRADICTS it. A warning would leave it there
            # looking finished.
            from tnv.screening_pdf import StalePdfError
            raise StalePdfError(
                "refusing to leave a stale PDF beside a regenerated report: "
                "%s could not be replaced (%s). Close anything holding it "
                "open and re-run." % (pdf, exc)) from exc
    refuse_placeholder_customer(site_cfg)
    brand, cust, cover = _stage_assets(bundle_dir, site_cfg, site_dir)
    generated_on = generated_on or datetime.now().strftime("%Y-%m-%d")
    site = site_cfg.get("site", {}) or {}
    flight_date = str((site_cfg.get("flight", {}) or {}).get("date") or "unrecorded")
    doc_id = f"{site.get('short_id') or site_dir.name}-screening-{flight_date}"
    terms = default_terms(site_cfg, flight_date=flight_date, issued=generated_on, doc_id=doc_id)
    env = build_document_env()
    template = env.get_template(TEMPLATE_NAME)

    # The as-built circuits, when the site has them: the map's base layer and
    # the reason a finding can name its circuit.
    try:
        from tnv.lbd_zones import load_zones
        zones = load_zones(site_dir)
    except Exception:
        logger.warning("as-built zones unreadable; the map is drawn without them",
                       exc_info=True)
        zones = []

    # How much ground this sortie's frames cover, and its share of the block,
    # from the frames' own GPS tags; None (and no sentence) when the frames
    # are not readable here.
    if coverage is None:
        try:
            from tnv.flown_area import block_coverage
            coverage = block_coverage(site_dir, site_cfg)
        except Exception:
            logger.warning("flown-area coverage could not be computed; the report "
                           "states no area", exc_info=True)
            coverage = None
        if coverage is None:
            logger.warning("frames not readable for %s: the report states no flown area "
                           "and no share of the block", site_dir.name)

    # The full confirmed list (PDF appendix + a spreadsheet beside the bundle)
    # and the marker map, built from the same gated entries.
    from tnv.screening_list import XLSX_NAME, list_rows, write_xlsx
    from tnv.screening_map import markers_from_entries, render_marker_map
    cards = load_class_cards()
    rows = list_rows(list_entries if list_entries is not None else entries,
                     cards=cards, detections=detections)
    write_xlsx(rows, bundle_dir / XLSX_NAME, site_name=site_name_of(site_cfg, site_dir),
               flight_date=flight_date,
               note=("A screening list, not a defect census: the detector's recall is not "
                     "measured, and only a sample of its detections was reviewed."))
    if map_pages is None:
        map_pages = []
        markers = markers_from_entries(
            entries,
            tier_index_of=lambda slug: (cards[slug].tier.index if slug in cards else 2),
            name_of=lambda slug: display_name(slug, cards))
        svg = render_marker_map(markers, zones, disc_m=POSITION_DISC_M,
                                title=f"Finding locations — {site_name_of(site_cfg, site_dir)}")
        if svg:
            map_pages.append({
                "svg": svg,
                "caption": (f"{len(markers)} listed findings, numbered by rank; each disc is "
                            f"±{POSITION_DISC_M} m of position uncertainty. "
                            + ("Rectangles are the as-built combiner (LBD) circuits."
                               if zones else "Grid in metres from the centre of the findings; "
                               "no as-built drawing is on file for this block.")),
            })

    def _render(toc_pages, blank_marks):
        ctx = build_context(entries=entries, census=census, site_cfg=site_cfg, list_rows=rows,
                            coverage=coverage, has_zones=bool(zones),
                            site_dir=site_dir, not_looked_for=not_looked_for,
                            present_but_not_screened=present_but_not_screened,
                            reviewed_count=reviewed_count, provenance=provenance,
                            terms=terms, detections=detections,
                            generated_on=generated_on, branding_logo=brand,
                            customer_logo=cust, cover_image=cover,
                            toc_pages=toc_pages, map_pages=map_pages,
                            blank_marks=blank_marks)
        return template.render(**ctx)

    from tnv.report import html_to_pdf

    html_path = bundle_dir / HTML_NAME
    out: Optional[Path] = None
    try:
        # Template/context errors above raise; only the BROWSER step may
        # return None, and only for "could not render", never for "rendered
        # the wrong thing".
        html_path.write_text(_render(None, False), encoding="utf-8")
        try:
            out = html_to_pdf(html_path)
        except (FileNotFoundError, RuntimeError, OSError) as exc:
            logger.warning("could not render the screening PDF (%s: %s). The "
                           "bundle is complete and unaffected; install/point "
                           "at Edge to get a PDF.", type(exc).__name__, exc)
            return None
        expected = active_sections(
            has_map=bool(map_pages),
            has_addresses=bool(zones) or any(getattr(e, "asset_address", None) for e in entries))
        pages = _toc_pages_from_pdf(out, expected)
        if pages is None:
            logger.warning("PyMuPDF is not installed: the contents page prints "
                           "without page numbers and says so")
            html_path.write_text(_render(None, True), encoding="utf-8")
        else:
            html_path.write_text(_render(pages, True), encoding="utf-8")
        try:
            out = html_to_pdf(html_path)
        except (FileNotFoundError, RuntimeError, OSError) as exc:
            # The FIRST-pass PDF is on disk and would otherwise be sealed as
            # the deliverable while the log says none was produced.
            pdf.unlink(missing_ok=True)
            logger.warning("second render pass failed (%s: %s); the first-pass "
                           "PDF was removed so nothing stale remains",
                           type(exc).__name__, exc)
            return None
    except Exception:
        pdf.unlink(missing_ok=True)      # never leave a half-built PDF behind
        raise
    finally:
        if not keep_html:
            try:
                html_path.unlink()
            except OSError:
                pass
    return out


__all__ = ["build_document_env", "build_context", "default_terms",
           "render_screening_document", "provenance_for", "RenderRefused",
           "active_sections", "refuse_placeholder_customer",
           "ABSOLUTE_TEMP_UNCERTAINTY_K", "POSITION_DISC_M"]
