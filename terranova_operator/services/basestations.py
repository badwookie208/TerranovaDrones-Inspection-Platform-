from __future__ import annotations

"""Qt-free wrapper service mediating between the Base stations screen
(G8 PR β2b) and :mod:`tnv.basestation_profiles`.

G8 PR β2a. Memo: ``docs/scoping/equipment-catalog-arc-2026-08-09.md``.

Per the ``services/<feature>.py`` pattern from the operator-GUI parity arc, Qt
screens never import :mod:`tnv.*` CLI primitives directly — a CLI exit on bad
input would kill the operator app. This module is the boundary: it owns the
platform-event emit and the ``decommissioned_at_utc`` date stamping so the
screen layer stays focused on widget wiring.

Deliberately mirrors :mod:`terranova_operator.services.aircraft` field for
field, so the β2b screen can mirror ``screens/aircraft.py`` and an operator
moving between the two screens meets identical behaviour.

Save failures surface as :class:`BasestationSaveError` (a
:class:`RuntimeError`) so the screen can ``QMessageBox.critical`` without
crashing the app. Read failures are absorbed by
:func:`tnv.basestation_profiles.load_profiles`'s best-effort contract and
surface as an empty list.

⚠️ NO STALENESS HELPERS HERE, unlike the aircraft service. That module carries
`cal_date_is_stale` / `nuc_staleness_level` because a camera's calibration ages.
A base station has no equivalent per-device clock — what ages is the SETUP
(antenna height, correction source), which is per-flight and lives in
``site.toml``'s ``[rtk]`` block (β3), not here. Adding a device-level staleness
flag would imply this catalog knows something about a flight that it does not.
"""

import logging
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from tnv.basestation_profiles import (
    BasestationProfile,
    load_profiles,
    save_profiles,
    serial_is_active,
)

logger = logging.getLogger(__name__)


class BasestationSaveError(RuntimeError):
    """Raised by :func:`save_basestation` when the disk write failed.

    Subclasses :class:`RuntimeError` so a screen-level handler can catch
    ``(OSError, RuntimeError)`` and surface a single ``QMessageBox.critical``,
    matching the existing aircraft + customer write patterns.
    """


def load_basestation_profiles(repo_root: Path) -> list[BasestationProfile]:
    """Return every profile in the file, active + decommissioned.

    Best-effort — wraps :func:`tnv.basestation_profiles.load_profiles`.
    Decommissioned records are included on purpose: a historical flight may
    reference a retired base station, and the screen must be able to show it.
    """
    return load_profiles(repo_root)


def save_basestation(
    *,
    repo_root: Path,
    profile: BasestationProfile,
    is_new: bool,
    audit_emit: Callable[..., None] | None = None,
) -> BasestationProfile:
    """Save *profile* + emit the matching audit event.

    Appends when *is_new*, otherwise replaces the entry with the matching
    ``serial``. Re-uses :func:`tnv.basestation_profiles.serial_is_active` for
    the collision check so callers do not duplicate the rule.

    Parameters
    ----------
    repo_root
        Repo root containing (or about to contain)
        ``config/basestation_profiles.toml``.
    profile
        Fully-populated :class:`BasestationProfile`.
    is_new
        True to append a brand-new profile; False to replace in place.
    audit_emit
        Injection seam. ``None`` runs silently; production callers pass
        :func:`tnv.audit_log.emit_platform_event`.

    Raises
    ------
    BasestationSaveError
        When *is_new* and the serial is already used by an ACTIVE profile, or
        when the disk write fails.
    ValueError
        When *is_new* is False and no profile with that serial exists — that is
        a screen bug (edit opened against a missing record), not operator error,
        so it gets a different exception type deliberately.
    """
    profiles = load_profiles(repo_root)

    if is_new:
        # Collision is checked against ACTIVE profiles only: a decommissioned
        # record keeps its serial forever (historical flights reference it), so
        # blocking reuse against retired entries would eventually exhaust the
        # operator's own serial space for no safety gain.
        if serial_is_active(profile.serial, profiles):
            raise BasestationSaveError(
                f"serial {profile.serial!r} is already in use by an active "
                "base station; pick a different serial or decommission the "
                "existing one first."
            )
        updated_list = list(profiles) + [profile]
        event_type = "basestation_profile.created"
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
        event_type = "basestation_profile.updated"
        extra = {"changed_fields": list(_diff_fields(existing, profile))}

    try:
        save_profiles(updated_list, repo_root)
    except OSError as exc:
        raise BasestationSaveError(f"could not save profile: {exc}") from exc

    _emit(
        audit_emit, repo_root=repo_root,
        event_type=event_type, profile=profile, extra=extra,
    )
    return profile


def decommission_basestation(
    *,
    repo_root: Path,
    serial: str,
    decommissioned_at_utc: str | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> BasestationProfile:
    """Mark *serial* decommissioned + emit the audit event.

    Defaults to today's UTC date. Raises :class:`BasestationSaveError` — NOT
    :class:`ValueError` — when the serial is missing or already decommissioned,
    so the screen surfaces both through the same message-box path it uses for
    save failures.

    🔑 The record is RETIRED, never deleted. A flight that used this base
    station still references the serial, and the record is what makes that
    reference resolvable.
    """
    profiles = load_profiles(repo_root)
    existing = next((p for p in profiles if p.serial == serial), None)
    if existing is None:
        raise BasestationSaveError(f"no profile with serial {serial!r} found")
    if not existing.is_active:
        raise BasestationSaveError(
            f"profile {serial!r} is already decommissioned "
            f"(date {existing.decommissioned_at_utc!r})"
        )

    date_str = decommissioned_at_utc or _today_iso_date()
    decommissioned = replace(existing, decommissioned_at_utc=date_str)
    updated_list = [
        decommissioned if p.serial == serial else p for p in profiles
    ]
    try:
        save_profiles(updated_list, repo_root)
    except OSError as exc:
        raise BasestationSaveError(f"could not save profile: {exc}") from exc

    _emit(
        audit_emit, repo_root=repo_root,
        event_type="basestation_profile.decommissioned",
        profile=decommissioned,
    )
    return decommissioned


def _diff_fields(
    before: BasestationProfile, after: BasestationProfile,
) -> tuple[str, ...]:
    """Names of the fields that differ between two profiles.

    ⚠️ `serial` is absent deliberately: it is the primary key, so a change to it
    is a different record rather than an edit, and the save path matches on it.
    """
    changed: list[str] = []
    for attr in (
        "model", "display_name", "typical_antenna_height_m", "notes",
        "decommissioned_at_utc",
    ):
        if getattr(before, attr) != getattr(after, attr):
            changed.append(attr)
    return tuple(changed)


def _emit(
    audit_emit: Callable[..., None] | None,
    *,
    repo_root: Path,
    event_type: str,
    profile: BasestationProfile,
    extra: dict | None = None,
) -> None:
    """Best-effort platform-event emit. Never raises.

    ⚠️ The bare ``except`` is the audit-log contract, not laziness: an audit
    failure must not fail the operator's save. It logs with ``exception()`` so
    the failure is visible rather than silent — the #558 lesson, where a
    swallowing handler with an unbound logger killed the very run it protected.
    """
    if audit_emit is None:
        return
    details = {
        "serial": profile.serial,
        "model": profile.model,
        "display_name": profile.display_name,
        "decommissioned_at_utc": profile.decommissioned_at_utc,
    }
    if extra:
        details.update(extra)
    try:
        audit_emit(
            repo_root=repo_root,
            event_type=event_type,
            severity="info",
            actor="terranova_operator.basestations",
            tenant_id="",
            details=details,
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "terranova_operator.services.basestations: audit emit failed "
            "for %s", event_type,
        )


def _today_iso_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


__all__ = [
    "BasestationSaveError",
    "decommission_basestation",
    "load_basestation_profiles",
    "save_basestation",
]
