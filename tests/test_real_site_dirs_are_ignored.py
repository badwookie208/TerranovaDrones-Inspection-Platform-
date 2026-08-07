"""Guard: a real site directory can never be staged; a demo fixture always can.

`sites/` holds two very different things — a handful of committed demo/example
fixtures, and every real flight the operator has processed. The real ones carry
confidential customer imagery, coordinates and findings, and ADR-0032 says they are
never committed.

Until 2026-08-07 nothing enforced that. The only protection was nobody typing
`git add -A` in the repo root, and it failed: a `git add -A` began staging block-072
deliverables and was stopped by a command timeout rather than by any safeguard.
`.gitignore` now ignores all of `sites/` and re-admits the fixtures by exact name.

⚠️ **This asks git, it does not re-implement git.** `git check-ignore` is the same
code path `git add` consults, so the test cannot disagree with the tool it is
protecting — the alternative (parsing .gitignore ourselves) would be a second
implementation that can be right while the real one is wrong.

⚠️ **And it uses paths that need not exist on disk.** Real site directories are
untracked by definition, so a CI checkout has none of them; a test that walked the
filesystem would find nothing to check and pass vacuously — the exact
guard-that-guards-nothing shape this repo has been bitten by three times
(`docs/scoping/`, the drift-guards of 2026-07-28, and the stranded-key guard that was
watching the wrong writer).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

#: Paths that MUST be ignored. Shapes drawn from what was actually on disk when the
#: near-miss happened, including the loose analysis JSONs at the `sites/` root.
#:
#: 🔑 `permian/`, `permian-test/` and `permian-block066-...` are here deliberately:
#: they sit right next to the COMMITTED `permian-demo-block-a-2026-05-18` fixture, so
#: they are what makes a lazy `!sites/permian-*/` allowlist fail this test.
MUST_BE_IGNORED = (
    "sites/permian-block072-2026-07-31/site.toml",
    "sites/permian-block072-2026-07-31/deliverable/report.pdf",
    "sites/permian-block072-seg2-2026-07-31/analysis/anomalies.json",
    "sites/permian-block066-2026-07-31/site.toml",
    "sites/permian-block085-2026-07-29/analysis/raw_anomalies.json",
    "sites/permian-r1-full/review_queue/adjudications.json",
    "sites/permian/site.toml",
    "sites/permian-test/site.toml",
    "sites/permiantest/site.toml",
    "sites/block072_clusters.json",
    # A site that does not exist yet: the next real flight must be covered too, or
    # the rule only protects the sites that happened to exist when it was written.
    "sites/customer-x-block-99-2027-01-01/site.toml",
)

#: Directories that ARE committed and must stay fully stageable — including files
#: that do not exist yet, because the demo bundle is regenerated periodically and a
#: rule that ignored new files inside a tracked fixture would silently drop them.
MUST_BE_STAGEABLE = (
    "sites/permian-demo-block-a-2026-05-18/site.toml",
    "sites/permian-demo-block-a-2026-05-18/deliverable/regenerated-report.pdf",
    "sites/demo-review-2026-05-22/site.toml",
    "sites/example-agriculture-2026-05-22/site.toml",
    "sites/example-methane-2026-05-20/site.toml",
    "sites/example-substation-2026-05-22/site.toml",
    "sites/acme-energy-bighorn-2-2026-05-15/site.toml",
    "sites/acme-energy-crescent-1-2025-11-30/site.toml",
    "sites/acme-energy-mojave-3-2024-10-15/site.toml",
    "sites/acme-energy-permian-block-7-2026-06-15/site.toml",
)


def _is_ignored(rel_path: str) -> bool:
    """Ask git itself, via the same machinery `git add` consults."""
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", rel_path],
        cwd=REPO, capture_output=True,
    )
    if result.returncode not in (0, 1):
        pytest.fail(f"git check-ignore failed on {rel_path}: "
                    f"{result.stderr.decode(errors='replace')}")
    return result.returncode == 0


@pytest.mark.parametrize("rel_path", MUST_BE_IGNORED)
def test_a_real_site_path_cannot_be_staged(rel_path: str) -> None:
    """🔴 Customer data. ADR-0032: never committed."""
    assert _is_ignored(rel_path), (
        f"{rel_path} is NOT ignored — a `git add -A` would stage confidential "
        f"customer data. Check the `sites/*` block in .gitignore."
    )


@pytest.mark.parametrize("rel_path", MUST_BE_STAGEABLE)
def test_a_committed_fixture_stays_stageable(rel_path: str) -> None:
    """The other half of the trade. An over-broad ignore that swallowed the demo
    fixtures would break the demo-bundle regen, and would do it silently — the files
    would simply stop appearing in `git status`."""
    assert not _is_ignored(rel_path), (
        f"{rel_path} is ignored, but it belongs to a COMMITTED fixture. The "
        f"`!sites/<name>/` re-admit line for it is missing or wrong."
    )


def test_the_tracked_fixtures_are_all_re_admitted() -> None:
    """Non-empty assertion, and the one that catches a fixture added later.

    Enumerates what git ACTUALLY tracks under sites/ rather than trusting the list
    above, so adding a tenth fixture without a `!sites/` line fails here instead of
    silently becoming un-stageable months later.
    """
    tracked = subprocess.run(
        ["git", "ls-files", "sites/"], cwd=REPO, capture_output=True, text=True,
    ).stdout.split()

    assert len(tracked) > 50, (
        f"only {len(tracked)} tracked files under sites/ — the enumeration looks "
        f"broken, and every assertion below it would pass over an empty set"
    )

    top_level = {Path(p).parts[1] for p in tracked if len(Path(p).parts) > 1}
    not_readmitted = sorted(
        d for d in top_level if _is_ignored(f"sites/{d}/a-new-file.txt")
    )
    assert not not_readmitted, (
        f"these tracked fixtures are ignored, so new files inside them cannot be "
        f"staged: {not_readmitted}. Add a `!sites/<name>/` line to .gitignore."
    )
