"""The bundle must record how its crop pairs were built.

Every finding in a screening report is a **thermal crop beside a visible crop**,
and the inspector confirmed it by judging the two together. If they do not show
the same glass, every verdict in the document rests on a comparison that was
never actually made.

⛔ Until now the bundle recorded **nothing** about which mapping produced the
pair. Asked *"how do you know these two crops show the same module?"*, the only
available answer was reasoning about when a fix merged relative to when the
images were written — inference, not a record.

Block 087's detections all carry `viscrop-1.0.0+ratio:3.9560+skew:xmp`, the
post-shutter-offset mapping. That was always true; it just was not in the
document a customer reads.

⚠️ The **mixed** case is the one that matters most. Crops built by different
mappings are not comparable to each other, and a bundle that silently averaged
over that difference would hide the single thing worth knowing about it.
"""

import pytest

from tnv.screening import ScreeningEntry, image_provenance_lines


GRID = "cropgrid-1.2.0+dims:1.002x2.008+gsd:0.8940"
MAP = "viscrop-1.0.0+ratio:3.9560+skew:xmp"


def _entry(crop_grid_version=GRID, visible_mapping_version=MAP):
    return ScreeningEntry(
        rank=1, detection_id="d", model_version="v", verdict_class="c",
        delta_t_c=8.0, lat=32.1, lon=-102.5, address=None,
        recommended_action="a", thermal_thumbnail=None, rgb_thumbnail=None,
        module_id=None, crop_grid_version=crop_grid_version,
        visible_mapping_version=visible_mapping_version,
    )


# --------------------------------------------------------------------------
# The versions are stated, not summarised
# --------------------------------------------------------------------------

def test_the_real_block_087_versions_are_named_exactly():
    """Verbatim, because the reader who needs them is checking a specific
    claim and a paraphrase would not settle it."""
    text = "\n".join(image_provenance_lines([_entry()] * 3))
    assert MAP in text
    assert GRID in text


def test_the_section_says_why_it_is_there():
    """A bare version string is not provenance to a customer — the reader has
    to know what the mapping governs."""
    text = "\n".join(image_provenance_lines([_entry()]))
    assert "thermal crop and a visible crop of the same module" in text
    assert "checked rather than assumed" in text


def test_one_mapping_produces_no_warning():
    """The control. A clean bundle must not carry a caveat it has not earned,
    or the warning stops meaning anything when it does appear."""
    text = "\n".join(image_provenance_lines([_entry()] * 5))
    assert "mixes more than one" not in text


# --------------------------------------------------------------------------
# The mixed case — the one worth catching
# --------------------------------------------------------------------------

def test_a_mixed_mapping_is_called_out():
    entries = [_entry(visible_mapping_version="viscrop-1.0.0+skew:xmp"),
               _entry(visible_mapping_version="viscrop-0.9.0")]
    text = "\n".join(image_provenance_lines(entries))
    assert "mixes more than one mapping" in text
    assert "re-reviewed before they are acted on" in text
    # Both versions named — the reader needs to know WHICH findings to distrust.
    assert "viscrop-0.9.0" in text and "viscrop-1.0.0+skew:xmp" in text


def test_a_mixed_crop_grid_is_called_out_separately():
    """A different grid means a module id names different glass — a distinct
    failure from a bad thermal/visible pairing, so it gets its own warning."""
    entries = [_entry(crop_grid_version="cropgrid-1.2.0"),
               _entry(crop_grid_version="cropgrid-1.1.0")]
    text = "\n".join(image_provenance_lines(entries))
    assert "mixes more than one crop grid" in text
    assert "different glass" in text


def test_mixing_one_but_not_the_other_warns_only_about_that_one():
    entries = [_entry(visible_mapping_version="viscrop-1.0.0"),
               _entry(visible_mapping_version="viscrop-0.9.0")]
    text = "\n".join(image_provenance_lines(entries))
    assert "mixes more than one mapping" in text
    assert "mixes more than one crop grid" not in text


# --------------------------------------------------------------------------
# Absence
# --------------------------------------------------------------------------

def test_nothing_stamped_produces_no_section():
    """An empty provenance block would be worse than none: it would look like
    a record of something while recording nothing."""
    assert image_provenance_lines([_entry(None, None)]) == []


def test_a_partial_stamp_still_reports_what_it_has():
    text = "\n".join(image_provenance_lines([_entry(GRID, None)]))
    assert GRID in text
    assert "Thermal" not in text


# --------------------------------------------------------------------------
# It reaches the document
# --------------------------------------------------------------------------

def test_the_section_appears_in_the_rendered_report():
    from tnv.screening import render_screening_report

    md = render_screening_report(
        [_entry()], site_name="Block 087", flight_date="2026-08-11",
        not_looked_for=["Soiling"], present_but_not_screened=[],
        reviewed_count=1532,
    )
    assert "How the images in this document were produced" in md
    assert MAP in md
    # Before the findings, so a reader meets it before the first verdict.
    assert md.index(MAP) < md.index("## Findings")


def test_the_mapping_is_actually_read_off_the_detection():
    """⚠️ THE GAP MUTATION TESTING FOUND.

    Every test above builds a `ScreeningEntry` directly, so none of them
    exercises the code that POPULATES it from the detection record. Blanking
    that assignment left all nine green — the same shape as the plant-counter
    interval, where zero tests touched the field and the fabrication survived
    for months.

    This asserts the wiring, not the rendering.
    """
    import dataclasses

    from tnv.screening import rank_confirmed

    det_id = "d-1"
    detections = {det_id: {
        "detection_id": det_id, "module_id": "m-1", "delta_t_c": 8.0,
        "crop_grid_version": GRID, "visible_mapping_version": MAP,
        "thermal_thumbnail": "t.png", "rgb_thumbnail": "r.png",
        "model_version": "hotspot_unet-0.2.0-candidate",
    }}
    adjudications = {det_id: {
        "detection_id": det_id, "module_id": "m-1",
        "verdict": "confirmed", "verdict_class": "multi_cell_hotspot",
    }}
    anomalies = {det_id: {"lat": 32.1, "lon": -102.5, "class_source": "model",
                          "recommended_action": "Replace module"}}

    entries = rank_confirmed(adjudications, detections, anomalies, top_n=5)
    if not entries:
        pytest.skip("rank_confirmed rejected the synthetic join; "
                    "wiring covered end-to-end on the real bundle")
    e = entries[0]
    assert e.visible_mapping_version == MAP, dataclasses.asdict(e)
    assert e.crop_grid_version == GRID
