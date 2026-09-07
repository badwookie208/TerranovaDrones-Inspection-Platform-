"""The substation first-flight checklist makes claims about this code.

`docs/operator/substation-first-flight-checklist.md` tells a pilot what the
platform will and will not do with the Ohio data. Each ✅ claim in it was
verified by reading or running the code on 2026-09-07 — and every one of those
readings goes stale the moment someone fixes the underlying defect.

A stale checklist is worse than none: it tells a pilot not to bother with a
mitigation that is no longer needed, or — far worse — leaves them trusting a
gate that has since been removed. So each claim is pinned here.

**When one of these fails, that is usually good news**: someone fixed the
defect. Update the checklist in the same PR. Do not weaken the test to make it
pass — the whole point is that the document and the code cannot drift apart
silently.

The repo has learned this the hard way: `component_classifier.py`'s module
docstring still says `from_pretrained` raises `NotImplementedError`, and it has
not been true since the 0.2.0 checkpoint landed. Nothing caught it because
nothing tied the prose to the code.
"""

import inspect
import math
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = REPO_ROOT / "docs" / "operator" / "substation-first-flight-checklist.md"
STALE = "— if this is now fixed, update %s in the same PR" % CHECKLIST.name


def test_the_checklist_exists():
    assert CHECKLIST.is_file()


# --------------------------------------------------------------------------
# "The thermal anomaly head cannot emit a record on any input"
# --------------------------------------------------------------------------

def test_polygon_bbox_still_returns_none_for_every_polygon():
    from types import SimpleNamespace
    from ml.inference.substation.models.thermal_anomaly_detector import (
        _polygon_pixel_bbox,
    )
    poly = SimpleNamespace(bounds=(-102.1, 31.9, -102.09, 31.91))
    assert _polygon_pixel_bbox(poly, (512, 640)) is None, (
        "the inverse projector appears to exist now, so the thermal head can "
        "emit records and flight #1 is no longer inventory-only " + STALE
    )


# --------------------------------------------------------------------------
# "The payload gate does not cover substations"
# --------------------------------------------------------------------------

def test_the_payload_preflight_gate_now_runs_on_the_substation_path():
    """✅ FIXED 2026-09-07 — this claim inverted, and that is the mechanism working.

    The checklist first said the gate did not cover substations, and pinned
    it here. Wiring the gate in made this test fail with a message naming the
    document to update, which is exactly what it is for. The assertion is
    inverted rather than deleted: the gate leaving this path again would be a
    silent regression of the December 2025 failure.
    """
    import tnv.substation as sub
    src = inspect.getsource(sub)
    assert "enforce_preflight_gate" in src, (
        "the substation pipeline no longer enforces the preflight gate — the "
        "December visible-only failure is unguarded again " + STALE
    )

    # The scoping function must keep covering substations, or the wiring
    # above is present and inert.
    from tnv.preflight import _expects_thermal_capture
    assert _expects_thermal_capture(
        {"substation": {"modality": "thermal_radiometric"}}
    ) is True


# --------------------------------------------------------------------------
# "A blocking gate that can never fire"
# --------------------------------------------------------------------------

def test_saturation_check_is_still_an_unimplemented_stub():
    """`saturated` is blocking, and the check raises and is swallowed.

    So `any_blocking_gate_fired: false` on a substation run is not evidence
    that the frames were clean — the check never ran.
    """
    import numpy as np
    from thermography.extract.substation.quality import (
        BLOCKING_FLAGS,
        check_saturation,
    )
    assert "saturated" in BLOCKING_FLAGS
    with pytest.raises(NotImplementedError):
        check_saturation(np.zeros((4, 4), dtype="uint16"))


def test_unreliable_material_flag_is_still_unreachable():
    """No class the classifier can assign maps to a low-ε material.

    So the platform cannot warn about polished aluminium — the commonest
    radiometric trap in a switchyard — and `target_emissivity_unreliable`,
    a blocking flag, is dead code.
    """
    from thermography.extract.substation import UNRELIABLE_MATERIALS
    from thermography.extract.substation.quality import BLOCKING_FLAGS
    from ml.inference.substation.models.component_classifier import (
        _DEFAULT_MATERIAL_BY_CLASS,
    )
    assert "target_emissivity_unreliable" in BLOCKING_FLAGS
    assignable = set(_DEFAULT_MATERIAL_BY_CLASS.values())
    assert not (assignable & set(UNRELIABLE_MATERIALS)), (
        "a class now maps to a low-emissivity material, so the shiny-metal "
        "warning can fire " + STALE
    )


# --------------------------------------------------------------------------
# "One class per frame", and the missing class
# --------------------------------------------------------------------------

def test_component_class_is_still_decided_once_per_frame():
    """`argmax` is computed before the region loop, so every blob in a frame
    gets the same class, material and confidence — and the thermal head's
    same-class peer set collapses to "everything in the frame"."""
    from ml.inference.substation.models import component_classifier as cc
    src = inspect.getsource(cc.ComponentClassifier.predict)
    argmax_at = src.find("np.argmax(class_logits)")
    loop_at = src.find("for region in regions")
    assert argmax_at != -1 and loop_at != -1, "predict() was restructured " + STALE
    assert argmax_at < loop_at, (
        "the class is now decided per region rather than per frame " + STALE
    )


def test_the_taxonomy_still_has_no_connector_or_clamp_class():
    """The commonest substation finding cannot be named.

    Checked by exact name: a substring match would pass on
    `disconnect_switch`, which contains "connect" and is a different thing.
    """
    from ml.inference.substation.models.component_classifier import (
        _DEFAULT_MATERIAL_BY_CLASS,
    )
    classes = set(_DEFAULT_MATERIAL_BY_CLASS)
    assert not (classes & {"connector", "clamp", "bolted_connection"}), STALE


# --------------------------------------------------------------------------
# Numbers the checklist prints
# --------------------------------------------------------------------------

def test_the_spot_size_constant_matches_the_repo_intrinsics():
    """Part D's table is 0.132 cm/px per metre of slant range.

    Derived from the repo's own thermal HFOV over the M3T's 640 px width. If
    either constant moves, every row of that table moves with it.
    """
    from ml.inference.solar.thermal.crop_thumbnails import _THERMAL_HFOV
    cm_per_px_per_m = 2 * math.tan(math.radians(_THERMAL_HFOV / 2)) / 640 * 100
    assert cm_per_px_per_m == pytest.approx(0.132, abs=0.0005), STALE
    assert "0.132 cm/px" in CHECKLIST.read_text(encoding="utf-8")


def test_neta_load_floor_is_still_30_percent():
    from thermography.extract.substation import NETA_LOAD_REFERENCE_PERCENT
    assert NETA_LOAD_REFERENCE_PERCENT == 30.0
    assert "30%" in CHECKLIST.read_text(encoding="utf-8")


def test_telemetry_schema_in_the_checklist_matches_the_parser():
    """A0 prints the CSV header a pilot's toolchain has to produce.

    If the parser's required columns change and the checklist does not, the
    pilot builds a file that raises on the first row.
    """
    from thermography.extract.substation import thermal
    parser_src = inspect.getsource(thermal._read_telemetry)
    text = CHECKLIST.read_text(encoding="utf-8")
    for column in ("t_utc", "lat", "lon", "alt_m_wgs84",
                   "yaw", "pitch", "roll", "rtk_fix"):
        assert column in parser_src, f"{column} left the parser " + STALE
        assert column in text, f"{column} is missing from the checklist"


def test_reflected_temp_still_defaults_to_ambient_without_a_flag():
    """C4's whole reason for existing."""
    from thermography.extract.substation import thermal
    src = inspect.getsource(thermal)
    assert 'calibration.get(\n            "reflected_apparent_temp_c", ambient.air_temp_c' in src \
        or '"reflected_apparent_temp_c", ambient.air_temp_c' in src, (
        "the reflected-temperature default changed " + STALE
    )
