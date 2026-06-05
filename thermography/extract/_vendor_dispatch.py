from __future__ import annotations

"""Vendor dispatch by EXIF — pure-Python, no SDK dependency.

PR α' of the SDK-shim arc scoped in
`docs/scoping/sdk-shim-arc-2026-06-05.md`. This module replaces the
`NotImplementedError` stub at
`thermography/extract/substation/thermal.py:374` with a real EXIF-only
dispatch. PR β' (`flirpy`) and PR γ' (DJI Thermal SDK) consume the
result to pick the right binding.

Solar's per-frame R-JPEG path (`thermography/extract/solar/rjpeg.py`)
is DJI-only by design today, but importing this module from there
keeps it ready for PR γ' to wire the same dispatch in if a non-DJI
solar fleet ever appears.

This module intentionally has **no SDK dependency** — vendor binding
introspection lives in :mod:`thermography.extract._sdk_availability`.
The split keeps "which vendor produced this file" (pure EXIF) and
"can we actually decode this vendor's file" (binding present?) as
two independent gates.
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

#: Vendor literal returned by :func:`dispatch`. ``"unknown"`` is the
#: catch-all for files whose EXIF Make tag doesn't match any known
#: vendor — a hand-edited file, a corrupted EXIF block, or a vendor
#: we haven't enumerated yet.
KNOWN_VENDORS: tuple[str, ...] = ("dji", "flir", "workswell")


def dispatch(image_path: Path | str) -> str:
    """Return the vendor that produced *image_path*, or ``"unknown"``.

    Inspects the EXIF ``Image Make`` / ``EXIF Make`` tag via
    :func:`tnv.ingest._read_exif` (the canonical reader used by every
    other thermography surface — keeps dispatch + audit consistent).

    The match is **case-insensitive substring** — different DJI / FLIR
    firmware revisions write the Make tag with varying capitalisation,
    spacing, and trailing characters (``"DJI"``, ``"DJI "``,
    ``"FLIR Systems"``, ``"FLIR Systems AB"``, etc.). Substring match
    is the simplest defensible posture.

    Returns one of ``"dji"`` / ``"flir"`` / ``"workswell"`` / ``"unknown"``.
    Never raises — IO failure or missing EXIF returns ``"unknown"`` so
    the caller can decide whether to skip the file or raise its own
    vertical-specific error.
    """
    tags = _read_exif_tags(Path(image_path))
    if tags is None:
        return "unknown"
    make = (tags.get("Image Make") or tags.get("EXIF Make") or "").strip().upper()
    if not make:
        return "unknown"
    if "DJI" in make:
        return "dji"
    if "FLIR" in make:
        return "flir"
    if "WORKSWELL" in make:
        return "workswell"
    return "unknown"


def _read_exif_tags(path: Path) -> dict | None:
    """Best-effort EXIF read via :func:`tnv.ingest._read_exif`.

    Owns the lazy import so :func:`dispatch` has a single seam tests
    can swap without monkeypatching the import machinery itself.
    Mirrors the ``_read_tags`` pattern PR γ of the camera-calibration
    arc established in :mod:`tnv.exif_nuc`. Returns ``None`` for any
    IO / parse failure.
    """
    if not path.is_file():
        return None
    try:
        from tnv.ingest import _read_exif
    except ImportError:  # pragma: no cover — tnv is in the same repo
        logger.debug("vendor_dispatch: tnv.ingest not importable")
        return None
    try:
        return _read_exif(path)
    except (OSError, ValueError) as exc:
        logger.debug(
            "vendor_dispatch: could not read EXIF from %s: %s", path, exc
        )
        return None
