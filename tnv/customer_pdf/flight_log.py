from __future__ import annotations

"""Flight-log abstraction for Tier 3 of the coordinate-resolution chain.

The DJI ecosystem speaks several telemetry formats:

* ``.DAT`` — proprietary binary log from the aircraft's onboard logger
  (needs a dedicated parser, intentionally deferred to a follow-up PR).
* ``.txt`` (``Litchi`` / ``DJI Pilot``) — CSV / TSV exports.
* ``.srt`` — subtitle file emitted alongside the video stream, carries
  per-frame ``[latitude: …][longitude: …][altitude: …]`` blocks.

For PR B we ship the abstraction (:class:`FlightLog` with
:meth:`at`) and one CSV parser. The other formats land in PR C when
real DJI flight logs are wired into the test fixtures.
"""

import csv
import logging
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FlightLogEntry:
    """One telemetry sample.

    ``timestamp`` is ISO 8601 (any precision); the parser normalises
    to UTC for comparison. ``lat`` / ``lon`` are decimal degrees
    (EPSG:4326). ``elevation_m`` is optional — many CSV exports omit
    altitude.
    """

    timestamp: str
    lat: float
    lon: float
    elevation_m: float | None = None


class FlightLog:
    """Sorted-by-timestamp collection of :class:`FlightLogEntry`.

    Lookup is nearest-neighbour on the timestamp axis; linear
    interpolation between adjacent samples is a TODO for the PR
    that wires this into a real DJI fixture (high-frequency
    telemetry makes nearest-neighbour pixel-accurate enough that
    interpolation is a nice-to-have, not a correctness fix).
    """

    def __init__(self, entries: list[FlightLogEntry]) -> None:
        self._entries: list[FlightLogEntry] = sorted(
            entries, key=lambda e: _parse_ts(e.timestamp) or datetime.min.replace(tzinfo=timezone.utc)
        )
        # Pre-compute the sort key list so bisect can binary-search.
        self._timestamps_dt: list[datetime] = [
            _parse_ts(e.timestamp) or datetime.min.replace(tzinfo=timezone.utc)
            for e in self._entries
        ]

    def __len__(self) -> int:
        return len(self._entries)

    def at(self, timestamp: str) -> FlightLogEntry | None:
        """Return the entry nearest to ``timestamp``, or ``None`` when
        the log is empty / the timestamp can't be parsed."""
        if not self._entries:
            return None
        target = _parse_ts(timestamp)
        if target is None:
            return None
        idx = bisect_left(self._timestamps_dt, target)
        candidates: list[int] = []
        if idx > 0:
            candidates.append(idx - 1)
        if idx < len(self._entries):
            candidates.append(idx)
        if not candidates:
            return None
        best = min(candidates, key=lambda i: abs(self._timestamps_dt[i] - target))
        return self._entries[best]

    # ------------------------------------------------------------------
    # parsers
    # ------------------------------------------------------------------

    @classmethod
    def from_csv(
        cls,
        path: Path,
        *,
        timestamp_col: str = "timestamp",
        lat_col: str = "latitude",
        lon_col: str = "longitude",
        elevation_col: str | None = "altitude",
    ) -> FlightLog:
        """Parse a CSV telemetry export. Column names default to the
        common DJI Pilot / Litchi convention; override per-export when
        the headers differ. Rows missing required cells are skipped
        with a logger warning."""
        entries: list[FlightLogEntry] = []
        # ⛔ `utf-8-sig`. A DJI Pilot / Litchi export opened and re-saved in
        # Excel — which is how column names get checked — comes back with a
        # byte-order mark, and under plain `utf-8` that BOM joins the first
        # header name. The timestamp column is usually first, so the lookup
        # misses, every row is "missing required cells", and the flight log
        # renders EMPTY with only a logger warning nobody sees.
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row_no, row in enumerate(reader, start=2):  # row 1 is header
                ts = (row.get(timestamp_col) or "").strip()
                lat_raw = (row.get(lat_col) or "").strip()
                lon_raw = (row.get(lon_col) or "").strip()
                if not ts or not lat_raw or not lon_raw:
                    logger.warning(
                        "FlightLog.from_csv: skipping row %d in %s (missing required cell)",
                        row_no,
                        path,
                    )
                    continue
                try:
                    lat = float(lat_raw)
                    lon = float(lon_raw)
                except ValueError:
                    logger.warning(
                        "FlightLog.from_csv: skipping row %d in %s (non-numeric lat/lon)",
                        row_no,
                        path,
                    )
                    continue
                elev: float | None = None
                if elevation_col:
                    elev_raw = (row.get(elevation_col) or "").strip()
                    if elev_raw:
                        try:
                            elev = float(elev_raw)
                        except ValueError:
                            elev = None
                entries.append(
                    FlightLogEntry(timestamp=ts, lat=lat, lon=lon, elevation_m=elev)
                )
        return cls(entries)


# ---------------------------------------------------------------------------
# Timestamp parsing
# ---------------------------------------------------------------------------


def _parse_ts(ts: str) -> datetime | None:
    """Lenient ISO 8601 parse → tz-aware UTC ``datetime``.

    Accepts the trailing ``Z`` short-hand and naive strings (assumed
    UTC). Returns ``None`` on parse failure.
    """
    if not ts:
        return None
    candidate = ts.strip()
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt
