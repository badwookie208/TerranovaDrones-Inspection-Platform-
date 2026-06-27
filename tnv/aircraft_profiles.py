"""Operator-managed per-aircraft calibration profiles.

PR α of the G7 aircraft-calibration-profile arc (scoping memo at
``docs/scoping/g7-aircraft-calibration-profile-arc-2026-06-27.md``).
Closes the operator quality-of-life gap where seven calibration
fields the camera-calibration arc (#82-#85) wired through the
pipeline must be re-typed for every flight in the Acquisition
panel or ``tnv wizard preflight``, even though most are
device-physical (per aircraft) and stable across weeks-to-months.

This module is the data layer: a TOML file at
``config/aircraft_profiles.toml`` holds an ordered list of
:class:`AircraftProfile` records keyed by physical aircraft serial.
PR β adds the GUI screen; PR γ adds the acquisition-panel
autofill. The wizard CLI at :mod:`tnv.wizard.aircraft` is the
power-user secondary path.

Contract: never raises on read (best-effort; missing or malformed
file falls through to an empty list so callers can render an
empty UI rather than crashing). Atomic write via temp-file +
rename so an interrupted save can't corrupt the file.
"""
from __future__ import annotations

import logging
import os
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


#: Path to the profiles file relative to the repo root. The G7
#: arc's D1 resolution (locked 2026-06-27 via AskUserQuestion):
#: profiles live as a single repo-level file rather than
#: per-customer, because physical aircraft are operator-org-owned
#: not customer-owned. Same precedent as
#: ``config/iec_thresholds.toml`` (operator-org config) vs
#: ``customers/<slug>/customer.toml`` (per-customer config).
PROFILES_RELATIVE_PATH = Path("config") / "aircraft_profiles.toml"


#: Allowed aircraft model values surfaced by the wizard prompt +
#: the GUI combo (PR β). ``Other`` exists for vendors / one-offs
#: that don't fit the named DJI airframes; operators write a
#: free-form ``notes`` field to identify it. Order matches the
#: paper PRE-FLIGHT-INTAKE.md form's "(M3T / M400+H30T)" callout
#: with the most-common-first ordering operators expect.
MODELS: tuple[str, ...] = (
    "M3T",
    "M30T",
    "M400+H30T",
    "XT2",
    "H20T",
    "Other",
)


@dataclass(frozen=True)
class AircraftProfile:
    """One physical aircraft's calibration defaults.

    Primary key is :attr:`serial` (per-physical-device fact; G7's
    D3 resolution). All other fields are best-effort defaults
    that flow into the inspection ``[acquisition]`` block at
    autofill time (PR γ). Hand-edits at intake time still win
    (G7's Q6 resolution: autofill writes profile values INTO
    ``[acquisition]`` rather than adding a new precedence-chain
    layer, so the existing ``_build_calibration`` chain in
    :mod:`tnv.detect` stays untouched).
    """

    #: Physical aircraft serial number — primary key. Required.
    #: Uniqueness checked against active profiles only at write
    #: time so a sold-then-replaced aircraft can re-use a serial
    #: after the prior record is decommissioned.
    serial: str

    #: Aircraft model. Required. Must be one of :data:`MODELS`.
    model: str

    #: Optional friendly name for GUI / picker labels (e.g.
    #: ``"Charlie"``). Empty string when the operator hasn't
    #: named the aircraft. Renderers should fall back to
    #: ``f"<model> (s/n <serial>)"`` when blank.
    display_name: str = ""

    #: Device-default emissivity. IEC TS 62446-3 §6.2 / Annex A
    #: PV-glass default is 0.88. The
    #: ``_EMISSIVITY_HARD_FALLBACK`` in :mod:`tnv.detect` matches.
    #: Range-clamped at the GUI / wizard to ``[0.80, 0.95]``.
    emissivity: float = 0.88

    #: Factory sensor calibration ID (e.g.
    #: ``"DJI-FACTORY-2024Q3-1245"``). Empty when unknown; the
    #: detect-pipeline's source map records ``missing`` in that
    #: case (per camera-calibration arc PR β's contract).
    sensor_calibration_id: str = ""

    #: ISO 8601 date string for the last factory calibration
    #: (e.g. ``"2024-07-15"``). Empty when unknown. PR β's GUI
    #: flags stale cal dates (> 2 years per Q2; mirrors PR α of
    #: the camera-calibration arc's stale-warning precedent).
    calibration_date_utc: str = ""

    #: ISO 8601 timestamp for the last NUC (Non-Uniformity
    #: Correction). DJI thermal NUCs have minutes-to-hours
    #: stability; PR β flags > 7 days as yellow + > 30 days as
    #: red (thresholds pending owner confirmation at PR β
    #: review). Empty when unknown / never recorded.
    nuc_last_done_utc: str = ""

    #: Typical mission distance from sensor to target, metres.
    #: Used as the default ``[acquisition].distance_to_target_m``
    #: at autofill time (PR γ). PV inspections at 30-50 m AGL;
    #: substation bays at 5-15 m. 0.0 means "no opinion" — the
    #: pipeline falls back to per-frame EXIF distance per the
    #: camera-calibration arc PR γ's contract.
    distance_to_target_m: float = 0.0

    #: Free-form operator notes (e.g. "Returned from DJI service
    #: center 2024-Q3; spare battery flagged."). Surfaced in the
    #: GUI form + wizard transcript.
    notes: str = ""

    #: ISO 8601 date string for when the aircraft was sold,
    #: grounded, or otherwise removed from active service. Empty
    #: = active. Decommissioned profiles are filtered out of
    #: pickers (PR γ) + the active-uniqueness check, but stay in
    #: the file as an audit trail. Use the wizard's
    #: ``decommission`` action rather than editing this by hand
    #: so the ``aircraft_profile.decommissioned`` audit event
    #: fires.
    decommissioned_at_utc: str = ""

    @property
    def is_active(self) -> bool:
        """True when the profile is not decommissioned."""
        return not self.decommissioned_at_utc.strip()

    def display_label(self) -> str:
        """Render label for GUI pickers + CLI list / show output.

        Format: ``"<display_name> (s/n <serial>) — <model>"`` when
        a display name is set; otherwise ``"<model> (s/n <serial>)"``.
        Mirrors the AcquisitionPanel picker row format from PR γ.
        """
        if self.display_name.strip():
            return (
                f"{self.display_name.strip()} (s/n {self.serial}) "
                f"— {self.model}"
            )
        return f"{self.model} (s/n {self.serial})"


def resolve_profiles_path(repo_root: Path) -> Path:
    """Return the canonical profiles file path for *repo_root*."""
    return Path(repo_root) / PROFILES_RELATIVE_PATH


def load_profiles(repo_root: Path) -> list[AircraftProfile]:
    """Return the list of profiles at ``<repo_root>/config/aircraft_profiles.toml``.

    Best-effort: returns an empty list if the file is missing,
    unreadable, malformed TOML, or has a wrong top-level shape.
    Each profile dict must have ``serial`` + ``model``; entries
    missing either are skipped with a warning so a single corrupt
    row doesn't drop the rest.

    Order is the file order — the wizard / GUI both preserve
    insertion order so operators can curate the picker sequence
    (active drones first, decommissioned last).
    """
    path = resolve_profiles_path(repo_root)
    if not path.is_file():
        return []
    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning(
            "aircraft_profiles: could not read %s: %s — falling back "
            "to empty profile list",
            path, exc,
        )
        return []

    raw_aircraft = doc.get("aircraft", [])
    if not isinstance(raw_aircraft, list):
        logger.warning(
            "aircraft_profiles: %s has non-list `aircraft` key "
            "(%s); falling back to empty list",
            path, type(raw_aircraft).__name__,
        )
        return []

    profiles: list[AircraftProfile] = []
    for idx, row in enumerate(raw_aircraft):
        if not isinstance(row, dict):
            logger.warning(
                "aircraft_profiles: %s entry %d is not a table; "
                "skipping", path, idx,
            )
            continue
        serial = str(row.get("serial", "")).strip()
        model = str(row.get("model", "")).strip()
        if not serial or not model:
            logger.warning(
                "aircraft_profiles: %s entry %d missing serial or "
                "model (serial=%r model=%r); skipping",
                path, idx, serial, model,
            )
            continue
        profiles.append(_dict_to_profile(row))
    return profiles


def save_profiles(
    profiles: list[AircraftProfile],
    repo_root: Path,
) -> Path:
    """Write *profiles* to ``<repo_root>/config/aircraft_profiles.toml``.

    Atomic via temp-file + rename — an interrupted save can't
    corrupt the existing file. Creates the ``config/`` directory if
    missing. Preserves order. Returns the resolved write path.

    Raises :class:`OSError` on disk failure; this is the only path
    in the module that surfaces errors, because callers (the
    wizard + GUI) need to tell the operator "save failed; nothing
    written".
    """
    import tomli_w

    path = resolve_profiles_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)

    doc: dict = {
        "aircraft": [_profile_to_dict(p) for p in profiles],
    }

    # Atomic write: tomli_w into a temp file in the same directory
    # (so rename is atomic on Windows + POSIX), fsync, rename.
    fd, tmp_name = tempfile.mkstemp(
        prefix=".aircraft_profiles.", suffix=".toml.tmp",
        dir=str(path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            tomli_w.dump(doc, f)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:  # pragma: no cover — best-effort
                pass
        os.replace(tmp_path, path)
    except Exception:
        # Clean up the orphan tmp file on any failure so we don't
        # leave .tmp turds on disk.
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover
            pass
        raise
    return path


def get_profile_by_serial(
    serial: str, repo_root: Path,
) -> AircraftProfile | None:
    """Return the profile matching *serial*, or ``None`` if absent.

    Searches both active + decommissioned profiles (so a wizard
    ``show`` of a decommissioned record works). Serial match is
    exact + case-sensitive — DJI serials are alphanumeric and
    case-meaningful.
    """
    for profile in load_profiles(repo_root):
        if profile.serial == serial:
            return profile
    return None


def active_profiles(
    profiles: list[AircraftProfile],
) -> list[AircraftProfile]:
    """Filter *profiles* to active (not-decommissioned) entries.

    Used by the GUI picker + the AcquisitionPanel autofill (PR γ)
    so decommissioned aircraft don't appear in selection UI.
    """
    return [p for p in profiles if p.is_active]


def serial_is_active(serial: str, profiles: list[AircraftProfile]) -> bool:
    """True when *serial* matches an ACTIVE profile in *profiles*.

    Used by the wizard's ``add`` flow to reject re-using a serial
    that's already in use. Decommissioned profiles don't count —
    G7's Q "Serial conflict if operator transfers a drone between
    organizations" resolution: re-adding the same serial as active
    is OK after the prior record is decommissioned.
    """
    for profile in profiles:
        if profile.serial == serial and profile.is_active:
            return True
    return False


# ---------------------------------------------------------------------------
# Dict round-trip (private; private to the module so the dataclass shape
# can evolve without breaking external callers that should use the
# public load/save helpers instead)
# ---------------------------------------------------------------------------


def _dict_to_profile(row: dict) -> AircraftProfile:
    """Project a TOML dict into an :class:`AircraftProfile`.

    Coerces types defensively — TOML guarantees float for floats
    + str for strings, but hand-edited files can still have
    surprises (an int for a float, etc.). Unknown keys are
    silently ignored (forward-compat with future schema growth).
    """
    return AircraftProfile(
        serial=str(row.get("serial", "")).strip(),
        model=str(row.get("model", "")).strip(),
        display_name=str(row.get("display_name", "")).strip(),
        emissivity=_coerce_float(row.get("emissivity"), default=0.88),
        sensor_calibration_id=str(
            row.get("sensor_calibration_id", "")
        ).strip(),
        calibration_date_utc=str(
            row.get("calibration_date_utc", "")
        ).strip(),
        nuc_last_done_utc=str(row.get("nuc_last_done_utc", "")).strip(),
        distance_to_target_m=_coerce_float(
            row.get("distance_to_target_m"), default=0.0,
        ),
        notes=str(row.get("notes", "")),
        decommissioned_at_utc=str(
            row.get("decommissioned_at_utc", "")
        ).strip(),
    )


def _profile_to_dict(profile: AircraftProfile) -> dict:
    """Project an :class:`AircraftProfile` into a TOML-shaped dict.

    Field order in the output dict matches the dataclass field
    order so the on-disk TOML reads naturally
    (serial / model / display_name first; decommissioned_at_utc
    last).
    """
    return {
        "serial": profile.serial,
        "model": profile.model,
        "display_name": profile.display_name,
        "emissivity": float(profile.emissivity),
        "sensor_calibration_id": profile.sensor_calibration_id,
        "calibration_date_utc": profile.calibration_date_utc,
        "nuc_last_done_utc": profile.nuc_last_done_utc,
        "distance_to_target_m": float(profile.distance_to_target_m),
        "notes": profile.notes,
        "decommissioned_at_utc": profile.decommissioned_at_utc,
    }


def _coerce_float(value, *, default: float) -> float:
    """Return *value* as a float, falling back to *default* on
    None / unparseable. Mirrors :func:`tnv.wizard._common.coerce_float`'s
    contract but with a non-None default since
    :class:`AircraftProfile` doesn't carry ``None`` for numeric
    fields."""
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


__all__ = [
    "AircraftProfile",
    "MODELS",
    "PROFILES_RELATIVE_PATH",
    "active_profiles",
    "get_profile_by_serial",
    "load_profiles",
    "resolve_profiles_path",
    "save_profiles",
    "serial_is_active",
]
