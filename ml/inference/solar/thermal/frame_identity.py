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

__all__ = ["frame_key_from_provenance", "source_frame_name_from_provenance"]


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


def source_frame_name_from_provenance(provenance: dict) -> Optional[str]:
    """FILENAME of the frame a detection came from (e.g. ``DJI_..._0001_T.JPG``).

    🔑 **Additive to :func:`frame_key_from_provenance`, never a replacement.**
    That function is deliberately content-addressed because DJI restarts its
    image counter per card, so a filename cannot promise uniqueness across a
    flight. Nothing here changes that: ``frame_id`` stays the identity and this
    is a HUMAN POINTER — what the operator opens to see the whole frame the crop
    was cut from, which a 256x256 crop cannot show (row edges, array geometry,
    the shadow the module sits in).

    ⇒ Never join on this, never dedupe on it, never treat two records sharing it
    as the same frame. Use ``frame_id``.

    Read from the same ``raw_sha256`` mapping the key comes from — its KEYS are
    the source paths (``dict[path -> sha256]``, extraction contract) — so this
    adds no new plumbing and cannot disagree with the identity beside it.
    Basename only: the absolute path embeds the card's drive letter, which is
    meaningless once the card is ejected and re-lettered.

    ``None`` when the shape is anything else — an absent pointer, never a guess.
    """
    sha = provenance.get("raw_sha256")
    if isinstance(sha, dict) and sha:
        # Same sort as the key, so the two describe the SAME file when a frame
        # ever carries more than one raw path.
        first = sorted(sha)[0]
        name = Path(str(first)).name
        if name:
            return name
    paths = provenance.get("raw_paths")
    if isinstance(paths, (list, tuple)) and paths:
        name = Path(str(paths[0])).name
        if name:
            return name
    return None
