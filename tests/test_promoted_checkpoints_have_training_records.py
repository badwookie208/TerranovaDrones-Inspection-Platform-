"""Guard: the promoted segmenter's training provenance stays in the repo.

Found 2026-08-07: `module_segmenter-0.2.0-candidate.pt` — the segmenter serving the
`-prod` uniform stack, which produces customer-facing findings — had **no training
record committed**. The only committed segmenter record was for the superseded 0.1.0.

The record existed on disk the whole time. It was easy to miss because it is named for
the *experiment arm* that produced it (`...armB-both.new.pt`), not for the version it
became. Verified byte-identical by sha256 before that claim was made.

🔑 **Why a promotion map is needed at all.** The semver is assigned at PROMOTION, not
at training: arm B trained as `0.1.0` and was renamed `0.2.0` on winning the
comparison, so its own record self-reports `0.1.0` forever. The provenance is
therefore unresolvable from the training records alone — `checkpoint_promotions.json`
closes the loop, and this guard checks that it stays honest.

⚠️ **SCOPE, stated so this is not mistaken for full coverage.** Only 4 of the 16
committed training records use the structured `model`/`semver` schema; the other 12
(agriculture, methane, hotspot_unet, substation) predate it and record `model` as a
Python architecture repr with no version field at all. A guard demanding a
`(model, semver)` record for every committed checkpoint would fail on all of them for
a schema reason rather than a provenance one. This file asserts what is actually
checkable today; migrating the older records to the structured schema is separate
work.

⚠️ Checks what git TRACKS, not what is on disk — the whole failure mode was a file
present locally and absent from the repo, which a filesystem walk would have passed.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _tracked(pattern: str) -> list[str]:
    return subprocess.run(["git", "ls-files", pattern], cwd=REPO,
                          capture_output=True, text=True).stdout.split()


def _promotion_maps() -> list[tuple[str, dict]]:
    out = []
    for rel in _tracked("ml/training/**/checkpoint_promotions.json"):
        out.append((rel, json.loads((REPO / rel).read_text(encoding="utf-8"))))
    return out


def _entries() -> list[tuple[str, str, dict]]:
    """`(map_path, checkpoint_name, entry)` for every promoted checkpoint."""
    return [(rel, k, v) for rel, doc in _promotion_maps()
            for k, v in doc.items()
            if not k.startswith("_") and isinstance(v, dict)]


def test_the_enumeration_is_not_empty() -> None:
    """Non-empty assertion first.

    If `git ls-files` stops matching, every assertion below would pass over an empty
    list and this file would go green while checking nothing — the failure mode of
    every enumerate-minus-allowlist guard, and this repo has shipped three of them.
    """
    assert _promotion_maps(), "no checkpoint_promotions.json is tracked"
    assert _entries(), "the promotion map is tracked but documents no checkpoints"


def test_every_promoted_checkpoint_names_a_committed_training_record() -> None:
    """🔴 The regression guard. A promotion map pointing at an uncommitted record
    documents provenance that is not in the repo — the original bug wearing a map."""
    missing = []
    for _map_rel, ckpt, entry in _entries():
        record = entry.get("training_record")
        if not record:
            missing.append(f"{ckpt}: no training_record named")
        elif not _tracked(f"ml/training/**/{record}"):
            missing.append(f"{ckpt}: names {record}, which is NOT committed")

    assert not missing, (
        "promotion entries whose training record is missing from the repo:\n  "
        + "\n  ".join(missing))


def test_the_promoted_checkpoint_itself_is_committed() -> None:
    """The map must not describe weights that are absent from the repo either."""
    missing = [ckpt for _rel, ckpt, _e in _entries()
               if not _tracked(f"ml/training/**/{ckpt}")]

    assert not missing, f"promoted checkpoints named but not committed: {missing}"


def test_each_entry_records_the_hash_that_proves_the_linkage() -> None:
    """The arm's output and the promoted file have DIFFERENT NAMES, so the only real
    evidence they are the same weights is the digest. Prose alone would be a claim."""
    for _rel, ckpt, entry in _entries():
        sha = entry.get("sha256", "")
        assert isinstance(sha, str) and len(sha) == 64, (
            f"{ckpt}: sha256 missing or not a full digest ({sha!r})")


def test_the_segmenter_that_serves_prod_is_covered() -> None:
    """The specific case that motivated this file — pinned by name so a refactor of
    the generic checks above cannot quietly stop covering it."""
    entries = {ckpt: e for _rel, ckpt, e in _entries()}
    entry = entries.get("module_segmenter-0.2.0-candidate.pt")

    assert entry is not None, (
        "the segmenter in the -prod stack has no promotion entry, so its training "
        "provenance is unresolvable")
    assert _tracked(f"ml/training/**/{entry['training_record']}"), (
        "the -prod segmenter's training record is not committed")
