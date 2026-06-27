"""Aircraft-profile management wizard (PR α of the G7 arc).

CRUD over ``config/aircraft_profiles.toml`` — power-user secondary
path; the GUI (PR β) is the primary management surface for fresh-
hire operators per the strategic-direction memo's priority 2.

Five actions: ``add`` / ``list`` / ``show`` / ``update`` /
``decommission``. Bare-call (no ``--action``) opens an interactive
picker mirroring the wizard-family bare-call shape from PR #135.

Audit events emitted (added by PR α; see
:data:`tnv.audit_log.KNOWN_EVENT_TYPES`):

* ``aircraft_profile.created`` — fires after ``add`` writes a new
  profile.
* ``aircraft_profile.updated`` — fires after ``update`` rewrites
  an existing profile; ``details.changed_fields`` lists which
  fields differed.
* ``aircraft_profile.decommissioned`` — fires after
  ``decommission`` sets the ``decommissioned_at_utc`` field on a
  profile.

Audit events emit via :func:`tnv.audit_log.emit_platform_event`
to ``<repo_root>/.audit/audit_log.jsonl`` because aircraft profiles
are repo-level / operator-org-owned, not site-scoped or customer-
scoped.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from tnv.aircraft_profiles import (
    MODELS,
    AircraftProfile,
    active_profiles,
    get_profile_by_serial,
    load_profiles,
    resolve_profiles_path,
    save_profiles,
    serial_is_active,
)
from tnv.wizard._common import ask_choice, ask_float, ask_string

logger = logging.getLogger(__name__)


#: Valid wizard actions. Order drives the bare-call picker layout.
ACTIONS: tuple[str, ...] = (
    "add",
    "list",
    "show",
    "update",
    "decommission",
)


#: ISO 8601 date regex (YYYY-MM-DD). Permissive — full RFC 3339
#: validation lives in the GUI's QDateTimeEdit (PR β); CLI uses a
#: light regex so an operator typing a typo gets a re-prompt
#: rather than a silent accept.
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: ISO 8601 timestamp regex (YYYY-MM-DDTHH:MM:SS[Z|+HH:MM]).
#: Same posture as the date regex above.
_ISO_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(Z|[+-]\d{2}:\d{2})?$"
)


@dataclass(frozen=True)
class AircraftWizardResult:
    """Outcome of one wizard run.

    Encodes the action that ran + whether disk was written so
    callers (CLI dispatcher, future GUI hooks, tests) can branch
    on the outcome without re-loading profiles.
    """

    repo_root: Path
    profiles_path: Path
    action: str
    written: bool
    serial: str = ""
    profile: AircraftProfile | None = None
    changed_fields: tuple[str, ...] = ()
    aborted_reason: str = ""


def run_wizard(
    *,
    repo_root: Path,
    action: str = "",
    serial: str = "",
    prompt: Callable[[str], str] | None = None,
    audit_emit: Callable[..., None] | None = None,
) -> AircraftWizardResult:
    """Run the aircraft-profile wizard.

    Parameters
    ----------
    repo_root
        Repository root containing (or about to contain) the
        ``config/aircraft_profiles.toml`` file. The wizard creates
        the file + parent directory on first add.
    action
        One of :data:`ACTIONS`. Empty string opens the interactive
        picker.
    serial
        Pre-populates the serial prompt for ``add`` / ``update`` /
        ``decommission`` / ``show``. Ignored by ``list``.
    prompt
        Injection seam for tests. ``None`` uses :func:`input`.
    audit_emit
        Injection seam for the audit emit. ``None`` runs silently;
        production callers pass :func:`tnv.audit_log.emit_platform_event`.
    """
    if prompt is None:
        prompt = input
    repo_root = Path(repo_root)
    profiles_path = resolve_profiles_path(repo_root)

    chosen_action = action.strip().lower()
    if not chosen_action:
        chosen_action = _pick_action(prompt)
        if not chosen_action:
            return AircraftWizardResult(
                repo_root=repo_root,
                profiles_path=profiles_path,
                action="",
                written=False,
                aborted_reason="action_picker_cancelled",
            )

    if chosen_action not in ACTIONS:
        raise ValueError(
            f"unknown action {chosen_action!r}; "
            f"must be one of {ACTIONS}"
        )

    profiles = load_profiles(repo_root)

    if chosen_action == "list":
        return _do_list(repo_root, profiles_path, profiles)
    if chosen_action == "show":
        return _do_show(prompt, repo_root, profiles_path, profiles, serial)
    if chosen_action == "add":
        return _do_add(
            prompt, repo_root, profiles_path, profiles, serial, audit_emit,
        )
    if chosen_action == "update":
        return _do_update(
            prompt, repo_root, profiles_path, profiles, serial, audit_emit,
        )
    if chosen_action == "decommission":
        return _do_decommission(
            prompt, repo_root, profiles_path, profiles, serial, audit_emit,
        )

    # Unreachable per the ACTIONS check above, but kept for type-narrowing.
    raise RuntimeError(f"unhandled action {chosen_action!r}")  # pragma: no cover


# ---------------------------------------------------------------------------
# Action picker
# ---------------------------------------------------------------------------


_ACTION_SUMMARIES: dict[str, str] = {
    "add":           "Add a new aircraft profile",
    "list":          "List all profiles (active + decommissioned)",
    "show":          "Show one profile in full",
    "update":        "Update fields on an existing profile",
    "decommission":  "Mark a profile as decommissioned (sold / grounded)",
}


def _pick_action(prompt: Callable[[str], str]) -> str:
    """Show the action picker and return the chosen action.

    Returns empty string on EOF / Ctrl-C / explicit quit. Loops on
    invalid input until the operator types a known action name or
    its index.
    """
    print()
    print("Which action? Pick by number or name:")
    print()
    for idx, action in enumerate(ACTIONS, start=1):
        summary = _ACTION_SUMMARIES[action]
        print(f"  {idx}. {action:<14} - {summary}")
    print()
    print("  q. quit")
    print()
    while True:
        try:
            raw = prompt("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return ""
        if not raw or raw in ("q", "quit"):
            return ""
        if raw.isdigit():
            idx = int(raw)
            if 1 <= idx <= len(ACTIONS):
                return ACTIONS[idx - 1]
            print(
                f"  invalid pick - type a number 1-{len(ACTIONS)} "
                f"or one of: {' / '.join(ACTIONS)}"
            )
            continue
        if raw in ACTIONS:
            return raw
        print(
            f"  invalid pick - type a number 1-{len(ACTIONS)} or one "
            f"of: {' / '.join(ACTIONS)}"
        )


# ---------------------------------------------------------------------------
# Action: list
# ---------------------------------------------------------------------------


def _do_list(
    repo_root: Path,
    profiles_path: Path,
    profiles: list[AircraftProfile],
) -> AircraftWizardResult:
    """Print every profile (active first, then decommissioned).

    Read-only — never writes + never emits an audit event.
    """
    if not profiles:
        print()
        print(
            f"No aircraft profiles defined yet. Run `tnv wizard aircraft "
            f"--action add` to add one,"
        )
        print(
            f"or edit {profiles_path} directly. See the comment header "
            f"in that file for the schema."
        )
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="list",
            written=False,
        )

    active = active_profiles(profiles)
    decommissioned = [p for p in profiles if not p.is_active]

    print()
    print(f"Active aircraft ({len(active)}):")
    if not active:
        print("  (none — every profile is decommissioned)")
    for profile in active:
        print(f"  - {profile.display_label()}")
        if profile.nuc_last_done_utc:
            print(f"      last NUC:   {profile.nuc_last_done_utc}")
        if profile.calibration_date_utc:
            print(f"      last cal:   {profile.calibration_date_utc}")

    if decommissioned:
        print()
        print(f"Decommissioned ({len(decommissioned)}):")
        for profile in decommissioned:
            print(
                f"  - {profile.display_label()} "
                f"(decommissioned {profile.decommissioned_at_utc})"
            )

    return AircraftWizardResult(
        repo_root=repo_root,
        profiles_path=profiles_path,
        action="list",
        written=False,
    )


# ---------------------------------------------------------------------------
# Action: show
# ---------------------------------------------------------------------------


def _do_show(
    prompt: Callable[[str], str],
    repo_root: Path,
    profiles_path: Path,
    profiles: list[AircraftProfile],
    serial: str,
) -> AircraftWizardResult:
    """Print one profile in full. Read-only."""
    if not serial:
        serial = _ask_serial(prompt, "Serial to show")
        if not serial:
            return AircraftWizardResult(
                repo_root=repo_root,
                profiles_path=profiles_path,
                action="show",
                written=False,
                aborted_reason="serial_prompt_cancelled",
            )

    profile = get_profile_by_serial(serial, repo_root)
    if profile is None:
        print()
        print(f"No profile found with serial {serial!r}.")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="show",
            written=False,
            serial=serial,
            aborted_reason="profile_not_found",
        )

    print()
    print(_format_profile_detail(profile))
    return AircraftWizardResult(
        repo_root=repo_root,
        profiles_path=profiles_path,
        action="show",
        written=False,
        serial=serial,
        profile=profile,
    )


# ---------------------------------------------------------------------------
# Action: add
# ---------------------------------------------------------------------------


def _do_add(
    prompt: Callable[[str], str],
    repo_root: Path,
    profiles_path: Path,
    profiles: list[AircraftProfile],
    serial: str,
    audit_emit: Callable[..., None] | None,
) -> AircraftWizardResult:
    """Prompt for fields, append a new profile, save, emit
    ``aircraft_profile.created`` event."""
    print()
    print("=== Add aircraft profile ===")

    # Serial: re-prompt on collision with an active profile (a
    # decommissioned record can have its serial re-used).
    if serial:
        if serial_is_active(serial, profiles):
            print(
                f"  serial {serial!r} already in use by an active "
                "profile; pick a different serial or decommission "
                "the existing one first."
            )
            return AircraftWizardResult(
                repo_root=repo_root,
                profiles_path=profiles_path,
                action="add",
                written=False,
                serial=serial,
                aborted_reason="serial_already_active",
            )
    else:
        while True:
            serial = _ask_serial(prompt, "Serial (device s/n)")
            if not serial:
                return AircraftWizardResult(
                    repo_root=repo_root,
                    profiles_path=profiles_path,
                    action="add",
                    written=False,
                    aborted_reason="serial_prompt_cancelled",
                )
            if not serial_is_active(serial, profiles):
                break
            print(
                f"  serial {serial!r} already in use by an active "
                "profile; pick a different serial."
            )

    new_profile = _collect_fields(
        prompt=prompt, base=AircraftProfile(serial=serial, model=MODELS[0]),
    )
    if new_profile is None:
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="add",
            written=False,
            serial=serial,
            aborted_reason="field_collection_cancelled",
        )

    if not _confirm_write(prompt, new_profile, action="add"):
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="add",
            written=False,
            serial=serial,
            profile=new_profile,
            aborted_reason="confirm_declined",
        )

    updated = list(profiles) + [new_profile]
    try:
        save_profiles(updated, repo_root)
    except OSError as exc:
        print()
        print(f"error: could not save {profiles_path}: {exc}")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="add",
            written=False,
            serial=serial,
            profile=new_profile,
            aborted_reason=f"save_failed: {exc}",
        )

    print()
    print(f"wrote {profiles_path}")
    print(f"  + {new_profile.display_label()}")

    _emit(
        audit_emit, repo_root=repo_root,
        event_type="aircraft_profile.created",
        actor="tnv.wizard.aircraft",
        profile=new_profile,
    )
    return AircraftWizardResult(
        repo_root=repo_root,
        profiles_path=profiles_path,
        action="add",
        written=True,
        serial=serial,
        profile=new_profile,
    )


# ---------------------------------------------------------------------------
# Action: update
# ---------------------------------------------------------------------------


def _do_update(
    prompt: Callable[[str], str],
    repo_root: Path,
    profiles_path: Path,
    profiles: list[AircraftProfile],
    serial: str,
    audit_emit: Callable[..., None] | None,
) -> AircraftWizardResult:
    """Re-prompt every field with the existing value as the
    default; save the result; emit ``aircraft_profile.updated``."""
    if not serial:
        serial = _ask_serial(prompt, "Serial to update")
        if not serial:
            return AircraftWizardResult(
                repo_root=repo_root,
                profiles_path=profiles_path,
                action="update",
                written=False,
                aborted_reason="serial_prompt_cancelled",
            )

    existing = next((p for p in profiles if p.serial == serial), None)
    if existing is None:
        print()
        print(f"No profile found with serial {serial!r}.")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="update",
            written=False,
            serial=serial,
            aborted_reason="profile_not_found",
        )

    print()
    print(f"=== Update aircraft profile {serial!r} ===")
    print("Press Enter to keep the current value; type a new value to change.")

    updated_profile = _collect_fields(prompt=prompt, base=existing)
    if updated_profile is None:
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="update",
            written=False,
            serial=serial,
            aborted_reason="field_collection_cancelled",
        )

    changed = _diff_fields(existing, updated_profile)
    if not changed:
        print()
        print("No fields changed; nothing to write.")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="update",
            written=False,
            serial=serial,
            profile=existing,
            aborted_reason="no_changes",
        )

    if not _confirm_write(prompt, updated_profile, action="update"):
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="update",
            written=False,
            serial=serial,
            profile=updated_profile,
            changed_fields=changed,
            aborted_reason="confirm_declined",
        )

    updated = [
        updated_profile if p.serial == serial else p for p in profiles
    ]
    try:
        save_profiles(updated, repo_root)
    except OSError as exc:
        print()
        print(f"error: could not save {profiles_path}: {exc}")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="update",
            written=False,
            serial=serial,
            profile=updated_profile,
            changed_fields=changed,
            aborted_reason=f"save_failed: {exc}",
        )

    print()
    print(f"wrote {profiles_path}")
    print(f"  ~ {updated_profile.display_label()}")
    print(f"  changed: {', '.join(changed)}")

    _emit(
        audit_emit, repo_root=repo_root,
        event_type="aircraft_profile.updated",
        actor="tnv.wizard.aircraft",
        profile=updated_profile,
        extra={"changed_fields": list(changed)},
    )
    return AircraftWizardResult(
        repo_root=repo_root,
        profiles_path=profiles_path,
        action="update",
        written=True,
        serial=serial,
        profile=updated_profile,
        changed_fields=changed,
    )


# ---------------------------------------------------------------------------
# Action: decommission
# ---------------------------------------------------------------------------


def _do_decommission(
    prompt: Callable[[str], str],
    repo_root: Path,
    profiles_path: Path,
    profiles: list[AircraftProfile],
    serial: str,
    audit_emit: Callable[..., None] | None,
) -> AircraftWizardResult:
    """Set ``decommissioned_at_utc`` on a profile + emit
    ``aircraft_profile.decommissioned``.

    Today's UTC date is used unless overridden; an already-
    decommissioned profile reports "already decommissioned" without
    re-writing.
    """
    if not serial:
        serial = _ask_serial(prompt, "Serial to decommission")
        if not serial:
            return AircraftWizardResult(
                repo_root=repo_root,
                profiles_path=profiles_path,
                action="decommission",
                written=False,
                aborted_reason="serial_prompt_cancelled",
            )

    existing = next((p for p in profiles if p.serial == serial), None)
    if existing is None:
        print()
        print(f"No profile found with serial {serial!r}.")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="decommission",
            written=False,
            serial=serial,
            aborted_reason="profile_not_found",
        )

    if not existing.is_active:
        print()
        print(
            f"Profile {serial!r} is already decommissioned "
            f"(date {existing.decommissioned_at_utc!r}). Nothing to write."
        )
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="decommission",
            written=False,
            serial=serial,
            profile=existing,
            aborted_reason="already_decommissioned",
        )

    default_date = _today_iso_date()
    while True:
        date_raw = ask_string(
            prompt, "Decommission date (ISO 8601 YYYY-MM-DD)",
            default=default_date,
        )
        if _ISO_DATE_RE.match(date_raw):
            break
        print(
            f"  invalid date {date_raw!r}; "
            "expected YYYY-MM-DD (e.g. 2026-06-27)."
        )

    decommissioned = replace(existing, decommissioned_at_utc=date_raw)

    print()
    print(f"About to mark profile {serial!r} as decommissioned on {date_raw}.")
    raw = prompt("Write to disk? [Y/n] ").strip().lower()
    if raw not in ("", "y", "yes"):
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="decommission",
            written=False,
            serial=serial,
            profile=decommissioned,
            aborted_reason="confirm_declined",
        )

    updated = [
        decommissioned if p.serial == serial else p for p in profiles
    ]
    try:
        save_profiles(updated, repo_root)
    except OSError as exc:
        print()
        print(f"error: could not save {profiles_path}: {exc}")
        return AircraftWizardResult(
            repo_root=repo_root,
            profiles_path=profiles_path,
            action="decommission",
            written=False,
            serial=serial,
            profile=decommissioned,
            aborted_reason=f"save_failed: {exc}",
        )

    print()
    print(f"wrote {profiles_path}")
    print(f"  - {decommissioned.display_label()} (decommissioned {date_raw})")

    _emit(
        audit_emit, repo_root=repo_root,
        event_type="aircraft_profile.decommissioned",
        actor="tnv.wizard.aircraft",
        profile=decommissioned,
    )
    return AircraftWizardResult(
        repo_root=repo_root,
        profiles_path=profiles_path,
        action="decommission",
        written=True,
        serial=serial,
        profile=decommissioned,
    )


# ---------------------------------------------------------------------------
# Field collection + formatting helpers
# ---------------------------------------------------------------------------


def _collect_fields(
    *,
    prompt: Callable[[str], str],
    base: AircraftProfile,
) -> AircraftProfile | None:
    """Prompt for every editable field, using *base* as the current
    value source for defaults. Used by both ``add`` (base = blank
    record with just serial + default model set) and ``update``
    (base = existing profile).

    Returns ``None`` on Ctrl-C / EOF mid-prompt so the caller can
    bail out without writing.
    """
    try:
        model = ask_choice(
            prompt, "Aircraft model",
            choices=tuple(m.lower() for m in MODELS),
            default=base.model.lower() if base.model else MODELS[0].lower(),
        )
        # Restore canonical casing.
        model = next(
            (m for m in MODELS if m.lower() == model), MODELS[-1],
        )

        display_name = ask_string(
            prompt, "Display name (optional; for picker labels)",
            default=base.display_name,
        )

        emissivity = ask_float(
            prompt, "Emissivity (0.80 - 0.95; IEC PV-glass default 0.88)",
            default=base.emissivity, min_value=0.80, max_value=0.95,
        )
        if emissivity is None:
            emissivity = base.emissivity

        sensor_calibration_id = ask_string(
            prompt, "Sensor calibration ID (factory cal, optional)",
            default=base.sensor_calibration_id,
        )

        calibration_date_utc = _ask_optional_iso_date(
            prompt, "Factory calibration date (ISO YYYY-MM-DD, optional)",
            default=base.calibration_date_utc,
        )

        nuc_last_done_utc = _ask_optional_iso_timestamp(
            prompt,
            "Last NUC timestamp (ISO 8601 YYYY-MM-DDTHH:MM:SSZ, optional)",
            default=base.nuc_last_done_utc,
        )

        distance_to_target_m = ask_float(
            prompt, "Typical mission distance to target (m; 0 = no opinion)",
            default=base.distance_to_target_m,
            min_value=0.0, max_value=500.0,
        )
        if distance_to_target_m is None:
            distance_to_target_m = base.distance_to_target_m

        notes = ask_string(
            prompt, "Notes (free-form, optional)", default=base.notes,
        )
    except (EOFError, KeyboardInterrupt):
        print()
        return None

    return AircraftProfile(
        serial=base.serial,
        model=model,
        display_name=display_name,
        emissivity=emissivity,
        sensor_calibration_id=sensor_calibration_id,
        calibration_date_utc=calibration_date_utc,
        nuc_last_done_utc=nuc_last_done_utc,
        distance_to_target_m=distance_to_target_m,
        notes=notes,
        # Add never touches decommissioned_at_utc; update preserves it.
        # (Use the `decommission` action to set it explicitly.)
        decommissioned_at_utc=base.decommissioned_at_utc,
    )


def _ask_serial(prompt: Callable[[str], str], label: str) -> str:
    """Single-shot serial prompt — empty input returns empty string
    so the caller can treat it as a cancel signal."""
    try:
        return prompt(f"  {label}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return ""


def _ask_optional_iso_date(
    prompt: Callable[[str], str], label: str, *, default: str,
) -> str:
    """Re-prompt-on-invalid loop for an optional ISO 8601 date.

    Blank → returns *default* (which is itself blank for new
    records, or the existing value for updates). Invalid format →
    re-prompt with a hint.
    """
    while True:
        raw = ask_string(prompt, label, default=default)
        if not raw:
            return ""
        if _ISO_DATE_RE.match(raw):
            return raw
        print(
            f"    invalid date {raw!r}; "
            "expected YYYY-MM-DD or blank to skip."
        )


def _ask_optional_iso_timestamp(
    prompt: Callable[[str], str], label: str, *, default: str,
) -> str:
    """Re-prompt-on-invalid loop for an optional ISO 8601 timestamp.

    Permissive regex — full RFC 3339 validation lives in the GUI
    (PR β). CLI catches obvious typos (missing T, wrong shape).
    """
    while True:
        raw = ask_string(prompt, label, default=default)
        if not raw:
            return ""
        if _ISO_TIMESTAMP_RE.match(raw):
            return raw
        print(
            f"    invalid timestamp {raw!r}; "
            "expected YYYY-MM-DDTHH:MM:SS[Z|+HH:MM] or blank to skip."
        )


def _format_profile_detail(profile: AircraftProfile) -> str:
    """Multi-line rendering of one profile for `show` output."""
    lines = [
        f"  {profile.display_label()}",
        f"    serial:                  {profile.serial}",
        f"    model:                   {profile.model}",
        f"    display_name:            {profile.display_name or '(blank)'}",
        f"    emissivity:              {profile.emissivity}",
        f"    sensor_calibration_id:   {profile.sensor_calibration_id or '(blank)'}",
        f"    calibration_date_utc:    {profile.calibration_date_utc or '(blank)'}",
        f"    nuc_last_done_utc:       {profile.nuc_last_done_utc or '(blank)'}",
        f"    distance_to_target_m:    {profile.distance_to_target_m}",
        f"    notes:                   {profile.notes or '(blank)'}",
        f"    decommissioned_at_utc:   {profile.decommissioned_at_utc or '(active)'}",
    ]
    return "\n".join(lines)


def _diff_fields(
    before: AircraftProfile, after: AircraftProfile,
) -> tuple[str, ...]:
    """Return the names of fields that differ between two profiles."""
    changed: list[str] = []
    for attr in (
        "model", "display_name", "emissivity", "sensor_calibration_id",
        "calibration_date_utc", "nuc_last_done_utc",
        "distance_to_target_m", "notes", "decommissioned_at_utc",
    ):
        if getattr(before, attr) != getattr(after, attr):
            changed.append(attr)
    return tuple(changed)


def _confirm_write(
    prompt: Callable[[str], str], profile: AircraftProfile, *, action: str,
) -> bool:
    """Yes-No confirm before writing.

    Mirrors customer-wizard's confirm shape; default is Yes
    (Enter accepts) to match operator muscle memory across the
    wizard family.
    """
    print()
    print(f"About to {action}:")
    print(f"  {profile.display_label()}")
    if profile.calibration_date_utc:
        print(f"    factory cal: {profile.calibration_date_utc}")
    if profile.nuc_last_done_utc:
        print(f"    last NUC:    {profile.nuc_last_done_utc}")
    raw = prompt("Write to disk? [Y/n] ").strip().lower()
    return raw in ("", "y", "yes")


def _today_iso_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Audit emit helper
# ---------------------------------------------------------------------------


def _emit(
    audit_emit: Callable[..., None] | None,
    *,
    repo_root: Path,
    event_type: str,
    actor: str,
    profile: AircraftProfile,
    extra: dict | None = None,
) -> None:
    """Best-effort platform-event emit with the profile payload.

    Aircraft profiles are repo-level / operator-org-owned, so
    events go to ``<repo_root>/.audit/audit_log.jsonl`` via
    :func:`tnv.audit_log.emit_platform_event`. The injected
    callable is expected to have that signature (called via
    keyword args).

    Never raises — matches the audit-log contract.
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
            actor=actor,
            tenant_id="",
            details=details,
        )
    except Exception:  # pragma: no cover — best-effort
        logger.exception(
            "tnv.wizard.aircraft: audit emit failed for %s",
            event_type,
        )


__all__ = [
    "ACTIONS",
    "AircraftWizardResult",
    "run_wizard",
]
