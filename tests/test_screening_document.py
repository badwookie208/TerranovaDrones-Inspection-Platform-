"""The customer document carries every count WITH its sentences, and nothing
a template author could add on their own.

These tests render the Jinja template to HTML (no browser) and assert on the
markup that decides what a customer reads: the qualifiers travel with the
tables, the monitor line sits outside the total, the terms page carries no
bracketed placeholder, the section markers the contents pass searches for
are present exactly once each, and a finding renders with its display name
and tier.
"""
import re
from pathlib import Path

import pytest

from tnv.census import census_from_entries
from tnv.screening import ScreeningEntry
from tnv.screening_document import (_SECTIONS, RenderRefused,
                                    active_sections, build_context,
                                    build_document_env, default_terms,
                                    refuse_placeholder_customer, _range)

REPO = Path(__file__).resolve().parents[1]


def _entry(rank=1, cls="multi_cell_hotspot", dt=11.6, **kw):
    base = dict(rank=rank, detection_id=f"det-{rank}",
                model_version="hotspot_unet-0.4.0-candidate", verdict_class=cls,
                delta_t_c=dt, lat=32.12, lon=-102.53, address=None,
                recommended_action="Replace module within next O&M window",
                thermal_thumbnail=f"det-{rank}_thermal.png",
                rgb_thumbnail=f"det-{rank}_rgb.png", module_id=f"f{rank}:r0m0",
                class_source="model")
    base.update(kw)
    return ScreeningEntry(**base)


def _site_cfg(name="Block T"):
    return {"site": {"name": name, "short_id": "block-t", "location": "Nowhere, TX"},
            "customer": {"name": "Acme Solar"}, "flight": {"date": "2026-08-11"}}


def _html(entries=None, census=None, site_name="Block T", **kw):
    entries = entries if entries is not None else [_entry(1), _entry(2, "single_cell_hotspot", 21.0)]
    census = census or census_from_entries(entries)
    cfg = _site_cfg(site_name)
    terms = default_terms(cfg, flight_date="2026-08-11", issued="2026-09-16", doc_id="block-t-screening")
    ctx = build_context(entries=entries, census=census, site_cfg=cfg,
                        site_dir=Path("C:/nowhere/block-t"),
                        not_looked_for=["Soiling / bird dropping"],
                        present_but_not_screened=[], reviewed_count=10,
                        provenance={"Detector": "hotspot_unet-0.4.0-candidate"},
                        terms=terms, detections={}, generated_on="2026-09-16", **kw)
    return build_document_env(REPO).get_template("screening_report.html.j2").render(**ctx)


@pytest.fixture(scope="module")
def doc():
    return _html()


def test_every_census_qualifier_is_printed_verbatim(doc):
    """THE invariant: a count never travels without its sentences."""
    entries = [_entry(1), _entry(2, "single_cell_hotspot", 21.0)]
    census = census_from_entries(entries)
    import html as h
    for q in census.qualifiers:
        assert h.escape(q) in doc or q in doc, q[:60]


def test_the_section_markers_are_present_exactly_once_each(doc):
    """Every ACTIVE section carries its marker once; with no map and no
    circuit addresses the location page is folded into Definitions."""
    for sid in active_sections(has_map=False, has_addresses=False):
        assert doc.count(f"[[tnv:{sid}]]") == 1, sid
    assert "[[tnv:location]]" not in doc
    assert 'id="location"' not in doc
    assert "Locating a finding" in doc          # ...as a heading under Definitions


def test_the_final_pass_carries_no_marker_text():
    html = _html(blank_marks=True)
    assert "[[tnv:" not in html


def test_the_running_header_says_counts_include_unreviewed_output():
    """For a DETECTOR census (the production case); the confirmed-only
    fallback says something else, tested below."""
    from tnv.census import Census, ClassRow
    c = Census(rows=[ClassRow("multi_cell_hotspot", 3, 1, 1, 1)], monitor=None,
               review_only=[], precision=[], overall=None, method="m",
               qualifiers=["q"], version_stamp="s")
    html = _html(entries=[_entry(1)], census=c)
    assert "counts include unreviewed detector output" in html
    assert "inspector-confirmed entries only" not in html


def test_the_terms_page_carries_no_bracketed_placeholder(doc):
    terms_html = doc[doc.index('id="terms"'):doc.index('id="contents"')]
    # (the `[[tnv:terms]]` section marker is double-bracketed and is not a placeholder)
    assert not re.search(r"(?<!\[)\[[^\[\]\n]{2,60}\]", terms_html), "a placeholder reached the customer page"
    assert "recall" in terms_html and "not measured" in terms_html
    assert "Acme Solar" in terms_html


def test_the_terms_regex_would_catch_a_mixed_case_placeholder(monkeypatch):
    """Positive control for the test above."""
    import tnv.screening_document as d
    real = d.default_terms

    def bad(*a, **k):
        t = real(*a, **k)
        t["meta"].append({"label": "Under", "value": "[Agreement ref]"})
        return t
    monkeypatch.setattr(d, "default_terms", bad)
    cfg = _site_cfg()
    terms = d.default_terms(cfg, flight_date="d", issued="i", doc_id="x")
    assert re.search(r"(?<!\[)\[[^\[\]\n]{2,60}\]", str(terms))


def test_a_placeholder_customer_name_is_refused():
    with pytest.raises(RenderRefused):
        refuse_placeholder_customer({"customer": {"name": "Permian Validation (Test Tenant)"}})
    refuse_placeholder_customer({"customer": {"name": "Acme Solar"}})     # no raise
    refuse_placeholder_customer({"customer": {}})                          # no raise


def test_no_customer_name_prints_no_placeholder_customer():
    cfg = _site_cfg(); cfg["customer"] = {}
    entries = [_entry(1)]
    terms = default_terms(cfg, flight_date="2026-08-11", issued="2026-09-16", doc_id="x")
    ctx = build_context(entries=entries, census=census_from_entries(entries), site_cfg=cfg,
                        site_dir=Path("C:/nowhere/block-t"), not_looked_for=["Soiling"],
                        present_but_not_screened=[], reviewed_count=1, provenance={},
                        terms=terms, detections={}, generated_on="2026-09-16")
    html = build_document_env(REPO).get_template("screening_report.html.j2").render(**ctx)
    assert "Prepared for" not in html
    assert ">Customer<" not in html and "— Customer" not in html


def test_a_confirmed_only_census_changes_the_running_header_and_headline(doc):
    assert "inspector-confirmed entries only" in doc
    assert "counts include unreviewed detector output" not in doc
    assert "Detector census" in doc and "Not available for this bundle" in doc


def test_the_monitor_line_is_outside_the_reportable_total():
    """With a census that has a monitor row, the summary prints it on an
    'aside' row after the total and the total excludes it."""
    from tnv.census import Census, ClassRow
    rows = [ClassRow("multi_cell_hotspot", 30, 10, 20, 5)]
    mon = ClassRow("warm_cell_monitor", 400, 100, 300, 2, is_monitor=True)
    c = Census(rows=rows, monitor=mon, review_only=[], precision=[], overall=None,
               method="m", qualifiers=["q one", "q two"], version_stamp="stamp")
    html = _html(entries=[_entry(1)], census=c)
    summary = html[html.index('id="summary"'):html.index('id="definitions"')]
    total_row = re.search(r'<tr class="total">(.*?)</tr>', summary, re.S).group(1)
    assert ">30<" in total_row and "10–20" in total_row and ">5<" in total_row
    assert "400" not in total_row
    aside = re.search(r'<tr class="aside">(.*?)</tr>', summary, re.S).group(1)
    assert "400" in aside and "not counted above" in aside


def test_the_monitor_row_is_an_aside_on_the_counts_page_too():
    from tnv.census import Census, ClassRow
    c = Census(rows=[ClassRow("multi_cell_hotspot", 30, 10, 20, 5)],
               monitor=ClassRow("warm_cell_monitor", 400, 100, 300, 2, is_monitor=True),
               review_only=[], precision=[], overall=None, method="m",
               qualifiers=["q"], version_stamp="s")
    html = _html(entries=[_entry(1)], census=c)
    for a, b in (('id="summary"', 'id="definitions"'), ('id="counts"', 'id="classes"')):
        page = html[html.index(a):html.index(b)]
        # EVERY row, classed or not: a monitor row leaking into the tier rows
        # renders as a plain <tr>, which a class-only regex would skip.
        rows = re.findall(r'<tr(?: class="([a-z]+)")?>(.*?)</tr>', page, re.S)
        assert [cls for cls, body in rows if "400" in body] == ["aside"], a


def test_a_statable_census_renders_the_estimate_the_interval_and_the_dagger():
    from tnv.census import Census, ClassRow, PrecisionRow
    ov = PrecisionRow("", 36, 257, 7, 0.123, 0.090, 0.165, statable=True)
    rows = [ClassRow("single_cell_hotspot", 4304, 848, 2727, 132, 72, 440, "class rate"),
            ClassRow("multi_cell_hotspot", 586, 386, 398, 25, 35, 66, "overall rate")]
    c = Census(rows=rows, monitor=None, review_only=[],
               precision=[PrecisionRow("single_cell_hotspot", 32, 240, 0, 0.118, 0.084, 0.162, True)],
               overall=ov, method="m", qualifiers=["q"], version_stamp="s",
               total_locations_high=3125, total_confirmed=157)
    html = _html(entries=[_entry(1)], census=c)
    counts = html[html.index('id="counts"'):html.index('id="classes"')]
    assert "Precision of the detector output" in counts and "9.0–16.5 %" in counts
    assert re.search(r"35–66<sup>&dagger;</sup>", counts)          # overall-rate row is marked
    assert "107–506" in html                                          # the total is the SUM of the rows
    assert "1,234–3,125" in html
    assert "From the random-sample precision below" in html
    # the list cap is stated with the confirmed total
    assert "highest-ranked of the 157 inspector-confirmed locations" in html


def test_an_issue_line_and_contact_print_when_configured():
    cfg = _site_cfg()
    cfg["report"] = {"issue": 2, "supersedes": "2026-09-07"}
    cfg["customer"]["support_contact"] = "reports@example.com"
    entries = [_entry(1)]
    terms = default_terms(cfg, flight_date="2026-08-11", issued="2026-09-16", doc_id="x")
    ctx = build_context(entries=entries, census=census_from_entries(entries), site_cfg=cfg,
                        site_dir=Path("C:/nowhere/block-t"), not_looked_for=["Soiling"],
                        present_but_not_screened=[], reviewed_count=1, provenance={},
                        terms=terms, detections={}, generated_on="2026-09-16")
    html = build_document_env(REPO).get_template("screening_report.html.j2").render(**ctx)
    assert "Issue 2 — supersedes the report issued 2026-09-07" in html
    assert "reports@example.com" in html


def test_a_review_only_class_prints_as_found_by_review_only():
    from tnv.census import Census, ClassRow, ReviewOnlyRow
    c = Census(rows=[ClassRow("multi_cell_hotspot", 3, 1, 1, 1)], monitor=None,
               review_only=[ReviewOnlyRow("bypass_diode", 7)], precision=[],
               overall=None, method="m", qualifiers=["q"], version_stamp="s")
    html = _html(entries=[_entry(1), _entry(2, "bypass_diode", 9.0)], census=c)
    assert "found by review only" in html
    assert "0 detected by the model" in html
    # ...and the class still gets its definition card, from the list
    assert "Bypass diode active (substring)" in html


def test_a_finding_renders_with_display_name_tier_and_crops(doc):
    assert "Multi-cell hotspot" in doc and "Single-cell hotspot" in doc
    f1 = doc[doc.index('id="f1"'):doc.index('id="f2"')]
    assert "Remediation Recommended" in f1
    assert 'images/det-1_thermal.png' in f1 and 'images/det-1_rgb.png' in f1
    assert "11.6" in f1


def test_a_below_floor_finding_is_flagged_confirm_on_site():
    html = _html(entries=[_entry(1, "multi_cell_hotspot", 7.8, class_source="inspector")])
    assert "Confirm on site" in html
    assert "below the 10 K" in html


def test_a_below_floor_finding_s_action_in_the_pdf_reads_verify_on_site_first():
    """The PDF is the surface the change was made for: the context's action
    and the class card's note, not only the markdown and the XLSX."""
    import html as html_mod

    entries = [_entry(1, "multi_cell_hotspot", 7.8, class_source="inspector"),
               _entry(2, "single_cell_hotspot", 21.0)]
    cfg = _site_cfg()
    terms = default_terms(cfg, flight_date="2026-08-11", issued="2026-09-16", doc_id="block-t-screening")
    ctx = build_context(entries=entries, census=census_from_entries(entries), site_cfg=cfg,
                        site_dir=Path("C:/nowhere/block-t"), not_looked_for=["Soiling"],
                        present_but_not_screened=[], reviewed_count=10,
                        provenance={"Detector": "hotspot_unet-0.4.0-candidate"},
                        terms=terms, detections={}, generated_on="2026-09-16")
    actions = {f["rank"]: f["action"] for f in ctx["findings"]}
    assert actions[1] == "Verify on site; if confirmed: replace module within next O&M window"
    assert actions[2] == "Replace module within next O&M window"
    notes = {c["slug"]: c["below_floor_note"] for c in ctx["cards"]}
    assert notes["multi_cell_hotspot"].endswith("their action reads 'Verify on site' first.")
    assert notes["single_cell_hotspot"] == ""
    rendered = html_mod.unescape(
        build_document_env(REPO).get_template("screening_report.html.j2").render(**ctx))
    assert 'class="f-action">Verify on site; if confirmed: replace module' in rendered


def test_no_dollar_sign_reaches_the_document(doc):
    assert "$" not in doc and "USD" not in doc


def test_range_formatting():
    assert _range(10, 20) == "10–20"
    with pytest.raises(ValueError):
        _range(20, 10)                       # an inverted pair is refused, not sorted
    assert _range(5, 5) == "5"
    assert _range(None, 3) == "—"
    assert _range(7, None) == "7 (at 2 m)"
    assert _range(1234, 5678) == "1,234–5,678"


def test_the_environment_escapes_operator_strings():
    html = _html(entries=[_entry(1, recommended_action='<script>alert(1)</script>')])
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_the_running_header_is_css_escaped_not_html_escaped():
    """Entities are not decoded inside <style>: the site name must reach the
    CSS string literal with quotes backslash-escaped and `<` CSS-escaped."""
    html = _html(site_name='Block 7 "North" & O\'Brien <x>')
    head = html[:html.index("</style>")]
    assert 'Block 7 \\"North\\" & O\'Brien \\3c x>' in head
    assert "&#34;" not in head and "&amp;" not in head


def test_the_as_built_sentence_follows_the_site_not_the_listed_findings():
    """Block 072 has fifteen as-built circuits and, before adjudication, zero
    confirmed findings. The locating text must say the schedule IS on file
    whenever the site has zones, even when no listed entry carries an address."""
    entries = [_entry(1)]                                  # no asset_address
    cfg = _site_cfg()
    terms = default_terms(cfg, flight_date="2026-08-11", issued="2026-09-16", doc_id="x")
    common = dict(entries=entries, census=census_from_entries(entries), site_cfg=cfg,
                  site_dir=Path("C:/nowhere/block-t"), not_looked_for=["Soiling"],
                  present_but_not_screened=[], reviewed_count=1, provenance={},
                  terms=terms, detections={}, generated_on="2026-09-16")
    with_zones = build_context(has_zones=True, **common)
    without = build_context(has_zones=False, **common)
    joined = lambda ctx: " ".join(ctx["location"]["paragraphs"])
    assert "as-built DC schedule is on file, a finding also names its circuit" in joined(with_zones)
    assert "No as-built DC schedule is on file" not in joined(with_zones)
    assert "No as-built DC schedule is on file" in joined(without)
    assert "location" in with_zones["active_sections"]
    assert "location" not in without["active_sections"]


def test_a_stale_cover_is_removed_when_no_frames_are_readable(tmp_path):
    from tnv.screening_document import COVER_IMAGE_NAME, _stage_assets
    bundle = tmp_path / "bundle"; bundle.mkdir()
    (bundle / COVER_IMAGE_NAME).write_bytes(b"old aerial")
    cfg = {"customer": {}, "detect": {"rjpeg_frame": {"frames_dir": "Z:/not/here"}}}
    brand, cust, cover = _stage_assets(bundle, cfg, tmp_path)
    assert cover == ""
    assert not (bundle / COVER_IMAGE_NAME).exists()
