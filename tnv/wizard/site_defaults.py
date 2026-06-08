"""Per-aircraft + mission-id defaults for the solar site-bootstrap
wizard.

Shared identity-derivation helpers (``derive_short_id`` /
``derive_location_id`` / ``derive_mission_id`` / ``today_iso_date``)
were extracted to :mod:`tnv.wizard._common` at PR α of the
substation site-wizard arc (#121) so both wizards can reuse them.
They re-export from this module so the existing solar-wizard
imports keep working — see the trailing aliases below.

The aircraft defaults match ``templates/mission_templates/``'s
recommended geometries (40 m AGL @ 80/80 for M3T PV inspection;
60 m AGL @ 80/80 for the longer-range H30T on M400). Operators
override per-site via the wizard's question flow; the defaults
here are the "press Enter to accept" baselines that match the
mission templates the platform ships.
"""
from __future__ import annotations

from dataclasses import dataclass

# Re-export shared helpers so existing imports keep resolving.
from tnv.wizard._common import (  # noqa: F401
    derive_location_id,
    derive_mission_id,
    derive_short_id,
    slugify as _slugify,
    today_iso_date,
)


@dataclass(frozen=True)
class AircraftDefaults:
    """Per-aircraft flight defaults presented as wizard defaults.

    Mirrors the constants ``bin/tnv-new-site.ps1`` hardcodes for the
    M3T case (40m / 4.7cm / 80-80) and extends to the H30T + a
    'generic' fallback for cameras the platform hasn't profiled yet.
    """

    altitude_m_agl: float
    thermal_gsd_cm: float
    overlap: str
    photogrammetry: str


#: Per-aircraft defaults keyed by the camera-model slug the wizard
#: accepts. Lookup is via :func:`defaults_for_aircraft`; the
#: ``"unknown"`` key is the fallback returned when the operator types
#: a camera not in this map (the wizard accepts arbitrary strings so
#: future thermal payloads work without code changes).
_AIRCRAFT_DEFAULTS: dict[str, AircraftDefaults] = {
    "M3T": AircraftDefaults(
        altitude_m_agl=40.0,
        thermal_gsd_cm=4.7,
        overlap="80 / 80",
        photogrammetry="DJI Terra (radiometric, Scene=Field)",
    ),
    "H30T": AircraftDefaults(
        altitude_m_agl=60.0,
        thermal_gsd_cm=5.0,
        overlap="80 / 80",
        photogrammetry="DJI Terra (radiometric, Scene=Field)",
    ),
    "H20T": AircraftDefaults(
        altitude_m_agl=50.0,
        thermal_gsd_cm=4.5,
        overlap="80 / 80",
        photogrammetry="DJI Terra (radiometric, Scene=Field)",
    ),
    "M30T": AircraftDefaults(
        altitude_m_agl=40.0,
        thermal_gsd_cm=4.0,
        overlap="80 / 80",
        photogrammetry="DJI Terra (radiometric, Scene=Field)",
    ),
    "XT2": AircraftDefaults(
        altitude_m_agl=40.0,
        thermal_gsd_cm=5.0,
        overlap="80 / 80",
        photogrammetry="DJI Terra (radiometric, Scene=Field)",
    ),
    "unknown": AircraftDefaults(
        altitude_m_agl=40.0,
        thermal_gsd_cm=4.7,
        overlap="80 / 80",
        photogrammetry="DJI Terra (radiometric, Scene=Field)",
    ),
}


def known_aircraft() -> tuple[str, ...]:
    """Return the aircraft slugs the wizard offers as a hint list.

    Excludes the ``"unknown"`` fallback (the operator shouldn't pick
    it explicitly; it's the lookup default for unmatched camera
    strings).
    """
    return tuple(k for k in _AIRCRAFT_DEFAULTS if k != "unknown")


def defaults_for_aircraft(aircraft: str) -> AircraftDefaults:
    """Lookup with the ``"unknown"`` fallback.

    Case-insensitive on the aircraft slug — operators commonly type
    ``"m3t"`` or ``"M3T"`` interchangeably.
    """
    if not aircraft:
        return _AIRCRAFT_DEFAULTS["unknown"]
    key = aircraft.strip().upper()
    return _AIRCRAFT_DEFAULTS.get(key, _AIRCRAFT_DEFAULTS["unknown"])


# ``derive_short_id`` / ``derive_location_id`` / ``derive_mission_id``
# / ``today_iso_date`` / ``_slugify`` are re-exported from
# :mod:`tnv.wizard._common` at the top of this module (see the import
# block). The aliases preserve the solar wizard's existing public
# surface — drift-guards in :file:`tests/test_wizard_site.py` key on
# the symbols being importable from this module by name.
