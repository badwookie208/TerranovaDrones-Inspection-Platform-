"""Small pure helpers for reasoning about the database URL during deploy.

Kept dependency-free so the pre-deploy migration script and its tests can use
them without importing the app settings machinery.
"""

from __future__ import annotations

import re

# The `Settings.database_url` default points here. If a deploy resolves to this,
# it means DATABASE_URL was NOT provided — migrating against it would silently
# hit the wrong (or a nonexistent) database, which is exactly the failure mode
# that let prod drift 8 migrations behind. Treat it as "unset".
_LOCAL_HOSTS = ("@localhost", "@127.0.0.1")


def is_local_fallback(url: str) -> bool:
    """True when the URL points at localhost — i.e. DATABASE_URL was unset and
    Settings fell back to its local default."""
    return any(h in url for h in _LOCAL_HOSTS)


def redact_db_url(url: str) -> str:
    """Mask the password so the URL is safe to print in a deploy log, while
    still showing the host + database name (the bits that matter for
    diagnosing 'migrated the wrong DB')."""
    # scheme://user:password@host:port/db  ->  scheme://user:***@host:port/db
    return re.sub(r"(://[^:/@]+:)[^@]*(@)", r"\1***\2", url)
