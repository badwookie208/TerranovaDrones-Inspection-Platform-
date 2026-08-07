"""Guard: confidential per-customer data can never be staged; fixtures always can.

Two directories have the same shape — a handful of committed demo/example fixtures
sitting beside real customer data:

* ``sites/`` — every real flight the operator has processed (imagery, coordinates,
  findings). ADR-0032: never committed.
* ``customers/`` — real customer records (``customer.toml``, intake forms, onboarding
  notes).

Neither was protected by the committed ``.gitignore``.

**sites/** (fixed #557) had no ignore entry at all; the only thing between confidential
imagery and a commit was nobody typing ``git add -A``, and that failed on 2026-08-07 —
a ``git add -A`` began staging block-072 deliverables and was stopped by a command
timeout, not by any safeguard.

**customers/** (fixed #561) was protected only by a ``customers/`` line in one clone's
``.git/info/exclude``, which is never committed — safe on one machine, stageable on
every other. 🔴 That local rule also made the exposure *invisible*:
``git status --porcelain customers/`` came back clean **because of it**, and the
directory was recorded as "verified, no exposure" on the strength of that. Ask
``git status --ignored`` when the question is "is anything untracked here".

⚠️ **This asks git, it does not re-implement git.** ``git check-ignore`` is the same
code path ``git add`` consults, so the test cannot disagree with the tool it is
protecting — parsing ``.gitignore`` ourselves would be a second implementation that can
be right while the real one is wrong.

⚠️ **And it uses paths that need not exist on disk.** Real data is untracked by
definition, so a CI checkout has none of it; a test that walked the filesystem would
find nothing to check and pass vacuously — the guard-that-guards-nothing shape this
repo has been bitten by repeatedly.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

#: Paths that MUST be ignored. Shapes drawn from what was actually on disk when each
#: near-miss happened, including the loose analysis JSONs at the ``sites/`` root.
#:
#: 🔑 ``permian/``, ``permian-test/`` and ``permian-block066-...`` are here
#: deliberately: they sit right next to the COMMITTED
#: ``permian-demo-block-a-2026-05-18`` fixture, so they are what makes a lazy
#: ``!sites/permian-*/`` allowlist fail this test.
MUST_BE_IGNORED = (
    # sites/ — real flights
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
    # customers/ — real records
    "customers/permian/customer.toml",
    "customers/permian/CUSTOMER-INTAKE.md",
    "customers/permian/PRE-FLIGHT-INTAKE.md",
    "customers/permian/notes/2026-05-28-onboarding.md",
    # The next customer, and one whose name would be re-admitted by a careless
    # `!customers/acme-energy*` prefix rule.
    "customers/newco-2027/customer.toml",
    "customers/acme-energy-realclient/customer.toml",
)

#: Directories that ARE committed and must stay fully stageable — including files that
#: do not exist yet, because the demo bundle is regenerated periodically and a rule
#: that ignored new files inside a tracked fixture would silently drop them.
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
    "customers/_template/customer.toml",
    "customers/_template/a-newly-added-file.md",
    "customers/acme-energy/customer.toml",
    "customers/acme-energy/notes/a-new-note.md",
)


def _is_ignored(rel_path: str) -> bool:
    """Ask git itself, via the same machinery ``git add`` consults."""
    result = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", rel_path],
        cwd=REPO, capture_output=True,
    )
    if result.returncode not in (0, 1):
        pytest.fail(f"git check-ignore failed on {rel_path}: "
                    f"{result.stderr.decode(errors='replace')}")
    return result.returncode == 0


@pytest.mark.parametrize("rel_path", MUST_BE_IGNORED)
def test_confidential_data_cannot_be_staged(rel_path: str) -> None:
    """🔴 Customer data. ADR-0032: never committed."""
    assert _is_ignored(rel_path), (
        f"{rel_path} is NOT ignored — a `git add -A` would stage confidential "
        f"customer data. Check the `sites/*` and `customers/*` blocks in .gitignore."
    )


@pytest.mark.parametrize("rel_path", MUST_BE_STAGEABLE)
def test_a_committed_fixture_stays_stageable(rel_path: str) -> None:
    """The other half of the trade. An over-broad ignore that swallowed the fixtures
    would break demo-bundle regen, and would do it silently — the files would simply
    stop appearing in `git status`.

    🔑 This half is not hypothetical: a `customers/` blanket in `.git/info/exclude`
    excluded the DIRECTORY, and gitignore cannot re-include a file whose parent
    directory is excluded — so it silently defeated the committed
    `!customers/_template/` re-admit until the local line was removed.
    """
    assert not _is_ignored(rel_path), (
        f"{rel_path} is ignored, but it belongs to a COMMITTED fixture. Either the "
        f"`!<dir>/` re-admit line is missing, or a parent directory is excluded "
        f"somewhere (check `.git/info/exclude` too — a directory-level exclude there "
        f"defeats re-admits in .gitignore)."
    )


@pytest.mark.parametrize("parent", ["sites", "customers"])
def test_the_tracked_fixtures_are_all_re_admitted(parent: str) -> None:
    """Non-empty assertion, and the one that catches a fixture added later.

    Enumerates what git ACTUALLY tracks rather than trusting the lists above, so
    adding a new fixture without a `!` line fails here instead of silently becoming
    un-stageable months later.
    """
    tracked = subprocess.run(
        ["git", "ls-files", f"{parent}/"], cwd=REPO, capture_output=True, text=True,
    ).stdout.split()

    assert len(tracked) > 5, (
        f"only {len(tracked)} tracked files under {parent}/ — the enumeration looks "
        f"broken, and every assertion below it would pass over an empty set"
    )

    top_level = {Path(p).parts[1] for p in tracked if len(Path(p).parts) > 1}
    not_readmitted = sorted(
        d for d in top_level if _is_ignored(f"{parent}/{d}/a-new-file.txt")
    )
    assert not not_readmitted, (
        f"these tracked {parent}/ fixtures are ignored, so new files inside them "
        f"cannot be staged: {not_readmitted}. Add a `!{parent}/<name>/` line to "
        f".gitignore."
    )
