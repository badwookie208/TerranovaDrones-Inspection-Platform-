from __future__ import annotations

"""
Emit a change.merged audit event for the most recent commit on the platform repo.

Invoked by .git/hooks/post-commit OR manually via bin/tnv-emit-change.ps1.

Reads commit metadata via ``git log -1`` and ``git diff-tree``. Maps changed files
to a change_category via a documented heuristic (per change-management procedure
§2 12-category table).

Writes to compliance/audit/platform_meta_audit_log.jsonl — the new platform-meta
audit log. This file uses IDENTICAL schema to the per-site audit logs at
``<site_dir>/analysis/audit_log.jsonl`` but is NOT tenant-scoped. The fields
``tenant_id``, ``site_id``, and ``mission_id`` are set to the synthetic literal
``"platform"`` because ``change.merged`` events are platform-level events not
bound to any specific tenant — a git commit affecting the platform codebase
affects all tenants simultaneously. The ``domain`` field is also ``"platform"``,
matching the existing ``Literal`` in ``tnv/audit_log.py``.

Platform-meta audit log design notes
-------------------------------------
- **Per-site audit log** (existing, ``<site_dir>/analysis/audit_log.jsonl``):
  tenant-scoped events fired during pipeline runs, review actions, and
  deliverable generation. Owned by the operator running the pipeline.
- **Platform-meta audit log** (new, ``compliance/audit/platform_meta_audit_log.jsonl``):
  platform-level events not bound to a specific tenant. Fired by git hooks,
  SCA scans, dependency updates. Owned by the operator IT lead. Retention class:
  life-of-platform per ``compliance/audit_log_retention.md`` — same regulator-audit-
  trail floor as the per-site log. The distinction is purely organisational scope,
  not schema or retention.

Best-effort semantics
---------------------
Git post-commit hooks MUST NOT block git operations. Every failure path in this
module logs at ``logger.error`` and exits 0. The module NEVER raises to the
caller. If git is unavailable, if the audit log is not writable, or if commit
metadata extraction fails, the module logs and returns quietly.

Atomic writes
-------------
The platform-meta audit log uses ``.tmp`` + ``os.replace()`` for each appended
line to mirror the append safety of the per-site log. In practice, ``os.replace``
on a JSONL append is a last-write-wins atomic swap, not a true append-atomic;
the implementation therefore reads existing content + new line, writes to a temp
file, and replaces. This is safe for the low-frequency platform-meta use case
(post-commit hooks fire one at a time; there is no concurrent writer).
"""

import argparse
import json
import logging
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

#: Default location of the platform-meta audit log, relative to repo root.
PLATFORM_META_AUDIT_LOG_RELPATH = Path("compliance") / "audit" / "platform_meta_audit_log.jsonl"

#: Synthetic identifiers used in place of real tenant / site / mission IDs
#: for platform-level events. These are documented in the module docstring.
PLATFORM_SYNTHETIC_ID = "platform"

#: Schema version — matches the per-site audit log (``tnv/audit_log.py``).
_SCHEMA_VERSION: int = 1

# ---------------------------------------------------------------------------
# Change-category heuristic
# ---------------------------------------------------------------------------

# Ordered list of (predicate, category) pairs. First-match-wins.
# The predicates operate on the list of changed file paths (POSIX form).

def categorize_files(file_paths: list[str]) -> str:
    """Map a list of changed file paths to a single change_category from the
    change-management procedure §2 12-category enumeration.

    Heuristic (first-match-wins, in priority order):

    1. ``tests/*`` change                          → ``"source_code"``
    2. ``requirements.txt``                        → ``"pinned_dependency"``
    3. ``ml/inference/*/_version.py``              → ``"model_version"``
    4. ``ml/cards/*.md``                           → ``"model_version"``
    5. ``tnv/audit_log.py``                        → ``"audit_log_event_registry"``
    6. ``docs/adr/*.md``                           → ``"adr"``
    7. ``compliance/*`` or ``docs/compliance/*``   → ``"compliance_document"``
    8. ``tnv/*.py``, ``ml/inference/*.py``,
       ``thermography/*.py``, ``frontend/*.py``,
       ``geo/*.py``, ``backend/*.py``,
       ``scripts/*.py``, ``bin/*.py``              → ``"source_code"``
    9. (default)                                   → ``"other"``

    The function receives POSIX-style relative paths as returned by
    ``git diff-tree --name-only``. Windows backslash paths are normalised
    to forward slashes before matching.

    Parameters
    ----------
    file_paths:
        List of repository-relative file paths changed in the commit.

    Returns
    -------
    str
        One of the twelve change categories.
    """
    # Normalise to forward-slash POSIX paths for cross-platform matching.
    paths = [p.replace("\\", "/") for p in file_paths]

    # 1. tests/* → source_code
    if any(p.startswith("tests/") for p in paths):
        return "source_code"

    # 2. requirements.txt → pinned_dependency
    if any(p == "requirements.txt" for p in paths):
        return "pinned_dependency"

    # 3. ml/inference/*/_version.py → model_version
    if any(
        p.startswith("ml/inference/") and p.endswith("/_version.py")
        for p in paths
    ):
        return "model_version"

    # 4. ml/cards/*.md → model_version (companion to version bump)
    if any(
        p.startswith("ml/cards/") and p.endswith(".md")
        for p in paths
    ):
        return "model_version"

    # 5. tnv/audit_log.py → audit_log_event_registry
    if any(p == "tnv/audit_log.py" for p in paths):
        return "audit_log_event_registry"

    # 6. docs/adr/*.md → adr
    if any(p.startswith("docs/adr/") and p.endswith(".md") for p in paths):
        return "adr"

    # 7. compliance/* or docs/compliance/* → compliance_document
    if any(
        p.startswith("compliance/") or p.startswith("docs/compliance/")
        for p in paths
    ):
        return "compliance_document"

    # 8. first-party source code modules → source_code
    _SOURCE_PREFIXES = (
        "tnv/",
        "ml/inference/",
        "thermography/",
        "frontend/",
        "geo/",
        "backend/",
        "scripts/",
        "bin/",
    )
    if any(
        p.endswith((".py", ".pyw"))
        and any(p.startswith(pfx) for pfx in _SOURCE_PREFIXES)
        for p in paths
    ):
        return "source_code"

    # 9. default
    return "other"


# ---------------------------------------------------------------------------
# Risk-tier inference
# ---------------------------------------------------------------------------

def infer_risk_tier(change_category: str, file_paths: list[str]) -> str:
    """Default risk tier mapping per change-management procedure §3.

    Mapping:
    - ``audit_log_event_registry`` → ``"high_risk"`` (schema-lock change)
    - ``model_version``             → ``"high_risk"`` (publishability gate)
    - ``pinned_dependency``         → ``"standard"`` (escalation to
      ``critical_emergency`` is handled by the SCA scan workflow via
      ``dependency.cve_found`` events; this hook cannot know the CVSS score)
    - ``compliance_document``       → ``"routine"``
    - ``source_code``               → ``"standard"``
    - ``adr``                       → ``"standard"``
    - ``other``                     → ``"standard"``

    Parameters
    ----------
    change_category:
        The category string returned by ``categorize_files()``.
    file_paths:
        The list of changed paths (unused in the default mapping but
        available to callers who override the function for finer-grained logic).

    Returns
    -------
    str
        One of ``"routine"``, ``"standard"``, ``"high_risk"``,
        ``"critical_emergency"``, ``"per_tenant"``.
    """
    _TIER_MAP: dict[str, str] = {
        "audit_log_event_registry": "high_risk",
        "model_version":            "high_risk",
        "pinned_dependency":        "standard",
        "compliance_document":      "routine",
        "source_code":              "standard",
        "adr":                      "standard",
        "other":                    "standard",
    }
    return _TIER_MAP.get(change_category, "standard")


# ---------------------------------------------------------------------------
# Git helpers (best-effort — never raise)
# ---------------------------------------------------------------------------

def _git_log_metadata(repo_root: Path) -> tuple[str, str, str, str] | None:
    """Return (sha, subject, author_name, author_iso8601) for HEAD.

    Returns None on any failure.
    """
    try:
        result = subprocess.run(
            ["git", "log", "-1", "--format=%H|%s|%an|%aI"],
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=10,
        )
        if result.returncode != 0 or not result.stdout.strip():
            logger.error(
                "post_commit_hook: git log failed (returncode=%d): %s",
                result.returncode,
                result.stderr.strip(),
            )
            return None
        parts = result.stdout.strip().split("|", 3)
        if len(parts) < 4:
            logger.error(
                "post_commit_hook: unexpected git log output: %r", result.stdout
            )
            return None
        return tuple(parts)  # type: ignore[return-value]
    except Exception as exc:
        logger.error("post_commit_hook: git log raised: %s", exc)
        return None


def _git_changed_files(repo_root: Path) -> list[str] | None:
    """Return list of files changed in HEAD via git diff-tree.

    Returns None on any failure.
    """
    try:
        result = subprocess.run(
            ["git", "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD"],
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=10,
        )
        if result.returncode != 0:
            logger.error(
                "post_commit_hook: git diff-tree failed (returncode=%d): %s",
                result.returncode,
                result.stderr.strip(),
            )
            return None
        files = [f for f in result.stdout.splitlines() if f.strip()]
        return files
    except Exception as exc:
        logger.error("post_commit_hook: git diff-tree raised: %s", exc)
        return None


def _git_actor(repo_root: Path) -> str:
    """Return the actor string: git user.email or USERNAME fallback."""
    try:
        result = subprocess.run(
            ["git", "config", "user.email"],
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return f"operator:{result.stdout.strip()}"
    except Exception:
        pass
    username = os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"
    return f"operator:{username}"


# ---------------------------------------------------------------------------
# Platform-meta audit log writer
# ---------------------------------------------------------------------------

def _emit_to_platform_meta(
    audit_log_path: Path,
    *,
    event_type: str,
    severity: str,
    actor: str,
    details: dict,
) -> None:
    """Append one ``change.merged`` event to the platform-meta audit log.

    Uses atomic write: read existing content → prepend → write to .tmp → os.replace.
    The ``tenant_id``, ``site_id``, ``mission_id``, and ``domain`` fields are fixed
    to ``"platform"`` — see module docstring for rationale.

    Raises on failure (callers catch and log at error level).
    """
    event: dict = {
        "schema_version": _SCHEMA_VERSION,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "severity": severity,
        # Synthetic platform identifiers — NOT tenant-scoped.
        "tenant_id": PLATFORM_SYNTHETIC_ID,
        "site_id": PLATFORM_SYNTHETIC_ID,
        "mission_id": PLATFORM_SYNTHETIC_ID,
        "domain": PLATFORM_SYNTHETIC_ID,
        "actor": actor,
        "details": details if details is not None else {},
    }

    new_line: str = json.dumps(event, default=str) + "\n"

    # Ensure the parent directory exists.
    audit_log_path.parent.mkdir(parents=True, exist_ok=True)

    # Atomic append: read existing, write combined to .tmp, os.replace.
    tmp_path = audit_log_path.with_suffix(".jsonl.tmp")
    existing: str = ""
    if audit_log_path.exists():
        existing = audit_log_path.read_text(encoding="utf-8")

    tmp_path.write_text(existing + new_line, encoding="utf-8")
    os.replace(tmp_path, audit_log_path)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def emit_change_merged(
    repo_root: Path,
    *,
    audit_log_path: Path | None = None,
    risk_tier_override: str | None = None,
    rollback: bool = False,
    prior_commit_sha: str | None = None,
) -> dict | None:
    """Emit a ``change.merged`` event for the most recent commit.

    Returns the event dict on success; ``None`` on failure (best-effort).

    Parameters
    ----------
    repo_root:
        Path to the git repository root.
    audit_log_path:
        Override path for the platform-meta audit log. Defaults to
        ``<repo_root>/compliance/audit/platform_meta_audit_log.jsonl``.
    risk_tier_override:
        Override the inferred risk tier. Must be one of ``"routine"``,
        ``"standard"``, ``"high_risk"``, ``"critical_emergency"``,
        ``"per_tenant"``. When ``None``, the tier is inferred from the
        change category via ``infer_risk_tier()``.
    rollback:
        Set to ``True`` when this commit is reverting a prior commit.
    prior_commit_sha:
        The SHA of the commit being rolled back. Required when
        ``rollback=True``; ignored otherwise.
    """
    try:
        repo_root = Path(repo_root).resolve()
        target_log = (
            audit_log_path
            if audit_log_path is not None
            else repo_root / PLATFORM_META_AUDIT_LOG_RELPATH
        )

        # --- gather git metadata ---
        meta = _git_log_metadata(repo_root)
        if meta is None:
            return None
        commit_sha, subject, author_name, author_iso = meta

        changed_files = _git_changed_files(repo_root)
        if changed_files is None:
            # Non-fatal: categorise with empty list → "other".
            changed_files = []

        actor = _git_actor(repo_root)

        # --- categorise + tier ---
        change_category = categorize_files(changed_files)
        risk_tier = risk_tier_override or infer_risk_tier(change_category, changed_files)

        # --- build details payload ---
        details: dict = {
            "commit_sha": commit_sha,
            "commit_subject": subject,
            "pr_number": None,
            "change_category": change_category,
            "risk_tier": risk_tier,
            "approval_actors": [actor],
            "changed_files_count": len(changed_files),
            "adr_reference": None,
            "audit_doc_follow_up_section": None,
            "rollback": rollback,
            "prior_commit_sha": prior_commit_sha if rollback else None,
        }

        # --- write ---
        _emit_to_platform_meta(
            target_log,
            event_type="change.merged",
            severity="notice",
            actor=actor,
            details=details,
        )

        logger.info(
            "post_commit_hook: change.merged emitted — sha=%s category=%s tier=%s log=%s",
            commit_sha[:12],
            change_category,
            risk_tier,
            target_log,
        )

        # Return the full event dict for callers / tests.
        return {
            "schema_version": _SCHEMA_VERSION,
            "event_type": "change.merged",
            "severity": "notice",
            "tenant_id": PLATFORM_SYNTHETIC_ID,
            "site_id": PLATFORM_SYNTHETIC_ID,
            "mission_id": PLATFORM_SYNTHETIC_ID,
            "domain": PLATFORM_SYNTHETIC_ID,
            "actor": actor,
            "details": details,
        }

    except Exception as exc:
        logger.error(
            "post_commit_hook: emit_change_merged failed (best-effort — continuing): %s",
            exc,
        )
        return None


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def cli() -> int:
    """argparse entry point.

    Usage::

        python -m tnv.post_commit_hook [--repo-root PATH] [--rollback] [--prior-sha SHA]
              [--risk-tier TIER] [--audit-log PATH]

    Always exits 0 — best-effort semantics.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Emit a change.merged audit event for the most recent git commit. "
            "Best-effort: always exits 0."
        )
    )
    parser.add_argument(
        "--repo-root",
        default=".",
        help="Path to the git repository root (default: current directory).",
    )
    parser.add_argument(
        "--rollback",
        action="store_true",
        default=False,
        help="Set the rollback flag in the audit event.",
    )
    parser.add_argument(
        "--prior-sha",
        default=None,
        dest="prior_sha",
        help="SHA of the commit being rolled back (used with --rollback).",
    )
    parser.add_argument(
        "--risk-tier",
        default=None,
        dest="risk_tier",
        choices=["routine", "standard", "high_risk", "critical_emergency", "per_tenant"],
        help="Override the inferred risk tier.",
    )
    parser.add_argument(
        "--audit-log",
        default=None,
        dest="audit_log",
        help="Override path for the platform-meta audit log.",
    )

    args = parser.parse_args()

    audit_log_path = Path(args.audit_log) if args.audit_log else None

    result = emit_change_merged(
        repo_root=Path(args.repo_root),
        audit_log_path=audit_log_path,
        risk_tier_override=args.risk_tier,
        rollback=args.rollback,
        prior_commit_sha=args.prior_sha,
    )

    if result is None:
        # Best-effort: failure already logged; exit 0 so the git hook doesn't block.
        sys.stderr.write(
            "post_commit_hook: emit failed (see log). Git operation is unaffected.\n"
        )

    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    sys.exit(cli())
