from __future__ import annotations

"""Tests for tnv.review_queue — active-learning capture (Workstream B1).

capture_review_queue reads the analysis/ artifacts a real detect+analyze run
writes (detect_summary.json for the publishability gate, anomalies.json for the
detections, solar_detections.json for enrichment) and, when the run is
unpublishable, writes review_queue/queue.json ranked by |ΔT|. These tests build
those artifacts by hand (no ML) and assert the capture / no-capture forks and the
round-trip.
"""

import json
from pathlib import Path

import pytest

from tnv.review_queue import (
    ADJUDICATIONS_FILENAME,
    WITHHELD_CAPTURE_REASON,
    REVIEW_QUEUE_FILENAME,
    TRIGGER_ALL_DELTA_T_RANKED,
    REJECTION_REASONS,
    ReviewItem,
    _bbox_crop_px,
    _frame_name,
    _is_withheld_from_deliverable,
    capture_review_queue,
    load_adjudications,
    load_review_queue,
    save_adjudications,
    summarize_adjudications,
    summarize_verdicts,
)


def _analysis_dir(site_dir: Path) -> Path:
    d = site_dir / "analysis"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_detect_summary(site_dir: Path, *, unpublishable: bool, reasons=None) -> None:
    (_analysis_dir(site_dir) / "detect_summary.json").write_text(
        json.dumps({"unpublishable": unpublishable, "unpublishable_reasons": reasons or []}),
        encoding="utf-8",
    )


def _anom(id_, delta_t, **extra) -> dict:
    base = {
        "id": id_,
        "lat": 31.9,
        "lon": -102.1,
        "delta_t_c": delta_t,
        "class_slug": "single_cell_hotspot",
        "class_name": "Single-cell hotspot",
        "severity": "medium",
        "confidence": 0.42,
        "recommended_action": "inspect",
        "production_derate": 0.0,
        "address": "INV-03 / STR-12 / MOD-08",
        "rgb_thumbnail": f"thumbs/{id_}_rgb.png",
        "thermal_thumbnail": f"thumbs/{id_}_t.png",
        "priority": "P2",
    }
    base.update(extra)
    return base


def _write_anomalies(site_dir: Path, anomalies: list[dict]) -> None:
    (_analysis_dir(site_dir) / "anomalies.json").write_text(
        json.dumps(anomalies, indent=2), encoding="utf-8"
    )


def _site(tmp_path: Path, short_id="permian-a") -> Path:
    (tmp_path / "site.toml").write_text(
        f'[site]\nshort_id = "{short_id}"\nname = "Permian A"\n', encoding="utf-8"
    )
    return tmp_path


# --------------------------------------------------------------------------- #
# no-capture forks
# --------------------------------------------------------------------------- #

def _decisions(loaded):
    """Decision content only, dropping the `decided_at_utc` stamp.

    `save_adjudications` records a per-verdict decision time (2026-08-22). These
    tests are about the HUMAN JUDGEMENT surviving, so they compare the judgement
    rather than the whole record — which also stops them breaking on the next
    additive field.
    """
    return {
        did: {k: v for k, v in entry.items() if k != "decided_at_utc"}
        for did, entry in (loaded or {}).items()
    }


def test_publishable_run_captures_nothing(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=False)
    _write_anomalies(site, [_anom("a1", 6.0)])
    assert capture_review_queue(site) is None
    assert not (site / "review_queue").exists()


def test_no_detect_summary_captures_nothing(tmp_path):
    # Terra / hand-crafted path — no in-house model to gate => publishable.
    site = _site(tmp_path)
    _write_anomalies(site, [_anom("a1", 6.0)])
    assert capture_review_queue(site) is None


def test_unpublishable_but_no_anomalies_captures_nothing(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["model not -prod"])
    _write_anomalies(site, [])
    assert capture_review_queue(site) is None


# --------------------------------------------------------------------------- #
# capture
# --------------------------------------------------------------------------- #

def test_unpublishable_run_writes_ranked_queue(tmp_path):
    site = _site(tmp_path, short_id="permian-a")
    _write_detect_summary(
        site, unpublishable=True, reasons=["model version 0.4.0 is not -prod"]
    )
    # Deliberately out of ΔT order; one negative (cooler) to prove abs() ranking.
    _write_anomalies(site, [
        _anom("mild", 2.5),
        _anom("hot", 8.1),
        _anom("cool", -9.4),
    ])

    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")

    assert out == site / "review_queue" / REVIEW_QUEUE_FILENAME
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["site_short_id"] == "permian-a"
    assert data["captured_at_utc"] == "2026-07-21T00:00:00+00:00"
    assert data["trigger"] == TRIGGER_ALL_DELTA_T_RANKED
    assert data["unpublishable_reasons"] == ["model version 0.4.0 is not -prod"]
    # Ranked by |ΔT| desc: -9.4, 8.1, 2.5
    assert [it["detection_id"] for it in data["items"]] == ["cool", "hot", "mild"]
    # B1 captures only — no verdict yet.
    assert all(it["verdict"] is None and it["verdict_class"] is None for it in data["items"])
    # Human-facing fields carried through.
    first = data["items"][0]
    assert first["class_slug"] == "single_cell_hotspot"
    assert first["thermal_thumbnail"] == "thumbs/cool_t.png"


def test_enrichment_joined_from_solar_detections(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("d1", 7.0)])
    (_analysis_dir(site) / "solar_detections.json").write_text(
        json.dumps([{
            "detection_id": "d1",
            "peak_temp_c": 54.2,
            "baseline_temp_c": 47.2,
            "pattern_hint": "single_cell",
            "model_version": "0.4.0",
            "head_key": "hotspot",
        }]),
        encoding="utf-8",
    )

    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    item = json.loads(out.read_text(encoding="utf-8"))["items"][0]
    assert item["peak_temp_c"] == 54.2
    assert item["baseline_temp_c"] == 47.2
    assert item["pattern_hint"] == "single_cell"
    assert item["model_version"] == "0.4.0"
    assert item["head_key"] == "hotspot"


def test_missing_enrichment_leaves_none(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("d1", 7.0)])  # no solar_detections.json
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    item = json.loads(out.read_text(encoding="utf-8"))["items"][0]
    assert item["peak_temp_c"] is None
    assert item["pattern_hint"] is None


# --------------------------------------------------------------------------- #
# round-trip
# --------------------------------------------------------------------------- #

def test_load_review_queue_round_trips(tmp_path):
    site = _site(tmp_path, short_id="permian-a")
    _write_detect_summary(site, unpublishable=True, reasons=["r1"])
    _write_anomalies(site, [_anom("a1", 5.0), _anom("a2", 9.0)])
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")

    q = load_review_queue(site)
    assert q is not None
    assert q.site_short_id == "permian-a"
    assert q.unpublishable_reasons == ["r1"]
    assert [it.detection_id for it in q.items] == ["a2", "a1"]  # |ΔT| ranked


def test_load_review_queue_tolerates_unknown_item_keys(tmp_path):
    # A queue written by a newer schema (extra item key) still loads.
    site = _site(tmp_path)
    qdir = site / "review_queue"
    qdir.mkdir(parents=True)
    (qdir / REVIEW_QUEUE_FILENAME).write_text(json.dumps({
        "schema_version": 99,
        "site_short_id": "x",
        "captured_at_utc": "2026-07-21T00:00:00+00:00",
        "trigger": TRIGGER_ALL_DELTA_T_RANKED,
        "unpublishable_reasons": [],
        "items": [{"detection_id": "a1", "delta_t_c": 3.0, "future_field": "ignored"}],
    }), encoding="utf-8")

    q = load_review_queue(site)
    assert q is not None
    assert len(q.items) == 1
    assert q.items[0].detection_id == "a1"


def test_load_review_queue_absent_returns_none(tmp_path):
    assert load_review_queue(tmp_path) is None


def test_load_review_queue_skips_item_missing_required_field(tmp_path):
    # A half-written / schema-drifted item (no delta_t_c) must not crash the read.
    site = _site(tmp_path)
    qdir = site / "review_queue"
    qdir.mkdir(parents=True)
    (qdir / REVIEW_QUEUE_FILENAME).write_text(json.dumps({
        "schema_version": 1,
        "site_short_id": "x",
        "captured_at_utc": "2026-07-21T00:00:00+00:00",
        "trigger": TRIGGER_ALL_DELTA_T_RANKED,
        "unpublishable_reasons": [],
        "items": [
            {"detection_id": "ok", "delta_t_c": 3.0},
            {"detection_id": "broken"},  # missing required delta_t_c
        ],
    }), encoding="utf-8")

    q = load_review_queue(site)
    assert q is not None
    assert [it.detection_id for it in q.items] == ["ok"]  # broken item skipped, no crash


# --------------------------------------------------------------------------- #
# malformed-input hardening
# --------------------------------------------------------------------------- #

def test_nan_delta_t_does_not_poison_ranking(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    # json.loads accepts the bare NaN token; it must be neutralised to 0.0, not
    # left to produce a non-deterministic sort.
    (_analysis_dir(site) / "anomalies.json").write_text(
        '[{"id": "nan", "delta_t_c": NaN}, {"id": "hot", "delta_t_c": 9.0}]',
        encoding="utf-8",
    )
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    items = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert items[0]["detection_id"] == "hot"  # real signal ranks above the NaN
    assert items[1]["delta_t_c"] == 0.0       # NaN coerced to 0.0


def test_non_dict_anomaly_list_captures_nothing(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    (_analysis_dir(site) / "anomalies.json").write_text("[1, 2, 3]", encoding="utf-8")
    assert capture_review_queue(site) is None
    assert not (site / "review_queue").exists()


# --------------------------------------------------------------------------- #
# adjudications (B2 durable store)
# --------------------------------------------------------------------------- #

def test_adjudications_round_trip(tmp_path):
    site = _site(tmp_path, short_id="permian-a")
    verdicts = {
        "d1": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"},
        "d2": {"verdict": "rejected", "verdict_class": None},
    }
    out = save_adjudications(site, verdicts, updated_at_utc="2026-07-21T00:00:00+00:00")
    assert out == site / "review_queue" / ADJUDICATIONS_FILENAME

    loaded = load_adjudications(site)
    assert _decisions(loaded) == verdicts
    # And every verdict carries the decision time the save stamped.
    assert all(e.get("decided_at_utc") == "2026-07-21T00:00:00+00:00"
               for e in loaded.values())
    # site_short_id stamped from site.toml when not passed explicitly.
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["site_short_id"] == "permian-a"


def test_adjudications_absent_returns_empty(tmp_path):
    assert load_adjudications(tmp_path) == {}


def test_adjudications_survive_a_queue_recapture(tmp_path):
    # The whole point of the separate file: re-running capture (which overwrites
    # queue.json) must NOT clobber the human verdicts.
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("d1", 6.0)])
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    save_adjudications(site, {"d1": {"verdict": "confirmed", "verdict_class": "pid"}},
                       updated_at_utc="2026-07-21T00:00:00+00:00")

    # Re-run capture — queue.json is rewritten.
    capture_review_queue(site, captured_at_utc="2026-07-21T01:00:00+00:00")

    assert _decisions(load_adjudications(site)) == {"d1": {"verdict": "confirmed", "verdict_class": "pid"}}


def test_anomaly_class_catalog_from_config():
    from tnv.classify import anomaly_class_catalog

    catalog = anomaly_class_catalog()
    slugs = [slug for slug, _label in catalog]
    # Canonical IEC classes from config/iec_thresholds.toml + the fallback.
    assert "single_cell_hotspot" in slugs
    assert "bypass_diode" in slugs
    assert "pid" in slugs
    assert "unclassified" in slugs  # human-review fallback appended
    # (slug, label) pairs, labels non-empty.
    assert all(isinstance(s, str) and isinstance(l, str) and l for s, l in catalog)


# --------------------------------------------------------------------------- #
# adjudication summary (de-risk readout)
# --------------------------------------------------------------------------- #

def test_summarize_verdicts_counts_precision_and_trainability():
    verdicts = {
        "a": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"},  # trainable
        "b": {"verdict": "confirmed", "verdict_class": "pid"},                  # unmappable
        "c": {"verdict": "rejected", "verdict_class": None},
        "d": {"verdict": "unsure", "verdict_class": None},
    }
    s = summarize_verdicts(verdicts, total=10)
    assert s.total == 10
    assert s.adjudicated == 4
    assert s.confirmed == 2
    assert s.rejected == 1
    assert s.unsure == 1
    assert s.unadjudicated == 6
    assert s.precision == 2 / 3  # confirmed / (confirmed + rejected)
    assert s.trainable == 1      # only single_cell_hotspot maps
    assert s.unmappable == 1     # pid has no gold-set target


def test_summarize_verdicts_precision_none_until_decided():
    s = summarize_verdicts({"a": {"verdict": "unsure", "verdict_class": None}}, total=3)
    assert s.precision is None  # no confirmed/rejected yet
    assert s.adjudicated == 1


def test_summarize_verdicts_empty():
    s = summarize_verdicts({}, total=5)
    assert s.confirmed == s.rejected == s.unsure == 0
    assert s.unadjudicated == 5
    assert s.precision is None


def test_summarize_adjudications_from_disk(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("a", 6.0), _anom("b", 9.0), _anom("c", 3.0)])
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    save_adjudications(site, {
        "a": {"verdict": "confirmed", "verdict_class": "bypass_diode"},
        "b": {"verdict": "rejected", "verdict_class": None},
    }, updated_at_utc="2026-07-21T00:00:00+00:00")

    s = summarize_adjudications(site)
    assert s is not None
    assert s.total == 3
    assert s.confirmed == 1 and s.rejected == 1
    assert s.precision == 0.5
    assert s.trainable == 1  # bypass_diode -> diode


def test_summarize_adjudications_no_queue_returns_none(tmp_path):
    assert summarize_adjudications(tmp_path) is None


# --------------------------------------------------------------------------- #
# top-N cap (keeps the queue hand-adjudicatable; never a silent truncation)
# --------------------------------------------------------------------------- #

def test_capture_caps_to_top_n_by_delta_t(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [
        _anom("mild", 2.0), _anom("hot", 9.0), _anom("warm", 5.0), _anom("cool", -8.0),
    ])
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00", max_items=2)
    d = json.loads(out.read_text(encoding="utf-8"))
    # Only the top-2 by |ΔT| are kept: hot(9), cool(8).
    assert [it["detection_id"] for it in d["items"]] == ["hot", "cool"]
    assert d["total_flagged"] == 4      # full flagged count recorded (not silent)
    assert d["max_items"] == 2
    assert len(d["items"]) == 2


def test_capture_uncapped_when_under_cap(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("a", 3.0), _anom("b", 9.0)])
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00", max_items=500)
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["total_flagged"] == 2
    assert len(d["items"]) == 2  # nothing dropped


def test_capture_max_items_none_keeps_everything(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom(f"a{i}", float(i)) for i in range(1, 6)])
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00", max_items=None)
    d = json.loads(out.read_text(encoding="utf-8"))
    assert len(d["items"]) == 5
    assert d["total_flagged"] == 5
    assert d["max_items"] is None


def test_capped_queue_round_trips_and_reports_capped(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom(f"a{i}", float(i)) for i in range(1, 6)])
    capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00", max_items=3)
    q = load_review_queue(site)
    assert q is not None
    assert len(q.items) == 3
    assert q.total_flagged == 5
    assert q.max_items == 3
    assert q.capped is True


def test_load_pre_cap_queue_defaults_total_flagged(tmp_path):
    # A queue file written before the cap existed has no total_flagged; it kept
    # everything, so total_flagged must default to the item count (not 0).
    site = _site(tmp_path)
    qdir = site / "review_queue"
    qdir.mkdir(parents=True)
    (qdir / REVIEW_QUEUE_FILENAME).write_text(json.dumps({
        "schema_version": 1, "site_short_id": "x", "captured_at_utc": "t",
        "trigger": TRIGGER_ALL_DELTA_T_RANKED, "unpublishable_reasons": [],
        "items": [{"detection_id": "a", "delta_t_c": 3.0},
                  {"detection_id": "b", "delta_t_c": 5.0}],
    }), encoding="utf-8")
    q = load_review_queue(site)
    assert q.total_flagged == 2  # == len(items), not 0
    assert q.capped is False


# --------------------------------------------------------------------------- #
# soiling deprioritization (hotspots surface first)
# --------------------------------------------------------------------------- #

def test_soiling_ranked_below_hotspots(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    # A HOTTER soiling (ΔT 20) and a cooler hotspot (ΔT 12): the hotspot must still
    # rank first — soiling is deprioritized regardless of ΔT.
    _write_anomalies(site, [
        _anom("soil", 20.0, class_slug="soiling"),
        _anom("hot", 12.0, class_slug="single_cell_hotspot"),
    ])
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    ids = [i["detection_id"] for i in json.loads(out.read_text(encoding="utf-8"))["items"]]
    assert ids == ["hot", "soil"]


def test_cap_keeps_hotspots_over_hotter_soiling(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [
        _anom("soil1", 30.0, class_slug="soiling"),
        _anom("soil2", 25.0, class_slug="soiling"),
        _anom("hot", 11.0, class_slug="single_cell_hotspot"),
    ])
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00", max_items=1)
    items = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert [i["detection_id"] for i in items] == ["hot"]  # hotspot wins the single slot


# --------------------------------------------------------------------------
# The defect marker's coordinates (2026-08-12)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("stored,expected", [
    ([40, 50, 90, 110], [40, 50, 90, 110]),
    ((40, 50, 90, 110), [40, 50, 90, 110]),      # tuple from a fresh record
    ([40.0, 50.9, 90.2, 110.0], [40, 50, 90, 110]),  # floats via JSON
])
def test_a_well_formed_bbox_survives_the_round_trip(stored, expected):
    assert _bbox_crop_px(stored) == expected


@pytest.mark.parametrize("stored", [
    None, [], [40, 50, 90], [40, 50, 90, 110, 7],   # absent / wrong arity
    [90, 50, 40, 110],                              # inverted x
    [40, 110, 90, 50],                              # inverted y
    [40, 50, 40, 110],                              # zero width
    ["40", 50, 90, 110],                            # string from hand-edited JSON
    [True, 50, 90, 110],                            # bool is not a coordinate
    [float("nan"), 50, 90, 110],
    "40,50,90,110",
    {"x0": 40},
])
def test_a_malformed_bbox_becomes_none_not_a_partial_box(stored):
    """🔴 None renders as "not recorded"; a partial or nonsense box would be
    DRAWN, pointing the adjudicator at a feature the model never flagged."""
    assert _bbox_crop_px(stored) is None


def test_the_bbox_reaches_the_queue_item(tmp_path):
    """End-to-end: solar_detections.json enrichment -> ReviewItem."""
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("d1", 14.0, class_slug="single_cell_hotspot")])
    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps([{"detection_id": "d1", "defect_bbox_crop_px": [41, 57, 96, 118]}]),
        encoding="utf-8",
    )
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    items = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert items[0]["defect_bbox_crop_px"] == [41, 57, 96, 118]


def test_a_run_without_the_field_still_captures(tmp_path):
    """Every detection on disk predates this field; none may be lost over it."""
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("d1", 14.0, class_slug="single_cell_hotspot")])
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    items = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert len(items) == 1
    assert items[0]["defect_bbox_crop_px"] is None


# --------------------------------------------------------------------------
# The source-frame pointer (2026-08-12)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("stored,expected", [
    ("DJI_20260811141930_0001_T.JPG", "DJI_20260811141930_0001_T.JPG"),
    ("  DJI_0001_T.JPG  ", "DJI_0001_T.JPG"),
    ("", None),
    (None, None),
    (12345, None),
    ("D:/DCIM/x/DJI_0001_T.JPG", None),      # absolute path
    ("subdir/DJI_0001_T.JPG", None),         # relative path
    (r"..\..\windows\system32\x.jpg", None), # traversal
])
def test_only_a_bare_filename_survives(stored, expected):
    """The stored value is a basename by construction. Anything carrying a
    separator must not reach a file-opening affordance in the GUI."""
    assert _frame_name(stored) == expected


def test_the_source_frame_name_reaches_the_queue_item(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("d1", 14.0, class_slug="single_cell_hotspot")])
    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps([{"detection_id": "d1",
                     "source_frame_name": "DJI_20260811141930_0001_T.JPG"}]),
        encoding="utf-8",
    )
    out = capture_review_queue(site, captured_at_utc="2026-07-21T00:00:00+00:00")
    items = json.loads(out.read_text(encoding="utf-8"))["items"]
    assert items[0]["source_frame_name"] == "DJI_20260811141930_0001_T.JPG"


# --------------------------------------------------------------------------
# WHY a detection was rejected (2026-08-12) — a per-gate miss count
# --------------------------------------------------------------------------

def test_rejection_reasons_are_counted_by_reason():
    """Every queued item was `kept` by the gates, so these counts say which gate
    missed what."""
    s = summarize_verdicts({
        "a": {"verdict": "rejected", "rejection_reason": "ground"},
        "b": {"verdict": "rejected", "rejection_reason": "ground"},
        "c": {"verdict": "rejected", "rejection_reason": "shadow"},
        "d": {"verdict": "confirmed", "verdict_class": "single_cell_hotspot"},
    }, total=10)

    assert s.rejected == 3
    assert s.rejected_by_reason == {"ground": 2, "shadow": 1}
    assert s.rejected_without_reason == 0


def test_reasonless_rejections_are_reported_not_hidden():
    """🔴 'no ground rejections' and 'nobody said why' are different facts.
    Folding the second into silence would make the first look measured."""
    s = summarize_verdicts({
        "a": {"verdict": "rejected"},
        "b": {"verdict": "rejected", "rejection_reason": None},
        "c": {"verdict": "rejected", "rejection_reason": "ground"},
    }, total=3)

    assert s.rejected == 3
    assert s.rejected_by_reason == {"ground": 1}
    assert s.rejected_without_reason == 2


def test_an_unknown_reason_is_not_invented_as_a_category():
    """The vocabulary is what makes these comparable to the gates. A typo must
    count as 'no reason', never as a new bucket."""
    s = summarize_verdicts({
        "a": {"verdict": "rejected", "rejection_reason": "grund"},
        "b": {"verdict": "rejected", "rejection_reason": "GROUND"},
    }, total=2)

    assert s.rejected_by_reason == {}
    assert s.rejected_without_reason == 2


def test_a_reason_on_a_non_rejection_is_not_counted():
    """Reasons only mean something on a rejection; one riding along on a
    confirmation must not inflate a gate's miss count."""
    s = summarize_verdicts({
        "a": {"verdict": "confirmed", "verdict_class": "pid",
              "rejection_reason": "ground"},
        "b": {"verdict": "unsure", "rejection_reason": "shadow"},
    }, total=2)

    assert s.rejected_by_reason == {}
    assert s.rejected_without_reason == 0


def test_the_vocabulary_matches_the_detectors_own_gate_reasons():
    """⭐ The alignment IS the feature: an operator 'ground' must be readable as
    'is_ground_crop missed this'. If the gate's words change, this fails."""
    import importlib
    import inspect

    # importlib, not `from ... import detect`: the package re-exports a FUNCTION
    # called `detect`, which shadows the submodule of the same name.
    ml_detect = importlib.import_module("ml.inference.solar.thermal.detect")
    src = inspect.getsource(ml_detect._gated_module_verdict)
    for reason in ("ground", "reflection", "shadow"):
        assert f'"{reason}"' in src, (
            f"REJECTION_REASONS carries {reason!r} to mirror the gate, but the "
            "gate no longer returns it — the two vocabularies have drifted"
        )
    assert set(REJECTION_REASONS) >= {"ground", "reflection", "shadow"}


# --------------------------------------------------------------------------- #
# withheld-finding capture on a PUBLISHABLE run
#
# A run can be publishable while individual findings are withheld (mixed model
# stages, since 2026-08-06). Those withheld findings still need adjudication, and
# capture_review_queue used to return None for the whole run.
# --------------------------------------------------------------------------- #

def _write_solar_detections(site_dir: Path, recs: list[dict]) -> None:
    (_analysis_dir(site_dir) / "solar_detections.json").write_text(
        json.dumps(recs, indent=2), encoding="utf-8"
    )


def _mixed_stage_site(tmp_path: Path, *, unpublishable: bool) -> Path:
    """A run with one -prod finding (delivered) and one -candidate (withheld)."""
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=unpublishable, reasons=["r"] if unpublishable else [])
    _write_anomalies(site, [_anom("shipped", 9.0), _anom("held", 4.0)])
    _write_solar_detections(
        site,
        [
            {"detection_id": "shipped", "model_version": "uniform_anomaly-0.3.0-prod"},
            {"detection_id": "held", "model_version": "hotspot_unet-0.4.0-candidate"},
        ],
    )
    return site


def test_publishable_run_with_withheld_findings_captures_them(tmp_path):
    """The regression this fix exists for: publishable run, withheld finding."""
    site = _mixed_stage_site(tmp_path, unpublishable=False)

    out = capture_review_queue(site)

    assert out is not None, "withheld findings must still reach the review queue"
    queue = load_review_queue(site)
    assert [i.detection_id for i in queue.items] == ["held"]


def test_publishable_run_captures_only_the_withheld_not_the_delivered(tmp_path):
    """The -prod finding went to the customer; it is not what needs labels."""
    site = _mixed_stage_site(tmp_path, unpublishable=False)

    capture_review_queue(site)

    ids = {i.detection_id for i in load_review_queue(site).items}
    assert "shipped" not in ids


def test_publishable_run_with_everything_delivered_still_captures_nothing(tmp_path):
    """No withheld findings => genuinely nothing to learn from => no queue."""
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=False)
    _write_anomalies(site, [_anom("a1", 6.0), _anom("a2", 8.0)])
    _write_solar_detections(
        site,
        [
            {"detection_id": "a1", "model_version": "uniform_anomaly-0.3.0-prod"},
            {"detection_id": "a2", "model_version": "uniform_anomaly-0.3.0-prod"},
        ],
    )

    assert capture_review_queue(site) is None
    assert not (site / "review_queue").exists()


def test_withheld_capture_records_why_the_items_are_there(tmp_path):
    """The run passed the gate, so unpublishable_reasons is empty — the queue must
    still explain itself to the operator rather than showing a blank reason list."""
    site = _mixed_stage_site(tmp_path, unpublishable=False)

    capture_review_queue(site)

    assert load_review_queue(site).unpublishable_reasons == [WITHHELD_CAPTURE_REASON]


def test_unpublishable_run_still_captures_delivered_items_too(tmp_path):
    """Strictly additive: the pre-existing unpublishable path is UNCHANGED, and
    still captures every item rather than filtering to the withheld ones."""
    site = _mixed_stage_site(tmp_path, unpublishable=True)

    capture_review_queue(site)

    ids = {i.detection_id for i in load_review_queue(site).items}
    assert ids == {"shipped", "held"}
    assert load_review_queue(site).unpublishable_reasons == ["r"]


# --------------------------------------------------------------------------- #
# _is_withheld_from_deliverable
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "model_version, expected_withheld",
    [
        ("hotspot_unet-0.4.0-candidate", True),
        ("uniform_anomaly-0.3.0-prod", False),
        ("a-0.1.0-prod+segment:b-0.2.0-prod", False),
        ("a-0.1.0-prod+segment:b-0.2.0-candidate", True),
        ("a-0.1.0-candidate+segment:b-0.2.0-prod", True),
        ("something-shadow", True),
        ("", False),
        (None, False),
    ],
)
def test_is_withheld_from_deliverable(model_version, expected_withheld):
    item = ReviewItem(detection_id="x", delta_t_c=1.0, model_version=model_version)
    assert _is_withheld_from_deliverable(item) is expected_withheld


def test_is_withheld_agrees_with_the_detect_gate_it_delegates_to():
    """Anti-drift. The backend already carries a PORTED copy of this rule; this
    module must not become a third. If someone reimplements the "+"-splitting here
    instead of delegating, this goes red."""
    from tnv.detect import _is_publishable_model_version

    for mv in (
        "a-prod",
        "a-candidate",
        "a-prod+b:c-prod",
        "a-prod+b:c-candidate",
        "a-candidate+b:c-prod",
        "a-0.1.0-prod+segment:b-0.2.0-prod+reject:c-0.1.0-prod",
        "a-0.1.0-prod+segment:b-0.2.0-prod+reject:c-0.1.0-candidate",
        "weird-prod-ish",
        "-prod",
    ):
        item = ReviewItem(detection_id="x", delta_t_c=1.0, model_version=mv)
        assert _is_withheld_from_deliverable(item) is (
            not _is_publishable_model_version(mv)
        ), mv


# --------------------------------------------------------------------------- #
# scaffold reservation
#
# `queue_sort_key` puts unscored items after every scored one, and sub-string
# candidates are deliberately unscored. Block 087 sortie 1 has 5,834 scored
# detections against a cap of 500, so the number of candidates that could reach
# an operator was not "few" — it was ZERO. Emitting a new class without holding
# it a share of the cap ships a feature that provably does nothing.
# --------------------------------------------------------------------------- #

SCAFFOLD_MV = "submodule_geometry-0.1.0-scaffold"
PROD_MV = "uniform_anomaly-0.3.0-prod"


def _scaffold_site(tmp_path, n_scored: int, n_scaffold: int):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    anoms, dets = [], []
    for i in range(n_scored):
        anoms.append(_anom(f"s{i}", 6.0))
        dets.append({"detection_id": f"s{i}", "model_version": PROD_MV,
                     "artifact_score": 0.5})
    for i in range(n_scaffold):
        # Deliberately HOTTER, to prove ordering alone does not save them.
        anoms.append(_anom(f"c{i}", 40.0))
        dets.append({"detection_id": f"c{i}", "model_version": SCAFFOLD_MV})
    _write_anomalies(site, anoms)
    (_analysis_dir(site) / "solar_detections.json").write_text(
        json.dumps(dets), encoding="utf-8")
    return site


def test_scaffold_findings_survive_a_cap_that_would_otherwise_exclude_them(tmp_path):
    """The regression this reservation exists for."""
    site = _scaffold_site(tmp_path, n_scored=600, n_scaffold=50)

    capture_review_queue(site, max_items=100)
    q = load_review_queue(site)

    shown = [i for i in q.items if i.detection_id.startswith("c")]
    assert shown, "scaffold findings were crowded out entirely"
    assert len(shown) == 20, "20% of a 100 cap"
    assert len(q.items) == 100


def test_without_the_reservation_they_would_all_be_lost(tmp_path):
    """Pins the PREMISE rather than trusting a comment for it.

    Sorted purely by the shipped key, not one scaffold item makes the cut — even
    though every one of them is 40 K against the scored items' 6 K. If this ever
    goes green with a non-zero count, the reservation has stopped being load
    bearing and should be reconsidered rather than kept out of habit."""
    from tnv.review_queue import queue_sort_key

    scored = [ReviewItem(detection_id=f"s{i}", delta_t_c=6.0,
                         artifact_score=0.5, model_version=PROD_MV)
              for i in range(600)]
    scaffold = [ReviewItem(detection_id=f"c{i}", delta_t_c=40.0,
                           artifact_score=None, model_version=SCAFFOLD_MV)
                for i in range(50)]

    naive = sorted(scored + scaffold, key=queue_sort_key)[:100]

    assert sum(1 for i in naive if i.detection_id.startswith("c")) == 0


def test_the_counts_are_reported(tmp_path):
    """A new class crowded out is invisible unless the numbers are stated."""
    site = _scaffold_site(tmp_path, n_scored=600, n_scaffold=50)

    capture_review_queue(site, max_items=100)
    q = load_review_queue(site)

    assert q.scaffold_total == 50
    assert q.scaffold_shown == 20


def test_the_reservation_is_a_ceiling_not_a_floor(tmp_path):
    """Fewer scaffold items than the share means the remainder goes back to
    everything else, rather than being held empty."""
    site = _scaffold_site(tmp_path, n_scored=600, n_scaffold=3)

    capture_review_queue(site, max_items=100)
    q = load_review_queue(site)

    assert len([i for i in q.items if i.detection_id.startswith("c")]) == 3
    assert len(q.items) == 100, "the unused reservation is given back"


def test_an_uncapped_queue_keeps_every_scaffold_finding(tmp_path):
    site = _scaffold_site(tmp_path, n_scored=10, n_scaffold=5)

    capture_review_queue(site, max_items=None)
    q = load_review_queue(site)

    assert q.scaffold_total == 5
    assert q.scaffold_shown == 5


@pytest.mark.parametrize(
    "model_version, is_scaffold",
    [
        ("submodule_geometry-0.1.0-scaffold", True),
        # 🔴 The '+'-joined form, which is how EVERY head detection in this
        # codebase stamps itself. A `mv.endswith("-scaffold")` check reads False
        # here and the finding silently loses its reservation — the moment the
        # emitter gains a segmenter component, the class stops reaching anyone
        # again. That mutant survived until this case existed.
        ("submodule_geometry-0.1.0-scaffold+segment:module_segmenter-0.2.0-prod", True),
        ("hotspot_unet-0.4.0-candidate+segment:module_segmenter-0.2.0-prod", False),
        ("uniform_anomaly-0.3.0-prod", False),
        ("", False),
        (None, False),
    ],
)
def test_is_scaffold_matches_any_joined_component(model_version, is_scaffold):
    from tnv.review_queue import _is_scaffold

    item = ReviewItem(detection_id="x", delta_t_c=1.0, model_version=model_version)
    assert _is_scaffold(item) is is_scaffold


# --------------------------------------------------------------------------- #
# adjudicability — crops too fabricated by the warp's edge smear to judge
# --------------------------------------------------------------------------- #

def _sd(did: str, frac):
    return {"detection_id": did, "crop_fabricated_fraction": frac}


def _write_solar_detections(site_dir: Path, records: list[dict]) -> None:
    (_analysis_dir(site_dir) / "solar_detections.json").write_text(
        json.dumps(records), encoding="utf-8"
    )


def test_unmeasured_crop_stays_adjudicable():
    """None FAILS OPEN — the Terra path writes no solar_detections.json at all,
    so excluding unmeasured records would empty those queues entirely."""
    from tnv.review_queue import _is_adjudicable

    assert _is_adjudicable(ReviewItem(detection_id="d", delta_t_c=5.0)) is True


@pytest.mark.parametrize("frac,expected", [
    (0.0, True), (0.049, True), (0.05, True), (0.051, False), (0.9, False),
])
def test_adjudicable_only_at_or_below_the_cutoff(frac, expected):
    from tnv.review_queue import _is_adjudicable

    item = ReviewItem(detection_id="d", delta_t_c=5.0, crop_fabricated_fraction=frac)
    assert _is_adjudicable(item) is expected


def test_over_fabricated_items_are_excluded_from_the_queue(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("keep", 5.0), _anom("smeared", 9.0)])
    _write_solar_detections(site, [_sd("keep", 0.01), _sd("smeared", 0.62)])

    out = capture_review_queue(site, captured_at_utc="2026-08-21T00:00:00+00:00")
    data = json.loads(out.read_text(encoding="utf-8"))
    # "smeared" has the larger |ΔT| and would otherwise rank FIRST.
    assert [i["detection_id"] for i in data["items"]] == ["keep"]
    assert data["fabricated_excluded"] == 1
    assert data["fabricated_unknown"] == 0


def test_unknown_count_distinguishes_unmeasured_from_clean(tmp_path):
    """'excluded 0' must not be readable as 'measured and clean' when in fact
    nothing was measured — the failure this gate exists to make visible."""
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("a", 5.0), _anom("b", 6.0)])
    _write_solar_detections(site, [_sd("a", None), _sd("b", 0.0)])

    data = json.loads(
        capture_review_queue(site, captured_at_utc="2026-08-21T00:00:00+00:00")
        .read_text(encoding="utf-8")
    )
    assert data["fabricated_excluded"] == 0
    assert data["fabricated_unknown"] == 1      # not 0, and not 2
    assert len(data["items"]) == 2


def test_queue_is_not_written_when_every_item_is_too_fabricated(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("a", 5.0), _anom("b", 6.0)])
    _write_solar_detections(site, [_sd("a", 0.8), _sd("b", 0.9)])

    assert capture_review_queue(site, captured_at_utc="2026-08-21T00:00:00+00:00") is None


def test_exclusion_happens_before_the_cap(tmp_path):
    """Otherwise the cap spends its budget on items about to be hidden."""
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    # Three smeared items with the HIGHEST |ΔT|, then two clean ones.
    _write_anomalies(site, [_anom(f"s{i}", 90.0 + i) for i in range(3)]
                     + [_anom("c1", 5.0), _anom("c2", 4.0)])
    _write_solar_detections(site, [_sd(f"s{i}", 0.7) for i in range(3)]
                            + [_sd("c1", 0.0), _sd("c2", 0.0)])

    data = json.loads(
        capture_review_queue(site, captured_at_utc="2026-08-21T00:00:00+00:00",
                             max_items=2).read_text(encoding="utf-8")
    )
    assert [i["detection_id"] for i in data["items"]] == ["c1", "c2"]
    assert data["fabricated_excluded"] == 3
    assert data["total_flagged"] == 2      # the cap saw only adjudicable items


def test_fabrication_counters_survive_the_round_trip(tmp_path):
    site = _site(tmp_path)
    _write_detect_summary(site, unpublishable=True, reasons=["r"])
    _write_anomalies(site, [_anom("a", 5.0), _anom("b", 6.0), _anom("c", 7.0)])
    _write_solar_detections(site, [_sd("a", 0.02), _sd("b", 0.99), _sd("c", None)])
    capture_review_queue(site, captured_at_utc="2026-08-21T00:00:00+00:00")

    q = load_review_queue(site)
    assert q.fabricated_excluded == 1
    assert q.fabricated_unknown == 1
    by_id = {i.detection_id: i for i in q.items}
    assert by_id["a"].crop_fabricated_fraction == 0.02
    assert by_id["c"].crop_fabricated_fraction is None   # unmeasured, not 0.0


# --------------------------------------------------------------------------- #
# the sub-string BAND must reach the adjudicator — 2026-08-25
#
# 🔴 It stopped three times on the way out. The emitter took a `band` argument
# and discarded it; `to_dict` enumerates fields by hand and did not carry it;
# and `ReviewItem` had no such field, so the queue JSON showed `sub_string` with
# no way to say WHICH band. Emission was turned on specifically to get
# `two_thirds` and `half_cut` in front of an adjudicator for the first time — a
# verdict that cannot name the band collects none of that.
# --------------------------------------------------------------------------- #

def test_the_review_item_carries_the_submodule_band():
    from tnv.review_queue import _item_from_anomaly

    item = _item_from_anomaly(
        _anom("d1", 18.0, class_slug="bypass_diode"),
        {"d1": {"head_key": "submodule", "pattern_hint": "sub_string",
                "submodule_band": "two_thirds",
                "model_version": "submodule_geometry-0.1.0-scaffold"}},
    )

    assert item.submodule_band == "two_thirds"


def test_a_non_submodule_item_has_no_band():
    """`None` here means "this head does not measure bands", not "unknown"."""
    from tnv.review_queue import _item_from_anomaly

    item = _item_from_anomaly(
        _anom("d2", 12.0),
        {"d2": {"head_key": "hotspot", "pattern_hint": "single_cell",
                "model_version": "hotspot_unet-0.4.0-candidate"}},
    )

    assert item.submodule_band is None


def test_the_band_survives_the_queue_json_round_trip(tmp_path):
    """The panel reads the FILE, not the in-memory object."""
    import dataclasses
    import json

    from tnv.review_queue import _item_from_anomaly

    item = _item_from_anomaly(
        _anom("d3", 21.0, class_slug="bypass_diode"),
        {"d3": {"head_key": "submodule", "submodule_band": "half_cut",
                "model_version": "submodule_geometry-0.1.0-scaffold"}},
    )
    round_tripped = json.loads(json.dumps(dataclasses.asdict(item)))

    assert round_tripped["submodule_band"] == "half_cut"

