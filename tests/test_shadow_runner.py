"""End-to-end tests for the ``tnv shadow`` runner (``tnv/shadow_runner.py``).

Builds a site dir with an in-house ``raw_anomalies.json`` + ``detect_summary.json``
and a DJI Terra output folder, runs the comparison, and asserts the written
``shadow_comparison.json`` + the audit event. Terra intentionally includes a
non-thermal defect (string outage, no ΔT) to exercise the all-Terra-defects
population and the non-thermal breakdown.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.shadow_runner import SHADOW_COMPARISON_FILENAME, cli, run

# Three in-house hotspot detections. Coords chosen so two coincide with Terra
# thermal defects and one has no Terra counterpart nearby.
_IN_HOUSE = [
    {"id": "ih1", "lat": 31.9000, "lon": -102.1000, "delta_t_c": 12.0},
    {"id": "ih2", "lat": 31.9010, "lon": -102.1010, "delta_t_c": 8.0},
    {"id": "ih3", "lat": 31.9500, "lon": -102.2000, "delta_t_c": 20.0},  # in-house only
]

# Terra: two thermal hotspots coincident with ih1/ih2, one thermal hotspot the
# in-house detector missed, and one non-thermal string-outage (blank ΔT).
_TERRA_CSV = (
    "defect_id,lat,lng,defect_type,severity,delta_t,affected_modules\n"
    "t1,31.9000,-102.1000,Hotspot,2,10.0,1\n"
    "t2,31.9010,-102.1010,Multi-cell Hotspot,4,6.0,3\n"
    "t3,31.8000,-102.0000,Hotspot,3,14.0,1\n"       # thermal miss (only_terra)
    "t4,31.7000,-101.9000,String Outage,5,,28\n"    # non-thermal, no ΔT
)


def _make_site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    analysis = site / "analysis"
    analysis.mkdir(parents=True)
    (analysis / "raw_anomalies.json").write_text(json.dumps(_IN_HOUSE), encoding="utf-8")
    (analysis / "detect_summary.json").write_text(
        json.dumps(
            {
                "tenant_id": "tnt-1",
                "site_id": "site-1",
                "mission_id": "msn-1",
                "model_versions": ["0.2.0-candidate"],
            }
        ),
        encoding="utf-8",
    )
    return site


def _make_terra(tmp_path: Path) -> Path:
    terra = tmp_path / "terra"
    terra.mkdir()
    (terra / "defects.csv").write_text(_TERRA_CSV, encoding="utf-8")
    return terra


def test_run_writes_comparison_record(tmp_path):
    site = _make_site(tmp_path)
    terra = _make_terra(tmp_path)

    result = run(site, terra)

    out_path = site / "analysis" / SHADOW_COMPARISON_FILENAME
    assert out_path.is_file()
    rec = json.loads(out_path.read_text(encoding="utf-8"))

    # ih1↔t1, ih2↔t2 match; ih3 is in-house-only; t3 (thermal) + t4 (non-thermal)
    # are Terra-only.
    assert rec["counts"]["in_house"] == 3
    assert rec["counts"]["terra"] == 4
    assert rec["counts"]["matched"] == 2
    assert rec["counts"]["only_in_house"] == 1
    assert rec["counts"]["only_terra"] == 2
    assert result["n_matched"] == 2


def _run_and_read(site: Path, terra: Path) -> dict:
    run(site, terra)
    return json.loads(
        (site / "analysis" / SHADOW_COMPARISON_FILENAME).read_text(encoding="utf-8")
    )


def test_delta_stats_skip_matched_non_thermal(tmp_path):
    # Both matched pairs are thermal (t1/t2 have ΔT), so both are ΔT-comparable.
    rec = _run_and_read(_make_site(tmp_path), _make_terra(tmp_path))
    assert rec["counts"]["delta_comparable"] == 2
    # ih1 12.0 vs t1 10.0 → +2 ; ih2 8.0 vs t2 6.0 → +2 ; MAE 2, bias +2.
    assert rec["agreement_vs_terra"]["delta_t_mae"] == pytest.approx(2.0)
    assert rec["agreement_vs_terra"]["delta_t_bias"] == pytest.approx(2.0)


def test_non_thermal_only_terra_breakdown(tmp_path):
    rec = _run_and_read(_make_site(tmp_path), _make_terra(tmp_path))
    # t4 (string outage, no ΔT) is the one non-thermal miss; t3 is a thermal miss.
    assert rec["non_thermal_only_terra"] == 1
    assert rec["only_terra_by_type"].get("String Outage") == 1
    # Two Terra-only misses total (t3 hotspot + t4 string outage).
    assert sum(rec["only_terra_by_type"].values()) == 2


def test_model_versions_carried_from_detect_summary(tmp_path):
    site = _make_site(tmp_path)
    run(site, _make_terra(tmp_path))
    rec = json.loads((site / "analysis" / SHADOW_COMPARISON_FILENAME).read_text("utf-8"))
    assert rec["in_house_model_versions"] == ["0.2.0-candidate"]


def test_audit_event_emitted(tmp_path):
    site = _make_site(tmp_path)
    run(site, _make_terra(tmp_path))
    audit_path = site / "analysis" / "audit_log.jsonl"
    assert audit_path.is_file()
    events = [json.loads(line) for line in audit_path.read_text("utf-8").splitlines() if line.strip()]
    written = [e for e in events if e.get("event_type") == "shadow.comparison_written"]
    assert len(written) == 1
    assert written[0]["actor"] == "tnv.shadow.run"
    assert written[0]["details"]["non_thermal_only_terra"] == 1


def test_audit_skipped_without_run_identity(tmp_path):
    # No detect_summary.json → no tenant/site/mission → audit skipped, but the
    # comparison record is still written (best-effort audit never fails the run).
    site = tmp_path / "site"
    analysis = site / "analysis"
    analysis.mkdir(parents=True)
    (analysis / "raw_anomalies.json").write_text(json.dumps(_IN_HOUSE), encoding="utf-8")

    run(site, _make_terra(tmp_path))

    assert (analysis / SHADOW_COMPARISON_FILENAME).is_file()
    assert not (analysis / "audit_log.jsonl").is_file()


def test_missing_raw_anomalies_raises(tmp_path):
    site = tmp_path / "site"
    (site / "analysis").mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match="tnv detect"):
        run(site, _make_terra(tmp_path))


def test_missing_terra_folder_raises(tmp_path):
    site = _make_site(tmp_path)
    with pytest.raises(FileNotFoundError):
        run(site, tmp_path / "no-such-terra")


def test_cli_smoke(tmp_path, capsys):
    site = _make_site(tmp_path)
    terra = _make_terra(tmp_path)
    rc = cli([str(site), "--terra", str(terra), "--tolerance-m", "5.0"])
    assert rc == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["n_matched"] == 2
    assert printed["non_thermal_only_terra"] == 1
