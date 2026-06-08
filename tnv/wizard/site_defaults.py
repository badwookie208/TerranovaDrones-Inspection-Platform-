"""Per-aircraft + mission-id defaults for the site-bootstrap wizard
(PR α of the operator-wizard site-arc).

Kept in a dedicated module so the question-flow code in ``site.py``
stays focused on the prompt orchestration + TOML projection. Tests
exercise these as pure functions without driving the interactive
wizard.

The aircraft defaults match ``templates/mission_templates/``'s
recommended geometries (40 m AGL @ 80/80 for M3T PV inspection;
60 m AGL @ 80/80 for the longer-range H30T on M400). Operators
override per-site via the wizard's question flow; the defaults
here are the "press Enter to accept" baselines that match the
mission templates the platform ships.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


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


def derive_short_id(
    customer_slug: str, site_name: str, flight_date: str,
) -> str:
    """Derive the canonical short_id from the wizard inputs.

    Mirrors :file:`bin/tnv-new-site.ps1`'s slug logic exactly so a
    site bootstrapped via either path lands at the same directory.
    Ad-hoc sites (no customer slug) drop the customer prefix.
    """
    site_slug = _slugify(site_name)
    if customer_slug:
        return f"{customer_slug}-{site_slug}-{flight_date}"
    return f"{site_slug}-{flight_date}"


def derive_location_id(customer_slug: str, site_name: str) -> str:
    """Derive the YoY-stable ``location_id`` (no date suffix).

    PR α of the YoY trend arc (#89) introduced ``location_id`` as the
    stable cross-inspection identity field; this wizard writes it
    directly at bootstrap so re-flights work by design rather than
    via the trailing-date regex fallback in
    :func:`tnv.site_history.derive_location_id_from_short_id`.
    """
    site_slug = _slugify(site_name)
    if customer_slug:
        return f"{customer_slug}-{site_slug}"
    return site_slug


def _slugify(value: str) -> str:
    """Slug-shape a free-form string for short_id / location_id use.

    Lowercases, replaces non-alphanumeric runs with single hyphens,
    strips leading + trailing hyphens. Matches the PowerShell
    ``-replace`` chain at :file:`bin/tnv-new-site.ps1:106`.
    """
    out_chars: list[str] = []
    last_was_sep = True
    for ch in value:
        if ch.isalnum():
            out_chars.append(ch.lower())
            last_was_sep = False
        elif not last_was_sep:
            out_chars.append("-")
            last_was_sep = True
    return "".join(out_chars).strip("-")


def derive_mission_id(flight_date: str) -> str:
    """Generate a placeholder mission_id for the ``[detect]`` block.

    Wizard writes ``<flight-date>-am-01`` to mirror the existing
    convention from :file:`sites/acme-energy-bighorn-2-2026-05-15/site.toml`
    + similar fixtures. Operators wanting a different sortie / leg
    label can hand-edit + the value flows through the audit-event +
    cross-site queries automatically.
    """
    return f"{flight_date}-am-01"


def today_iso_date() -> str:
    """UTC ``YYYY-MM-DD`` for the ``--flight-date`` default."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")
