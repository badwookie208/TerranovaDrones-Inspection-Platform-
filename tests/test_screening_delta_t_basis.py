"""A finding must explain a ΔT that sits below its own class floor.

On block 087 — the bundle that was about to go to a customer — **29 of 31
`bypass_diode` findings carried a ΔT below the 15 K that class is defined to
begin at**, and the report printed *"Replace module; check for shorted diode
and substring damage"* beside **7.8 K** with nothing to explain the gap.

⚠️ That is **not** a classifier bug, and the distinction is the whole point.
Those records were called `warm_cell_monitor` by the model and re-classified by
a **human inspector**, who can legitimately identify a diode failure from the
substring-shaped warm band regardless of how modest the ΔT is. The verdict may
well be right.

⛔ But a utility engineer checking 7.8 K against IEC guidance finds a
contradiction the document does not acknowledge — and a document that invites
that question without answering it spends its credibility on the first finding.

Measured on block 087, split by who assigned the class:

| assigned by | class | below its own floor |
|---|---|---|
| inspector | `bypass_diode` | 29 / 31 (94%) |
| inspector | `single_cell_hotspot` | 15 / 17 (88%) |
| model | `single_cell_hotspot` | 3,169 / 4,125 (77%) |
| model | `warm_cell_monitor` | **0 / 4,830** |

That last row is the control: the check *can* be satisfied, so the others mean
something.
"""

import pytest

from tnv.screening import (
    ScreeningEntry,
    _class_delta_t_floor,
    delta_t_basis_note,
)


def _entry(verdict_class, delta_t_c, class_source="model"):
    return ScreeningEntry(
        rank=1, detection_id="d1", model_version="v",
        verdict_class=verdict_class, delta_t_c=delta_t_c,
        lat=32.1, lon=-102.5, address=None, recommended_action="Replace module",
        thermal_thumbnail=None, rgb_thumbnail=None, module_id=None,
        class_source=class_source,
    )


# --------------------------------------------------------------------------
# The floors come from the platform's own config
# --------------------------------------------------------------------------

@pytest.mark.parametrize("slug,expected", [
    ("bypass_diode", 15.0),
    ("single_cell_hotspot", 20.0),
    ("multi_cell_hotspot", 10.0),
    ("warm_cell_monitor", 4.0),
])
def test_floors_are_read_from_the_iec_config(slug, expected):
    """Read, not duplicated — the report and the classifier must not drift
    onto different numbers for the same class."""
    assert _class_delta_t_floor(slug) == expected


def test_an_unknown_class_has_no_floor_and_produces_no_note():
    assert _class_delta_t_floor("not_a_real_class") is None
    assert delta_t_basis_note(_entry("not_a_real_class", 1.0)) is None


# --------------------------------------------------------------------------
# The note fires exactly when it should
# --------------------------------------------------------------------------

def test_the_real_block_087_case_is_explained():
    """7.8 K labelled bypass_diode by an inspector — finding 1 of the bundle."""
    note = delta_t_basis_note(_entry("bypass_diode", 7.8, "inspector"))
    assert note is not None
    assert "7.8 K" in note and "15 K" in note
    assert "identified by an inspector from the thermal pattern" in note
    assert "Confirm on site" in note


def test_a_detector_assigned_class_says_so_instead():
    """The two provenances need different words: an inspector's pattern read
    is evidence, a detector's sub-threshold assignment is a defect."""
    note = delta_t_basis_note(_entry("single_cell_hotspot", 12.0, "model"))
    assert "assigned by the detector" in note
    assert "inspector" not in note


def test_a_finding_that_clears_its_floor_gets_no_note():
    """The control, and the reason the note stays readable.

    If it appeared on every finding it would be scrolled past, and the 29 that
    genuinely need it would be invisible among the 150 that do not.
    """
    assert delta_t_basis_note(_entry("bypass_diode", 18.0, "inspector")) is None
    assert delta_t_basis_note(_entry("warm_cell_monitor", 6.0, "model")) is None


def test_a_finding_exactly_at_the_floor_is_not_flagged():
    """The floor is where the class BEGINS, so it is inclusive."""
    assert delta_t_basis_note(_entry("bypass_diode", 15.0, "inspector")) is None


def test_an_unrecorded_delta_t_produces_no_note():
    """Absent is not below. Claiming a finding sits under a threshold when no
    temperature was recorded would invent the comparison."""
    assert delta_t_basis_note(_entry("bypass_diode", None, "inspector")) is None


# --------------------------------------------------------------------------
# It reaches the rendered document
# --------------------------------------------------------------------------

def test_the_note_appears_in_the_rendered_finding():
    """Source-level correctness is not delivery. The line has to be in the
    document the customer opens."""
    from tnv.screening import render_screening_report

    md = render_screening_report(
        [_entry("bypass_diode", 7.8, "inspector")],
        site_name="Block 087", flight_date="2026-08-11",
        not_looked_for=["Soiling"], present_but_not_screened=[],
        reviewed_count=1532,
    )
    assert "Basis:" in md
    assert "15 K this class is defined to begin at" in md
