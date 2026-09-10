"""`bypass_diode` is a SHAPE, and the criterion now lives with the class.

A conducting bypass diode takes out one **substring**, so its thermal signature
is a band across about a third of the module — 0.67 m on this geometry — or two
thirds when two diodes conduct. It is not a spot, however hot. That test
existed only in an expert's head; the class carried a temperature range and
nothing about extent.

⭐ MEASURED 2026-09-10 ACROSS EVERY SITE:

| | |
|---|---|
| findings ever labelled `bypass_diode` | 31 |
| ...assigned by an **inspector** | **31 — the model has never emitted this class** |
| median localised extent | **0.33 m**, against the 0.67 m one substring needs |
| reaching one substring | **29%** (`multi_cell_hotspot` reaches it **77%**) |
| below the class's own 15 K floor | **29 of 31** |

On extent alone the two labels look close to inverted — and `bypass_diode`
carries derate **0.333** against multi-cell's 0.1 and single-cell's 0.05, so
calling a spot a diode overstates the money by 3.3x to 6.7x.

⛔ NOTHING GATES ON THIS. The extent measures the WINNING CONNECTED COMPONENT,
not the whole warm region: if a diode warms a substring and the head localises
only the hottest cell inside it, a real diode fault reads small. So the number
INFORMS the reviewer's call and must never make it.

🔑 The criterion is read from `config/iec_thresholds.toml` everywhere it is
shown. It lives with the class that carries the derate — a second copy in a UI
is how the reviewer and the pricing come to disagree.
"""

import pathlib
import tomllib

import pytest

from tnv.screening import defect_extent_m

_CFG = pathlib.Path("config/iec_thresholds.toml")


def _classes() -> dict:
    return tomllib.loads(_CFG.read_text(encoding="utf-8"))["anomaly_classes"]


# --------------------------------------------------------------------------
# The criterion is written down, with the class that carries the derate
# --------------------------------------------------------------------------

def test_bypass_diode_states_its_shape():
    c = _classes()["bypass_diode"]
    assert c["signature"], "the class that costs the most says nothing about shape"
    assert "substring" in c["signature"].lower()


def test_it_states_the_extent_as_a_number():
    """⛔ Prose alone cannot be checked against a finding. The number is what
    lets the review UI print "extent 0.21 m (1/3 = 0.67 m)" beside a crop."""
    c = _classes()["bypass_diode"]
    assert c["signature_m"] == pytest.approx(0.67, abs=0.02)


def test_the_neighbouring_classes_point_back_at_it():
    """The decision is always between two classes, so both sides have to say
    where the boundary is — a criterion on only one of them is half a rule."""
    cs = _classes()
    assert "substring" in cs["multi_cell_hotspot"]["signature"].lower()
    assert "multi_cell_hotspot" in cs["single_cell_hotspot"]["signature"]


def test_the_derate_gap_that_makes_this_matter_is_unchanged():
    """⛔ THE CONTROL. The criterion is worth writing down because the classes
    are priced 3.3x and 6.7x apart. If those converge, this reasoning weakens
    and should be revisited rather than silently kept."""
    cs = _classes()
    assert cs["bypass_diode"]["production_derate"] == pytest.approx(0.333)
    assert cs["multi_cell_hotspot"]["production_derate"] == pytest.approx(0.1)
    assert cs["single_cell_hotspot"]["production_derate"] == pytest.approx(0.05)


# --------------------------------------------------------------------------
# The measurement a reviewer applies it to
# --------------------------------------------------------------------------

def test_the_extent_is_in_metres():
    """Comparable to the 0.67 m a substring spans, with no crop-fraction
    arithmetic for the reader to do."""
    from ml.inference.solar.thermal.module_crops import crop_gsd_m_per_px

    gsd = crop_gsd_m_per_px((256, 256))
    got = defect_extent_m({"defect_bbox_crop_px": [0, 0, 100, 40]})
    assert got == pytest.approx(100 * gsd, abs=1e-3)


def test_the_longest_side_is_what_counts():
    """A substring band is long in one axis. Measuring area or the short side
    would call a thin full-width band a small defect."""
    tall = defect_extent_m({"defect_bbox_crop_px": [0, 0, 10, 120]})
    wide = defect_extent_m({"defect_bbox_crop_px": [0, 0, 120, 10]})
    assert tall == wide


def test_an_unmeasured_defect_reports_nothing():
    """⛔ Not 0.0. A finding with no bbox has an UNKNOWN extent, and zero would
    read as "measured, and tiny" — an argument against a diode call that
    nobody made."""
    assert defect_extent_m({}) is None
    assert defect_extent_m({"defect_bbox_crop_px": None}) is None
    assert defect_extent_m({"defect_bbox_crop_px": [1, 2]}) is None


def test_a_one_substring_defect_clears_the_bar():
    """The positive control: a band 0.67 m long must measure as one."""
    from ml.inference.solar.thermal.module_crops import crop_gsd_m_per_px

    px = int(0.67 / crop_gsd_m_per_px((256, 256)))
    got = defect_extent_m({"defect_bbox_crop_px": [0, 0, px, 20]})
    assert got >= 0.66


# --------------------------------------------------------------------------
# Where a reviewer sees it
# --------------------------------------------------------------------------

def test_the_review_page_prints_the_extent_and_the_bar(tmp_path):
    from tnv.contested_review_page import write_contested_review_page

    groups = [{
        "key": "trk:X:r0m0", "module_id": "f0:r0m0",
        "classes": ["bypass_diode", "multi_cell_hotspot"],
        "observations": [
            {"verdict_class": "bypass_diode", "delta_t_c": 18.2,
             "source_frame_name": "F0.JPG", "defect_extent_m": 0.21,
             "thermal_thumbnail": None, "rgb_thumbnail": None},
        ],
    }]
    body = write_contested_review_page(tmp_path, groups).read_text(
        encoding="utf-8")
    assert "extent 0.21 m" in body
    assert "1/3 = 0.67 m" in body, (
        "the measurement is shown with nothing to compare it against")


def test_the_review_page_prints_the_criterion_for_both_classes(tmp_path):
    from tnv.contested_review_page import write_contested_review_page

    groups = [{
        "key": "trk:X:r0m0", "module_id": "f0:r0m0",
        "classes": ["bypass_diode", "multi_cell_hotspot"],
        "observations": [
            {"verdict_class": "bypass_diode", "delta_t_c": 18.2,
             "source_frame_name": "F0.JPG",
             "thermal_thumbnail": None, "rgb_thumbnail": None},
        ],
    }]
    body = write_contested_review_page(tmp_path, groups).read_text(
        encoding="utf-8")
    assert "A BAND across" in body
    assert "Several adjacent cells" in body


def test_an_unmeasured_view_says_so_rather_than_guessing(tmp_path):
    from tnv.contested_review_page import write_contested_review_page

    groups = [{
        "key": "trk:X:r0m0", "module_id": "f0:r0m0",
        "classes": ["bypass_diode", "multi_cell_hotspot"],
        "observations": [
            {"verdict_class": "bypass_diode", "delta_t_c": 18.2,
             "source_frame_name": "F0.JPG", "defect_extent_m": None,
             "thermal_thumbnail": None, "rgb_thumbnail": None},
        ],
    }]
    body = write_contested_review_page(tmp_path, groups).read_text(
        encoding="utf-8")
    assert "extent n/a" in body


def test_the_operator_panel_shows_the_criterion_beside_the_picker():
    """🔴 The class is CHOSEN there. A criterion the reviewer has to go and
    look up is one they apply from memory, which is how the 31 were labelled."""
    import inspect

    from terranova_operator.screens.pipeline_panels import review_adjudication

    src = inspect.getsource(review_adjudication.ReviewAdjudicationPanel)
    assert "_signature_label" in src
    assert "_refresh_signature" in src


@pytest.mark.parametrize("module_name,fn", [
    ("tnv.contested_review_page", "_class_signatures"),
    ("terranova_operator.screens.pipeline_panels.review_adjudication",
     "_class_signature"),
])
def test_every_surface_reads_the_criterion_from_the_config(module_name, fn):
    """⛔ NEVER RESTATED IN A UI. The criterion lives with the class that
    carries the derate; a second copy is how the reviewer and the pricing come
    to disagree — the shape of #816 and #825."""
    import importlib
    import inspect

    mod = importlib.import_module(module_name)
    target = getattr(mod, fn, None) or getattr(
        mod.ReviewAdjudicationPanel, fn)
    src = inspect.getsource(target)
    assert "_load_class_config" in src
    assert "substring" not in src.lower(), (
        "the criterion text is hardcoded in a UI instead of read from config")


# --------------------------------------------------------------------------
# It informs, it does not decide
# --------------------------------------------------------------------------

def test_nothing_classifies_on_the_extent():
    """⛔ THE ONE THAT MATTERS. The extent measures the WINNING COMPONENT, not
    the whole warm region — a diode that warms a substring while the head
    localises its hottest cell reads small. Gating on it would silently
    re-price real diode faults down.
    """
    import inspect

    from tnv import classify

    assert "defect_extent_m" not in inspect.getsource(classify)


def test_the_class_config_still_drives_pricing_unchanged():
    """The criterion is documentation plus a review aid. No derate, no ΔT
    range and no severity moved with it."""
    c = _classes()["bypass_diode"]
    assert c["delta_t_c_min"] == 15.0
    assert c["delta_t_c_max"] == 30.0
    assert c["severity"] == "High"
