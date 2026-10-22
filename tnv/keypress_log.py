"""Every verdict keypress, appended the instant it happens:
``<site>/review_queue/keypresses.jsonl``.

Why a second file
-----------------
``adjudications.json`` keeps ONE record per detection, so one keypress. The
record is the human judgement and must stay exactly that; but the labour
that produced it is lost from the record in three ordinary ways: a re-key
OVERWRITES the first pass's instant, so that pass's interval lands on the
next item, doubled; the keyboard path C → auto-advance → Up → digit
overwrites the C with the digit; Backspace deletes the record with its
keypress. Time spent is a fact whatever the record later says, so this
file keeps every keypress, and ``tnv adjudication-throughput`` reads it
beside the records (measurement review of #889, 2026-10-19: "re-keys as
their own labour line").

What a line is
--------------
One JSON object per line, written at the KEYPRESS, not at save — a save
that fails or never happens does not un-spend the time. Schema 1::

    {"schema_version": 1,
     "keyed_at_utc": "<aware ISO instant>",      # the keypress
     "detection_id": "...",
     "verdict": "confirmed" | "rejected" | "unsure" | null,   # null = cleared
     "verdict_class": "<slug>" | null,
     "rejection_reason": "<reason>",            # only when one was recorded
     "prior": {"verdict", "verdict_class", "rejection_reason"} | null,
     "shown_at_utc": "...", "on_screen_s": 12.3, # only when measured
     "on_item_since_key_s": 4.0,                # the keyed row's seconds in this window
     "window_rows_s": {"<id>": 4.0, ...},       # every row's seconds in this window (2026-10-22)
     "actor": "operator:<git user.email or USERNAME>",
     "site_short_id": "..."}

``prior`` is the decision the panel held for the item before this key —
loaded from disk or keyed earlier in the sitting — so a reader can say
whether the key CHANGED the verdict, REFINED it (class or reason added to
the same verdict: the C → digit path) or CLEARED it, without replaying the
file. ``keyed_at_utc`` and the screen fields are the SAME values the record
carries, so a keypress present in both the log and the record is one
keypress, never two.

Contract
--------
* :func:`append_keypress` RAISES on a write it could not make. The panel
  counts the failure and says so on screen; it never blocks the verdict (a
  labour log must not cost a save of human judgement) and never pretends
  the line was written.
* :func:`read_keypress_log` never raises: a missing file is no keypresses;
  a malformed line is counted and skipped — not a traceback, and never a
  0 s verdict.
* Append-only: opened in ``"a"`` mode, one ``write()`` per line, flushed
  (same discipline as ``tnv.audit_log``). Never rewritten in place; the
  reader tolerates what a crash mid-line leaves behind.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from tnv.review_queue import KEYED_AT_FIELD, REVIEW_QUEUE_DIRNAME

logger = logging.getLogger(__name__)

#: Beside ``adjudications.json``. The review_queue dir is where irreplaceable
#: human output lives; ``analysis/`` is regenerable machine output.
KEYPRESS_LOG_FILENAME = "keypresses.jsonl"
KEYPRESS_LOG_SCHEMA_VERSION = 1

#: What a keypress did to the item's decision, from ``prior`` — see
#: :func:`keypress_kind`.
KEYPRESS_KINDS: tuple[str, ...] = ("first", "changed", "refined", "cleared", "repeat")

_PRIOR_FIELDS = ("verdict", "verdict_class", "rejection_reason")


def keypress_log_path(site_dir: str | Path) -> Path:
    return Path(site_dir) / REVIEW_QUEUE_DIRNAME / KEYPRESS_LOG_FILENAME


def append_keypress(site_dir: str | Path, entry: dict) -> Path:
    """Append one keypress line. Raises ``ValueError`` on an entry without a
    keypress instant or a detection id (there is nothing to log), and
    whatever the filesystem raises on a write that did not happen.

    The line is serialised in full FIRST and written with one ``write()``,
    so a reader never sees half a line from a live writer."""
    keyed = entry.get(KEYED_AT_FIELD)
    did = entry.get("detection_id")
    if not isinstance(keyed, str) or not keyed:
        raise ValueError("a keypress line needs keyed_at_utc")
    if not isinstance(did, str) or not did:
        raise ValueError("a keypress line needs detection_id")
    payload = {"schema_version": KEYPRESS_LOG_SCHEMA_VERSION}
    payload.update(entry)
    line = json.dumps(payload, ensure_ascii=False)
    path = keypress_log_path(site_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
    return path


def read_keypress_log(site_dir: str | Path) -> dict:
    """``{"entries": [dict, ...] in file order, "malformed": n, "present": bool,
    "read_error": str | None}``.

    An entry is any JSON object with a string ``keyed_at_utc`` and a string
    ``detection_id``; anything else on a line (a torn line, bytes that are
    not UTF-8, a number, an object missing either) is counted in
    ``malformed`` and skipped — decoded LINE BY LINE, so one bad byte costs
    one line, not the file. Never raises: a file that exists but cannot be
    read (a directory, a permission error) is ``present`` with
    ``read_error`` naming why, so the report can say so instead of reading
    it as "never written" (silent-failure review 2026-10-20)."""
    path = keypress_log_path(site_dir)
    out: dict = {"entries": [], "malformed": 0, "present": False, "read_error": None}
    if not path.exists():
        return out
    out["present"] = True
    try:
        data = path.read_bytes()
    except OSError as exc:
        logger.warning("could not read keypress log %s", path, exc_info=True)
        out["read_error"] = f"{type(exc).__name__}: {exc}"
        return out
    for raw_bytes in data.splitlines():
        if not raw_bytes.strip():
            continue
        try:
            obj = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            out["malformed"] += 1
            continue
        if (not isinstance(obj, dict)
                or not isinstance(obj.get(KEYED_AT_FIELD), str) or not obj[KEYED_AT_FIELD]
                or not isinstance(obj.get("detection_id"), str) or not obj["detection_id"]):
            out["malformed"] += 1
            continue
        out["entries"].append(obj)
    return out


def keypress_kind(entry: dict) -> str:
    """What the key did to the item's decision, one of :data:`KEYPRESS_KINDS`:

    * ``cleared`` — no verdict (Backspace);
    * ``first`` — the panel held no decision for the item before the key;
    * ``changed`` — the verdict differs from ``prior``;
    * ``refined`` — same verdict, class or reason differs (the C → Up →
      digit class pick, or a reason added to a rejection);
    * ``repeat`` — the same decision keyed again (the panel never writes
      one; another writer might).
    """
    verdict = entry.get("verdict")
    if not verdict:
        return "cleared"
    prior = entry.get("prior")
    if not isinstance(prior, dict) or not prior.get("verdict"):
        return "first"
    if prior.get("verdict") != verdict:
        return "changed"
    same = all(prior.get(f) == entry.get(f) for f in _PRIOR_FIELDS)
    return "repeat" if same else "refined"


def prior_of(record: Optional[dict]) -> Optional[dict]:
    """The ``prior`` block for a line: the decision fields of the record the
    panel held, or ``None`` when it held none."""
    if not isinstance(record, dict) or not record.get("verdict"):
        return None
    return {f: record.get(f) for f in _PRIOR_FIELDS if f in record}
