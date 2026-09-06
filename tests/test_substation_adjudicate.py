"""The substation review loop must have a WRITER, not only a reader.

Until 2026-09-06 nothing on the platform wrote `substation_adjudications.json`.
`tnv substation-screening` captured a queue and then reported "no eligible
confirmed findings" forever, because no verdict could ever be recorded against
it. The operator GUI's adjudication panel reads solar's
`review_queue/queue.json` and builds a `ReviewItem`, which requires a
`delta_t_c` these items do not carry — so it would have skipped every
substation item silently and rendered an empty queue.

The product could not produce a single line of output on any real site, and
the failure looked like "nobody has reviewed this yet".
"""
from __future__ import annotations

import json

import pytest

from tnv.substation_review import (
    REVIEW_QUEUE_DIRNAME,
    SUBSTATION_ADJUDICATIONS_FILENAME,
    VALID_VERDICTS,
    build_queue,
    capture_substation_review_queue,
    cli,
    load_substation_adjudications,
    record_verdict,
    save_substation_adjudications,
)

KEY = "Bay 4|breaker|32.119900|-102.534600"


def det(lat=32.1199, cls="breaker", did="d1"):
    return {
        "detection_id": did, "bay_id": "Bay 4", "bay_name": "Bay 4",
        "component_class": cls, "component_material": "painted_steel",
        "centroid_lat": lat, "centroid_lon": -102.5346,
        "peak_temp_c": 82.9, "delta_t_phase_c": 57.9,
        "delta_t_ambient_c": 57.9, "severity_tier": "critical",
        "confidence": 0.94, "model_version": "component_classifier-0.2.0-candidate",
        "head_key": "thermal_anomaly", "nerc_cip_classification": "public",
    }


def _site(tmp_path, dets=None):
    (tmp_path / "analysis").mkdir(parents=True, exist_ok=True)
    (tmp_path / "analysis" / "substation_detections.json").write_text(
        json.dumps(dets if dets is not None else [det()]), encoding="utf-8")
    (tmp_path / "analysis" / "substation_summary.json").write_text(
        json.dumps({"site_id": "sub-1", "unpublishable_reasons": []}),
        encoding="utf-8")
    return capture_substation_review_queue(tmp_path)


# --------------------------------------------------------------------------
# The writer exists and round-trips
# --------------------------------------------------------------------------

def test_a_recorded_verdict_can_be_read_back(tmp_path):
    q = _site(tmp_path)
    key = q.items[0].asset_key
    record_verdict(tmp_path, key, "confirmed")
    assert load_substation_adjudications(tmp_path)[key]["verdict"] == "confirmed"


def test_reviewer_and_note_are_carried(tmp_path):
    q = _site(tmp_path)
    key = q.items[0].asset_key
    record_verdict(tmp_path, key, "confirmed",
                   reviewer="J. Doe, Level II", note="bolted joint, west face")
    row = load_substation_adjudications(tmp_path)[key]
    assert row["reviewer"] == "J. Doe, Level II"
    assert row["note"] == "bolted joint, west face"


def test_the_verdict_lands_in_the_substation_file_not_solars(tmp_path):
    q = _site(tmp_path)
    record_verdict(tmp_path, q.items[0].asset_key, "confirmed")
    assert (tmp_path / REVIEW_QUEUE_DIRNAME
            / SUBSTATION_ADJUDICATIONS_FILENAME).is_file()
    assert not (tmp_path / "review_queue" / "adjudications.json").exists()


# --------------------------------------------------------------------------
# Human judgement is irreplaceable, so the write must not destroy it
# --------------------------------------------------------------------------

def test_a_second_verdict_does_not_erase_the_first(tmp_path):
    q = _site(tmp_path, [det(did="a"),
                         det(lat=32.1199 + 3.0 / 111_320.0, did="b")])
    k0, k1 = q.items[0].asset_key, q.items[1].asset_key
    record_verdict(tmp_path, k0, "confirmed")
    record_verdict(tmp_path, k1, "rejected")
    adj = load_substation_adjudications(tmp_path)
    assert adj[k0]["verdict"] == "confirmed"
    assert adj[k1]["verdict"] == "rejected"


def test_an_unchanged_verdict_keeps_its_ORIGINAL_decision_time(tmp_path):
    """Otherwise every stamp collapses to the last save and measures nothing."""
    q = _site(tmp_path)
    key = q.items[0].asset_key
    save_substation_adjudications(
        tmp_path, {key: {"verdict": "confirmed"}},
        updated_at_utc="2026-09-01T10:00:00+00:00")
    save_substation_adjudications(
        tmp_path, {key: {"verdict": "confirmed"}},
        updated_at_utc="2026-09-06T18:00:00+00:00")
    assert load_substation_adjudications(
        tmp_path)[key]["decided_at_utc"] == "2026-09-01T10:00:00+00:00"


def test_a_CHANGED_verdict_is_re_stamped(tmp_path):
    q = _site(tmp_path)
    key = q.items[0].asset_key
    save_substation_adjudications(tmp_path, {key: {"verdict": "unsure"}},
                                  updated_at_utc="2026-09-01T10:00:00+00:00")
    save_substation_adjudications(tmp_path, {key: {"verdict": "confirmed"}},
                                  updated_at_utc="2026-09-06T18:00:00+00:00")
    assert load_substation_adjudications(
        tmp_path)[key]["decided_at_utc"] == "2026-09-06T18:00:00+00:00"


def test_no_temp_file_is_left_behind(tmp_path):
    q = _site(tmp_path)
    record_verdict(tmp_path, q.items[0].asset_key, "confirmed")
    leftovers = list((tmp_path / REVIEW_QUEUE_DIRNAME).glob("*.tmp"))
    assert leftovers == []


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------

def test_a_key_not_in_the_queue_is_REFUSED(tmp_path):
    """A verdict on an unqueued key is invisible: it never reaches a
    deliverable and looks exactly like a verdict never made."""
    _site(tmp_path)
    with pytest.raises(ValueError, match="not in the current review queue"):
        record_verdict(tmp_path, "no-such-key", "confirmed")


def test_an_invalid_verdict_is_REFUSED(tmp_path):
    q = _site(tmp_path)
    with pytest.raises(ValueError, match="verdict must be one of"):
        record_verdict(tmp_path, q.items[0].asset_key, "probably fine")


def test_recording_against_a_site_with_no_queue_is_REFUSED(tmp_path):
    with pytest.raises(ValueError, match="no substation review queue"):
        record_verdict(tmp_path, KEY, "confirmed")


def test_the_valid_verdicts_are_the_three_screening_understands():
    assert set(VALID_VERDICTS) == {"confirmed", "rejected", "unsure"}


# --------------------------------------------------------------------------
# The CLI an operator actually types
# --------------------------------------------------------------------------

def test_cli_list_shows_the_queue_and_its_keys(tmp_path, capsys):
    _site(tmp_path)
    assert cli([str(tmp_path), "--list"]) == 0
    out = capsys.readouterr().out
    assert "1 queued finding(s)" in out
    assert "undecided" in out
    assert "|breaker|" in out


def test_cli_list_surfaces_silently_excluded_detections(tmp_path, capsys):
    """The screening CLI prints only len(items); without this the operator
    never learns that detections were dropped for want of a stable key."""
    _site(tmp_path, [det(did="a"), det(did="b")])   # identical key -> both dropped
    assert cli([str(tmp_path), "--list"]) == 1
    err = capsys.readouterr().err
    assert "is EMPTY" in err
    assert "BOTH" in err
    # ⛔ and it must NOT read as an absent queue, which would send the operator
    # to re-run a capture that excludes them again.
    assert "no substation review queue" not in err
    assert "nothing about whether the equipment is healthy" in err


def test_cli_records_a_verdict(tmp_path, capsys):
    q = _site(tmp_path)
    key = q.items[0].asset_key
    assert cli([str(tmp_path), "--key", key, "--verdict", "confirmed"]) == 0
    assert load_substation_adjudications(tmp_path)[key]["verdict"] == "confirmed"


def test_cli_refuses_a_bogus_key_with_exit_2(tmp_path, capsys):
    _site(tmp_path)
    assert cli([str(tmp_path), "--key", "nope", "--verdict", "confirmed"]) == 2
    assert "not in the current review queue" in capsys.readouterr().err


def test_cli_requires_both_key_and_verdict(tmp_path, capsys):
    q = _site(tmp_path)
    assert cli([str(tmp_path), "--key", q.items[0].asset_key]) == 2
    assert "both --key and --verdict" in capsys.readouterr().err


def test_cli_on_a_site_with_no_queue_exits_1(tmp_path, capsys):
    assert cli([str(tmp_path), "--list"]) == 1
    assert "no substation review queue" in capsys.readouterr().err


def test_the_command_is_reachable_from_the_launcher():
    from tnv._top_launcher import _DELEGATIONS, _TOP_TABLE
    assert _DELEGATIONS["substation-adjudicate"] == (
        "tnv.substation_review", "cli")
    assert any(e.name == "substation-adjudicate" for e in _TOP_TABLE)


# --------------------------------------------------------------------------
# The reviewer must be able to reach the image
# --------------------------------------------------------------------------

def _det_with_frame(paths):
    d = det()
    d["extraction_provenance"] = {"raw_paths": paths}
    return d


def test_the_source_frame_reaches_the_review_item():
    """It was on disk the whole time; nothing surfaced it.

    `thermography.extract.substation.thermal` writes
    `provenance["raw_paths"] = [image_file, telemetry_path]`, and
    `ml.inference.substation.detect` deep-copies the provenance onto every
    detection. I twice recorded this as a structural gap needing a contract
    change without checking.
    """
    q = build_queue([_det_with_frame(["G:/f/DJI_0001_T.JPG", "G:/f/log.csv"])],
                    site_short_id="s")
    assert q.items[0].source_frame == "G:/f/DJI_0001_T.JPG"


def test_the_TELEMETRY_path_is_never_returned_as_the_image():
    """A CSV masquerading as a frame is worse than nothing — it looks like a
    working reference."""
    q = build_queue([_det_with_frame(["G:/f/DJI_0001_T.JPG", "G:/f/log.csv"])],
                    site_short_id="s")
    assert not str(q.items[0].source_frame).endswith(".csv")


@pytest.mark.parametrize("prov", [None, {}, {"raw_paths": []},
                                  {"raw_paths": None}, {"raw_paths": [""]}])
def test_a_missing_frame_is_None_not_a_guess(prov):
    d = det()
    if prov is not None:
        d["extraction_provenance"] = prov
    q = build_queue([d], site_short_id="s")
    assert q.items[0].source_frame is None


def test_a_bare_string_raw_paths_is_accepted():
    q = build_queue([_det_with_frame("G:/f/DJI_0001_T.JPG")], site_short_id="s")
    assert q.items[0].source_frame == "G:/f/DJI_0001_T.JPG"


def test_cli_list_shows_the_frame(tmp_path, capsys):
    _site(tmp_path, [_det_with_frame(["G:/f/DJI_0001_T.JPG", "G:/f/log.csv"])])
    cli([str(tmp_path), "--list"])
    assert "DJI_0001_T.JPG" in capsys.readouterr().out


def test_cli_list_says_LOUDLY_when_there_is_no_frame(tmp_path, capsys):
    """Silence here would read as 'reviewed', when nobody could see anything."""
    _site(tmp_path)                       # det() carries no provenance
    cli([str(tmp_path), "--list"])
    assert "NOT RECORDED" in capsys.readouterr().out
