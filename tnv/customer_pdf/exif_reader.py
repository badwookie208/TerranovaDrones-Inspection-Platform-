from __future__ import annotations

"""Source-image EXIF GPS reader.

Tier 2 of the coordinate-resolution fallback chain
(:func:`tnv.customer_pdf.resolver.resolve_finding`). When a finding
has no extracted coordinates and the customer PDF references a source
image path, this reader pulls the GPS tags off the JPEG.

Uses :mod:`exifread` (already pinned; same library
:mod:`tnv.ingest_scrub` uses for EXIF inspection). Returns
``Coordinates`` in ``EPSG:4326`` because consumer-grade EXIF GPS is
geographic; the resolver reprojects into the ortho's CRS.

Never raises — returns ``None`` for unreadable / missing / malformed
GPS tags so the fallback chain can fall through cleanly.
"""

import logging
from pathlib import Path

from tnv.customer_pdf.schema import Coordinates

logger = logging.getLogger(__name__)


def read_exif_gps(image_path: Path) -> Coordinates | None:
    """Return the GPS fix from an image's EXIF or ``None``.

    Treats missing GPSLatitude / GPSLongitude as "no fix"; treats
    parse errors (non-rational tag, zero denominator) as "no fix"
    too. Altitude is best-effort — when present it goes into
    ``Coordinates.elevation_m``, otherwise ``None``.

    EPSG:4326 with longitude in ``x`` and latitude in ``y`` per the
    project's ``always_xy=True`` convention.
    """
    try:
        import exifread
    except ImportError:  # pragma: no cover — exifread is pinned
        logger.warning("exif_reader: exifread not installed")
        return None

    image_path = Path(image_path)
    if not image_path.is_file():
        return None

    try:
        with open(image_path, "rb") as f:
            tags = exifread.process_file(f, details=False)
    except (OSError, ValueError) as exc:
        logger.warning("exif_reader: could not read EXIF from %s: %s", image_path, exc)
        return None

    lat = _dms_to_decimal(
        tags.get("GPS GPSLatitude"), tags.get("GPS GPSLatitudeRef")
    )
    lon = _dms_to_decimal(
        tags.get("GPS GPSLongitude"), tags.get("GPS GPSLongitudeRef")
    )
    if lat is None or lon is None:
        return None

    elev = _altitude_to_meters(
        tags.get("GPS GPSAltitude"), tags.get("GPS GPSAltitudeRef")
    )
    return Coordinates(x=lon, y=lat, crs="EPSG:4326", elevation_m=elev)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _dms_to_decimal(dms_tag, ref_tag) -> float | None:
    """Convert exifread's ``[d, m, s]`` rational list + ``N/S/E/W``
    reference into a signed decimal degree."""
    if dms_tag is None or ref_tag is None:
        return None
    try:
        parts = list(dms_tag.values)
        if len(parts) < 3:
            return None
        d = parts[0].num / parts[0].den
        m = parts[1].num / parts[1].den
        s = parts[2].num / parts[2].den
    except (AttributeError, ZeroDivisionError, ValueError, IndexError):
        return None

    decimal = d + m / 60.0 + s / 3600.0
    ref = str(ref_tag.values).strip().upper()
    if ref in ("S", "W"):
        decimal = -decimal
    return decimal


def _altitude_to_meters(alt_tag, ref_tag) -> float | None:
    """Convert exifread's altitude rational + altitude reference into
    signed meters. ``ref_tag.values == [1]`` means below sea level."""
    if alt_tag is None:
        return None
    try:
        rational = alt_tag.values[0]
        meters = rational.num / rational.den
    except (AttributeError, ZeroDivisionError, ValueError, IndexError):
        return None

    if ref_tag is not None:
        try:
            ref_value = ref_tag.values[0]
            if ref_value == 1:
                meters = -meters
        except (AttributeError, IndexError, TypeError):
            pass
    return meters
