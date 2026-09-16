"""The bracketed census: what it counts, what it excludes, what it must say.

Built on a synthetic site small enough to count by hand. The quantities
under test are the ones the measurement review of 2026-09-16 found could be
printed truthfully: an exact observation count, a distinct-location RANGE
(2.0 m clusters to 0.5 m tracks), a precision-corrected estimate only when a
random holdout supports it, and the inspector-confirmed floor — with the
monitor class outside every total and reject-severity records outside
everything.
"""
import json
import math
from pathlib import Path

import pytest

from tnv.census import (LOCATION_TOL_HIGH_M, LOCATION_TOL_LOW_M, Census,
                        census_from_entries, compute_census, count_clusters,
                        model_class, wilson)

LAT0, LON0 = 32.12, -102.53
M_LAT = 111_320.0
M_LON = 111_320.0 * math.cos(math.radians(LAT0))


def _at(dx_m: float, dy_m: float) -> tuple[float, float]:
    return LAT0 + dy_m / M_LAT, LON0 + dx_m / M_LON


def _rec(rid, module_id, cls, dx, dy, *, severity="Medium", model_cls=None,
         verdict=None):
    lat, lon = _at(dx, dy)
    r = {"id": rid, "module_id": module_id, "class_slug": cls, "severity": severity,
         "lat": lat, "lon": lon, "delta_t_c": 12.0,
         "crop_grid_version": "cropgrid-test"}
    if model_cls:
        r["model_class_slug"] = model_cls
    if verdict:
        r["verdict"] = verdict
    return r


def _site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir()
    recs = [
        # one multi-cell module seen in three frames, 0.3 m apart -> ONE track
        _rec("m1", "f1:r0m0", "multi_cell_hotspot", 0.0, 0.0),
        _rec("m2", "f2:r0m0", "multi_cell_hotspot", 0.2, 0.1),
        _rec("m3", "f3:r0m0", "multi_cell_hotspot", 0.1, 0.25),
        # two single-cell modules 50 m apart -> two tracks, two clusters
        _rec("s1", "f1:r3m4", "single_cell_hotspot", 50.0, 0.0, severity="Medium-High"),
        _rec("s2", "f4:r3m4", "single_cell_hotspot", 100.0, 0.0, severity="Medium-High"),
        # a warm cell (monitor class)
        _rec("w1", "f5:r1m1", "warm_cell_monitor", 0.0, 60.0, severity="Low"),
        # a warm cell an inspector re-labelled bypass_diode: the MODEL said monitor
        _rec("w2", "f6:r1m2", "bypass_diode", 0.0, 90.0, severity="High",
             model_cls="warm_cell_monitor", verdict="confirmed"),
        # a reflection artifact: severity Reject, never counted
        _rec("r1", "f7:r2m2", "reflection_artifact", 200.0, 0.0, severity="Reject"),
        # the MODEL called it an artifact; an inspector re-labelled the record
        # (so its severity is no longer Reject). Still not a detector count.
        _rec("r2", "f8:r2m3", "multi_cell_hotspot", 210.0, 0.0, severity="Medium",
             model_cls="reflection_artifact"),
    ]
    (site / "analysis" / "anomalies.json").write_text(json.dumps(recs), encoding="utf-8")
    dets = [{"detection_id": r["id"], "module_id": r["module_id"],
             "peak_temp_c": 60.0, "baseline_temp_c": 48.0, "delta_t_c": 12.0}
            for r in recs]
    (site / "analysis" / "solar_detections.json").write_text(json.dumps(dets), encoding="utf-8")
    tracks = {"summary": {}, "tracks": [
        {"track_id": "T1", "detection_ids": ["m1", "m2", "m3"], "n_observations": 3},
        {"track_id": "T2", "detection_ids": ["s1"], "n_observations": 1},
        {"track_id": "T3", "detection_ids": ["s2"], "n_observations": 1},
        {"track_id": "T4", "detection_ids": ["w1"], "n_observations": 1},
        {"track_id": "T5", "detection_ids": ["w2"], "n_observations": 1},
        {"track_id": "T6", "detection_ids": ["r1"], "n_observations": 1},
        {"track_id": "T7", "detection_ids": ["r2"], "n_observations": 1},
    ]}
    (site / "analysis" / "frame_tracks.json").write_text(json.dumps(tracks), encoding="utf-8")
    (site / "analysis" / "summary.json").write_text(json.dumps({
        "count_stability": {"count_tight": 5, "count_at_tolerance": 4, "count_loose": 3}}),
        encoding="utf-8")
    (site / "analysis" / "detect_summary.json").write_text(json.dumps({
        "model_versions": ["hotspot_unet-0.4.0-candidate"],
        "extractor_versions": ["0.1.0-candidate"],
        "frame_matching": {"n_tracks": 6, "params": {"max_distance_m": 0.5}}}),
        encoding="utf-8")
    adj = {"adjudications": {
        "m1": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot", "module_id": "f1:r0m0"},
        "s1": {"verdict": "rejected", "verdict_class": None, "module_id": "f1:r3m4"},
        "w2": {"verdict": "confirmed", "verdict_class": "bypass_diode", "module_id": "f6:r1m2"},
    }}
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    queue = {"trigger": "evaluation_holdout_draw_order", "items": [
        {"draw_position": 0, "module_id": "f1:r0m0"},
        {"draw_position": 1, "module_id": "f1:r3m4"},
        {"draw_position": 2, "module_id": "f4:r3m4"},   # unreviewed: the prefix stops here
    ]}
    (site / "review_queue" / "queue.json").write_text(json.dumps(queue), encoding="utf-8")
    return site


# --------------------------------------------------------------------------
# the primitives
# --------------------------------------------------------------------------

def test_count_clusters_single_linkage():
    pts = [(0, 0), (1.5, 0), (3.0, 0), (10, 10)]
    assert count_clusters(pts, 2.0) == 2      # 0-1.5-3.0 chain, and the far one
    assert count_clusters(pts, 1.0) == 4
    assert count_clusters([], 2.0) == 0


def test_wilson_reproduces_the_holdout_interval():
    """36 of 293: 12.3 % [9.0 %, 16.5 %] — the figure the review measured."""
    p, lo, hi = wilson(36, 293)
    assert p == pytest.approx(0.1229, abs=1e-3)
    assert lo == pytest.approx(0.090, abs=1e-3)
    assert hi == pytest.approx(0.165, abs=1e-3)
    assert wilson(0, 0)[1:] == (0.0, 1.0)


def test_model_class_prefers_the_detectors_own_label():
    assert model_class({"class_slug": "bypass_diode", "model_class_slug": "warm_cell_monitor"}) == "warm_cell_monitor"
    assert model_class({"class_slug": "single_cell_hotspot"}) == "single_cell_hotspot"


# --------------------------------------------------------------------------
# the census
# --------------------------------------------------------------------------

@pytest.fixture
def census(tmp_path) -> Census:
    return compute_census(_site(tmp_path))


def test_rows_are_by_model_class_with_an_observation_count_and_a_location_range(census):
    by = census.by_slug()
    assert set(by) == {"multi_cell_hotspot", "single_cell_hotspot"}
    m, s = by["multi_cell_hotspot"], by["single_cell_hotspot"]
    assert (m.observations, m.locations_low, m.locations_high) == (3, 1, 1)
    assert (s.observations, s.locations_low, s.locations_high) == (2, 2, 2)


def test_the_confirmed_column_counts_distinct_tracks_not_records(census):
    m = census.by_slug()["multi_cell_hotspot"]
    assert m.confirmed == 1               # three records, one track, one verdict


def test_the_monitor_class_is_its_own_line_and_outside_every_total(census):
    assert census.monitor is not None and census.monitor.is_monitor
    assert census.monitor.observations == 2      # w1 + the re-labelled w2 (MODEL class)
    assert census.monitor.confirmed == 0         # w2 was confirmed AS bypass_diode, not as a warm cell
    assert census.observations == 5              # 3 multi + 2 single; no monitor, no reject
    assert (census.locations_low, census.locations_high) == (3, 3)
    assert census.confirmed == 1


def test_reject_severity_records_are_counted_nowhere(census):
    """Both shapes: severity Reject, and a MODEL class that is the artifact
    class even though an inspector's re-label changed the severity."""
    assert "reflection_artifact" not in census.by_slug()
    assert census.inputs["records_reject"] == 2
    assert census.observations + census.monitor.observations == 7
    assert census.by_slug()["multi_cell_hotspot"].observations == 3   # r2 is not a 4th


def test_an_inspector_only_class_is_listed_as_review_only_never_as_a_detector_count(census):
    assert [(r.slug, r.confirmed) for r in census.review_only] == [("bypass_diode", 1)]
    assert "bypass_diode" not in census.by_slug()


def test_precision_is_from_the_holdout_prefix_and_too_few_is_not_statable(census):
    """Two reviewed members before the first gap: n = 2, nothing statable, so
    no estimated-real range anywhere and the qualifier says why."""
    assert census.inputs["holdout_reviewed"] == 2
    assert census.overall is not None and census.overall.n == 2
    assert not census.overall.statable
    assert all(not p.statable for p in census.precision)
    assert all(r.est_low is None for r in census.rows)
    assert census.est_low is None
    assert any("too few to state a precision" in q for q in census.qualifiers)


def test_without_a_holdout_queue_there_is_no_precision_at_all(tmp_path):
    site = _site(tmp_path)
    q = json.loads((site / "review_queue" / "queue.json").read_text(encoding="utf-8"))
    q["trigger"] = "hotspots_first_delta_t_ranked"
    (site / "review_queue" / "queue.json").write_text(json.dumps(q), encoding="utf-8")
    c = compute_census(site)
    assert c.overall is None and c.precision == []
    assert any("No random-sample review" in q for q in c.qualifiers)


def test_a_statable_precision_yields_an_estimated_real_range(tmp_path):
    """Pad the holdout to n >= 100 with 90 rejected + 10 confirmed single-cell
    members: 10 % [~5.5, ~17.4] on n=100; the class row gets the class rate and
    the multi-cell row (n=1) falls back to the overall rate, marked as such."""
    site = _site(tmp_path)
    recs = json.loads((site / "analysis" / "anomalies.json").read_text(encoding="utf-8"))
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    q = json.loads((site / "review_queue" / "queue.json").read_text(encoding="utf-8"))
    items = [it for it in q["items"] if it["draw_position"] < 2]
    for i in range(100):
        mid = f"h{i}:r0m0"
        recs.append(_rec(f"h{i}", mid, "single_cell_hotspot", 300 + 5 * i, 0.0,
                         severity="Medium-High"))
        adj["adjudications"][f"h{i}"] = {
            "verdict": "confirmed" if i < 10 else "rejected",
            "verdict_class": "single_cell_hotspot" if i < 10 else None,
            "module_id": mid}
        items.append({"draw_position": 2 + i, "module_id": mid})
    (site / "analysis" / "anomalies.json").write_text(json.dumps(recs), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    (site / "review_queue" / "queue.json").write_text(
        json.dumps({"trigger": q["trigger"], "items": items}), encoding="utf-8")
    c = compute_census(site)
    assert c.overall.statable and c.overall.n == 102
    single = c.by_slug()["single_cell_hotspot"]
    multi = c.by_slug()["multi_cell_hotspot"]
    assert single.est_basis.startswith("class rate")
    # multi-cell: 1 location x the overall rate rounds to 0, below its 1
    # confirmed location, so the estimate is the confirmed floor
    assert multi.est_basis == "confirmed floor" and (multi.est_low, multi.est_high) == (1, 1)
    assert single.est_low is not None and single.est_low <= single.est_high
    assert c.est_low is not None and c.est_low <= c.est_high
    assert any("were confirmed real on review" in q for q in c.qualifiers)


def test_the_qualifiers_always_carry_recall_the_stamp_and_the_denominator_refusal(census):
    text = " ".join(census.qualifiers)
    assert "No recall measurement exists" in text
    assert "not established" in text                       # no percentage of the array
    assert "hotspot_unet-0.4.0-candidate" in text            # the version stamp
    assert "excluded from every total" in text               # the monitor line
    assert "found by review only" in text                    # the inspector-only class
    assert census.version_stamp.startswith("hotspot_unet-0.4.0-candidate")
    assert f"{LOCATION_TOL_LOW_M:g} m" in census.method and f"{LOCATION_TOL_HIGH_M:g} m" in census.method


def test_a_reviewed_member_after_the_first_gap_does_not_count(tmp_path):
    """The holdout is the fully-reviewed PREFIX of the draw order. A reviewed
    member beyond the first gap is training data, whatever the file order."""
    site = _site(tmp_path)
    recs = json.loads((site / "analysis" / "anomalies.json").read_text(encoding="utf-8"))
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    q = json.loads((site / "review_queue" / "queue.json").read_text(encoding="utf-8"))
    recs.append(_rec("g1", "f9:r0m0", "single_cell_hotspot", 150.0, 0.0, severity="Medium-High"))
    adj["adjudications"]["g1"] = {"verdict": "confirmed", "verdict_class": "single_cell_hotspot",
                                  "module_id": "f9:r0m0"}
    q["items"].append({"draw_position": 3, "module_id": "f9:r0m0"})   # reviewed, AFTER the gap at 2
    q["items"].reverse()                                                # file order must not matter
    (site / "analysis" / "anomalies.json").write_text(json.dumps(recs), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    (site / "review_queue" / "queue.json").write_text(json.dumps(q), encoding="utf-8")
    c = compute_census(site)
    assert c.inputs["holdout_reviewed"] == 2
    assert c.overall.confirmed == 1 and c.overall.n == 2


def test_an_unsure_member_extends_the_prefix_but_is_not_in_n(tmp_path):
    site = _site(tmp_path)
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    adj["adjudications"]["s2"] = {"verdict": "unsure", "verdict_class": None, "module_id": "f4:r3m4"}
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    c = compute_census(site)
    assert c.inputs["holdout_reviewed"] == 3
    assert c.overall.n == 2 and c.overall.unsure == 1


def test_a_confirmed_reflection_artifact_verdict_is_not_a_confirmed_defect(tmp_path):
    """holdout.training_label: confirmed/reflection_artifact is an artifact
    whatever the verdict field says. 17 such verdicts exist on block 087."""
    site = _site(tmp_path)
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    adj["adjudications"]["s2"] = {"verdict": "confirmed", "verdict_class": "reflection_artifact",
                                  "module_id": "f4:r3m4"}
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    c = compute_census(site)
    assert c.by_slug()["single_cell_hotspot"].confirmed == 0
    assert c.overall.n == 3 and c.overall.confirmed == 1      # it counts as a MISS in the sample
    assert all(r.slug != "reflection_artifact" for r in c.review_only)
    assert c.inputs["records_confirmed_as_artifact"] == 1


def test_two_verdicts_on_one_track_confirm_it_once(tmp_path):
    site = _site(tmp_path)
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    adj["adjudications"]["m2"] = {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot",
                                  "module_id": "f2:r0m0"}
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    assert compute_census(site).by_slug()["multi_cell_hotspot"].confirmed == 1


def test_the_confirmed_column_follows_the_inspectors_class_not_the_models(tmp_path):
    """A warm-cell detection an inspector confirmed as multi-cell is a
    confirmed multi-cell location, on the multi-cell row — never on the
    no-action line and never counted under the class the inspector overruled."""
    site = _site(tmp_path)
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    adj["adjudications"]["w1"] = {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot",
                                  "module_id": "f5:r1m1"}
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    c = compute_census(site)
    assert c.by_slug()["multi_cell_hotspot"].confirmed == 2     # m1's track + w1's track
    assert c.monitor.confirmed == 0
    assert c.monitor.observations == 2                          # the MODEL still said warm cell


def test_without_frame_tracks_the_upper_bound_is_absent_not_the_raw_count(tmp_path):
    site = _site(tmp_path)
    (site / "analysis" / "frame_tracks.json").unlink()
    c = compute_census(site)
    assert all(r.locations_high is None for r in c.rows)
    assert c.locations_high is None and c.est_low is None
    assert c.inputs["tracks_available"] is False
    assert any("no frame-to-frame tracks" in q for q in c.qualifiers)
    assert f"{LOCATION_TOL_LOW_M:g} m de-duplication distance only" in c.method


def _pad_holdout(site, n_conf: int, n_rej: int):
    recs = json.loads((site / "analysis" / "anomalies.json").read_text(encoding="utf-8"))
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    q = json.loads((site / "review_queue" / "queue.json").read_text(encoding="utf-8"))
    items = [it for it in q["items"] if it["draw_position"] < 2]
    for i in range(n_conf + n_rej):
        mid = f"h{i}:r0m0"
        recs.append(_rec(f"h{i}", mid, "single_cell_hotspot", 300 + 5 * i, 0.0,
                         severity="Medium-High"))
        adj["adjudications"][f"h{i}"] = {
            "verdict": "confirmed" if i < n_conf else "rejected",
            "verdict_class": "single_cell_hotspot" if i < n_conf else None,
            "module_id": mid}
        items.append({"draw_position": 2 + i, "module_id": mid})
    (site / "analysis" / "anomalies.json").write_text(json.dumps(recs), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    (site / "review_queue" / "queue.json").write_text(
        json.dumps({"trigger": q["trigger"], "items": items}), encoding="utf-8")


@pytest.mark.parametrize("extra,statable", [(97, False), (98, True)])   # + the 2 fixture verdicts
def test_the_overall_rate_is_stated_at_exactly_one_hundred(tmp_path, extra, statable):
    site = _site(tmp_path)
    _pad_holdout(site, 10, extra - 10)
    c = compute_census(site)
    assert c.overall.n == 2 + extra
    assert c.overall.statable is statable
    assert (c.est_low is None) is (not statable)


def test_estimated_real_is_the_location_range_times_the_interval(tmp_path):
    site = _site(tmp_path)
    _pad_holdout(site, 10, 90)
    c = compute_census(site)
    single = c.by_slug()["single_cell_hotspot"]
    p = {r.slug: r for r in c.precision}["single_cell_hotspot"]
    _, lo, hi = wilson(p.confirmed, p.n)
    raw_lo, raw_hi = round(single.locations_low * lo), round(single.locations_high * hi)
    assert raw_hi >= single.confirmed                      # the floor only lifts the low end here
    assert (single.est_low, single.est_high) == (max(raw_lo, single.confirmed), raw_hi)
    assert single.est_basis == ("class rate, floored at confirmed" if raw_lo < single.confirmed
                                else "class rate")
    multi = c.by_slug()["multi_cell_hotspot"]
    raw_lo, raw_hi = (round(multi.locations_low * c.overall.lo),
                      round(multi.locations_high * c.overall.hi))
    assert raw_hi < multi.confirmed                        # 1 location x ~17 % rounds to 0
    assert (multi.est_low, multi.est_high) == (multi.confirmed, multi.confirmed)
    assert multi.est_basis == "confirmed floor"
    assert (c.est_low, c.est_high) == (single.est_low + multi.est_low,
                                       single.est_high + multi.est_high)
    assert any("part of that estimated range, not additional" in q for q in c.qualifiers)


def test_the_estimate_is_floored_at_the_confirmed_count(tmp_path):
    """A location an analyst confirmed is real whatever the sample rate says,
    so the estimated-real range can never sit below the confirmed count."""
    site = _site(tmp_path)
    _pad_holdout(site, 2, 98)                      # 2 % overall: a tiny estimate
    adj = json.loads((site / "review_queue" / "adjudications.json").read_text(encoding="utf-8"))
    for rid, mid in (("m2", "f2:r0m0"), ("s2", "f4:r3m4")):
        pass
    (site / "review_queue" / "adjudications.json").write_text(json.dumps(adj), encoding="utf-8")
    c = compute_census(site)
    multi = c.by_slug()["multi_cell_hotspot"]
    assert multi.confirmed == 1
    assert multi.est_low >= multi.confirmed and multi.est_high >= multi.confirmed
    assert "floor" in multi.est_basis
    assert c.est_low >= c.confirmed
    assert any("raised to the confirmed count" in q for q in c.qualifiers)


def test_census_from_entries_is_confirmed_only_and_says_so():
    class E:
        def __init__(self, c): self.verdict_class = c
    c = census_from_entries([E("multi_cell_hotspot"), E("multi_cell_hotspot"), E("bypass_diode")])
    assert {r.slug: r.confirmed for r in c.rows} == {"multi_cell_hotspot": 2, "bypass_diode": 1}
    assert c.overall is None and c.monitor is None
    assert c.kind == "confirmed_only"
    assert any("inspector-confirmed entries only" in q for q in c.qualifiers)
