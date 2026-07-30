from __future__ import annotations

"""Stable, content-addressed identity for a source frame.

Extracted from ``detect.py`` so that any head emitting a ``SolarDetection`` can
stamp the same ``frame_id`` without importing ``detect`` (which imports the
heads — the reverse edge would be a cycle).

Why this needs to exist at all: frame-to-frame detection matching associates
observations of the same physical module across consecutive frames, so a
detection has to say *which frame it came from*. Before this module the only
frame linkage was the ``sha12:`` prefix buried inside ``module_id``, which is
(a) not parseable as a contract and (b) absent whenever ``module_id`` is None.
"""

from pathlib import Path
from typing import Optional

__all__ = ["frame_key_from_provenance"]


def frame_key_from_provenance(provenance: dict) -> Optional[str]:
    """Short stable identifier for the source frame, or ``None``.

    Content-addressed (``raw_sha256``), so the same frame always yields the same
    key regardless of path — and two frames differing by one pixel do not
    collide, which a filename cannot promise. DJI restarts its image counter per
    card, so filenames are a genuinely weaker promise, not a stylistic
    preference; they are used only as a last resort.

    ``raw_sha256`` is a ``dict[path -> sha256]`` per the extraction contract
    (``thermography/extract/solar/contract.py:305``); ``rjpeg.py:298`` builds it
    with exactly one entry per frame. The ``str`` branch is defensive only —
    other extractors in this repo have been seen emitting other shapes, and
    guessing wrong here downgrades us to filenames silently.

    Returning ``None`` is meaningful: callers must treat "no frame identity" as
    "cannot be matched across frames", never as "matches everything".
    """
    sha = provenance.get("raw_sha256")
    if isinstance(sha, dict) and sha:
        # Sorted for determinism if a frame ever carries more than one raw file.
        digest = "".join(str(v) for _, v in sorted(sha.items())).strip()
        if digest:
            return digest[:12]
    if isinstance(sha, str) and sha.strip():
        return sha.strip()[:12]
    paths = provenance.get("raw_paths")
    if isinstance(paths, (list, tuple)) and paths:
        stem = Path(str(paths[0])).stem
        if stem:
            return stem
    return None
