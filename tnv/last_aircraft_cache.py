"""Per-operator cache of the last aircraft used at inspection
intake.

PR γ of the G7 arc. The AcquisitionPanel's aircraft picker
defaults to the most-recently-used aircraft so an operator who
flies the same drone all day doesn't re-pick it for every
inspection (standard last-used dropdown UX).

Storage layout: ``~/.tnv/last_aircraft.toml`` (XDG-style path;
created on first write). Lives at the OS user level rather than
the repo level because:

* Multi-operator orgs may have different operators on the same
  repo who fly different aircraft — per-OS-user keeps muscle
  memory per person.
* An operator working across multiple customer-repo clones still
  picks the same drone — per-user makes this just work.

Contract: never raises on read or write (best-effort). A missing
or malformed file falls through to "no last-used"; a write
failure logs at WARNING but doesn't surface to the panel (the
operator might not have write permission on the user-dir; the
panel still works without the cache).
"""
from __future__ import annotations

import logging
import os
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


def resolve_cache_path() -> Path:
    """Return ``~/.tnv/last_aircraft.toml`` resolved against the
    OS user's home directory.

    Standard XDG-style path; created on first write via
    :func:`save_last_aircraft`. Read-side helpers don't create the
    directory (missing dir → no last-used).
    """
    return Path.home() / ".tnv" / "last_aircraft.toml"


def load_last_aircraft_serial() -> str:
    """Return the last-used aircraft serial, or empty string.

    Best-effort — every IO / parse failure falls through to ``""``
    so the picker can default to "(none)" without crashing the
    panel boot.
    """
    path = resolve_cache_path()
    if not path.is_file():
        return ""
    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.debug(
            "last_aircraft_cache: could not read %s: %s — "
            "falling back to no last-used",
            path, exc,
        )
        return ""
    serial = doc.get("serial", "")
    if not isinstance(serial, str):
        return ""
    return serial.strip()


def save_last_aircraft(serial: str) -> None:
    """Write *serial* + a timestamp to the cache file.

    Atomic via temp-file + ``os.replace`` so an interrupted save
    can't corrupt the existing cache. Creates the parent directory
    on first write. Empty *serial* clears the cache (used when the
    operator picks "(none)" in the panel).

    Never raises — a write failure logs at WARNING. The cache is
    an optimization, not a correctness gate.
    """
    import tomli_w

    path = resolve_cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning(
            "last_aircraft_cache: could not create %s: %s — "
            "cache write skipped",
            path.parent, exc,
        )
        return

    serial = serial.strip()
    doc = {
        "serial": serial,
        "last_used_utc": _now_iso(),
    }

    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".last_aircraft.",
            suffix=".toml.tmp",
            dir=str(path.parent),
        )
    except OSError as exc:
        logger.warning(
            "last_aircraft_cache: could not create temp file under "
            "%s: %s — cache write skipped",
            path.parent, exc,
        )
        return
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            tomli_w.dump(doc, f)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:  # pragma: no cover — best-effort
                pass
        os.replace(tmp_path, path)
    except OSError as exc:
        logger.warning(
            "last_aircraft_cache: could not save %s: %s — cache "
            "write skipped",
            path, exc,
        )
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover — best-effort
            pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


__all__ = [
    "load_last_aircraft_serial",
    "resolve_cache_path",
    "save_last_aircraft",
]
