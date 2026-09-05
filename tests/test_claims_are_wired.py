"""A check wired only where nobody runs it is a check that cannot fail.

🔴 `tnv.claims` (#795) shipped as `python -m tnv.claims` and nothing else. No CI
job, no pipeline stage, no operator surface. That is the exact shape the module
was written to end: a recorded constraint that cannot fail anything is a memo,
and this platform's whole 2026-09-01/04 lesson is that more memos prevent
nothing.

So these tests do not re-test the claims. `tests/test_claims.py` owns whether
each claim is right. These own whether anything ASKS — and whether the answer
reaches somebody when it is no.

The wiring is deliberately not uniform, and each split is pinned below:

  detect    warns on the two claims that need only `site.toml`, and emits the
            audit event the operator app already reads. A flight has been
            flown and a deliverable is owed; blocking would strand it.
  analyze   warns on `labels_carry_their_grid`, which is the claim the verdict
            corpus it reads rests on.
  trainer   REFUSES. It owes nothing, and a corpus that does not join is not a
            smaller training set — it is a different one, invisibly.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

# --------------------------------------------------------------------------- #
# detect                                                                       #
# --------------------------------------------------------------------------- #

#: Block 087's geometry and module. 405 W over 2.008 x 1.002 m is the
#: eta_STC = 0.2013 pair the physics claim derates to 0.1747; keeping the pair
#: CONSISTENT matters, because 405 W over a larger module is a panel that does
#: not exist and it flips the claim's verdict on its own.
_ARRAY_AND_MODULE = """
[array]
module_width_m = 1.002
module_length_m = 2.008

[loss_model]
module_w_dc = 405.0
"""


def _detect_site(tmp_path: Path, wind: float) -> Path:
    site = tmp_path / "site"
    (site / "frames").mkdir(parents=True)
    # #766: an empty frames_dir aborts the run before any write.
    (site / "frames" / "DJI_0000_T.JPG").write_bytes(b"placeholder")
    (site / "site.toml").write_text(
        '[detect]\nsource_type = "rjpeg_frame"\ntenant_id = "tnt"\n'
        'site_id = "ste"\nmission_id = "msn"\ncamera_model = "M3T"\n'
        '[detect.rjpeg_frame]\nframes_dir = "frames"\n'
        '[acquisition]\nambient_c_takeoff = 22.0\n'
        'irradiance_w_per_m2 = 982.0\n'
        f'wind_avg_m_per_s = {wind}\n'
        'rh_percent = 55.0\nemissivity = 0.88\nreflected_temp_c = 15.0\n'
        + _ARRAY_AND_MODULE,
        encoding="utf-8")
    return site


def _run_detect(monkeypatch, site: Path) -> dict:
    """A real `detect.run()` with the extraction stubbed to one flat frame."""
    import tnv.detect as detect_mod
    from thermography.extract.solar import (
        SolarAmbient,
        SolarCalibration,
        SolarCapturePose,
        SolarThermalExtraction,
    )

    t0 = datetime(2026, 8, 11, 18, 40, tzinfo=timezone.utc)

    def _fake_extract(**_kw):
        yield SolarThermalExtraction(
            source_type="rjpeg_frame",
            data=np.full((8, 8), 40.0, dtype=np.float32),
            crs=None, geotransform=None, tile_bounds=None,
            gsd_m_per_px=0.033,
            capture_timestamp_utc=t0 + timedelta(seconds=1),
            capture_pose=SolarCapturePose(
                lat_deg=32.1, lon_deg=-102.0, alt_m_wgs84=1100.0,
                yaw_deg=0.0, pitch_deg=0.0, roll_deg=0.0,
                rtk_fix=False, gimbal_pitch_deg=-90.0),
            ambient=SolarAmbient(air_temp_c=22.0, irradiance_w_per_m2=982.0,
                                 rh_percent=55.0),
            calibration=SolarCalibration(
                emissivity=0.88, reflected_apparent_temp_c=15.0,
                sensor_calibration_id="M3T-2025-01",
                calibration_date_utc=datetime(2025, 1, 1, tzinfo=timezone.utc),
                camera_model="M3T"),
            quality_flags=[],
            provenance={
                "raw_paths": ["DJI_0000.JPG"],
                "raw_sha256": {"DJI_0000.JPG": "abc"},
                "extractor_version":
                    "thermography.extract.solar.rjpeg-1.0.0-prod",
                "extractor_params": {},
                "tenant_id": "tnt", "site_id": "ste", "mission_id": "msn",
            })

    monkeypatch.setattr(detect_mod, "extract_rjpeg", _fake_extract)
    monkeypatch.setattr(detect_mod, "detect", lambda extraction, **kw: [])
    monkeypatch.setattr(detect_mod, "_peek_exif_nuc", lambda **kw: None)
    detect_mod.run(site, force=True)
    return json.loads((site / "analysis" / "detect_summary.json")
                      .read_text(encoding="utf-8"))


def _audit_events(site: Path) -> list:
    p = site / "analysis" / "audit_log.jsonl"
    if not p.is_file():
        return []
    return [json.loads(ln) for ln in
            p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def test_detect_records_the_claims_it_can_evaluate(monkeypatch, tmp_path):
    """The run artifact must say WHICH claims held when it was produced.

    A finding measured while `gate_below_physics` was refuted was measured with
    a gate that rejects real outages, and the run artifact is the only place
    that fact survives to whoever reads the finding later.
    """
    from tnv.detect import _CLAIMS_ON_THE_DETECT_PATH
    summary = _run_detect(monkeypatch, _detect_site(tmp_path, wind=3.58))
    got = {c["claim"] for c in summary["claim_findings"]}
    assert got == set(_CLAIMS_ON_THE_DETECT_PATH), got


def test_detect_WARNS_on_a_refuted_claim_and_still_produces_the_run(
        monkeypatch, tmp_path, caplog):
    """⚠️ WARN, DO NOT BLOCK — the same contract as the acquisition check.

    At 5 m/s the flat 3.0 K same-frame constant exceeds what a full outage
    produces, so real faults are being rejected. That is a reason to say so on
    every run. It is not a reason to refuse to process a flight that has
    already been flown and whose deliverable is owed.
    """
    import logging
    caplog.set_level(logging.WARNING)
    # ⚠️ Forced, because after #814 nothing in a well-formed site
    # refutes this claim: the pipeline derives a gate that is below the physics
    # by construction. What CAN refute it is the derivation regressing, so that
    # is what is simulated. Before #814 a 5 m/s site refuted naturally -- the
    # fix removed the natural failure and this test had to follow it.
    monkeypatch.setattr("tnv.detect._same_frame_gate_from_cfg",
                        lambda cfg, site: (99.0, None))
    summary = _run_detect(monkeypatch, _detect_site(tmp_path, wind=5.0))
    gate = {c["claim"]: c for c in summary["claim_findings"]}["gate_below_physics"]
    assert gate["status"] == "refuted", gate
    assert gate["ok"] is False
    assert summary.get("completed_at_utc"), "the run did not finish"
    assert any("claim REFUTED" in r.getMessage() for r in caplog.records), \
        "a refuted claim produced no warning"


def test_a_refuted_claim_reaches_a_surface_an_operator_actually_reads(
        monkeypatch, tmp_path):
    """🔴 THE HALF THAT MAKES THE WIRING WORTH ANYTHING.

    `detect_summary["acquisition_findings"]` is read by NOTHING — a warning
    written to an artifact nobody opens is the same as no warning. The audit
    event `calibration.iec_validity_warning` has three live consumers in the
    operator app (the calibration narrator, suggested actions and the assistant
    panel), so a refuted claim shows up in front of a person.

    Both claims on this path are genuinely calibration claims — one is the
    pyranometer's traceability, the other the physics the same-frame gate rests
    on — so this is the right channel rather than a convenient one.
    """
    monkeypatch.setattr("tnv.detect._same_frame_gate_from_cfg",
                        lambda cfg, site: (99.0, None))
    site = _detect_site(tmp_path, wind=5.0)
    _run_detect(monkeypatch, site)
    events = [e for e in _audit_events(site)
              if e.get("event_type") == "calibration.iec_validity_warning"
              and (e.get("details") or {}).get("field") == "recorded_claims"]
    assert events, "a refuted claim emitted no audit event"
    names = {f["claim"] for f in events[-1]["details"]["findings"]}
    assert "gate_below_physics" in names, names


def test_detect_does_not_carry_claims_it_can_only_ever_report_unknown(
        monkeypatch, tmp_path):
    """⚠️ The three remaining claims need a crop cache or a holdout, and both
    live OUTSIDE the repo (ADR-0032). Recorded here they would report `unknown`
    on every run forever, and a block of permanent unknowns is read once and
    skipped thereafter — which costs more than the completeness is worth.

    This is a real trade against the module's own doctrine, so it is pinned:
    the roster is a named constant, and the excluded three are hard-gated in
    the trainer, which has the paths.
    """
    from tnv.detect import _CLAIMS_ON_THE_DETECT_PATH
    summary = _run_detect(monkeypatch, _detect_site(tmp_path, wind=3.58))
    for absent in ("crop_cache_joins", "holdout_is_random",
                   "labels_carry_their_grid", "irradiance_is_traceable"):
        assert absent not in _CLAIMS_ON_THE_DETECT_PATH
        assert absent not in {c["claim"] for c in summary["claim_findings"]}


# --------------------------------------------------------------------------- #
# analyze                                                                      #
# --------------------------------------------------------------------------- #

def test_analyze_records_the_grid_claim_its_verdict_corpus_rests_on(tmp_path):
    """`analyze` reads operator verdicts, and a verdict's `module_id` is a
    POSITION IN A GRID that means nothing without the grid it belongs to.
    Measured 2026-09-01: 622 of 1,277 were unstamped, so the trainer's guard
    could not run and "no verdicts refused" read as "the grids agree".
    """
    from tests.test_analyze import _make_site
    from tnv.analyze import run

    site = _make_site(tmp_path)
    (site / "review_queue").mkdir(exist_ok=True)
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": {
            "a": {"module_id": "f:r1m1", "verdict": "confirmed"},
        }}), encoding="utf-8")
    run(site)
    summary = json.loads((site / "analysis" / "summary.json")
                         .read_text(encoding="utf-8"))
    found = {c["claim"]: c for c in summary["claim_findings"]}
    assert "labels_carry_their_grid" in found, summary["claim_findings"]
    # Unstamped: the guard cannot run, so the claim is not established.
    assert found["labels_carry_their_grid"]["ok"] is False
    assert found["labels_carry_their_grid"]["status"] == "refuted"


def test_analyze_still_produces_its_deliverable_when_the_claim_is_refuted(
        tmp_path):
    """⚠️ WARN, DO NOT BLOCK. The verdicts still describe real modules; what is
    unsafe is TRAINING on them unexamined, and that is gated in the trainer.
    Refusing to analyse would strand a deliverable for a fault in a different
    pipeline."""
    from tests.test_analyze import _make_site
    from tnv.analyze import run

    site = _make_site(tmp_path)
    (site / "review_queue").mkdir(exist_ok=True)
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": {
            "a": {"module_id": "f:r1m1", "verdict": "confirmed"}}}),
        encoding="utf-8")
    out = run(site)
    assert out
    assert (site / "analysis" / "anomalies.json").is_file()


# --------------------------------------------------------------------------- #
# the trainer                                                                  #
# --------------------------------------------------------------------------- #

def _trainer_site(tmp_path: Path, *, live_ids, crop_ids) -> tuple:
    site = tmp_path / "tsite"
    (site / "analysis").mkdir(parents=True)
    (site / "review_queue").mkdir(parents=True)
    (site / "analysis" / "solar_detections.json").write_text(
        json.dumps([{"detection_id": i} for i in live_ids]), encoding="utf-8")
    (site / "review_queue" / "adjudications.json").write_text(
        json.dumps({"adjudications": {}}), encoding="utf-8")
    crops = tmp_path / "crops"
    crops.mkdir()
    for i in crop_ids:
        (crops / f"{i}.npy").write_bytes(b"")
    medians = tmp_path / "medians.json"
    medians.write_text(json.dumps({"f": 50.0}), encoding="utf-8")
    return site, crops, medians


def test_the_trainer_REFUSES_an_orphaned_crop_cache(tmp_path, capsys):
    """🔴🔴 THE HARD GATE, and it is hard here and nowhere else.

    Measured 2026-09-04: the cache joined 0 of 9,131 live detections after a
    re-detect while still matching 1,275 of the corpus it was built from —
    `detection_id` is uuid4 and survives 0 of 102 re-runs. The trainer reported
    `n=0`, a CLEAN EXIT meaning "nothing to learn from", and that is how the
    problem was found: by a human reading a zero, days later.

    This process owes nothing to a customer, so the right answer is to stop.
    """
    from ml.training.solar.thermal.train_artifact_rejector import main

    site, crops, medians = _trainer_site(
        tmp_path, live_ids=[f"new{i}" for i in range(20)],
        crop_ids=[f"old{i}" for i in range(20)])
    rc = main(["prog", str(site), str(crops), str(medians)])
    assert rc == 1
    out = capsys.readouterr().out
    assert "REFUSING TO TRAIN" in out
    assert "crop_cache_joins" in out


def test_the_trainer_prints_every_gated_claim_even_when_they_pass(
        tmp_path, capsys, monkeypatch):
    """A gate that only speaks when it fires cannot be distinguished from one
    that is not wired. Both gated claims are printed on every run."""
    from ml.training.solar.thermal import train_artifact_rejector as T

    ids = [f"d{i}" for i in range(20)]
    site, crops, medians = _trainer_site(tmp_path, live_ids=ids, crop_ids=ids)
    # Stop after the gate: the dataset build needs imagery this fixture has
    # none of, and the gate is what is under test.
    monkeypatch.setattr(
        T, "build_dataset",
        lambda *a, **k: (_ for _ in ()).throw(SystemExit("past the gate")))
    with pytest.raises(SystemExit):
        T.main(["prog", str(site), str(crops), str(medians)])
    out = capsys.readouterr().out
    assert "crop_cache_joins" in out
    assert "holdout_is_random" in out


def test_a_gated_claim_vanishing_from_the_registry_STOPS_the_trainer(
        tmp_path, capsys, monkeypatch):
    """⚠️ Zero-of-zero reads as all-clear. If a gated claim is ever dropped,
    the gate must not quietly become shorter and keep passing."""
    import tnv.claims as C
    from ml.training.solar.thermal.train_artifact_rejector import main

    ids = [f"d{i}" for i in range(20)]
    site, crops, medians = _trainer_site(tmp_path, live_ids=ids, crop_ids=ids)
    monkeypatch.setattr(
        C, "_REGISTRY",
        [r for r in C._REGISTRY if r[0] != "holdout_is_random"])
    monkeypatch.setattr(
        C, "_EXPECTED_CLAIMS", C._EXPECTED_CLAIMS - {"holdout_is_random"})
    rc = main(["prog", str(site), str(crops), str(medians)])
    assert rc == 1
    assert "claims missing from the check" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# the one claim deliberately left OFF the detect path                          #
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("acq,why", [
    ({"irradiance_w_per_m2": 982.0}, "no instrument recorded at all"),
    ({"irradiance_w_per_m2": 982.0, "irradiance_instrument": "Apogee MP-100",
      "irradiance_cal_cert_id": "X", "irradiance_cal_date": "2018-01-01"},
     "instrument recorded, calibration EXPIRED"),
    ({"irradiance_w_per_m2": 982.0, "irradiance_instrument": "Apogee MP-100",
      "irradiance_cal_cert_id": "X", "irradiance_cal_date": "soon"},
     "instrument recorded, calibration date UNREADABLE"),
])
def test_everything_the_traceability_claim_refuses_is_ALSO_caught_at_intake(
        tmp_path, acq, why):
    """🔴 THE GUARD ON A DELIBERATE OMISSION.

    `irradiance_is_traceable` is kept off `_CLAIMS_ON_THE_DETECT_PATH` because
    `check_acquisition` reports the same facts one layer up — and it runs at
    INTAKE too, where an expired certificate can still be fixed before the
    flight, which is the only useful moment. Two systems printing the same
    warning is how a real one becomes scrollback.

    That reasoning is only true while the coverage actually holds. This test is
    what keeps "covered elsewhere" from quietly becoming "checked nowhere":
    every input the claim refuses must also produce an acquisition finding.
    """
    import tomllib

    from tnv.acquisition_check import check_acquisition
    from tnv.claims import check_all

    lines = "".join(f'{k} = {json.dumps(v)}\n' for k, v in acq.items())
    (tmp_path / "site.toml").write_text(
        "[acquisition]\n" + lines + '[flight]\ndate = "2026-08-11"\n',
        encoding="utf-8")
    claim = {c.name: c for c in check_all(tmp_path)}["irradiance_is_traceable"]
    assert not claim.ok, f"fixture does not exercise the claim: {why}"

    cfg = tomllib.load(open(tmp_path / "site.toml", "rb"))
    findings = [f for f in check_acquisition(cfg) if "irradiance" in f.field]
    assert findings, (
        f"the claim refuses this ({why}) and the intake check says nothing. "
        "Either re-add irradiance_is_traceable to _CLAIMS_ON_THE_DETECT_PATH "
        "or restore the acquisition finding.")
