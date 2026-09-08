"""Configured masking must reach the deliverable, or refuse to write it.

The `[masking]` block in `site.toml` was **inert** for substation screening.
Nothing in the export read it, so an operator who set

    [masking]
    redact_metadata_keys = ["bay_id", "bay_name"]
    coordinate_precision_m = 100

got a fully unmasked export and no indication the setting had done nothing.
Measured on a real entry before this change:

    * Bay: Bay 4 / 138kV / Breaker 4-3
    * Location: 32.119900, -102.534600      <- about 0.11 m

That is BES topology — bay designation plus a position accurate to the
breaker — in the file a customer opens.

⛔ THE EARLIER HALF-FIX IS THE POINT OF THIS FILE. Masking was first applied
inside `to_row`, which feeds `entries.json` only. `render_report` reads
`e.bay_name` directly and never calls it, so the JSON came out clean, the
function returned success, and the markdown shipped the bay name intact. The
fix that cleans one of two artefacts looks identical to the fix that works.

So the entry is masked ONCE and both artefacts render from the result, and the
post-condition scans the RENDERED BYTES of each — not the row dict, which
could not have caught the defect it replaces.
"""

import json

import pytest

from tnv.masking import MaskingPolicy
from tnv.screening import ScreeningClaimError
from tnv.substation_screening import (
    SubstationScreeningEntry,
    write_substation_screening_export,
)


BAY = "Bay 4 / 138kV / Breaker 4-3"
LAT, LON = 32.1199, -102.5346

SITE_TOML = {"masking": {"redact_metadata_keys": ["bay_id", "bay_name"],
                         "coordinate_precision_m": 100.0,
                         "salt": "per-delivery"}}


def _entry(**kw):
    base = dict(
        asset_key="%s|bushing|%.6f|%.6f" % (BAY, LAT, LON),
        bay_name=BAY, component_class="bushing", peak_temp_c=88.0,
        delta_t_phase_c=64.6, delta_t_ambient_c=63.0,
        severity_tier="critical", lat=LAT, lon=LON,
        nerc_cip_classification="public",
    )
    base.update(kw)
    return SubstationScreeningEntry(**base)


def _export(tmp_path, entries, site_toml=None):
    report = write_substation_screening_export(
        tmp_path, entries, site_name="Ohio Sub 3", flight_date="2026-09-07",
        not_looked_for=["Partial discharge"], examined=12,
        delivery_salt="dlv", site_toml=site_toml)
    return (report.read_text(encoding="utf-8"),
            (report.parent / "entries.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------
# Both artefacts, not one
# --------------------------------------------------------------------------

def test_the_markdown_report_is_masked():
    """⚠️ THE ONE THE FIRST FIX MISSED. This is the file a customer opens."""
    import tempfile, pathlib
    md, _ = _export(pathlib.Path(tempfile.mkdtemp()), [_entry()], SITE_TOML)
    assert BAY not in md
    assert "* Bay: <redacted>" in md
    assert "32.119900" not in md


def test_the_json_export_is_masked():
    import tempfile, pathlib
    _, js = _export(pathlib.Path(tempfile.mkdtemp()), [_entry()], SITE_TOML)
    row = json.loads(js)["entries"][0]
    assert row["bay_name"] == "<redacted>"
    assert row["lat"] != LAT
    assert BAY not in js


def test_the_coordinate_is_moved_not_merely_reformatted():
    """A 100 m policy has to actually displace the point. Rounding the
    printed string while keeping the value would read as masked and locate
    the breaker exactly."""
    e = _entry().masked(MaskingPolicy.from_site_toml(SITE_TOML))
    assert abs(e.lat - LAT) > 1e-5 or abs(e.lon - LON) > 1e-5


def test_asset_key_is_not_redacted_on_the_entry():
    """⛔ It never reaches an artefact, and `finding_ref` is derived from it.
    Redacting it would silently change every reference a customer holds."""
    e = _entry().masked(MaskingPolicy.from_site_toml(SITE_TOML))
    assert e.asset_key == "%s|bushing|%.6f|%.6f" % (BAY, LAT, LON)


# --------------------------------------------------------------------------
# The control: no policy means no change
# --------------------------------------------------------------------------

def test_without_a_masking_block_nothing_is_redacted():
    """The asset owner is entitled to their own bay names. If this failed,
    the tests above would pass for the trivial reason that everything is
    always redacted."""
    import tempfile, pathlib
    md, js = _export(pathlib.Path(tempfile.mkdtemp()), [_entry()], {})
    assert "* Bay: %s" % BAY in md
    assert "32.119900, -102.534600" in md
    assert json.loads(js)["entries"][0]["lat"] == LAT


def test_a_missing_site_toml_behaves_as_no_policy():
    import tempfile, pathlib
    md, _ = _export(pathlib.Path(tempfile.mkdtemp()), [_entry()], None)
    assert BAY in md


def test_masked_returns_the_same_object_for_a_noop_policy():
    e = _entry()
    assert e.masked(MaskingPolicy()) is e


# --------------------------------------------------------------------------
# The post-condition — verified by mutation, both halves
# --------------------------------------------------------------------------

def test_a_redacted_name_that_survives_refuses_the_write(monkeypatch):
    """MUTATION: `masked` becomes a no-op — exactly the pre-fix behaviour.

    The export must raise, not warn. A leak of BES topology is not a degraded
    deliverable; it is one that must not be written.
    """
    import tempfile, pathlib
    monkeypatch.setattr(SubstationScreeningEntry, "masked",
                        lambda self, policy: self)
    d = pathlib.Path(tempfile.mkdtemp())
    with pytest.raises(ScreeningClaimError, match="bay_name"):
        _export(d, [_entry()], SITE_TOML)
    assert not list(d.rglob("*.md")), "refused, but wrote the file anyway"


def test_an_unmasked_coordinate_that_survives_refuses_the_write(monkeypatch):
    """MUTATION: `mask_coordinates` becomes identity.

    Without this the gate covers only half of what the policy asked for, and
    a check that cannot fail for the other half reads exactly like one that
    passed.
    """
    import tempfile, pathlib

    from tnv import masking
    monkeypatch.setattr(masking, "mask_coordinates",
                        lambda lat, lon, precision_m: (lat, lon))
    with pytest.raises(ScreeningClaimError, match="coordinate precision"):
        _export(pathlib.Path(tempfile.mkdtemp()), [_entry()], SITE_TOML)


def test_the_gate_is_silent_when_masking_worked():
    """The control for the two mutations above."""
    import tempfile, pathlib
    md, _ = _export(pathlib.Path(tempfile.mkdtemp()), [_entry()], SITE_TOML)
    assert md


# --------------------------------------------------------------------------
# Absence
# --------------------------------------------------------------------------

def test_an_entry_with_no_bay_name_is_not_given_one():
    """`<redacted>` on a field that was empty would assert the existence of a
    bay designation that was never recorded."""
    e = _entry(bay_name=None).masked(MaskingPolicy.from_site_toml(SITE_TOML))
    assert e.bay_name is None


def test_an_entry_with_no_position_survives_masking():
    e = _entry(lat=None, lon=None).masked(
        MaskingPolicy.from_site_toml(SITE_TOML))
    assert e.lat is None and e.lon is None
