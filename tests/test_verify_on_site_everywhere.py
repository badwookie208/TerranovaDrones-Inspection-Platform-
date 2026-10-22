"""A below-floor finding reads "Verify on site; if confirmed: …" on EVERY
surface, not only the screening bundle.

#896 changed the screening bundle's action. The full report, the customer
portal, the CMMS and SaaS exports and the punch list print the anomaly
record's own ``recommended_action``, set by ``tnv.classify`` and overwritten
by ``tnv.verdicts`` on an inspector re-class — so the same 7.8 K diode still
read "Replace module" there. One rule, ``tnv.verify_on_site``, now feeds all
of them.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.classify import RawAnomaly, _classify_one, _load_thresholds
from tnv.verdicts import apply_verdicts
from tnv.verify_on_site import below_floor, class_delta_t_floor, verified_action

THRESHOLDS = _load_thresholds()
DIODE = THRESHOLDS["anomaly_classes"]["bypass_diode"]


def test_the_rule_itself():
    assert class_delta_t_floor("bypass_diode") == 15.0 and class_delta_t_floor("no_such") is None
    assert below_floor("bypass_diode", 7.8) and not below_floor("bypass_diode", 15.0)
    assert not below_floor("bypass_diode", None) and not below_floor(None, 7.8) and not below_floor("bypass_diode", "x")
    assert verified_action(DIODE["default_action"], "bypass_diode", 7.8) == (
        "Verify on site; if confirmed: replace module; check for shorted diode and substring damage")
    assert verified_action(DIODE["default_action"], "bypass_diode", 18.0) == DIODE["default_action"]
    assert verified_action("PID-mitigation device (PV-Offset); review grounding", "pid", 1.5).startswith(
        "Verify on site; if confirmed: PID-")
    monitor = THRESHOLDS["anomaly_classes"]["warm_cell_monitor"]["default_action"]
    assert verified_action(monitor, "warm_cell_monitor", 1.0) == monitor
    assert verified_action(None, "bypass_diode", 7.8) == "Verify on site; if confirmed: inspect"
    # Idempotent: a record's action fed back through the rule is not wrapped twice.
    once = verified_action(DIODE["default_action"], "bypass_diode", 7.8)
    assert verified_action(once, "bypass_diode", 7.8) == once
    # The caller's floor wins over the file's: one set of thresholds judges
    # both the class range and the wording.
    assert verified_action(DIODE["default_action"], "bypass_diode", 7.8, floor=5.0) == DIODE["default_action"]
    assert below_floor("bypass_diode", 7.8, floor=5.0) is False and below_floor("no_such", 1.0, floor=2.0)


def test_the_overlay_judges_the_wording_by_the_thresholds_it_was_handed():
    """A thresholds dict with a 5 K diode floor: 7.8 K is in band, and the
    action must agree with the in-band counter (the two read one floor)."""
    import copy
    custom = copy.deepcopy(THRESHOLDS)
    custom["anomaly_classes"]["bypass_diode"]["delta_t_c_min"] = 5.0
    a = _classify_one(_raw(7.8, ["sub_threshold_warm_cell"]), custom)
    assert a.class_slug == "warm_cell_monitor"
    ov = apply_verdicts([a], {"a1": {"verdict": "confirmed", "verdict_class": "bypass_diode"}}, custom)
    assert ov.reclassified_out_of_band == 0
    assert a.recommended_action == DIODE["default_action"]
    c = _classify_one(_raw(7.8, ["substring"]), custom)
    assert c.class_slug == "bypass_diode" and c.recommended_action == DIODE["default_action"]


def _raw(delta_t_c: float, hints: list) -> RawAnomaly:
    return RawAnomaly(id="a1", lat=31.9, lon=-102.0, delta_t_c=delta_t_c, module_id="MOD-1",
                      inverter_id="INV-1", string_id="STR-1", pattern_hints=hints)


def test_the_detector_s_own_below_floor_class_is_verified_at_classification():
    """The classifier can assign a class whose floor the ΔT does not reach
    (a pattern hint wins over the ΔT path): the record's action says so."""
    out = _classify_one(_raw(7.8, ["substring"]), THRESHOLDS)
    floor = class_delta_t_floor(out.class_slug)
    assert floor is not None and out.delta_t_c < floor, (out.class_slug, floor)
    assert out.recommended_action.startswith("Verify on site; if confirmed: ")
    above = _classify_one(_raw(max(floor + 5.0, 25.0), ["substring"]), THRESHOLDS)
    assert above.class_slug == out.class_slug
    assert not above.recommended_action.startswith("Verify on site")


def test_an_inspector_re_class_below_the_floor_is_verified_on_the_record():
    a = _classify_one(_raw(4.72, []), THRESHOLDS)              # the model's own class, whatever it is
    assert a.class_slug != "bypass_diode"
    apply_verdicts([a], {"a1": {"verdict": "confirmed", "verdict_class": "bypass_diode"}}, THRESHOLDS)
    assert a.class_slug == "bypass_diode" and a.class_source == "inspector"
    assert a.recommended_action == (
        "Verify on site; if confirmed: replace module; check for shorted diode and substring damage")
    # Above the floor, through a CROSS-class re-class (a same-class verdict is
    # skipped before the action is touched, so an 18 K diode confirmed as a
    # diode would test nothing): the inspector's plain work order.
    b = _classify_one(_raw(18.0, ["sub_threshold_warm_cell"]), THRESHOLDS)
    assert b.class_slug == "warm_cell_monitor"
    apply_verdicts([b], {"a1": {"verdict": "confirmed", "verdict_class": "bypass_diode"}}, THRESHOLDS)
    assert b.class_slug == "bypass_diode" and b.class_source == "inspector"
    assert b.recommended_action == DIODE["default_action"]      # above the floor: the work order


_SITE_TOML = """
[site]
name        = "Synthetic"
short_id    = "synth-vos"
capacity_mw = 100
location    = "TX"
[customer]
slug      = ""
name      = "Test Customer"
logo_path = ""
[flight]
date              = "2026-05-30"
pilot             = "A. Pilot"
pilot_credential  = "Part 107"
aircraft          = "M3T"
altitude_m_agl    = 40
thermal_gsd_cm    = 4.7
overlap           = "80 / 80"
photogrammetry    = "DJI Terra"
[loss_model]
module_w_dc                  = 405.0
specific_yield_kwh_per_kw    = 1600.0
tariff_usd_per_kwh           = 0.045
performance_ratio            = 0.85
[acquisition]
irradiance_w_per_m2     = 750
wind_avg_m_per_s        = 3.0
wind_gust_m_per_s       = 6.0
reflected_temp_c        = 12
[pre_flight_gate]
bypass        = true
bypass_reason = "synthetic test fixture; no flight conducted"
"""


def test_the_analysed_record_every_deliverable_reads_carries_the_verified_action(tmp_path):
    """anomalies.json is what the full report, the portal, the CMMS and SaaS
    exports and the punch list read."""
    from tnv.analyze import run

    site = tmp_path / "synth"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir()
    (site / "site.toml").write_text(_SITE_TOML, encoding="utf-8")
    (site / "analysis" / "raw_anomalies.json").write_text(json.dumps([
        {"id": "a-warm", "lat": 31.97582, "lon": -102.07731, "delta_t_c": 4.72,
         "module_id": "MOD-08", "inverter_id": "INV-03", "string_id": "STR-12", "pattern_hints": []},
        {"id": "a-hot", "lat": 31.97600, "lon": -102.07750, "delta_t_c": 22.0,
         "module_id": "MOD-09", "inverter_id": "INV-03", "string_id": "STR-13", "pattern_hints": ["substring"]},
    ]), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(json.dumps({
        "schema_version": 1, "site_short_id": "synth-vos", "updated_at_utc": "2026-10-22T00:00:00+00:00",
        "adjudications": {"a-warm": {"verdict": "confirmed", "verdict_class": "bypass_diode"},
                          "a-hot": {"verdict": "confirmed", "verdict_class": "bypass_diode"}},
    }), encoding="utf-8")
    run(site)
    by_id = {a["id"]: a for a in json.loads((site / "analysis" / "anomalies.json").read_text(encoding="utf-8"))}
    assert by_id["a-warm"]["recommended_action"].startswith("Verify on site; if confirmed: replace module")
    assert by_id["a-hot"]["recommended_action"] == DIODE["default_action"]
    # The screening bundle prints the SAME string as the record for the same
    # finding: it delegates to the one rule instead of re-deriving the wording.
    from tnv.screening import ScreeningEntry, suggested_action
    for rank, did in enumerate(("a-warm", "a-hot"), start=1):
        rec = by_id[did]
        entry = ScreeningEntry(
            rank=rank, detection_id=did, model_version="v", verdict_class=rec["class_slug"],
            delta_t_c=rec["delta_t_c"], lat=rec["lat"], lon=rec["lon"], address=None,
            recommended_action=rec["recommended_action"], thermal_thumbnail=None,
            class_source=rec["class_source"])
        assert suggested_action(entry) == rec["recommended_action"], did
