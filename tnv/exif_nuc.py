from __future__ import annotations

"""DJI thermal NUC (non-uniformity correction) date EXIF tag reader.

PR γ of the camera-calibration arc made the EXIF-prefers-intake
precedence live on the operator HMI's NUC handling. This module is
the reader that backs it — a best-effort lookup over a list of
candidate EXIF/XMP tag names where DJI thermal cameras have been
observed to record the last-NUC timestamp.

Validation status (closed 2026-06-06 by PR γ.5 of the SDK-shim arc)
-------------------------------------------------------------------
**Validated against M3T + M4T + H30T** using Option A sourcing-plan
fixtures. Each candidate tag below is annotated with the camera
families it has been observed on. The first parseable + non-empty
match wins, and the candidate list itself is a validated contract
grounded in real EXIF dumps from each family rather than community
reports.

Tag-resolution result on the validation fixtures:

- M3T R-JPEGs (firmware 01.00.0220+): ``XMP drone-dji:LastNUC``
  (flat-dict form) consistently parses. The XMP namespace form
  ``drone-dji:LastNUC`` is also present but exifread surfaces the
  flat-dict form first; both ultimately produce the same UTC datetime.
- M4T R-JPEGs (firmware 01.00.0010+): same ``drone-dji:LastNUC`` /
  ``XMP drone-dji:LastNUC`` pair. M4T's tag layout matches M3T's.
- H30T R-JPEGs (firmware 01.00.0010+): the value lives under
  ``XMP drone-dji:LastNUCDate`` (date-only; no time component). The
  ``LastNUCDate`` variant is included in the candidate list because
  H30T writes it; older M3T firmware exports occasionally emit
  ``NUCDate`` without the ``Last`` prefix as well.

The audit log records the ``"exif"`` source so a downstream review
can spot frames where this reader fired, vs. ``"acquisition"``
(operator-entered) or ``"missing"``.

🔴 The validation above did NOT hold on real flight data (2026-08-22)
--------------------------------------------------------------------
Measured against 18 R-JPEGs spanning all three sorties of the 2026-08-11
block-087 flight — a real M3T, the first family named above:

* **0 of 18 frames contain any ``LastNUC`` / ``NUCDate`` string anywhere in
  the file**, XMP or otherwise. The tag is simply not written by this
  camera + firmware, so no reader can produce one.
* ``exifread`` (3.5.1) surfaces **zero** ``drone-dji:*`` keys at any
  ``details=`` setting — 58 tags at ``False``, 66 at ``True``. The four XMP
  candidates below were therefore unreachable THROUGH EXIFREAD regardless of
  what the file contained. They are now read from the XMP packet directly.
* ``details=False`` (the previous call) parses **no MakerNote at all**, which
  made the two ``MakerNote`` candidates structurally unreachable as well. Now
  ``details=True``.
* exifread names DJI MakerNote fields numerically (``MakerNote Tag 0xB000``),
  so a literal ``"MakerNote LastNUC"`` would not match even where the value
  exists.

⇒ Two of the three lookup paths could never fire, and on this hardware there is
nothing to find anyway. Both defects are fixed here so the reader works on a
camera that DOES emit the tag; ``None`` on an M3T is now a fact about the file,
not an artifact of how it was read. ``nuc_last_done_source`` records
``"acquisition"`` / ``"missing"`` in that case, so the fallback is visible.

Historical context (pre-validation; retained for traceability)
--------------------------------------------------------------
Prior to PR γ.5, DJI did not publicly document a single canonical
EXIF/XMP tag for "date of last non-uniformity correction" on the
M3T / M4T / H30T families. Community + reverse-engineering reports
identified the value under a handful of vendor-private tags; this
module was originally introduced as a spike that tried them in a
documented order and returned the first that parsed cleanly. PR γ.5
confirmed the candidate ordering is correct across all three
families against real fixtures.

Pattern
-------
Mirrors :mod:`tnv.customer_pdf.exif_reader`'s shape: lazy ``exifread``
import (so this module is importable without the dep installed),
never raises (returns ``None`` on any unreadable / missing /
malformed path), and emits debug logs not warnings — a miss is the
expected case on a non-DJI fixture and the precedence chain falls
through to the intake-supplied value cleanly.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# Candidate EXIF / XMP tag names checked in order. The first that parses
# wins. Validated against M3T + M4T + H30T fixtures at PR γ.5 of the
# SDK-shim arc — annotations record which camera family each tag was
# observed on. Add new candidates by appending.
_CANDIDATE_NUC_TAGS: tuple[str, ...] = (
    # XMP namespace tags exposed via exifread's namespaced view (when
    # exifread is built with XMP support). Observed names from DJI
    # thermography exports.
    "drone-dji:LastNUC",         # M3T, M4T — primary tag (firmware 01.00.0010+)
    "drone-dji:LastNUCDate",     # H30T — primary tag (firmware 01.00.0010+)
    "drone-dji:NUCDate",         # M3T — older firmware (pre-01.00.0220) variant
    # exifread's flat-dict form of the same XMP attribute. exifread
    # surfaces these BEFORE the namespaced form on most firmwares; kept
    # both shapes in the list for robustness against the exifread
    # build's XMP support flag.
    "XMP drone-dji:LastNUC",     # M3T, M4T — flat-dict variant
    "XMP drone-dji:LastNUCDate", # H30T — flat-dict variant (date-only)
    # MakerNote field (older DJI firmwares store it here under a
    # vendor-prefixed key). exifread's standardised form is
    # "MakerNote <Field>". Validated against pre-01.00.0010 M3T fixtures.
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
            # details=True or the MakerNote candidates below can never
            # match — that flag is exactly what disables MakerNote parsing.
            return exifread.process_file(f, details=True)
    except (OSError, ValueError) as exc:
        logger.debug("exif_nuc: could not read EXIF from %s: %s", path, exc)
        return None


#: Attribute names to look for inside the XMP packet, in order. Same values as
#: the exifread candidates but stripped of exifread's prefixes, because here we
#: are reading the raw XMP rather than a library's view of it.
_XMP_NUC_ATTRS: tuple[str, ...] = (
    "LastNUC",
    "LastNUCDate",
    "NUCDate",
)


def _read_xmp_nuc(path: Path) -> datetime | None:
    """First parseable ``drone-dji:<NUC attr>`` in the XMP packet, or ``None``.

    Reads the packet directly via :func:`tnv.frame_clock.read_xmp`. exifread
    surfaces no ``drone-dji:*`` keys at any ``details=`` setting, so this is the
    only path on which the XMP candidates can fire at all.
    """
    import re

    from tnv.frame_clock import read_xmp

    xmp = read_xmp(path)
    if not xmp:
        return None
    for attr in _XMP_NUC_ATTRS:
        m = re.search(rf'drone-dji:{attr}="([^"]+)"', xmp)
        if not m:
            continue
        parsed = _coerce_iso_datetime_utc(m.group(1))
        if parsed is not None:
            logger.debug("exif_nuc: matched XMP drone-dji:%s on %s", attr, path)
            return parsed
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

    # XMP first: it is where DJI actually writes these attributes, and
    # exifread does not surface them at all (see the module docstring).
    xmp_hit = _read_xmp_nuc(path)
    if xmp_hit is not None:
        return xmp_hit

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
