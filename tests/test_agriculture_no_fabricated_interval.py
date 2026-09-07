"""The plant counter must not state an uncertainty it has never measured.

Until 2026-09-07 both plant-counting heads emitted::

    plant_count_confidence_lower = int(round(0.9 * plant_count))
    plant_count_confidence_upper = int(round(1.1 * plant_count))

— a hardcoded ±10% derived from no error distribution — and the model card
described those fields to the reader as **"a 95% confidence interval"**. They
reached the customer-facing XLSX / GeoJSON / KML exports.

Measured against the GWHD cross-team held-out ground truth, its real coverage
was **28.6% at tile level and 12.6% at image level**. Because
``round(0.9c) == round(1.1c)`` for c ≤ 4, and the held-out tile mean is 2.53,
**90% of tiles received a zero-width "interval"**. One that genuinely covered
95% would need to be **±155%**.

This is the `#590` / `#591` / `#612` pattern — *reported as measured, never
measured* — and the fix is the same one those took: **stop asserting the
number, rather than assert a different one.**

⚠️ **Zero tests referenced these fields before today.** That is how it
survived: the fabrication was invisible to the suite, and so was its removal.
These tests exist so the next person who reaches for a plausible constant
fails here first.
"""

import inspect
import re
from pathlib import Path

import pytest

# ⚠️ ADR-0025 stewardship marker. Agriculture is parked, and this file is new
# investment in a parked domain — so it is reviewable against that decision.
#
# It is defensible on the narrow ground that it REMOVES a claim rather than
# advancing the vertical: the fabricated interval reached customer-facing
# exports, and the correction is owed whether or not agriculture ever
# reactivates. Nothing here brings the pipeline closer to running.
pytestmark = pytest.mark.stewardship



HEADS = [
    "ml/inference/agriculture/models/plant_counter.py",
    "ml/inference/agriculture/models/plant_counter_points.py",
]
REPO_ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------
# The fabrication is gone and cannot quietly return
# --------------------------------------------------------------------------

@pytest.mark.parametrize("rel", HEADS)
def test_no_multiplicative_constant_builds_an_interval(rel):
    """Catches the exact shape, and near misses of it.

    A future ±15% or ±0.85/1.15 is the same defect wearing different digits,
    so this matches the pattern rather than the literal.
    """
    src = (REPO_ROOT / rel).read_text(encoding="utf-8")
    body = "\n".join(
        l for l in src.split("\n")
        if not l.lstrip().startswith("#") and "_COUNT_INTERVAL_IS_UNMEASURED" not in l
    )
    offenders = re.findall(
        r"(?:lower|upper)\w*\s*=\s*int\(round\(\s*[0-9.]+\s*\*", body)
    assert not offenders, (
        f"{rel} builds a count interval from a multiplicative constant: "
        f"{offenders}. No error distribution has been measured for this head; "
        "the honest value is None."
    )


@pytest.mark.parametrize("rel", HEADS)
def test_the_head_documents_why_the_interval_is_absent(rel):
    """An absent field with no explanation invites someone to 'fix' it."""
    src = (REPO_ROOT / rel).read_text(encoding="utf-8")
    assert "_COUNT_INTERVAL_IS_UNMEASURED" in src


def test_the_sentinel_is_none_so_exporters_omit_the_column():
    """Every exporter already guards on None; the sentinel must be None and
    not, say, 0 — which would export as a real lower bound of zero."""
    from ml.inference.agriculture.models.plant_counter import (
        _COUNT_INTERVAL_IS_UNMEASURED,
    )
    assert _COUNT_INTERVAL_IS_UNMEASURED is None


# --------------------------------------------------------------------------
# What the head actually emits
# --------------------------------------------------------------------------

def test_emitted_detections_carry_no_interval():
    """The property, asserted against a real head run rather than the source.

    Reading the file proves the constant is gone. Only running the head proves
    nothing else puts a number back in the field.
    """
    import numpy as np
    from types import SimpleNamespace
    from ml.inference.agriculture.models.plant_counter import PlantCounter

    det = PlantCounter.from_pretrained()
    out = det.predict(
        # Per-band dict: the head rejects a packed "rgb" array by design,
        # because a DJI M3M has no blue band and must not silently route here.
        {k: np.zeros((64, 64), dtype="float32") for k in ("red", "green", "blue")},
        SimpleNamespace(lat=41.0, lon=-83.0, alt_m_wgs84=120.0, yaw=0.0),
        (-83.0, 0.0001, 0.0, 41.0, 0.0, -0.0001),   # geotransform
        "EPSG:4326",                                 # crs
        0.01,                                        # gsd_m_per_px
        SimpleNamespace(air_temp_c=25.0),            # ambient
        SimpleNamespace(field_name="north80", growth_stage_bbch=None),
        {},                                          # extraction_provenance
        tenant_id="t", mission_id="m", site_id="s",
        model_version="plant_counter-0.2.0-candidate",
        data_classification="farmer_confidential",
    )
    # An empty result is a legitimate outcome here; what must never appear is
    # a detection carrying a manufactured bound.
    for d in out:
        assert d.plant_count_confidence_lower is None, d
        assert d.plant_count_confidence_upper is None, d


# --------------------------------------------------------------------------
# The card must not re-assert it either
# --------------------------------------------------------------------------

def test_the_model_card_no_longer_claims_a_95_percent_interval():
    """The prose was half the defect. A reader trusts the card, not the code."""
    card = (REPO_ROOT / "ml/cards/agriculture/plant_counter.md").read_text(
        encoding="utf-8")
    # The correction note quotes the old phrase, so look only at the
    # description of what the head emits today.
    intro = card.split("> 🔴 **Corrected 2026-09-07.**")[0]
    assert "95% confidence interval" not in intro, (
        "the card describes an interval the head does not measure"
    )
    assert "always `None`" in intro
