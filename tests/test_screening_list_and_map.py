"""The full confirmed list and the marker map: what they carry, what they
never carry, and that the document renders them from the same gated entries.
"""
import re
from pathlib import Path

import pytest

from tnv.screening import ScreeningEntry
from tnv.screening_list import COLUMNS, XLSX_NAME, list_rows, write_xlsx
from tnv.screening_map import Marker, markers_from_entries, render_marker_map
from tnv.screening_tiers import load_class_cards

REPO = Path(__file__).resolve().parents[1]


def _entry(rank, cls="multi_cell_hotspot", dt=11.6, lat=32.12, lon=-102.53, **kw):
    base = dict(rank=rank, detection_id=f"det-{rank}",
                model_version="hotspot_unet-0.4.0-candidate", verdict_class=cls,
                delta_t_c=dt, lat=lat, lon=lon, address=None,
                recommended_action="Replace module within next O&M window",
                thermal_thumbnail=f"det-{rank}_thermal.png",
                rgb_thumbnail=f"det-{rank}_rgb.png", module_id=f"f{rank}:r0m0",
                class_source="model")
    base.update(kw)
    return ScreeningEntry(**base)


# ------------------------------------------------------------------ the list

def test_rows_carry_the_inspectors_class_tier_temperatures_and_the_floor_flag():
    cards = load_class_cards()
    dets = {"det-1": {"module_id": "f1:r0m0", "peak_temp_c": 63.44, "baseline_temp_c": 51.9},
            # rank 2's id does not match (re-detect); it joins by module_id
            "x": {"module_id": "f2:r0m0", "peak_temp_c": 70.0, "baseline_temp_c": 60.0}}
    rows = list_rows([_entry(1), _entry(2, "single_cell_hotspot", 7.8, class_source="inspector",
                                       asset_address="12A072 / LBD06")],
                     cards=cards, detections=dets)
    assert [r.rank for r in rows] == [1, 2]
    assert rows[0].class_name == "Multi-cell hotspot" and rows[0].tier_index == 1
    assert (rows[0].peak_c, rows[0].base_c, rows[0].delta_t_k) == (63.4, 51.9, 11.6)
    assert rows[0].below_floor is False
    assert rows[1].below_floor is True                 # 7.8 K under the 20 K floor
    assert rows[1].circuit == "12A072 / LBD06"
    assert (rows[1].peak_c, rows[1].base_c) == (70.0, 60.0)


def test_the_workbook_has_the_columns_the_rows_and_the_note(tmp_path):
    from openpyxl import load_workbook
    cards = load_class_cards()
    rows = list_rows([_entry(1), _entry(2)], cards=cards, detections={})
    out = write_xlsx(rows, tmp_path / XLSX_NAME, site_name="Block T",
                     flight_date="2026-08-11", note="Not a census.")
    wb = load_workbook(out)
    ws = wb["Confirmed locations"]
    assert [c.value for c in ws[1]] == list(COLUMNS)
    assert ws.max_row == 3
    assert ws["A2"].value == 1 and ws["B2"].value == "Multi-cell hotspot"
    about = wb["About this list"]
    text = " ".join(str(c.value) for row in about.iter_rows() for c in row if c.value)
    assert "Not a census." in text and "No energy or revenue figure" in text


def test_no_money_column_exists():
    for c in COLUMNS:
        assert not re.search(r"usd|\$|kw|loss|revenue", c, re.I), c


# ------------------------------------------------------------------- the map

def test_markers_come_from_entries_with_a_coordinate_in_rank_order():
    cards = load_class_cards()
    ms = markers_from_entries(
        [_entry(2), _entry(1, lat=None, lon=None), _entry(3, "warm_cell_monitor")],
        tier_index_of=lambda s: cards[s].tier.index, name_of=lambda s: cards[s].display_name)
    assert [m.rank for m in ms] == [2, 3]
    assert ms[0].tier == 1 and ms[1].tier == 3


def test_the_svg_draws_a_disc_and_a_numbered_dot_per_marker_and_a_scale_bar():
    ms = [Marker(1, 32.1200, -102.5300, 1, "Multi-cell hotspot"),
          Marker(2, 32.1204, -102.5296, 2, "Single-cell hotspot")]
    svg = render_marker_map(ms, disc_m=15.0)
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert svg.count("<circle") == 4                     # disc + dot per marker
    assert ">1</text>" in svg and ">2</text>" in svg
    assert "#8a2a1b" in svg and "#8a5300" in svg          # tier colours
    assert re.search(r">\d+ m</text>", svg)               # the scale bar label
    assert ">N</text>" in svg


def test_the_disc_radius_is_the_stated_uncertainty_in_metres():
    ms = [Marker(1, 32.1200, -102.5300, 1, "x"), Marker(2, 32.1200, -102.5290, 1, "y")]
    svg = render_marker_map(ms, disc_m=15.0, width_px=1000)
    # two markers ~94 m apart east–west; the frame is that span plus 2x padding,
    # and the disc radius scales with it
    r = float(re.search(r'r="([\d.]+)" fill="#8a2a1b" fill-opacity', svg).group(1))
    bar = re.search(r'x1="([\d.]+)" y1="[\d.]+" x2="([\d.]+)" y2="[\d.]+" stroke="#16191d" stroke-width="2"', svg)
    bar_px = float(bar.group(2)) - float(bar.group(1))
    bar_m = float(re.search(r">(\d+) m</text>", svg).group(1))
    assert r == pytest.approx(15.0 * bar_px / bar_m, rel=0.02)


def test_zones_are_drawn_as_named_rectangles():
    from tnv.lbd_zones import LbdZone
    z = LbdZone(name="12A072_LBD06", strings=21, modules=588, trackers=7, landing=17,
                trench="T2", lat_c=32.1142, lon_c=-102.5564, lat_south=32.1138,
                lat_north=32.1147, lon_west=-102.5566, lon_east=-102.5562)
    svg = render_marker_map([Marker(1, 32.1142, -102.5564, 1, "x")], [z])
    assert "12A072_LBD06" in svg
    assert 'stroke="#0e3b46"' in svg


def test_nothing_to_draw_returns_empty():
    assert render_marker_map([], []) == ""


def test_operator_text_in_a_zone_name_is_escaped():
    from tnv.lbd_zones import LbdZone
    z = LbdZone(name='<script>"x"', strings=1, modules=1, trackers=1, landing=1, trench="t",
                lat_c=32.1, lon_c=-102.5, lat_south=32.0999, lat_north=32.1001,
                lon_west=-102.5001, lon_east=-102.4999)
    svg = render_marker_map([], [z])
    assert "<script>" not in svg and "&lt;script&gt;" in svg


# ------------------------------------------------- the document carries them

def test_the_document_lists_every_row_and_marks_the_map_section_active():
    from tnv.census import census_from_entries
    from tnv.screening_document import build_context, build_document_env, default_terms
    cards = load_class_cards()
    entries = [_entry(1), _entry(2, "single_cell_hotspot", 21.0)]
    rows = list_rows(entries + [_entry(3)], cards=cards, detections={})
    cfg = {"site": {"name": "Block T", "short_id": "block-t"}, "customer": {"name": "Acme Solar"},
           "flight": {"date": "2026-08-11"}}
    terms = default_terms(cfg, flight_date="2026-08-11", issued="2026-09-16", doc_id="x")
    svg = render_marker_map(markers_from_entries(entries, lambda s: cards[s].tier.index,
                                                 lambda s: cards[s].display_name))
    ctx = build_context(entries=entries, census=census_from_entries(entries), site_cfg=cfg,
                        site_dir=Path("C:/nowhere/block-t"), not_looked_for=["Soiling"],
                        present_but_not_screened=[], reviewed_count=3, provenance={},
                        terms=terms, detections={}, generated_on="2026-09-16",
                        list_rows=rows, map_pages=[{"svg": svg, "caption": "cap"}])
    html = build_document_env(REPO).get_template("screening_report.html.j2").render(**ctx)
    assert 'id="location"' in html and "<svg" in html and "cap" in html
    assert "[[tnv:location]]" in html
    lst = html[html.index('id="list"'):html.index('id="provenance"')]
    assert lst.count("<tr>") == 3 + 1                      # three rows + the header row
    assert "3 rows" in lst and "The first 2 are shown with their crops" in lst
    assert "&lt;svg" not in html                            # the SVG is inlined, not escaped
