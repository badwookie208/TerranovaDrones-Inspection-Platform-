"""Who is at the keyboard: ``operator:<git user.email>``, else ``operator:<USERNAME>``.

One helper for every operator-app writer that names an actor, so a verdict,
a customer edit and a delivery all name the SAME person the same way, and a
git commit from this machine would too (``tnv.post_commit_hook._git_actor``).

⚠️ THIS IS SELF-REPORTED MACHINE IDENTITY, NOT AUTHENTICATION. The value is
whatever ``git config user.email`` says, or the OS login name. It answers
"which seat was this done from" for labour attribution and for finding the
person to ask; it does NOT establish that a named human attested to a
finding, and nothing may cite it as a human-confirmation CONTROL (the
2026-09-08 design review wanted that gate; this field does not provide it).
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

#: Written when neither git nor the environment names anyone. Deliberately a
#: visible word rather than an absent field: "someone unknown did this" and
#: "nobody recorded who" are different facts.
UNKNOWN_ACTOR = "operator:unknown"


def operator_actor(repo_root: Path | str) -> str:
    """Return ``operator:<git-user.email-or-USERNAME>``.

    ``git config user.email`` is read with ``repo_root`` as the working
    directory, so a per-repo identity wins over the global one. Falls back to
    ``$env:USERNAME`` (or the POSIX ``USER``) and finally :data:`UNKNOWN_ACTOR`.
    Never raises: an actor lookup must not cost a save of human judgement.
    """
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
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    username = os.environ.get("USERNAME") or os.environ.get("USER")
    return f"operator:{username}" if username else UNKNOWN_ACTOR
