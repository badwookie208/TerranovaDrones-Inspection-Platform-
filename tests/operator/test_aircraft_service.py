"""Tests for ``terranova_operator.services.aircraft`` — the Qt-free
wrapper service mediating between the Aircraft screen / form and
``tnv.aircraft_profiles``.

PR β of the G7 arc. Covers:

* save_aircraft happy path → create / update; emits the matching
  event type; updated event carries changed_fields
* save_aircraft serial-collision → AircraftSaveError
* save_aircraft update with missing serial → ValueError
* save_aircraft disk failure → AircraftSaveError wraps OSError
* decommission_aircraft happy path + missing serial + already-
  decommissioned guards
* cal_date_is_stale + nuc_staleness_level threshold math
* Empty / malformed dates fall through to "no opinion" (False / "")
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

# This service is Qt-free so it doesn't need importorskip("PySide6").

from tnv.aircraft_profiles import (
    AircraftProfile,
    load_profiles,
    save_profiles,
)

from terranova_operator.services.aircraft import (
    AircraftSaveError,
    CAL_DATE_STALE_DAYS,
    NUC_RED_DAYS,
    NUC_YELLOW_DAYS,
    cal_date_is_stale,
    decommission_aircraft,
    load_aircraft_profiles,
    nuc_staleness_level,
    save_aircraft,
)


# ---------------------------------------------------------------------------
# save_aircraft
# ---------------------------------------------------------------------------


def test_save_aircraft_creates_new_profile_and_emits(tmp_path):
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    profile = AircraftProfile(serial="SN1", model="M3T")
    saved = save_aircraft(
        repo_root=tmp_path, profile=profile, is_new=True,
        audit_emit=_record,
    )
    assert saved.serial == "SN1"
    assert load_profiles(tmp_path) == [profile]
    assert len(emitted) == 1
    assert emitted[0]["event_type"] == "aircraft_profile.created"
    assert emitted[0]["details"]["serial"] == "SN1"


def test_save_aircraft_updates_existing_profile_and_emits_changed_fields(
    tmp_path,
):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T", emissivity=0.88)],
        tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    updated = AircraftProfile(serial="SN1", model="M3T", emissivity=0.92)
    save_aircraft(
        repo_root=tmp_path, profile=updated, is_new=False,
        audit_emit=_record,
    )
    on_disk = load_profiles(tmp_path)
    assert on_disk == [updated]
    assert emitted[0]["event_type"] == "aircraft_profile.updated"
    assert "emissivity" in emitted[0]["details"]["changed_fields"]


def test_save_aircraft_rejects_serial_collision_with_active_profile(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    profile = AircraftProfile(serial="SN1", model="H20T")
    with pytest.raises(AircraftSaveError, match="already in use"):
        save_aircraft(
            repo_root=tmp_path, profile=profile, is_new=True,
        )


def test_save_aircraft_allows_serial_reuse_after_decommission(tmp_path):
    """G7 transfer case (drone sold + replaced)."""
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )
    fresh = AircraftProfile(serial="SN1", model="M30T", display_name="Replace")
    save_aircraft(
        repo_root=tmp_path, profile=fresh, is_new=True,
    )
    on_disk = load_profiles(tmp_path)
    # Both records present: the decommissioned + the new active.
    assert len(on_disk) == 2


def test_save_aircraft_edit_missing_serial_raises_value_error(tmp_path):
    """Edit mode against a missing record indicates a screen bug;
    surface as ValueError so it's distinguishable from a normal
    save failure."""
    profile = AircraftProfile(serial="SN1", model="M3T")
    with pytest.raises(ValueError, match="no profile with serial"):
        save_aircraft(
            repo_root=tmp_path, profile=profile, is_new=False,
        )


def test_save_aircraft_disk_failure_wraps_oserror_as_save_error(tmp_path):
    profile = AircraftProfile(serial="SN1", model="M3T")
    with patch(
        "terranova_operator.services.aircraft.save_profiles",
        side_effect=OSError("disk full"),
    ):
        with pytest.raises(AircraftSaveError, match="disk full"):
            save_aircraft(
                repo_root=tmp_path, profile=profile, is_new=True,
            )


def test_save_aircraft_no_audit_callback_does_not_raise(tmp_path):
    """audit_emit=None must still complete the save without
    emitting anything — production callers may want to skip the
    audit emit for migration paths."""
    profile = AircraftProfile(serial="SN1", model="M3T")
    save_aircraft(
        repo_root=tmp_path, profile=profile, is_new=True,
        audit_emit=None,
    )
    assert load_profiles(tmp_path) == [profile]


def test_load_aircraft_profiles_passes_through_to_tnv(tmp_path):
    save_profiles(
        [
            AircraftProfile(serial="SN1", model="M3T"),
            AircraftProfile(serial="SN2", model="H20T"),
        ],
        tmp_path,
    )
    assert len(load_aircraft_profiles(tmp_path)) == 2


# ---------------------------------------------------------------------------
# decommission_aircraft
# ---------------------------------------------------------------------------


def test_decommission_aircraft_happy_path(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    emitted: list[dict] = []

    def _record(**kwargs):
        emitted.append(kwargs)

    result = decommission_aircraft(
        repo_root=tmp_path, serial="SN1",
        decommissioned_at_utc="2026-06-27",
        audit_emit=_record,
    )
    assert result.decommissioned_at_utc == "2026-06-27"
    assert result.is_active is False
    on_disk = load_profiles(tmp_path)
    assert on_disk[0].decommissioned_at_utc == "2026-06-27"
    assert emitted[0]["event_type"] == "aircraft_profile.decommissioned"


def test_decommission_aircraft_defaults_to_today_utc(tmp_path):
    save_profiles(
        [AircraftProfile(serial="SN1", model="M3T")], tmp_path,
    )
    result = decommission_aircraft(repo_root=tmp_path, serial="SN1")
    # YYYY-MM-DD shape; we don't assert the exact date because tests
    # run on any day, but we DO assert it's a 10-char ISO date.
    assert len(result.decommissioned_at_utc) == 10
    assert result.decommissioned_at_utc[4] == "-"
    assert result.decommissioned_at_utc[7] == "-"


def test_decommission_aircraft_missing_serial_raises_save_error(tmp_path):
    with pytest.raises(AircraftSaveError, match="no profile"):
        decommission_aircraft(repo_root=tmp_path, serial="NOPE")


def test_decommission_aircraft_already_decommissioned_raises_save_error(tmp_path):
    save_profiles(
        [
            AircraftProfile(
                serial="SN1", model="M3T",
                decommissioned_at_utc="2026-05-01",
            ),
        ],
        tmp_path,
    )
    with pytest.raises(AircraftSaveError, match="already decommissioned"):
        decommission_aircraft(repo_root=tmp_path, serial="SN1")


# ---------------------------------------------------------------------------
# cal_date_is_stale
# ---------------------------------------------------------------------------


def test_cal_date_is_stale_true_when_older_than_threshold():
    # Today = 2026-06-27; threshold = 2 years (730 days).
    # Cal date 2024-01-01 → age ~907 days → stale.
    assert cal_date_is_stale("2024-01-01", today="2026-06-27") is True


def test_cal_date_is_stale_false_when_within_threshold():
    # Cal date 2025-06-01 → age ~391 days < 730 → not stale.
    assert cal_date_is_stale("2025-06-01", today="2026-06-27") is False


def test_cal_date_is_stale_false_for_blank_date():
    """No opinion when blank — the form surfaces 'unknown' elsewhere."""
    assert cal_date_is_stale("") is False
    assert cal_date_is_stale("   ") is False


def test_cal_date_is_stale_false_for_malformed_date():
    """Malformed dates fall through to no-opinion rather than
    crashing the form."""
    assert cal_date_is_stale("not-a-date", today="2026-06-27") is False
    assert cal_date_is_stale("2026/06/27", today="2026-06-27") is False


def test_cal_date_stale_days_constant():
    """The threshold matches the camera-cal arc's 2-year precedent."""
    assert CAL_DATE_STALE_DAYS == 730


# ---------------------------------------------------------------------------
# nuc_staleness_level
# ---------------------------------------------------------------------------


def test_nuc_staleness_level_returns_red_when_over_30d():
    # Today = 2026-06-27; NUC 2026-05-01 → age ~57d > 30d.
    assert nuc_staleness_level(
        "2026-05-01", today="2026-06-27",
    ) == "red"


def test_nuc_staleness_level_returns_yellow_for_8_to_30d():
    # NUC 2026-06-15 → age 12d → yellow.
    assert nuc_staleness_level(
        "2026-06-15", today="2026-06-27",
    ) == "yellow"


def test_nuc_staleness_level_returns_empty_within_7d():
    # NUC 2026-06-21 → age 6d → no color.
    assert nuc_staleness_level(
        "2026-06-21", today="2026-06-27",
    ) == ""


def test_nuc_staleness_level_handles_timestamp_form():
    """The function should accept full ISO 8601 timestamps + ignore
    time-of-day."""
    assert nuc_staleness_level(
        "2026-05-01T18:30:00Z", today="2026-06-27",
    ) == "red"


def test_nuc_staleness_level_returns_empty_for_blank():
    """A fresh profile (never NUC'd) gets no alarming color."""
    assert nuc_staleness_level("") == ""
    assert nuc_staleness_level("   ") == ""


def test_nuc_staleness_level_returns_empty_for_malformed():
    assert nuc_staleness_level("not-a-date", today="2026-06-27") == ""


def test_nuc_threshold_constants():
    """The thresholds match the scoping memo's Q2 defaults: NUC
    yellow > 7d, red > 30d."""
    assert NUC_YELLOW_DAYS == 7
    assert NUC_RED_DAYS == 30
