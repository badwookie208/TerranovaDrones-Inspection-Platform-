"""`tnv screening` — the export that had no caller.

🔴 WHY. `tnv/screening.py` shipped fully tested with NO production caller:
absent from `_TOP_TABLE`, from `bin/`, and from every GUI panel, so no screening
export had ever been produced. It is also the one artefact the platform can
honestly sell today, because it makes a narrower claim than the census report —
every line human-confirmed, no count, no dollar figure.

⚠️ Making an unreachable module reachable makes its latent bugs live. Two were
fixed in the same change, both found by running it:

1. `rank_confirmed` had no CLASS check, so a confirmed `reflection_artifact` —
   a class the config labels "(FALSE POSITIVE)" with severity `Reject` — was
   eligible for a document whose whole claim is that a human stood behind every
   line. Measured on block 087: 18 of 488 entries.
2. The scope statement listed `bypass_diode` under "what was not looked for"
   while 42 entries below carried it as an operator verdict class. Found by
   reading the first real export.
"""
from __future__ import annotations

import inspect

import pytest


# --------------------------------------------------------------------------
# 1. ⭐ it is reachable
# --------------------------------------------------------------------------
def test_screening_is_in_the_launcher_table():
    from tnv._top_launcher import _TOP_TABLE

    names = [e.name for e in _TOP_TABLE]
    assert "screening" in names, (
        "the only honestly-sellable artefact is absent from the launcher, so no "
        "operator can produce one")


def test_screening_is_delegated_to_a_real_callable():
    import importlib

    from tnv._top_launcher import _DELEGATIONS

    assert "screening" in _DELEGATIONS
    mod_name, attr = _DELEGATIONS["screening"]
    mod = importlib.import_module(mod_name)
    assert callable(getattr(mod, attr))


# --------------------------------------------------------------------------
# 2. a confirmed Reject-severity class is not a finding
# --------------------------------------------------------------------------
def _det(mv="hotspot_unet-0.4.0-candidate", score=0.1):
    return {"model_version": mv, "artifact_score": score, "delta_t_c": 12.0}


def test_a_confirmed_reject_severity_class_is_withheld():
    from tnv.screening import rank_confirmed

    cfg = {"multi_cell_hotspot": {"severity": "High"},
           "reflection_artifact": {"severity": "Reject"}}
    adj = {"a": {"verdict": "confirmed", "verdict_class": "multi_cell_hotspot"},
           "b": {"verdict": "confirmed", "verdict_class": "reflection_artifact"}}
    out = rank_confirmed(adj, {"a": _det(), "b": _det()}, {}, top_n=10,
                         class_config=cfg)
    assert [e.detection_id for e in out] == ["a"]


def test_the_reject_guard_is_ON_BY_DEFAULT():
    """⭐ A caller must not have to remember it. `class_config=None` loads the
    shipped config rather than skipping the check."""
    from tnv.screening import _load_class_config, rank_confirmed

    assert _load_class_config().get("reflection_artifact", {}).get("severity") \
        == "Reject", "the shipped config no longer marks that class Reject"

    adj = {"b": {"verdict": "confirmed", "verdict_class": "reflection_artifact"}}
    assert rank_confirmed(adj, {"b": _det()}, {}, top_n=10) == []


def test_an_unknown_verdict_class_is_still_carried():
    """The guard refuses a class the config calls Reject — not every class it
    does not recognise. Dropping unknowns would silently shrink the list."""
    from tnv.screening import rank_confirmed

    adj = {"a": {"verdict": "confirmed", "verdict_class": "something_new"}}
    out = rank_confirmed(adj, {"a": _det()}, {}, top_n=10,
                         class_config={"x": {"severity": "High"}})
    assert len(out) == 1


# --------------------------------------------------------------------------
# 3. the scope statement cannot contradict the findings below it
# --------------------------------------------------------------------------
def test_a_class_present_in_the_entries_is_not_listed_as_unscreened():
    """⭐ Found by reading the first real export: the detector emits no
    `bypass_diode`, so the taxonomy check listed it as not screened — while 42
    entries below carried it as an operator verdict class."""
    from tnv.screening import ScreeningEntry, _classes_not_screened

    cfg = {"bypass_diode": {"severity": "High", "label": "Bypass diode"},
           "pid": {"severity": "High", "label": "PID"}}
    entries = [ScreeningEntry(rank=1, detection_id="a", model_version="m",
                              verdict_class="bypass_diode", delta_t_c=5.0,
                              lat=None, lon=None, address=None,
                              recommended_action=None, thermal_thumbnail=None)]
    got = _classes_not_screened(cfg, {}, entries)
    assert got == ["PID"], got


def test_reject_classes_are_never_advertised_as_unscreened():
    from tnv.screening import _classes_not_screened

    cfg = {"reflection_artifact": {"severity": "Reject", "label": "Reflection"}}
    assert _classes_not_screened(cfg, {}) == []


def test_a_class_the_model_produced_is_not_listed_as_unscreened():
    from tnv.screening import _classes_not_screened

    cfg = {"pid": {"severity": "High", "label": "PID"}}
    assert _classes_not_screened(cfg, {"x": {"class_slug": "pid"}}) == []


# --------------------------------------------------------------------------
# 4. an empty result is not a clean bill
# --------------------------------------------------------------------------
def test_nothing_eligible_exits_nonzero_and_writes_nothing(tmp_path, capsys):
    """🔑 "no confirmations yet" and "the array is healthy" are different
    statements, and the platform has rendered the second for the first before."""
    from tnv.screening import cli

    (tmp_path / "analysis").mkdir()
    (tmp_path / "review_queue").mkdir()
    (tmp_path / "site.toml").write_text('[site]\nshort_id="s"\n', encoding="utf-8")
    (tmp_path / "review_queue" / "adjudications.json").write_text(
        '{"adjudications": {}}', encoding="utf-8")
    (tmp_path / "analysis" / "solar_detections.json").write_text("[]", encoding="utf-8")
    (tmp_path / "analysis" / "anomalies.json").write_text("[]", encoding="utf-8")

    assert cli([str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "does not say the array is healthy" in err
    assert not (tmp_path / "deliverable_unpublishable").exists()


def test_a_missing_site_is_an_error_not_an_empty_export(tmp_path, capsys):
    from tnv.screening import cli

    assert cli([str(tmp_path / "nope")]) == 2
