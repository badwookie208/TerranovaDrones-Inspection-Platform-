"""Guard: every ``[acquisition]`` and ``[rtk_setup]`` key the intake WRITES must be READ.

The failure this prevents, found on block-072 (2026-08-03): the operator's pyranometer
reading was stored as ``irradiance_readings = [1012.0]`` while the pipeline read
``irradiance_w_per_m2``. Nothing outside the intake GUI consumed the list, so a real
measurement sat in the file — looking, to any human skimming it, exactly like a
filled-in form — while ``detect`` saw irradiance as ``None``.

That class of bug is invisible in review (both keys are plausible), silent at runtime
(no crash, no warning), and only surfaces as a wrong number much later. A test is the
right place to catch it.

**Why this checks CODE and not site.toml files.** Real site configs are never committed
(ADR-0032), so a test that walked ``sites/*/site.toml`` would see only demo and example
fixtures in CI — precisely the "green CI over a synthetic fixture" trap that cost this
platform the DJI Terra premise. Instead it reads the keys the intake writers *emit* and
checks them against the surfaces that *consume* config.

**Adding a new intake field?** Either wire it into a consumer, or add it to
``ALLOWED_UNCONSUMED`` with a reason. Both are fine; silently doing neither is not.

⚠️ **Known limit: detection is by key NAME, so precision depends on the name.**
A distinctive key like ``irradiance_readings`` is matched reliably. A generic one
like ``notes`` reads as "consumed" because that literal appears elsewhere in the
corpus for unrelated reasons — so a stranded key with a common name would slip
through. This guard therefore catches the block-072 shape (a specific measurement
key with a specific sibling) and does not claim to catch every possible case.
Prefer distinctive names for new config keys; it makes them checkable.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

#: Surfaces that turn config into RESULTS or DECISIONS. A key not read by any of
#: these is inert no matter how carefully it was filled in.
#: ``tnv/wizard`` is included because the IEC pre-flight gate is a real consumer —
#: it decides whether the flight may be marked compliant.
CONSUMER_PATHS = ("tnv", "thermography", "ml")

#: Files that WRITE the [acquisition] block.
#:
#: 🔴 `intake_draft.py` was ADDED 2026-08-07, and its absence is why this guard did
#: not prevent the bug it was written for. It watched the CLI wizard; the key that
#: stranded is written by the GUI / field-tablet intake, which it never read. So it
#: reported "every key the intake writes is read by something" while
#: `irradiance_readings` sat unconsumed in every GUI-created site — a guard green
#: because it was pointed at the wrong surface, not because the surface was clean.
WRITER_FILES = (
    "tnv/wizard/preflight.py",
    "tnv/wizard/site.py",
    "terranova_operator/services/intake_draft.py",
)

#: Keys that legitimately have no consumer, each with the reason. Keep this SHORT —
#: it is the escape hatch, and a long escape hatch is how the guard stops guarding.
#:
#: Currently EMPTY: every key the intake writes is read by something. That is the
#: state worth preserving, and the point of the guard.
ALLOWED_UNCONSUMED: dict[str, str] = {}


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8", errors="replace")


def _consumer_corpus() -> str:
    """Source of every surface that CONSUMES config.

    🔴 The writer files are excluded, and that exclusion is the whole point. Without
    it the corpus contains the very ``acq_block["key"] = ...`` lines the keys were
    extracted from, so every key trivially finds itself and the guard passes while
    checking nothing. (This was a real bug in the first version of this file, caught
    by injecting a stranded key and watching the guard stay green.)
    """
    writers = {(REPO / w).resolve() for w in WRITER_FILES}
    parts = []
    for sub in CONSUMER_PATHS:
        for p in (REPO / sub).rglob("*.py"):
            if "__pycache__" in str(p) or p.resolve() in writers:
                continue
            parts.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(parts)


def _written_acquisition_keys() -> set[str]:
    """Keys the intake writers put into the ``[acquisition]`` block."""
    keys: set[str] = set()
    for rel in WRITER_FILES:
        src = _read(rel)
        # acq_block["key"] = ...
        keys |= set(re.findall(r'acq_block\[\s*["\'](\w+)["\']\s*\]\s*=', src))
        # doc["acquisition"] = { "key": ..., ... }
        for block in re.findall(
            r'doc\[\s*["\']acquisition["\']\s*\]\s*=\s*\{(.*?)\}', src, re.S
        ):
            keys |= set(re.findall(r'["\'](\w+)["\']\s*:', block))
        # out["acquisition"]["key"] = ...  — the GUI / field-tablet intake's shape
        keys |= set(re.findall(
            r'\[\s*["\']acquisition["\']\s*\]\s*\[\s*["\'](\w+)["\']\s*\]\s*=', src))
    return keys


def _written_rtk_setup_keys() -> set[str]:
    """Keys the intake writers put into the ``[rtk_setup]`` block.

    🔴 ADDED 2026-08-09 WITH THE BLOCK ITSELF. This guard covered
    ``[acquisition]`` only, so a brand-new intake table was invisible to it and
    it passed VACUOUSLY over every key in it — the same shape as the note above
    about it having watched the wrong surface in the first place. A guard that
    does not grow with the thing it guards stops guarding silently.
    """
    keys: set[str] = set()
    for rel in WRITER_FILES:
        # Same `_read` helper the [acquisition] extractor uses, so both see the
        # same files by the same rules.
        src = _read(rel)
        # rtk["key"] = ...        — the site.toml writer's shape
        keys |= set(re.findall(r"""rtk\[\s*["'](\w+)["']\s*\]\s*=""", src))
        # "key": draft.rtk_...   — the draft writer's inline-table shape
        for block in re.findall(
            r"""["']rtk_setup["']\s*:\s*\{(.*?)\}\s*\}""", src, re.S
        ):
            keys |= set(re.findall(r"""["'](\w+)["']\s*:""", block))
    return keys


def test_rtk_setup_extraction_finds_its_keys():
    """Non-empty assertion, for the same reason as the [acquisition] one: an
    empty set would make every downstream check pass over nothing."""
    keys = _written_rtk_setup_keys()
    assert len(keys) >= 4, f"rtk_setup extraction looks broken; found {sorted(keys)}"
    assert {"basestation_serial", "antenna_height_m",
            "antenna_height_confirmed", "correction_source"} <= keys


def test_every_rtk_setup_key_is_consumed():
    """Every ``[rtk_setup]`` key the intake writes must be read by something.

    All of them are read by ``tnv/rtk_setup.py``. If a future field is added to
    the writer and not to that reader, it strands exactly as the pyranometer
    reading did (#555) — present in the file, invisible to the pipeline.
    """
    corpus = _consumer_corpus()
    unconsumed = sorted(
        k for k in _written_rtk_setup_keys() if not _is_consumed(k, corpus)
    )
    assert not unconsumed, (
        "these [rtk_setup] keys are written by the intake and read by nothing: "
        f"{unconsumed}"
    )


def _is_consumed(key: str, corpus: str) -> bool:
    return bool(re.search(rf'["\']{re.escape(key)}["\']', corpus))


# --------------------------------------------------------------------------
# The guard must be able to see and to fire before its verdict means anything
# --------------------------------------------------------------------------

def test_writer_extraction_finds_a_meaningful_number_of_keys():
    """Non-empty assertion.

    If the regexes ever stop matching — a refactor renames ``acq_block``, say — every
    downstream assertion would pass over an empty set and this file would go green
    while checking nothing at all. That is the failure mode of every
    enumerate-minus-allowlist guard, so it is asserted first.
    """
    keys = _written_acquisition_keys()
    assert len(keys) >= 10, f"writer extraction looks broken; found only {sorted(keys)}"
    # Spot-check a few that must always be there.
    assert {"emissivity", "reflected_temp_c", "irradiance_w_per_m2"} <= keys


def test_guard_can_actually_fire():
    """Canary: the detector must be able to return BOTH answers.

    This used ``irradiance_readings`` as its unconsumed example — the real stranded
    key from block-072. **That key now HAS a consumer** (``tnv/irradiance.py``, 2026-08-07),
    so the canary moved to a synthetic name, which is the more durable choice: it
    cannot be invalidated by someone fixing a bug, and it tests the detector rather
    than the state of the codebase.
    """
    corpus = _consumer_corpus()
    assert not _is_consumed("a_key_no_surface_will_ever_read_xyzzy", corpus), (
        "the detector calls an absent key consumed — its verdicts are noise"
    )
    assert _is_consumed("irradiance_w_per_m2", corpus)


def test_the_block_072_key_is_now_actually_consumed():
    """🔴 Regression pin for the bug this whole guard exists for.

    ``irradiance_readings`` was written by the intake GUI and the field tablet and
    read by NOTHING, so a pyranometer reading taken in the field reached site.toml and
    stopped. ``tnv/irradiance.py`` now resolves it for detect, report and the IEC
    pre-flight gate. If this goes back to unconsumed, the measurement is stranded
    again — silently, exactly as before.
    """
    assert _is_consumed("irradiance_readings", _consumer_corpus())


# --------------------------------------------------------------------------
# The guard itself
# --------------------------------------------------------------------------

def test_every_written_acquisition_key_is_consumed_somewhere():
    corpus = _consumer_corpus()
    stranded = sorted(
        k for k in _written_acquisition_keys()
        if k not in ALLOWED_UNCONSUMED and not _is_consumed(k, corpus)
    )
    assert not stranded, (
        f"these [acquisition] keys are written by intake but read by nothing: "
        f"{stranded}.\n"
        f"A written-but-unread key looks like a filled-in form and behaves like a "
        f"blank one — this is the block-072 irradiance_readings bug.\n"
        f"Fix by wiring the key into a consumer, or add it to ALLOWED_UNCONSUMED "
        f"in {Path(__file__).name} with the reason."
    )


def test_allowlist_entries_are_still_needed():
    """An allowlist that outlives its reason quietly weakens the guard."""
    corpus = _consumer_corpus()
    written = _written_acquisition_keys()
    for key in ALLOWED_UNCONSUMED:
        if key in written and _is_consumed(key, corpus):
            pytest.fail(
                f"{key!r} is allowlisted as unconsumed but a consumer now reads it — "
                f"remove it from ALLOWED_UNCONSUMED so the guard covers it again"
            )


def test_allowlist_entries_carry_a_reason():
    for key, reason in ALLOWED_UNCONSUMED.items():
        assert reason.strip(), f"{key!r} is allowlisted with no reason given"
