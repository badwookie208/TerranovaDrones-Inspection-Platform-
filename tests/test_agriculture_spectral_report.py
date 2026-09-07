"""The spectral report must find real stress, and must never overclaim.

⭐ This is the one agriculture artefact that can be honest today, and the
reason is structural: **vegetation indices are deterministic band arithmetic,
not model output.** `plant_counter-0.2.0-candidate` shows no advantage over a
constant predictor on cross-team held-out data; `crop_stress_segmenter` is
synthetic-only and its own card forbids customer use. A spectral report needs
neither, so none of their evidence problems apply to it.

What it has to prove is therefore different from what a model has to prove:

1. that it **finds stress that is actually there** — tested by planting three
   patches at known coordinates and asserting they rank top;
2. that it **cannot say more than it knows** — no count, no yield, no dollar,
   no prescription, no health verdict, enforced by a gate that RAISES.

⚠️ "It produced a report" is evidence of neither.
"""

import numpy as np
import pytest

pytestmark = pytest.mark.stewardship

from tnv.agriculture_spectral_report import (  # noqa: E402
    FORBIDDEN_KEYS,
    ForbiddenClaimError,
    ZoneStat,
    assert_no_forbidden_claims,
    rank_zones,
    render_report,
    summarise_zones,
    zones_geojson,
)


class _Ex:
    """Minimal stand-in for an AgricultureExtraction."""

    def __init__(self, ndvi, bounds=(0.0, 0.0, 10.0, 10.0)):
        self.data = {"ndvi": np.asarray(ndvi, dtype="float32")}
        self.tile_bounds = bounds
        self.gsd_m_per_px = 0.02
        self.crs = "EPSG:32614"
        self.quality_flags = []


def _tile(value, n=32):
    return np.full((n, n), value, dtype="float32")


# --------------------------------------------------------------------------
# It finds stress that is really there
# --------------------------------------------------------------------------

def test_the_worst_zone_is_the_one_that_is_actually_worst():
    zones = summarise_zones([
        _Ex(_tile(0.80)), _Ex(_tile(0.78)), _Ex(_tile(0.45)), _Ex(_tile(0.79)),
    ])
    ranked = rank_zones(zones, "ndvi")
    assert ranked[0].index_means["ndvi"] == pytest.approx(0.45, abs=1e-3)
    assert ranked[0].deficit_vs_field_median["ndvi"] < -0.3


def test_deficit_is_measured_against_the_field_not_an_outside_norm():
    """Absolute NDVI shifts with species, growth stage and sun angle, so an
    absolute threshold is wrong differently on every field. Two fields with
    the same INTERNAL spread must give the same deficits even when their
    absolute levels differ.
    """
    low = summarise_zones([_Ex(_tile(0.30)), _Ex(_tile(0.40)), _Ex(_tile(0.50))])
    high = summarise_zones([_Ex(_tile(0.70)), _Ex(_tile(0.80)), _Ex(_tile(0.90))])
    assert ([round(z.deficit_vs_field_median["ndvi"], 4) for z in low]
            == [round(z.deficit_vs_field_median["ndvi"], 4) for z in high])


def test_a_uniform_field_produces_no_deficits():
    """The negative control. A field with nothing wrong must not manufacture a
    worst zone — otherwise the ranking always points somewhere and the report
    sends a scout on a walk for nothing.
    """
    zones = summarise_zones([_Ex(_tile(0.75)) for _ in range(5)])
    assert all(abs(z.deficit_vs_field_median["ndvi"]) < 1e-6 for z in zones)


def test_planted_stress_is_recovered_where_it_was_planted():
    """End-to-end against a synthetic field with KNOWN stress.

    Three patches — NW corner, centre strip, SE corner — created by dropping
    NIR and raising red, which is the real stress signature rather than a
    hand-set NDVI. Every tile overlapping a patch must surface near the top.
    """
    H = W = 600
    nir = np.full((H, W), 0.45, dtype="float32")
    red = np.full((H, W), 0.06, dtype="float32")
    for rs, cs in [(slice(40, 180), slice(40, 180)),
                   (slice(280, 340), slice(60, 540)),
                   (slice(460, 580), slice(460, 580))]:
        nir[rs, cs] *= 0.55
        red[rs, cs] *= 2.4
    ndvi = (nir - red) / (nir + red + 1e-6)

    exs = []
    for r in range(0, H, 100):
        for c in range(0, W, 100):
            exs.append(_Ex(ndvi[r:r + 100, c:c + 100],
                           bounds=(c, H - r - 100, c + 100, H - r)))
    ranked = rank_zones(summarise_zones(exs), "ndvi")

    stressed = {
        "Z%03d" % i for i, ex in enumerate(exs, start=1)
        if float(np.mean(ex.data["ndvi"])) < 0.70
    }
    assert stressed, "the fixture planted no detectable stress"
    worst = {z.zone_id for z in ranked[:len(stressed)]}
    assert stressed == worst, sorted(stressed ^ worst)
    assert ranked[0].deficit_vs_field_median["ndvi"] < -0.05


# --------------------------------------------------------------------------
# It cannot say more than it knows
# --------------------------------------------------------------------------

@pytest.mark.parametrize("bad_key", sorted(FORBIDDEN_KEYS))
def test_every_forbidden_claim_raises(bad_key):
    """RAISES, not filters. Dropping the key quietly would leave the document
    correct and the code still wrong — the next change puts it back.
    """
    with pytest.raises(ForbiddenClaimError) as exc:
        assert_no_forbidden_claims([{"zone_id": "Z001", bad_key: 42}])
    assert bad_key in str(exc.value)


def test_a_clean_row_passes():
    """Without this control, "raises on everything" looks like "works"."""
    assert assert_no_forbidden_claims([{"zone_id": "Z1", "mean_ndvi": 0.7}]) is None


def test_the_rendered_report_states_what_it_is_not():
    zones = summarise_zones([_Ex(_tile(0.8)), _Ex(_tile(0.5))])
    md = render_report(zones, site_name="North 80", crop_type="cotton",
                       flight_date="2026-05-22", gsd_m_per_px=0.02,
                       quality_flags=[])
    for phrase in ("Not a plant count", "Not a yield or dollar figure",
                   "Not a recommendation", "Not a diagnosis",
                   "Ground-truth before acting"):
        assert phrase in md, phrase


def test_the_geojson_properties_are_gated_too():
    """The map layer is a second surface a forbidden field could reach."""
    z = ZoneStat(zone_id="Z001", bounds=(0, 0, 1, 1), n_pixels=10,
                 index_means={"ndvi": 0.7},
                 deficit_vs_field_median={"ndvi": -0.1})
    gj = zones_geojson([z], "EPSG:32614")
    assert gj["features"][0]["properties"]["mean_ndvi"] == 0.7
    assert not (FORBIDDEN_KEYS & set(gj["features"][0]["properties"]))


# --------------------------------------------------------------------------
# Degenerate inputs
# --------------------------------------------------------------------------

def test_an_index_that_could_not_be_computed_is_absent_not_zero():
    """A camera with no NIR yields no NDVI. Zero would read as dead crop."""
    class NoNdvi(_Ex):
        def __init__(self):
            super().__init__(_tile(0.5))
            self.data = {"gndvi": _tile(0.6)}

    zones = summarise_zones([NoNdvi()])
    assert "ndvi" not in zones[0].index_means
    assert "gndvi" in zones[0].index_means


def test_all_nan_tiles_are_skipped_rather_than_averaged():
    """A fully-nodata tile must not enter the field median as a number."""
    nan_tile = np.full((16, 16), np.nan, dtype="float32")
    zones = summarise_zones([_Ex(nan_tile), _Ex(_tile(0.8))])
    assert len(zones) == 1
    assert zones[0].index_means["ndvi"] == pytest.approx(0.8, abs=1e-3)
