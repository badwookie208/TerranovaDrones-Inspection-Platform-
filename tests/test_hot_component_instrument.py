"""How many hot regions a module had — the number that was computed and dropped.

`_classify_module` runs the head over one crop, gets **one record per connected
component**, and keeps `max(dets, key=confidence)`. That is a deliberate
decision with a stated rationale — *"the module is the unit a technician
actually replaces"*, and without RTK sub-module geometry is precision the
platform does not have.

⛔ IT ALSO DESTROYED THE ONLY EVIDENCE THAT COULD EVER REVISIT IT. With at most
one detection per module, *"0 of 51,168 modules carry more than one detection"*
is a **forced** zero: a module with two genuinely separate faults reads
identically to a module with one, because the second was never written down.
The failure path produces the value that means "fine".

⭐ These two numbers are that evidence. They cost one pass over a list, and
**nothing branches on them** — not the count, not severity, not price, not any
gate. They exist so *"how often does a module show two well-separated hot
regions"* stops being unanswerable.

⚠️ THE GAP IS IN METRES, deliberately. The judgement "one fault or two" is made
against the module's own size (1.0 × 2.0 m): two components 0.02 m apart are
one fault, two 0.9 m apart are the case worth investigating. A pixel count
would need the GSD to interpret — and the GSD is available right there.

See ``docs/scoping/multiple-faults-per-module-2026-09-10.md``. Acting on this
is a separate decision that must ship a per-module derate cap with it, because
derates are summed and nothing caps them today.
"""

import dataclasses
import json

import pytest

from ml.inference.solar.thermal.record import SolarDetection


# --------------------------------------------------------------------------
# The fields exist and survive to disk
# --------------------------------------------------------------------------

def test_the_record_carries_both_numbers():
    names = {f.name for f in dataclasses.fields(SolarDetection)}
    assert {"n_hot_components", "hot_component_gap_m"} <= names


def test_they_default_to_absent_not_to_one():
    """⛔ A detection from a path that does not measure this must say "not
    measured", never "1". Defaulting to 1 would answer the question with a
    number nobody computed — the fabrication this repo keeps finding."""
    names = {f.name: f for f in dataclasses.fields(SolarDetection)}
    assert names["n_hot_components"].default is None
    assert names["hot_component_gap_m"].default is None


def test_they_actually_serialise():
    """⛔ `to_dict` is an EXPLICIT field list, not `asdict`. A field added to
    the dataclass and not added there exists in memory and never reaches
    `solar_detections.json` — which for an instrument means it measures
    nothing, silently, for a whole flight."""
    import inspect

    from ml.inference.solar.thermal import record

    src = inspect.getsource(record.SolarDetection.to_dict)
    assert '"n_hot_components": self.n_hot_components,' in src
    assert '"hot_component_gap_m": self.hot_component_gap_m,' in src


def test_they_survive_pattern_refinement():
    """Refinement relabels the PATTERN; it does not re-read the crop. Dropping
    them there would blind the instrument for exactly the refined findings —
    the diode / multi-cell calls the question is about."""
    import inspect

    from ml.inference.solar.thermal.models import pattern_classifier

    src = inspect.getsource(pattern_classifier._with_refined_hint)
    assert "n_hot_components=det.n_hot_components," in src
    assert "hot_component_gap_m=det.hot_component_gap_m," in src


# --------------------------------------------------------------------------
# What they measure
# --------------------------------------------------------------------------

class _FakeHead:
    """A head returning N components at chosen crop-pixel centres."""

    def __init__(self, centres):
        self._centres = centres

    def predict(self, crop_arr, geotransform, crs, gsd, provenance, **kw):
        from shapely.geometry import box as _box

        out = []
        for i, (x, y) in enumerate(self._centres):
            out.append(SolarDetection(
                tenant_id="t", mission_id="m", site_id="s",
                source_type="thermal_frame",
                geometry=_box(x - 2, y - 2, x + 2, y + 2),
                crs="EPSG:4326",
                delta_t_c=10.0 + i, confidence=0.5 + 0.1 * i,
                peak_temp_c=60.0, baseline_temp_c=50.0,
                pattern_hint="single_cell", model_version="m-1",
                head_key="hotspot", extraction_provenance=provenance,
            ))
        return out


def _verdict(centres):
    import numpy as np

    from ml.inference.solar.thermal.detect import _classify_module

    return _classify_module(
        _FakeHead(centres),
        np.zeros((256, 256), dtype=np.float32),
        {"raw_sha256": {"f.jpg": "a" * 64}},
        tenant_id="t", mission_id="m", site_id="s",
        model_version="m-1", source_type="thermal_frame",
    )


def test_one_region_counts_one_and_has_no_gap():
    """⛔ A gap needs two things to be between. Reporting 0.0 for a single
    component would be a measurement nobody made."""
    v = _verdict([(128.0, 128.0)])
    assert v.n_hot_components == 1
    assert v.hot_component_gap_m is None


def test_two_regions_are_counted():
    """🔴 THE NUMBER THAT WAS BEING THROWN AWAY."""
    v = _verdict([(40.0, 40.0), (200.0, 200.0)])
    assert v.n_hot_components == 2


def test_the_gap_is_in_metres_and_scales_with_separation():
    """Two components at opposite corners of a module-sized crop must read as
    most of a module apart, not as a pixel count."""
    from ml.inference.solar.thermal.module_crops import crop_gsd_m_per_px

    near = _verdict([(126.0, 128.0), (130.0, 128.0)])
    far = _verdict([(20.0, 128.0), (236.0, 128.0)])

    # ⚠️ `abs=5e-5`, not a relative tolerance: the value is rounded to 4 dp
    # (0.1 mm), which is deliberate for a metre-scale figure and finer than any
    # question this instrument answers.
    gsd = crop_gsd_m_per_px((256, 256))
    assert near.hot_component_gap_m == pytest.approx(4 * gsd, abs=5e-5)
    assert far.hot_component_gap_m == pytest.approx(216 * gsd, abs=5e-5)
    # ...and the far pair is a real fraction of a 1.0 x 2.0 m module.
    assert far.hot_component_gap_m > 0.5


def test_the_largest_gap_is_the_one_reported():
    """Three regions in a line: the question is how spread out the module is,
    so the extremes are what matters, not adjacent pairs."""
    v = _verdict([(20.0, 128.0), (128.0, 128.0), (236.0, 128.0)])
    near = _verdict([(20.0, 128.0), (128.0, 128.0)])
    assert v.n_hot_components == 3
    assert v.hot_component_gap_m > near.hot_component_gap_m


def test_the_winning_component_is_still_the_one_that_becomes_the_record():
    """⛔ THE CONTROL, AND THE POINT. This change measures; it must not alter
    which detection is emitted. The 2026-07-29 decision stands — one detection
    per defective module — and every count, severity and price depends on it."""
    v = _verdict([(40.0, 40.0), (200.0, 200.0)])
    # confidence 0.5 and 0.6; the second wins, and carries its own ΔT.
    assert v.delta_t_c == 11.0


def test_nothing_branches_on_the_instrument():
    """⛔ An instrument that changes behaviour is not an instrument. If these
    ever gate, price or re-tier anything, that is the separate decision the
    memo says must ship a per-module derate cap alongside it."""
    import inspect

    from ml.inference.solar.thermal import detect

    src = inspect.getsource(detect)
    for name in ("n_hot_components", "hot_component_gap_m"):
        for line in src.splitlines():
            stripped = line.strip()
            if name not in stripped or stripped.startswith("#"):
                continue
            assert not stripped.startswith(("if ", "elif ", "while ")), (
                "%s is being branched on: %r" % (name, stripped))


def test_a_head_returning_nothing_still_means_no_defect():
    """The early `if not dets: return None` must be untouched — a clean module
    is not a module with zero components, it is no record at all."""
    assert _verdict([]) is None
