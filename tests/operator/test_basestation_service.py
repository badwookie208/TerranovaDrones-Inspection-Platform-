"""Base-station service wrapper — the Qt-free boundary (G8 β2a).

Mirrors `test_aircraft_service.py`'s concerns. The two that matter most here:

🔑 A SAVE FAILURE MUST BE CATCHABLE, NOT FATAL. Screens catch
`BasestationSaveError` and show a message box; an uncaught OSError would take
the operator app down mid-job.

🔑 DECOMMISSION RETIRES, IT DOES NOT DELETE. A flight that used a base station
still references its serial, and the record is what makes that reference
resolvable.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from terranova_operator.services.basestations import (
    BasestationSaveError,
    decommission_basestation,
    load_basestation_profiles,
    save_basestation,
)
from tnv.basestation_profiles import BasestationProfile, load_profiles


def _p(serial="BS-1", **kw) -> BasestationProfile:
    return BasestationProfile(
        serial=serial, model=kw.pop("model", "DJI D-RTK 2"), **kw
    )


# --------------------------------------------------------------------------- #
# Save                                                                         #
# --------------------------------------------------------------------------- #


def test_saving_a_new_profile_appends_it(tmp_path):
    save_basestation(repo_root=tmp_path, profile=_p("A"), is_new=True)
    save_basestation(repo_root=tmp_path, profile=_p("B"), is_new=True)
    assert [p.serial for p in load_basestation_profiles(tmp_path)] == ["A", "B"]


def test_editing_replaces_in_place_and_keeps_order(tmp_path):
    for s in ("A", "B", "C"):
        save_basestation(repo_root=tmp_path, profile=_p(s), is_new=True)

    save_basestation(
        repo_root=tmp_path,
        profile=_p("B", display_name="renamed"),
        is_new=False,
    )
    loaded = load_basestation_profiles(tmp_path)
    assert [p.serial for p in loaded] == ["A", "B", "C"], "order changed"
    assert loaded[1].display_name == "renamed"


def test_a_duplicate_ACTIVE_serial_is_refused(tmp_path):
    save_basestation(repo_root=tmp_path, profile=_p("DUP"), is_new=True)
    with pytest.raises(BasestationSaveError) as exc:
        save_basestation(repo_root=tmp_path, profile=_p("DUP"), is_new=True)
    assert "already in use" in str(exc.value)


def test_a_decommissioned_serial_CAN_be_reused(tmp_path):
    """🔑 Deliberate. A retired record keeps its serial forever so historical
    flights resolve; blocking reuse against retired entries would eventually
    exhaust the operator's own serial space for no safety gain."""
    save_basestation(repo_root=tmp_path, profile=_p("R1"), is_new=True)
    decommission_basestation(repo_root=tmp_path, serial="R1")

    save_basestation(repo_root=tmp_path, profile=_p("R1"), is_new=True)
    assert len(load_basestation_profiles(tmp_path)) == 2


def test_editing_a_missing_serial_raises_ValueError_not_SaveError(tmp_path):
    """⚠️ A different exception type ON PURPOSE. This is a screen bug (edit
    opened against a record that is not there), not operator error, and must not
    be swallowed by the message-box path meant for save failures."""
    with pytest.raises(ValueError):
        save_basestation(repo_root=tmp_path, profile=_p("GHOST"), is_new=False)


def test_a_disk_failure_surfaces_as_a_catchable_SaveError(tmp_path, monkeypatch):
    """🔑 The screen catches this and shows a message box. An uncaught OSError
    would take the operator app down mid-job."""
    import terranova_operator.services.basestations as svc

    def _boom(*a, **kw):
        raise OSError("disk full")

    monkeypatch.setattr(svc, "save_profiles", _boom)
    with pytest.raises(BasestationSaveError) as exc:
        save_basestation(repo_root=tmp_path, profile=_p(), is_new=True)
    assert "disk full" in str(exc.value)


# --------------------------------------------------------------------------- #
# Decommission                                                                 #
# --------------------------------------------------------------------------- #


def test_decommission_stamps_a_date_and_keeps_the_record(tmp_path):
    save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True)
    out = decommission_basestation(
        repo_root=tmp_path, serial="X", decommissioned_at_utc="2026-08-09",
    )
    assert out.decommissioned_at_utc == "2026-08-09"
    assert not out.is_active

    still_there = load_profiles(tmp_path)
    assert len(still_there) == 1, "the record was DELETED, not retired"
    assert still_there[0].serial == "X"


def test_decommission_defaults_to_today(tmp_path):
    save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True)
    out = decommission_basestation(repo_root=tmp_path, serial="X")
    assert len(out.decommissioned_at_utc) == 10, out.decommissioned_at_utc


@pytest.mark.parametrize("second_call", [True, False])
def test_decommission_errors_are_SaveError_so_one_handler_covers_them(
    tmp_path, second_call
):
    """⚠️ Missing AND already-decommissioned both raise SaveError rather than
    ValueError, so the screen needs one message-box path, not two."""
    if second_call:
        save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True)
        decommission_basestation(repo_root=tmp_path, serial="X")
        target = "X"
    else:
        target = "NOPE"
    with pytest.raises(BasestationSaveError):
        decommission_basestation(repo_root=tmp_path, serial=target)


# --------------------------------------------------------------------------- #
# Audit emit                                                                   #
# --------------------------------------------------------------------------- #


def test_each_action_emits_its_own_event_type(tmp_path):
    seen: list[str] = []

    def spy(**kw):
        seen.append(kw["event_type"])

    save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True,
                     audit_emit=spy)
    save_basestation(repo_root=tmp_path, profile=_p("X", notes="hi"),
                     is_new=False, audit_emit=spy)
    decommission_basestation(repo_root=tmp_path, serial="X", audit_emit=spy)

    assert seen == [
        "basestation_profile.created",
        "basestation_profile.updated",
        "basestation_profile.decommissioned",
    ]


def test_an_edit_reports_which_fields_changed(tmp_path):
    captured: list[dict] = []

    def spy(**kw):
        captured.append(kw["details"])

    save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True)
    save_basestation(
        repo_root=tmp_path,
        profile=_p("X", display_name="new name", typical_antenna_height_m=1.8),
        is_new=False, audit_emit=spy,
    )
    assert set(captured[0]["changed_fields"]) == {
        "display_name", "typical_antenna_height_m",
    }


def test_an_audit_failure_never_fails_the_SAVE(tmp_path):
    """🔑 The audit-log contract. A telemetry problem must not cost the operator
    their record — and #558 is why the handler logs rather than passing
    silently."""
    def exploding(**kw):
        raise RuntimeError("audit backend down")

    save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True,
                     audit_emit=exploding)
    assert [p.serial for p in load_basestation_profiles(tmp_path)] == ["X"]


def test_no_emit_callable_is_silent_not_an_error(tmp_path):
    save_basestation(repo_root=tmp_path, profile=_p("X"), is_new=True,
                     audit_emit=None)
    assert len(load_basestation_profiles(tmp_path)) == 1


# --------------------------------------------------------------------------- #
# ⚠️ What this service deliberately does NOT have                              #
# --------------------------------------------------------------------------- #


def test_there_is_no_device_level_staleness_helper():
    """The aircraft service carries `cal_date_is_stale` / `nuc_staleness_level`
    because a camera's calibration ages. A base station has no equivalent
    per-device clock — what ages is the SETUP, which is per-flight (β3). A
    device-level staleness flag would imply this catalog knows something about a
    flight that it does not."""
    import terranova_operator.services.basestations as svc

    assert not hasattr(svc, "cal_date_is_stale")
    assert not hasattr(svc, "nuc_staleness_level")
