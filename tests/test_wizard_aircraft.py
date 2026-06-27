"""Tests for ``tnv.wizard.aircraft`` — the CRUD wizard over
``config/aircraft_profiles.toml``.

PR α of the G7 arc. Covers:

* Action picker — numbered + named pick, quit / EOF / Ctrl-C all
  return empty string (signals cancel)
* `add` — happy path writes + emits, serial collision rejected
* `update` — re-prompts with current values as defaults,
  ``changed_fields`` carries the diff, no-change path returns
  unchanged with `no_changes` aborted_reason
* `decommission` — sets `decommissioned_at_utc`, emits, refuses
  to re-decommission an already-decommissioned profile
* `list` + `show` — read-only paths emit nothing, work with
  empty profile file
* Confirm-prompt declined → nothing written
* Save failure surfaces aborted_reason starting with ``save_failed``
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable
from unittest.mock import patch

import pytest

from tnv.aircraft_profiles import (
    AircraftProfile,
    get_profile_by_serial,
    load_profiles,
    save_profiles,
)
from tnv.wizard import aircraft as wizard_aircraft


def _make_prompt(answers: list[str]) -> Callable[[str], str]:
    """Build a callable that pops one answer from *answers* per call.

    Raises ``IndexError`` when the wizard tries to prompt past the
    end of the script — surfaces test bugs where the production
    code asks more questions than the test scripted.
    """
    iterator = iter(answers)

    def _prompt(label: str) -> str:
        try:
            return next(iterator)
        except StopIteration:
            raise IndexError(
                f"prompt called with {label!r} but no more scripted "
                "answers available"
            )

    return _prompt


# ---------------------------------------------------------------------------
# Action picker
# ---------------------------------------------------------------------------


def test_pick_action_returns_empty_on_quit():
    prompt = _make_prompt(["q"])
    assert wizard_aircraft._pick_action(prompt) == ""


def test_pick_action_returns_empty_on_blank():
    prompt = _make_prompt([""])
    assert wizard_aircraft._pick_action(prompt) == ""


def test_pick_action_returns_empty_on_eof():
    def _eof_prompt(_label: str) -> str:
        raise EOFError

    assert wizard_aircraft._pick_action(_eof_prompt) == ""


def test_pick_action_returns_empty_on_keyboard_interrupt():
    def _ki_prompt(_label: str) -> str:
        raise KeyboardInterrupt

    assert wizard_aircraft._pick_action(_ki_prompt) == ""


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1", "add"),
        ("2", "list"),
        ("3", "show"),
        ("4", "update"),
        ("5", "decommission"),
    ],
)
def test_pick_action_numbered(raw, expected):
    prompt = _make_prompt([raw])
    assert wizard_aircraft._pick_action(prompt) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("add", "add"),
        ("LIST", "list"),
        ("  show  ", "show"),
        ("decommission", "decommission"),
    ],
)
def test_pick_action_named_case_insensitive(raw, expected):
    prompt = _make_prompt([raw])
    assert wizard_aircraft._pick_action(prompt) == expected


def test_pick_action_invalid_then_valid():
    prompt = _make_prompt(["bogus", "0", "1"])
    assert wizard_aircraft._pick_action(prompt) == "add"


# ---------------------------------------------------------------------------
# run_wizard: rejects invalid action
# ---------------------------------------------------------------------------


def test_run_wizard_rejects_unknown_action(tmp_path):
    with pytest.raises(ValueError, match="unknown action"):
        wizard_aircraft.run_wizard(
            repo_root=tmp_path, action="frobnicate",
        )


def test_run_wizard_returns_cancel_on_action_picker_quit(tmp_path):
    prompt = _make_prompt(["q"])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="", prompt=prompt,
    )
    assert result.written is False
    assert result.aborted_reason == "action_picker_cancelled"


# ---------------------------------------------------------------------------
# Action: list
# ---------------------------------------------------------------------------


def test_list_empty_prints_helpful_message(tmp_path, capsys):
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="list",
    )
    assert result.action == "list"
    assert result.written is False
    out = capsys.readouterr().out
    assert "No aircraft profiles defined yet" in out


def test_list_emits_no_audit_event(tmp_path):
    """Read-only path — audit_emit must NOT be called."""
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="list", audit_emit=_record,
    )
    assert emitted == []


def test_list_prints_active_and_decommissioned(tmp_path, capsys):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
            ),
            AircraftProfile(
                serial="SN2", model="H30T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )
    wizard_aircraft.run_wizard(repo_root=tmp_path, action="list")
    out = capsys.readouterr().out
    assert "Active aircraft (1)" in out
    assert "Charlie" in out
    assert "Decommissioned (1)" in out
    assert "SN2" in out


# ---------------------------------------------------------------------------
# Action: show
# ---------------------------------------------------------------------------


def test_show_with_serial_arg_prints_profile(tmp_path, capsys):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T", display_name="Charlie")],
        tmp_path,
    )
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="show", serial="SN1",
    )
    assert result.profile is not None
    assert result.profile.serial == "SN1"
    out = capsys.readouterr().out
    assert "Charlie (s/n SN1) — M3T" in out


def test_show_with_missing_serial_returns_not_found(tmp_path, capsys):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="show", serial="NOPE",
    )
    assert result.aborted_reason == "profile_not_found"
    assert "No profile found" in capsys.readouterr().out


def test_show_emits_no_audit_event(tmp_path):
    emitted: list[dict] = []
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )

    def _record(**kwargs):
        emitted.append(kwargs)

    wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="show", serial="SN1",
        audit_emit=_record,
    )
    assert emitted == []


# ---------------------------------------------------------------------------
# Action: add
# ---------------------------------------------------------------------------


def _add_prompts(*, model="m3t", display_name="Charlie",
                 emissivity="0.88", sensor_cal="DJI-2024", cal_date="2024-07-15",
                 nuc="2026-06-21T18:30:00Z", distance="40", notes="",
                 confirm="y"):
    """Build the prompt sequence for the add flow's field collection.

    Order matches `_collect_fields` in tnv/wizard/aircraft.py.
    """
    return [
        model,                  # ask_choice model
        display_name,           # ask_string display_name
        emissivity,             # ask_float emissivity
        sensor_cal,             # ask_string sensor_calibration_id
        cal_date,               # ask_string calibration_date_utc
        nuc,                    # ask_string nuc_last_done_utc
        distance,               # ask_float distance_to_target_m
        notes,                  # ask_string notes
        confirm,                # confirm write
    ]


def test_add_happy_path_writes_profile_and_emits(tmp_path):
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    prompt = _make_prompt(_add_prompts())
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="add", serial="SN1",
        prompt=prompt, audit_emit=_record,
    )
    assert result.written is True
    assert result.profile is not None
    assert result.profile.serial == "SN1"
    assert result.profile.model == "M3T"
    assert result.profile.display_name == "Charlie"

    # On disk.
    loaded = load_profiles(tmp_path)
    assert len(loaded) == 1
    assert loaded[0].serial == "SN1"

    # Audit event fired.
    assert len(emitted) == 1
    assert emitted[0]["event_type"] == "aircraft_profile.created"
    assert emitted[0]["details"]["serial"] == "SN1"
    assert emitted[0]["details"]["model"] == "M3T"


def test_add_rejects_serial_collision_with_active_profile(tmp_path, capsys):
    """Re-using a serial that's already active must be refused."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="add", serial="SN1",
        prompt=_make_prompt([]),  # should never prompt
        audit_emit=_record,
    )
    assert result.written is False
    assert result.aborted_reason == "serial_already_active"
    assert "already in use" in capsys.readouterr().out
    assert emitted == []  # no event on the rejected path


def test_add_accepts_serial_after_decommission(tmp_path):
    """Decommissioned serials can be re-used per the G7 transfer
    case (drone sold + replaced)."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )

    prompt = _make_prompt(_add_prompts(model="m30t", display_name="Delta"))
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="add", serial="SN1", prompt=prompt,
    )
    assert result.written is True
    loaded = load_profiles(tmp_path)
    # Both entries on disk: the decommissioned one + the new one.
    assert len(loaded) == 2
    serials = [p.serial for p in loaded]
    assert serials.count("SN1") == 2


def test_add_confirm_declined_writes_nothing(tmp_path):
    """Operator types 'n' at the confirm prompt → no write, no audit."""
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    prompt = _make_prompt(_add_prompts(confirm="n"))
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="add", serial="SN1",
        prompt=prompt, audit_emit=_record,
    )
    assert result.written is False
    assert result.aborted_reason == "confirm_declined"
    assert load_profiles(tmp_path) == []
    assert emitted == []


def test_add_prompts_for_serial_when_not_provided(tmp_path):
    """No --serial arg → wizard prompts for it interactively."""
    prompt = _make_prompt(["SN1", *_add_prompts()])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="add", prompt=prompt,
    )
    assert result.written is True
    assert result.serial == "SN1"


def test_add_serial_re_prompts_after_collision(tmp_path):
    """Operator types a colliding serial → re-prompts until they
    type a valid one."""
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )

    prompt = _make_prompt(["SN1", "SN2", *_add_prompts()])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="add", prompt=prompt,
    )
    assert result.written is True
    assert result.serial == "SN2"


# ---------------------------------------------------------------------------
# Action: update
# ---------------------------------------------------------------------------


def test_update_happy_path_changes_fields_and_emits(tmp_path):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T", display_name="Charlie",
                emissivity=0.88,
            ),
        ],
        tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    # Update flow re-prompts every field with the existing value as
    # default. Press Enter to keep model + display_name; change
    # emissivity 0.88 → 0.92. Leave other strings blank (default to
    # existing blank). Confirm Y.
    prompt = _make_prompt([
        "",        # model (Enter keeps M3T → "m3t")
        "",        # display_name (Enter keeps Charlie)
        "0.92",    # emissivity changed
        "",        # sensor_calibration_id (still blank)
        "",        # calibration_date_utc
        "",        # nuc_last_done_utc
        "",        # distance_to_target_m
        "",        # notes
        "y",       # confirm
    ])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="update", serial="SN1",
        prompt=prompt, audit_emit=_record,
    )
    assert result.written is True
    assert "emissivity" in result.changed_fields
    assert len(emitted) == 1
    assert emitted[0]["event_type"] == "aircraft_profile.updated"
    assert "emissivity" in emitted[0]["details"]["changed_fields"]


def test_update_no_change_returns_no_changes_reason(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T", emissivity=0.88)],
        tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    # Press Enter on every field; no confirm prompt because the
    # wizard short-circuits "no changes" before confirm.
    prompt = _make_prompt(["", "", "", "", "", "", "", ""])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="update", serial="SN1",
        prompt=prompt, audit_emit=_record,
    )
    assert result.written is False
    assert result.aborted_reason == "no_changes"
    assert emitted == []  # no audit event when nothing changed


def test_update_missing_serial_returns_not_found(tmp_path):
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="update", serial="NOPE",
    )
    assert result.written is False
    assert result.aborted_reason == "profile_not_found"


# ---------------------------------------------------------------------------
# Action: decommission
# ---------------------------------------------------------------------------


def test_decommission_happy_path_writes_and_emits(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    prompt = _make_prompt([
        "2026-06-27",  # decommission date
        "y",           # confirm
    ])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="decommission", serial="SN1",
        prompt=prompt, audit_emit=_record,
    )
    assert result.written is True

    # On disk: the profile is now decommissioned.
    loaded = load_profiles(tmp_path)
    assert len(loaded) == 1
    assert loaded[0].decommissioned_at_utc == "2026-06-27"
    assert loaded[0].is_active is False

    # Audit event.
    assert len(emitted) == 1
    assert emitted[0]["event_type"] == "aircraft_profile.decommissioned"
    assert emitted[0]["details"]["serial"] == "SN1"
    assert emitted[0]["details"]["decommissioned_at_utc"] == "2026-06-27"


def test_decommission_refuses_already_decommissioned(tmp_path):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="decommission", serial="SN1",
        prompt=_make_prompt([]),  # should never prompt for a date
        audit_emit=_record,
    )
    assert result.written is False
    assert result.aborted_reason == "already_decommissioned"
    assert emitted == []


def test_decommission_re_prompts_on_invalid_date(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    prompt = _make_prompt([
        "not-a-date",        # invalid → re-prompt
        "2026/06/27",        # still invalid (wrong format) → re-prompt
        "2026-06-27",        # valid
        "y",                 # confirm
    ])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="decommission", serial="SN1",
        prompt=prompt,
    )
    assert result.written is True


def test_decommission_confirm_declined_writes_nothing(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    prompt = _make_prompt(["2026-06-27", "n"])
    result = wizard_aircraft.run_wizard(
        repo_root=tmp_path, action="decommission", serial="SN1",
        prompt=prompt, audit_emit=_record,
    )
    assert result.written is False
    assert result.aborted_reason == "confirm_declined"
    loaded = load_profiles(tmp_path)
    assert loaded[0].is_active is True  # unchanged on disk
    assert emitted == []


# ---------------------------------------------------------------------------
# Save failure surfaces aborted_reason
# ---------------------------------------------------------------------------


def test_save_failure_returns_save_failed_reason(tmp_path):
    """OSError from save_profiles → wizard surfaces save_failed
    rather than crashing."""
    prompt = _make_prompt(_add_prompts())
    with patch.object(
        wizard_aircraft, "save_profiles",
        side_effect=OSError("disk full"),
    ):
        result = wizard_aircraft.run_wizard(
            repo_root=tmp_path, action="add", serial="SN1",
            prompt=prompt,
        )
    assert result.written is False
    assert result.aborted_reason.startswith("save_failed")
    assert "disk full" in result.aborted_reason
