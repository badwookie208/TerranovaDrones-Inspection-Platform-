"""RTK base-station profiles — operator-managed records of the physical
base stations the fleet owns, keyed by serial.

G8 PR β1 (data layer). Memo: ``docs/scoping/equipment-catalog-arc-2026-08-09.md``.
Deliberately mirrors :mod:`tnv.aircraft_profiles` — same file layout, same
load/save contract, same atomic write, same active/decommissioned handling — so
the GUI screen in β2 can mirror ``screens/aircraft.py`` rather than invent a
second set of conventions.

Why this exists: nothing in the platform recorded which base station produced a
flight's corrections. The no-RTK gate blocks publishability
(``tnv/analyze.py``, gap-review C5), so base-station identity is
compliance-relevant and was recorded nowhere at all.

🔑 WHAT THIS FILE DELIBERATELY DOES **NOT** HOLD
------------------------------------------------
**Antenna height and correction source are NOT device properties.** The antenna
height is measured at the tripod on each setup, and the correction source
(local base vs NTRIP) can differ between jobs on the same hardware. Storing
either as a device attribute would mean a number typed once, months ago, is
later reported as the height of a flight it was never measured for.

That is precisely the failure this codebase spent 2026-08-08/09 removing from
the deliverable — a config constant printed in a column headed *measured*
(#590, #591), and a fabricated sun elevation before that (#571). It is not
being rebuilt here.

So: per-FLIGHT values live in ``site.toml``'s ``[rtk]`` block (PR β3); this file
holds only what is stable about the hardware. The single exception is
:attr:`BasestationProfile.typical_antenna_height_m`, which is named ``typical_``
precisely because it is a **form prefill and never a measurement** — β3 must
require the operator to confirm it before it is recorded against a flight.
"""
from __future__ import annotations

import logging
import os
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

#: Location of the profiles file, relative to the repo root.
PROFILES_RELATIVE_PATH = Path("config") / "basestation_profiles.toml"

#: Base-station models the platform knows about. "Other" is the escape hatch —
#: an operator with hardware not listed still gets a catalog entry rather than
#: being locked out. Extending this list is a data question, not a code one, but
#: it lives here because it is the validation contract the GUI picker uses.
MODELS: tuple[str, ...] = (
    "DJI D-RTK 2",
    "DJI D-RTK 3",
    "Emlid Reach RS2",
    "Emlid Reach RS3",
    "Trimble R12",
    "NTRIP / network only",
    "Other",
)


@dataclass
class BasestationProfile:
    """One physical RTK base station.

    Every field is stable about the DEVICE. Anything that varies per setup
    belongs in the flight record — see the module docstring.
    """

    #: Primary key. Required, unique across active profiles.
    serial: str

    #: Required. Should be one of :data:`MODELS`, but is not enforced here —
    #: `load_profiles` is best-effort by design, and refusing to load a record
    #: because its model string is unfamiliar would lose data the operator
    #: typed. The GUI constrains the choice at entry instead.
    model: str

    #: Optional human label ("the yellow one", "Tripod A").
    display_name: str = ""

    #: ⚠️ A FORM PREFILL, NOT A MEASUREMENT. The real antenna height is measured
    #: at the tripod each setup and recorded per flight. This exists only so the
    #: operator does not retype a familiar number; β3 must make the operator
    #: confirm it, and must never write it into a flight record unconfirmed.
    #: 0.0 means "no prefill", not "the antenna was at ground level".
    typical_antenna_height_m: float = 0.0

    #: Free text — service history, quirks, which case it lives in.
    notes: str = ""

    #: ISO 8601 date when sold/retired. Empty = active. Decommissioned records
    #: are kept, not deleted: a historical flight may reference this serial and
    #: the record is what makes that reference resolvable.
    decommissioned_at_utc: str = ""

    @property
    def is_active(self) -> bool:
        """True when the profile is not decommissioned."""
        return not self.decommissioned_at_utc.strip()

    def display_label(self) -> str:
        """Render label for GUI pickers + CLI list / show output.

        Same format as :meth:`tnv.aircraft_profiles.AircraftProfile.display_label`
        so the two pickers read identically.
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


def load_profiles(repo_root: Path) -> list[BasestationProfile]:
    """Return the profiles at ``<repo_root>/config/basestation_profiles.toml``.

    Best-effort, exactly like the aircraft loader: an empty list if the file is
    missing, unreadable, malformed TOML, or the wrong top-level shape. Entries
    missing ``serial`` or ``model`` are skipped with a warning so one corrupt
    row does not drop the rest.

    🔑 A corrupt catalog must not be able to stop an inspection. Returning []
    degrades to hand-entry, which is where the operator was before this file
    existed; raising would block the run.
    """
    path = resolve_profiles_path(repo_root)
    if not path.is_file():
        return []
    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning(
            "basestation_profiles: could not read %s: %s — falling back "
            "to empty profile list",
            path, exc,
        )
        return []

    raw = doc.get("basestation", [])
    if not isinstance(raw, list):
        logger.warning(
            "basestation_profiles: %s has non-list `basestation` key (%s); "
            "falling back to empty list",
            path, type(raw).__name__,
        )
        return []

    profiles: list[BasestationProfile] = []
    for idx, row in enumerate(raw):
        if not isinstance(row, dict):
            logger.warning(
                "basestation_profiles: %s entry %d is not a table; skipping",
                path, idx,
            )
            continue
        serial = str(row.get("serial", "")).strip()
        model = str(row.get("model", "")).strip()
        if not serial or not model:
            logger.warning(
                "basestation_profiles: %s entry %d missing serial or model "
                "(serial=%r model=%r); skipping",
                path, idx, serial, model,
            )
            continue
        profiles.append(_dict_to_profile(row))
    return profiles


def save_profiles(
    profiles: list[BasestationProfile],
    repo_root: Path,
) -> Path:
    """Write *profiles* to ``<repo_root>/config/basestation_profiles.toml``.

    Atomic via temp-file + rename — an interrupted save cannot corrupt the
    existing catalog. Creates ``config/`` if missing. Preserves order. Returns
    the resolved write path.

    Raises :class:`OSError` on disk failure: this is the only function here that
    surfaces errors, because the caller must be able to tell the operator
    "save failed; nothing written" rather than silently losing the entry.
    """
    import tomli_w

    path = resolve_profiles_path(repo_root)
    path.parent.mkdir(parents=True, exist_ok=True)

    doc: dict = {
        "basestation": [_profile_to_dict(p) for p in profiles],
    }

    fd, tmp_name = tempfile.mkstemp(
        prefix=".basestation_profiles.", suffix=".toml.tmp",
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
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover
            pass
        raise
    return path


def get_profile_by_serial(
    serial: str, repo_root: Path,
) -> BasestationProfile | None:
    """Return the profile matching *serial*, or ``None``.

    Searches active AND decommissioned records, so a historical flight that
    references a retired base station still resolves. Exact, case-sensitive
    match — serials are case-meaningful.
    """
    for profile in load_profiles(repo_root):
        if profile.serial == serial:
            return profile
    return None


def active_profiles(
    profiles: list[BasestationProfile],
) -> list[BasestationProfile]:
    """Filter *profiles* to active (not-decommissioned) entries.

    For selection UI only. Lookups must NOT use this — a decommissioned base
    station is still the correct answer for a flight it actually flew.
    """
    return [p for p in profiles if p.is_active]


def serial_is_active(serial: str, profiles: list[BasestationProfile]) -> bool:
    """True when *serial* matches an ACTIVE profile in *profiles*."""
    return any(p.serial == serial and p.is_active for p in profiles)


def _dict_to_profile(row: dict) -> BasestationProfile:
    return BasestationProfile(
        serial=str(row.get("serial", "")).strip(),
        model=str(row.get("model", "")).strip(),
        display_name=str(row.get("display_name", "") or "").strip(),
        typical_antenna_height_m=_coerce_float(
            row.get("typical_antenna_height_m"), default=0.0,
        ),
        notes=str(row.get("notes", "") or ""),
        decommissioned_at_utc=str(
            row.get("decommissioned_at_utc", "") or ""
        ).strip(),
    )


def _profile_to_dict(profile: BasestationProfile) -> dict:
    return {
        "serial": profile.serial,
        "model": profile.model,
        "display_name": profile.display_name,
        "typical_antenna_height_m": float(profile.typical_antenna_height_m),
        "notes": profile.notes,
        "decommissioned_at_utc": profile.decommissioned_at_utc,
    }


def _coerce_float(value, *, default: float) -> float:
    """Best-effort float, falling back to *default*.

    :class:`BasestationProfile` does not carry ``None`` for its numeric field —
    a malformed value degrades to the default rather than propagating ``None``
    into arithmetic downstream. ``bool`` is rejected explicitly because
    ``float(True)`` is ``1.0``, which would be a silently wrong antenna height.
    """
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


__all__ = [
    "MODELS",
    "PROFILES_RELATIVE_PATH",
    "BasestationProfile",
    "active_profiles",
    "get_profile_by_serial",
    "load_profiles",
    "resolve_profiles_path",
    "save_profiles",
    "serial_is_active",
]
