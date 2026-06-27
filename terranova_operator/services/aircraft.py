from __future__ import annotations

"""Qt-free wrapper service mediating between :class:`AircraftScreen`
+ :class:`AircraftFormDialog` and :mod:`tnv.aircraft_profiles`.

PR β of the G7 arc. Per the ``services/<feature>.py`` pattern from
the operator-GUI parity arc (memo
``docs/scoping/operator-gui-parity-arc-2026-06-14.md``), Qt screens
never import :mod:`tnv.*` CLI primitives directly — CLI exits on
bad input would kill the operator app. This module is the
boundary: it owns the platform-event emit + the
``decommissioned_at_utc`` date stamping + the staleness threshold
calls so the screen layer stays focused on widget wiring.

Save failures surface as :class:`AircraftSaveError` (subclass of
:class:`RuntimeError`) so the screen can :class:`QMessageBox`-
critical without crashing the app. Read failures are absorbed by
the underlying :func:`tnv.aircraft_profiles.load_profiles`'s
best-effort contract and surface as an empty list.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from tnv.aircraft_profiles import (
    AircraftProfile,
    load_profiles,
    save_profiles,
    serial_is_active,
)

logger = logging.getLogger(__name__)


#: Stale-flag thresholds — pending owner confirmation at PR β review
#: per Q2 of the scoping memo. Defaults match the camera-cal arc's
#: stale-calibration precedent (PR α, > 2 years for factory cal) +
#: a 7d/30d split for NUC drawn from M3T/H30T operational practice
#: (M3T uplift-stage NUC has minutes-to-hours stability; >7d is
#: "you probably forgot to NUC before this flight").
CAL_DATE_STALE_DAYS: int = 365 * 2
NUC_YELLOW_DAYS: int = 7
NUC_RED_DAYS: int = 30


class AircraftSaveError(RuntimeError):
    """Raised by :func:`save_aircraft` when the disk write failed.

    Subclasses :class:`RuntimeError` so a screen-level handler can
    catch either ``(OSError, RuntimeError)`` and surface a single
    :class:`QMessageBox`-critical, matching the existing customer-
    write pattern.
    """


def load_aircraft_profiles(repo_root: Path) -> list[AircraftProfile]:
    """Return every profile in the file, active + decommissioned.

    Best-effort — wraps :func:`tnv.aircraft_profiles.load_profiles`.
    """
    return load_profiles(repo_root)


def save_aircraft(
    *,
    repo_root: Path,
    profile: AircraftProfile,
    is_new: bool,
    audit_emit: Callable[..., None] | None = None,
) -> AircraftProfile:
    """Save *profile* + emit the matching audit event.

    Loads existing profiles, then either appends (when *is_new*) or
    replaces the entry with matching ``serial``. Re-uses the
    active-serial collision check from
    :func:`tnv.aircraft_profiles.serial_is_active` so callers don't
    have to duplicate the logic.

    Parameters
    ----------
    repo_root
        Repo root containing (or about to contain)
        ``config/aircraft_profiles.toml``.
    profile
        Fully-populated :class:`AircraftProfile`.
    is_new
        True when this is a brand-new profile (append); False when
        editing an existing record (replace in place).
    audit_emit
        Injection seam for the audit emit. ``None`` runs silently;
        production callers pass
        :func:`tnv.audit_log.emit_platform_event`.

    Returns
    -------
    The saved profile (currently always == *profile*; reserved for
    future server-side normalization).

    Raises
    ------
    AircraftSaveError
        When (a) is_new and the serial is already in use by an
        active profile, or (b) the disk write fails.
    ValueError
        When *is_new* is False but no profile matching
        ``profile.serial`` exists in the file. Indicates a screen
        bug (form opened in edit mode against a missing record).
    """
    profiles = load_profiles(repo_root)

    if is_new:
        if serial_is_active(profile.serial, profiles):
            raise AircraftSaveError(
                f"serial {profile.serial!r} is already in use by an "
                "active aircraft profile; pick a different serial "
                "or decommission the existing one first."
            )
        updated_list = list(profiles) + [profile]
        event_type = "aircraft_profile.created"
        extra: dict | None = None
    else:
        existing = next(
            (p for p in profiles if p.serial == profile.serial), None,
        )
        if existing is None:
            raise ValueError(
                f"cannot edit: no profile with serial {profile.serial!r} "
                "exists in the file"
            )
        updated_list = [
            profile if p.serial == profile.serial else p for p in profiles
        ]
        event_type = "aircraft_profile.updated"
        extra = {"changed_fields": list(_diff_fields(existing, profile))}

    try:
        save_profiles(updated_list, repo_root)
    except OSError as exc:
        raise AircraftSaveError(f"could not save profile: {exc}") from exc

    _emit(
        audit_emit, repo_root=repo_root,
        event_type=event_type, profile=profile, extra=extra,
    )
    return profile


def decommission_aircraft(
    *,
    repo_root: Path,
    serial: str,
    decommissioned_at_utc: str | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> AircraftProfile:
    """Mark *serial* as decommissioned + emit the audit event.

    Defaults to today's UTC date when *decommissioned_at_utc* is
    not provided. Raises :class:`AircraftSaveError` when the serial
    isn't found or the disk write fails. Raises
    :class:`AircraftSaveError` (NOT :class:`ValueError`) on
    already-decommissioned so the screen can surface the message
    via the same QMessageBox path it uses for save failures.
    """
    profiles = load_profiles(repo_root)
    existing = next((p for p in profiles if p.serial == serial), None)
    if existing is None:
        raise AircraftSaveError(
            f"no profile with serial {serial!r} found"
        )
    if not existing.is_active:
        raise AircraftSaveError(
            f"profile {serial!r} is already decommissioned "
            f"(date {existing.decommissioned_at_utc!r})"
        )

    date_str = decommissioned_at_utc or _today_iso_date()
    from dataclasses import replace
    decommissioned = replace(existing, decommissioned_at_utc=date_str)
    updated_list = [
        decommissioned if p.serial == serial else p for p in profiles
    ]
    try:
        save_profiles(updated_list, repo_root)
    except OSError as exc:
        raise AircraftSaveError(
            f"could not save profile: {exc}"
        ) from exc

    _emit(
        audit_emit, repo_root=repo_root,
        event_type="aircraft_profile.decommissioned",
        profile=decommissioned,
    )
    return decommissioned


# ---------------------------------------------------------------------------
# Staleness helpers (consumed by AircraftFormDialog + the screen's
# table-cell rendering)
# ---------------------------------------------------------------------------


def cal_date_is_stale(calibration_date_utc: str, *, today: str = "") -> bool:
    """Return True when *calibration_date_utc* is older than
    :data:`CAL_DATE_STALE_DAYS` days. Empty string → False
    (no opinion about a blank field; the GUI surfaces "Cal date
    unknown" elsewhere)."""
    if not calibration_date_utc.strip():
        return False
    age = _days_since_iso_date(calibration_date_utc, today_iso=today)
    if age is None:
        return False
    return age > CAL_DATE_STALE_DAYS


def nuc_staleness_level(nuc_last_done_utc: str, *, today: str = "") -> str:
    """Return one of ``""`` / ``"yellow"`` / ``"red"`` based on
    *nuc_last_done_utc* age.

    ``""``     — blank field OR age <= :data:`NUC_YELLOW_DAYS`
    ``yellow`` — age in (:data:`NUC_YELLOW_DAYS`, :data:`NUC_RED_DAYS`]
    ``red``    — age > :data:`NUC_RED_DAYS`

    Blank gets no color so a fresh profile (NUC never recorded)
    doesn't flash alarming colors on first save — the operator
    might genuinely not know the last NUC date for a newly added
    aircraft, and the GUI can flag that separately as "consider
    running a NUC before next flight".
    """
    if not nuc_last_done_utc.strip():
        return ""
    age = _days_since_iso_date(nuc_last_done_utc, today_iso=today)
    if age is None:
        return ""
    if age > NUC_RED_DAYS:
        return "red"
    if age > NUC_YELLOW_DAYS:
        return "yellow"
    return ""


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _diff_fields(
    before: AircraftProfile, after: AircraftProfile,
) -> tuple[str, ...]:
    """Return the names of fields that differ between two profiles.

    Mirrors :func:`tnv.wizard.aircraft._diff_fields` so CLI + GUI
    emit the same ``changed_fields`` payload for the same edit.
    """
    changed: list[str] = []
    for attr in (
        "model", "display_name", "emissivity", "sensor_calibration_id",
        "calibration_date_utc", "nuc_last_done_utc",
        "distance_to_target_m", "notes", "decommissioned_at_utc",
    ):
        if getattr(before, attr) != getattr(after, attr):
            changed.append(attr)
    return tuple(changed)


def _emit(
    audit_emit: Callable[..., None] | None,
    *,
    repo_root: Path,
    event_type: str,
    profile: AircraftProfile,
    extra: dict | None = None,
) -> None:
    """Best-effort platform-event emit with the profile payload.

    Mirrors :func:`tnv.wizard.aircraft._emit`'s shape so CLI + GUI
    emit identical events. Never raises — matches the audit-log
    contract.
    """
    if audit_emit is None:
        return
    details = {
        "serial": profile.serial,
        "model": profile.model,
        "display_name": profile.display_name,
        "calibration_date_utc": profile.calibration_date_utc,
        "nuc_last_done_utc": profile.nuc_last_done_utc,
        "decommissioned_at_utc": profile.decommissioned_at_utc,
    }
    if extra:
        details.update(extra)
    try:
        audit_emit(
            repo_root=repo_root,
            event_type=event_type,
            severity="info",
            actor="terranova_operator.aircraft",
            tenant_id="",
            details=details,
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "terranova_operator.services.aircraft: audit emit failed "
            "for %s", event_type,
        )


def _today_iso_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _days_since_iso_date(value: str, *, today_iso: str = "") -> int | None:
    """Return days between *value* + today (or *today_iso*).

    Accepts date-only (``YYYY-MM-DD``) and timestamp
    (``YYYY-MM-DDTHH:MM:SSZ``) forms; ignores time-of-day. Returns
    ``None`` on parse failure so the staleness helpers can shrug
    and show no color rather than crashing on a hand-edited TOML
    typo.
    """
    if not value.strip():
        return None
    date_part = value.strip().split("T", 1)[0]
    try:
        then = datetime.strptime(date_part, "%Y-%m-%d").date()
    except ValueError:
        return None
    if today_iso:
        try:
            today = datetime.strptime(today_iso, "%Y-%m-%d").date()
        except ValueError:
            return None
    else:
        today = datetime.now(timezone.utc).date()
    return (today - then).days


__all__ = [
    "AircraftSaveError",
    "CAL_DATE_STALE_DAYS",
    "NUC_RED_DAYS",
    "NUC_YELLOW_DAYS",
    "cal_date_is_stale",
    "decommission_aircraft",
    "load_aircraft_profiles",
    "nuc_staleness_level",
    "save_aircraft",
]
