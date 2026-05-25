from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Return the platform root directory (the directory containing CLAUDE.md)."""
    return Path(__file__).parent.parent
