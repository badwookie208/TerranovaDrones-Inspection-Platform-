"""A below-floor finding's action is a verification, not a work order.

Issue 1 printed "Replace module; check for shorted diode and substring damage"
on 74 of its 150 findings whose ΔT sat below the floor their class is defined
from; Issue 2 on 145 of 291. The basis line explained the gap; the action
still read as a work order, and a technician reads the action. Platform
review 2026-10-19, item 5; owner's wording 2026-10-21.
"""
from __future__ import annotations

from tnv.screening import ScreeningEntry, suggested_action, render_screening_report

DIODE_ACTION = "Replace module; check for shorted diode and substring damage"


def _entry(verdict_class, delta_t_c, class_source="inspector", action=DIODE_ACTION, rank=1):
    return ScreeningEntry(
        rank=rank, detection_id=f"d{rank}", model_version="v", verdict_class=verdict_class,
        delta_t_c=delta_t_c, lat=31.9, lon=-102.0, address=None, recommended_action=action,
        thermal_thumbnail=None, rgb_thumbnail=None, module_id=None, class_source=class_source,
    )


def test_the_real_block_087_case_reads_verify_on_site_first():
    e = _entry("bypass_diode", 7.8)                   # floor 15 K
    assert suggested_action(e) == (
        "Verify on site; if confirmed: replace module; check for shorted diode and substring damage")


def test_a_finding_that_clears_its_floor_keeps_the_class_action_unchanged():
    assert suggested_action(_entry("bypass_diode", 18.0)) == DIODE_ACTION
    assert suggested_action(_entry("bypass_diode", 15.0)) == DIODE_ACTION   # exactly at the floor


def test_every_class_not_only_the_ones_that_say_replace():
    e = _entry("single_cell_hotspot", 5.0, action="Schedule module replacement; possible cell crack")
    assert suggested_action(e).startswith("Verify on site; if confirmed: schedule module replacement")


def test_a_detector_assigned_below_floor_class_is_verified_too():
    assert suggested_action(_entry("bypass_diode", 7.8, class_source="model")).startswith("Verify on site")


def test_no_action_and_no_floor_fall_through_as_before():
    assert suggested_action(_entry("bypass_diode", 7.8, action=None)) == "Verify on site; if confirmed: inspect"
    assert suggested_action(_entry("no_such_class", 1.0)) == DIODE_ACTION
    assert suggested_action(_entry("bypass_diode", None)) == DIODE_ACTION


def test_the_text_report_the_pdf_context_and_the_xlsx_rows_all_say_it():
    from tnv.screening_list import list_rows

    entries = [_entry("bypass_diode", 7.8, rank=1), _entry("bypass_diode", 18.0, rank=2)]
    md = render_screening_report(entries, site_name="Block 087", flight_date="2026-08-11",
                                 not_looked_for=["Soiling"], present_but_not_screened=[],
                                 reviewed_count=1532)
    assert "* Suggested action: Verify on site; if confirmed: replace module;" in md
    assert md.count("* Suggested action: Replace module;") == 1          # the one above the floor
    rows = list_rows(entries, cards={}, detections={})
    assert [r.action.startswith("Verify on site") for r in rows] == [True, False]
    assert [r.below_floor for r in rows] == [True, False]
