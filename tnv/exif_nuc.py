from __future__ import annotations

"""DJI thermal NUC (non-uniformity correction) date EXIF tag reader.

PR γ of the camera-calibration arc made the EXIF-prefers-intake
precedence live on the operator HMI's NUC handling. This module is
the **spike** that backs it — a best-effort reader over a list of
candidate EXIF/XMP tag names where DJI thermal cameras have been
observed to record the last-NUC timestamp.

Spike status
------------
DJI does not publicly document a single canonical EXIF/XMP tag for
"date of last non-uniformity correction" on the M3T / M4T / H30T
families. Community + reverse-engineering reports identify the value
under a handful of vendor-private tags; this module tries them in a
documented order and returns the first that parses cleanly.

**This is not a vendor-certified read** and MUST be validated against
real DJI R-JPEGs from each camera family before any compliance
deliverable trusts it as ground truth. The audit log records the
``"exif"`` source so a downstream review can spot frames where the
spike fired, vs. ``"acquisition"`` (operator-entered) or ``"missing"``.

Pattern
-------
Mirrors :mod:`tnv.customer_pdf.exif_reader`'s shape: lazy ``exifread``
import (so this module is importable without the dep installed),
never raises (returns ``None`` on any unreadable / missing /
malformed path), and emits debug logs not warnings since the
spike-level miss is the expected case until validated.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# Candidate EXIF / XMP tag names checked in order. The first that parses
# wins. The XMP / MakerNote tags are vendor-private — confirmed by
# community reports + DJI's own thermography documentation but not
# published as a stable contract. Add new candidates by appending.
_CANDIDATE_NUC_TAGS: tuple[str, ...] = (
    # XMP namespace tags exposed via exifread's namespaced view (when
    # exifread is built with XMP support). Observed names from DJI
    # thermography exports.
    "drone-dji:LastNUC",
    "drone-dji:LastNUCDate",
    "drone-dji:NUCDate",
    # exifread's flat-dict form of the same XMP attribute.
    "XMP drone-dji:LastNUC",
    "XMP drone-dji:LastNUCDate",
    # MakerNote field (older DJI firmwares store it here under a
    # vendor-prefixed key). exifread's standardised form is
    # "MakerNote <Field>".
    "MakerNote LastNUC",
    "MakerNote NUCDate",
)


def _read_tags(path: Path) -> dict | None:
    """Best-effort EXIF dict for *path*, or ``None`` on any failure.

    Owns the lazy ``exifread`` import so :func:`read_nuc_last_done_utc`
    has a single seam tests can swap without monkeypatching the import
    machinery itself. Returns ``None`` for any of: ``exifread`` not
    installed, file unreadable, EXIF block malformed.
    """
    try:
        import exifread
    except ImportError:  # pragma: no cover — exifread is pinned
        logger.debug("exif_nuc: exifread not installed; returning None")
        return None
    try:
        with open(path, "rb") as f:
            return exifread.process_file(f, details=False)
    except (OSError, ValueError) as exc:
        logger.debug("exif_nuc: could not read EXIF from %s: %s", path, exc)
        return None


def read_nuc_last_done_utc(image_path: Path | str) -> datetime | None:
    """Return the last-NUC UTC timestamp from an R-JPEG, or ``None``.

    Walks :data:`_CANDIDATE_NUC_TAGS` in order; the first tag that
    yields a parseable ISO timestamp (or ``YYYY-MM-DD`` date) wins and
    is returned with UTC tzinfo stamped.

    Best-effort: never raises. Returns ``None`` for any of:

      * file does not exist
      * ``exifread`` not importable
      * EXIF block could not be parsed
      * none of the candidate tags are present
      * present but malformed (non-ISO, non-date)

    The caller's responsibility is to fall back to the intake-supplied
    value when this returns ``None``. That precedence chain lives in
    :func:`tnv.detect._resolve_calibration_sources`.
    """
    path = Path(image_path)
    if not path.is_file():
        return None

    tags = _read_tags(path)
    if tags is None:
        return None

    for tag_name in _CANDIDATE_NUC_TAGS:
        raw = tags.get(tag_name)
        if raw is None:
            continue
        parsed = _coerce_iso_datetime_utc(str(raw))
        if parsed is not None:
            logger.debug(
                "exif_nuc: matched %s on %s -> %s", tag_name, path, parsed
            )
            return parsed
    return None


def _coerce_iso_datetime_utc(raw: str) -> datetime | None:
    """Parse an ISO date / datetime string into a UTC-aware datetime.

    Accepts both the date-only form (``2026-05-31``) and full ISO
    timestamps. Naive results are stamped UTC. Anything that
    ``datetime.fromisoformat`` rejects returns ``None``.
    """
    s = raw.strip()
    if not s:
        return None
    try:
        out = datetime.fromisoformat(s)
    except ValueError:
        return None
    if out.tzinfo is None:
        out = out.replace(tzinfo=timezone.utc)
    return out
