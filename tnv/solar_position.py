"""Derive the sun's elevation for a flight from the frames it produced.

``[acquisition].sun_elevation_deg`` is typed by hand today, and it is one of the
**IEC gate** values (``IEC_SUN_ELEVATION_MIN_DEG = 30.0``): too low a sun means long
shadows and poor irradiance, and the pre-flight wizard refuses to mark the checklist
complete when it fails. A hand-typed gate value can fail in both directions — block a
compliant flight, or wave through a non-compliant one.

It is also **exactly computable**. Every frame carries its own position and its own
exposure time, so the sun's elevation at that instant is arithmetic, not judgement.
This module does that arithmetic (NOAA solar position, stdlib only) so the operator
confirms a derived number instead of estimating one.

🔴 **Timezone is the trap, and it fails SILENTLY.**
``EXIF DateTimeOriginal`` is the **camera's local clock**, not UTC. On the real
2026-07-31 Permian block-072 frames the two disagree by **four hours**::

    EXIF DateTimeOriginal    = 2026:07:31 13:35:26      <- local camera clock
    drone-dji:UTCAtExposure  = 2026-07-31T17:35:43      <- actual UTC

Midland, TX in July is UTC-5, so the camera clock was not even set to the flight's
local zone — meaning "look up the timezone from the GPS position and add it" would
*also* have been wrong, by an hour.

Measured on that frame (32.1125 N, 102.5557 W)::

    UTCAtExposure  17:35:43Z  ->  67.0°   correct; clears the 30° gate
    DateTimeOriginal as UTC   ->  17.6°   a 49.4° error, FAILS the gate

⇒ the naive read would have **falsely blocked a compliant flight**. (The opposite
direction is equally reachable: a flight late in the day would be waved through.) The
error is silent either way — both numbers look like plausible sun elevations.

⇒ This module reads UTC from ``drone-dji:UTCAtExposure`` and **refuses to guess** when
that tag is missing. Returning "unknown" leaves the operator typing the value exactly
as they do today, which is the safe failure. Inferring it would produce a confident
wrong number, which is not.

Which number gates
------------------
Sun elevation changes across a flight. The IEC criterion is a **floor**, so the value
that decides compliance is the flight's **minimum**, not its mean — if the lowest
elevation during the flight clears 30°, every frame does. This module reports
``min``/``median``/``max`` and nominates the minimum as the gate value.

Usage
-----
    from tnv.solar_position import derive_flight_sun_elevation
    result = derive_flight_sun_elevation(Path("D:/DCIM/DJI_..._072b"))
    if result is not None:
        print(result.gate_value_deg, result.summary())
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

#: XMP tag carrying true UTC at exposure. The ONLY timestamp this module trusts.
_UTC_TAG = "drone-dji:UTCAtExposure"

#: Frames sampled across the flight when deriving. The extremes matter more than the
#: middle (the gate is a floor), so the first and last frame are always included.
DEFAULT_SAMPLE_SIZE = 25


# --------------------------------------------------------------------------
# NOAA solar position — pure arithmetic, no I/O, stdlib only
# --------------------------------------------------------------------------

def _julian_century(when_utc: datetime) -> float:
    """Julian century since J2000.0 for a timezone-aware UTC datetime."""
    if when_utc.tzinfo is None:
        raise ValueError("when_utc must be timezone-aware (UTC)")
    ts = when_utc.astimezone(timezone.utc).timestamp()
    julian_day = 2440587.5 + ts / 86400.0
    return (julian_day - 2451545.0) / 36525.0


def _refraction_deg(elevation_deg: float) -> float:
    """Atmospheric refraction correction, NOAA piecewise fit, in degrees.

    Small (~0.02° near the 30° gate) but cheap, and including it makes values match
    published solar calculators — which is what makes this testable against an
    independent source rather than only against itself.
    """
    if elevation_deg > 85.0:
        return 0.0
    tan_e = math.tan(math.radians(elevation_deg))
    if elevation_deg > 5.0:
        arcsec = 58.1 / tan_e - 0.07 / tan_e ** 3 + 0.000086 / tan_e ** 5
    elif elevation_deg > -0.575:
        e = elevation_deg
        arcsec = 1735.0 + e * (-518.2 + e * (103.4 + e * (-12.79 + e * 0.711)))
    else:
        arcsec = -20.772 / tan_e
    return arcsec / 3600.0


def sun_elevation_deg(lat_deg: float, lon_deg: float, when_utc: datetime) -> float:
    """Sun elevation above the horizon, in degrees, at a position and instant.

    Parameters
    ----------
    lat_deg : latitude, positive North.
    lon_deg : longitude, **positive East** (so Permian is negative).
    when_utc : timezone-aware datetime. Naive input raises — see the module
        docstring for why a naive timestamp is the dangerous case here.

    Implements the NOAA solar position algorithm, then applies atmospheric
    refraction. Accurate to well under a degree, which is far tighter than the
    IEC threshold this feeds.
    """
    jc = _julian_century(when_utc)

    # Geometric mean longitude and anomaly of the sun.
    mean_long = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360.0
    mean_anom = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    eccentricity = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)

    # Equation of centre -> true and apparent longitude.
    m_rad = math.radians(mean_anom)
    centre = (math.sin(m_rad) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
              + math.sin(2 * m_rad) * (0.019993 - 0.000101 * jc)
              + math.sin(3 * m_rad) * 0.000289)
    true_long = mean_long + centre
    omega = 125.04 - 1934.136 * jc
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))

    # Obliquity of the ecliptic, corrected.
    mean_obliq = 23.0 + (26.0 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60.0) / 60.0
    obliq_corr = mean_obliq + 0.00256 * math.cos(math.radians(omega))

    # Declination.
    declination = math.degrees(math.asin(
        math.sin(math.radians(obliq_corr)) * math.sin(math.radians(app_long))))

    # Equation of time, in minutes.
    y = math.tan(math.radians(obliq_corr / 2.0)) ** 2
    l0_rad = math.radians(mean_long)
    eq_time = 4.0 * math.degrees(
        y * math.sin(2 * l0_rad)
        - 2.0 * eccentricity * math.sin(m_rad)
        + 4.0 * eccentricity * y * math.sin(m_rad) * math.cos(2 * l0_rad)
        - 0.5 * y * y * math.sin(4 * l0_rad)
        - 1.25 * eccentricity * eccentricity * math.sin(2 * m_rad))

    # True solar time -> hour angle.
    utc = when_utc.astimezone(timezone.utc)
    minutes_of_day = utc.hour * 60.0 + utc.minute + utc.second / 60.0 + utc.microsecond / 6e7
    true_solar_time = (minutes_of_day + eq_time + 4.0 * lon_deg) % 1440.0
    hour_angle = true_solar_time / 4.0 - 180.0
    if true_solar_time / 4.0 < 0:
        hour_angle = true_solar_time / 4.0 + 180.0

    lat_rad = math.radians(lat_deg)
    decl_rad = math.radians(declination)
    cos_zenith = (math.sin(lat_rad) * math.sin(decl_rad)
                  + math.cos(lat_rad) * math.cos(decl_rad) * math.cos(math.radians(hour_angle)))
    cos_zenith = max(-1.0, min(1.0, cos_zenith))
    elevation = 90.0 - math.degrees(math.acos(cos_zenith))
    return elevation + _refraction_deg(elevation)


# --------------------------------------------------------------------------
# Deriving from a folder of frames
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class FlightSunElevation:
    """Sun elevation across a flight, derived from its frames.

    ``gate_value_deg`` is the **minimum**, because the IEC criterion is a floor —
    see the module docstring.
    """
    min_deg: float
    median_deg: float
    max_deg: float
    n_frames_used: int
    first_utc: datetime
    last_utc: datetime
    lat_deg: float
    lon_deg: float

    @property
    def gate_value_deg(self) -> float:
        """The value the IEC floor should be judged against."""
        return self.min_deg

    def summary(self) -> str:
        span = (self.last_utc - self.first_utc).total_seconds() / 60.0
        return (f"{self.min_deg:.1f}°–{self.max_deg:.1f}° "
                f"(median {self.median_deg:.1f}°) over {span:.0f} min, "
                f"from {self.n_frames_used} frames' GPS + UTCAtExposure")


def _parse_utc_at_exposure(raw: str) -> datetime | None:
    """Parse ``drone-dji:UTCAtExposure``. Returns None rather than guessing."""
    text = str(raw).strip()
    if not text:
        return None
    # Observed form: 2026-07-31T17:35:43.946221 — no zone suffix, but the tag's
    # contract is UTC, so stamp it explicitly rather than leaving it naive.
    text = text.replace(" ", "T")
    if text.endswith("Z"):
        text = text[:-1]
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        m = re.match(r"(\d{4})[-:](\d{2})[-:](\d{2})[T ](\d{2}):(\d{2}):(\d{2})", text)
        if not m:
            return None
        parsed = datetime(*(int(g) for g in m.groups()))  # type: ignore[arg-type]
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed


def _coerce_lat_lon(exif: dict) -> tuple[float, float] | None:
    """Position in signed decimal degrees, longitude positive East."""
    def val(*keys: str) -> float | None:
        for k in keys:
            raw = exif.get(k)
            if raw in (None, ""):
                continue
            try:
                return float(str(raw).lstrip("+"))
            except ValueError:
                continue
        return None

    lat = val("drone-dji:GpsLatitude", "drone-dji:Latitude")
    lon = val("drone-dji:GpsLongitude", "drone-dji:Longitude")
    if lat is None or lon is None:
        return None
    return lat, lon


def _sample_indices(total: int, sample: int) -> list[int]:
    """Evenly spaced indices, always including the first and last frame.

    The endpoints matter: within a flight the elevation is monotonic unless the
    flight spans solar noon, so the minimum lives at an end. Sampling only the
    interior would miss the value that actually gates.
    """
    if total <= sample:
        return list(range(total))
    step = (total - 1) / (sample - 1)
    return sorted({int(round(i * step)) for i in range(sample)})


def derive_flight_sun_elevation(
    frames_dir: Path | str,
    *,
    pattern: str = "*_T.JPG",
    sample_size: int = DEFAULT_SAMPLE_SIZE,
) -> FlightSunElevation | None:
    """Derive sun elevation across a flight, or ``None`` if it cannot be known.

    Returns ``None`` — rather than a guess — when there are no frames, no GPS, or
    no ``UTCAtExposure``. The caller should fall back to asking the operator, which
    is exactly today's behaviour and therefore a safe failure.
    """
    from thermography.extract.solar.rjpeg import read_exif  # merges XMP; ingest's does not

    folder = Path(frames_dir)
    if not folder.is_dir():
        return None
    frames = sorted(folder.glob(pattern))
    if not frames:
        return None

    samples: list[tuple[datetime, float, float]] = []
    for idx in _sample_indices(len(frames), max(2, sample_size)):
        try:
            exif = read_exif(frames[idx])
        except Exception:
            continue
        when = _parse_utc_at_exposure(exif.get(_UTC_TAG, ""))
        pos = _coerce_lat_lon(exif)
        if when is None or pos is None:
            continue
        samples.append((when, pos[0], pos[1]))

    if not samples:
        return None

    elevations = [sun_elevation_deg(lat, lon, when) for when, lat, lon in samples]
    times = [s[0] for s in samples]
    return FlightSunElevation(
        min_deg=min(elevations),
        median_deg=float(median(elevations)),
        max_deg=max(elevations),
        n_frames_used=len(samples),
        first_utc=min(times),
        last_utc=max(times),
        lat_deg=float(median(s[1] for s in samples)),
        lon_deg=float(median(s[2] for s in samples)),
    )
