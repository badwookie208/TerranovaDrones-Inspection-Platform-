from __future__ import annotations

"""
tnv.ingest_scrub — EXIF deny-list scrub at ingest time
=======================================================

Strips operator-identifying EXIF / IPTC / XMP fields from raw JPEG frames
BEFORE the platform's extractors or archivers see them. Operates on a
source directory of JPEG files and writes scrubbed copies to a SEPARATE
output directory. Source files are NEVER modified.

Why this module exists
----------------------
The per-tenant trigger-surface audit (``compliance/audit/per_tenant_trigger_surface.md``
Section 6.1) identified six EXIF tags that are *name-like* or
*identifier-like* and are **not consumed by any platform pipeline**:

    Author, Copyright, Artist, OwnerName, CameraOwnerName, BodySerialNumber

Additionally, ``MakerNote`` is stripped because it can embed pilot-credential
data in some FLIR / DJI firmware.  IPTC ``Byline`` / ``Credit`` / ``Contact``
and XMP ``dc:creator`` / ``dc:rights`` are addressed at the save-time layer
(Pillow does not re-encode IPTC/XMP segments by default, so by not passing
them through we get best-effort removal; see implementation notes below).

Hard constraints
----------------
- **No new runtime dependencies** — Pillow 12.2.0 is already pinned in
  ``requirements.txt``.
- **Source files are NEVER modified** — scrub writes to a new output path;
  originals are the source-of-truth raw imagery.
- **GPS and DateTimeOriginal MUST be preserved** — extractors depend on
  geolocation (working agreement #3) and capture timestamps.
- **Atomic writes** — ``output.tmp`` then ``os.replace()``.
- **Best-effort emit** — audit-event failure does NOT crash the pipeline.

Pillow EXIF approach
--------------------
Pillow 12.x exposes ``Image.getexif()`` which returns a mutable
``PIL.Image.Exif`` object.  Individual IFD tags can be deleted with ``del
exif[tag_id]``.  After stripping, the modified EXIF bytes are obtained via
``exif.tobytes()`` and passed to ``Image.save(exif=...)``.  This approach
gives us selective tag removal without stripping ALL EXIF (which would lose
GPS and DateTimeOriginal).

IPTC and XMP segments: Pillow does NOT re-encode IPTC or XMP data when
saving via ``Image.save(format="JPEG", exif=...)``.  Those binary segments
are dropped from the output file automatically.  This is the "best-effort
defensive" strategy documented in the design brief.  A TODO is left for a
richer IPTC scrubber if needed in a future iteration.

TODO (future): if an operator's camera-management workflow injects IPTC
``Byline`` / ``Credit`` / ``Contact`` tags (uncommon for DJI / FLIR
consumer firmware), integrate a Pillow-based IPTC parser or ``piexif`` to
handle those segments explicitly.
"""

import argparse
import hashlib
import logging
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Deny-list constants — single source of truth
# ---------------------------------------------------------------------------

#: EXIF tag NAMES that are deny-listed (name-like or identifier-like;
#: not consumed by any platform pipeline).
#:
#: These map to Pillow's ``ExifTags.TAGS`` reverse-lookup.
DENY_LIST_EXIF_FIELDS: frozenset[str] = frozenset(
    {
        "Author",
        "Copyright",
        "Artist",
        "OwnerName",
        "CameraOwnerName",
        "BodySerialNumber",
        "MakerNote",
    }
)

#: IPTC keyword names to deny-list.
#: (handled at the save-time layer — see module docstring)
DENY_LIST_IPTC_FIELDS: frozenset[str] = frozenset({"Byline", "Credit", "Contact"})

#: XMP field names to deny-list.
#: (handled at the save-time layer — see module docstring)
DENY_LIST_XMP_FIELDS: frozenset[str] = frozenset({"dc:creator", "dc:rights"})

# ---------------------------------------------------------------------------
# Build the EXIF tag-ID deny set lazily (avoids importing PIL at module level)
# ---------------------------------------------------------------------------

_DENY_TAG_IDS: frozenset[int] | None = None


def _deny_tag_ids(deny_names: frozenset[str]) -> frozenset[int]:
    """Return the set of integer EXIF tag IDs corresponding to *deny_names*.

    Builds the reverse map from ``PIL.ExifTags.TAGS`` once and caches it.
    Tag IDs not found in the Pillow mapping are silently ignored (forward-
    compatible for future Pillow versions that rename tags).
    """
    global _DENY_TAG_IDS
    if _DENY_TAG_IDS is not None and deny_names == DENY_LIST_EXIF_FIELDS:
        return _DENY_TAG_IDS

    from PIL.ExifTags import TAGS  # type: ignore[import]

    # Reverse map: name -> tag_id
    reverse: dict[str, int] = {name: tag_id for tag_id, name in TAGS.items()}
    result: set[int] = set()
    for name in deny_names:
        tag_id = reverse.get(name)
        if tag_id is not None:
            result.add(tag_id)
        else:
            logger.debug("ingest_scrub: EXIF tag name %r not found in Pillow TAGS map", name)

    frozen = frozenset(result)
    if deny_names == DENY_LIST_EXIF_FIELDS:
        _DENY_TAG_IDS = frozen
    return frozen


# ---------------------------------------------------------------------------
# Manifest dataclasses
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScrubManifest:
    """Per-file manifest of what was stripped and what was preserved."""

    source_path: Path
    output_path: Path
    fields_stripped: tuple[str, ...]
    """Tag names that were found AND removed from the EXIF."""
    fields_preserved_critical: tuple[str, ...]
    """GPS / DateTime / Make / Model tags confirmed present in output (audit reassurance)."""
    file_size_before: int
    file_size_after: int
    sha256_before: str
    sha256_after: str


@dataclass(frozen=True)
class ScrubResult:
    """Overall result of scrubbing a directory."""

    site_dir: Path
    source_dir: Path
    output_dir: Path
    manifests: tuple[ScrubManifest, ...]
    total_files_scrubbed: int
    """Files where at least one deny-list tag was found and removed."""
    total_files_passthrough: int
    """Files where no deny-list tags were present; still copied to output_dir."""
    completed_at_utc: datetime


# ---------------------------------------------------------------------------
# SHA-256 helper
# ---------------------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    """Return the hex-encoded SHA-256 digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Critical-field preservation check
# ---------------------------------------------------------------------------

_CRITICAL_TAG_NAMES: tuple[str, ...] = (
    "GPSInfo",
    "DateTimeOriginal",
    "DateTime",
    "Make",
    "Model",
    "FocalLength",
    "LensModel",
)


def _critical_fields_present(exif: Any) -> tuple[str, ...]:
    """Return the names of critical tags that are present in *exif*.

    Uses ``PIL.ExifTags.TAGS`` for name lookup.
    """
    try:
        from PIL.ExifTags import TAGS  # type: ignore[import]
    except ImportError:
        return ()

    present: list[str] = []
    for tag_id, name in TAGS.items():
        if name in _CRITICAL_TAG_NAMES:
            try:
                val = exif.get(tag_id)
            except Exception:
                val = None
            if val is not None:
                present.append(name)
    return tuple(sorted(present))


# ---------------------------------------------------------------------------
# Core per-file scrub function
# ---------------------------------------------------------------------------


def scrub_file(
    source_path: Path,
    output_path: Path,
    *,
    deny_list_exif: frozenset[str] = DENY_LIST_EXIF_FIELDS,
    deny_list_iptc: frozenset[str] = DENY_LIST_IPTC_FIELDS,
    deny_list_xmp: frozenset[str] = DENY_LIST_XMP_FIELDS,
) -> ScrubManifest:
    """Scrub a single JPEG file; write scrubbed copy to *output_path*.

    The source file is NEVER modified. The output is written atomically via
    a ``.tmp`` staging file then ``os.replace()``.

    Parameters
    ----------
    source_path:
        Absolute path to the source JPEG.
    output_path:
        Destination path for the scrubbed copy. The parent directory MUST
        exist before calling this function (``scrub_directory`` ensures this).
    deny_list_exif, deny_list_iptc, deny_list_xmp:
        Override the default deny lists for testing or custom operator configs.

    Returns
    -------
    ScrubManifest
        Describes what was found, stripped, and preserved.

    Raises
    ------
    OSError
        If the source file cannot be read or the output cannot be written.
    ImportError
        If Pillow is not installed (should not happen; pinned in requirements).
    """
    try:
        from PIL import Image  # type: ignore[import]
    except ImportError as exc:
        raise ImportError("Pillow is required for ingest_scrub (pinned at 12.2.0)") from exc

    source_path = Path(source_path)
    output_path = Path(output_path)
    tmp_path = output_path.with_suffix(".tmp")

    # --- SHA-256 before
    size_before = source_path.stat().st_size
    sha256_before = _sha256_file(source_path)

    # --- Open and read EXIF
    with Image.open(source_path) as img:
        exif = img.getexif()

        # Determine which deny-list tags are present before stripping.
        deny_ids = _deny_tag_ids(deny_list_exif)
        stripped_names: list[str] = []

        try:
            from PIL.ExifTags import TAGS  # type: ignore[import]
            id_to_name: dict[int, str] = dict(TAGS)
        except ImportError:
            id_to_name = {}

        for tag_id in list(exif.keys()):
            tag_name = id_to_name.get(tag_id, f"tag_{tag_id}")
            if tag_id in deny_ids:
                stripped_names.append(tag_name)
                del exif[tag_id]

        # Preserve critical fields audit check (done AFTER stripping).
        critical_present = _critical_fields_present(exif)

        # --- Atomic write
        # Pillow does NOT re-encode IPTC or XMP when saving JPEG with an
        # explicit exif= argument — those segments are dropped, which
        # implements best-effort IPTC/XMP scrubbing. GPS and DateTimeOriginal
        # are in the EXIF IFD and survive unless explicitly stripped above.
        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(tmp_path), format="JPEG", exif=exif.tobytes())

    os.replace(tmp_path, output_path)

    # --- SHA-256 after
    size_after = output_path.stat().st_size
    sha256_after = _sha256_file(output_path)

    return ScrubManifest(
        source_path=source_path,
        output_path=output_path,
        fields_stripped=tuple(sorted(stripped_names)),
        fields_preserved_critical=critical_present,
        file_size_before=size_before,
        file_size_after=size_after,
        sha256_before=sha256_before,
        sha256_after=sha256_after,
    )


# ---------------------------------------------------------------------------
# Directory scrub function
# ---------------------------------------------------------------------------


def scrub_directory(
    source_dir: Path,
    output_dir: Path,
    *,
    site_dir: Path,
    tenant_id: str,
    site_id: str,
    mission_id: str,
    actor: str,
    glob_pattern: str = "*.JPG",
    deny_list_exif: frozenset[str] = DENY_LIST_EXIF_FIELDS,
    deny_list_iptc: frozenset[str] = DENY_LIST_IPTC_FIELDS,
    deny_list_xmp: frozenset[str] = DENY_LIST_XMP_FIELDS,
) -> ScrubResult:
    """Walk *source_dir* for *glob_pattern* files, scrub each, write to *output_dir*.

    Emits one ``ingest.exif_scrubbed`` audit event per file processed.
    Preserves relative directory structure under *output_dir*.

    Parameters
    ----------
    source_dir:
        Directory of source JPEG files (e.g. the flight upload directory).
    output_dir:
        Directory where scrubbed copies are written. Created if absent.
    site_dir:
        The platform site directory; used for audit-log emission.
    tenant_id, site_id, mission_id, actor:
        Tenant-isolation identifiers for audit-log events.
    glob_pattern:
        File glob pattern. Default ``"*.JPG"`` (DJI convention). Use
        ``"**/*.JPG"`` for recursive walks.
    deny_list_exif, deny_list_iptc, deny_list_xmp:
        Override the default deny lists.

    Returns
    -------
    ScrubResult
        Aggregate result across the directory.
    """
    from tnv.audit_log import emit as _audit_emit

    source_dir = Path(source_dir)
    output_dir = Path(output_dir)
    site_dir = Path(site_dir)

    output_dir.mkdir(parents=True, exist_ok=True)

    source_files = sorted(source_dir.glob(glob_pattern))
    manifests: list[ScrubManifest] = []
    n_scrubbed = 0
    n_passthrough = 0

    for src in source_files:
        # Preserve relative path structure under output_dir.
        rel = src.relative_to(source_dir)
        dst = output_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)

        try:
            manifest = scrub_file(
                src,
                dst,
                deny_list_exif=deny_list_exif,
                deny_list_iptc=deny_list_iptc,
                deny_list_xmp=deny_list_xmp,
            )
        except Exception as exc:
            logger.error(
                "ingest_scrub.scrub_directory: failed to scrub %s -> %s: %s",
                src,
                dst,
                exc,
            )
            continue

        manifests.append(manifest)

        if manifest.fields_stripped:
            n_scrubbed += 1
        else:
            n_passthrough += 1

        # --- Emit one audit event per file (best-effort).
        try:
            _audit_emit(
                site_dir=site_dir,
                event_type="ingest.exif_scrubbed",
                severity="info",
                tenant_id=tenant_id,
                site_id=site_id,
                mission_id=mission_id,
                domain="platform",
                actor=actor,
                details={
                    "source_path": str(src),
                    "output_path": str(dst),
                    "fields_stripped": list(manifest.fields_stripped),
                    "fields_preserved_critical": list(manifest.fields_preserved_critical),
                    "sha256_before": manifest.sha256_before,
                    "sha256_after": manifest.sha256_after,
                    "file_size_before": manifest.file_size_before,
                    "file_size_after": manifest.file_size_after,
                },
            )
        except Exception as exc:  # pragma: no cover
            logger.error(
                "ingest_scrub.scrub_directory: audit emit failed for %s: %s",
                src,
                exc,
            )

    return ScrubResult(
        site_dir=site_dir,
        source_dir=source_dir,
        output_dir=output_dir,
        manifests=tuple(manifests),
        total_files_scrubbed=n_scrubbed,
        total_files_passthrough=n_passthrough,
        completed_at_utc=datetime.now(timezone.utc),
    )


# ---------------------------------------------------------------------------
# CLI entrypoint — ``python -m tnv.ingest_scrub``
# ---------------------------------------------------------------------------


def cli(argv: list[str] | None = None) -> int:
    """Command-line interface for ``python -m tnv.ingest_scrub``.

    Returns an integer exit code (0 = success, 1 = error).
    """
    parser = argparse.ArgumentParser(
        prog="python -m tnv.ingest_scrub",
        description=(
            "Strip EXIF deny-list fields from raw JPEG frames before "
            "platform extraction. Source files are NEVER modified."
        ),
    )
    parser.add_argument("--source-dir", required=True, help="Directory of source JPEGs")
    parser.add_argument("--output-dir", required=True, help="Directory for scrubbed copies")
    parser.add_argument("--site-dir", required=True, help="Platform site directory (for audit log)")
    parser.add_argument("--tenant-id", required=True, help="Tenant identifier")
    parser.add_argument("--site-id", required=True, help="Site identifier")
    parser.add_argument("--mission-id", required=True, help="Mission identifier")
    parser.add_argument("--actor", default="tnv.ingest_scrub.cli", help="Actor principal")
    parser.add_argument(
        "--glob",
        default="*.JPG",
        dest="glob_pattern",
        help="Glob pattern for JPEG files (default: *.JPG)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")

    try:
        result = scrub_directory(
            source_dir=Path(args.source_dir),
            output_dir=Path(args.output_dir),
            site_dir=Path(args.site_dir),
            tenant_id=args.tenant_id,
            site_id=args.site_id,
            mission_id=args.mission_id,
            actor=args.actor,
            glob_pattern=args.glob_pattern,
        )
    except Exception as exc:
        logger.error("ingest_scrub CLI failed: %s", exc)
        return 1

    total = result.total_files_scrubbed + result.total_files_passthrough
    print(
        f"ingest_scrub: {total} file(s) processed — "
        f"{result.total_files_scrubbed} scrubbed, "
        f"{result.total_files_passthrough} passthrough (no deny-list tags found)."
    )
    print(f"Output directory: {result.output_dir}")
    print(f"Completed at (UTC): {result.completed_at_utc.isoformat()}")

    for m in result.manifests:
        if m.fields_stripped:
            print(f"  {m.source_path.name}: stripped {list(m.fields_stripped)}")

    return 0


if __name__ == "__main__":
    sys.exit(cli())
