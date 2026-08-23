"""Anchor a flight's frames to real UTC, using DJI's per-frame XMP timestamp.

🔴 **This module exists because a documented claim was wrong.** ``tnv/detect.py``
stated that "the flight's UTC offset is NOT stored, so aligning the two is a
manual step", and a test asserted that wording, holding it in place. It is
stored — every R-JPEG's XMP packet carries ``drone-dji:UTCAtExposure``, a
sub-second UTC timestamp for that exposure. Measured across all three sorties of
the 2026-08-11 block-087 flight: **0 of 126 sampled frames missing it**, and the
implied offset stable to ±0.5 s across the day.

🔑 **And the offset is not the one anyone would have guessed.** That flight's
camera local clock sits at **UTC−4h00m20s**. Permian is Central (CDT = UTC−5),
so the camera was configured an hour off and had drifted 20 s on top. Anyone
reconciling clocks by assuming "local = site time" would have been an hour out
and silently compared the wrong frames — which is exactly the failure the
pairing evaluator refuses to risk.

⚠️ **What this does NOT solve.** The anchor places the CAMERA on UTC. A contact
probe's reading is recorded as ``GroundTruthReading.time_local``, a wall-clock
string with no zone, so the remaining unknown is which zone the operator's watch
or logger was in. That is a far more tractable unknown than the camera's — an
operator knows their own watch, and could not have known the aircraft's clock
was misconfigured — but it is still an unknown, and this module will not invent
it.

⛔ ``exifread`` is not usable for this. On a real M3T R-JPEG it surfaces zero
``drone-dji:*`` keys at any ``details=`` setting (58 tags at ``False``, 66 at
``True``, none of them XMP), so the XMP packet is parsed directly here.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Optional, Sequence

logger = logging.getLogger(__name__)

#: The XMP packet is plain text embedded in the JPEG. Bounded so a corrupt file
#: cannot make this scan unboundedly.
_XMP_RE = re.compile(rb"<x:xmpmeta.{0,65536}?</x:xmpmeta>", re.S)

_UTC_AT_EXPOSURE_RE = re.compile(r'drone-dji:UTCAtExposure="([^"]+)"')

#: EXIF ``DateTime`` / ``DateTimeOriginal`` — the camera's LOCAL wall clock, at
#: one-second resolution.
_EXIF_DATETIME_TAG = 306

#: Above this spread between per-frame offsets, the frames do not share one
#: clock and a single anchor would be a fiction. Generous next to the ~1.0 s
#: spread real flights show, which is just ``DateTime``'s 1 s resolution.
MAX_ANCHOR_SPREAD_S: float = 5.0


@dataclass(frozen=True)
class ClockAnchor:
    """How a flight's camera clock relates to UTC.

    ``offset_s`` is ``local - utc`` in seconds: add it to a UTC time to get the
    camera's local clock, subtract it to go the other way.
    """

    offset_s: Optional[float]
    spread_s: Optional[float]
    n_frames: int
    n_missing: int

    @property
    def reliable(self) -> bool:
        """True only when an offset was measured from a consistent set.

        🔴 Fail-closed on ANY frame missing the tag. A firmware that stops
        emitting ``UTCAtExposure`` would otherwise silently reduce this to an
        anchor derived from whichever frames still had it, which is the shape of
        failure this whole area keeps producing — a degraded answer that looks
        like a good one. Callers wanting the softer rule can read the counts.
        """
        return (
            self.offset_s is not None
            and self.n_frames > 0
            and self.n_missing == 0
            and self.spread_s is not None
            and self.spread_s <= MAX_ANCHOR_SPREAD_S
        )


def read_xmp(path: Path | str) -> Optional[str]:
    """The raw XMP packet from an R-JPEG, or ``None``. Never raises."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        logger.debug("frame_clock: cannot read %s: %s", path, exc)
        return None
    m = _XMP_RE.search(raw)
    return m.group(0).decode("utf-8", "replace") if m else None


def read_utc_at_exposure(path: Path | str) -> Optional[datetime]:
    """``drone-dji:UTCAtExposure`` as a tz-aware UTC datetime, or ``None``."""
    xmp = read_xmp(path)
    if not xmp:
        return None
    m = _UTC_AT_EXPOSURE_RE.search(xmp)
    if not m:
        return None
    try:
        parsed = datetime.fromisoformat(m.group(1).strip())
    except ValueError:
        logger.debug("frame_clock: unparseable UTCAtExposure %r", m.group(1))
        return None
    # The tag is documented and observed as UTC and carries no zone suffix, so
    # it is STAMPED as UTC rather than assumed to be local.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def read_camera_local(path: Path | str) -> Optional[datetime]:
    """EXIF ``DateTime`` — the camera's LOCAL clock, naive. ``None`` on failure."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            raw = img.getexif().get(_EXIF_DATETIME_TAG)
    except Exception as exc:  # noqa: BLE001 — best-effort metadata read
        logger.debug("frame_clock: cannot read EXIF from %s: %s", path, exc)
        return None
    if not raw:
        return None
    try:
        return datetime.strptime(str(raw).strip(), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def frame_offset_s(path: Path | str) -> Optional[float]:
    """``local - utc`` in seconds for one frame, or ``None`` if either is absent."""
    utc = read_utc_at_exposure(path)
    local = read_camera_local(path)
    if utc is None or local is None:
        return None
    return (local - utc.replace(tzinfo=None)).total_seconds()


def anchor_from_frames(paths: Sequence[Path | str]) -> ClockAnchor:
    """Measure one flight's camera-clock offset from UTC.

    The MEDIAN is used, not the mean: ``DateTime`` has 1 s resolution while
    ``UTCAtExposure`` is sub-second, so every per-frame offset carries up to a
    second of quantisation, and one frame with a corrupt timestamp should not
    drag the anchor.
    """
    offsets = []
    missing = 0
    for p in paths:
        off = frame_offset_s(p)
        if off is None:
            missing += 1
        else:
            offsets.append(off)
    if not offsets:
        return ClockAnchor(None, None, len(paths), missing)
    return ClockAnchor(
        offset_s=float(median(offsets)),
        spread_s=float(max(offsets) - min(offsets)),
        n_frames=len(paths),
        n_missing=missing,
    )


def utc_seconds(path: Path | str) -> Optional[float]:
    """A frame's exposure time as UTC epoch seconds, for building a timeline.

    Straight from ``UTCAtExposure``, so it needs no anchor and carries no
    dependence on the camera's local clock being set correctly.
    """
    utc = read_utc_at_exposure(path)
    return utc.timestamp() if utc else None


__all__ = [
    "ClockAnchor",
    "MAX_ANCHOR_SPREAD_S",
    "anchor_from_frames",
    "frame_offset_s",
    "read_camera_local",
    "read_utc_at_exposure",
    "read_xmp",
    "utc_seconds",
]
