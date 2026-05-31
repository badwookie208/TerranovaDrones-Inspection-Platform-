from __future__ import annotations

"""Filesystem locator helpers for the operator HMI.

The operator app is always launched from inside the cloned repo (per the
single-laptop deployment model documented in DESIGN.md §4.5), so locating
the repo root and the assets directory is a walk-up-from-this-file
problem rather than a configuration concern.
"""

from pathlib import Path


def locate_repo_root() -> Path:
    """Return the repo root (the directory holding ``tnv/``)."""
    return Path(__file__).resolve().parents[2]


def locate_assets_dir() -> Path:
    return locate_repo_root() / "assets"


def locate_sites_dir() -> Path:
    return locate_repo_root() / "sites"
